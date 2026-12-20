# -*- coding: utf-8 -*-
import io

from odoo.tests import tagged

from .common import MigrationCase, binary_content

BUSY_FILES = {
    "accounts": "busy_account_list.csv",
    "items": "busy_item_list.xlsx",
    "closing_tb": "busy_trial_balance.csv",
    "transactions": "busy_day_book.csv",
}


@tagged("post_install", "-at_install")
class TestBusyFlow(MigrationCase):

    def test_preview_dry_run_import_tieout_signoff(self):
        batch = self.make_batch("busy", BUSY_FILES)
        batch.action_parse()
        self.assertEqual(batch.state, "parsed")
        self.assertFalse(self.errors(batch), self.errors(batch))
        self.assertEqual(batch.ledger_count, 18)
        self.assertEqual(batch.voucher_count, 7)
        self.assertEqual(batch.item_count, 3)
        patel = batch.ledger_ids.filtered(lambda l: l.name == "Patel Electricals")
        self.assertEqual((patel.kind, patel.opening_balance, patel.closing_balance), ("customer", 118000, 77000))
        self.assertEqual(batch.ledger_ids.filtered(lambda l: l.name == "Kaveri Steel Suppliers").kind, "vendor")
        self.assertEqual(batch.ledger_ids.filtered(lambda l: l.name == "Sales GST 18%").account_type, "income")
        self.assertEqual(batch.tieout_date.isoformat(), "2026-04-30")

        # Dry run writes nothing.
        moves_before = self.company_moves()
        accounts_before = self.env["account.account"].search_count([("company_ids", "in", self.company.id)]) \
            if "company_ids" in self.env["account.account"]._fields else 0
        partners_before = self.env["res.partner"].search_count([("name", "=", "Patel Electricals")])
        batch.action_dry_run()
        self.assertEqual(batch.state, "checked", self.errors(batch))
        self.assertIn("Dry run", batch.import_summary)
        self.assertEqual(self.company_moves(), moves_before)
        self.assertEqual(self.env["res.partner"].search_count([("name", "=", "Patel Electricals")]), partners_before)
        if accounts_before:
            self.assertEqual(self.env["account.account"].search_count(
                [("company_ids", "in", self.company.id)]), accounts_before)

        batch.action_import()
        self.assertEqual(batch.state, "imported", self.errors(batch))
        self.assertEqual(batch.move_count, 8)  # opening + 7 vouchers
        opening = batch.opening_move_id
        self.assertEqual(opening.state, "posted")
        self.assertEqual(opening.date.isoformat(), "2026-04-01")
        self.assertAlmostEqual(sum(opening.line_ids.mapped("debit")), 588000)

        partner = patel.partner_id
        self.assertTrue(partner)
        self.assertEqual(partner.city, "Mumbai")
        self.assertTrue(partner.vat and partner.vat.startswith("27"))
        self.assertEqual(partner.state_id.name, "Maharashtra")
        sharma = batch.ledger_ids.filtered(lambda l: l.name == "Sharma Hardware Stores").partner_id
        self.assertEqual(sharma.state_id.name, "Gujarat", "state taken from the GSTIN prefix")
        hdfc = batch.ledger_ids.filtered(lambda l: l.name == "HDFC Bank Current A/c")
        self.assertEqual(hdfc.account_id.account_type, "asset_cash")
        self.assertTrue(self.env["account.journal"].search([("default_account_id", "=", hdfc.account_id.id)]))

        product = batch.item_ids.filtered(lambda i: i.code == "MSA40").product_tmpl_id
        self.assertEqual(product.default_code, "MSA40")
        self.assertEqual(product.uom_id.name, "kg")
        if "l10n_in_hsn_code" in product._fields:
            self.assertEqual(product.l10n_in_hsn_code, "7216")
        if self.has_stock:
            self.assertEqual(product.qty_available, 500)
            pipe = batch.item_ids.filtered(lambda i: i.code == "GIP1").product_tmpl_id
            quant = self.env["stock.quant"].search([("product_id", "=", pipe.product_variant_id.id),
                                                    ("location_id.usage", "=", "internal")])
            self.assertEqual(quant.location_id.name, "Bhiwandi Godown")

        # Tie-out: every ledger matches the Busy closing trial balance.
        self.assertTrue(batch.tieout_done)
        bad = batch.tieout_line_ids.filtered(lambda l: l.status != "ok")
        self.assertFalse(bad, [(l.name, l.source_balance, l.odoo_balance, l.status) for l in bad])
        self.assertEqual(batch.tieout_diff_count, 0)
        line = batch.tieout_line_ids.filtered(lambda l: l.name == "Patel Electricals")
        self.assertAlmostEqual(line.odoo_balance, 77000)
        self.assertAlmostEqual(batch.tieout_source_total, 0.0)

        # Excel and PDF (HTML) outputs.
        action = batch.action_download_xlsx()
        self.assertIn("/web/content/mig.batch/%d/tieout_xlsx" % batch.id, action["url"])
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(binary_content(batch.tieout_xlsx)))
        self.assertEqual(book.sheetnames, ["Summary", "Tie-out", "Issues"])
        names = [row[1].value for row in book["Tie-out"].iter_rows(min_row=2)]
        self.assertIn("Patel Electricals", names)
        html = self.env["ir.actions.report"]._render_qweb_html(
            "busy_zoho_migration_kit.action_report_tieout", batch.ids)[0]
        self.assertIn(b"Patel Electricals", html)
        self.assertIn(b"Accountant", html)

        batch.action_sign_off()
        self.assertEqual(batch.state, "signed")
        self.assertEqual(batch.signoff_user_id, self.env.user)

    def test_reset_import(self):
        batch = self.make_batch("busy", {k: v for k, v in BUSY_FILES.items() if k != "items"})
        batch.action_parse()
        batch.action_dry_run()
        batch.action_import()
        self.assertEqual(batch.state, "imported")
        created_accounts = batch.created_account_ids
        self.assertTrue(created_accounts)
        batch.action_reset_import()
        self.assertEqual(batch.state, "parsed")
        self.assertFalse(batch.move_ids)
        self.assertFalse(created_accounts.exists())
        self.assertFalse(self.env["res.partner"].search([("name", "=", "Kaveri Steel Suppliers")]))
        # It can be imported again.
        batch.action_dry_run()
        batch.action_import()
        self.assertEqual(batch.state, "imported")
        self.assertEqual(batch.tieout_diff_count, 0)

    def test_company_without_warehouse_gets_one(self):
        if "stock.warehouse" not in self.env:
            self.skipTest("Inventory is not installed")
        Warehouse = self.env["stock.warehouse"]
        Warehouse.search([("company_id", "=", self.company.id)]).write({"active": False})
        batch = self.make_batch("busy", BUSY_FILES)
        batch.action_parse()
        batch.action_dry_run()
        self.assertEqual(batch.state, "checked", self.errors(batch))
        self.assertIn("had no warehouse", " ".join(batch.issue_ids.mapped("message")))
        self.assertFalse(Warehouse.search([("company_id", "=", self.company.id)]))  # dry run rolled back
        batch.action_import()
        self.assertEqual(batch.state, "imported", self.errors(batch))
        warehouse = Warehouse.search([("company_id", "=", self.company.id)])
        self.assertEqual(len(warehouse), 1)
        self.assertNotEqual(warehouse.code, "WH", "the archived WH code must not be reused")
