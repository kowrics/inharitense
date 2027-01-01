# V12 data model and ERD alignment

SQLAlchemy mappings: backend/models.py. The supplied ERD is an architectural reference. SQLAlchemy creates a fresh schema; tools/migrate_v11.py migrates old SQLite records to empty SQLite/PostgreSQL. This is not an Alembic revision chain.

```mermaid
erDiagram
    INVENTORY ||--o{ INVENTORY_LOCATIONS : allocates
    INVENTORY ||--o{ LOCATION_MOVEMENTS : tracks
    INVENTORY ||--o{ TRANSFERS : circulates
    TRANSFERS o|--o| LOCATION_MOVEMENTS : confirms
    INVENTORY ||--o{ MOVEMENTS : receives_or_issues
    USERS o|--o{ LOCATION_MOVEMENTS : performs
    CATEGORY_SETTINGS o|--o{ INVENTORY : categorizes
    INVENTORY ||--o{ INVENTORY_DELETION_LOGS : archived
```

- **inventory_locations**: UUID id, inventory_id, physical location, case-insensitive location_key, positive quantity, unique (inventory_id, location_key).
- **location_movements**: UUID id, inventory_id, optional unique transfer_id, source/destination, positive quantity, kind, note, actor, timestamp. Successful movement, allocation change and history share the same transaction.
- Sum of allocations equals inventory.qty. All stock mutations use shared transactional domain service. DB constraints enforce positive quantities and FKs; the cross-row sum is enforced by application transactions. Do not bypass using direct SQL writes.
- inventory.location is a display summary: a single physical location, Multiple Locations, or Unspecified when unknown/empty. Allocation table is authoritative.
- Transfer/return preserves total stock. Submission and completion validate source availability. Failed/cancelled transfers do not change allocations. Receipts, issues, corrections, disposals and assignments update stock and allocations together.
- Migration initializes one allocation from actual saved location and on-hand amount. Blank means Unspecified; historical locations are not guessed.
- SQLite serializes writes with BEGIN IMMEDIATE; PostgreSQL uses an advisory transaction lock and item row locks. Deliberately prioritizes consistency over parallel write throughput; load-test production.

## ERD mapping and decisions

| ERD group | V12 implementation |
|---|---|
| USERS | UUID, roles, password hashes, session version, reset and forced change, persistent throttle |
| INVENTORY, CATEGORY_SETTINGS | UUID category relationship, display category, dates, decimal cost, allocations and archive metadata |
| STOCK_MOVEMENTS, STOCK_REQUESTS, REQUEST_SUBMISSION_EVENTS | movements, requests, submission events and location ledger |
| ASSET_ASSIGNMENTS, INVENTORY_AUDITS, INVENTORY_AUDIT_ITEMS | assignments, physical_audits, audit_counts, drafts, acknowledgement |
| STOCK_ADJUSTMENTS, ASSET_DISPOSALS, ASSET_TRANSFERS, ASSET_MAINTENANCE | adjustments, disposals, transfers, maintenance |
| VENDORS, PURCHASE_REQUISITIONS, PURCHASE_ORDERS, DELIVERY_RECEIPTS | vendors, requisitions, purchase_orders, receipts |
| FORECAST_DEMO_MOVEMENTS, IMPORT_BATCHES | Isolated synthetic sample records, import staging |
| INVENTORY_DELETION_LOGS, AUDIT_LOGS, NOTIFICATIONS | Archive snapshot/counts, audit, recipient records |

Existing V11 table and id column names were retained to preserve queries/templates. Boolean-like flags remain integers for legacy SQL compatibility. Principal record IDs are UUIDs. Some optional ERD columns (GL category, individual transfer participants, detailed import status, signature data) are represented in schema but not all have editing screens or fully populated workflow data. Category selection remains fixed. The asset_units model is reserved and not exposed as a serial-tag workflow; quantity-based location distribution is implemented. No claim of exact ERD conformity or full ORM-only rewrite.

## Migration

Bundled V11 source: 4 users, 16 inventory records, 365 on-hand units, 20 historical demo movements, 5 vendors, 2 audit rows. Other workflow tables initially empty. V12 preserves those counts, remaps FKs, and creates opening location allocations. SQLite integrity and total quantity checks passed. PostgreSQL migration verifies row counts and locations. Test on a copy of real client data before cutover; reconcile unknown physical locations and any schema differences.
