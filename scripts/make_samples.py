#!/usr/bin/env python3
"""Regenerate the sample export files used by the tests (fictional companies).

Run from the repository root: python3 scripts/make_samples.py
Layouts follow the column names the kit recognises (see services/profiles.py); they are
made-up examples, not copies of real customer files.
"""
import csv
import importlib.util
import os

ROOT = os.path.join(os.path.dirname(__file__), "..", "busy_zoho_migration_kit")
spec = importlib.util.spec_from_file_location("parsing", os.path.join(ROOT, "services", "parsing.py"))
parsing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parsing)
gstin = parsing.gstin_with_checksum
OUT = os.path.join(ROOT, "tests", "samples")


def write_csv(name, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8") as handle:
        csv.writer(handle).writerows(rows)


def inr(value):
    """Format with Indian digit grouping: 118000 -> 1,18,000.00"""
    whole, frac = ("%.2f" % abs(value)).split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return "%s.%s" % (whole, frac)


# ---------------------------------------------------------------- Busy sample
PATEL = gstin("27AAPFP1234C1Z")
SHARMA = gstin("24ABCPS5678D1Z")
KAVERI = gstin("33AADCK4321E1Z")

busy_accounts = [
    # name, group, opening (Dr +), gstin, address, city, state, mobile, email
    ("Capital Account - Ramesh Gupta", "Capital Account", -500000, "", "", "", "", "", ""),
    ("HDFC Bank Current A/c", "Bank Accounts", 320000, "", "", "", "", "", ""),
    ("Cash", "Cash-in-hand", 25000, "", "", "", "", "", ""),
    ("Furniture & Fixtures", "Fixed Assets", 80000, "", "", "", "", "", ""),
    ("Patel Electricals", "Sundry Debtors", 118000, PATEL, "Shop 4, Lamington Road", "Mumbai",
     "Maharashtra", "9820012345", "accounts@patel-electricals.example"),
    ("Sharma Hardware Stores", "Sundry Debtors", 45000, SHARMA, "Relief Road", "Ahmedabad", "", "", ""),
    ("Kaveri Steel Suppliers", "Sundry Creditors", -73000, KAVERI, "Guindy Industrial Estate", "Chennai",
     "Tamil Nadu", "", ""),
    ("Unsecured Loan - Sunita Gupta", "Unsecured Loans", -15000, "", "", "", "", "", ""),
    ("Sales GST 18%", "Sale", 0, "", "", "", "", "", ""),
    ("Purchase GST 18%", "Purchase", 0, "", "", "", "", "", ""),
    ("Output CGST", "Duties & Taxes", 0, "", "", "", "", "", ""),
    ("Output SGST", "Duties & Taxes", 0, "", "", "", "", "", ""),
    ("Input CGST", "Duties & Taxes", 0, "", "", "", "", "", ""),
    ("Input SGST", "Duties & Taxes", 0, "", "", "", "", "", ""),
    ("Salary", "Expenses (Indirect/Admn.)", 0, "", "", "", "", "", ""),
    ("Rent", "Expenses (Indirect/Admn.)", 0, "", "", "", "", "", ""),
    ("Freight Inward", "Expenses (Direct/Mfg.)", 0, "", "", "", "", "", ""),
    ("Interest Received", "Income (Indirect)", 0, "", "", "", "", "", ""),
]
assert sum(a[2] for a in busy_accounts) == 0
rows = [["Shree Ganesh Traders (Sample)"], ["Account List as on 01-04-2026"], [],
        ["Name", "Group", "Op. Bal.", "Dr/Cr", "GSTIN", "Address", "City", "State", "Mobile", "Email"]]
for name, group, opening, g, addr, city, state, mobile, email in busy_accounts:
    rows.append([name, group, inr(opening) if opening else "0.00", "Dr" if opening > 0 else ("Cr" if opening < 0 else ""),
                 g, addr, city, state, mobile, email])
write_csv("busy_account_list.csv", rows)

# Day book: first row of a voucher carries date / type / number; continuation rows are blank.
busy_vouchers = [
    ("05-04-2026", "Sales", "S/001", [("Patel Electricals", 59000, 0), ("Sales GST 18%", 0, 50000),
                                      ("Output CGST", 0, 4500), ("Output SGST", 0, 4500)], "Bill 001"),
    ("08-04-2026", "Purchase", "P/001", [("Purchase GST 18%", 40000, 0), ("Input CGST", 3600, 0),
                                         ("Input SGST", 3600, 0), ("Kaveri Steel Suppliers", 0, 47200)], "KSS/778"),
    ("10-04-2026", "Receipt", "R/001", [("HDFC Bank Current A/c", 100000, 0), ("Patel Electricals", 0, 100000)], "NEFT"),
    ("12-04-2026", "Payment", "PY/001", [("Kaveri Steel Suppliers", 73000, 0), ("HDFC Bank Current A/c", 0, 73000)], "Chq 100231"),
    ("25-04-2026", "Receipt", "R/002", [("HDFC Bank Current A/c", 1200, 0), ("Interest Received", 0, 1200)], "FD interest"),
    ("30-04-2026", "Payment", "PY/002", [("Salary", 30000, 0), ("Rent", 15000, 0), ("Cash", 0, 5000),
                                         ("HDFC Bank Current A/c", 0, 40000)], "April salary and rent"),
    ("30-04-2026", "Journal", "J/001", [("Freight Inward", 2000, 0), ("Cash", 0, 2000)], "Freight on P/001"),
]
rows = [["Shree Ganesh Traders (Sample)"], ["Day Book from 01-04-2026 to 30-04-2026"],
        ["Date", "Vch/Bill No", "Type", "Account", "Debit", "Credit", "Narration"]]
for date, vtype, number, lines, narration in busy_vouchers:
    assert sum(d - c for _n, d, c in lines) == 0
    for index, (ledger, debit, credit) in enumerate(lines):
        first = index == 0
        rows.append([date if first else "", number if first else "", vtype if first else "", ledger,
                     inr(debit) if debit else "", inr(credit) if credit else "", narration if first else ""])
write_csv("busy_day_book.csv", rows)

closing = {a[0]: a[2] for a in busy_accounts}
for _d, _t, _n, lines, _r in busy_vouchers:
    for ledger, debit, credit in lines:
        closing[ledger] += debit - credit
assert sum(closing.values()) == 0
rows = [["Shree Ganesh Traders (Sample)"], ["Trial Balance as on 30-04-2026"], ["Particulars", "Debit", "Credit"]]
for name, _g, *_rest in busy_accounts:
    value = closing[name]
    rows.append([name, inr(value) if value > 0 else "", inr(-value) if value < 0 else ""])
rows.append(["Grand Total", inr(sum(v for v in closing.values() if v > 0)), inr(-sum(v for v in closing.values() if v < 0))])
write_csv("busy_trial_balance.csv", rows)

try:
    import openpyxl
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Item List"
    sheet.append(["Shree Ganesh Traders (Sample)"])
    sheet.append(["Item List"])
    sheet.append(["Name", "Alias", "Group", "Unit", "HSN Code", "Op. Stock", "Op. Value", "Sale Price", "Purc. Price", "Godown"])
    sheet.append(["MS Angle 40x40", "MSA40", "Steel", "Kg", "7216", 500, 31000, 72, 62, "Main Godown"])
    sheet.append(["GI Pipe 1 inch", "GIP1", "Pipes", "Nos", "7306", 120, 54000, 520, 450, "Bhiwandi Godown"])
    sheet.append(["PVC Conduit 20mm", "PVC20", "Electricals", "Mtr", "3917", 0, 0, 18, 12, ""])
    book.save(os.path.join(OUT, "busy_item_list.xlsx"))
except ImportError:
    print("openpyxl missing: busy_item_list.xlsx not regenerated")

# ---------------------------------------------------------------- Zoho sample
GREEN = gstin("29AAICG2345F1Z")
FRESH = gstin("32AABCF6789G1Z")
HILL = gstin("33AAFFH1111H1Z")

zoho_accounts = [
    # name, code, type, opening (Dr +)
    ("Accounts Receivable", "", "Accounts Receivable", 60000),
    ("Accounts Payable", "", "Accounts Payable", -20000),
    ("ICICI Bank Current", "", "Bank", 150000),
    ("Petty Cash", "", "Cash", 5000),
    ("Inventory Asset", "", "Stock", 40000),
    ("Owner's Equity", "", "Equity", -235000),
    ("Sales", "", "Income", 0),
    ("Cost of Goods Sold", "", "Cost Of Goods Sold", 0),
    ("Office Supplies", "", "Expense", 0),
    ("Output CGST", "", "Output Tax", 0),
    ("Output SGST", "", "Output Tax", 0),
    ("Input CGST", "", "Input Tax", 0),
    ("Input SGST", "", "Input Tax", 0),
]
assert sum(a[3] for a in zoho_accounts) == 0
rows = [["Account ID", "Account Name", "Account Code", "Description", "Account Type", "Account Status",
         "Currency", "Parent Account"]]
for i, (name, code, atype, _o) in enumerate(zoho_accounts, start=1):
    rows.append(["4600000000%04d" % i, name, code, "", atype, "Active", "INR", ""])
write_csv("zoho_chart_of_accounts.csv", rows)

write_csv("zoho_contacts.csv", [
    ["Display Name", "Company Name", "Contact Type", "EmailID", "MobilePhone",
     "GST Identification Number (GSTIN)", "Billing City", "Billing State", "Opening Balance"],
    ["Green Basket Retail", "Green Basket Retail Pvt Ltd", "customer", "ap@greenbasket.example", "9845000001",
     GREEN, "Bengaluru", "Karnataka", "35000.00"],
    ["FreshMart Kochi", "FreshMart Kochi LLP", "customer", "", "", FRESH, "Kochi", "Kerala", "25000.00"],
    ["Hill Farms Producer Co", "Hill Farms Producer Company Ltd", "vendor", "", "", HILL, "Ooty",
     "Tamil Nadu", "20000.00"],
])

write_csv("zoho_items.csv", [
    ["Item Name", "SKU", "Usage unit", "HSN/SAC", "Rate", "Purchase Rate", "Opening Stock", "Opening Stock Value"],
    ["Organic Turmeric Powder 500g", "TUR500", "pcs", "0910", "180.00", "120.00", "200", "24000.00"],
    ["Cold Pressed Coconut Oil 1L", "COC1L", "ltr", "1513", "420.00", "320.00", "50", "16000.00"],
])


def zoho_tb(name, title, balances):
    rows = [["Nilgiri Organics Pvt Ltd (Sample)"], [title], ["Account", "Account Code", "Net Debit", "Net Credit"]]
    sections = [("Assets", ("Accounts Receivable", "ICICI Bank Current", "Petty Cash", "Inventory Asset",
                            "Input CGST", "Input SGST")),
                ("Liabilities", ("Accounts Payable", "Output CGST", "Output SGST")),
                ("Equities", ("Owner's Equity",)),
                ("Income", ("Sales",)),
                ("Expense", ("Cost of Goods Sold", "Office Supplies"))]
    for section, names in sections:
        rows.append([section, "", "", ""])
        for n in names:
            v = balances.get(n, 0)
            if v:
                rows.append([n, "", "%.2f" % v if v > 0 else "", "%.2f" % -v if v < 0 else ""])
        rows.append(["Total for %s" % section, "", "", ""])
    rows.append(["Total", "", "%.2f" % sum(v for v in balances.values() if v > 0),
                 "%.2f" % -sum(v for v in balances.values() if v < 0)])
    write_csv(name, rows)


opening = {a[0]: a[3] for a in zoho_accounts}
zoho_tb("zoho_trial_balance_opening.csv", "Trial Balance As of 31/03/2026", opening)

zoho_txns = [
    ("03/04/2026", "Invoice", "INV-000001", "Green Basket Retail",
     [("Accounts Receivable", 11800, 0), ("Sales", 0, 10000), ("Output CGST", 0, 900), ("Output SGST", 0, 900)]),
    ("10/04/2026", "Customer Payment", "PMT-1", "Green Basket Retail",
     [("ICICI Bank Current", 35000, 0), ("Accounts Receivable", 0, 35000)]),
    ("12/04/2026", "Bill", "BILL-01", "Hill Farms Producer Co",
     [("Cost of Goods Sold", 8000, 0), ("Input CGST", 720, 0), ("Input SGST", 720, 0), ("Accounts Payable", 0, 9440)]),
    ("15/04/2026", "Expense", "EXP-1", "",
     [("Office Supplies", 1500, 0), ("Petty Cash", 0, 1500)]),
]
rows = [["Nilgiri Organics Pvt Ltd (Sample)"], ["Account Transactions From 01/04/2026 To 30/04/2026"],
        ["Date", "Account", "Transaction Details", "Transaction Type", "Transaction#", "Reference#", "Debit", "Credit"]]
closing = dict(opening)
for date, ttype, number, details, lines in zoho_txns:
    assert sum(d - c for _a, d, c in lines) == 0
    for account, debit, credit in lines:
        rows.append([date, account, details, ttype, number, "", "%.2f" % debit if debit else "",
                     "%.2f" % credit if credit else ""])
        closing[account] += debit - credit
write_csv("zoho_account_transactions.csv", rows)
zoho_tb("zoho_trial_balance_closing.csv", "Trial Balance As of 30/04/2026", closing)
print("samples written to", os.path.abspath(OUT))
