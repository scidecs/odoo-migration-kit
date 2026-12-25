# -*- coding: utf-8 -*-
{
    "name": "Busy & Zoho Migration Kit",
    "summary": "Free one-time migration from Busy and Zoho Books exports into Odoo: chart of accounts, "
               "parties, items, opening balances and history, with a signed ledger tie-out report",
    "description": """
One-time migration kit: Busy and Zoho Books to Odoo
====================================================
Move an Indian company's books into Odoo from the export files of Busy accounting software
or Zoho Books, then prove the numbers match.

* Upload the account list, parties, items, trial balances and day book / account transactions
  (CSV or Excel). Title rows, Indian digit grouping and Dr/Cr suffixes are handled.
* Preview with an error list before anything is written, and map unknown columns.
* Map source groups (Busy groups, Zoho account types) to Odoo account types.
* Dry run: the full import is executed and rolled back, so every error shows up first.
* Import accounts, customers and vendors (GSTIN, state), products (unit, HSN), godowns and
  opening stock, one opening entry and the transaction history as journal entries.
* Tie-out report in PDF and Excel: each ledger's closing balance in the source against Odoo,
  with a sign-off block for the accountant.

Still running Tally? Use the free "Odoo Tally Integration" connector by Scidecs instead.
""",
    "version": "19.0.1.1.2",
    "category": "Accounting",
    "author": "Scidecs",
    "maintainer": "Scidecs",
    "website": "https://www.scidecs.com/contact?source=odoo-store-migration",
    "support": "hello@scidecs.com",
    "license": "LGPL-3",
    "depends": ["account", "product", "mail"],
    "external_dependencies": {"python": ["openpyxl", "xlsxwriter"]},
    "data": [
        "security/mig_security.xml",
        "security/ir.model.access.csv",
        "data/mig_group_map_data.xml",
        "report/tieout_report.xml",
        "views/mig_group_map_views.xml",
        "views/mig_batch_views.xml",
        "views/mig_menus.xml",
        "data/scidecs_usage_data.xml",
    ],
    "images": ["static/description/cover.png"],
    "application": True,
    "installable": True,
    "auto_install": False,
}
