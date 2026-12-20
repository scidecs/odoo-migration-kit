# -*- coding: utf-8 -*-
import datetime

from odoo.tests.common import TransactionCase
from odoo.tools.misc import file_open

from ..models.compat import binary_content, binary_value  # noqa: F401

SAMPLES = "busy_zoho_migration_kit/tests/samples/"


def sample(name):
    with file_open(SAMPLES + name, "rb") as handle:
        return handle.read()


class MigrationCase(TransactionCase):
    """Fresh Indian company with a chart of accounts (l10n_in when installed)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        india = cls.env.ref("base.in")
        cls.company = cls.env["res.company"].create({"name": "Migration Kit Test Co", "country_id": india.id})
        cls.env.user.write({"company_ids": [(4, cls.company.id)]})
        cls.env = cls.env(context=dict(cls.env.context, allowed_company_ids=[cls.company.id],
                                       tracking_disable=True))
        cls.has_l10n_in = bool(cls.env["ir.module.module"].search_count(
            [("name", "=", "l10n_in"), ("state", "=", "installed")]))
        cls.env["account.chart.template"].try_loading(
            "in" if cls.has_l10n_in else "generic_coa", company=cls.company, install_demo=False)
        cls.has_stock = "stock.quant" in cls.env

    def make_batch(self, source, files, **vals):
        values = {"name": "Test %s" % source, "source": source, "company_id": self.company.id,
                  "cutover_date": datetime.date(2026, 4, 1)}
        for kind, content in files.items():
            if isinstance(content, str) and content.endswith((".csv", ".xlsx")):
                filename, content = content, sample(content)
            else:
                filename = "%s.csv" % kind
                content = content.encode() if isinstance(content, str) else content
            values["%s_file" % kind] = binary_value(content)
            values["%s_filename" % kind] = filename
        values.update(vals)
        return self.env["mig.batch"].create(values)

    def errors(self, batch, phase=None):
        issues = batch.issue_ids.filtered(lambda i: i.severity == "error")
        if phase:
            issues = issues.filtered(lambda i: i.phase == phase)
        return issues.mapped("message")

    def company_moves(self):
        return self.env["account.move"].search_count([("company_id", "=", self.company.id)])
