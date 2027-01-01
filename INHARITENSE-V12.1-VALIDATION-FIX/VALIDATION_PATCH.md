# INHARITENSE V12.1 — Validation and first-time password update

A focused follow-up to INHARITENSE-V12-DEVELOPMENT. No schema migration, new runtime dependencies, or stock/location changes are required.

## What changed

- Shared field highlights read ValidityState rather than triggering native invalid events during input/change. This fixes the same premature-popup cause for other modules using the shared handler.
- Users: Create Account checks required fields, email format and role only on submit. Related validation problems are grouped in a single notice; duplicate emails return a server-side error, then reopen the populated form. No invalid account is saved.
- Settings: profile and password are separate forms. Update Password checks current password, password strength (10–128 characters, letter and number), confirmation and difference from the existing password on submission. The backend checks the current password and enforces the policy before saving. Success feedback is shown only after the new hash is committed.
- Temporary passwords: first entry to locked Settings opens the existing design-system modal, without X, Escape or backdrop dismissal. Proceed focuses the current/temporary password field, but access remains locked until the successful backend password update. Navigation buttons that would lead away from the required workflow are disabled; sign-out remains available after proceeding. Failed password submissions show their validation error instead of stacking the reminder. Returning to Settings while the requirement is pending shows the reminder again.
- Inventory: fixed a missing category-change handler that raised a JavaScript error. A new item can receive the existing server's optional item/code suggestion; manually entered values and existing items are preserved, and the backend still generates missing tags at save time.
- Existing role restrictions, password reset/session revocation, inventory allocations, procurement, and request processing are retained.

## Applying the patch to an existing V12 project (recommended)

1. Stop the app and back up your project and database. Commit your current changes to Git if appropriate.
2. Extract INHARITENSE-V12.1-VALIDATION-PATCH.zip into the existing folder that contains app.py, templates/, and static/. It contains only changed code, tests and these instructions, with no database or .env. If you or your group have edited the same files since the V12 development build, merge the changes using Git instead of blindly overwriting them.
3. Restart the app using your existing configuration. For an already deployed PythonAnywhere app, upload/merge the same changed files into the existing project and reload the web app. Keep the configured database and WSGI settings unchanged. Hard-refresh the browser (Ctrl+F5).

For a separate local demo, extract INHARITENSE-V12.1-VALIDATION-FIX.zip into a new folder, open it in VS Code and follow README.md. The full ZIP includes the previous V12 demo database, not any live records you have added. Never replace an active database with the bundled demo copy.

## Tests

Install the existing requirements and run:

```
python tests/test_locations.py
python tests/test_validation.py
```

The optional real-browser regression requires Playwright and Chromium:

```
pip install playwright
python -m playwright install chromium
python tests/test_validation_browser.py
```

Run these on a local development copy with the bundled demo database, not your live database. The tests use temporary SQLite copies. If supplied, INHARITENSE_TEST_DATABASE_URL is used by the older test suite for a dedicated test PostgreSQL database; do not point it at production.

See TEST_RESULTS.md in the full project for results and remaining manual acceptance checks.
