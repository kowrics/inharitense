# INHARITENSE V12 — verification report

## Automated results

Tested Python 3.12, SQLAlchemy 2.1, Flask 3.1, SQLite and an isolated real PostgreSQL 16.2 server. Both runs used separate test databases: 12 tests passed on SQLite, and 12 tests passed on PostgreSQL. The bundled database was not changed by tests.

| Test | SQLite | PostgreSQL |
|---|---|---|
| Login, navigation and role restrictions | PASS | PASS |
| Add/Edit inventory, CSV template and import confirmation | PASS | PASS |
| All-account requests, no self processing, approval and fulfillment | PASS | PASS |
| Disposal category, correction and approval | PASS | PASS |
| Employee receipt and inventory audit | PASS | PASS |
| Requisition, purchase order and receiving | PASS | PASS |
| Maintenance drafts, transfer, forecasting and report formats | PASS | PASS |
| Eight roles, password reset, session revocation and CSRF | PASS | PASS |
| Three locations, transfer of one/two units, return and history | PASS | PASS |
| Stale-source rejection, cancellation, duplicate confirmation | PASS | PASS |
| Location-specific receiving, issuance, assignment and edit validation | PASS | PASS |
| Full location edit, zero-stock archive and deletion log | PASS | PASS |

Location scenarios assert persisted allocation quantities, inventory aggregate, summary field, rendered Multiple Locations data payload, successful assignment flash, error flash, transfer reference and source/destination quantity in movement history. They also verify invalid stock source, invalid multi-location edit, cancellation and duplicate confirmation leave stock consistent. The regular suite verifies CSV/XLSX/PDF exports (including location balances and history), role behavior, requests and password reset.

Migration: verified the original 19 tables' row counts on both SQLite and PostgreSQL; preserve 4 users, 16 inventory rows, 20 historical movement rows, 5 vendors and 2 audit rows. Other V11 workflow tables were empty. SQLite integrity check passed, foreign key checks passed, and summed location quantities match 365 on-hand units. Migration is non-destructive, uses a separate destination, and revokes old session versions. PostgreSQL native UUID schema exercised via installed PostgreSQL 16.2 server.

All project JavaScript files passed node --check. Python modules passed compilation. HTML routes rendered successfully using the Flask test client, including the location breakdown control and flash feedback. Static deployment checklist passed.

## Manual acceptance still required

A working browser executable was not available in the execution environment. We verified rendered HTML, server feedback and JavaScript syntax, not a real browser screenshot or actual dialog click/focus interactions. Use README.md's manual scenario to verify the modal centered layout, X/Okay, error and assignment success indicators, and clicking Multiple Locations. Review dark mode, small-screen responsiveness, keyboard interaction, and all Figma layout differences.

The server/routing tests do not prove high-volume concurrency, actual production deployment, SMTP, Windows runtime, Docker, browser accessibility, backup restoration or client acceptance. PostgreSQL ran locally in an isolated temporary database; no production server was modified. No production data or credentials were uploaded.

## Reproduce

Run the following from the extracted project after installing requirements:

```
python tests/test_locations.py
```

For a separately prepared empty and migrated PostgreSQL database whose name ends in _test, set INHARITENSE_TEST_DATABASE_URL to its connection string and run the same command. Tests intentionally modify that dedicated test DB; never target a real database. For a repeat PostgreSQL run, create and migrate another empty test DB.

## V12.1 follow-up verification (validation and password update)

This supersedes the original V12 browser-availability note for the specific workflows tested below. The original V12 reports above remain historical, not new V12.1 PostgreSQL/browser results.

- SQLite: **14 tests passed** (12 existing workflow/location integration cases and 2 new account/password regression cases with multiple subchecks). All used isolated test databases; the bundled demo database is byte-identical to V12.
- JavaScript syntax and Python compilation: pass.
- Actual Chromium 158, Playwright browser regression: pass. Verified:
  - Create Account: errors occur once on submission, including blank and malformed email; no reminders while typing or switching fields; duplicate email shows server-side feedback and returns to the populated form; valid creation displays credentials.
  - Temporary password sign-in: mandatory notice is visible immediately, and cannot close via Escape or backdrop click. Proceed focuses password input; navigation and direct API/route access remain restricted.
  - Password update: empty, weak, mismatched, and wrong current passwords show errors on submission, without repeated notices as the user edits; correct update saves the new password and unlocks access; the reminder no longer appears. Profile can save independently.
  - Additional shared forms: Inventory Add Item, Stock Requests, Asset Circulation remain quiet while editing incomplete/invalid fields; failed submission still opens one validation notice. Inventory category selection loads the optional item code; no page script errors in these tested workflows.

Not re-tested on PostgreSQL in V12.1; previous V12 backend compatibility was retained without schema or dependency changes. Full visual acceptance of every page, mobile/dark layouts and deployment on PythonAnywhere remain to be checked. Use VALIDATION_PATCH.md to rerun the tests.
