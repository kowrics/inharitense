"""V12 allocation workflow integration tests, using an isolated database."""
from test_workflows import system, V11Test
import unittest, uuid, re, json, html

class LocationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin=V11Test.login('hr@ecmci.com','hr123')
        cls.encoder=V11Test.login('it@ecmci.com','it123')
        cls.employee=V11Test.login('employee@ecmci.com','employee123') if not system.query("SELECT * FROM users WHERE email='employee@ecmci.com' AND auth_version>1") else None
    def post(self,c,path,data=None,json_data=False,follow=False):
        return V11Test.post(c,path,data,follow_redirects=follow,json_data=json_data)
    def create(self,name,qty=3,location='Main Office'):
        r=self.post(self.admin,'/api/inventory',dict(name=name,category='IT & BPO Equipment',unit='piece',qty=qty,min_qty=0,max_qty=50,location=location),True)
        self.assertEqual(r.status_code,200,r.data)
        iid=r.json['id'];self.assertEqual(str(uuid.UUID(iid)),iid)
        return iid
    def breakdown(self,iid):
        return {r['location']:r['quantity'] for r in system.locations_for(iid)}
    def check(self,iid,expected):
        self.assertEqual(self.breakdown(iid),expected)
        actual=system.get_item(iid)
        self.assertEqual(actual['qty'],sum(expected.values()))
        if len(expected)>1:self.assertEqual(actual['location'],'Multiple Locations')
        elif expected:self.assertEqual(actual['location'],next(iter(expected)))
    def transfer(self,iid,source,dest,q,kind='Transfer',complete=True):
        r=self.post(self.encoder,'/asset-operations/transfer/create',dict(inventory_id=iid,kind=kind,quantity=q,from_department=source,to_department=dest),follow=True)
        self.assertIn(b'Custody request recorded.',r.data)
        row=system.query('SELECT * FROM transfers WHERE inventory_id=? ORDER BY requested_at DESC LIMIT 1',(iid,))[0]
        if complete:
            res=self.post(self.admin,f"/asset-operations/transfer/{row['id']}/complete",follow=True)
            self.assertIn(b'Custody movement confirmed.',res.data)
        return row['id']
    def test_01_three_locations_partial_history(self):
        iid=self.create('QA three laptops')
        self.transfer(iid,'Main Office','IT Department',1)
        self.check(iid,{'Main Office':2,'IT Department':1})
        self.transfer(iid,'Main Office','BPO Department',1)
        self.check(iid,{'Main Office':1,'IT Department':1,'BPO Department':1})
        page=self.admin.get('/inventory')
        self.assertIn(b'Multiple Locations',page.data)
        match=re.search(r'data-location-breakdown=\'([^\']+)\' data-item-name="QA three laptops"',page.data.decode())
        self.assertIsNotNone(match)
        self.assertEqual({x['location']:x['quantity'] for x in json.loads(html.unescape(match.group(1)))},self.breakdown(iid))
        self.transfer(iid,'IT Department','BPO Department',1)
        self.check(iid,{'Main Office':1,'BPO Department':2})
        self.transfer(iid,'BPO Department','Main Office',2,'Return')
        self.check(iid,{'Main Office':3})
        history=system.query('SELECT * FROM location_movements WHERE inventory_id=? ORDER BY created_at',(iid,))
        self.assertEqual(len(history),5)
        self.assertEqual(history[-1]['source'],'BPO Department')
        self.assertEqual(history[-1]['destination'],'Main Office')
        self.assertEqual(history[-1]['quantity'],2)
        self.assertIsNotNone(history[-1]['transfer_id'])
        self.assertEqual(len(system.query('SELECT * FROM movements WHERE inventory_id=?',(iid,))),1) # transfers don't change total stock
        self.assertTrue(self.admin.get('/client-reports/export/location_movements?format=csv').data)
    def test_02_failed_cancelled_and_stale_transfer(self):
        iid=self.create('QA race laptops')
        t1=self.transfer(iid,'Main Office','IT',2,complete=False)
        t2=self.transfer(iid,'Main Office','BPO',2,complete=False)
        self.check(iid,{'Main Office':3})
        self.post(self.admin,f'/asset-operations/transfer/{t1}/complete')
        self.check(iid,{'Main Office':1,'IT':2})
        r=self.post(self.admin,f'/asset-operations/transfer/{t2}/complete',follow=True)
        self.assertIn(b'Only 1 units are available',r.data)
        self.assertIn(b'flash error',r.data)
        self.check(iid,{'Main Office':1,'IT':2})
        self.assertEqual(system.query('SELECT status FROM transfers WHERE id=?',(t2,))[0]['status'],'Pending')
        self.post(self.encoder,f'/asset-operations/transfer/{t2}/cancel')
        self.check(iid,{'Main Office':1,'IT':2})
        self.assertEqual(system.query('SELECT status FROM transfers WHERE id=?',(t2,))[0]['status'],'Cancelled')
        self.post(self.admin,f'/asset-operations/transfer/{t1}/complete')
        self.post(self.admin,f'/asset-operations/transfer/{t2}/complete')
        self.check(iid,{'Main Office':1,'IT':2})
        self.assertEqual(len(system.query('SELECT * FROM location_movements WHERE inventory_id=?',(iid,))),2)
        failed=self.post(self.encoder,'/asset-operations/transfer/create',dict(inventory_id=iid,kind='Transfer',quantity=3,from_department='IT',to_department='Other'),follow=True)
        self.assertIn(b'flash error',failed.data)
    def test_03_stock_and_assignment_sync(self):
        iid=self.create('QA stock sync')
        self.transfer(iid,'Main Office','IT',1)
        r=self.post(self.admin,'/api/movement',dict(inventory_id=iid,movement_type='out',quantity=1),True)
        self.assertEqual(r.status_code,400)
        r=self.post(self.admin,'/api/movement',dict(inventory_id=iid,movement_type='out',quantity=2,location='IT'),True)
        self.assertEqual(r.status_code,400)
        self.check(iid,{'Main Office':2,'IT':1})
        r=self.post(self.admin,'/api/movement',dict(inventory_id=iid,movement_type='in',quantity=2,location=' it '),True)
        self.assertEqual(r.status_code,200)
        self.check(iid,{'Main Office':2,'IT':3})
        employee=system.query("SELECT id FROM users WHERE role='Employee' LIMIT 1")[0]['id']
        r=self.post(self.encoder,'/assignments/create',dict(inventory_id=iid,employee_id=employee,quantity=1,location='IT'),follow=True)
        self.assertIn(b'Item assigned.',r.data);self.assertIn(b'flash success',r.data)
        self.check(iid,{'Main Office':2,'IT':2})
        r=self.post(self.admin,'/api/inventory',dict(id=iid,location='Other'),True)
        self.assertEqual(r.status_code,400)
        self.check(iid,{'Main Office':2,'IT':2})
    def test_04_full_edit_and_archive(self):
        iid=self.create('QA single location')
        r=self.post(self.admin,'/api/inventory',dict(id=iid,location='New Office'),True)
        self.assertEqual(r.status_code,200);self.check(iid,{'New Office':3})
        self.assertEqual(self.post(self.admin,'/api/movement',dict(inventory_id=iid,movement_type='out',quantity=3,location='New Office'),True).status_code,200)
        self.check(iid,{})
        r=self.admin.delete('/api/inventory/'+iid,json={'reason':'Retiring zero stock item'},headers={'X-CSRFToken':V11Test.csrf(self.admin)})
        self.assertEqual(r.status_code,200,r.data)
        self.assertIsNone(system.get_item(iid))
        self.assertEqual(len(system.query('SELECT * FROM inventory_deletion_logs WHERE inventory_id=?',(iid,))),1)
        self.assertNotIn(b'QA single location',self.admin.get('/inventory').data)

if __name__=='__main__':unittest.main(verbosity=2)
