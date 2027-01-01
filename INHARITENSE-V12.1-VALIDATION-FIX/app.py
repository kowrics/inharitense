from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, Response, abort, send_file
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, timedelta, date
from io import BytesIO, StringIO
from pathlib import Path
import sqlite3, os, csv, math, secrets, logging, time, json, calendar, hmac
from contextlib import contextmanager
import uuid, hashlib
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from werkzeug.routing import BaseConverter
from backend.database import ENGINE, DBConn, create_schema, model_row, typed_values
from backend.models import User, Inventory, Movement, CategorySetting, RequestSubmissionEvent, InventoryDeletionLog, LoginThrottle, ForecastDemoMovement, new_id
from backend import locations
from xml.sax.saxutils import escape as xml_escape

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get('INHARITENSE_DB_PATH') or BASE_DIR / 'inharitense.db')
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
IS_POSTGRES = ENGINE.dialect.name == 'postgresql'
APP_ENV = os.environ.get('APP_ENV', 'development').lower()
IS_PRODUCTION = APP_ENV == 'production'

app = Flask(__name__)
class UUIDStringConverter(BaseConverter):
    regex = r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}'
    def to_python(self,value): return str(uuid.UUID(value))
app.url_map.converters['uuidstr']=UUIDStringConverter
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY') or ('inharitense-dev-secret-change-me' if not IS_PRODUCTION else None),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=IS_PRODUCTION,
    SESSION_COOKIE_SAMESITE='Lax',
    PERMANENT_SESSION_LIFETIME=timedelta(minutes=30),
    SESSION_REFRESH_EACH_REQUEST=False,
    MAX_CONTENT_LENGTH=3 * 1024 * 1024,
)
if IS_PRODUCTION and not app.config['SECRET_KEY']:
    raise RuntimeError('SECRET_KEY must be set in production.')

logging.basicConfig(level=os.environ.get('LOG_LEVEL', 'INFO').upper(), format='%(asctime)s %(levelname)s %(message)s')
logger = logging.getLogger('inharitense')

CATEGORIES=['PPE & Infection Control','Health & Safety','Office Operations','IT & BPO Equipment','Facility & Sanitation']
ROLE_LABELS={r:r for r in ('Super User','Admin','Inventory Manager','Encoder','Requisition Officer','Finance','Report Generator','Employee')}
ROLE_CATEGORIES={r:CATEGORIES for r in ROLE_LABELS}
INVENTORY_ROLES=('Super User','Admin','Inventory Manager','Encoder')
MANAGER_ROLES=('Super User','Admin','Inventory Manager')
VENDOR_ROLES=('Super User','Admin','Requisition Officer')
PROCUR_ROLES=('Super User','Admin','Inventory Manager','Requisition Officer','Encoder','Finance')
REPORT_ROLES=('Super User','Admin','Inventory Manager','Report Generator','Finance','Requisition Officer')
FORECAST_ROLES=('Super User','Admin','Inventory Manager','Encoder','Report Generator')
REQUEST_REVIEW_ROLES=('Super User','Encoder')
DEFAULT_USERS=[('HR Head','hr@ecmci.com','Super User','All','hr123'),('Purchasing Officer','purchasing@ecmci.com','Requisition Officer','Procurement','purchase123'),('IT Custodian','it@ecmci.com','Encoder','IT & BPO Equipment','it123'),('Department Employee','employee@ecmci.com','Employee','Office Operations','employee123')]
DEFAULT_INVENTORY=[
('PPE-001','ECMCI-PPE-001','Surgical Masks (box)','PPE & Infection Control','box',42,60,18,450,'MedSure Supplies PH','HR / Admin','Good','2026-06-02',None),('PPE-002','ECMCI-PPE-002','Nitrile Gloves (box)','PPE & Infection Control','box',18,40,15,380,'MedSure Supplies PH','HR / Admin','Good','2026-06-02',None),('PPE-003','ECMCI-PPE-003','Alcohol / Hand Sanitizer (500ml)','PPE & Infection Control','bottle',26,40,10,120,'MedSure Supplies PH','HR / Admin','Good','2026-05-10','2026-09-20'),('PPE-004','ECMCI-PPE-004','Disinfectant Wipes (pack)','PPE & Infection Control','pack',12,30,12,95,'CleanPro Solutions','HR / Admin','Good','2026-05-10','2027-01-15'),
('HSE-001','ECMCI-HSE-001','First Aid Kit','Health & Safety','kit',6,10,3,850,'SafeCare Equipment','HR / Admin','Good','2026-03-18',None),('HSE-002','ECMCI-HSE-002','Digital Thermometer','Health & Safety','piece',8,12,4,350,'SafeCare Equipment','HR / Admin','Good','2026-03-18',None),('HSE-003','ECMCI-HSE-003','Disposable Face Shield','Health & Safety','piece',14,25,8,60,'SafeCare Equipment','HR / Admin','Good','2026-04-22',None),
('OFF-001','ECMCI-OFF-001','Bond Paper (ream)','Office Operations','ream',58,100,25,220,'OfficeHub Philippines','Purchasing','Good','2026-07-01',None),('OFF-002','ECMCI-OFF-002','Printer Ink Cartridge','Office Operations','cartridge',14,25,7,650,'OfficeHub Philippines','Purchasing','Good','2026-07-01',None),('OFF-003','ECMCI-OFF-003','Ballpen (box)','Office Operations','box',9,40,12,150,'OfficeHub Philippines','Purchasing','Good','2026-06-15',None),
('ITB-001','ECMCI-ITB-001','Headset','IT & BPO Equipment','piece',32,45,15,1200,'TechServe BPO Systems','IT Custodian','Good','2026-02-10',None),('ITB-002','ECMCI-ITB-002','Laptop (Dell Latitude)','IT & BPO Equipment','piece',24,30,8,32000,'TechServe BPO Systems','IT Custodian','Good','2026-01-20',None),('ITB-003','ECMCI-ITB-003','LCD Monitor 24"','IT & BPO Equipment','piece',12,30,15,6500,'TechServe BPO Systems','IT Custodian','Good','2026-01-20',None),
('FAC-001','ECMCI-FAC-001','Tissue (pack)','Facility & Sanitation','pack',65,80,20,85,'CleanPro Solutions','Purchasing','Good','2026-07-20',None),('FAC-002','ECMCI-FAC-002','Heavy-Duty Trash Bags (roll)','Facility & Sanitation','roll',18,30,10,180,'CleanPro Solutions','Purchasing','Good','2026-07-20',None),('FAC-003','ECMCI-FAC-003','Surface Disinfectant (1L)','Facility & Sanitation','bottle',7,15,6,150,'CleanPro Solutions','Purchasing','Good','2026-06-05','2026-09-25')]
DEFAULT_VENDORS=[('MedSure Supplies PH','PPE & Infection Control','Masks, Gloves, Sanitizer','Active'),('CleanPro Solutions','Facility & Sanitation','Wipes, Disinfectant, Tissue','Active'),('OfficeHub Philippines','Office Operations','Paper, Ink, Ballpen','Active'),('TechServe BPO Systems','IT & BPO Equipment','Headsets, Laptops, Monitors','Active'),('SafeCare Equipment','Health & Safety','First Aid, Thermometers','Active')]

def db(): return DBConn()
def now(): return datetime.now().isoformat(timespec='microseconds')
def dt_display(v):
    try:return datetime.fromisoformat(v).strftime('%b %d, %Y · %I:%M %p').replace('· 0','· ')
    except:return str(v or '')
app.jinja_env.filters['dt']=dt_display

def init_db():
    create_schema(); c=db()
    count=c.execute('SELECT COUNT(*) n FROM users').fetchone()['n']
    bootstrap_email=os.environ.get('BOOTSTRAP_ADMIN_EMAIL','').strip().lower(); bootstrap_pw=os.environ.get('BOOTSTRAP_ADMIN_PASSWORD',''); bootstrap_name=os.environ.get('BOOTSTRAP_ADMIN_NAME','HR Administrator').strip()
    fresh=count==0
    for cat,prefix in CATEGORY_PREFIX.items():
        if not c.session.scalar(select(CategorySetting).where(CategorySetting.name==cat)):
            c.session.add(CategorySetting(name=cat,code=prefix))
    c.session.flush()
    if count==0:
        if IS_PRODUCTION:
            if not bootstrap_email or not bootstrap_pw: raise RuntimeError('Production database is empty. Set BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD for the first HR account.')
            users=[(bootstrap_name,bootstrap_email,'Super User','All',bootstrap_pw)]
        else: users=DEFAULT_USERS
        for name,email,role,dept,pw in users:c.execute('INSERT INTO users(name,email,password_hash,role,department,created_at) VALUES(?,?,?,?,?,?)',(name,email,generate_password_hash(pw),role,dept,now()))
    if fresh and not IS_PRODUCTION:
        for r in DEFAULT_INVENTORY:c.execute('INSERT INTO inventory(item_no,code,name,category,unit,qty,max_qty,min_qty,cost,vendor,custodian,condition,received_date,expiry,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(*r,now()))
    if fresh and not IS_PRODUCTION:
        for r in DEFAULT_VENDORS:c.execute('INSERT INTO vendors(name,category,supplies,status,updated_at) VALUES(?,?,?,?,?)',(*r,now()))
    if fresh and not IS_PRODUCTION:
        uid=c.execute("SELECT id FROM users WHERE role='Super User' LIMIT 1").fetchone()['id'];items=c.execute('SELECT id FROM inventory ORDER BY id').fetchall();seed=[(0,'in',8),(0,'out',3),(1,'out',4),(2,'out',2),(3,'in',5),(3,'out',3),(4,'out',1),(7,'out',7),(8,'out',3),(9,'out',4),(10,'out',2),(11,'out',2),(12,'out',1),(13,'in',6),(14,'out',4),(15,'out',2),(0,'out',4),(1,'in',10),(7,'out',5),(10,'out',1)]
        for idx,(item_idx,typ,q) in enumerate(seed):
            d=datetime.now()-timedelta(days=6-(idx%7),hours=(idx*3)%12); item=items[item_idx%len(items)];c.execute('INSERT INTO movements(inventory_id,movement_type,quantity,note,by_user,created_at) VALUES(?,?,?,?,?,?)',(item['id'],typ,q,'Demo historical transaction',uid,d.isoformat(timespec='microseconds')))
    if fresh:
        for item in c.session.scalars(select(Inventory)):
            item.category_id=c.session.scalar(select(CategorySetting.id).where(CategorySetting.name==item.category))
            locations.seed(c,item,item.location)
    c.commit();c.close()

# ---- Security ----
def csrf_token():
    if not session.get('_csrf'): session['_csrf']=secrets.token_urlsafe(32)
    return session['_csrf']
app.jinja_env.globals['csrf_token']=csrf_token

@app.before_request
def protect_request():
    if request.method in ('POST','PUT','PATCH','DELETE'):
        supplied=request.headers.get('X-CSRFToken') or request.form.get('_csrf')
        if not supplied or not secrets.compare_digest(supplied, session.get('_csrf','')):
            abort(400, description='Invalid or missing CSRF token.')
    if request.endpoint not in ('static','login','forgot_password','logout','account_settings'):
        u=current_user()
        if u and u['must_change_password']:
            if request.path.startswith('/api/'): return jsonify(error='Change your temporary password first.'),403
            return redirect(url_for('account_settings'))
        if u and not request.path.startswith('/api/') and request.endpoint != 'session_keepalive':
            session.modified=True

@app.after_request
def security_headers(resp):
    resp.headers['X-Content-Type-Options']='nosniff';resp.headers['X-Frame-Options']='DENY';resp.headers['Referrer-Policy']='strict-origin-when-cross-origin';resp.headers['Permissions-Policy']='camera=(self), microphone=()';resp.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; font-src https://fonts.gstatic.com; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
    if request.endpoint!='static': resp.headers['Cache-Control']='no-store'
    if IS_PRODUCTION: resp.headers['Strict-Transport-Security']='max-age=31536000; includeSubDomains'
    return resp

def throttle_key(ip):
    return hashlib.sha256(str(ip).encode()).hexdigest()
def login_allowed(ip):
    c=db()
    try:
        row=c.session.get(LoginThrottle,throttle_key(ip))
        return not row or float(row.blocked_until)<=time.time()
    finally:c.close()
def record_login_failure(ip):
    with transaction() as c:
        key=throttle_key(ip);row=c.session.get(LoginThrottle,key);t=time.time()
        if row is None:
            row=LoginThrottle(key=key,failures=0,blocked_until=0,last_seen=t);c.session.add(row)
        if t-float(row.last_seen)>300:row.failures=0
        row.failures+=1;row.last_seen=t
        if row.failures>=5:row.blocked_until=t+300;row.failures=0
def clear_login_failures(ip):
    with transaction() as c:
        row=c.session.get(LoginThrottle,throttle_key(ip))
        if row:c.session.delete(row)

def current_user():
    uid=session.get('user_id');
    if not uid:return None
    try:uid=identifier(uid)
    except ValueError:session.clear();return None
    c=db()
    try:
        obj=c.session.get(User,uid);u=model_row(obj) if obj and obj.active else None
    finally:c.close()
    if not u or session.get('auth_version') != u['auth_version']:
        session.clear()
        return None
    return u

def audit(action,item_no=None):
    u=current_user();c=db();c.execute('INSERT INTO audit_logs(user_id,action,item_no,created_at) VALUES(?,?,?,?)',(u['id'] if u else None,action,item_no,now()));c.commit();c.close()
def allowed(cat):
    u=current_user();return bool(u and cat in ROLE_CATEGORIES.get(u['role'],[]))
def get_item(iid):
    c=db()
    try:
        obj=c.session.get(Inventory,iid)
        return model_row(obj) if obj and not obj.deleted_at else None
    finally:c.close()
def login_required(f):
    @wraps(f)
    def w(*a,**k):
        if not current_user():
            if request.path.startswith('/api/'): return jsonify(error='Sign in again.'),401
            return redirect(url_for('login'))
        return f(*a,**k)
    return w
def roles(*allowed_roles):
    def deco(f):
        @wraps(f)
        def w(*a,**k):
            u=current_user()
            if not u:return redirect(url_for('login'))
            if u['role'] not in allowed_roles:abort(403)
            return f(*a,**k)
        return w
    return deco
def notify(role,title,message,kind='info',user_id=None,conn=None,dedupe_key=None):
    """Per-recipient read state, and mail delivery only after successful commit."""
    c=conn or db()
    recipients=[]
    try:
        if user_id:
            users=c.execute('SELECT id,email FROM users WHERE id=? AND active=1',(user_id,)).fetchall()
        elif role:
            users=c.execute('SELECT id,email FROM users WHERE role=? AND active=1',(role,)).fetchall()
        else:users=[]
        for user in users:
            key=dedupe_key+':'+user['id'] if dedupe_key else None
            if key and c.execute('SELECT 1 FROM notifications WHERE dedupe_key=?',(key,)).fetchone():continue
            c.execute('INSERT INTO notifications(recipient_user,title,message,kind,created_at,dedupe_key) VALUES(?,?,?,?,?,?)',(user['id'],title,message,kind,now(),key))
            recipients.append(user['email'])
        if recipients:c.after_commit.append(lambda:send_email(recipients,title,message))
        if not conn:c.commit()
    finally:
        if not conn:c.close()

def refresh_expiry_alerts():
    u=current_user()
    if not u or u['role'] not in MANAGER_ROLES:return
    cutoff=(date.today()+timedelta(days=30)).isoformat()
    with transaction() as c:
        for item in c.execute("SELECT * FROM inventory WHERE deleted_at IS NULL AND expiry IS NOT NULL AND expiry<=? AND qty>0",(cutoff,)).fetchall():
            notify(None,'Expiry reminder',f'{item["name"]} expires/expired on {item["expiry"]}. Review stock.','expiry',user_id=u['id'],conn=c,dedupe_key=f'expiry:{item["id"]}:{item["expiry"]}')

def send_email(recipients,subject,message):
    """Optional SMTP delivery; in-app notifications always remain available."""
    if not recipients or not os.environ.get('SMTP_HOST'): return
    import smtplib
    from email.message import EmailMessage
    msg=EmailMessage();msg['Subject']=f'INHARITENSE · {subject}';msg['From']=os.environ.get('SMTP_FROM',os.environ.get('SMTP_USER',''));msg['To']=', '.join(recipients);msg.set_content(message)
    try:
        with smtplib.SMTP(os.environ['SMTP_HOST'],int(os.environ.get('SMTP_PORT','587')),timeout=10) as server:
            if os.environ.get('SMTP_STARTTLS','1')=='1': server.starttls()
            if os.environ.get('SMTP_USER'): server.login(os.environ['SMTP_USER'],os.environ.get('SMTP_PASSWORD',''))
            server.send_message(msg)
    except Exception:
        logger.exception('SMTP notification failed; in-app notification was retained.')

def forecast_for(item,lead=None,safety=None):
    c=db();rows=c.execute("SELECT quantity,created_at FROM movements WHERE inventory_id=? AND movement_type='out' AND COALESCE(note,'')<>'Demo historical transaction' ORDER BY created_at DESC LIMIT 180",(item['id'],)).fetchall();c.close();cutoff=datetime.now()-timedelta(days=30);used=sum(r['quantity'] for r in rows if _parse_dt(r['created_at'])>=cutoff);daily=used/30 if used else max((item['max_qty']-item['qty'])/30,0.1)
    # Lead time and safety stock are now adjustable (HR/Purchasing can tune them on the Forecast
    # page); they fall back to sensible defaults (5-day lead, max(min_qty,3) safety) when not supplied.
    safety=safety if safety is not None else max(item['min_qty'],3);lead=lead if lead is not None else 5;review=14;days=max(0,(item['qty']-safety)/max(daily,.1));recommended=max(1,math.ceil(daily*(lead+review)));return {'daily':round(daily,2),'days_to_reorder':round(days,1),'recommended':recommended,'lead_time':lead,'safety':safety,'urgent':days<=lead+3,'sample_days':30}
def _parse_dt(s):
    try:return datetime.fromisoformat(s)
    except:return datetime.min

def dashboard_payload():
    u=current_user();cats=ROLE_CATEGORIES[u['role']];ph=','.join('?'*len(cats));c=db();inv=c.execute(f'SELECT * FROM inventory WHERE deleted_at IS NULL AND category IN ({ph}) ORDER BY category,name',cats).fetchall();value=sum(x['qty']*x['cost'] for x in inv);low=[x for x in inv if x['qty']<=x['min_qty'] and x['qty']>0];out=[x for x in inv if x['qty']==0];exp=[x for x in inv if x['expiry'] and x['expiry']<= (date.today()+timedelta(days=30)).isoformat()]
    if u['role']=='Super User':pending=c.execute("SELECT COUNT(*) n FROM requests WHERE status IN ('For Review','For Super User Approval','Approved') AND requester_id<>?",(u['id'],)).fetchone()['n']
    elif u['role']=='Encoder':pending=c.execute("SELECT COUNT(*) n FROM requests WHERE status IN ('For Review','Approved') AND requester_id<>?",(u['id'],)).fetchone()['n']
    else:pending=c.execute("SELECT COUNT(*) n FROM requests WHERE requester_id=? AND status NOT IN ('Fulfilled','Rejected by Purchasing','Rejected by HR','Rejected by Encoder','Rejected by Super User')",(u['id'],)).fetchone()['n']
    recent=c.execute(f'SELECT m.*,i.name,i.item_no,i.unit,u.name by_name FROM movements m JOIN inventory i ON i.id=m.inventory_id LEFT JOIN users u ON u.id=m.by_user WHERE i.category IN ({ph}) ORDER BY m.created_at DESC LIMIT 12',cats).fetchall();days=[]
    for n in range(6,-1,-1):
        d=date.today()-timedelta(days=n);start=d.isoformat();end=(d+timedelta(days=1)).isoformat();r=c.execute(f"SELECT COALESCE(SUM(CASE WHEN m.movement_type='in' THEN quantity ELSE 0 END),0) ins,COALESCE(SUM(CASE WHEN m.movement_type='out' THEN quantity ELSE 0 END),0) outs,COUNT(*) cnt FROM movements m JOIN inventory i ON i.id=m.inventory_id WHERE i.category IN ({ph}) AND m.created_at>=? AND m.created_at<?",(*cats,start,end)).fetchone();days.append({'label':d.strftime('%b %d'),'in':r['ins'],'out':r['outs'],'count':r['cnt']})
    bycat=[]
    for cat in cats:
        r=c.execute('SELECT COALESCE(SUM(qty),0) qty,COALESCE(SUM(min_qty),0) min_qty,COUNT(*) items FROM inventory WHERE deleted_at IS NULL AND category=?',(cat,)).fetchone();bycat.append({'category':cat,'qty':r['qty'],'min':r['min_qty'],'items':r['items']})
    health={'healthy':sum(1 for x in inv if x['qty']>x['min_qty']),'reorder':sum(1 for x in inv if 0<x['qty']<=x['min_qty']),'out':len(out)};requests_count=c.execute("SELECT COUNT(*) n FROM requisitions WHERE status IN ('Pending Approval','Approved','Ordered','Partially Received')").fetchone()['n'];unread=c.execute("SELECT COUNT(*) n FROM notifications WHERE read_flag=0 AND (recipient_role=? OR recipient_user=?)",(u['role'],u['id'])).fetchone()['n'];c.close();return {'total_items':len(inv),'categories':len(cats),'low':len(low),'out':len(out),'expiring':len(exp),'pending':pending,'pending_all':requests_count,'value':round(value,2),'movements':days,'category_levels':bycat,'health':health,'recent':[dict(x) for x in recent],'unread':unread}

@app.context_processor
def inject():
    u=current_user()
    cats=ROLE_CATEGORIES[u['role']] if u else CATEGORIES
    counts={}
    if u:
        c=db();rows=c.execute('SELECT category, COUNT(*) n FROM inventory WHERE deleted_at IS NULL GROUP BY category').fetchall();c.close()
        counts={r['category']:r['n'] for r in rows}
    return {'me':u,'role_labels':ROLE_LABELS,'categories':cats,'category_counts':counts}

@app.route('/login',methods=['GET','POST'])
def login():
    if current_user():return redirect(url_for('dashboard'))
    if request.method=='POST':
        ip=request.remote_addr or 'unknown'
        if not login_allowed(ip):flash('Too many failed attempts. Try again in 5 minutes.','error');return render_template('login.html'),429
        email=request.form.get('email','').strip().lower();pw=request.form.get('password','');c=db();u=c.execute('SELECT * FROM users WHERE lower(email)=? AND active=1',(email,)).fetchone()
        if not u or len(pw)>1024 or not check_password_hash(u['password_hash'],pw):c.close();record_login_failure(ip);flash('Invalid email or password.','error')
        else:
            c.execute('UPDATE users SET last_login=? WHERE id=?',(now(),u['id']));c.commit();c.close();clear_login_failures(ip);session.clear();session['user_id']=u['id'];session['auth_version']=u['auth_version'];session.permanent=True;csrf_token();audit('Signed in to the inventory system');return redirect(url_for('account_settings' if u['must_change_password'] else 'dashboard'))
    return render_template('login.html')
@app.route('/logout')
def logout():
    if current_user():audit('Signed out of the inventory system')
    session.clear();return redirect(url_for('login'))

@app.route('/')
@login_required
def dashboard():
    refresh_expiry_alerts()
    return render_template('dashboard.html',data=dashboard_payload())
@app.route('/inventory')
@login_required
@roles(*INVENTORY_ROLES)
def inventory_page():
    u=current_user();cats=ROLE_CATEGORIES[u['role']];ph=','.join('?'*len(cats));c=db();items=c.execute(f'SELECT * FROM inventory WHERE deleted_at IS NULL AND category IN ({ph}) ORDER BY category,name',cats).fetchall();items=attach_locations(c,items);vendors=c.execute("SELECT name FROM vendors WHERE status='Active' ORDER BY name").fetchall();c.close()
    selected_category=request.args.get('category','')
    if selected_category not in cats:selected_category=''
    return render_template('inventory.html',items=[dict(x) for x in items],vendors=vendors,can_edit=u['role'] in INVENTORY_ROLES,selected_category=selected_category)

CATEGORY_PREFIX={'PPE & Infection Control':'PPE','Health & Safety':'HSE','Office Operations':'OFF','IT & BPO Equipment':'ITB','Facility & Sanitation':'FAC'}
@app.route('/api/inventory/next-code')
@login_required
@roles(*INVENTORY_ROLES)
def api_next_code():
    """Suggests the next item number for a category (e.g. PPE-005), matching the existing
    naming convention, so HR/Purchasing/IT don't have to invent one by hand. Still editable —
    this is a suggestion, not a lock."""
    cat=(request.args.get('category') or '').strip()
    prefix=CATEGORY_PREFIX.get(cat)
    if not prefix or not allowed(cat):return jsonify(error='Unknown or unauthorized category.'),400
    c=db();rows=c.execute("SELECT item_no FROM inventory WHERE item_no LIKE ?",(f'{prefix}-%',)).fetchall();c.close()
    nums=[]
    for r in rows:
        tail=r['item_no'].split('-')[-1]
        if tail.isdigit():nums.append(int(tail))
    next_n=(max(nums)+1) if nums else 1
    item_no=f'{prefix}-{next_n:03d}'
    return jsonify(item_no=item_no,code=f'ECMCI-{item_no}')
@app.route('/api/inventory',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def api_inventory_save():
    data=request.get_json(silent=True) or request.form
    try:
        with transaction() as c:
            iid=save_inventory(c,data,request.files.get('image'))
        return jsonify(ok=True,id=iid,message='Inventory saved.')
    except ValueError as e:return jsonify(error=str(e)),400
    except (IntegrityError,sqlite3.IntegrityError):return jsonify(error='Duplicate item number, name or code.'),409

@app.route('/api/inventory/<uuidstr:iid>',methods=['DELETE'])
@login_required
@roles('Super User')
def api_inventory_delete(iid):
    data=request.get_json(silent=True) or request.form
    reason=(data.get('reason') or '').strip()
    if not 10<=len(reason)<=1000:return jsonify(error='Enter a deletion reason (10–1000 characters).'),400
    with transaction() as c:
        item=c.execute('SELECT * FROM inventory WHERE id=?',(iid,)).fetchone()
        if not item:return jsonify(error='Item not found.'),404
        if item['deleted_at']:return jsonify(error='Item already archived.'),409
        if item['qty']:return jsonify(error='Only zero-stock items can be archived. Resolve stock before archiving.'),409
        counts={table:c.execute(f'SELECT COUNT(*) n FROM {table} WHERE inventory_id=?',(iid,)).fetchone()['n'] for table in ('movements','requests','assignments','audit_counts','adjustments','disposals','requisitions','transfers','maintenance')}
        if c.execute("SELECT 1 FROM transfers WHERE inventory_id=? AND status='Pending'",(iid,)).fetchone():return jsonify(error='Resolve pending transfers before archiving.'),409
        if c.execute("SELECT 1 FROM requests WHERE inventory_id=? AND status NOT IN ('Fulfilled','Rejected by Encoder','Rejected by Super User','Rejected by Purchasing','Rejected by HR')",(iid,)).fetchone():return jsonify(error='Resolve pending item requests before archiving.'),409
        if c.execute("SELECT 1 FROM requisitions r LEFT JOIN purchase_orders o ON o.requisition_id=r.id WHERE r.inventory_id=? AND r.status NOT IN ('Rejected','Declined','Cancelled') AND (o.status IS NULL OR o.status<>'Received')",(iid,)).fetchone():return jsonify(error='Resolve open procurement records before archiving.'),409
        obj=locations.lock_item(c,iid);locations.validate(c,obj)
        user=current_user();obj.deleted_at=datetime.now();obj.deleted_by=user['id'];obj.deletion_reason=reason
        c.session.add(InventoryDeletionLog(inventory_id=iid,item_no=item['item_no'],item_name=item['name'],deleted_by=user['id'],deleted_by_name=user['name'],deleted_at=obj.deleted_at,reason=reason,item_snapshot=item,related_counts=counts))
        audit_in(c,f'Archived item: {item["name"]} · {reason}',item['item_no'])
    return jsonify(ok=True,message='Inventory item archived.')

@app.route('/api/movement',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def api_movement():
    data=request.get_json(silent=True) or request.form
    try:
        iid=identifier(data.get('inventory_id'));qty=positive(data.get('quantity'));typ=data.get('movement_type')
        if typ not in ('in','out'):raise ValueError('Invalid movement type.')
        with transaction() as c:
            item=fetch_item(c,iid)
            newq=change_stock(c,item,qty if typ=='in' else -qty,str(data.get('note') or '').strip(),data.get('location'))
        return jsonify(ok=True,qty=newq,message=f'Stock {typ.upper()} recorded.')
    except ValueError as e:return jsonify(error=str(e)),400

@app.route('/requests')
@login_required
def requests_page():
    u=current_user()
    sql='SELECT r.*,i.name item_name,i.item_no,i.unit,u.name requester,u.email requester_email FROM requests r JOIN inventory i ON i.id=r.inventory_id JOIN users u ON u.id=r.requester_id'
    rows=query(sql+('' if u['role'] in REQUEST_REVIEW_ROLES else ' WHERE requester_id=?')+' ORDER BY r.created_at DESC',() if u['role'] in REQUEST_REVIEW_ROLES else (u['id'],))
    return render_template('requests.html',requests=rows,items=inventory_rows())

@app.route('/requests/create',methods=['POST'])
@login_required
def request_create():
    u=current_user()
    try:
        iid=identifier(request.form.get('inventory_id'));qty=positive(request.form.get('quantity'))
        with transaction() as c:
            item=fetch_item(c,iid);reqno=ref('REQ')
            c.execute('INSERT INTO requests(request_no,inventory_id,quantity,purpose,requester_id,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)',(reqno,iid,qty,request.form.get('purpose','').strip(),u['id'],'For Review',now(),now()))
            c.session.add(RequestSubmissionEvent(user_id=u['id'],request_id=c.last_insert_id,submitted_at=datetime.now()))
            audit_in(c,f'Submitted stock request {reqno}',item['item_no'])
            notify('Encoder','New stock request',f'{reqno} · {item["name"]} · {qty} {item["unit"]}','request',conn=c)
        flash(f'{reqno} sent for review.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('requests_page'))

@app.route('/requests/<uuidstr:rid>/action',methods=['POST'])
@login_required
@roles(*REQUEST_REVIEW_ROLES)
def request_action(rid):
    u=current_user();action=request.form.get('action');note=request.form.get('note','').strip()
    try:
        with transaction() as c:
            r=c.execute('SELECT * FROM requests WHERE id=?',(rid,)).fetchone()
            if not r:abort(404)
            if r['requester_id']==u['id']:abort(403)
            item=fetch_item(c,r['inventory_id']);status=r['status'];newstatus=status
            if action in ('endorse','reject_purchasing') and status=='For Review':
                newstatus='For Super User Approval' if action=='endorse' else 'Rejected by Encoder'
            elif action in ('approve','reject_hr') and status=='For Super User Approval' and u['role']=='Super User':
                newstatus='Approved' if action=='approve' else 'Rejected by Super User'
            elif action=='fulfill' and status=='Approved':
                change_stock(c,item,-r['quantity'],f'Fulfilled {r["request_no"]}',request.form.get('location'))
                newstatus='Fulfilled'
            elif action!='note':abort(403)
            col='purchasing' if (action in ('endorse','reject_purchasing') or u['role']=='Encoder') else 'hr'
            c.execute(f"UPDATE requests SET status=?,{col}_note=COALESCE(NULLIF(?,''),{col}_note),{col}_by=?,{col}_at=?,updated_at=? WHERE id=?",(newstatus,note,u['id'],now(),now(),rid))
            audit_in(c,f'{action}: {r["request_no"]}',item['item_no'])
            if newstatus!=status:
                notify('',f'Request {newstatus}',r['request_no'],'request',user_id=r['requester_id'],conn=c)
                if newstatus=='For Super User Approval':notify('Super User','Request ready for approval',r['request_no'],'approval',conn=c)
                if newstatus=='Approved':notify('Encoder','Request ready for release',r['request_no'],'request',conn=c)
        flash('Request updated.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('requests_page'))

@app.route('/vendors')
@login_required
@roles(*VENDOR_ROLES)
def vendors_page():
    c=db();vendors=c.execute('SELECT * FROM vendors ORDER BY category,name').fetchall();c.close();return render_template('vendors.html',vendors=vendors)
@app.route('/vendors/save',methods=['POST'])
@login_required
@roles(*VENDOR_ROLES)
def vendor_save():
    name=(request.form.get('name') or '').strip()
    if not name:flash('Vendor name is required.','error');return redirect(url_for('vendors_page'))
    c=db()
    try:c.execute('INSERT INTO vendors(name,category,supplies,status,contact,email,updated_at) VALUES(?,?,?,?,?,?,?)',(name,request.form.get('category'),request.form.get('supplies'),request.form.get('status','Active'),request.form.get('contact'),request.form.get('email'),now()));c.commit();audit(f'Created vendor: {name}');flash('Vendor added.','success')
    except Exception:c.rollback();flash('That vendor already exists or could not be saved.','error')
    c.close();return redirect(url_for('vendors_page'))
@app.route('/users')
@login_required
@roles('Super User','Admin')
def users_page():
    return render_users()

@app.route('/users/create',methods=['POST'])
@login_required
@roles('Super User','Admin')
def user_create():
    name=request.form.get('name','').strip();email=request.form.get('email','').strip().lower();role=request.form.get('role','');dept=request.form.get('department','').strip()
    values=dict(name=name[:100],email=email[:254],role=role,department=dept[:100])
    errors=[]
    if not 2<=len(name)<=100:errors.append('Enter an employee name of 2–100 characters.')
    if not valid_email(email):errors.append('Enter a valid work email address (e.g. name@company.com).')
    if role not in ROLE_LABELS:errors.append('Choose a valid system role.')
    elif role in ('Super User','Admin') and current_user()['role']!='Super User':errors.append('You do not have permission to create that role.')
    if len(dept)>100:errors.append('Department must be 100 characters or fewer.')
    if errors:
        for message in errors:flash(message,'error')
        return render_users(account_values=values,reopen_create=True),400
    password=temporary_password()
    with transaction() as c:
        if c.execute('SELECT 1 FROM users WHERE lower(email)=?',(email,)).fetchone():
            flash('That email already exists.','error');return render_users(account_values=values,reopen_create=True),409
        c.execute('INSERT INTO users(name,email,password_hash,role,department,created_at,must_change_password) VALUES(?,?,?,?,?,?,1)',(name,email,generate_password_hash(password),role,dept,now()))
        audit_in(c,f'Created user: {name}')
    return render_users(dict(kind='created',name=name,email=email,password=password))

@app.route('/users/<uuidstr:uid>/toggle',methods=['POST'])
@login_required
@roles('Super User','Admin')
def user_toggle(uid):
    u=current_user()
    with transaction() as c:
        target=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not target:abort(404)
        if uid==u['id'] or (target['role'] in ('Super User','Admin') and u['role']!='Super User'):abort(403)
        c.execute('UPDATE users SET active=CASE active WHEN 1 THEN 0 ELSE 1 END,auth_version=auth_version+1 WHERE id=?',(uid,))
        audit_in(c,f'Toggled user account: {uid}')
    return redirect(url_for('users_page'))

@app.route('/forecast')
@login_required
@roles(*FORECAST_ROLES)
def forecast_page():
    u=current_user();cats=ROLE_CATEGORIES[u['role']];ph=','.join('?'*len(cats));c=db();items=c.execute(f'SELECT * FROM inventory WHERE deleted_at IS NULL AND category IN ({ph}) ORDER BY category,name',cats).fetchall();c.close();return render_template('forecast.html',items=items)
@app.route('/api/forecast/<uuidstr:iid>')
@login_required
@roles(*FORECAST_ROLES)
def forecast_api(iid):
    return forecast_response(iid,False)

@app.route('/api/forecast-demo/<uuidstr:iid>')
@login_required
@roles(*FORECAST_ROLES)
def forecast_demo(iid):
    return forecast_response(iid,True)

@app.route('/api/notifications')
@login_required
def notifications_api():
    u=current_user();c=db();rows=c.execute('SELECT * FROM notifications WHERE (recipient_role=? OR recipient_user=?) ORDER BY created_at DESC LIMIT 30',(u['role'],u['id'])).fetchall();c.close();return jsonify([dict(r) for r in rows])
@app.route('/api/notifications/read',methods=['POST'])
@login_required
def notifications_read():
    u=current_user();c=db();c.execute('UPDATE notifications SET read_flag=1 WHERE recipient_role=? OR recipient_user=?',(u['role'],u['id']));c.commit();c.close();return jsonify(ok=True)

@app.route('/reports/<kind>')
@login_required
@roles('Super User','Admin','Inventory Manager','Report Generator','Finance','Requisition Officer')
def report(kind):
    return export_legacy(kind,'csv')

@app.route('/reports/xlsx/<kind>')
@login_required
@roles('Super User','Admin','Inventory Manager','Report Generator','Finance','Requisition Officer')
def report_xlsx(kind):
    return export_legacy(kind,'xlsx')

@app.route('/api/dashboard')
@login_required
def api_dashboard():return jsonify(dashboard_payload())
@app.route('/api/scan')
@login_required
@roles(*INVENTORY_ROLES)
def api_scan():
    q=request.args.get('q','').strip().lower();c=db();item=c.execute('SELECT * FROM inventory WHERE deleted_at IS NULL AND (lower(item_no)=? OR lower(code)=?)',(q,q)).fetchone();c.close()
    if not item or not allowed(item['category']):return jsonify(found=False),404
    return jsonify(found=True,item=dict(item))

@app.errorhandler(400)
def bad_request(e):
    if request.path.startswith('/api/'):return jsonify(error=str(e.description)),400
    return render_template('error.html',code=400,title='Request could not be processed',message=getattr(e,'description','Invalid request.')),400
@app.errorhandler(403)
def forbidden(e):
    if request.path.startswith('/api/'):return jsonify(error=str(e.description)),403
    return render_template('error.html',code=403,title='Access restricted',message='Your account does not have permission to view or change this area.'),403
@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/'):return jsonify(error=str(e.description)),404
    return render_template('error.html',code=404,title='Not found',message='The requested record or page could not be found.'),404
@app.errorhandler(500)
def server_error(e):
    logger.exception('Unhandled application error')
    if request.path.startswith('/api/'):return jsonify(error='Unexpected server error.'),500
    return render_template('error.html',code=500,title='Something went wrong',message='The system encountered an unexpected error. Check the server logs for details.'),500

# V11 extensions added below.
# ---- V11 frontend compatibility / database migrations ----
@contextmanager
def transaction():
    c=db()
    try:
        if not IS_POSTGRES:c.execute('BEGIN IMMEDIATE')
        else:c.execute('SELECT pg_advisory_xact_lock(761124)')
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise
    finally:c.close()

def query(sql,params=()):
    c=db()
    try:return [dict(r) for r in c.execute(sql,params).fetchall()]
    finally:c.close()

def inventory_rows():
    c=db()
    try:
        items=c.execute('SELECT * FROM inventory WHERE deleted_at IS NULL ORDER BY category,name').fetchall()
        return attach_locations(c,items)
    finally:c.close()

def attach_locations(c,items):
    rows=c.execute('SELECT inventory_id,location,quantity FROM inventory_locations ORDER BY location_key').fetchall()
    grouped={}
    for r in rows:grouped.setdefault(r['inventory_id'],[]).append({'location':r['location'],'quantity':r['quantity']})
    for item in items:item['locations']=grouped.get(item['id'],[])
    return items

@app.context_processor
def location_context():
    return {'location_options':lambda iid: locations_for(iid)}
def locations_for(iid):
    return query('SELECT location,quantity FROM inventory_locations WHERE inventory_id=? ORDER BY location_key',(iid,))


def ref(prefix):
    return f'{prefix}-{datetime.now():%Y%m%d%H%M%S}-{secrets.token_hex(3).upper()}'

def positive(value,minimum=1,maximum=100000000):
    try:
        n=int(str(value))
        if minimum<=n<=maximum:return n
    except (ValueError,TypeError):pass
    raise ValueError(f'Enter a whole number from {minimum} to {maximum}.')

def identifier(value):
    try:return str(uuid.UUID(str(value)))
    except (ValueError,TypeError,AttributeError):raise ValueError('Select a valid record.')

def amount(value):
    try:
        n=float(value or 0)
        if math.isfinite(n) and 0<=n<=1000000000:return n
    except (ValueError,TypeError):pass
    raise ValueError('Enter a valid non-negative amount.')

def text_value(value,minimum=0,maximum=1000):
    value=str(value or '').strip()
    if not minimum<=len(value)<=maximum:raise ValueError(f'Enter text between {minimum} and {maximum} characters.')
    return value

def date_value(value,required=False):
    value=str(value or '').strip()
    if not value and not required:return None
    try:return date.fromisoformat(value).isoformat()
    except ValueError:raise ValueError('Enter a valid date.')

def fetch_item(c,iid):
    return model_row(locations.lock_item(c,iid))

def audit_in(c,action,item_no=None):
    c.execute('INSERT INTO audit_logs(user_id,action,item_no,created_at) VALUES(?,?,?,?)',(session.get('user_id'),action,item_no,now()))

def change_stock(c,item,delta,note,location=None):
    obj=locations.lock_item(c,item['id'])
    if delta:
        locations.stock_delta(c,obj,delta,location,note,session.get('user_id'))
        c.session.add(Movement(inventory_id=obj.id,movement_type='in' if delta>0 else 'out',quantity=abs(delta),note=note,by_user=session.get('user_id'),created_at=datetime.now()))
        audit_in(c,f'Stock {"IN" if delta>0 else "OUT"}: {obj.name} x{abs(delta)} · {note}',obj.item_no)
        if obj.qty<=obj.min_qty<item['qty']:
            for role in MANAGER_ROLES:
                notify(role,'Low stock',f'{obj.name}: {obj.qty} {obj.unit} remaining (minimum {obj.min_qty}).','low_stock',conn=c)
    return obj.qty

def valid_email(value):
    import re
    return len(value)<=254 and bool(re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',value))

def temporary_password():
    return 'T9!'+secrets.token_urlsafe(16)

def render_users(credentials=None,account_values=None,reopen_create=False):
    users=query('SELECT id,name,email,role,department,active,created_at,reset_requested_at FROM users ORDER BY name')
    recent=sorted(users,key=lambda r:r['created_at'],reverse=True)[:5]
    return render_template('users.html',users=users,recent_accounts=recent,one_time_credentials=credentials,account_values=account_values or {},reopen_create=reopen_create)

@app.route('/session/keepalive')
def session_keepalive():
    if not current_user():return jsonify(error='Session expired.'),401
    session.modified=True
    return jsonify(ok=True)

@app.route('/settings',methods=['GET','POST'])
@login_required
def account_settings():
    u=current_user();errors=[]
    if request.method=='POST':
        section=request.form.get('save_section')
        if section=='profile' and not u['must_change_password']:
            try:
                name=text_value(request.form.get('name'),2,100);phone=text_value(request.form.get('phone'),0,40)
                with transaction() as c:
                    c.execute('UPDATE users SET name=?,phone=? WHERE id=?',(name,phone,u['id']))
                    audit_in(c,'Updated account profile')
                flash('Profile saved.','success');return redirect(url_for('account_settings'))
            except ValueError as e:errors.append(str(e))
        elif section=='password':
            old=request.form.get('current_password','');new=request.form.get('new_password','');confirm=request.form.get('confirm_password','')
            if not old:errors.append('Enter your current or temporary password.')
            elif not new:errors.append('Enter a new password.')
            elif not (10<=len(new)<=128 and any(ch.isalpha() for ch in new) and any(ch.isdigit() for ch in new)):errors.append('Use 10–128 characters including a letter and a number.')
            elif not confirm:errors.append('Confirm your new password.')
            elif new!=confirm:errors.append('New passwords do not match.')
            elif len(old)>1024 or not check_password_hash(u['password_hash'],old):errors.append('Incorrect current password.')
            elif new==old:errors.append('Choose a different password.')
            else:
                with transaction() as c:
                    updated=c.execute('UPDATE users SET password_hash=?,must_change_password=0,auth_version=auth_version+1,reset_requested_at=NULL WHERE id=? AND auth_version=?',(generate_password_hash(new),u['id'],u['auth_version']))
                    if updated.rowcount!=1:abort(403)
                    audit_in(c,'Changed account password')
                session['auth_version']=u['auth_version']+1;session.modified=True
                flash('Password updated successfully.','success');return redirect(url_for('dashboard'))
        else:errors.append('Change your temporary password first.')
    return render_template('settings.html',values=dict(u),errors=errors,must_change_password=bool(u['must_change_password']),show_password_requirement=bool(u['must_change_password']) and request.method=='GET')

@app.route('/forgot-password',methods=['POST'])
def forgot_password():
    email=request.form.get('email','').strip().lower()
    # Same response for existing and unknown accounts; prevent account enumeration.
    if valid_email(email):
        with transaction() as c:
            target=c.execute('SELECT id,reset_requested_at FROM users WHERE lower(email)=? AND active=1',(email,)).fetchone()
            if target and not target['reset_requested_at']:
                c.execute('UPDATE users SET reset_requested_at=? WHERE id=?',(now(),target['id']))
                notify('Super User','Password reset requested','An account has requested a password reset. Review Users.','account',conn=c)
    flash('If the account exists, your reset request has been sent. Contact a Super User for your temporary password.','success')
    return redirect(url_for('login'))

@app.route('/users/<uuidstr:uid>/reset-password',methods=['POST'])
@login_required
@roles('Super User')
def user_reset_password(uid):
    if uid==current_user()['id']:abort(403)
    password=temporary_password()
    with transaction() as c:
        target=c.execute('SELECT * FROM users WHERE id=?',(uid,)).fetchone()
        if not target:abort(404)
        if not target['reset_requested_at']:
            flash('No pending reset request for this account.','error');return redirect(url_for('users_page'))
        c.execute('UPDATE users SET password_hash=?,auth_version=auth_version+1,must_change_password=1,reset_requested_at=NULL WHERE id=?',(generate_password_hash(password),uid))
        audit_in(c,f'Reset password for {target["email"]}')
    return render_users(dict(kind='reset',name=target['name'],email=target['email'],password=password))

@app.route('/audit-trail')
@login_required
@roles('Super User','Admin')
def audit_trail_page():
    return render_template('audit_trail.html',audits=query('SELECT a.*,u.name user_name,u.role FROM audit_logs a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.created_at DESC'))

@app.route('/api/notifications/<uuidstr:nid>/read',methods=['POST'])
@login_required
def notification_read_one(nid):
    u=current_user()
    with transaction() as c:
        result=c.execute('UPDATE notifications SET read_flag=1 WHERE id=? AND (recipient_role=? OR recipient_user=?)',(nid,u['role'],u['id']))
        if not result.rowcount:return jsonify(error='Notification not found.'),404
    return jsonify(ok=True)

@app.route('/vendors/<uuidstr:vid>/update',methods=['POST'])
@login_required
@roles(*VENDOR_ROLES)
def vendor_update(vid):
    try:
        name=text_value(request.form.get('name'),1,200)
        with transaction() as c:
            if not c.execute('SELECT 1 FROM vendors WHERE id=?',(vid,)).fetchone():abort(404)
            if c.execute('SELECT 1 FROM vendors WHERE lower(name)=lower(?) AND id<>?',(name,vid)).fetchone():raise ValueError('Supplier name already exists.')
            old=c.execute('SELECT name FROM vendors WHERE id=?',(vid,)).fetchone()['name']
            c.execute('UPDATE vendors SET name=?,category=?,supplies=?,status=?,contact=?,email=?,updated_at=? WHERE id=?',(name,request.form.get('category'),request.form.get('supplies'),request.form.get('status','Active'),request.form.get('contact'),request.form.get('email'),now(),vid))
            c.execute('UPDATE inventory SET vendor=? WHERE vendor=?',(name,old))
            audit_in(c,f'Updated vendor {name}')
        flash('Supplier updated.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('vendors_page'))

@app.route('/vendors/<uuidstr:vid>/delete',methods=['POST'])
@login_required
@roles(*VENDOR_ROLES)
def vendor_delete(vid):
    with transaction() as c:
        v=c.execute('SELECT * FROM vendors WHERE id=?',(vid,)).fetchone()
        if not v:abort(404)
        if c.execute('SELECT 1 FROM purchase_orders WHERE vendor_id=?',(vid,)).fetchone() or c.execute('SELECT 1 FROM inventory WHERE vendor=?',(v['name'],)).fetchone():
            flash('Supplier is referenced by inventory or orders. Set status to inactive instead.','error')
        else:
            c.execute('DELETE FROM vendors WHERE id=?',(vid,));audit_in(c,f'Deleted vendor {v["name"]}');flash('Supplier removed.','success')
    return redirect(url_for('vendors_page'))

# ---- Inventory & stock, photo upload and imports ----
def next_tag(c,cat):
    prefix=CATEGORY_PREFIX[cat];numbers=[]
    for r in c.execute('SELECT item_no FROM inventory WHERE item_no LIKE ?',(prefix+'-%',)).fetchall():
        tail=r['item_no'].split('-')[-1]
        if tail.isdigit():numbers.append(int(tail))
    return f'{prefix}-{max(numbers,default=0)+1:03d}'

def normalize_inventory(data,old=None):
    old=dict(old or {})
    def val(key,default=''):return data.get(key,old.get(key,default))
    cat=text_value(val('category'),1,120)
    if cat not in CATEGORIES:raise ValueError('Select a valid category.')
    name=text_value(val('name'),1,200)
    qty=old['qty'] if old else positive(val('qty',0),0)
    minq=positive(val('min_qty',0),0);maxq=positive(val('max_qty',1))
    if minq>maxq:raise ValueError('Minimum stock cannot exceed maximum stock.')
    life=val('useful_life_years')
    life=positive(life,1,30) if life else None
    condition=val('condition','Good') or 'Good'
    if condition not in ('Good','Damaged','For Disposal','Needs Repair','Under Maintenance'):raise ValueError('Invalid item condition.')
    lifecycle=val('lifecycle_status') or ''
    if lifecycle not in ('','Active','Approaching EOL','For Repair / Review','For Disposal','Past EOL'):raise ValueError('Invalid lifecycle status.')
    return dict(item_no=text_value(val('item_no'),0,100),code=text_value(val('code'),0,100),name=name,category=cat,unit=text_value(val('unit','piece') or 'piece',1,60),qty=qty,max_qty=maxq,min_qty=minq,cost=amount(val('cost',0)),vendor=text_value(val('vendor'),0,200),custodian=text_value(val('custodian'),0,200),location=text_value(val('location'),0,120),condition=condition,received_date=date_value(val('received_date')),expiry=date_value(val('expiry')),useful_life_years=life,lifecycle_status=lifecycle,image_path=old.get('image_path',''))

def save_inventory(c,data,image=None):
    iid=identifier(data.get('id')) if data.get('id') else None
    old=fetch_item(c,iid) if iid else None
    values=normalize_inventory(data,old)
    values['item_no']=values['item_no'] or next_tag(c,values['category'])
    values['code']=values['code'] or 'ECMCI-'+values['item_no']
    if c.execute('SELECT 1 FROM inventory WHERE (lower(item_no)=lower(?) OR lower(name)=lower(?) OR lower(code)=lower(?)) AND id<>?',(values['item_no'],values['name'],values['code'],iid or '00000000-0000-0000-0000-000000000000')).fetchone():
        raise ValueError('Duplicate item number, name, or code.')
    if image and image.filename:
        from PIL import Image, ImageOps
        raw=image.read(2*1024*1024+1)
        if len(raw)>2*1024*1024:raise ValueError('Photo must not exceed 2 MB.')
        try:
            with Image.open(BytesIO(raw)) as pic:
                if pic.format not in ('JPEG','PNG','WEBP') or pic.width*pic.height>16000000:raise ValueError('Unsupported photo format or size.')
                pic=ImageOps.exif_transpose(pic).convert('RGB');pic.thumbnail((1600,1600))
                folder=BASE_DIR/'static'/'uploads';folder.mkdir(parents=True,exist_ok=True)
                filename=secrets.token_hex(16)+'.jpg';pic.save(folder/filename,quality=85)
                values['image_path']='uploads/'+filename
        except (OSError,Image.DecompressionBombError) as e:raise ValueError('Invalid photo.') from e
    values['updated_at']=datetime.now()
    values['category_id']=c.session.scalar(select(CategorySetting.id).where(CategorySetting.name==values['category']))
    values['year_acquired']=date.fromisoformat(values['received_date']).year if values['received_date'] else None
    if iid:
        obj=locations.lock_item(c,iid)
        new_location=values.pop('location')
        locations.edit_location(c,obj,new_location,session.get('user_id'))
        for key,value in typed_values(Inventory,values).items():setattr(obj,key,value)
        c.session.flush()
        audit_in(c,f'Updated inventory item: {values["name"]}',values['item_no'])
    else:
        opening=values['qty'];values['qty']=0;values['location']=locations.canonical(values['location'])[0]
        obj=Inventory(**typed_values(Inventory,values));c.session.add(obj);c.session.flush();iid=obj.id
        audit_in(c,f'Created inventory item: {values["name"]}',values['item_no'])
        if opening:change_stock(c,model_row(obj),opening,'Opening stock',obj.location)
    return iid

# Same order for CSV template and importer; display-oriented fields first, then optional metadata.
IMPORT_FIELDS=[('Item','name'),('Category','category'),('Vendor','vendor'),('Location','location'),('Unit','unit'),('On hand','qty'),('Minimum','min_qty'),('Maximum','max_qty'),('Inventory Tag','item_no'),('Code','code'),('Unit Cost (PHP)','cost'),('Custodian','custodian'),('Condition','condition'),('Acquired Date','received_date'),('Expiry','expiry'),('Useful Life (Years)','useful_life_years'),('Lifecycle Status','lifecycle_status')]

@app.route('/inventory/import/template')
@login_required
@roles(*INVENTORY_ROLES)
def inventory_import_template():
    out=StringIO();csv.writer(out).writerow([label for label,key in IMPORT_FIELDS])
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=inventory_import_template.csv'})

@app.route('/inventory/import/preview',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def inventory_import_preview():
    upload=request.files.get('upload');errors=[];rows=[];total=0;batch_id=None
    try:
        if not upload or not upload.filename:raise ValueError('Choose a CSV or Excel file.')
        if upload.filename.lower().endswith('.xlsx'):
            from openpyxl import load_workbook
            wb=load_workbook(BytesIO(upload.read()),read_only=True,data_only=True)
            try:table=list(__import__('itertools').islice(wb.active.values,202))
            finally:wb.close()
        elif upload.filename.lower().endswith('.csv'):
            table=list(__import__('itertools').islice(csv.reader(StringIO(upload.read().decode('utf-8-sig'))),202))
        else:raise ValueError('Only CSV and XLSX files are supported.')
        if not table:raise ValueError('The spreadsheet is empty.')
        lookup={label.lower():key for label,key in IMPORT_FIELDS}
        lookup.update({key:key for label,key in IMPORT_FIELDS})
        headers=[lookup.get(str(x or '').strip().lower()) for x in table[0]]
        if not {'name','category','unit','qty','min_qty','max_qty'}<=set(headers):raise ValueError('Use the current downloadable CSV template with its headers.')
        known=inventory_rows();seen={key:{str(i[key] or '').lower() for i in known if i[key]} for key in ('name','item_no','code')}
        for index,row in enumerate(table[1:],2):
            if not any(str(x or '').strip() for x in row):continue
            total+=1
            if total>200:raise ValueError('Maximum 200 rows per import.')
            # Zero must be preserved when Excel produces numeric values.
            data={k:(str(v) if v==0 else v.date().isoformat() if isinstance(v,datetime) else v.isoformat() if isinstance(v,date) else str(v or '').strip()) for k,v in zip(headers,row) if k}
            for k,default in [('qty','0'),('min_qty','0'),('max_qty','1'),('cost','0'),('condition','Good')]:
                if not data.get(k):data[k]=default
            try:
                item=normalize_inventory(data)
                for key in seen:
                    if item[key] and item[key].lower() in seen[key]:raise ValueError(f'Duplicate {key}: {item[key]}')
                for key in seen:
                    if item[key]:seen[key].add(item[key].lower())
                item['row_number']=index;rows.append(item)
            except ValueError as e:errors.append(dict(row_number=index,message=str(e)))
        if not total:raise ValueError('No inventory rows found.')
    except Exception as e:
        errors.append(dict(row_number='File',message=str(e) if isinstance(e,(ValueError,UnicodeError)) else 'Unable to read this spreadsheet. Use the current template.'))
    if not errors:
        batch_id=new_id()
        with transaction() as c:
            c.execute('DELETE FROM import_batches WHERE owner=? OR created_at<?',(current_user()['id'],(datetime.now()-timedelta(hours=1)).isoformat()))
            c.execute('INSERT INTO import_batches(batch_id,owner,payload,created_at) VALUES(?,?,?,?)',(batch_id,current_user()['id'],json.dumps(rows),now()))
    return render_template('inventory_import_preview.html',row_count=total,valid_rows=rows,errors=errors,batch_id=batch_id)

@app.route('/inventory/import/confirm',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def inventory_import_confirm():
    try:
        with transaction() as c:
            batch=c.execute('SELECT * FROM import_batches WHERE batch_id=? AND owner=?',(identifier(request.form.get('batch_id')),current_user()['id'])).fetchone()
            if not batch or _parse_dt(batch['created_at'])<datetime.now()-timedelta(hours=1):raise ValueError('Import preview expired. Upload the file again.')
            rows=json.loads(batch['payload'])
            for row in rows:save_inventory(c,row)
            c.execute('DELETE FROM import_batches WHERE batch_id=?',(batch['batch_id'],))
        flash(f'{len(rows)} inventory records imported.','success')
    except ValueError as e:flash(f'Nothing imported: {e}','error')
    return redirect(url_for('inventory_page'))

# ---- Employee assignment and physical inventory counts ----
@app.route('/assignments')
@login_required
@roles(*INVENTORY_ROLES,'Employee')
def assignments_page():
    u=current_user()
    sql='SELECT a.*,i.item_no,i.name item_name,i.category,e.name employee_name,e.department employee_department FROM assignments a JOIN inventory i ON i.id=a.inventory_id JOIN users e ON e.id=a.employee_id'
    rows=query(sql+(' WHERE a.employee_id=?' if u['role']=='Employee' else '')+' ORDER BY a.assigned_at DESC',(u['id'],) if u['role']=='Employee' else ())
    return render_template('assignments.html',rows=rows,items=inventory_rows(),employees=query("SELECT id,name,department FROM users WHERE active=1 AND role='Employee' ORDER BY name"))

@app.route('/assignments/create',methods=['POST'])
@login_required
@roles('Super User','Encoder')
def assignment_create():
    try:
        iid=identifier(request.form.get('inventory_id'));eid=identifier(request.form.get('employee_id'));qty=positive(request.form.get('quantity'))
        with transaction() as c:
            item=fetch_item(c,iid)
            employee=c.execute("SELECT id,department FROM users WHERE id=? AND active=1 AND role='Employee'",(eid,)).fetchone()
            if not employee:raise ValueError('Choose an active employee.')
            number=ref('ASN');change_stock(c,item,-qty,f'Employee assignment {number}',request.form.get('location'))
            c.execute('INSERT INTO assignments(assignment_no,inventory_id,employee_id,quantity,notes,assigned_by,assigned_at,status,department) VALUES(?,?,?,?,?,?,?,?,?)',(number,iid,eid,qty,request.form.get('notes',''),current_user()['id'],now(),'Pending Acknowledgement',employee['department']))
            audit_in(c,f'Assigned {number}',item['item_no'])
        flash('Item assigned.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('assignments_page'))

@app.route('/assignments/<uuidstr:aid>/ack',methods=['POST'])
@login_required
@roles('Employee')
def assignment_ack(aid):
    try:
        signature=text_value(request.form.get('signature_name'),2,100)
        with transaction() as c:
            row=c.execute('SELECT * FROM assignments WHERE id=?',(aid,)).fetchone()
            if not row or row['employee_id']!=current_user()['id']:abort(403)
            if row['status']!='Pending Acknowledgement':raise ValueError('Assignment already acknowledged.')
            c.execute("UPDATE assignments SET signature_name=?,acknowledged_at=?,status='Acknowledged' WHERE id=?",(signature,now(),aid))
            audit_in(c,f'Acknowledged assignment {row["assignment_no"]}')
        flash('Receipt acknowledged.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('assignments_page'))

def encoder_list():
    return query("SELECT id,name FROM users WHERE role='Encoder' AND active=1 ORDER BY name")

def validated_encoder(c,raw):
    if not raw:return None
    uid=identifier(raw)
    if not c.execute("SELECT 1 FROM users WHERE id=? AND role='Encoder' AND active=1",(uid,)).fetchone():raise ValueError('Select an active Encoder.')
    return uid

@app.route('/inventory-audit')
@login_required
@roles(*INVENTORY_ROLES)
def inventory_audit_page():
    u=current_user();sql='SELECT a.*,u.name assignee_name FROM physical_audits a LEFT JOIN users u ON u.id=a.assigned_to'
    audits=query(sql+(' WHERE a.assigned_to=?' if u['role']=='Encoder' else '')+' ORDER BY a.created_at DESC',(u['id'],) if u['role']=='Encoder' else ())
    return render_template('inventory_audit.html',audits=audits,encoders=encoder_list())

@app.route('/inventory-audit/create',methods=['POST'])
@login_required
@roles('Super User')
def inventory_audit_create():
    try:
        title=text_value(request.form.get('title'),1,150);category=request.form.get('category','');dept=text_value(request.form.get('department'),0,150)
        if category and category not in CATEGORIES:raise ValueError('Invalid category.')
        with transaction() as c:
            encoder=validated_encoder(c,request.form.get('assigned_to'));number=ref('AUD')
            items=c.execute('SELECT * FROM inventory WHERE deleted_at IS NULL'+(' AND category=?' if category else ''),(category,) if category else ()).fetchall()
            if not items:raise ValueError('No inventory items in this scope.')
            c.execute('INSERT INTO physical_audits(audit_no,title,department,category,assigned_to,status,created_at) VALUES(?,?,?,?,?,?,?)',(number,title,dept,category,encoder,'Open',now()))
            aid=c.execute('SELECT id FROM physical_audits WHERE audit_no=?',(number,)).fetchone()['id']
            for item in items:c.execute('INSERT INTO audit_counts(audit_id,inventory_id,expected_qty) VALUES(?,?,?)',(aid,item['id'],item['qty']))
            audit_in(c,f'Created physical audit {number}')
        return redirect(url_for('inventory_audit_detail',aid=aid))
    except ValueError as e:flash(str(e),'error');return redirect(url_for('inventory_audit_page'))

@app.route('/inventory-audit/<uuidstr:aid>',methods=['GET','POST'])
@login_required
@roles(*INVENTORY_ROLES)
def inventory_audit_detail(aid):
    u=current_user()
    def get_audit(c):
        a=c.execute('SELECT * FROM physical_audits WHERE id=?',(aid,)).fetchone()
        if not a:abort(404)
        if u['role']=='Encoder' and a['assigned_to']!=u['id']:abort(403)
        return a
    sql='SELECT a.*,i.item_no,i.name,i.category FROM audit_counts a JOIN inventory i ON i.id=a.inventory_id WHERE a.audit_id=? ORDER BY i.category,i.name'
    if request.method=='POST':
        if u['role'] not in ('Super User','Encoder'):abort(403)
        with transaction() as c:
            a=get_audit(c);rows=c.execute(sql,(aid,)).fetchall()
            if a['status']=='Finalized':return jsonify(error='This audit is finalized.'),409
            if str(a['draft_revision'])!=request.form.get('draft_revision'):return jsonify(error='Audit changed in another session; reload first.'),409
            action=request.form.get('audit_action')
            if action not in ('draft','finalize'):return jsonify(error='Invalid audit action.'),400
            values=[];errors={}
            for row in rows:
                key='actual_'+str(row['id']);noteskey='notes_'+str(row['id']);raw=request.form.get(key,'').strip();note=request.form.get(noteskey,'').strip()
                try:
                    qty=positive(raw,0) if raw else None
                    if action=='finalize' and qty is None:raise ValueError('Enter the actual count.')
                    if action=='finalize' and qty!=row['expected_qty'] and not note:errors[noteskey]='Explain this discrepancy.'
                    values.append((row,qty,note))
                except ValueError as e:errors[key]=str(e)
            if errors:return jsonify(error='Check the highlighted count or notes fields.',field_errors=errors),400
            for row,qty,note in values:
                if action=='draft':c.execute('UPDATE audit_counts SET draft_qty=?,draft_notes=? WHERE id=?',(qty,note,row['id']))
                else:
                    status='Matched' if qty==row['expected_qty'] else 'Discrepancy'
                    c.execute('UPDATE audit_counts SET actual_qty=?,notes=?,status=?,draft_qty=NULL,draft_notes=NULL WHERE id=?',(qty,note,status,row['id']))
                    if status=='Discrepancy':
                        c.execute('INSERT INTO adjustments(reference_no,inventory_id,expected_qty,proposed_qty,reason,requester_id,requested_at,status) VALUES(?,?,?,?,?,?,?,?)',(ref('ADJ'),row['inventory_id'],row['expected_qty'],qty,f'{a["audit_no"]}: {note}',u['id'],now(),'Pending Manager Approval'))
            revision=a['draft_revision']+1;stamp=now()
            if action=='draft':c.execute('UPDATE physical_audits SET draft_saved_at=?,draft_revision=? WHERE id=?',(stamp,revision,aid))
            else:c.execute("UPDATE physical_audits SET status='Finalized',finalized_at=?,draft_revision=? WHERE id=?",(stamp,revision,aid))
            audit_in(c,f'{action.title()} physical audit {a["audit_no"]}')
        return jsonify(message='Audit finalized.' if action=='finalize' else 'Draft saved.',revision=revision,saved_at=stamp,finalized=action=='finalize')
    c=db()
    try:a=dict(get_audit(c));rows=[dict(r) for r in c.execute(sql,(aid,)).fetchall()]
    finally:c.close()
    return render_template('inventory_audit_detail.html',audit=a,rows=rows,encoders=encoder_list())

@app.route('/inventory-audit/<uuidstr:aid>/assign',methods=['POST'])
@login_required
@roles('Super User')
def inventory_audit_assign(aid):
    try:
        with transaction() as c:
            a=c.execute('SELECT * FROM physical_audits WHERE id=?',(aid,)).fetchone()
            if not a:abort(404)
            if a['status']=='Finalized':raise ValueError('Audit already finalized.')
            uid=validated_encoder(c,request.form.get('assigned_to'))
            c.execute('UPDATE physical_audits SET assigned_to=?,draft_revision=draft_revision+1 WHERE id=?',(uid,aid));audit_in(c,'Changed audit assignment')
        flash('Audit assignment updated.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('inventory_audit_detail',aid=aid))

# ---- Corrections & disposal ----
CONTROL_ROLES=(*INVENTORY_ROLES,'Finance')
def controls_sql(table):
    return f'SELECT a.*,i.item_no,i.name item_name,i.category,i.unit,i.qty current_qty,u.name requester,d.name decision_maker FROM {table} a JOIN inventory i ON i.id=a.inventory_id JOIN users u ON u.id=a.requester_id LEFT JOIN users d ON d.id=a.decision_by'

@app.route('/asset-controls')
@login_required
@roles(*CONTROL_ROLES)
def asset_controls_page():
    view=request.args.get('view','adjustments')
    return render_template('asset_controls.html',view=view if view in ('adjustments','disposals') else 'adjustments',items=inventory_rows(),adjustments=query(controls_sql('adjustments')+' ORDER BY a.requested_at DESC'),disposals=query(controls_sql('disposals')+' ORDER BY a.requested_at DESC'))

@app.route('/asset-controls/adjustments/request',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def adjustment_request():
    try:
        iid=identifier(request.form.get('inventory_id'));qty=positive(request.form.get('proposed_qty'),0);reason=text_value(request.form.get('reason'),5,1000)
        with transaction() as c:
            item=fetch_item(c,iid)
            if qty==item['qty']:raise ValueError('Proposed quantity matches the current stock.')
            c.execute('INSERT INTO adjustments(reference_no,inventory_id,expected_qty,proposed_qty,reason,requester_id,requested_at,status) VALUES(?,?,?,?,?,?,?,?)',(ref('ADJ'),iid,item['qty'],qty,reason,current_user()['id'],now(),'Pending Manager Approval'))
            audit_in(c,'Requested stock correction',item['item_no'])
        flash('Stock correction submitted.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_controls_page',view='adjustments'))

@app.route('/asset-controls/disposals/request',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def disposal_request():
    try:
        iid=identifier(request.form.get('inventory_id'));qty=positive(request.form.get('quantity'));reason=text_value(request.form.get('reason'),5,100)
        with transaction() as c:
            item=fetch_item(c,iid)
            if qty>item['qty']:raise ValueError('Disposal exceeds available stock.')
            c.execute('INSERT INTO disposals(reference_no,inventory_id,quantity,reason,requester_id,requested_at,status) VALUES(?,?,?,?,?,?,?)',(ref('DSP'),iid,qty,reason,current_user()['id'],now(),'Pending Finance Approval'))
            audit_in(c,'Requested asset disposal',item['item_no'])
        flash('Disposal request submitted.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_controls_page',view='disposals'))

def decide_control(table,rid,pending):
    decision=request.form.get('decision');note=request.form.get('decision_note','').strip()
    try:
        if decision not in ('approve','reject'):raise ValueError('Invalid decision.')
        with transaction() as c:
            row=c.execute(f'SELECT * FROM {table} WHERE id=?',(rid,)).fetchone()
            if not row:abort(404)
            if row['status']!=pending:raise ValueError('Request already decided.')
            item=fetch_item(c,row['inventory_id'])
            if decision=='approve':
                if table=='adjustments':
                    if row['expected_qty']!=item['qty']:raise ValueError('Stock changed after the count. Decline and submit a new correction.')
                    delta=row['proposed_qty']-item['qty']
                else:delta=-row['quantity']
                change_stock(c,item,delta,f'{table.title()} {row["reference_no"]}',request.form.get('location'))
            status='Approved' if decision=='approve' else 'Rejected'
            c.execute(f'UPDATE {table} SET status=?,decision_by=?,decision_note=?,decided_at=? WHERE id=?',(status,current_user()['id'],note,now(),rid))
            audit_in(c,f'{status}: {row["reference_no"]}',item['item_no'])
        flash('Decision saved.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_controls_page',view=table))

@app.route('/asset-controls/adjustments/<uuidstr:aid>/decision',methods=['POST'])
@login_required
@roles(*MANAGER_ROLES)
def adjustment_decision(aid):return decide_control('adjustments',aid,'Pending Manager Approval')

@app.route('/asset-controls/disposals/<uuidstr:did>/decision',methods=['POST'])
@login_required
@roles('Finance','Super User','Admin')
def disposal_decision(did):return decide_control('disposals',did,'Pending Finance Approval')

# ---- Lifecycle, custody, maintenance ----
@app.route('/lifecycle')
@login_required
@roles('Super User','Admin')
def lifecycle_page():
    items=inventory_rows()
    for i in items:
        years=i['useful_life_years'] or 5;end=None;days=None
        try:
            start=date.fromisoformat(i['received_date']);year=start.year+years
            end=start.replace(year=year,day=min(start.day,calendar.monthrange(year,start.month)[1]));days=(end-date.today()).days
        except (ValueError,TypeError):pass
        status=i['lifecycle_status'] or ('For Disposal' if i['condition']=='For Disposal' else 'For Repair / Review' if i['condition'] in ('Damaged','Needs Repair','Under Maintenance') else 'Past EOL' if days is not None and days<0 else 'Approaching EOL' if days is not None and days<=90 else 'Active')
        i['life']=dict(useful_life_years=years,eol_date=end.isoformat() if end else None,days_remaining=days,status=status)
    return render_template('lifecycle.html',items=items)

@app.route('/lifecycle/<uuidstr:iid>/update',methods=['POST'])
@login_required
@roles('Super User')
def lifecycle_update(iid):
    try:
        years=positive(request.form.get('useful_life_years'),1,30);condition=request.form.get('condition')
        if condition not in ('Good','Damaged','For Disposal'):raise ValueError('Invalid condition.')
        with transaction() as c:
            item=fetch_item(c,iid);c.execute('UPDATE inventory SET useful_life_years=?,condition=?,lifecycle_status=?,updated_at=? WHERE id=?',(years,condition,'',now(),iid));audit_in(c,'Updated asset lifecycle',item['item_no'])
        flash('Lifecycle updated.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('lifecycle_page'))

TRANSFER_SQL='SELECT t.*,i.item_no,i.name item_name,i.category,u.name requester_name,d.name confirmer_name FROM transfers t JOIN inventory i ON i.id=t.inventory_id LEFT JOIN users u ON u.id=t.requester_id LEFT JOIN users d ON d.id=t.confirmed_by'
MAINTENANCE_SQL='SELECT m.*,i.item_no,i.name item_name,i.category,u.name recorder_name FROM maintenance m JOIN inventory i ON i.id=m.inventory_id LEFT JOIN users u ON u.id=m.recorded_by'

@app.route('/asset-operations')
@login_required
@roles(*CONTROL_ROLES)
def asset_operations_page():
    u=current_user();drafts=query('SELECT * FROM maintenance_drafts WHERE owner=? ORDER BY updated_at DESC',(u['id'],));draft=request.args.get('draft','');active=next((d for d in drafts if str(d['id'])==draft),None)
    return render_template('asset_operations.html',view=request.args.get('view','circulation'),items=inventory_rows(),transfers=query(TRANSFER_SQL+' ORDER BY t.requested_at DESC'),repairs=query(MAINTENANCE_SQL+' ORDER BY m.recorded_at DESC'),drafts=drafts,draft_data=json.loads(active['payload']) if active else None,draft_id=active['id'] if active else None)

@app.route('/asset-operations/transfer/create',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def asset_transfer_create():
    try:
        kind=request.form.get('kind');iid=identifier(request.form.get('inventory_id'));qty=positive(request.form.get('quantity'))
        source=text_value(request.form.get('from_department'),1,120);dest=text_value(request.form.get('to_department'),1,120)
        if kind not in ('Transfer','Return') or source.casefold()==dest.casefold():raise ValueError('Choose a valid transfer or return between different locations.')
        with transaction() as c:
            item=fetch_item(c,iid)
            locations.validate_transfer(c,locations.lock_item(c,iid),source,dest,qty)
            c.execute('INSERT INTO transfers(reference_no,inventory_id,quantity,kind,from_department,to_department,notes,requester_id,requested_at,status) VALUES(?,?,?,?,?,?,?,?,?,?)',(ref('TRF'),iid,qty,kind,source,dest,text_value(request.form.get('notes'),0,1000),current_user()['id'],now(),'Pending'))
            audit_in(c,f'{kind} requested',item['item_no'])
        flash('Custody request recorded.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_operations_page'))

@app.route('/asset-operations/transfer/<uuidstr:tid>/complete',methods=['POST'])
@login_required
@roles(*MANAGER_ROLES)
def asset_transfer_complete(tid):
    try:
        with transaction() as c:
            row=c.execute('SELECT * FROM transfers WHERE id=?',(tid,)).fetchone()
            if not row:abort(404)
            if row['status']!='Pending':raise ValueError('Transfer already completed.')
            item=fetch_item(c,row['inventory_id'])
            locations.transfer(c,locations.lock_item(c,row['inventory_id']),row['from_department'],row['to_department'],row['quantity'],row['reference_no']+' · '+(row['notes'] or ''),current_user()['id'],tid,row['kind'])
            c.execute("UPDATE transfers SET status='Completed',confirmed_by=?,completed_at=? WHERE id=?",(current_user()['id'],now(),tid))
            audit_in(c,f'Completed custody movement {row["reference_no"]}',item['item_no'])
        flash('Custody movement confirmed.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_operations_page'))

@app.route('/asset-operations/transfer/<uuidstr:tid>/cancel',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def asset_transfer_cancel(tid):
    try:
        with transaction() as c:
            row=c.execute('SELECT * FROM transfers WHERE id=?',(tid,)).fetchone()
            if not row:abort(404)
            if row['requester_id']!=current_user()['id'] and current_user()['role'] not in MANAGER_ROLES:abort(403)
            if row['status']!='Pending':raise ValueError('Only pending transfers can be cancelled.')
            c.execute("UPDATE transfers SET status='Cancelled' WHERE id=?",(tid,))
            audit_in(c,f'Cancelled custody movement {row["reference_no"]}')
        flash('Transfer cancelled. Inventory was not changed.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_operations_page'))

@app.route('/asset-operations/maintenance/draft',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def maintenance_draft_save():
    data=request.get_json(silent=True) or {};uid=current_user()['id']
    payload={k:str(data.get(k) or '')[:2000] for k in ('inventory_id','kind','condition_after','performed_on','cost','description')}
    with transaction() as c:
        title='Maintenance draft'+(' · '+payload['kind'] if payload['kind'] else '')
        if data.get('draft_id'):
            try:did=identifier(data['draft_id'])
            except ValueError as e:return jsonify(error=str(e)),400
            if not c.execute('SELECT 1 FROM maintenance_drafts WHERE id=? AND owner=?',(did,uid)).fetchone():abort(404)
            c.execute('UPDATE maintenance_drafts SET title=?,payload=?,updated_at=? WHERE id=?',(title,json.dumps(payload),now(),did))
        else:
            c.execute('INSERT INTO maintenance_drafts(owner,title,payload,updated_at) VALUES(?,?,?,?)',(uid,title,json.dumps(payload),now()))
            did=c.last_insert_id
    return jsonify(draft_id=did)

@app.route('/asset-operations/maintenance/draft/<uuidstr:draft_id>/delete',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def maintenance_draft_delete(draft_id):
    with transaction() as c:c.execute('DELETE FROM maintenance_drafts WHERE id=? AND owner=?',(draft_id,current_user()['id']))
    flash('Draft removed.','success')
    return redirect(url_for('asset_operations_page',view='maintenance'))

@app.route('/asset-operations/maintenance/create',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def asset_maintenance_create():
    try:
        data=request.form;iid=identifier(data.get('inventory_id'));kind=data.get('kind');condition=data.get('condition_after')
        if kind not in ('Inspection','Repair','Maintenance','Damage Report') or condition not in ('Good','Needs Repair','Damaged','Under Maintenance'):raise ValueError('Choose a valid work type and condition.')
        performed=date_value(data.get('performed_on'),True);cost=amount(data.get('cost'));description=text_value(data.get('description'),5,2000)
        with transaction() as c:
            item=fetch_item(c,iid)
            c.execute('INSERT INTO maintenance(reference_no,inventory_id,kind,condition_before,condition_after,performed_on,cost,description,recorded_by,recorded_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(ref('MNT'),iid,kind,item['condition'],condition,performed,cost,description,current_user()['id'],now()))
            c.execute('UPDATE inventory SET condition=?,lifecycle_status=?,updated_at=? WHERE id=?',(condition,'',now(),iid))
            if data.get('draft_id'):c.execute('DELETE FROM maintenance_drafts WHERE id=? AND owner=?',(identifier(data['draft_id']),current_user()['id']))
            audit_in(c,f'Maintenance recorded: {kind}',item['item_no'])
        flash('Maintenance record saved.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('asset_operations_page',view='maintenance'))

# ---- Requisitions, purchase orders, receiving ----
PR_SQL='SELECT r.*,i.item_no,i.name item_name,i.category,u.name preparer,u.name prepared_by_name,o.po_no FROM requisitions r LEFT JOIN inventory i ON i.id=r.inventory_id JOIN users u ON u.id=r.prepared_by LEFT JOIN purchase_orders o ON o.requisition_id=r.id'
ORDER_SQL='SELECT o.*,r.pr_no,r.description,r.inventory_id,i.name item_name,i.category,v.name vendor_name FROM purchase_orders o JOIN requisitions r ON r.id=o.requisition_id LEFT JOIN inventory i ON i.id=r.inventory_id JOIN vendors v ON v.id=o.vendor_id'
RECEIPT_SQL='SELECT x.*,o.po_no,r.inventory_id,i.category FROM receipts x JOIN purchase_orders o ON o.id=x.order_id JOIN requisitions r ON r.id=o.requisition_id LEFT JOIN inventory i ON i.id=r.inventory_id'

@app.route('/requisitions')
@login_required
@roles(*INVENTORY_ROLES,'Requisition Officer')
def requisitions_page():
    return render_template('requisitions.html',rows=query(PR_SQL+' ORDER BY r.created_at DESC'),items=inventory_rows())

@app.route('/requisitions/create',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES,'Requisition Officer')
def requisition_create():
    try:
        iid=identifier(request.form.get('inventory_id')) if request.form.get('inventory_id') else None
        qty=positive(request.form.get('quantity'));description=text_value(request.form.get('description'),1,500);needed=date_value(request.form.get('needed_by'));why=text_value(request.form.get('justification'),0,2000)
        with transaction() as c:
            if iid:fetch_item(c,iid)
            c.execute('INSERT INTO requisitions(pr_no,inventory_id,description,quantity,needed_by,justification,prepared_by,created_at,status) VALUES(?,?,?,?,?,?,?,?,?)',(ref('PR'),iid,description,qty,needed,why,current_user()['id'],now(),'Pending Approval'))
            audit_in(c,f'Prepared purchase requisition: {description}')
        flash('Requisition submitted for approval.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('requisitions_page'))

@app.route('/requisitions/<uuidstr:pid>/pdf')
@login_required
@roles(*INVENTORY_ROLES,'Requisition Officer')
def requisition_pdf(pid):
    rows=query(PR_SQL+' WHERE r.id=?',(pid,))
    if not rows:abort(404)
    r=rows[0]
    fields=['pr_no','item_no','description','quantity','needed_by','justification','prepared_by_name','created_at','status','approval_note']
    return pdf_download('Purchase requisition '+r['pr_no'],['Field','Value'],[[k.replace('_',' ').title(),r.get(k)] for k in fields],r['pr_no']+'.pdf',portrait_mode=True)

@app.route('/procurement')
@login_required
@roles(*PROCUR_ROLES)
def procurement_page():
    stage=request.args.get('stage','approvals')
    if stage not in ('approvals','orders','receiving','history'):stage='approvals'
    return render_template('procurement.html',stage=stage,prs=query(PR_SQL+' ORDER BY r.created_at DESC'),orders=query(ORDER_SQL+' ORDER BY o.created_at DESC'),receipts=query(RECEIPT_SQL+' ORDER BY x.received_at DESC'),vendors=query("SELECT * FROM vendors WHERE status='Active' ORDER BY name"))

@app.route('/procurement/requisition/<uuidstr:pid>/decision',methods=['POST'])
@login_required
@roles(*MANAGER_ROLES)
def procurement_pr_decision(pid):
    try:
        decision=request.form.get('decision');note=text_value(request.form.get('note'),0,1000)
        if decision not in ('approve','reject'):raise ValueError('Invalid decision.')
        with transaction() as c:
            r=c.execute('SELECT * FROM requisitions WHERE id=?',(pid,)).fetchone()
            if not r:abort(404)
            if r['status']!='Pending Approval':raise ValueError('Requisition already decided.')
            c.execute('UPDATE requisitions SET status=?,approval_note=?,approved_by=?,approved_at=? WHERE id=?',('Approved' if decision=='approve' else 'Rejected',note,current_user()['id'],now(),pid))
            audit_in(c,f'PR {decision}: {r["pr_no"]}')
        flash('Requisition decision saved.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('procurement_page',stage='approvals'))

@app.route('/procurement/orders/create',methods=['POST'])
@login_required
@roles(*VENDOR_ROLES)
def procurement_create_order():
    try:
        pid=identifier(request.form.get('requisition_id'));vid=identifier(request.form.get('vendor_id'));cost=amount(request.form.get('unit_cost'));note=text_value(request.form.get('notes'),0,1000)
        with transaction() as c:
            r=c.execute('SELECT * FROM requisitions WHERE id=?',(pid,)).fetchone()
            if not r or r['status']!='Approved' or not r['inventory_id']:raise ValueError('Select an approved requisition linked to inventory.')
            if not c.execute("SELECT 1 FROM vendors WHERE id=? AND status='Active'",(vid,)).fetchone():raise ValueError('Select an active supplier.')
            c.execute('INSERT INTO purchase_orders(po_no,requisition_id,vendor_id,requested_quantity,unit_cost,notes,status,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?)',(ref('PO'),pid,vid,r['quantity'],cost,note,'Ordered',current_user()['id'],now()))
            c.execute("UPDATE requisitions SET status='Ordered' WHERE id=?",(pid,));audit_in(c,'Created purchase order')
        flash('Purchase order created.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('procurement_page',stage='orders'))

@app.route('/procurement/orders/<uuidstr:oid>/receive',methods=['POST'])
@login_required
@roles(*INVENTORY_ROLES)
def procurement_receive(oid):
    try:
        delivered=positive(request.form.get('delivered_qty'));accepted=positive(request.form.get('accepted_qty'),0);note=text_value(request.form.get('condition_notes'),0,1000)
        if accepted>delivered or (accepted<delivered and not note):raise ValueError('Accepted quantity cannot exceed delivered; explain rejected units.')
        with transaction() as c:
            o=c.execute(ORDER_SQL+' WHERE o.id=?',(oid,)).fetchone()
            if not o:abort(404)
            if o['status'] not in ('Ordered','Partially Received') or delivered>o['requested_quantity']-o['received_qty']:raise ValueError('Delivery exceeds the outstanding order quantity.')
            item=fetch_item(c,o['inventory_id']);number=ref('RCV')
            c.execute('INSERT INTO receipts(receipt_no,order_id,quantity,accepted_qty,rejected_qty,condition_notes,received_at,received_by) VALUES(?,?,?,?,?,?,?,?)',(number,oid,delivered,accepted,delivered-accepted,note,now(),current_user()['id']))
            if accepted:change_stock(c,item,accepted,f'Purchase receipt {number}',request.form.get('location'))
            total=o['received_qty']+accepted;status='Received' if total==o['requested_quantity'] else 'Partially Received' if total else 'Ordered'
            c.execute('UPDATE purchase_orders SET received_qty=?,status=? WHERE id=?',(total,status,oid));c.execute('UPDATE requisitions SET status=? WHERE id=?',(status,o['requisition_id']))
            audit_in(c,f'Received delivery {number}: {accepted} accepted',item['item_no'])
        flash('Receipt recorded. Only accepted units were added.','success')
    except ValueError as e:flash(str(e),'error')
    return redirect(url_for('procurement_page',stage='receiving'))

# ---- Forecast response aligned with newer chart and clearly labeled demo ----
def forecast_response(iid,demo=False):
    item=get_item(iid)
    if not item:abort(404)
    item=dict(item)
    try:lead=positive(request.args.get('lead',5),0,365);safety=positive(request.args.get('safety',3),0)
    except ValueError as e:return jsonify(error=str(e)),400
    today=date.today();end=today-timedelta(days=today.weekday());start=end-timedelta(weeks=16)
    history=[0]*16
    if demo:
        sample=[4,5,4,6,7,5,8,7,9,8,10,10,12,11,13,13]
        key='weekly-reference-v1'
        with transaction() as c:
            existing=list(c.session.scalars(select(ForecastDemoMovement).where(ForecastDemoMovement.inventory_id==iid,ForecastDemoMovement.demo_key==key).order_by(ForecastDemoMovement.created_at)))
            if not existing:
                for idx,q in enumerate(sample):
                    c.session.add(ForecastDemoMovement(inventory_id=iid,demo_key=key,quantity=q,note='Illustrative synthetic usage; not actual stock.',created_at=datetime.combine(date(2020,1,6)+timedelta(weeks=idx),datetime.min.time())))
                c.session.flush()
                existing=list(c.session.scalars(select(ForecastDemoMovement).where(ForecastDemoMovement.inventory_id==iid,ForecastDemoMovement.demo_key==key).order_by(ForecastDemoMovement.created_at)))
            history=[r.quantity for r in existing]

    else:
        rows=query("SELECT quantity,created_at FROM movements WHERE inventory_id=? AND movement_type='out' AND created_at>=? AND created_at<? AND COALESCE(note,'')<>'Demo historical transaction'",(iid,start.isoformat(),end.isoformat()))
        for r in rows:
            idx=(_parse_dt(r['created_at']).date()-start).days//7
            if 0<=idx<16:history[idx]+=r['quantity']
    active=sum(x>0 for x in history);sufficient=active>=4
    xs=list(range(16));mean=sum(history)/16;mx=7.5;den=sum((x-mx)**2 for x in xs);slope=sum((x-mx)*(y-mean) for x,y in zip(xs,history))/den
    fitted=[mean+slope*(x-mx) for x in xs];sst=sum((y-mean)**2 for y in history);r2=max(0,1-sum((y-p)**2 for y,p in zip(history,fitted))/sst) if sst else 0
    predict=max(0,(mean+slope*(16-mx)+sum(history[-4:])/4)/2) if sufficient else 0
    weekly=round(predict,2);daily=weekly/7;threshold=math.ceil(daily*lead+safety) if sufficient else item['min_qty']
    days=max(0,(item['qty']-safety)/daily) if daily else None
    errors=[]
    if sufficient:
        for idx in range(8,len(history)):
            prior=history[:idx];xx=list(range(idx));xm=(idx-1)/2;ym=sum(prior)/idx
            slope_i=sum((x-xm)*(y-ym) for x,y in zip(xx,prior))/sum((x-xm)**2 for x in xx)
            estimate=max(0,(ym+slope_i*(idx-xm)+sum(prior[-4:])/4)/2)
            errors.append(abs(history[idx]-estimate))
    mae=round(sum(errors)/len(errors),2) if errors else None
    f=dict(backtest_mae=mae,backtest_weeks=len(errors),data_status='Sufficient data' if sufficient else 'Insufficient data',predicted_weekly=weekly,daily=round(daily,3),active_weeks=active,r2=round(r2,3),history_weeks=history,sample_weeks=16,model='Linear trend + recent four-week mean',reorder_point=threshold,lead_time=lead,safety=safety,days_to_reorder=days,urgent=item['qty']<=threshold,recommended=max(0,math.ceil(daily*(lead+14)+safety-item['qty'])) if sufficient else 0)
    return jsonify(item=item,forecast=f,is_demo=demo,disclaimer='Illustrative weekly usage only; demo records are isolated and live stock is unchanged.' if demo else '')

# ---- Reports and exports (actual data, consistent filters) ----
MOVEMENT_SQL='SELECT m.created_at,i.item_no,i.name,i.category,i.custodian,m.movement_type,m.quantity,m.note,u.name by_name FROM movements m JOIN inventory i ON i.id=m.inventory_id LEFT JOIN users u ON u.id=m.by_user'
EXPORTS={
    'location_balances':('SELECT l.location,l.quantity,i.item_no,i.name,i.category,i.unit,i.qty total_qty,i.updated_at FROM inventory_locations l JOIN inventory i ON i.id=l.inventory_id WHERE i.deleted_at IS NULL',['item_no','name','category','unit','location','quantity','total_qty','updated_at'],'updated_at'),
    'location_movements':('SELECT l.*,i.item_no,i.name,i.category,u.name by_name FROM location_movements l JOIN inventory i ON i.id=l.inventory_id LEFT JOIN users u ON u.id=l.user_id',['item_no','name','category','kind','source','destination','quantity','note','by_name','created_at'],'created_at'),
    'inventory':('SELECT * FROM inventory WHERE deleted_at IS NULL',['item_no','name','category','vendor','location','unit','qty','min_qty','max_qty','cost','custodian','condition','received_date','expiry','code'],'received_date'),
    'movements':(MOVEMENT_SQL,['created_at','item_no','name','category','movement_type','quantity','note','by_name'],'created_at'),
    'assignments':('SELECT a.*,i.item_no,i.name item_name,i.category,u.name employee_name,u.department employee_department FROM assignments a JOIN inventory i ON i.id=a.inventory_id JOIN users u ON u.id=a.employee_id',['assignment_no','item_no','item_name','category','employee_id','employee_name','department','quantity','assigned_at','status','acknowledged_at'],'assigned_at'),
    'audits':('SELECT a.audit_no,a.title,a.category audit_category,a.department,a.created_at,a.status audit_status,i.item_no,i.name,i.category,c.expected_qty,c.actual_qty,c.notes,c.status FROM audit_counts c JOIN physical_audits a ON a.id=c.audit_id JOIN inventory i ON i.id=c.inventory_id',['audit_no','title','item_no','name','category','department','expected_qty','actual_qty','notes','status','audit_status','created_at'],'created_at'),
    'adjustments':(controls_sql('adjustments'),['reference_no','item_no','item_name','category','expected_qty','proposed_qty','reason','requester','status','decision_maker','decision_note','requested_at'],'requested_at'),
    'disposals':(controls_sql('disposals'),['reference_no','item_no','item_name','category','quantity','unit','reason','requester','status','decision_maker','decision_note','requested_at'],'requested_at'),
    'requisitions':(PR_SQL,['pr_no','item_no','description','category','quantity','needed_by','justification','preparer','status','created_at'],'created_at'),
    'purchase_orders':(ORDER_SQL,['po_no','pr_no','item_name','category','vendor_name','requested_quantity','received_qty','unit_cost','status','created_at'],'created_at'),
    'receipts':(RECEIPT_SQL,['receipt_no','po_no','category','quantity','accepted_qty','rejected_qty','condition_notes','received_at'],'received_at'),
    'transfers':(TRANSFER_SQL,['reference_no','item_no','item_name','category','quantity','kind','from_department','to_department','requester_name','status','requested_at','completed_at'],'requested_at'),
    'maintenance':(MAINTENANCE_SQL,['reference_no','item_no','item_name','category','kind','condition_before','condition_after','cost','performed_on','description','recorder_name','recorded_at'],'performed_on')
}

def bounds():
    start=request.args.get('date_from') or request.args.get('start') or ''
    end=request.args.get('date_to') or request.args.get('end') or ''
    period=request.args.get('period','')
    if period=='week':
        d=date.today();start=start or (d-timedelta(days=d.weekday())).isoformat();end=end or d.isoformat()
    elif period=='month':
        d=date.today();start=start or d.replace(day=1).isoformat();end=end or d.isoformat()
    return start,end

def dataset(kind):
    if kind not in EXPORTS:abort(404)
    sql,keys,datekey=EXPORTS[kind];rows=query(sql)
    start,end=bounds()
    if kind=='inventory' and request.args.get('period') and not (request.args.get('start') or request.args.get('date_from')):start=''
    category=request.args.get('category','').strip();dept=request.args.get('department','').strip();status=request.args.get('status','').strip();employee=request.args.get('employee','').strip()
    def include(row):
        d=str(row.get(datekey) or '')[:10]
        return (not start or bool(d and d>=start)) and (not end or bool(d and d<=end)) and (not category or 'category' not in row or str(row.get('category','')).casefold()==category.casefold()) and (not dept or not any(k in row for k in ('department','custodian','from_department','to_department')) or dept.casefold() in {str(row.get(k) or '').casefold() for k in ('department','custodian','from_department','to_department')}) and (not status or 'status' not in row or str(row.get('status','')).casefold()==status.casefold()) and (not employee or 'employee_id' not in row or str(row['employee_id'])==employee)
    return [row for row in rows if include(row)],keys

def pdf_download(title,headers,data,filename,portrait_mode=False):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4,landscape
    from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
    from reportlab.platypus import SimpleDocTemplate,Table,TableStyle,Paragraph,Spacer
    pagesize=A4 if portrait_mode else landscape(A4)
    buf=BytesIO();doc=SimpleDocTemplate(buf,pagesize=pagesize,leftMargin=28,rightMargin=28,topMargin=32,bottomMargin=32)
    styles=getSampleStyleSheet()
    body=ParagraphStyle('Cell',fontSize=8,leading=10,spaceAfter=0,wordWrap='CJK')
    head=ParagraphStyle('Header',parent=body,textColor=colors.white,fontName='Helvetica-Bold')
    def cell(v,style):return Paragraph(xml_escape(str(v if v is not None else '')),style)
    rows=[[cell(h,head) for h in headers]]+[[cell(v,body) for v in r] for r in data]
    if not data:rows.append([cell('No matching records',body)]+['']*(len(headers)-1))
    width=doc.width/len(headers);widths=[width]*len(headers)
    if portrait_mode and len(headers)==2:widths=[doc.width*.28,doc.width*.72]
    t=Table(rows,colWidths=widths,repeatRows=1,hAlign='LEFT');t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#456430')),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f0f3ed')]),('GRID',(0,0),(-1,-1),.25,colors.HexColor('#bfcac0'))]))
    doc.build([Paragraph(xml_escape('ECMCI · '+title),styles['Title']),Paragraph('Generated '+now(),styles['Normal']),Spacer(1,12),t])
    buf.seek(0);return send_file(buf,as_attachment=True,download_name=filename,mimetype='application/pdf')

def export_data(title,headers,rows,fmt,filename):
    # Avoid formula execution in spreadsheets when user-controlled text is exported.
    def safe(v):
        if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@')):return "'"+v
        return v
    if fmt=='pdf':return pdf_download(title,headers,rows,filename+'.pdf')
    if fmt=='csv':
        out=StringIO();w=csv.writer(out);w.writerow(headers);w.writerows([[safe(v) for v in r] for r in rows]);return Response('\ufeff'+out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename={filename}.csv'})
    if fmt!='xlsx':abort(400,description='Unsupported export format.')
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill
    wb=Workbook();ws=wb.active;ws.title='Report';ws.append(headers)
    for row in rows:ws.append([safe(v) for v in row])
    for cell in ws[1]:cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='456430')
    for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=min(max(max(len(str(v.value or '')) for v in col)+2,12),45)
    ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
    buf=BytesIO();wb.save(buf);buf.seek(0);return send_file(buf,as_attachment=True,download_name=filename+'.xlsx',mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

def export_dataset(kind,fmt):
    rows,keys=dataset(kind)
    return export_data(kind.replace('_',' ').title(),[k.replace('_',' ').title() for k in keys],[[r.get(k) for k in keys] for r in rows],fmt,'ECMCI_'+kind)

def export_legacy(kind,fmt):
    if kind in ('movements','stock'):return export_dataset('inventory' if kind=='stock' else kind,fmt)
    rows,_=dataset('inventory')
    if kind=='valuation':
        keys=['item_no','name','category','qty','cost','total_value']
        for r in rows:r['total_value']=r['qty']*r['cost']
    elif kind=='assignment':keys=['item_no','name','category','custodian','location','vendor','condition','qty']
    else:abort(404)
    return export_data(kind.title(),[k.replace('_',' ').title() for k in keys],[[r.get(k) for k in keys] for r in rows],fmt,'ECMCI_'+kind)

@app.route('/reports')
@login_required
@roles(*REPORT_ROLES)
def reports_v4():
    rows,_=dataset('inventory')
    for r in rows:r['assignment_department']=r['custodian'] or 'Unassigned'
    depts=[dict(department=d) for d in sorted({r['custodian'] for r in inventory_rows() if r['custodian']})]
    args=request.args.to_dict();chips=[dict(label=k.title(),value=v,url=url_for('reports_v4',**{x:y for x,y in args.items() if x!=k})) for k,v in args.items() if v]
    return render_template('reports_v4.html',rows=rows,depts=depts,filters=dict(start=args.get('start',''),end=args.get('end',''),department=args.get('department','')),period=args.get('period',''),filter_chips=chips)

@app.route('/reports/export')
@login_required
@roles(*REPORT_ROLES)
def reports_v4_export():return export_dataset('inventory','csv')

@app.route('/reports/pdf/<kind>')
@login_required
@roles(*REPORT_ROLES)
def reports_pdf(kind):return export_legacy(kind,'pdf')

@app.route('/client-reports')
@login_required
@roles(*REPORT_ROLES)
def client_reports():
    counts={k.replace('_',' ').title():len(query(sql)) for k,(sql,keys,datekey) in EXPORTS.items()}
    return render_template('client_reports.html',counts=counts)

@app.route('/client-reports/export/<kind>')
@login_required
@roles(*REPORT_ROLES)
def client_reports_export(kind):return export_dataset(kind,request.args.get('format','xlsx'))

@app.route('/client-reports/overview.pdf')
@login_required
@roles(*REPORT_ROLES)
def client_reports_overview_pdf():
    rows=[[k.replace('_',' ').title(),len(query(sql))] for k,(sql,keys,datekey) in EXPORTS.items()]
    return pdf_download('Dataset overview',['Dataset','Record count'],rows,'ECMCI_Overview.pdf',portrait_mode=True)

init_db()

if __name__=='__main__':
    app.run(host=os.environ.get('HOST','127.0.0.1'),port=int(os.environ.get('PORT',5000)),debug=False)
