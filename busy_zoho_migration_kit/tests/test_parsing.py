# -*- coding: utf-8 -*-
import datetime

from odoo.tests import tagged
from odoo.tests.common import BaseCase

from ..services import parsing
from ..services.reader import detect_header, read_rows
from ..services.profiles import PROFILES
from .common import sample


@tagged("post_install", "-at_install")
class TestParsing(BaseCase):

    def test_amounts(self):
        self.assertEqual(parsing.parse_amount("1,23,456.50 Dr"), (123456.5, "dr"))
        self.assertEqual(parsing.parse_amount("Cr 500"), (500.0, "cr"))
        self.assertEqual(parsing.parse_amount("(1,200.00)"), (-1200.0, None))
        self.assertEqual(parsing.parse_amount("₹ 2,000"), (2000.0, None))
        self.assertEqual(parsing.parse_amount("Rs. 75"), (75.0, None))
        self.assertEqual(parsing.parse_amount(""), (None, None))
        self.assertEqual(parsing.parse_amount(12.5), (12.5, None))
        with self.assertRaises(ValueError):
            parsing.parse_amount("twelve")

    def test_signed(self):
        self.assertEqual(parsing.signed_from("5,000.00", "Cr"), -5000.0)
        self.assertEqual(parsing.signed_from("5,000.00 Dr"), 5000.0)
        self.assertEqual(parsing.signed_from(None, None, "", "300"), -300.0)
        self.assertEqual(parsing.signed_from("400", default_sign=-1), -400.0)
        self.assertIsNone(parsing.signed_from(None, None, None, None))

    def test_dates(self):
        expected = datetime.date(2026, 4, 5)
        for text in ("05-04-2026", "05/04/2026", "2026-04-05", "05-Apr-2026", "5 Apr 2026", "05.04.2026"):
            self.assertEqual(parsing.parse_date(text), expected, text)
        self.assertEqual(parsing.parse_date("04/05/2026", dayfirst=False), expected)
        self.assertEqual(parsing.parse_date(46117), datetime.date(2026, 4, 5))
        with self.assertRaises(ValueError):
            parsing.parse_date("not a date")

    def test_gstin(self):
        good = parsing.gstin_with_checksum("27AAPFP1234C1Z")
        self.assertEqual(parsing.check_gstin(good.lower()), (good, None))
        bad = good[:-1] + ("A" if good[-1] != "A" else "B")
        self.assertIn("check digit", parsing.check_gstin(bad)[1])
        self.assertIn("format", parsing.check_gstin("27ABC")[1])

    def test_header_detection_skips_title_rows(self):
        rows = read_rows(sample("busy_account_list.csv"), "busy_account_list.csv")
        index, mapping, _cells = detect_header(rows, PROFILES["accounts"])
        self.assertEqual(index, 3)
        self.assertEqual(mapping["name"], 0)
        self.assertEqual(mapping["group"], 1)
        self.assertEqual(mapping["opening"], 2)
        self.assertEqual(mapping["opening_drcr"], 3)

    def test_xlsx_reader(self):
        rows = read_rows(sample("busy_item_list.xlsx"), "busy_item_list.xlsx")
        index, mapping, _cells = detect_header(rows, PROFILES["items"])
        self.assertEqual(index, 2)
        self.assertEqual(rows[index + 1][mapping["name"]], "MS Angle 40x40")
        self.assertIn("opening_qty", mapping)

    def test_override_wins(self):
        rows = [["Ledger Title", "Kind Of Group", "Money"], ["Cash", "Cash-in-hand", "10"]]
        index, mapping, _ = detect_header(rows, PROFILES["accounts"],
                                          {"name": "Ledger Title", "group": "Kind Of Group"})
        self.assertEqual((index, mapping["name"], mapping["group"]), (0, 0, 1))
