# -*- coding: utf-8 -*-
import io
import logging
from collections import OrderedDict

from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.exceptions import UserError
from odoo.tools import float_is_zero

from ..services import profiles
from ..services.importer import MigrationImporter
from ..services.loader import Loader
from ..services.parsing import norm
from .compat import binary_content, binary_value, read_group_sum
from .constants import FILE_KINDS, PARTY_LEDGER_SOURCES, SOURCE_SELECTION

_logger = logging.getLogger(__name__)

STATE_SELECTION = [
    ("draft", "Upload"),
    ("parsed", "Preview"),
    ("checked", "Dry run passed"),
    ("imported", "Imported"),
    ("signed", "Signed off"),
]

HELP = {
    "busy": {
        "accounts": "Busy: the account list report with Group and Op. Bal. columns, exported with "
                    "Alt+E to Excel or CSV.",
        "parties": "Optional. Busy party ledgers are already in the account list; add a party list "
                   "only for extra GSTIN or address columns.",
        "items": "Busy: the item list report with Unit, HSN, Op. Stock and Op. Value columns, "
                 "exported with Alt+E.",
        "opening_tb": "Optional. Trial Balance as on the cut-over date, ledger-wise. Overrides the "
                      "account list's opening balances.",
        "closing_tb": "Trial Balance (ledger-wise) as on the tie-out date. Used for the tie-out.",
        "transactions": "Optional. Day Book (Debit/Credit columns) from the cut-over date onward.",
    },
    "zoho": {
        "accounts": "Zoho Books: Accountant > Chart of Accounts > More > Export (CSV/XLSX).",
        "parties": "Zoho Books: Customers and Vendors > More > Export, one file with Contact Type "
                   "(or export each and combine).",
        "items": "Zoho Books: Items > More > Export.",
        "opening_tb": "Zoho Books: Reports > Trial Balance as on the cut-over date (export CSV/XLSX).",
        "closing_tb": "Zoho Books: Reports > Trial Balance as on the tie-out date.",
        "transactions": "Optional. Zoho Books: Reports > Account Transactions (or Journal Report) "
                        "from the cut-over date, with Debit and Credit columns.",
    },
}


class _Rollback(Exception):
    """Raised inside the import savepoint to undo a dry run or a failed import."""


class MigBatch(models.Model):
    _name = "mig.batch"
    _description = "Migration Batch"
    _inherit = ["mail.thread"]
    _order = "id desc"

    name = fields.Char(required=True, default=lambda self: _("Migration %s") % fields.Date.today(),
                       tracking=True)
    source = fields.Selection(SOURCE_SELECTION, required=True, default="busy", tracking=True)
    company_id = fields.Many2one("res.company", required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one(related="company_id.currency_id")
    state = fields.Selection(STATE_SELECTION, default="draft", required=True, tracking=True, copy=False)
    cutover_date = fields.Date(
        string="Cut-over Date", required=True, default=lambda self: self._default_cutover(),
        help="Date of the opening balances: the opening entry is posted on this date.")
    tieout_date = fields.Date(
        string="Tie-out Date",
        help="Date of the source's closing balances. Defaults to the last transaction date, "
             "or the cut-over date when there are no transactions.")
    date_order = fields.Selection([("dmy", "Day first (31-03-2026)"), ("mdy", "Month first (03-31-2026)")],
                                  default="dmy", required=True,
                                  help="How ambiguous dates such as 04/05/2026 are read.")
    create_bank_journals = fields.Boolean(
        default=True, help="Create a bank or cash journal for each new bank/cash account.")
    link_gst_accounts = fields.Boolean(
        string="Link GST ledgers to the Indian chart", default=True,
        help="Post CGST/SGST/IGST/Cess ledgers to the tax accounts of the company's Indian chart "
             "(l10n_in) instead of creating new accounts.")
    journal_id = fields.Many2one("account.journal", string="Migration Journal",
                                 domain="[('type', '=', 'general'), ('company_id', '=', company_id)]",
                                 help="Leave empty to use (or create) the 'Migration' journal, code MIG.")
    difference_account_id = fields.Many2one(
        "account.account", string="Opening Difference Account",
        help="Receives any difference in the opening balances. Leave empty to use (or create) "
             "'Opening Balance Difference'.")

    accounts_file = fields.Binary(string="Chart of Accounts", attachment=True, copy=False)
    accounts_filename = fields.Char()
    parties_file = fields.Binary(string="Parties", attachment=True, copy=False)
    parties_filename = fields.Char()
    items_file = fields.Binary(string="Items", attachment=True, copy=False)
    items_filename = fields.Char()
    opening_tb_file = fields.Binary(string="Opening Trial Balance", attachment=True, copy=False)
    opening_tb_filename = fields.Char()
    closing_tb_file = fields.Binary(string="Closing Trial Balance", attachment=True, copy=False)
    closing_tb_filename = fields.Char()
    transactions_file = fields.Binary(string="Transactions", attachment=True, copy=False)
    transactions_filename = fields.Char()
    file_help = fields.Html(compute="_compute_file_help")

    ledger_ids = fields.One2many("mig.ledger", "batch_id", string="Ledgers")
    item_ids = fields.One2many("mig.item", "batch_id", string="Item Lines")
    voucher_line_ids = fields.One2many("mig.voucher.line", "batch_id", string="Transaction Lines")
    issue_ids = fields.One2many("mig.issue", "batch_id", string="Issues")
    column_map_ids = fields.One2many("mig.column.map", "batch_id", string="Column Mapping")
    tieout_line_ids = fields.One2many("mig.tieout.line", "batch_id", string="Tie-out")
    move_ids = fields.One2many("account.move", "mig_batch_id", string="Journal Entries")
    opening_move_id = fields.Many2one("account.move", readonly=True, copy=False)
    created_account_ids = fields.Many2many("account.account", "mig_batch_account_rel", string="Created Accounts",
                                           readonly=True, copy=False)
    created_partner_ids = fields.Many2many("res.partner", "mig_batch_partner_rel", string="Created Partners",
                                           readonly=True, copy=False)
    created_product_ids = fields.Many2many("product.template", "mig_batch_product_rel",
                                           string="Created Products", readonly=True, copy=False)
    created_journal_ids = fields.Many2many("account.journal", "mig_batch_journal_rel",
                                           string="Created Journals", readonly=True, copy=False)
    import_summary = fields.Text(readonly=True, copy=False)

    ledger_count = fields.Integer(compute="_compute_counts")
    item_count = fields.Integer(compute="_compute_counts")
    voucher_count = fields.Integer(compute="_compute_counts", string="Vouchers")
    error_count = fields.Integer(compute="_compute_counts")
    warning_count = fields.Integer(compute="_compute_counts")
    move_count = fields.Integer(compute="_compute_counts")
    tieout_diff_count = fields.Integer(compute="_compute_counts", string="Differences")
    tieout_ok_count = fields.Integer(compute="_compute_counts", string="Matching Ledgers")
    tieout_source_total = fields.Monetary(compute="_compute_counts")
    tieout_odoo_total = fields.Monetary(compute="_compute_counts")
    tieout_done = fields.Boolean(readonly=True, copy=False)

    signoff_user_id = fields.Many2one("res.users", string="Signed off by", readonly=True, copy=False)
    signoff_date = fields.Datetime(string="Signed off on", readonly=True, copy=False)
    signoff_note = fields.Text(string="Sign-off Note",
                               help="Required when the tie-out still shows differences: explain them.")
    tieout_xlsx = fields.Binary(string="Tie-out (Excel)", attachment=True, readonly=True, copy=False)
    tieout_xlsx_name = fields.Char(copy=False)

    @api.model
    def _default_cutover(self):
        """1 April of the current Indian financial year."""
        today = fields.Date.context_today(self)
        return today.replace(year=today.year if today.month >= 4 else today.year - 1, month=4, day=1)

    # ------------------------------------------------------------- computes
    @api.depends("source")
    def _compute_file_help(self):
        for batch in self:
            tips = HELP.get(batch.source, {})
            items = "".join("<li><b>%s</b>: %s</li>" % (profiles.KIND_LABELS[k], tips.get(k, ""))
                            for k in FILE_KINDS)
            batch.file_help = "<ul>%s</ul>" % items

    @api.depends("ledger_ids", "item_ids", "voucher_line_ids.voucher_key", "issue_ids.severity",
                 "move_ids", "tieout_line_ids.status")
    def _compute_counts(self):
        for batch in self:
            batch.ledger_count = len(batch.ledger_ids)
            batch.item_count = len(batch.item_ids)
            batch.voucher_count = len(set(batch.voucher_line_ids.mapped("voucher_key")))
            batch.error_count = len(batch.issue_ids.filtered(lambda i: i.severity == "error"))
            batch.warning_count = len(batch.issue_ids.filtered(lambda i: i.severity == "warning"))
            batch.move_count = len(batch.move_ids)
            batch.tieout_diff_count = len(batch.tieout_line_ids.filtered(
                lambda l: l.status in ("diff", "missing")))
            batch.tieout_ok_count = len(batch.tieout_line_ids.filtered(lambda l: l.status == "ok"))
            batch.tieout_source_total = sum(batch.tieout_line_ids.mapped("source_balance"))
            batch.tieout_odoo_total = sum(batch.tieout_line_ids.mapped("odoo_balance"))

    # --------------------------------------------------------------- parsing
    def _files(self):
        self.ensure_one()
        files = {}
        for kind in FILE_KINDS:
            data = self["%s_file" % kind]
            if data:
                files[kind] = (binary_content(data), self["%s_filename" % kind] or "")
        return files

    def _overrides(self):
        overrides = {}
        for line in self.column_map_ids.filtered("header"):
            overrides.setdefault(line.kind, {})[line.field_name] = line.header
        return overrides

    def _clear_staging(self):
        self.tieout_line_ids.unlink()
        self.issue_ids.unlink()
        self.voucher_line_ids.unlink()
        self.item_ids.unlink()
        self.ledger_ids.unlink()

    def action_parse(self):
        """Read the files into staging records and list every problem. Writes no accounting."""
        for batch in self:
            if batch.state in ("imported", "signed"):
                raise UserError(_("This batch is already imported. Reset the import first."))
            Map = self.env["mig.group.map"]
            loader = Loader(
                batch.source, batch._files(), overrides=batch._overrides(),
                resolve_group=lambda name, s=batch.source: Map.resolve(s, name),
                known_groups=Map.known_group_keys(batch.source),
                party_ledger_source=batch.source in PARTY_LEDGER_SOURCES,
                cutover_date=batch.cutover_date, dayfirst=batch.date_order == "dmy",
            ).load()
            batch._clear_staging()
            ledgers = self.env["mig.ledger"].create([dict(v, batch_id=batch.id) for v in loader.ledgers.values()])
            by_key = {norm(l.name): l.id for l in ledgers}
            self.env["mig.item"].create([dict(v, batch_id=batch.id) for v in loader.items])
            line_vals = []
            for vals in loader.lines:
                vals = dict(vals, batch_id=batch.id, ledger_id=by_key.get(norm(vals["ledger_name"])))
                if vals.get("party_name"):
                    vals["party_ledger_id"] = by_key.get(norm(vals["party_name"]))
                line_vals.append(vals)
            self.env["mig.voucher.line"].create(line_vals)
            batch._store_columns(loader.columns)
            batch._store_issues("preview", loader.issues)
            batch._compute_txn_totals()
            vals = {"state": "parsed", "tieout_done": False}
            if loader.lines and not batch.tieout_date:
                vals["tieout_date"] = max(l["date"] for l in loader.lines)
            batch.write(vals)
        return True

    def _store_columns(self, columns):
        existing = {(l.kind, l.field_name): l for l in self.column_map_ids}
        create = []
        for kind, info in columns.items():
            required = profiles.required_for(kind)[0]
            for field in profiles.profile_for(kind):
                header = info["mapping"].get(field)
                line = existing.get((kind, field))
                if line:
                    line.write({"detected": bool(header) and line.header in (False, "", header),
                                "header": line.header or header or False, "required": field in required})
                else:
                    create.append({"batch_id": self.id, "kind": kind, "field_name": field,
                                   "header": header or False, "detected": bool(header),
                                   "required": field in required})
        self.env["mig.column.map"].create(create)

    def _store_issues(self, phase, issues):
        self.env["mig.issue"].create([{
            "batch_id": self.id, "phase": phase, "severity": i["severity"], "kind": i["kind"],
            "row": i.get("row") or 0, "message": (i["message"] or "")[:1000],
        } for i in issues])

    def _compute_txn_totals(self):
        totals = {}
        for line in self.voucher_line_ids:
            if line.ledger_id:
                totals[line.ledger_id.id] = totals.get(line.ledger_id.id, 0.0) + line.debit - line.credit
        for ledger in self.ledger_ids:
            ledger.txn_total = totals.get(ledger.id, 0.0)

    # ---------------------------------------------------------------- import
    def _check_ready(self):
        self.ensure_one()
        if self.state == "draft":
            raise UserError(_("Run the preview first."))
        if self.state in ("imported", "signed"):
            raise UserError(_("This batch is already imported."))
        untyped = self.ledger_ids.filtered(lambda l: not l.account_type)
        blocking = self.issue_ids.filtered(
            lambda i: i.severity == "error" and i.phase == "preview"
            and (i.kind != "mapping" or untyped))
        if blocking:
            raise UserError(_("The preview found errors. Fix the files or the mapping and run the "
                              "preview again."))
        if untyped:
            raise UserError(_("These ledgers have no Odoo account type: %s") % ", ".join(
                untyped[:10].mapped("name")))
        if not self.ledger_ids and not self.item_ids:
            raise UserError(_("Nothing to import."))

    def _execute(self, dry_run):
        self.ensure_one()
        self._check_ready()
        self.issue_ids.filtered(lambda i: i.phase in ("dry_run", "import")).unlink()
        importer = MigrationImporter(self)
        result = None
        try:
            with self.env.cr.savepoint():
                result = importer.run()
                if dry_run or result.errors:
                    raise _Rollback()
        except _Rollback:
            self.env.invalidate_all()
        phase = "dry_run" if dry_run else "import"
        issues = [{"severity": "error", "kind": k or "import", "row": r, "message": m}
                  for k, r, m in result.errors]
        issues += [{"severity": "warning", "kind": k or "import", "row": r, "message": m}
                   for k, r, m in result.warnings]
        self._store_issues(phase, issues)
        summary = self._summary(result, dry_run)
        if dry_run or result.errors:
            self.write({"import_summary": summary,
                        "state": "checked" if not result.errors else "parsed"})
            return result
        self._store_links(result)
        self.write({
            "state": "imported", "import_summary": summary,
            "opening_move_id": result.opening_move_id,
            "journal_id": self.journal_id.id or result.journal_id,
            "difference_account_id": self.difference_account_id.id or result.difference_account_id,
            "created_account_ids": [(6, 0, result.created["account.account"])],
            "created_partner_ids": [(6, 0, result.created["res.partner"])],
            "created_product_ids": [(6, 0, result.created["product.template"])],
            "created_journal_ids": [(6, 0, result.created["account.journal"])],
        })
        self.message_post(body=Markup("<br/>").join([escape(_("Migration imported."))] +
                                                    [escape(line) for line in summary.splitlines()]))
        self.action_tieout()
        return result

    @staticmethod
    def _summary(result, dry_run):
        labels = OrderedDict([
            ("accounts_created", "Accounts created"), ("accounts_linked", "Accounts linked"),
            ("journals_created", "Bank/cash journals created"),
            ("partners_created", "Partners created"), ("partners_linked", "Partners linked"),
            ("products_created", "Products created"), ("products_linked", "Products linked"),
            ("godowns_created", "Godowns created"), ("stock_lines", "Opening stock lines"),
            ("opening_lines", "Opening entry lines"), ("history_moves", "History entries"),
        ])
        head = "Dry run (nothing was saved)" if dry_run else "Import"
        lines = ["%s: %d error(s), %d warning(s)." % (head, len(result.errors), len(result.warnings))]
        lines += ["%s: %d" % (label, result.counts[key]) for key, label in labels.items() if result.counts.get(key)]
        if not dry_run and result.errors:
            lines.append("Nothing was saved because of the errors.")
        return "\n".join(lines)

    def _store_links(self, result):
        for ledger in self.ledger_ids:
            link = result.ledger_links.get(ledger.id)
            if link:
                ledger.write({"account_id": link["account_id"], "partner_id": link.get("partner_id") or False,
                              "action": link["action"]})
        for item in self.item_ids:
            link = result.item_links.get(item.id)
            if link:
                item.write({"product_tmpl_id": link["product_tmpl_id"], "action": link["action"]})
        by_move = {}
        for line_id, move_id in result.line_moves.items():
            by_move.setdefault(move_id, []).append(line_id)
        for move_id, line_ids in by_move.items():
            self.env["mig.voucher.line"].browse(line_ids).write({"move_id": move_id})

    def action_dry_run(self):
        for batch in self:
            batch._execute(dry_run=True)
        return True

    def action_import(self):
        for batch in self:
            if batch.state != "checked":
                raise UserError(_("Run a dry run without errors before importing."))
            batch._execute(dry_run=False)
        return True

    def action_reset_import(self):
        """Delete the entries this batch posted and the records it created, where unused."""
        for batch in self:
            moves = batch.move_ids
            moves.filtered(lambda m: m.state == "posted").button_draft()
            moves.with_context(force_delete=True).unlink()
            problems = []
            for records in (batch.created_journal_ids, batch.created_product_ids,
                            batch.created_partner_ids, batch.created_account_ids):
                for record in records:
                    try:
                        with self.env.cr.savepoint():
                            record.unlink()
                    except Exception as exc:  # pylint: disable=broad-except
                        problems.append("%s: %s" % (record.display_name, exc))
            batch.ledger_ids.write({"account_id": False, "partner_id": False, "action": False})
            batch.item_ids.write({"product_tmpl_id": False, "action": False})
            batch.tieout_line_ids.unlink()
            batch.write({"state": "parsed", "opening_move_id": False, "tieout_done": False,
                         "signoff_user_id": False, "signoff_date": False, "tieout_xlsx": False})
            lines = [_("Import reset: journal entries deleted.")]
            if problems:
                lines += [_("Kept because they are used elsewhere:")] + problems[:30]
            batch.message_post(body=Markup("<br/>").join(escape(line) for line in lines))
        return True

    # --------------------------------------------------------------- tie-out
    def _tieout_date(self):
        return self.tieout_date or max(self.voucher_line_ids.mapped("date") or [self.cutover_date])

    def action_tieout(self):
        """Compare every source ledger's closing balance with Odoo at the tie-out date."""
        MoveLine = self.env["account.move.line"]
        for batch in self:
            if batch.state not in ("imported", "signed"):
                raise UserError(_("Import the batch before building the tie-out."))
            rounding = batch.currency_id.rounding
            date = batch._tieout_date()
            base = [("company_id", "=", batch.company_id.id), ("parent_state", "=", "posted"),
                    ("date", "<=", date)]
            has_source_closing = any(batch.ledger_ids.mapped("has_closing"))
            groups = OrderedDict()
            for ledger in batch.ledger_ids.sorted(lambda l: (l.kind != "account", l.code or "", l.name)):
                if ledger.kind != "account" and not ledger.has_closing:
                    continue  # covered by its control account (Zoho) or no figure to compare
                if ledger.kind == "account":
                    key = ("account", ledger.account_id.id)
                else:
                    key = ("party", ledger.partner_id.id)
                groups.setdefault(key, []).append(ledger)
            account_ids = [k[1] for k in groups if k[0] == "account" and k[1]]
            partner_ids = [k[1] for k in groups if k[0] == "party" and k[1]]
            account_sums = read_group_sum(MoveLine, base + [("account_id", "in", account_ids)],
                                          "account_id", "balance") if account_ids else {}
            partner_sums = read_group_sum(MoveLine, base + [
                ("partner_id", "in", partner_ids),
                ("account_id.account_type", "in", ("asset_receivable", "liability_payable"))],
                "partner_id", "balance") if partner_ids else {}
            vals_list = []
            for sequence, ((kind, target_id), ledgers) in enumerate(groups.items()):
                if all(l.has_closing for l in ledgers):
                    source = sum(l.closing_balance for l in ledgers)
                    has_source = True
                elif not has_source_closing:
                    source = sum(l.opening_balance + l.txn_total for l in ledgers)
                    has_source = True
                else:
                    source, has_source = 0.0, False
                if not target_id:
                    status, odoo, target = "missing", 0.0, ""
                else:
                    if kind == "account":
                        odoo = account_sums.get(target_id, 0.0)
                        record = self.env["account.account"].browse(target_id)
                        target = "%s %s" % (record.code, record.name)
                    else:
                        odoo = partner_sums.get(target_id, 0.0)
                        target = self.env["res.partner"].browse(target_id).display_name
                    if not has_source:
                        status = "no_source"
                    elif float_is_zero(odoo - source, precision_rounding=rounding):
                        status = "ok"
                    else:
                        status = "diff"
                note = False
                if len(ledgers) > 1:
                    note = _("%d source ledgers share this Odoo %s") % (
                        len(ledgers), _("account") if kind == "account" else _("partner"))
                elif not has_source_closing and has_source:
                    note = _("Source closing computed as opening + transactions (no closing trial balance).")
                vals_list.append({
                    "batch_id": batch.id, "sequence": sequence,
                    "name": ", ".join(l.name for l in ledgers),
                    "code": ledgers[0].code or False, "kind": kind,
                    "account_type": ledgers[0].account_type,
                    "target": target, "source_balance": source if has_source else 0.0,
                    "odoo_balance": odoo, "difference": (odoo - source) if has_source else 0.0,
                    "status": status, "note": note,
                })
            batch.tieout_line_ids.unlink()
            self.env["mig.tieout.line"].create(vals_list)
            batch.write({"tieout_done": True, "tieout_date": date})
            batch._build_xlsx()
        return True

    def _build_xlsx(self):
        import xlsxwriter
        self.ensure_one()
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {"in_memory": True})
        bold = book.add_format({"bold": True})
        head = book.add_format({"bold": True, "bg_color": "#1F3A5F", "font_color": "#FFFFFF", "border": 1})
        money = book.add_format({"num_format": "#,##0.00;[Red]-#,##0.00"})
        money_bold = book.add_format({"num_format": "#,##0.00;[Red]-#,##0.00", "bold": True})
        bad = book.add_format({"font_color": "#B00020", "bold": True})
        good = book.add_format({"font_color": "#1B7F3B"})
        status_labels = dict(self.env["mig.tieout.line"]._fields["status"].selection)
        kind_labels = dict(self.env["mig.tieout.line"]._fields["kind"].selection)

        sheet = book.add_worksheet("Summary")
        sheet.set_column(0, 0, 30)
        sheet.set_column(1, 1, 50)
        rows = [
            ("Migration tie-out", self.name), ("Company", self.company_id.name),
            ("Source", dict(SOURCE_SELECTION)[self.source]),
            ("Cut-over date", str(self.cutover_date)), ("Tie-out date", str(self.tieout_date or "")),
            ("Ledgers compared", len(self.tieout_line_ids)), ("Matching", self.tieout_ok_count),
            ("Differences / missing", self.tieout_diff_count),
            ("Signed off by", self.signoff_user_id.name or ""),
            ("Signed off on", fields.Datetime.to_string(self.signoff_date) if self.signoff_date else ""),
            ("Sign-off note", self.signoff_note or ""),
        ]
        for r, (label, value) in enumerate(rows):
            sheet.write(r, 0, label, bold)
            sheet.write(r, 1, value)
        if self.import_summary:
            sheet.write(len(rows) + 1, 0, "Import summary", bold)
            for i, text in enumerate(self.import_summary.splitlines()):
                sheet.write(len(rows) + 2 + i, 1, text)

        sheet = book.add_worksheet("Tie-out")
        headers = ["Code", "Source ledger(s)", "Kind", "Odoo account / partner", "Source closing (Dr+)",
                   "Odoo balance (Dr+)", "Difference", "Status", "Note"]
        widths = [10, 40, 10, 40, 20, 20, 16, 18, 50]
        for c, (title, width) in enumerate(zip(headers, widths)):
            sheet.write(0, c, title, head)
            sheet.set_column(c, c, width)
        r = 0
        for r, line in enumerate(self.tieout_line_ids, start=1):
            sheet.write(r, 0, line.code or "")
            sheet.write(r, 1, line.name)
            sheet.write(r, 2, kind_labels.get(line.kind, ""))
            sheet.write(r, 3, line.target or "")
            if line.status != "no_source":
                sheet.write_number(r, 4, line.source_balance, money)
            sheet.write_number(r, 5, line.odoo_balance, money)
            sheet.write_number(r, 6, line.difference, money)
            sheet.write(r, 7, status_labels[line.status], good if line.status == "ok" else bad)
            sheet.write(r, 8, line.note or "")
        sheet.write(r + 2, 1, "Total", bold)
        sheet.write_number(r + 2, 4, self.tieout_source_total, money_bold)
        sheet.write_number(r + 2, 5, self.tieout_odoo_total, money_bold)
        sheet.freeze_panes(1, 0)
        sheet.autofilter(0, 0, max(r, 1), len(headers) - 1)

        sheet = book.add_worksheet("Issues")
        for c, title in enumerate(["Phase", "Severity", "Area", "Row", "Message"]):
            sheet.write(0, c, title, head)
        sheet.set_column(4, 4, 100)
        phase_labels = dict(self.env["mig.issue"]._fields["phase"].selection)
        area_labels = dict(self.env["mig.issue"]._fields["kind"].selection)
        for r, issue in enumerate(self.issue_ids, start=1):
            sheet.write(r, 0, phase_labels.get(issue.phase, ""))
            sheet.write(r, 1, issue.severity)
            sheet.write(r, 2, area_labels.get(issue.kind, "") if issue.kind else "")
            sheet.write(r, 3, issue.row or "")
            sheet.write(r, 4, issue.message)
        book.close()
        self.write({
            "tieout_xlsx": binary_value(output.getvalue()),
            "tieout_xlsx_name": "tie-out-%s.xlsx" % norm(self.name)[:40],
        })

    def action_download_xlsx(self):
        self.ensure_one()
        if not self.tieout_done:
            self.action_tieout()
        else:
            self._build_xlsx()
        return {
            "type": "ir.actions.act_url", "target": "self",
            "url": "/web/content/mig.batch/%d/tieout_xlsx/%s?download=true" % (self.id, self.tieout_xlsx_name),
        }

    def action_print_tieout(self):
        self.ensure_one()
        if not self.tieout_done:
            self.action_tieout()
        return self.env.ref("busy_zoho_migration_kit.action_report_tieout").report_action(self)

    def action_sign_off(self):
        for batch in self:
            if batch.state != "imported":
                raise UserError(_("Only an imported batch can be signed off."))
            if not batch.tieout_done:
                batch.action_tieout()
            if batch.tieout_diff_count and not (batch.signoff_note or "").strip():
                raise UserError(_("The tie-out shows %d difference(s). Explain them in the sign-off "
                                  "note before signing off.") % batch.tieout_diff_count)
            batch.write({"state": "signed", "signoff_user_id": self.env.user.id,
                         "signoff_date": fields.Datetime.now()})
            batch._build_xlsx()
            batch.message_post(body=_("Migration signed off by %s.") % self.env.user.name)
        return True

    def action_reopen(self):
        self.filtered(lambda b: b.state == "signed").write(
            {"state": "imported", "signoff_user_id": False, "signoff_date": False})
        return True

    def action_view_moves(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window", "name": _("Migration Entries"), "res_model": "account.move",
            "view_mode": "list,form", "domain": [("mig_batch_id", "=", self.id)],
            "context": {"create": False},
        }
