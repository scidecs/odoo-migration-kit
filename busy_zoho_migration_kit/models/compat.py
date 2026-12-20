# -*- coding: utf-8 -*-
"""Small shims so one code base installs on Odoo 18, 19 and 20 (from the Tally connector)."""
from odoo import models, release

ODOO_MAJOR = int(str(release.version_info[0]).split("~")[-1].split(".")[0])

# Odoo 19+ ignores ``_sql_constraints``; ``models.Constraint`` does not exist on 18.
HAS_CONSTRAINT = hasattr(models, "Constraint")


def sql_constraints(namespace, *specs):
    """Declare ``(key, definition, message)`` constraints in a model body."""
    if HAS_CONSTRAINT:
        for key, definition, message in specs:
            namespace["_%s" % key] = models.Constraint(definition, message)
    else:
        namespace["_sql_constraints"] = [tuple(spec) for spec in specs]


def account_company_domain(env, company):
    """Domain restricting ``account.account`` to a company (``company_ids`` since 18)."""
    fields = env["account.account"]._fields
    if "company_ids" in fields:
        return [("company_ids", "in", [company.id])]
    if "company_id" in fields:
        return [("company_id", "=", company.id)]
    return []


def account_company_vals(env, company):
    fields = env["account.account"]._fields
    if "company_ids" in fields:
        return {"company_ids": [(6, 0, [company.id])]}
    if "company_id" in fields:
        return {"company_id": company.id}
    return {}


def read_group_sum(model, domain, groupby, field):
    """``{group_id: sum}`` using ``_read_group`` (tuple API on 17+)."""
    result = {}
    for group, total in model._read_group(domain, [groupby], ["%s:sum" % field]):
        result[group.id if group else False] = total or 0.0
    return result


def binary_content(value):
    """Raw bytes of a Binary field value (base64 bytes up to 19, ``BinaryValue`` on 20)."""
    if not value:
        return b""
    if hasattr(value, "content"):
        return value.content
    import base64
    return base64.b64decode(value)


def binary_value(raw):
    """Value to write into a Binary field: a base64 string is accepted by 18, 19 and 20."""
    import base64
    return base64.b64encode(raw).decode("ascii")
