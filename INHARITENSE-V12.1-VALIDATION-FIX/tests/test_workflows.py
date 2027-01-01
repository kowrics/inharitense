"""Local SQLite regression suite. Never writes to the included database."""
import csv
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TMP = tempfile.TemporaryDirectory()
DB = Path(TMP.name)/'test.db'
shutil.copy2(ROOT/'inharitense.db',DB)
os.environ['INHARITENSE_DB_PATH']=str(DB)
os.environ['APP_ENV']='development'
test_pg=os.environ.get('INHARITENSE_TEST_DATABASE_URL')
if test_pg:
    from sqlalchemy.engine import make_url
    if not make_url(test_pg).database.endswith('_test'):raise RuntimeError('PostgreSQL regression tests require a dedicated database ending in _test.')
    os.environ['DATABASE_URL']=test_pg
else:os.environ.pop('DATABASE_URL',None)
os.environ.pop('SMTP_HOST',None)
import app as system

system.app.config.update(TESTING=True)

class V11Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin=cls.login('hr@ecmci.com','hr123')
        cls.order=cls.login('purchasing@ecmci.com','purchase123')
        cls.encoder=cls.login('it@ecmci.com','it123')
        cls.employee=cls.login('employee@ecmci.com','employee123')
        cls.item=system.query("SELECT * FROM inventory WHERE item_no='PPE-001'")[0]

    @classmethod
    def login(cls,email,password,expected=200):
        c=system.app.test_client();c.get('/login')
        r=cls.post(c,'/login',dict(email=email,password=password),follow_redirects=True)
        assert r.status_code==expected,(email,r.status_code)
        return c

    @staticmethod
    def csrf(c):
        with c.session_transaction() as s:return s['_csrf']
    @classmethod
    def post(cls,c,path,data=None,follow_redirects=False,json_data=False):
        token=cls.csrf(c)
        if json_data:return c.post(path,json=data or {},headers={'X-CSRFToken':token},follow_redirects=follow_redirects)
        return c.post(path,data={**(data or {}),'_csrf':token},follow_redirects=follow_redirects)

    def test_01_all_navigation(self):
        for c in (self.admin,self.order,self.encoder,self.employee):
            self.assertEqual(c.get('/').status_code,200)
            self.assertEqual(c.get('/requests').status_code,200)
            self.assertEqual(c.get('/settings').status_code,200)
            self.assertEqual(c.get('/session/keepalive').status_code,200)
        for path in ('/inventory','/assignments','/inventory-audit','/asset-controls','/asset-controls?view=disposals','/asset-operations','/asset-operations?view=maintenance','/requisitions','/procurement','/procurement?stage=orders','/procurement?stage=receiving','/procurement?stage=history','/vendors','/users','/audit-trail','/forecast','/reports','/client-reports','/lifecycle'):
            with self.subTest(path=path):self.assertEqual(self.admin.get(path).status_code,200)
        self.assertEqual(self.employee.get('/users').status_code,403)
        self.assertEqual(self.employee.get('/inventory').status_code,403)
        self.assertEqual(system.app.test_client().get('/session/keepalive').status_code,401)

    def test_02_inventory_location_and_import(self):
        data=dict(name='V11 test item',category=system.CATEGORIES[0],unit='box',qty=12,min_qty=2,max_qty=20,cost=45,vendor='Test Supplier',location='4th Floor',condition='Good')
        r=self.post(self.admin,'/api/inventory',data,json_data=True);self.assertEqual(r.status_code,200,r.data)
        iid=r.json['id'];self.assertEqual(system.get_item(iid)['location'],'4th Floor')
        r=self.post(self.admin,'/api/inventory',dict(id=iid,location='5th Floor',qty=99),json_data=True);self.assertEqual(r.status_code,200,r.data)
        self.assertEqual(system.get_item(iid)['location'],'5th Floor');self.assertEqual(system.get_item(iid)['qty'],12)
        page=self.admin.get('/inventory').data.decode();self.assertIn('5th Floor',page)
        template=self.admin.get('/inventory/import/template').data.decode('utf-8-sig')
        headers=next(csv.reader(io.StringIO(template)));self.assertEqual(headers,[name for name,key in system.IMPORT_FIELDS])
        record=dict(Item='Imported V11',Category=system.CATEGORIES[0],Vendor='Test Supplier',Location='2nd Floor',Unit='piece',**{'On hand':'3','Minimum':'1','Maximum':'8'})
        stream=io.StringIO();writer=csv.DictWriter(stream,fieldnames=headers);writer.writeheader();writer.writerow(record)
        r=self.post(self.admin,'/inventory/import/preview',dict(upload=(io.BytesIO(stream.getvalue().encode()),'sample.csv')))
        self.assertEqual(r.status_code,200);self.assertIn(b'All 1 rows passed',r.data)
        batch=re.search(rb'name="batch_id" value="([^"]+)"',r.data).group(1).decode()
        self.assertEqual(self.post(self.admin,'/inventory/import/confirm',dict(batch_id=batch)).status_code,302)
        imported=system.query("SELECT * FROM inventory WHERE name='Imported V11'")[0];self.assertEqual(imported['location'],'2nd Floor');self.assertEqual(imported['qty'],3)
        self.assertEqual(len(system.query('SELECT * FROM movements WHERE inventory_id=?',(imported['id'],))),1)
        self.assertEqual(self.post(self.admin,'/inventory/import/confirm',dict(batch_id=batch)).status_code,302)
        self.assertEqual(len(system.query("SELECT * FROM inventory WHERE name='Imported V11'")),1)

    def test_03_requests_all_roles_and_no_self_processing(self):
        iid=self.item['id'];before=system.get_item(iid)['qty']
        for c in (self.admin,self.order,self.encoder,self.employee):
            self.assertEqual(self.post(c,'/requests/create',dict(inventory_id=iid,quantity=1,purpose='regression')).status_code,302)
            r=system.query('SELECT * FROM requests ORDER BY id DESC LIMIT 1')[0]
            self.assertEqual(self.post(c,f'/requests/{r["id"]}/action',dict(action='endorse')).status_code,403)
        rid=r['id'];p=f'/requests/{rid}/action'
        self.assertEqual(self.post(self.encoder,p,dict(action='endorse')).status_code,302)
        self.assertEqual(system.query('SELECT status FROM requests WHERE id=?',(rid,))[0]['status'],'For Super User Approval')
        self.assertEqual(self.post(self.encoder,p,dict(action='approve')).status_code,403)
        self.assertEqual(self.post(self.admin,p,dict(action='approve')).status_code,302)
        self.assertEqual(self.post(self.encoder,p,dict(action='fulfill')).status_code,302)
        self.assertEqual(system.get_item(iid)['qty'],before-1)
        self.assertEqual(self.post(self.encoder,p,dict(action='fulfill')).status_code,403)
        self.assertEqual(self.admin.get('/requests').status_code,200)

    def test_04_disposal_and_correction(self):
        iid=self.item['id'];before=system.get_item(iid)['qty']
        self.assertEqual(self.post(self.encoder,'/asset-controls/disposals/request',dict(inventory_id=iid,quantity=1,reason='Damaged item')).status_code,302)
        d=system.query('SELECT * FROM disposals ORDER BY id DESC LIMIT 1')[0]
        page=self.admin.get('/asset-controls?view=disposals');self.assertEqual(page.status_code,200);self.assertIn(('data-category="'+self.item['category']+'"').encode(),__import__("html").unescape(page.data.decode()).encode())
        self.assertEqual(self.post(self.encoder,f'/asset-controls/disposals/{d["id"]}/decision',dict(decision='approve')).status_code,403)
        self.assertEqual(self.post(self.admin,f'/asset-controls/disposals/{d["id"]}/decision',dict(decision='approve')).status_code,302)
        self.assertEqual(system.get_item(iid)['qty'],before-1)
        self.assertEqual(self.post(self.encoder,'/asset-controls/adjustments/request',dict(inventory_id=iid,proposed_qty=before,reason='Count corrected')).status_code,302)
        a=system.query('SELECT * FROM adjustments ORDER BY id DESC LIMIT 1')[0]
        self.assertEqual(self.post(self.admin,f'/asset-controls/adjustments/{a["id"]}/decision',dict(decision='approve')).status_code,302)
        self.assertEqual(system.get_item(iid)['qty'],before)
        self.assertEqual(self.admin.get('/asset-controls').status_code,200)

    def test_05_assignment_and_audit(self):
        iid=self.item['id'];emp=system.query("SELECT id FROM users WHERE email='employee@ecmci.com'")[0]['id']
        self.assertEqual(self.post(self.encoder,'/assignments/create',dict(inventory_id=iid,employee_id=emp,quantity=1)).status_code,302)
        a=system.query('SELECT * FROM assignments ORDER BY id DESC LIMIT 1')[0]
        self.assertEqual(self.employee.get('/assignments').status_code,200)
        self.assertEqual(self.post(self.employee,f'/assignments/{a["id"]}/ack',dict(signature_name='Department Employee')).status_code,302)
        self.assertEqual(system.query('SELECT status FROM assignments WHERE id=?',(a['id'],))[0]['status'],'Acknowledged')
        enc=system.query("SELECT id FROM users WHERE email='it@ecmci.com'")[0]['id']
        self.assertEqual(self.post(self.admin,'/inventory-audit/create',dict(title='QA audit',category=self.item['category'],assigned_to=enc)).status_code,302)
        a=system.query('SELECT * FROM physical_audits ORDER BY id DESC LIMIT 1')[0];path=f'/inventory-audit/{a["id"]}'
        self.assertEqual(self.encoder.get(path).status_code,200)
        rows=system.query('SELECT * FROM audit_counts WHERE audit_id=?',(a['id'],))
        data={f'actual_{r["id"]}':str(r['expected_qty']) for r in rows}
        r=self.post(self.encoder,path,{**data,'draft_revision':0,'audit_action':'draft'});self.assertEqual(r.status_code,200,r.data)
        r=self.post(self.encoder,path,{**data,'draft_revision':1,'audit_action':'finalize'});self.assertEqual(r.status_code,200,r.data)
        self.assertTrue(r.json['finalized']);self.assertEqual(self.admin.get(path).status_code,200)

    def test_06_procurement(self):
        iid=self.item['id'];before=system.get_item(iid)['qty']
        self.assertEqual(self.post(self.order,'/requisitions/create',dict(inventory_id=iid,description='QA delivery',quantity=3)).status_code,302)
        r=system.query('SELECT * FROM requisitions ORDER BY id DESC LIMIT 1')[0];pid=r['id']
        self.assertEqual(self.post(self.admin,f'/procurement/requisition/{pid}/decision',dict(decision='approve')).status_code,302)
        self.assertEqual(self.admin.get('/procurement?stage=orders').status_code,200)
        vendor=system.query('SELECT id FROM vendors LIMIT 1')[0]['id']
        self.assertEqual(self.post(self.order,'/procurement/orders/create',dict(requisition_id=pid,vendor_id=vendor,unit_cost=4)).status_code,302)
        o=system.query('SELECT * FROM purchase_orders ORDER BY id DESC LIMIT 1')[0]
        self.assertEqual(self.admin.get('/procurement?stage=receiving').status_code,200)
        self.assertEqual(self.post(self.encoder,f'/procurement/orders/{o["id"]}/receive',dict(delivered_qty=3,accepted_qty=2,condition_notes='One damaged')).status_code,302)
        self.assertEqual(system.get_item(iid)['qty'],before+2)
        self.assertEqual(self.post(self.encoder,f'/procurement/orders/{o["id"]}/receive',dict(delivered_qty=1,accepted_qty=1)).status_code,302)
        self.assertEqual(system.get_item(iid)['qty'],before+3);self.assertEqual(self.admin.get('/procurement?stage=history').status_code,200)
        self.assertTrue(self.admin.get(f'/requisitions/{pid}/pdf').data.startswith(b'%PDF'))

    def test_07_maintenance_and_exports(self):
        iid=self.item['id'];payload=dict(inventory_id=iid,kind='Repair',condition_after='Good',performed_on='2026-12-29',cost=5,description='Regression maintenance')
        r=self.post(self.encoder,'/asset-operations/maintenance/draft',payload,json_data=True);self.assertEqual(r.status_code,200,r.data);did=r.json['draft_id']
        self.assertEqual(self.encoder.get(f'/asset-operations?view=maintenance&draft={did}').status_code,200)
        self.assertEqual(self.post(self.encoder,'/asset-operations/maintenance/create',{**payload,'draft_id':did}).status_code,302)
        self.assertEqual(self.encoder.get('/asset-operations?view=maintenance').status_code,200)
        self.assertEqual(self.post(self.encoder,'/asset-operations/transfer/create',dict(inventory_id=iid,quantity=1,kind='Return',from_department=system.get_item(iid)['location'],to_department='B')).status_code,302)
        tr=system.query('SELECT id FROM transfers ORDER BY id DESC LIMIT 1')[0]['id']
        self.assertEqual(self.post(self.admin,f'/asset-operations/transfer/{tr}/complete').status_code,302)
        self.assertEqual(self.admin.get('/asset-operations').status_code,200)
        for kind in system.EXPORTS:
            for fmt in ('csv','xlsx','pdf'):
                with self.subTest(kind=kind,fmt=fmt):
                    r=self.admin.get(f'/client-reports/export/{kind}?format={fmt}')
                    self.assertEqual(r.status_code,200,r.data[:100]);self.assertTrue(r.data)
                    if fmt=='pdf':self.assertTrue(r.data.startswith(b'%PDF'))
                    if fmt=='xlsx':self.assertTrue(r.data.startswith(b'PK'))
        self.assertTrue(self.admin.get('/reports/xlsx/movements').data.startswith(b'PK'))
        self.assertEqual(self.admin.get(f'/api/forecast/{iid}').json['is_demo'],False)
        self.assertEqual(self.admin.get(f'/api/forecast-demo/{iid}').json['is_demo'],True)

    def test_08_password_reset_and_all_eight_roles(self):
        for role in ('Admin','Inventory Manager','Finance','Report Generator','Super User'):
            slug=role.lower().replace(' ','-');email=f'qa-{slug}@example.com'
            created=self.post(self.admin,'/users/create',dict(name='QA '+role,email=email,role=role,department='QA'))
            self.assertEqual(created.status_code,200)
            password=re.search(rb'data-password="([^"]+)"',created.data).group(1).decode()
            c=self.login(email,password);self.assertIn(b'Action required',c.get('/settings').data)
            self.assertTrue(c.get('/requests').location.endswith('/settings'))
            self.assertEqual(self.post(c,'/settings',dict(save_section='password',current_password=password,new_password='Testing12345!',confirm_password='Testing12345!')).status_code,302)
            self.assertEqual(c.get('/requests').status_code,200)
            self.assertEqual(self.post(c,'/requests/create',dict(inventory_id=self.item['id'],quantity=1)).status_code,302)
            r=system.query('SELECT id FROM requests ORDER BY id DESC LIMIT 1')[0]
            self.assertEqual(self.post(c,f'/requests/{r["id"]}/action',dict(action='approve')).status_code,403)
        uid=system.query("SELECT id FROM users WHERE email='employee@ecmci.com'")[0]['id']
        me=system.query("SELECT id FROM users WHERE email='hr@ecmci.com'")[0]['id']
        guest=system.app.test_client();guest.get('/login')
        self.assertEqual(self.post(guest,'/forgot-password',dict(email='employee@ecmci.com')).status_code,302)
        self.assertIn(b'Reset requested',self.admin.get('/users').data)
        self.assertEqual(self.post(self.encoder,f'/users/{uid}/reset-password').status_code,403)
        self.assertEqual(self.post(self.admin,f'/users/{me}/reset-password').status_code,403)
        r=self.post(self.admin,f'/users/{uid}/reset-password');self.assertEqual(r.status_code,200,r.data[:100]);self.assertEqual(r.headers.get('Cache-Control'),'no-store')
        password=re.search(rb'data-password="([^"]+)"',r.data).group(1).decode()
        self.assertEqual(self.employee.get('/requests').status_code,302)
        old=system.app.test_client();old.get('/login');self.assertIn(b'Invalid email or password',self.post(old,'/login',dict(email='employee@ecmci.com',password='employee123'),follow_redirects=True).data)
        new=self.login('employee@ecmci.com',password);self.assertIn(b'Action required',new.get('/settings').data)
        self.assertEqual(self.post(new,'/settings',dict(save_section='password',current_password=password,new_password='NewPassword123!',confirm_password='NewPassword123!')).status_code,302)
        self.assertEqual(new.get('/requests').status_code,200)
        self.assertNotIn(b'data-password=',self.admin.get('/users').data)
        self.assertEqual(self.admin.post('/requests/create',data={'inventory_id':1,'quantity':1}).status_code,400)

if __name__=='__main__':unittest.main(verbosity=2)
