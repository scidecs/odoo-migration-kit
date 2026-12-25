# Busy & Zoho Books to Odoo Migration Kit

A free Odoo app by [Scidecs](https://www.scidecs.com/odoo-busy-zoho-migration-kit) for a **one-time move** of an Indian company's books from
**Busy** or **Zoho Books** into Odoo 18, 19 or 20 (Community and Enterprise), followed by a **tie-out report**
the accountant can sign.

It reads the export files those products already produce, so nothing has to be installed on the old system
and no API keys are needed.

> Still running Tally alongside Odoo? Use the free [Odoo Tally Integration](https://apps.odoo.com/apps/modules/19.0/tally_integration)
> connector instead: it keeps both books in step. This kit is for leaving the old system for good.


## What it does

| Step | What happens | Writes to accounting? |
|---|---|---|
| 1. Upload | Account list / chart of accounts, parties, items, opening and closing trial balances, day book / account transactions. CSV, XLSX or XLS. | No |
| 2. Preview | Finds the header row under report titles, reads Indian amounts (`1,23,456.00 Dr`), dates and GSTINs, and lists every error and warning. Unknown headers can be mapped by hand. | No |
| 3. Group mapping | Busy groups and Zoho Books account types → Odoo account types. Defaults are seeded and editable; any ledger can be overridden. | No |
| 4. Dry run | The full import runs inside a database savepoint and is rolled back, so every error Odoo would raise shows up first. | No |
| 5. Import | All-or-nothing: accounts, bank/cash journals, customers and vendors (GSTIN, state), products (unit, HSN, category), godowns and opening stock (if Inventory is installed), one opening entry on the cut-over date, and the history as journal entries. | Yes |
| 6. Tie-out | Each source ledger's closing balance against the posted Odoo balance on the tie-out date. PDF and Excel. | No |
| 7. Sign-off | Records who signed off and when. Blocked while differences remain, unless a note explains them. | No |

**Reset Import** deletes the entries the batch posted and the accounts, partners, products and journals it
created (where nothing else uses them), so a migration can be re-run. Godowns, a warehouse created for a
company that had none, and opening stock quantities are kept; adjust stock by hand if you re-run with other quantities.

## Export files

| File | Busy | Zoho Books |
|---|---|---|
| Chart of accounts | Account List with Group and Op. Bal. (Alt+E → Excel/CSV) | Accountant → Chart of Accounts → More → Export |
| Parties | Optional (party ledgers are in the account list) | Customers / Vendors → Export, with Contact Type |
| Items | Item list / stock status with Op. Stock and Op. Value | Items → Export |
| Opening trial balance | Optional; overrides account-list openings | Trial Balance as of the cut-over date |
| Closing trial balance | Trial Balance (ledger-wise) on the tie-out date | Trial Balance on the tie-out date |
| Transactions | Day Book with Debit / Credit columns | Account Transactions (or Journal Report) |

Headers are matched by name, ignoring case and punctuation (`Op. Bal.` = `op bal`). The recognised names are in
[`services/profiles.py`](busy_zoho_migration_kit/services/profiles.py). Column layouts vary by version and by how the
report was set up, so any unrecognised header can be mapped on the batch's **Column Mapping** tab.

### How amounts and parties are read

- Debit is positive, credit negative. Amounts may carry `Dr`/`Cr`, a separate Dr/Cr column, separate Debit and Credit
  columns, brackets for negatives, `₹` or `Rs.`
- **Busy** (party-ledger style): ledgers under Sundry Debtors / Sundry Creditors become customers / vendors on the
  company's receivable / payable account; their balances tie out per partner.
- **Zoho Books** (control-account style): Accounts Receivable / Payable are imported as accounts; customers and
  vendors from the contacts file use them, and their opening balances are posted per partner. Any part of the
  control account's opening not explained by contacts is posted without a partner, with a warning.
- GST ledgers (CGST, SGST/UTGST, IGST, Cess; input or output) are linked to the tax accounts of the Indian chart
  when `l10n_in` is installed. Untick *Link GST ledgers* to create separate accounts instead.
- An invalid GSTIN (format or check digit) is a warning: the partner is created without it and the value is kept in
  the notes. The state is taken from the GSTIN's first two digits when the file has no state.
- Opening balances that do not balance are posted to an *Opening Balance Difference* equity account, with a warning.

## Install and test

Dependencies: `account`, `product`, `mail` (Inventory optional). Python: `openpyxl`, `xlsxwriter` (both ship with Odoo).

The code is the same for all three series. Odoo 20 replaced `ir.model.access` / `ir.rule` with `ir.access`, so its
manifest lists a different security file. Set the manifest for the target series before packaging:

```bash
python3 scripts/set_series.py 20
```

Tests use fictional sample exports in `busy_zoho_migration_kit/tests/samples/`, regenerated by
`scripts/make_samples.py`:

```bash
odoo-bin -d <db> -i busy_zoho_migration_kit --test-enable --test-tags /busy_zoho_migration_kit --stop-after-init --no-http
```

Results on 20 December 2026 (fresh databases with `stock` and `l10n_in`): 17 tests passed on Odoo 18, 19 and 20,
Community and Enterprise.

## Known limits (MVP)

- History is imported as journal entries, not as invoices/bills with tax lines, and is not reconciled bill by bill.
- Stock: opening quantities per godown; valuation follows the product category's settings in Odoo. Stock movements in
  the history are not imported.
- No Tally file import yet (Tally users: use the Tally connector), and no Zoho Books API.
- Column names for Busy and Zoho exports come from their documentation and common layouts, not from customer files;
  the column-mapping step covers other layouts.

## Usage reporting and update alerts

From 1.1.0 the app reports once a day to Scidecs, and after install, upgrade or a change of the
alert contact, so it can show update and critical-fix alerts in *Migration Kit > Configuration > Updates & Alerts*.
From 1.1.1 each administrator also gets one to-do per new version, removed after the upgrade.
From 1.1.2, after an install or upgrade from Apps, an administrator is asked once for an email or phone number
for update alerts and set-up help. *Skip* sends no contact details and you are not asked again. The daily usage
report is separate: see it, or turn it off, in Updates & Alerts.

Sent: an install ID (a hash of the database UUID), the Odoo address (`web.base.url`), the Odoo
company names and the main company's country, Odoo and app versions and edition, the number of
companies and internal users, the number of migrations per source (Busy or Zoho Books) and per stage, and the alert contact name, email and phone
only if someone entered them.

Never sent: your export files, ledgers, parties, items, balances or any amount.

Choose *Off* on that screen to stop it; nothing is then sent and no alerts are shown. A failed
request never affects the app. The code is in `busy_zoho_migration_kit/models/scidecs_usage.py`.

## Help

Free first consultation for migrations, set-up or custom work:
[www.scidecs.com/contact](https://www.scidecs.com/contact?source=github-busy-zoho-migration-kit) •
WhatsApp [+91 80951 95951](https://wa.me/918095195951) • hello@scidecs.com

Licence: LGPL-3. Busy, Zoho Books, Tally and Odoo are trademarks of their respective owners; this app is
independently developed by Scidecs.
