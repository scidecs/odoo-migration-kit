# -*- coding: utf-8 -*-
"""Pure helpers that turn export-file cells into numbers, dates and checked GSTINs.

Nothing here touches the database, so it is unit-tested without Odoo records.
Sign convention everywhere in the kit: **debit is positive, credit is negative.**
"""
import datetime
import re

_NUM_CLEAN = re.compile(r"[,\s ₹]|(?i:rs\.?)|(?i:inr)")
_SIDE = re.compile(r"^(?P<pre>dr|cr)\.?\s*(?P<num>.*?)$|^(?P<num2>.*?)\s*(?P<post>dr|cr)\.?$", re.I)

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
_GSTIN_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

# GST state codes (first two digits of a GSTIN) → state name.
GST_STATE_CODES = {
    "01": "Jammu and Kashmir", "02": "Himachal Pradesh", "03": "Punjab", "04": "Chandigarh",
    "05": "Uttarakhand", "06": "Haryana", "07": "Delhi", "08": "Rajasthan", "09": "Uttar Pradesh",
    "10": "Bihar", "11": "Sikkim", "12": "Arunachal Pradesh", "13": "Nagaland", "14": "Manipur",
    "15": "Mizoram", "16": "Tripura", "17": "Meghalaya", "18": "Assam", "19": "West Bengal",
    "20": "Jharkhand", "21": "Odisha", "22": "Chhattisgarh", "23": "Madhya Pradesh",
    "24": "Gujarat", "26": "Dadra and Nagar Haveli and Daman and Diu", "27": "Maharashtra",
    "29": "Karnataka", "30": "Goa", "31": "Lakshadweep", "32": "Kerala", "33": "Tamil Nadu",
    "34": "Puducherry", "35": "Andaman and Nicobar Islands", "36": "Telangana",
    "37": "Andhra Pradesh", "38": "Ladakh",
}

_DATE_FORMATS = (
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%Y/%m/%d", "%d-%b-%Y", "%d-%b-%y",
    "%d %b %Y", "%d %B %Y", "%d-%B-%Y", "%d/%m/%y", "%d-%m-%y", "%b %d, %Y", "%d %b, %Y",
    "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S",
)


def norm(text):
    """Lower-case alphanumerics only: 'Op. Bal.' → 'opbal'."""
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def clean_text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def parse_amount(value):
    """Return ``(amount, side)`` for a cell; ``amount`` is None when the cell is blank.

    ``side`` is 'dr', 'cr' or None. Handles '1,23,456.50 Dr', 'Cr 500', '(1,200.00)',
    '₹ 2,000', '-750' and native numbers. With a side, the returned amount is unsigned.
    """
    if value is None:
        return None, None
    if isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        return float(value), None
    text = str(value).strip()
    if not text or text in ("-", "--", "—", "nil", "Nil", "NIL"):
        return (0.0 if text else None), None
    side = None
    match = _SIDE.match(text)
    if match:
        side = (match.group("pre") or match.group("post") or "").lower() or None
        text = (match.group("num") if match.group("pre") else match.group("num2")) or ""
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    text = _NUM_CLEAN.sub("", text)
    if text.endswith("-"):
        negative, text = True, text[:-1]
    if not text:
        return 0.0, side
    try:
        amount = float(text)
    except ValueError:
        raise ValueError("'%s' is not an amount" % value)
    if negative:
        amount = -amount
    if side:
        amount = abs(amount)
    return amount, side


def side_sign(text):
    """+1 for a Dr marker, -1 for Cr, None if the cell says neither."""
    key = norm(text)
    if key in ("dr", "debit", "d"):
        return 1
    if key in ("cr", "credit", "c"):
        return -1
    return None


def signed_from(amount_cell=None, drcr_cell=None, debit_cell=None, credit_cell=None,
                default_sign=1):
    """Combine whichever balance columns a file has into one signed amount (Dr +).

    Returns None if every column is blank.
    """
    debit, _s1 = parse_amount(debit_cell)
    credit, _s2 = parse_amount(credit_cell)
    if debit is not None or credit is not None:
        return abs(debit or 0.0) - abs(credit or 0.0)
    amount, side = parse_amount(amount_cell)
    if amount is None:
        return None
    if side:
        return amount if side == "dr" else -amount
    sign = side_sign(drcr_cell)
    if sign is not None:
        return abs(amount) * sign
    return amount * default_sign


def parse_date(value, dayfirst=True):
    """Parse an export date (Excel date, serial number or text). Returns a date or None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    if isinstance(value, (int, float)) and 20000 < float(value) < 80000:
        return (datetime.datetime(1899, 12, 30) + datetime.timedelta(days=float(value))).date()
    text = clean_text(value)
    formats = _DATE_FORMATS if dayfirst else tuple(
        f.replace("%d/%m", "%m/%d").replace("%d-%m", "%m-%d") for f in _DATE_FORMATS)
    for fmt in formats:
        try:
            return datetime.datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError("'%s' is not a date" % value)


def gstin_checksum_ok(gstin):
    """Validate the 15th character of a GSTIN (base-36 Luhn-style check)."""
    total = 0
    for index, char in enumerate(gstin[:14]):
        value = _GSTIN_CHARS.index(char) * (2 if index % 2 else 1)
        total += value // 36 + value % 36
    return _GSTIN_CHARS[(36 - total % 36) % 36] == gstin[14]


def check_gstin(value):
    """Return ``(gstin, problem)``: the cleaned GSTIN and a message if it is invalid."""
    gstin = re.sub(r"\s", "", str(value or "")).upper()
    if not gstin:
        return "", None
    if not GSTIN_RE.match(gstin):
        return gstin, "GSTIN '%s' does not have the 15-character GSTIN format" % gstin
    if not gstin_checksum_ok(gstin):
        return gstin, "GSTIN '%s' fails the check digit" % gstin
    return gstin, None


def gstin_with_checksum(first14):
    """Complete a 14-character GSTIN body with its check digit (used for test data)."""
    total = 0
    for index, char in enumerate(first14):
        value = _GSTIN_CHARS.index(char) * (2 if index % 2 else 1)
        total += value // 36 + value % 36
    return first14 + _GSTIN_CHARS[(36 - total % 36) % 36]


def is_total_row(name):
    key = norm(name)
    return key in ("total", "grandtotal", "nettotal", "subtotal") or key.startswith("totalfor")
