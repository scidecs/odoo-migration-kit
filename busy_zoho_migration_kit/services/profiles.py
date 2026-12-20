# -*- coding: utf-8 -*-
"""Column names the kit recognises in each kind of export file.

Headers are compared after lower-casing and dropping everything but letters and digits,
so 'Op. Bal.' and 'op bal' are the same. The lists cover the column names Busy and
Zoho Books use in their report and module exports, plus common variants; any other
header can be mapped by the user on the batch's *Column mapping* tab.
Order matters: a column is given to the first field that claims it.
"""

PARTY_FIELDS = {
    "gstin": ["gstin", "gstin/uin", "gst no", "gst number", "gstin no", "gstn",
              "gst identification number (gstin)", "gst identification number", "gst in"],
    "pan": ["pan", "pan no", "pan number", "it pan", "income tax pan"],
    "email": ["email", "e-mail", "email id", "emailid", "email address"],
    "phone": ["phone", "phone no", "telephone", "tel", "work phone", "phone number"],
    "mobile": ["mobile", "mobile no", "mobilephone", "mobile phone", "mobile number", "cell"],
    "street": ["address", "address 1", "address line 1", "billing address", "billing street",
               "street", "address1"],
    "street2": ["address 2", "address line 2", "billing street2", "billing address 2", "address2"],
    "city": ["city", "billing city", "station", "town"],
    "state": ["state", "billing state", "state name"],
    "zip": ["pin", "pincode", "pin code", "zip", "zip code", "billing code", "postal code",
            "billing zip"],
}

PROFILES = {
    "accounts": dict({
        "name": ["account name", "name", "ledger name", "ledger", "account", "particulars",
                 "account head"],
        "code": ["account code", "code", "ledger code", "acc code", "alias", "account number"],
        "group": ["group", "account group", "group name", "under", "account type", "parent group"],
        "parent": ["parent account", "parent"],
        "opening": ["opening balance", "op bal", "op balance", "opening bal", "opening",
                    "op. bal.", "opening balance (rs.)"],
        "opening_drcr": ["dr/cr", "drcr", "op dr/cr", "op bal dr/cr", "opening dr/cr",
                         "opening balance type", "balance type", "dr or cr"],
        "opening_debit": ["opening debit", "op debit", "opening dr", "op dr", "opening balance debit"],
        "opening_credit": ["opening credit", "op credit", "opening cr", "op cr",
                           "opening balance credit"],
        "closing": ["closing balance", "cl bal", "closing bal", "closing", "current balance"],
        "closing_drcr": ["closing dr/cr", "cl dr/cr", "closing balance type"],
        "closing_debit": ["closing debit", "cl debit", "closing dr"],
        "closing_credit": ["closing credit", "cl credit", "closing cr"],
        "status": ["account status", "status"],
    }, **PARTY_FIELDS),
    "parties": dict({
        "name": ["display name", "name", "party name", "contact name", "customer name",
                 "vendor name", "account name", "ledger name", "ledger", "particulars"],
        "company_name": ["company name"],
        "kind": ["contact type", "party type", "type", "customer/vendor", "category"],
        "group": ["group", "account group", "under"],
        "opening": ["opening balance", "op bal", "op balance", "opening bal", "opening"],
        "opening_drcr": ["dr/cr", "drcr", "op dr/cr", "opening balance type", "balance type"],
        "opening_debit": ["opening debit", "op debit", "opening dr"],
        "opening_credit": ["opening credit", "op credit", "opening cr"],
        "closing": ["closing balance", "cl bal", "outstanding", "balance"],
        "closing_drcr": ["closing dr/cr", "cl dr/cr"],
        "status": ["status", "contact status"],
    }, **PARTY_FIELDS),
    "items": {
        "name": ["item name", "name", "product name", "stock item", "item", "particulars",
                 "item description"],
        "code": ["sku", "item code", "code", "alias", "product code", "part no", "part number"],
        "uom": ["unit", "uom", "usage unit", "units", "main unit", "unit name", "unit of measure"],
        "hsn": ["hsn/sac", "hsn", "hsn code", "hsn/sac code", "hsn sac", "sac", "hsn/sac code no"],
        "group": ["item group", "stock group", "group", "category", "product category",
                  "category name"],
        "sale_price": ["selling price", "sale price", "sales price", "sales rate", "rate",
                       "sale rate", "price"],
        "cost": ["purchase rate", "purchase price", "purc price", "purc. price", "cost price",
                 "cost", "purchase rate (rs.)"],
        "opening_qty": ["opening stock", "op stock", "opening qty", "opening quantity", "op qty",
                        "op. stock", "opening stock qty", "stock on hand", "quantity"],
        "opening_value": ["opening value", "op value", "op. value", "opening stock value",
                          "opening stock amount"],
        "godown": ["godown", "location", "warehouse", "material centre", "mc", "warehouse name"],
        "status": ["status", "item status"],
    },
    "trial_balance": {
        "name": ["account", "account name", "particulars", "ledger", "ledger name", "name"],
        "code": ["account code", "code"],
        "group": ["group", "account group", "under", "account type"],
        "debit": ["net debit", "debit", "closing debit", "dr", "debit amount", "debit balance",
                  "closing balance debit", "debit (rs.)"],
        "credit": ["net credit", "credit", "closing credit", "cr", "credit amount",
                   "credit balance", "closing balance credit", "credit (rs.)"],
        "balance": ["closing balance", "balance", "net balance", "amount"],
        "drcr": ["dr/cr", "drcr", "balance type"],
    },
    "transactions": {
        "date": ["date", "voucher date", "vch date", "transaction date", "entry date"],
        "number": ["voucher no", "vch no", "vch/bill no", "voucher number", "transaction#",
                   "transaction number", "transaction no", "entry no", "journal#",
                   "journal number", "number", "bill no", "vch no."],
        "vtype": ["voucher type", "vch type", "transaction type", "type", "entry type"],
        "ledger": ["account", "ledger", "account name", "ledger name", "particulars"],
        "party": ["contact", "contact name", "customer name", "vendor name", "party", "party name"],
        "debit": ["debit", "dr", "debit amount", "debit (rs.)", "dr amount"],
        "credit": ["credit", "cr", "credit amount", "credit (rs.)", "cr amount"],
        "amount": ["amount", "value"],
        "drcr": ["dr/cr", "drcr"],
        "narration": ["narration", "transaction details", "description", "remarks", "notes",
                      "memo", "reference#", "reference"],
    },
}

REQUIRED = {
    "accounts": ["name", "group"],
    "parties": ["name"],
    "items": ["name"],
    "trial_balance": ["name"],
    "transactions": ["date", "ledger"],
}

# At least one of these amount columns must be present.
REQUIRED_ANY = {
    "trial_balance": ["debit", "credit", "balance"],
    "transactions": ["debit", "credit", "amount"],
}

KIND_LABELS = {
    "accounts": "Chart of accounts / account list",
    "parties": "Parties (customers and vendors)",
    "items": "Items",
    "opening_tb": "Opening trial balance",
    "closing_tb": "Closing trial balance",
    "transactions": "Transactions (day book / account transactions)",
}


def profile_for(kind):
    """Profile of a batch file kind (both trial balance kinds share one profile)."""
    return PROFILES["trial_balance" if kind in ("opening_tb", "closing_tb") else kind]


def required_for(kind):
    key = "trial_balance" if kind in ("opening_tb", "closing_tb") else kind
    return REQUIRED.get(key, []), REQUIRED_ANY.get(key, [])
