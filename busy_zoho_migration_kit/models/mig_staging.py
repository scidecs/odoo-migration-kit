# -*- coding: utf-8 -*-
"""Staging records: what the kit read from the export files, before and after import."""
from odoo import api, fields, models

from .constants import ACCOUNT_TYPE_SELECTION

FILE_KIND_SELECTION = [
    ("accounts", "Chart of Accounts"),
    ("parties", "Parties"),
    ("items", "Items"),
    ("opening_tb", "Opening Trial Balance"),
    ("closing_tb", "Closing Trial Balance"),
    ("transactions", "Transactions"),
    ("mapping", "Group Mapping"),
    ("import", "Import"),
    ("tieout", "Tie-out"),
]


class MigLedger(models.Model):
    """One source ledger: a general-ledger account or a party (customer/vendor)."""
    _name = "mig.ledger"
    _description = "Migration: Source Ledger"
    _order = "batch_id, kind, name"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="batch_id.currency_id")
    source = fields.Selection(related="batch_id.source")
    row = fields.Integer(help="Row in the file it was read from.")
    name = fields.Char(required=True)
    code = fields.Char()
    group_name = fields.Char(string="Source Group")
    parent_name = fields.Char(string="Parent Account")
    account_type = fields.Selection(
        ACCOUNT_TYPE_SELECTION, string="Odoo Account Type",
        compute="_compute_account_type", store=True, readonly=False, precompute=True,
        help="From the group mapping; you can override it per ledger.")
    mapping_how = fields.Selection(
        [("map", "Mapped"), ("guess", "Guessed"), ("manual", "Set by hand")],
        compute="_compute_account_type", store=True, readonly=False, precompute=True)
    kind = fields.Selection(
        [("account", "Account"), ("customer", "Customer"), ("vendor", "Vendor")],
        required=True, default="account")
    gstin = fields.Char(string="GSTIN")
    pan = fields.Char(string="PAN")
    email = fields.Char()
    phone = fields.Char()
    mobile = fields.Char()
    street = fields.Char()
    street2 = fields.Char()
    city = fields.Char()
    state_name = fields.Char(string="State")
    zip = fields.Char(string="PIN")
    company_name = fields.Char()
    opening_balance = fields.Monetary(help="Debit positive, credit negative.")
    closing_balance = fields.Monetary(help="Closing balance in the source. Debit positive.")
    has_closing = fields.Boolean(string="Source Closing Given")
    txn_total = fields.Monetary(string="Transactions (net)", help="Net of imported history lines.")
    account_id = fields.Many2one("account.account", string="Odoo Account", readonly=True)
    partner_id = fields.Many2one("res.partner", string="Odoo Partner", readonly=True)
    action = fields.Selection(
        [("create", "Create"), ("link", "Link existing")], readonly=True,
        help="Filled by the dry run / import.")

    @api.depends("group_name", "batch_id.source")
    def _compute_account_type(self):
        Map = self.env["mig.group.map"]
        for ledger in self:
            account_type, how = Map.resolve(ledger.batch_id.source, ledger.group_name)
            ledger.account_type = account_type or False
            ledger.mapping_how = how or False

    @api.onchange("account_type")
    def _onchange_account_type(self):
        if self.account_type:
            self.mapping_how = "manual"

    def write(self, vals):
        res = super().write(vals)
        if "account_type" in vals:
            # A changed type invalidates an earlier dry run.
            self.mapped("batch_id").filtered(lambda b: b.state == "checked").write({"state": "parsed"})
        return res


class MigItem(models.Model):
    _name = "mig.item"
    _description = "Migration: Source Item"
    _order = "batch_id, name"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="batch_id.currency_id")
    row = fields.Integer()
    name = fields.Char(required=True)
    code = fields.Char()
    uom_name = fields.Char(string="Unit")
    hsn = fields.Char(string="HSN/SAC")
    group_name = fields.Char(string="Group")
    sale_price = fields.Float(digits="Product Price")
    cost = fields.Float(digits="Product Price")
    opening_qty = fields.Float(digits="Product Unit of Measure")
    opening_value = fields.Monetary()
    godown = fields.Char()
    product_tmpl_id = fields.Many2one("product.template", string="Odoo Product", readonly=True)
    action = fields.Selection([("create", "Create"), ("link", "Link existing")], readonly=True)


class MigVoucherLine(models.Model):
    _name = "mig.voucher.line"
    _description = "Migration: Transaction Line"
    _order = "batch_id, date, voucher_key, id"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="batch_id.currency_id")
    row = fields.Integer()
    date = fields.Date()
    voucher_type = fields.Char()
    voucher_no = fields.Char(string="Voucher No.")
    voucher_key = fields.Char(index=True)
    ledger_name = fields.Char(string="Ledger")
    party_name = fields.Char(string="Party")
    ledger_id = fields.Many2one("mig.ledger", string="Source Ledger", ondelete="set null")
    party_ledger_id = fields.Many2one("mig.ledger", string="Party Ledger", ondelete="set null")
    debit = fields.Monetary()
    credit = fields.Monetary()
    narration = fields.Char()
    move_id = fields.Many2one("account.move", readonly=True)


class MigIssue(models.Model):
    _name = "mig.issue"
    _description = "Migration: Issue"
    _order = "batch_id, severity, kind, row, id"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    phase = fields.Selection(
        [("preview", "Preview"), ("dry_run", "Dry run"), ("import", "Import")],
        required=True, default="preview")
    severity = fields.Selection([("error", "Error"), ("warning", "Warning")], required=True)
    kind = fields.Selection(FILE_KIND_SELECTION, string="Area")
    row = fields.Integer()
    message = fields.Char(required=True)


class MigColumnMap(models.Model):
    """A user's choice of header for a field the kit did not recognise."""
    _name = "mig.column.map"
    _description = "Migration: Column Mapping"
    _order = "batch_id, kind, field_name"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    kind = fields.Selection(FILE_KIND_SELECTION[:6], required=True)
    field_name = fields.Char(string="Kit Field", required=True)
    header = fields.Char(string="Header in your file",
                         help="Type the column header exactly as it is in the file.")
    detected = fields.Boolean(readonly=True, help="Found automatically.")
    required = fields.Boolean(readonly=True)


class MigTieoutLine(models.Model):
    _name = "mig.tieout.line"
    _description = "Migration: Tie-out Line"
    _order = "batch_id, sequence, id"

    batch_id = fields.Many2one("mig.batch", required=True, ondelete="cascade", index=True)
    currency_id = fields.Many2one(related="batch_id.currency_id")
    sequence = fields.Integer()
    name = fields.Char(string="Source Ledger(s)", required=True)
    code = fields.Char()
    kind = fields.Selection([("account", "Account"), ("party", "Party")])
    account_type = fields.Selection(ACCOUNT_TYPE_SELECTION)
    target = fields.Char(string="Odoo Account / Partner")
    source_balance = fields.Monetary(string="Source Closing")
    odoo_balance = fields.Monetary(string="Odoo Balance")
    difference = fields.Monetary()
    status = fields.Selection(
        [("ok", "Matches"), ("diff", "Difference"), ("no_source", "No source figure"),
         ("missing", "Not in Odoo")], required=True)
    note = fields.Char()
