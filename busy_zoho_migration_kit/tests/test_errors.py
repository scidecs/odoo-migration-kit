# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import MigrationCase

ACCOUNTS = """Name,Group,Op. Bal.,Dr/Cr
Cash,Cash-in-hand,1000.00,Dr
Capital,Capital Account,1000.00,Cr
Sales,Sale,,
"""


@tagged("post_install", "-at_install")
class TestErrors(MigrationCase):

    def test_unbalanced_voucher_and_unknown_ledger_block_import(self):
        day_book = """Date,Vch No,Type,Account,Debit,Credit
02-04-2026,1,Sales,Cash,500,
,,,Sales,,400
03-04-2026,2,Sales,Debtors Unknown,100,
,,,Sales,,100
"""
        batch = self.make_batch("busy", {"accounts": ACCOUNTS, "transactions": day_book})
        batch.action_parse()
        errors = " | ".join(self.errors(batch))
        self.assertIn("does not balance", errors)
        self.assertIn("Debtors Unknown", errors)
        with self.assertRaises(UserError):
            batch.action_dry_run()

    def test_missing_column_then_column_mapping(self):
        accounts = """Ledger Title,Kind Of Group,Op. Bal.,Dr/Cr
Cash,Cash-in-hand,1000.00,Dr
Capital,Capital Account,1000.00,Cr
"""
        batch = self.make_batch("busy", {"accounts": accounts})
        batch.action_parse()
        self.assertTrue(self.errors(batch))
        maps = batch.column_map_ids.filtered(lambda m: m.kind == "accounts")
        maps.filtered(lambda m: m.field_name == "name").header = "Ledger Title"
        maps.filtered(lambda m: m.field_name == "group").header = "Kind Of Group"
        batch.action_parse()
        self.assertFalse(self.errors(batch), self.errors(batch))
        self.assertEqual(sorted(batch.ledger_ids.mapped("name")), ["Capital", "Cash"])

    def test_unmapped_group_and_manual_type(self):
        accounts = ACCOUNTS + "Mystery Ledger,Odd Things,0,\n"
        batch = self.make_batch("busy", {"accounts": accounts})
        batch.action_parse()
        self.assertTrue(any("Odd Things" in e for e in self.errors(batch)))
        with self.assertRaises(UserError):
            batch.action_dry_run()
        batch.ledger_ids.filtered(lambda l: l.name == "Mystery Ledger").account_type = "expense"
        batch.action_dry_run()
        self.assertEqual(batch.state, "checked")

    def test_invalid_gstin_is_a_warning(self):
        accounts = ACCOUNTS + "Bad Gst Party,Sundry Debtors,0,,27ABCDE1234F1Z9\n"
        accounts = accounts.replace("Name,Group,Op. Bal.,Dr/Cr", "Name,Group,Op. Bal.,Dr/Cr,GSTIN")
        batch = self.make_batch("busy", {"accounts": accounts})
        batch.action_parse()
        self.assertFalse(self.errors(batch))
        self.assertTrue(batch.issue_ids.filtered(lambda i: "GSTIN" in i.message and i.severity == "warning"))
        batch.action_dry_run()
        batch.action_import()
        partner = batch.ledger_ids.filtered(lambda l: l.name == "Bad Gst Party").partner_id
        self.assertFalse(partner.vat)

    def test_tieout_difference_needs_a_note(self):
        closing = """Particulars,Debit,Credit
Cash,1250.00,
Capital,,1000.00
"""
        batch = self.make_batch("busy", {"accounts": ACCOUNTS, "closing_tb": closing})
        batch.action_parse()
        batch.action_dry_run()
        batch.action_import()
        cash = batch.tieout_line_ids.filtered(lambda l: l.name == "Cash")
        self.assertEqual(cash.status, "diff")
        self.assertAlmostEqual(cash.difference, -250)
        self.assertEqual(batch.tieout_diff_count, 1)
        with self.assertRaises(UserError):
            batch.action_sign_off()
        batch.signoff_note = "Cash difference is a receipt entered in Busy after the export."
        batch.action_sign_off()
        self.assertEqual(batch.state, "signed")

    def test_unbalanced_opening_goes_to_difference_account(self):
        accounts = """Name,Group,Op. Bal.,Dr/Cr
Cash,Cash-in-hand,1500.00,Dr
Capital,Capital Account,1000.00,Cr
"""
        batch = self.make_batch("busy", {"accounts": accounts})
        batch.action_parse()
        self.assertTrue(any("do not balance" in m for m in batch.issue_ids.mapped("message")))
        batch.action_dry_run()
        batch.action_import()
        diff_line = batch.opening_move_id.line_ids.filtered(
            lambda l: l.account_id == batch.difference_account_id)
        self.assertAlmostEqual(diff_line.credit, 500)
