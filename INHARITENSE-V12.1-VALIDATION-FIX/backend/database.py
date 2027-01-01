"""Shared SQLAlchemy engine, transaction adapter, and typed row helpers."""
import os
import re
import uuid
from pathlib import Path
from datetime import datetime, date
from decimal import Decimal
import json

from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import Session
from .models import Base, MODELS, new_id

def database_url():
    url = os.environ.get('DATABASE_URL', '').strip()
    if url.startswith('postgres://'):
        url = 'postgresql+psycopg://' + url[len('postgres://'):]
    elif url.startswith('postgresql://'):
        url = 'postgresql+psycopg://' + url[len('postgresql://'):]
    if not url:
        path = Path(os.environ.get('INHARITENSE_DB_PATH') or Path(__file__).resolve().parents[1] / 'inharitense.db').resolve()
        url = 'sqlite:///' + str(path)
    return url

def make_engine(url=None):
    engine = create_engine(url or database_url(), pool_pre_ping=True)
    if engine.dialect.name not in ('sqlite','postgresql'):
        raise ValueError('Only SQLite and PostgreSQL are supported.')
    if engine.dialect.name == 'sqlite':
        @event.listens_for(engine, 'connect')
        def sqlite_pragmas(dbapi, rec):
            dbapi.execute('PRAGMA foreign_keys=ON')
            dbapi.execute('PRAGMA busy_timeout=15000')
            dbapi.execute('PRAGMA journal_mode=WAL')
    return engine

ENGINE = make_engine()

def create_schema(engine=ENGINE):
    inspector = inspect(engine)
    if inspector.has_table('inventory'):
        col = next(c for c in inspector.get_columns('inventory') if c['name']=='id')
        if 'INT' in str(col['type']).upper():
            raise RuntimeError('Legacy integer-ID database detected. Run tools/migrate_v11.py on a separate destination before starting V12.')
    Base.metadata.create_all(engine)

def normalize(v):
    if isinstance(v, uuid.UUID): return str(v)
    if isinstance(v, (date,datetime)): return v.isoformat()
    if isinstance(v, Decimal): return float(v)
    if isinstance(v, (dict,list)): return json.dumps(v)
    return v

def model_row(obj):
    return {c.name: normalize(getattr(obj,c.name)) for c in obj.__table__.columns}

def typed_values(model, values):
    converted = dict(values)
    for col in model.__table__.columns:
        val=converted.get(col.name)
        if val is None: continue
        from sqlalchemy import DateTime,Date,Numeric
        if isinstance(col.type,DateTime) and isinstance(val,str): converted[col.name]=datetime.fromisoformat(val)
        elif isinstance(col.type,Date) and isinstance(val,str): converted[col.name]=date.fromisoformat(val)
        elif isinstance(col.type,Numeric): converted[col.name]=Decimal(str(val))
    return converted

class Rows:
    def __init__(self, result):
        self.result=result
        self.rowcount=result.rowcount
        self.rows=result.mappings() if result.returns_rows else None
    def fetchone(self):
        r=self.rows.fetchone() if self.rows is not None else None
        return {k:normalize(v) for k,v in r.items()} if r is not None else None
    def fetchall(self):
        return [{k:normalize(v) for k,v in r.items()} for r in self.rows.fetchall()] if self.rows is not None else []

class DBConn:
    """Legacy report/query interface on the same ORM Session used by domain services."""
    def __init__(self):
        self.session=Session(ENGINE, autoflush=True, expire_on_commit=False)
        self.last_insert_id=None
        self.after_commit=[]
    def execute(self, sql, params=()):
        self.session.flush()
        match=re.match(r'^\s*INSERT\s+INTO\s+(\w+)\s*\(([^)]*)\)\s*VALUES\s*\(',sql,re.I)
        if match and match.group(1) in MODELS:
            table=MODELS[match.group(1)].__table__
            columns=[x.strip().lower() for x in match.group(2).split(',')]
            if 'id' in table.c and 'id' not in columns:
                ident=new_id()
                sql=sql[:match.start(2)]+'id,'+sql[match.start(2):match.end()]+ '?,'+sql[match.end():]
                params=(ident,*params);self.last_insert_id=ident
        if ENGINE.dialect.name=='postgresql':
            sql=sql.replace('%','%%').replace('?','%s')
        return Rows(self.session.connection().exec_driver_sql(sql,tuple(params)))
    def commit(self):
        self.session.commit()
        callbacks=self.after_commit;self.after_commit=[]
        for fn in callbacks:fn()
    def rollback(self): self.session.rollback();self.after_commit=[]
    def close(self): self.session.close()
