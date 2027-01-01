"""Static checklist; not a substitute for live production verification."""
from pathlib import Path
root=Path(__file__).resolve().parent
required=['app.py','requirements.txt','Dockerfile','docker-compose.yml','.env.example','run_production.bat','README.md','backend/models.py','backend/database.py','backend/locations.py','tools/migrate_v11.py']
missing=[x for x in required if not (root/x).exists()]
app=(root/'app.py').read_text();backend=(root/'backend/database.py').read_text()
checks={'debug disabled':'debug=False' in app,'production secret required':'SECRET_KEY must be set in production' in app,'csrf enabled':'Invalid or missing CSRF token' in app,'SQLAlchemy/PostgreSQL support':'postgresql+psycopg://' in backend,'zero stock archive':'Only zero-stock items can be archived' in app,'production demo seed disabled':'fresh and not IS_PRODUCTION' in app,'location transaction service':'locations.stock_delta' in app and 'locations.transfer' in app}
print('Missing files:',missing or 'none')
for k,v in checks.items():print(f'{k}:', 'PASS' if v else 'FAIL')
