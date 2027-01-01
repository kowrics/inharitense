# INHARITENSE V12.1 — ECMCI inventory upgrade

Separate development build of the supplied V11 FIXED project. Existing Flask/Jinja Figma UI and role workflows are retained; adds SQLAlchemy, UUID keys, PostgreSQL support, persistent location allocations and system feedback improvements. Do not extract over your Git working copy or replace a live database.

**V12.1 validation follow-up:** See [VALIDATION_PATCH.md](VALIDATION_PATCH.md) for the account, password and shared form validation fixes, and safe update instructions for an existing V12 deployment. No database migration or runtime dependency changes are needed.

## Run in VS Code (Windows, local SQLite demo)

1. Extract the ZIP into a new folder. Open **INHARITENSE-V12.1-VALIDATION-FIX** in VS Code (folder containing app.py).
2. Install Python 3.10+ (3.12 recommended).
3. Open a terminal and run:

   ```powershell
   .\run.bat
   ```

   Or manually:

   ```powershell
   py -3 -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe app.py
   ```

4. Open http://127.0.0.1:5000. The ZIP includes the migrated demo SQLite database; no PostgreSQL server needed for initial testing. Stop with Ctrl+C.

The launcher explicitly selects local demo SQLite. To use PostgreSQL, follow the migration steps below.

### Classroom demo accounts

| Role | Email | Password |
|---|---|---|
| Super User | hr@ecmci.com | hr123 |
| Requisition Officer | purchasing@ecmci.com | purchase123 |
| Encoder | it@ecmci.com | it123 |
| Employee | employee@ecmci.com | employee123 |

Original password hashes retained. These known credentials are NOT suitable for public deployment. Create separate strong accounts, rotate demo passwords, use HTTPS and a private production database. A Super User can create all eight roles.

## New workflows: how to test

### Multiple locations (actual database records)

1. Log in as Super User or Encoder. Add an item called QA Laptop, unit piece, current stock 3, location Main Office.
2. Asset Operations / Asset Circulation: select QA Laptop, source Main Office, quantity 1, destination IT Department. Submit.
3. Super User/Admin/Inventory Manager confirms the request. Pending or cancelled transfers do not change stock.
4. Submit and confirm another transfer of 1 from Main Office to BPO Department.
5. Inventory now shows **Multiple Locations**, total quantity still 3. Click the label to see Main Office 1, IT Department 1, BPO Department 1.
6. Transfer 1 from IT Department to BPO Department; only those allocations change. Return 2 from BPO Department to Main Office to consolidate all three.
7. Try transferring more than the source has, cancelling a pending request, or confirming twice. Balances should remain correct.
8. Client Reports → Current location balances or Location movement history exports actual location records; Asset Circulation retains reference, previous/new location, requestor, confirmer, status and times.

Transfers/returns relocate **on-hand quantities** without changing total quantity. Stock IN (opening stock, procurement receipts, positive corrections) adds to a location. Stock OUT (assignments, item request fulfillment, disposals, negative corrections) removes from a location. Existing employee assignments release stock from on-hand inventory and track employee acknowledgement separately, not as additional inventory allocations.

For a single allocation, the backend can infer the location. For multiple allocations, an explicit location is required for stock changes. Forms contain source/receiving/correction fields. Editing the location of a single-location item relocates its entire stock; for multiple locations the edit field is read-only (use Asset Circulation). Location changes are audited.

Old blank locations are **Unspecified**. Verify actual positions before transferring. V11 did not reliably track partial transfer locations, so no past allocations are fabricated. This implementation tracks quantities per physical location, not individual serial-number identities.

### Feedback notices

Existing Figma notice dialogs are reused: validation errors, warnings and successes have visual states, title, message, Okay and X. Important success/error notices remain until dismissed; minor server informational notices remain inline. Required-field validation can show a notice. Assignment success message is “Item assigned.” Original disposal category and password reset workflows are retained.

### Other backend improvements

- Native PostgreSQL UUID keys; canonical UUID strings in SQLite; date/time, numeric and JSON/JSONB fields.
- SQLAlchemy engine, mapped models and sessions, with ORM domain operations for inventory, allocations, stock movements, user lookup, throttling, audit and demo forecasts. Stable legacy queries use the shared SQLAlchemy transaction adapter (not a full ORM-only rewrite).
- Transaction locking, FK/uniqueness/check constraints, case-insensitive duplicate protection, database-backed login limits and session version checks.
- Per-user notifications on new workflow events, low-stock threshold crossing and expiry reminders on dashboard visit. Optional mail is sent after commit. Old role-addressed notifications retain their previous shared read state.
- Live forecasting separate from synthetic demo usage; technical details show historical rolling MAE, not a guarantee.
- Zero-stock archive only; reason, actor, time, item snapshot and related counts persist. History remains; archived inventory is excluded from active stock.
- SQLite/PostgreSQL backup script. Data migration copies rather than overwrites V11.

## Regression tests

```powershell
.\.venv\Scripts\python.exe tests\test_locations.py
```

Includes prior workflow suite plus V12 locations. Tests use a temporary copy of the bundled DB. Do not point tests at production. See TEST_RESULTS.md and SCHEMA_NOTES.md.

## Migrate your own V11 SQLite database

Stop writes to V11 during cutover. Back up the original database and static/uploads. Keep V11 safe. V12 uses UUIDs; do not start V12 directly on a V11 integer-ID database.

### A. Convert V11 to a new local V12 SQLite database

In your new V12 folder, in PowerShell:

```powershell
.\.venv\Scripts\python.exe tools\migrate_v11.py --source "C:\path\to\old\inharitense.db" --target "sqlite:///inharitense-migrated.db"
$env:INHARITENSE_DB_PATH = "$PWD\inharitense-migrated.db"
$env:APP_ENV = "development"
.\.venv\Scripts\python.exe app.py
```

Destination must be empty. Migration refuses nonempty destination and leaves source unchanged. Replace filenames only after verification and backup.

### B. Preferred: migrate directly from old V11 SQLite to PostgreSQL

1. Install PostgreSQL or provision a managed PostgreSQL database. Create an empty database named e.g. inharitense and a dedicated application owner (not a PostgreSQL superuser), with a strong password. Use provider TLS requirements for hosted databases.
2. Install V12 dependencies above.
3. In PowerShell, set the database URL (replace placeholders; percent-encode special characters in the password):

   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://inharitense:YOUR_PASSWORD@localhost:5432/inharitense"
   .\.venv\Scripts\python.exe tools\migrate_v11.py --source "C:\path\to\old\inharitense.db"
   ```

4. Review printed row counts, verify accounts/workflows in staging, reconcile locations and quantities, and copy original static/uploads.
5. Start V12 with the same DATABASE_URL:

   ```powershell
   $env:APP_ENV = "development"
   .\.venv\Scripts\python.exe app.py
   ```

Development mode is for private local testing only. Use production, unique secrets, HTTPS, rotated passwords, and secured deployment for a real client.

Migration converts old primary/foreign IDs deterministically, preserves human-readable codes/references, hashes, quantities and history, and invalidates old login sessions. Technical IDs and bookmarks change. This script is specifically for V11 integer-ID SQLite, not V12-to-PostgreSQL copying. Use V11 snapshot for initial conversion or plan a separate V12 data transfer if already entering V12 data.

## Deployment notes

- PythonAnywhere WSGI: import app from your new extracted project directory (from app import app as application); set dependency virtualenv and production variables first. Use a compatible plan; do not assume current free plan allows remote DB connections.
- Docker Compose example expects a private .env using DATABASE_URL hostname db, POSTGRES_PASSWORD matching that URL, and HTTPS reverse proxy for production secure cookies. Default port is bound to localhost. Do not expose the demo publicly.
- Generate secret with python -c "import secrets; print(secrets.token_hex(32))". Set SECRET_KEY privately. For a fresh production database, set BOOTSTRAP_ADMIN_EMAIL, BOOTSTRAP_ADMIN_PASSWORD and BOOTSTRAP_ADMIN_NAME.
- PG and SQLite tested locally; PythonAnywhere, Windows runtime, public deployment, SMTP, Docker and real user acceptance not tested here.

## Backup and recovery

SQLite: python backup.py takes an online DB snapshot. PostgreSQL: install matching PostgreSQL client tools (pg_dump), set DATABASE_URL, run the same script; produces a custom-format dump. Set INHARITENSE_BACKUP_DIR to choose a private destination. Independently back up static/uploads. Schedule backups on the final host, restrict/encrypt access, and periodically test restoring to a **separate** empty database. No automatic scheduler or remote backup destination configured.

## Release caution

Tested development build, not a certified production system. Review business rules, authorization, retention, realistic load, deployment secrets, backup/restore and client acceptance before rollout. See SCHEMA_NOTES.md for architectural decisions and ERD differences.
