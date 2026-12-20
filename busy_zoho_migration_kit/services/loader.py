# -*- coding: utf-8 -*-
"""Turn a batch's export files into staged ledgers, items and transaction lines.

The loader never writes to the database: it returns plain dictionaries plus a list of
issues, and ``mig.batch.action_parse`` stores them. That keeps parsing unit-testable and
guarantees the preview writes nothing to accounting.
"""
from collections import OrderedDict, defaultdict

from . import profiles
from .parsing import (
    check_gstin, clean_text, is_total_row, norm, parse_amount, parse_date, signed_from,
)
from .reader import FileFormatError, detect_header, iter_records, read_rows

ROUNDING = 0.005
SKIP_LEDGER_KEYS = {"openingbalance", "closingbalance", "openingbalances", "closingbalances"}
PARTY_TYPES = ("asset_receivable", "liability_payable")


class Loader(object):

    def __init__(self, source, files, overrides=None, resolve_group=None, known_groups=(),
                 party_ledger_source=False, cutover_date=None, dayfirst=True):
        """
        :param files: ``{kind: (bytes, filename)}``
        :param overrides: ``{kind: {field: header}}``
        :param resolve_group: callable ``group_name -> (account_type, how)``
        """
        self.source = source
        self.files = {k: v for k, v in files.items() if v and v[0]}
        self.overrides = overrides or {}
        self.resolve_group = resolve_group or (lambda name: (False, False))
        self.known_groups = set(known_groups)
        self.party_ledger_source = party_ledger_source
        self.cutover_date = cutover_date
        self.dayfirst = dayfirst
        self.issues = []
        self.columns = {}
        self.ledgers = OrderedDict()
        self.items = []
        self.lines = []
        self._unmapped_groups = defaultdict(list)
        self._guessed_groups = defaultdict(list)

    # ------------------------------------------------------------------ utils
    def issue(self, severity, kind, message, row=0):
        self.issues.append({"severity": severity, "kind": kind, "row": row, "message": message})

    def _table(self, kind):
        data, filename = self.files[kind]
        label = profiles.KIND_LABELS[kind]
        try:
            rows = read_rows(data, filename)
        except (FileFormatError, ValueError, KeyError) as exc:
            self.issue("error", kind, "%s: the file could not be read (%s)." % (label, exc))
            return []
        except Exception as exc:  # corrupt workbook etc.
            self.issue("error", kind, "%s: the file could not be read (%s)." % (label, exc))
            return []
        profile = profiles.profile_for(kind)
        header_index, mapping, header_cells = detect_header(rows, profile, self.overrides.get(kind))
        self.columns[kind] = {
            "mapping": {f: (header_cells[c] if c < len(header_cells) else "")
                        for f, c in mapping.items()},
            "headers": [h for h in header_cells if h],
        }
        required, required_any = profiles.required_for(kind)
        if header_index < 0:
            self.issue("error", kind, "%s: no header row found. Expected columns such as %s. "
                       "Map them on the Column Mapping tab." % (
                           label, ", ".join("'%s'" % profile[f][0] for f in required or ["name"])))
            return []
        missing = [f for f in required if f not in mapping]
        for field in missing:
            self.issue("error", kind, "%s: required column '%s' not found (looked for: %s). "
                       "Map it on the Column Mapping tab." % (
                           label, field, ", ".join(profile[field][:4])), header_index + 1)
        if required_any and not any(f in mapping for f in required_any):
            self.issue("error", kind, "%s: no amount column found. Expected one of: %s." % (
                label, ", ".join("'%s'" % profile[f][0] for f in required_any)), header_index + 1)
            missing.append("amount")
        if missing:
            return []
        return list(iter_records(rows, header_index, mapping))

    def _amount(self, kind, row, record, prefix=None, default_sign=1):
        if prefix:
            cells = [record.get(prefix)] + [record.get("%s_%s" % (prefix, s))
                                            for s in ("drcr", "debit", "credit")]
        else:
            cells = [record.get(f) for f in ("balance", "drcr", "debit", "credit")]
        try:
            return signed_from(*cells, default_sign=default_sign)
        except ValueError as exc:
            self.issue("error", kind, str(exc), row)
            return None

    def _classify(self, group_name, name, kind, row):
        """Account type and ledger kind for a ledger in a group."""
        account_type, how = self.resolve_group(group_name)
        if not group_name:
            self.issue("error", kind, "Ledger '%s' has no group / account type." % name, row)
        elif not how:
            self._unmapped_groups[group_name].append(name)
        elif how == "guess":
            self._guessed_groups[(group_name, account_type)].append(name)
        ledger_kind = "account"
        if self.party_ledger_source and account_type in PARTY_TYPES:
            ledger_kind = "customer" if account_type == "asset_receivable" else "vendor"
        return account_type, ledger_kind

    def _party_values(self, kind, row, record, name):
        vals = {}
        for field in ("pan", "email", "phone", "mobile", "street", "street2", "city", "zip"):
            if record.get(field) not in (None, ""):
                vals[field] = clean_text(record[field])
        if record.get("state") not in (None, ""):
            vals["state_name"] = clean_text(record["state"])
        if record.get("company_name") not in (None, ""):
            vals["company_name"] = clean_text(record["company_name"])
        if record.get("gstin") not in (None, ""):
            gstin, problem = check_gstin(record["gstin"])
            vals["gstin"] = gstin
            if problem:
                self.issue("warning", kind, "%s: %s; it will be kept in the notes, not as the "
                           "partner's GSTIN." % (name, problem), row)
        return vals

    # ---------------------------------------------------------------- loaders
    def load(self):
        if "accounts" in self.files:
            self._load_accounts()
        if "parties" in self.files:
            self._load_parties()
        if "items" in self.files:
            self._load_items()
        for kind in ("opening_tb", "closing_tb"):
            if kind in self.files:
                self._load_tb(kind)
        if "transactions" in self.files:
            self._load_transactions()
        self._report_groups()
        self._check_opening_total()
        if not self.files:
            self.issue("error", "accounts", "Upload at least one export file.")
        return self

    def _load_accounts(self):
        kind = "accounts"
        for row, rec in self._table(kind):
            name = clean_text(rec.get("name"))
            if not name or is_total_row(name):
                continue
            key = norm(name)
            if key in self.ledgers:
                self.issue("warning", kind, "Ledger '%s' appears twice; row %d is ignored." % (
                    name, row), row)
                continue
            group = clean_text(rec.get("group"))
            account_type, ledger_kind = self._classify(group, name, kind, row)
            vals = {
                "row": row, "name": name, "code": clean_text(rec.get("code")),
                "group_name": group, "parent_name": clean_text(rec.get("parent")),
                "kind": ledger_kind,
            }
            opening = self._amount(kind, row, rec, "opening",
                                   default_sign=self._default_sign(account_type))
            if opening is not None:
                vals["opening_balance"] = opening
            closing = self._amount(kind, row, rec, "closing",
                                   default_sign=self._default_sign(account_type))
            if closing is not None:
                vals.update(closing_balance=closing, has_closing=True)
            if ledger_kind != "account" or any(rec.get(f) for f in profiles.PARTY_FIELDS):
                vals.update(self._party_values(kind, row, rec, name))
            self.ledgers[key] = vals

    @staticmethod
    def _default_sign(account_type):
        """Unsigned balances without Dr/Cr follow the account's natural side."""
        if not account_type:
            return 1
        if account_type.startswith(("liability", "equity", "income")):
            return -1
        return 1

    def _load_parties(self):
        kind = "parties"
        for row, rec in self._table(kind):
            name = clean_text(rec.get("name"))
            if not name or is_total_row(name):
                continue
            status = norm(rec.get("status"))
            type_text = norm(rec.get("kind"))
            group = clean_text(rec.get("group"))
            if any(w in type_text for w in ("vendor", "supplier", "creditor")):
                party_kind = "vendor"
            elif any(w in type_text for w in ("customer", "debtor", "client")):
                party_kind = "customer"
            else:
                account_type = self.resolve_group(group)[0] if group else False
                if account_type == "liability_payable":
                    party_kind = "vendor"
                else:
                    party_kind = "customer"
                    if not group:
                        self.issue("warning", kind, "'%s' has no contact type; treated as a "
                                   "customer." % name, row)
            default_group = {
                "customer": "Accounts Receivable" if self.source == "zoho" else "Sundry Debtors",
                "vendor": "Accounts Payable" if self.source == "zoho" else "Sundry Creditors",
            }[party_kind]
            sign = 1 if party_kind == "customer" else -1
            vals = self._party_values(kind, row, rec, name)
            opening = self._amount(kind, row, rec, "opening", default_sign=sign)
            closing = self._amount(kind, row, rec, "closing", default_sign=sign)
            key = norm(name)
            existing = self.ledgers.get(key)
            if existing:
                if existing["kind"] == "account":
                    self.issue("warning", kind, "'%s' is both a party and a general ledger "
                               "account; the account-list entry wins." % name, row)
                    continue
                for field, value in vals.items():
                    existing.setdefault(field, value)
                if opening is not None and "opening_balance" not in existing:
                    existing["opening_balance"] = opening
                if closing is not None and not existing.get("has_closing"):
                    existing.update(closing_balance=closing, has_closing=True)
                continue
            if status in ("inactive",) and not opening:
                continue
            vals.update({
                "row": row, "name": name, "kind": party_kind,
                "group_name": group or default_group,
            })
            if opening is not None:
                vals["opening_balance"] = opening
            if closing is not None:
                vals.update(closing_balance=closing, has_closing=True)
            self.ledgers[key] = vals

    def _load_items(self):
        kind = "items"
        seen = {}
        for row, rec in self._table(kind):
            name = clean_text(rec.get("name"))
            if not name or is_total_row(name):
                continue
            key = norm(name)
            if key in seen:
                self.issue("warning", kind, "Item '%s' appears twice (rows %d and %d); the "
                           "second is ignored." % (name, seen[key], row), row)
                continue
            seen[key] = row
            vals = {"row": row, "name": name, "code": clean_text(rec.get("code")),
                    "uom_name": clean_text(rec.get("uom")), "hsn": clean_text(rec.get("hsn")),
                    "group_name": clean_text(rec.get("group")),
                    "godown": clean_text(rec.get("godown"))}
            for field in ("sale_price", "cost", "opening_qty", "opening_value"):
                try:
                    amount, _side = parse_amount(rec.get(field))
                except ValueError as exc:
                    self.issue("error", kind, "%s: %s" % (name, exc), row)
                    amount = None
                if amount is not None:
                    vals[field] = abs(amount) if field != "opening_qty" else amount
            if (vals.get("opening_qty") or 0) < 0:
                self.issue("warning", kind, "Item '%s' has negative opening stock (%s); stock "
                           "will not be set for it." % (name, vals["opening_qty"]), row)
            self.items.append(vals)

    def _load_tb(self, kind):
        has_accounts = "accounts" in self.files
        total = 0.0
        for row, rec in self._table(kind):
            name = clean_text(rec.get("name"))
            if not name or is_total_row(name):
                continue
            amount = self._amount(kind, row, rec)
            if amount is None:
                continue  # section heading such as 'Current Assets'
            key = norm(name)
            if key in SKIP_LEDGER_KEYS or key.startswith("differenceinopeningbalance"):
                self.issue("warning", kind, "Row '%s' (%.2f) is not a ledger and was skipped; "
                           "the opening entry balances it with the difference account." % (
                               name, amount), row)
                continue
            ledger = self.ledgers.get(key)
            if not ledger and key in self.known_groups:
                self.issue("warning", kind, "'%s' looks like a group subtotal, so it was skipped. "
                           "Export the trial balance ledger-wise (not group-wise)." % name, row)
                continue
            if not ledger:
                group = clean_text(rec.get("group"))
                if not group:
                    self.issue("error", kind, "Ledger '%s' is not in the %s and the trial balance "
                               "has no group column for it." % (
                                   name, "account list" if has_accounts else "files"), row)
                    continue
                account_type, ledger_kind = self._classify(group, name, kind, row)
                ledger = {"row": row, "name": name, "group_name": group, "kind": ledger_kind,
                          "code": clean_text(rec.get("code"))}
                self.ledgers[key] = ledger
                if has_accounts:
                    self.issue("warning", kind, "Ledger '%s' is only in the trial balance; it "
                               "will be created in group '%s'." % (name, group), row)
            total += amount
            if kind == "opening_tb":
                ledger["opening_balance"] = amount
            else:
                ledger.update(closing_balance=amount, has_closing=True)
        if abs(total) > ROUNDING:
            self.issue("warning", kind, "%s does not balance: debits exceed credits by %.2f." % (
                profiles.KIND_LABELS[kind], total))

    def _load_transactions(self):
        kind = "transactions"
        current = {"date": None, "vtype": "", "number": "", "start": 0}
        unknown = defaultdict(list)
        totals = defaultdict(float)
        first_row = {}
        for row, rec in self._table(kind):
            ledger_name = clean_text(rec.get("ledger"))
            raw_date, vtype, number = rec.get("date"), clean_text(rec.get("vtype")), \
                clean_text(rec.get("number"))
            starts = any(v not in (None, "") for v in (raw_date, vtype, number))
            if not ledger_name or is_total_row(ledger_name):
                continue
            if norm(ledger_name) in SKIP_LEDGER_KEYS or norm(vtype) in SKIP_LEDGER_KEYS:
                continue
            if starts:
                try:
                    date = parse_date(raw_date, self.dayfirst) if raw_date not in (None, "") \
                        else current["date"]
                except ValueError as exc:
                    self.issue("error", kind, str(exc), row)
                    continue
                current = {"date": date, "vtype": vtype, "number": number, "start": row}
            if not current["date"]:
                self.issue("error", kind, "Row has no date and no voucher above it.", row)
                continue
            try:
                debit, _s = parse_amount(rec.get("debit"))
                credit, _s = parse_amount(rec.get("credit"))
                if debit is None and credit is None:
                    amount = signed_from(rec.get("amount"), rec.get("drcr"))
                    debit, credit = (amount, 0.0) if (amount or 0) >= 0 else (0.0, -amount)
            except ValueError as exc:
                self.issue("error", kind, str(exc), row)
                continue
            debit, credit = abs(debit or 0.0), abs(credit or 0.0)
            if not debit and not credit:
                continue
            key = "%s|%s|%s" % (current["date"], current["vtype"],
                                current["number"] or "row%d" % current["start"])
            ledger_key = norm(ledger_name)
            if ledger_key not in self.ledgers:
                unknown[ledger_name].append(row)
            party_name = clean_text(rec.get("party"))
            self.lines.append({
                "row": row, "date": current["date"], "voucher_type": current["vtype"],
                "voucher_no": current["number"], "voucher_key": key, "ledger_name": ledger_name,
                "party_name": party_name, "debit": debit, "credit": credit,
                "narration": clean_text(rec.get("narration"))[:250],
            })
            totals[key] += debit - credit
            first_row.setdefault(key, row)
            if self.cutover_date and current["date"] < self.cutover_date:
                self.issue("warning", kind, "Voucher %s is dated %s, before the cut-over date." % (
                    current["number"] or key, current["date"]), row)
        for name, rows in unknown.items():
            self.issue("error", kind, "Ledger '%s' is used in %d transaction line(s) but is not in "
                       "the account list or trial balance." % (name, len(rows)), rows[0])
        for key, diff in totals.items():
            if abs(diff) > ROUNDING:
                date, vtype, number = key.split("|", 2)
                self.issue("error", kind, "Voucher %s %s dated %s does not balance (difference "
                           "%.2f)." % (vtype, number if not number.startswith("row") else "",
                                       date, diff), first_row[key])

    def _report_groups(self):
        for group, names in self._unmapped_groups.items():
            self.issue("error", "mapping", "Group '%s' (%d ledger(s), e.g. '%s') is not mapped to an "
                       "Odoo account type. Add it under Group Mapping, or set the type on each "
                       "ledger." % (group, len(names), names[0]))
        for (group, account_type), names in self._guessed_groups.items():
            self.issue("warning", "mapping", "Group '%s' is not in Group Mapping; guessed '%s' for "
                       "%d ledger(s). Check the Ledgers tab." % (group, account_type, len(names)))

    def _check_opening_total(self):
        # With a control account (Zoho's Accounts Receivable), party openings are detail of it.
        total = sum(v.get("opening_balance") or 0.0 for v in self.ledgers.values()
                    if self.party_ledger_source or v.get("kind") == "account")
        if self.ledgers and abs(total) > ROUNDING:
            self.issue("warning", "accounts", "Opening balances do not balance (difference %.2f). "
                       "The difference will be posted to the Opening Balance Difference account."
                       % total)
