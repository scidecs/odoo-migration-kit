# -*- coding: utf-8 -*-
from odoo import api, fields, models

from ..services.parsing import norm
from .compat import sql_constraints
from .constants import ACCOUNT_TYPE_SELECTION, GROUP_KEYWORDS, MAP_SOURCE_SELECTION


class MigGroupMap(models.Model):
    """Source group (Busy group, Zoho Books account type) → Odoo account type."""
    _name = "mig.group.map"
    _description = "Migration: Source Group → Odoo Account Type"
    _order = "source, sequence, group_name"

    sequence = fields.Integer(default=10)
    source = fields.Selection(MAP_SOURCE_SELECTION, required=True, default="any")
    group_name = fields.Char(
        string="Source Group", required=True,
        help="Group or account type exactly as it appears in the export, e.g. 'Sundry Debtors' "
             "(Busy) or 'Other Current Asset' (Zoho Books). Matching ignores case and punctuation.")
    account_type = fields.Selection(ACCOUNT_TYPE_SELECTION, string="Odoo Account Type", required=True)
    note = fields.Char()

    sql_constraints(
        locals(),
        ("source_group_uniq", "UNIQUE(source, group_name)",
         "This group is already mapped for this source."),
    )

    @api.model
    def resolve(self, source, group_name):
        """Return ``(account_type, how)``; ``how`` is 'map', 'guess' or False (unknown)."""
        key = norm(group_name)
        if not key:
            return False, False
        candidates = self.search([("source", "in", (source, "any"))])
        exact = candidates.filtered(lambda m: norm(m.group_name) == key)
        if exact:
            specific = exact.filtered(lambda m: m.source == source)
            return (specific or exact)[0].account_type, "map"
        text = str(group_name).lower()
        for keyword, account_type in GROUP_KEYWORDS:
            if keyword in text:
                return account_type, "guess"
        return False, False

    @api.model
    def known_group_keys(self, source):
        return {norm(m.group_name) for m in self.search([("source", "in", (source, "any"))])}
