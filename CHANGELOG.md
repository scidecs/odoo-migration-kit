# Changelog

## 1.1.2 (December 2026)

- Clearer batch screens: the list shows *Status*, and shows differences only once a tie-out has run; the ledger columns
  read Opening, Movement and Closing; issues about a whole file no longer show row 0; alerts say "1 warning" or "2 errors".
- The tie-out PDF shows the sign-off date without the time.
- After an install or upgrade from Apps, an administrator can leave an email or phone number for update alerts and
  set-up help. It is asked once and can be skipped; *Skip* sends no contact details.
- New store page with current screens.

## 1.1.1 (24 December 2026)

- **Update to-do:** when a newer version or a critical fix is out, each administrator gets one to-do per
  version in Odoo's activity menu, with the download link and steps. It is removed after the upgrade.
  Turning off alerts in Migration Kit > Configuration > Updates & Alerts stops it.

## 1.1.0 (21 December 2026)

- **Updates & Alerts** (Migration Kit > Configuration > Updates & Alerts): shows when a newer version or a critical bug fix is
  waiting for this database. Register an email and phone / WhatsApp (optional) to be told about
  critical fixes.
- **Usage reporting:** to check for updates the app reports once a day to Scidecs: an install ID,
  the Odoo address, the Odoo company names and country, Odoo and app versions, user counts,
  the number of migrations per source (Busy or Zoho Books) and per stage, and the alert contact if entered. Never your export files, ledgers, parties, items, balances or any amount.
  Turn it off on the same screen.

## 1.0.1 (20 December 2026), Odoo 20.0 only

- Fixed: the module failed to install on Odoo 20 ("KeyError: 'ir.rule'"). The 20.0 manifest now loads
  `security/ir.access.csv`, Odoo 20's access format, instead of the Odoo 18/19 access list and record rule.

## 1.0.0 (20 December 2026)

First release, for Odoo 18.0, 19.0 and 20.0 (Community and Enterprise).

- Migration batches for **Busy** and **Zoho Books** export files (CSV, XLSX, XLS): chart of accounts, parties,
  items, opening and closing trial balances, transactions.
- Preview with an error and warning list before anything is written; header detection under report title rows;
  Indian amounts, Dr/Cr, dates and GSTIN check digits; column mapping for unrecognised headers.
- Group mapping seeded with Busy groups, Tally-style reserved groups and Zoho Books account types; per-ledger override.
- Dry run inside a rolled-back savepoint.
- All-or-nothing import: accounts, bank/cash journals, partners with GSTIN and state, products with unit, HSN and
  category, godowns and opening stock (with Inventory), opening entry with a difference account, history as journal
  entries in a *Migration* journal. GST ledgers linked to the Indian chart's tax accounts. A company without a
  warehouse gets one for its opening stock.
- Tie-out report (PDF and Excel) per source ledger, with totals, import summary and a sign-off block; sign-off
  requires a note while differences remain.
- Reset Import to undo a batch and run it again.
- Free consultation, WhatsApp and email links on the batch form (Files and Sign-off tabs) and the empty batch list.
