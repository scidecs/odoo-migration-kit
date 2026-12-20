# -*- coding: utf-8 -*-
from odoo import fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    mig_batch_id = fields.Many2one(
        "mig.batch", string="Migration Batch", index="btree_not_null", copy=False,
        readonly=True, ondelete="set null",
        help="Set on the opening entry and history entries created by the migration kit.")
