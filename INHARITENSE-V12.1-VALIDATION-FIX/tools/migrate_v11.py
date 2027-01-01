#!/usr/bin/env python
"""Copy V11 SQLite into an EMPTY V12 SQLite/PostgreSQL database.
Source is opened read-only, copied using an online SQLite snapshot, and never modified.
"""
import argparse, sqlite3, uuid, json, sys, tempfile
from pathlib import Path
from datetime import datetime,date
from decimal import Decimal
from sqlalchemy import select, func, DateTime, Date, Numeric, JSON
from sqlalchemy.orm import Session
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.models import Base, Inventory, InventoryLocation, LocationMovement, CategorySetting, RequestSubmissionEvent
from backend.database import make_engine, create_schema
from backend.locations import canonical

NAMESPACE=uuid.UUID('236df7f6-8d3d-4e3f-bfb7-4b752daa432d')
CATEGORIES={'PPE & Infection Control':'PPE','Health & Safety':'HSE','Office Operations':'OFF','IT & BPO Equipment':'ITB','Facility & Sanitation':'FAC'}
ROLES={'HR':'Super User','Purchasing':'Requisition Officer','IT Custodian':'Encoder','Department User':'Employee'}
def mapped(table,value):return str(uuid.uuid5(NAMESPACE,f'{table}:{value}'))

def convert(source,url):
    source=Path(source).resolve()
    if not source.is_file():raise ValueError('Source database not found.')
    engine=make_engine(url)
    if engine.dialect.name=='sqlite' and Path(engine.url.database).resolve()==source:raise ValueError('Source and destination must differ.')
    src=sqlite3.connect(source.as_uri()+'?mode=ro',uri=True)
    snapshot=sqlite3.connect(':memory:');src.backup(snapshot);src.close()
    snapshot.row_factory=sqlite3.Row
    if snapshot.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Source integrity check failed.')
    if snapshot.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('Source has broken foreign keys; repair before migration.')
    names={r[0] for r in snapshot.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    if not {'users','inventory'}<=names:raise ValueError('Source not a V11 inventory database.')
    unknown=names-set(Base.metadata.tables)
    if unknown:raise ValueError(f'Unexpected source tables: {sorted(unknown)}')
    create_schema(engine)
    counts={}
    timestamp=datetime.now()
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if conn.scalar(select(func.count()).select_from(table)):raise ValueError('Destination is not empty; migration cancelled.')
        categories={r['category'] for r in snapshot.execute('SELECT DISTINCT category FROM inventory')}|set(CATEGORIES)
        category_ids={cat:mapped('category_settings',cat) for cat in categories}
        for cat in sorted(categories):
            conn.execute(CategorySetting.__table__.insert(),dict(id=category_ids[cat],name=cat,code=CATEGORIES.get(cat,'LEGACY-'+mapped('category_settings',cat)[:8])))
        for table in Base.metadata.sorted_tables:
            if table.name not in names:continue
            rows=snapshot.execute(f'SELECT * FROM "{table.name}"').fetchall()
            source_columns={r[1] for r in snapshot.execute(f'PRAGMA table_info("{table.name}")')}
            if source_columns-set(table.c.keys()):raise ValueError(f'Unmapped columns in {table.name}: {source_columns-set(table.c.keys())}')
            for row in rows:
                values=dict(row)
                for col in table.columns:
                    if col.name not in values or values[col.name] is None:continue
                    v=values[col.name]
                    if col.primary_key:v=mapped(table.name,v)
                    elif col.foreign_keys:v=mapped(next(iter(col.foreign_keys)).column.table.name,v)
                    elif isinstance(col.type,DateTime):v=datetime.fromisoformat(v)
                    elif isinstance(col.type,Date):v=date.fromisoformat(v)
                    elif isinstance(col.type,Numeric):v=Decimal(str(v))
                    elif isinstance(col.type,JSON):v=json.loads(v)
                    values[col.name]=v
                if table.name=='users':
                    values['role']=ROLES.get(values['role'],values['role'])
                    values['auth_version']=(values.get('auth_version') or 0)+1
                if table.name=='notifications':values['recipient_role']=ROLES.get(values.get('recipient_role'),values.get('recipient_role'))
                if table.name=='inventory':
                    values['category_id']=category_ids[values['category']]
                    values['year_acquired']=values['received_date'].year if values.get('received_date') else None
                    if values.get('location','').strip().casefold()=='multiple locations':raise ValueError('Legacy Multiple Locations value cannot be reconstructed. Resolve locations before migration.')
                    values['location']=canonical(values.get('location'))[0]
                if table.name=='maintenance_drafts':
                    p=values['payload']
                    if p.get('inventory_id'):p['inventory_id']=mapped('inventory',p['inventory_id'])
                if table.name=='import_batches': values['row_count']=len(values['payload'])
                conn.execute(table.insert(),values)
                if table.name=='inventory' and values['qty']:
                    conn.execute(InventoryLocation.__table__.insert(),dict(inventory_id=values['id'],location=values['location'],location_key=values['location'].casefold(),quantity=values['qty']))
                    conn.execute(LocationMovement.__table__.insert(),dict(inventory_id=values['id'],destination=values['location'],quantity=values['qty'],kind='Migration balance',note='Location allocation initialized from V11 saved location. Unspecified means location must be verified.',created_at=timestamp))
                if table.name=='requests':
                    conn.execute(RequestSubmissionEvent.__table__.insert(),dict(user_id=values['requester_id'],request_id=values['id'],submitted_at=values['created_at']))
            counts[table.name]=len(rows)
            actual=conn.scalar(select(func.count()).select_from(table))
            if actual!=len(rows):raise ValueError(f'Row count mismatch for {table.name}')
        for iid,qty in conn.execute(select(Inventory.id,Inventory.qty)):
            actual=conn.scalar(select(func.coalesce(func.sum(InventoryLocation.quantity),0)).where(InventoryLocation.inventory_id==iid))
            if actual!=qty:raise ValueError('Allocation total mismatch; migration rolled back.')
        if engine.dialect.name=='sqlite' and conn.exec_driver_sql('PRAGMA foreign_key_check').fetchall():raise ValueError('Destination FK check failed.')
    snapshot.close();engine.dispose()
    return counts

if __name__=='__main__':
    import os
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',required=True);parser.add_argument('--target',help='SQLAlchemy database URL; or set DATABASE_URL')
    args=parser.parse_args()
    url=args.target or os.environ.get('DATABASE_URL')
    if not url:parser.error('Provide --target or DATABASE_URL.')
    if url.startswith('postgres://'):url=url.replace('postgres://','postgresql+psycopg://',1)
    elif url.startswith('postgresql://'):url=url.replace('postgresql://','postgresql+psycopg://',1)
    print(json.dumps(convert(args.source,url),indent=2))
    print('Verified row counts, foreign keys and location totals. Source unchanged.')
