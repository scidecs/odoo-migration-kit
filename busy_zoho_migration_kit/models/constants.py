# -*- coding: utf-8 -*-
"""Selections shared by the migration kit models."""

ACCOUNT_TYPE_SELECTION = [
    ("asset_receivable", "Receivable"),
    ("asset_cash", "Bank and Cash"),
    ("asset_current", "Current Assets"),
    ("asset_non_current", "Non-current Assets"),
    ("asset_prepayments", "Prepayments"),
    ("asset_fixed", "Fixed Assets"),
    ("liability_payable", "Payable"),
    ("liability_credit_card", "Credit Card"),
    ("liability_current", "Current Liabilities"),
    ("liability_non_current", "Non-current Liabilities"),
    ("equity", "Equity"),
    ("equity_unaffected", "Current Year Earnings"),
    ("income", "Income"),
    ("income_other", "Other Income"),
    ("expense", "Expenses"),
    ("expense_depreciation", "Depreciation"),
    ("expense_direct_cost", "Cost of Revenue"),
    ("off_balance", "Off-Balance Sheet"),
]

SOURCE_SELECTION = [
    ("busy", "Busy"),
    ("zoho", "Zoho Books"),
]

MAP_SOURCE_SELECTION = [
    ("any", "Any source"),
    ("busy", "Busy"),
    ("zoho", "Zoho Books"),
]

# Sources whose customers and vendors are ledgers in the account list (Tally style).
PARTY_LEDGER_SOURCES = ("busy",)

FILE_KINDS = ["accounts", "parties", "items", "opening_tb", "closing_tb", "transactions"]

# Codes for accounts the kit creates when the source gives none: prefix + 3-digit counter.
CODE_PREFIX = {
    "asset_receivable": "1100", "asset_cash": "1200", "asset_current": "1300",
    "asset_non_current": "1400", "asset_prepayments": "1500", "asset_fixed": "1600",
    "liability_payable": "2100", "liability_credit_card": "2200", "liability_current": "2300",
    "liability_non_current": "2400", "equity": "3100", "equity_unaffected": "3900",
    "income": "4100", "income_other": "4200", "expense_direct_cost": "5100", "expense": "5200",
    "expense_depreciation": "5300", "off_balance": "9100",
}

# Keyword guesses for groups that are not in the mapping table (first match wins).
GROUP_KEYWORDS = [
    ("debtor", "asset_receivable"), ("receivable", "asset_receivable"),
    ("customer", "asset_receivable"),
    ("creditor", "liability_payable"), ("payable", "liability_payable"),
    ("supplier", "liability_payable"), ("vendor", "liability_payable"),
    ("bank o/d", "liability_current"), ("overdraft", "liability_current"),
    ("bank", "asset_cash"), ("cash", "asset_cash"),
    ("duties", "liability_current"), ("tax", "liability_current"),
    ("capital", "equity"), ("reserve", "equity"), ("equity", "equity"),
    ("loan", "liability_non_current"), ("provision", "liability_current"),
    ("liabilit", "liability_current"),
    ("fixed", "asset_fixed"), ("investment", "asset_non_current"),
    ("deposit", "asset_non_current"), ("advance", "asset_current"),
    ("stock", "asset_current"), ("asset", "asset_current"),
    ("sale", "income"), ("income", "income"), ("revenue", "income"),
    ("purchase", "expense_direct_cost"), ("direct", "expense_direct_cost"),
    ("expense", "expense"),
]

UOM_ALIASES = {
    "nos": "Units", "no": "Units", "pcs": "Units", "pc": "Units", "piece": "Units",
    "pieces": "Units", "unit": "Units", "units": "Units", "un": "Units", "each": "Units",
    "ea": "Units", "set": "Units", "sets": "Units", "box": "Units", "bag": "Units",
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g",
    "mtr": "m", "mtrs": "m", "meter": "m", "metre": "m", "meters": "m", "m": "m",
    "cm": "cm", "mm": "mm", "km": "km",
    "ltr": "L", "ltrs": "L", "litre": "L", "liter": "L", "l": "L", "lit": "L",
    "ml": "ml", "dozen": "Dozens", "dozens": "Dozens", "doz": "Dozens", "dz": "Dozens",
    "ton": "t", "tonne": "t", "mt": "t", "tons": "t", "hours": "Hours", "hrs": "Hours",
    "hr": "Hours", "days": "Days", "day": "Days",
}
