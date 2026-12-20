# -*- coding: utf-8 -*-
"""Write a parsed batch into Odoo: accounts, partners, products, stock, opening entry, history.

``MigrationImporter.run()`` is called inside a savepoint by ``mig.batch``. A dry run, or a
real run that hit any error, rolls the savepoint back, so a migration is all-or-nothing.
Each record is created in its own nested savepoint, so one bad record is reported instead
of hiding every error behind it.
"""
import logging
from collections import defaultdict

from odoo.tools import float_is_zero

from ..models.compat import account_company_domain, account_company_vals
from ..models.constants import CODE_PREFIX, UOM_ALIASES
from .parsing import GST_STATE_CODES, check_gstin, norm

_logger = logging.getLogger(__name__)

PARTY_TYPES = ("asset_receivable", "liability_payable")
MOVE_CHUNK = 200


class Result(object):
    def __init__(self):
        self.errors = []      # (kind, row, message)
        self.warnings = []    # (kind, row, message)
        self.counts = defaultdict(int)
        self.ledger_links = {}   # ledger id -> {'account_id', 'partner_id', 'action'}
        self.item_links = {}     # item id -> {'product_tmpl_id', 'action'}
        self.line_moves = {}     # voucher line id -> move id
        self.created = defaultdict(list)  # model -> ids
        self.opening_move_id = False
        self.journal_id = False
        self.difference_account_id = False


class MigrationImporter(object):

    def __init__(self, batch):
        self.batch = batch
        self.company = batch.company_id
        self.env = batch.with_context(
            allowed_company_ids=[batch.company_id.id], tracking_disable=True,
            mail_create_nolog=True, mail_notrack=True).with_company(batch.company_id).env
        self.currency = self.company.currency_id
        self.result = Result()
        self._codes = None

    # ----------------------------------------------------------------- helpers
    def _try(self, kind, row, label, func):
        try:
            with self.env.cr.savepoint():
                return func()
        except Exception as exc:  # pylint: disable=broad-except
            self.result.errors.append((kind, row, "%s: %s" % (label, str(exc).strip())))
            _logger.debug("Migration import error on %s", label, exc_info=True)
            return None

    def warn(self, kind, row, message):
        self.result.warnings.append((kind, row, message))

    def _is_zero(self, amount):
        return float_is_zero(amount or 0.0, precision_rounding=self.currency.rounding)

    # ------------------------------------------------------------------- run
    def run(self):
        batch = self.batch
        ledgers = batch.ledger_ids
        self.result.journal_id = self._journal().id
        accounts = ledgers.filtered(lambda l: l.kind == "account")
        parties = ledgers - accounts
        for ledger in accounts:
            self._try("accounts", ledger.row, ledger.name, lambda l=ledger: self._account(l))
        if batch.create_bank_journals:
            for ledger in accounts.filtered(lambda l: l.account_type == "asset_cash"):
                self._try("accounts", ledger.row, ledger.name, lambda l=ledger: self._bank_journal(l))
        control = self._control_accounts(accounts)
        for ledger in parties:
            self._try("parties", ledger.row, ledger.name, lambda l=ledger: self._partner(l, control))
        for item in batch.item_ids:
            self._try("items", item.row, item.name, lambda i=item: self._product(i))
        self._try("import", 0, "Opening entry", self._opening_entry)
        self._history()
        return self.result

    # -------------------------------------------------------------- accounts
    def _journal(self):
        Journal = self.env["account.journal"]
        journal = self.batch.journal_id
        if journal:
            return journal
        journal = Journal.search([("code", "=", "MIG"), ("company_id", "=", self.company.id)], limit=1)
        if not journal:
            journal = Journal.create({
                "name": "Migration", "code": "MIG", "type": "general", "company_id": self.company.id,
                "show_on_dashboard": False,
            })
            self.result.created["account.journal"].append(journal.id)
        return journal

    def _account_domain(self):
        return account_company_domain(self.env, self.company)

    def _used_codes(self):
        if self._codes is None:
            accounts = self.env["account.account"].search(self._account_domain())
            self._codes = {a.code for a in accounts if a.code}
        return self._codes

    def _new_code(self, account_type, wanted=None):
        codes = self._used_codes()
        if wanted and wanted not in codes:
            codes.add(wanted)
            return wanted
        prefix = CODE_PREFIX.get(account_type, "9000")
        counter = 1
        while "%s%03d" % (prefix, counter) in codes:
            counter += 1
        code = "%s%03d" % (prefix, counter)
        codes.add(code)
        return code

    def _find_account(self, name, code=None):
        Account = self.env["account.account"]
        domain = self._account_domain()
        if code:
            account = Account.search(domain + [("code", "=", code)], limit=1)
            if account:
                return account
        if name:
            return Account.search(domain + [("name", "=ilike", name)], limit=1)
        return Account

    def _gst_account(self, ledger):
        """Indian chart account for a GST ledger ('Output CGST 9%' → CGST payable)."""
        if not self.batch.link_gst_accounts:
            return False
        text = (ledger.name or "").upper()
        component = next((c for c in ("CGST", "SGST", "IGST", "CESS") if c in text), None)
        if not component and "UTGST" in text:
            component = "SGST"
        if not component:
            return False
        if any(w in text for w in ("INPUT", "ITC", "PURCHASE", "RECOVERABLE", "RECEIVABLE")):
            use = "purchase"
        elif any(w in text for w in ("OUTPUT", "PAYABLE", "SALE")):
            use = "sale"
        else:
            use = "purchase" if (ledger.account_type or "").startswith("asset") else "sale"
        taxes = self.env["account.tax"].search([
            ("company_id", "=", self.company.id), ("type_tax_use", "=", use),
            ("amount_type", "=", "percent"), ("tax_group_id.name", "ilike", component),
        ])
        for tax in taxes:
            for line in tax.invoice_repartition_line_ids:
                if line.repartition_type == "tax" and line.account_id:
                    return line.account_id
        return False

    def _account(self, ledger):
        if not ledger.account_type:
            raise ValueError("no Odoo account type; map its group '%s' first" % (ledger.group_name or ""))
        Account = self.env["account.account"]
        account = self._find_account(ledger.name, ledger.code) or self._gst_account(ledger)
        if account:
            if account.account_type != ledger.account_type:
                self.warn("accounts", ledger.row, "'%s' is linked to existing account %s %s, whose "
                          "type (%s) differs from the mapped type (%s)." % (
                              ledger.name, account.code, account.name, account.account_type,
                              ledger.account_type))
            self.result.ledger_links[ledger.id] = {"account_id": account.id, "action": "link"}
            self.result.counts["accounts_linked"] += 1
            return account
        vals = {
            "name": ledger.name,
            "code": self._new_code(ledger.account_type, ledger.code or None),
            "account_type": ledger.account_type,
        }
        if ledger.account_type in PARTY_TYPES:
            vals["reconcile"] = True
        vals.update(account_company_vals(self.env, self.company))
        account = Account.create(vals)
        self.result.created["account.account"].append(account.id)
        self.result.ledger_links[ledger.id] = {"account_id": account.id, "action": "create"}
        self.result.counts["accounts_created"] += 1
        return account

    def _bank_journal(self, ledger):
        link = self.result.ledger_links.get(ledger.id)
        if not link or link["action"] != "create":
            return False
        Journal = self.env["account.journal"]
        existing = Journal.search([("default_account_id", "=", link["account_id"])])
        if existing:
            # Some versions create the journal together with a new bank/cash account.
            self.result.created["account.journal"].extend(existing.ids)
            return existing[:1]
        is_cash = "cash" in (ledger.name or "").lower() or "cash" in (ledger.group_name or "").lower()
        base = "".join(ch for ch in norm(ledger.name).upper() if ch.isalpha())[:3] or "BNK"
        code, n = base, 1
        while Journal.search_count([("code", "=", code), ("company_id", "=", self.company.id)]):
            n += 1
            code = base[:5 - len(str(n))] + str(n)
        journal = Journal.create({
            "name": ledger.name, "code": code[:5], "type": "cash" if is_cash else "bank",
            "company_id": self.company.id, "default_account_id": link["account_id"],
        })
        self.result.created["account.journal"].append(journal.id)
        self.result.counts["journals_created"] += 1
        return journal

    def _control_accounts(self, account_ledgers):
        """Receivable/payable accounts imported from the source (Zoho's AR/AP), if one each."""
        control = {}
        for account_type in PARTY_TYPES:
            linked = [self.result.ledger_links.get(l.id) for l in account_ledgers
                      if l.account_type == account_type]
            ids = {link["account_id"] for link in linked if link}
            if len(ids) == 1:
                control[account_type] = self.env["account.account"].browse(ids.pop())
        return control

    # -------------------------------------------------------------- partners
    def _default_party_account(self, account_type):
        partner = self.env["res.partner"].new({})
        field = ("property_account_receivable_id" if account_type == "asset_receivable"
                 else "property_account_payable_id")
        account = partner[field]
        if not account:
            account = self.env["account.account"].search(
                self._account_domain() + [("account_type", "=", account_type)], limit=1, order="code")
        return account

    def _state(self, ledger, gstin):
        State = self.env["res.country.state"]
        india = self.env.ref("base.in", raise_if_not_found=False)
        domain = [("country_id", "=", india.id)] if india else []
        if gstin and gstin[:2].isdigit():
            if "l10n_in_tin" in State._fields:
                state = State.search(domain + [("l10n_in_tin", "=", gstin[:2])], limit=1)
                if state:
                    return state
            name = GST_STATE_CODES.get(gstin[:2])
            if name:
                state = State.search(domain + [("name", "=ilike", name)], limit=1)
                if state:
                    return state
        if ledger.state_name:
            text = ledger.state_name.strip()
            state = State.search(domain + ["|", ("name", "=ilike", text), ("code", "=ilike", text)], limit=1)
            if state:
                return state
            if text[:2].isdigit() and "l10n_in_tin" in State._fields:
                return State.search(domain + [("l10n_in_tin", "=", text[:2])], limit=1)
        return State

    def _partner(self, ledger, control):
        Partner = self.env["res.partner"]
        gstin, problem = check_gstin(ledger.gstin)
        partner = Partner
        if gstin and not problem:
            partner = Partner.search([("vat", "=", gstin), ("company_id", "in", (False, self.company.id))],
                                     limit=1)
        if not partner:
            partner = Partner.search([("name", "=ilike", ledger.name),
                                      ("company_id", "in", (False, self.company.id))], limit=1)
        account_type = "asset_receivable" if ledger.kind == "customer" else "liability_payable"
        rank_field = "customer_rank" if ledger.kind == "customer" else "supplier_rank"
        if partner:
            action = "link"
            if not partner[rank_field]:
                partner[rank_field] = 1
            self.result.counts["partners_linked"] += 1
        else:
            action = "create"
            state = self._state(ledger, gstin)
            india = self.env.ref("base.in", raise_if_not_found=False)
            vals = {
                "name": ledger.name, "is_company": True, rank_field: 1,
                "email": ledger.email or False, "phone": ledger.phone or ledger.mobile or False,
                "street": ledger.street or False, "street2": ledger.street2 or False,
                "city": ledger.city or False, "zip": ledger.zip or False,
                "state_id": state.id or False,
                "country_id": (state.country_id.id if state else
                               (india.id if india and (gstin or self.company.country_id == india) else False)),
            }
            if "mobile" in Partner._fields and ledger.mobile:
                vals["mobile"] = ledger.mobile
            notes = []
            if ledger.pan:
                notes.append("PAN: %s" % ledger.pan)
            if problem:
                notes.append("GSTIN in source (not valid): %s" % gstin)
            if notes:
                vals["comment"] = "<p>%s</p>" % "<br/>".join(notes)
            partner = Partner.create(vals)
            self.result.created["res.partner"].append(partner.id)
            self.result.counts["partners_created"] += 1
            if gstin and not problem:
                self._set_gstin(ledger, partner, gstin)
        account = control.get(account_type)
        if account:
            field = ("property_account_receivable_id" if account_type == "asset_receivable"
                     else "property_account_payable_id")
            if partner[field] != account:
                partner[field] = account
        else:
            account = (partner.property_account_receivable_id if account_type == "asset_receivable"
                       else partner.property_account_payable_id) or self._default_party_account(account_type)
        if not account:
            raise ValueError("no %s account in the company chart" % account_type)
        self.result.ledger_links[ledger.id] = {"account_id": account.id, "partner_id": partner.id,
                                               "action": action}
        return partner

    def _set_gstin(self, ledger, partner, gstin):
        try:
            with self.env.cr.savepoint():
                vals = {"vat": gstin}
                if "l10n_in_gst_treatment" in partner._fields:
                    vals["l10n_in_gst_treatment"] = "regular"
                partner.write(vals)
        except Exception as exc:  # pylint: disable=broad-except
            self.warn("parties", ledger.row, "%s: GSTIN %s was not accepted by Odoo (%s); it is "
                      "kept out of the partner." % (ledger.name, gstin, exc))

    # -------------------------------------------------------------- products
    def _uom(self, item):
        Uom = self.env["uom.uom"]
        units = self.env.ref("uom.product_uom_unit")
        if not item.uom_name:
            return units
        uom = Uom.search([("name", "=ilike", item.uom_name)], limit=1)
        if not uom:
            alias = UOM_ALIASES.get(norm(item.uom_name))
            if alias:
                uom = Uom.search([("name", "=ilike", alias)], limit=1)
        if not uom:
            self.warn("items", item.row, "Unit '%s' of '%s' is not in Odoo; 'Units' is used. Create "
                      "the unit and re-run if it matters." % (item.uom_name, item.name))
            return units
        return uom

    def _category(self, name):
        if not name:
            return self.env["product.category"]
        Category = self.env["product.category"]
        category = Category.search([("name", "=ilike", name)], limit=1)
        if not category:
            category = Category.create({"name": name})
            self.result.created["product.category"].append(category.id)
        return category

    def _product(self, item):
        Template = self.env["product.template"]
        template = Template
        if item.code:
            template = Template.search([("default_code", "=", item.code),
                                        ("company_id", "in", (False, self.company.id))], limit=1)
        if not template:
            template = Template.search([("name", "=ilike", item.name),
                                        ("company_id", "in", (False, self.company.id))], limit=1)
        has_stock = "stock.quant" in self.env
        if template:
            action = "link"
            self.result.counts["products_linked"] += 1
        else:
            action = "create"
            uom = self._uom(item)
            cost = item.cost
            if not cost and item.opening_qty and item.opening_value:
                cost = abs(item.opening_value / item.opening_qty)
            vals = {
                "name": item.name, "default_code": item.code or False, "type": "consu",
                "uom_id": uom.id, "list_price": item.sale_price or 0.0, "standard_price": cost or 0.0,
            }
            if "uom_po_id" in Template._fields:
                vals["uom_po_id"] = uom.id
            if "is_storable" in Template._fields and has_stock:
                vals["is_storable"] = True
            category = self._category(item.group_name)
            if category:
                vals["categ_id"] = category.id
            if item.hsn and "l10n_in_hsn_code" in Template._fields:
                vals["l10n_in_hsn_code"] = item.hsn
            template = Template.create(vals)
            self.result.created["product.template"].append(template.id)
            self.result.counts["products_created"] += 1
        self.result.item_links[item.id] = {"product_tmpl_id": template.id, "action": action}
        if item.opening_qty and item.opening_qty > 0:
            if has_stock:
                self._opening_stock(item, template)
            elif not self.result.counts.get("_stock_warned"):
                self.result.counts["_stock_warned"] = 1
                self.warn("items", 0, "Opening stock quantities were not set because the Inventory "
                          "app is not installed.")
        return template

    def _location(self, godown):
        Warehouse = self.env["stock.warehouse"]
        warehouse = Warehouse.search([("company_id", "=", self.company.id)], limit=1)
        if not warehouse:
            # Inventory installed after the company was created leaves it without a warehouse;
            # creating one also creates its stock location and operation types.
            # Archived warehouses still hold their name and code, so pick free ones.
            existing = Warehouse.with_context(active_test=False).search(
                [("company_id", "=", self.company.id)])
            names, codes = set(existing.mapped("name")), set(existing.mapped("code"))
            name, code, n = self.company.name, "WH", 1
            while name in names or code in codes:
                n += 1
                name, code = "%s %d" % (self.company.name, n), "WH%d" % n
            warehouse = Warehouse.create({"name": name, "code": code,
                                          "company_id": self.company.id})
            self.result.created["stock.warehouse"].append(warehouse.id)
            self.warn("items", 0, "The company had no warehouse; '%s' was created for opening stock."
                      % warehouse.name)
        if not godown:
            return warehouse.lot_stock_id
        Location = self.env["stock.location"]
        location = Location.search([("name", "=ilike", godown), ("usage", "=", "internal"),
                                    ("company_id", "in", (False, self.company.id))], limit=1)
        if not location:
            location = Location.create({"name": godown, "usage": "internal",
                                        "location_id": warehouse.view_location_id.id,
                                        "company_id": self.company.id})
            self.result.created["stock.location"].append(location.id)
            self.result.counts["godowns_created"] += 1
        return location

    def _opening_stock(self, item, template):
        product = template.product_variant_id
        if "is_storable" in template._fields and not template.is_storable:
            self.warn("items", item.row, "'%s' exists in Odoo without stock tracking; its opening "
                      "quantity was not set." % item.name)
            return
        location = self._location(item.godown)
        quant = self.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": product.id, "location_id": location.id,
            "inventory_quantity": item.opening_qty,
        })
        quant.action_apply_inventory()
        self.result.counts["stock_lines"] += 1

    # --------------------------------------------------------------- entries
    def _difference_account(self):
        account = self.batch.difference_account_id
        if account:
            return account
        account = self._find_account("Opening Balance Difference")
        if not account:
            vals = {"name": "Opening Balance Difference", "code": self._new_code("equity"),
                    "account_type": "equity"}
            vals.update(account_company_vals(self.env, self.company))
            account = self.env["account.account"].create(vals)
            self.result.created["account.account"].append(account.id)
        self.result.difference_account_id = account.id
        return account

    def _line_target(self, ledger):
        link = self.result.ledger_links.get(ledger.id)
        if not link:
            return None
        return link["account_id"], link.get("partner_id") or False

    def _opening_entry(self):
        batch = self.batch
        lines = []
        party_totals = defaultdict(float)
        party_ledgers = batch.ledger_ids.filtered(lambda l: l.kind != "account")
        for ledger in party_ledgers:
            if self._is_zero(ledger.opening_balance):
                continue
            target = self._line_target(ledger)
            if not target:
                continue  # its own error is already reported
            party_totals[target[0]] += ledger.opening_balance
            lines.append((ledger, target, ledger.opening_balance))
        for ledger in batch.ledger_ids.filtered(lambda l: l.kind == "account"):
            target = self._line_target(ledger)
            if not target:
                continue
            amount = ledger.opening_balance or 0.0
            if ledger.account_type in PARTY_TYPES and target[0] in party_totals:
                remainder = amount - party_totals[target[0]]
                if not self._is_zero(remainder):
                    self.warn("import", ledger.row, "'%s' opening (%.2f) differs from the sum of its "
                              "parties' openings (%.2f); %.2f is posted without a partner." % (
                                  ledger.name, amount, party_totals[target[0]], remainder))
                amount = remainder
            if self._is_zero(amount):
                continue
            lines.append((ledger, target, amount))
        if not lines:
            return False
        total = sum(amount for _l, _t, amount in lines)
        line_vals = []
        for ledger, (account_id, partner_id), amount in lines:
            line_vals.append((0, 0, {
                "name": "Opening balance: %s" % ledger.name, "account_id": account_id,
                "partner_id": partner_id, "debit": amount if amount > 0 else 0.0,
                "credit": -amount if amount < 0 else 0.0,
            }))
        if not self._is_zero(total):
            account = self._difference_account()
            line_vals.append((0, 0, {
                "name": "Opening balance difference", "account_id": account.id,
                "debit": -total if total < 0 else 0.0, "credit": total if total > 0 else 0.0,
            }))
            self.warn("import", 0, "Opening balances differ by %.2f; posted to %s %s." % (
                total, account.code, account.name))
        move = self.env["account.move"].create({
            "move_type": "entry", "journal_id": self.result.journal_id, "date": batch.cutover_date,
            "ref": "Opening balances (%s)" % batch.name, "company_id": self.company.id,
            "mig_batch_id": batch.id, "line_ids": line_vals,
        })
        move.action_post()
        self.result.opening_move_id = move.id
        self.result.counts["opening_lines"] = len(line_vals)
        return move

    def _history(self):
        batch = self.batch
        grouped = defaultdict(list)
        for line in batch.voucher_line_ids:
            grouped[line.voucher_key].append(line)
        vouchers = []
        for key, lines in grouped.items():
            vals = self._voucher_vals(key, lines)
            if vals:
                vouchers.append((lines, vals))
        for start in range(0, len(vouchers), MOVE_CHUNK):
            chunk = vouchers[start:start + MOVE_CHUNK]
            try:
                with self.env.cr.savepoint():
                    moves = self.env["account.move"].create([v for _l, v in chunk])
                    moves.action_post()
                for (lines, _v), move in zip(chunk, moves):
                    self._record_move(lines, move)
            except Exception:  # pylint: disable=broad-except
                for lines, vals in chunk:
                    move = self._try("transactions", lines[0].row,
                                     "Voucher %s %s" % (lines[0].voucher_type or "", lines[0].voucher_no or ""),
                                     lambda v=vals: self._create_post(v))
                    if move:
                        self._record_move(lines, move)

    def _create_post(self, vals):
        move = self.env["account.move"].create(vals)
        move.action_post()
        return move

    def _record_move(self, lines, move):
        for line in lines:
            self.result.line_moves[line.id] = move.id
        self.result.counts["history_moves"] += 1

    def _voucher_vals(self, key, lines):
        first = lines[0]
        line_vals = []
        for line in lines:
            ledger = line.ledger_id
            if not ledger:
                self.result.errors.append(("transactions", line.row, "Ledger '%s' is unknown." % line.ledger_name))
                return None
            target = self._line_target(ledger)
            if not target:
                self.result.errors.append(("transactions", line.row, "Ledger '%s' was not imported, so "
                                           "voucher %s cannot be posted." % (ledger.name, first.voucher_no or key)))
                return None
            account_id, partner_id = target
            if not partner_id and line.party_ledger_id:
                party_target = self._line_target(line.party_ledger_id)
                if party_target and ledger.account_type in PARTY_TYPES:
                    partner_id = party_target[1]
            line_vals.append((0, 0, {
                "name": line.narration or ledger.name, "account_id": account_id,
                "partner_id": partner_id, "debit": line.debit, "credit": line.credit,
            }))
        ref = " ".join(p for p in (first.voucher_type, first.voucher_no) if p) or "Migrated voucher"
        narration = next((l.narration for l in lines if l.narration), False)
        return {
            "move_type": "entry", "journal_id": self.result.journal_id, "date": first.date,
            "ref": ref, "company_id": self.company.id, "mig_batch_id": self.batch.id,
            "narration": narration, "line_ids": line_vals,
        }
