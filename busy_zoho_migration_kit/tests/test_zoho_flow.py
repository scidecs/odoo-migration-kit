# -*- coding: utf-8 -*-
from odoo.tests import tagged

from .common import MigrationCase

ZOHO_FILES = {
    "accounts": "zoho_chart_of_accounts.csv",
    "parties": "zoho_contacts.csv",
    "items": "zoho_items.csv",
    "opening_tb": "zoho_trial_balance_opening.csv",
    "closing_tb": "zoho_trial_balance_closing.csv",
    "transactions": "zoho_account_transactions.csv",
}


@tagged("post_install", "-at_install")
class TestZohoFlow(MigrationCase):

    def test_zoho_end_to_end(self):
        batch = self.make_batch("zoho", ZOHO_FILES)
        batch.action_parse()
        self.assertFalse(self.errors(batch), self.errors(batch))
        self.assertFalse(batch.issue_ids, batch.issue_ids.mapped("message"))
        ar = batch.ledger_ids.filtered(lambda l: l.name == "Accounts Receivable")
        self.assertEqual((ar.kind, ar.account_type), ("account", "asset_receivable"))
        green = batch.ledger_ids.filtered(lambda l: l.name == "Green Basket Retail")
        self.assertEqual((green.kind, green.opening_balance), ("customer", 35000))
        hill = batch.ledger_ids.filtered(lambda l: l.name == "Hill Farms Producer Co")
        self.assertEqual((hill.kind, hill.opening_balance), ("vendor", -20000))
        self.assertEqual(batch.voucher_count, 4)

        batch.action_dry_run()
        self.assertEqual(batch.state, "checked", self.errors(batch))
        batch.action_import()
        self.assertEqual(batch.state, "imported", self.errors(batch))

        # Customers carry Zoho's receivable control account, with per-customer openings.
        self.assertEqual(green.partner_id.property_account_receivable_id, ar.account_id)
        self.assertEqual(hill.partner_id.property_account_payable_id,
                         batch.ledger_ids.filtered(lambda l: l.name == "Accounts Payable").account_id)
        opening = batch.opening_move_id
        green_line = opening.line_ids.filtered(lambda l: l.partner_id == green.partner_id)
        self.assertAlmostEqual(green_line.debit, 35000)
        self.assertFalse(opening.line_ids.filtered(
            lambda l: l.account_id == ar.account_id and not l.partner_id),
            "the AR control opening is fully explained by the customers")

        bad = batch.tieout_line_ids.filtered(lambda l: l.status != "ok")
        self.assertFalse(bad, [(l.name, l.source_balance, l.odoo_balance, l.status) for l in bad])
        ar_line = batch.tieout_line_ids.filtered(lambda l: l.name == "Accounts Receivable")
        self.assertAlmostEqual(ar_line.odoo_balance, 36800)
        product = batch.item_ids.filtered(lambda i: i.code == "COC1L").product_tmpl_id
        self.assertEqual(product.uom_id.name, "L")
        self.assertEqual(product.list_price, 420)
