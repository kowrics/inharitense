"""Back up the configured database; outputs stay local and never overwrite files."""
import os, sqlite3, subprocess, shutil, tempfile
from datetime import datetime
from pathlib import Path
from sqlalchemy.engine import make_url
from backend.database import database_url

base=Path(__file__).resolve().parent
out=Path(os.environ.get('INHARITENSE_BACKUP_DIR', base/'backups')).resolve()
out.mkdir(parents=True,exist_ok=True)
url=make_url(database_url())
stamp=datetime.now().strftime('%Y%m%d-%H%M%S-%f')
if url.get_backend_name()=='postgresql':
    if not shutil.which('pg_dump'):raise SystemExit('Install PostgreSQL client tools (pg_dump) first.')
    dest=out/f'inharitense-{stamp}.dump';temp=dest.with_suffix('.tmp')
    env=os.environ.copy()
    if url.password:env['PGPASSWORD']=url.password
    safe=url.set(drivername='postgresql',password=None)
    # Password goes via environment, not command-line. Do not log URL.
    try:
        subprocess.run(['pg_dump','--format=custom','--dbname='+safe.render_as_string(hide_password=False),'--file='+str(temp)],check=True,env=env)
        temp.chmod(0o600);temp.rename(dest)
    finally:temp.unlink(missing_ok=True)
else:
    source=Path(url.database).resolve()
    if not source.is_file():raise SystemExit('No SQLite database found.')
    dest=out/f'inharitense-{stamp}.db'
    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as a,sqlite3.connect(dest) as b:
        a.backup(b)
        if b.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise RuntimeError('Backup integrity check failed.')
    dest.chmod(0o600)
print(dest)
