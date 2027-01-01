"""Account/password integration checks on a temporary copy of the bundled database."""
import re
import unittest
import test_workflows as workflows

system = workflows.system
login = workflows.V11Test.login
post = workflows.V11Test.post

class ValidationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.admin = login('hr@ecmci.com', 'hr123')

    def test_01_account_validation_and_duplicate(self):
        original = system.query('SELECT COUNT(*) AS n FROM users')[0]['n']
        for data, expected in [
            ({'name':'','email':'','role':''}, b'Enter an employee name'),
            ({'name':'QA Validation','email':'invalid-email','role':'Encoder'}, b'Enter a valid work email address'),
            ({'name':'QA Validation','email':'valid@example.com','role':''}, b'Choose a valid system role'),
            ({'name':'QA Validation','email':'hr@ecmci.com','role':'Encoder'}, b'That email already exists'),
            ({'name':'QA Validation','email':'test@example.com','role':'Encoder','department':'x'*101}, b'Department must be 100 characters'),
        ]:
            with self.subTest(data=data):
                response = post(self.admin, '/users/create', data)
                self.assertIn(response.status_code, (400,409))
                self.assertIn(expected, response.data)
                self.assertIn(b'data-reopen-account', response.data)
                self.assertNotIn(b'id="credentialData"', response.data)
        self.assertEqual(system.query('SELECT COUNT(*) AS n FROM users')[0]['n'], original)

    def test_02_first_login_password_gate_and_validation(self):
        email = 'qa-submission-validation@example.com'
        created = post(self.admin, '/users/create', dict(name='QA New Encoder',email=email,role='Encoder',department='QA'))
        self.assertEqual(created.status_code, 200)
        temporary = re.search(rb'data-password="([^"]+)"',created.data).group(1).decode()
        client = login(email,temporary)
        settings = client.get('/settings')
        self.assertIn(b'data-password-requirement',settings.data)
        self.assertIn(b'data-password-locked="1"',settings.data)
        self.assertIn(b'data-settings-form',settings.data)
        self.assertTrue(client.get('/inventory').location.endswith('/settings'))
        self.assertEqual(client.get('/api/dashboard').status_code,403)
        profile = post(client,'/settings',dict(save_section='profile',name='Bypass attempt',phone='123'))
        self.assertIn(b'Change your temporary password first.',profile.data)
        before=system.query('SELECT name,password_hash,must_change_password,auth_version FROM users WHERE email=?',(email,))[0]
        self.assertEqual(before['name'],'QA New Encoder')
        self.assertTrue(before['must_change_password'])
        for data,expected in [
            ({'current_password':'','new_password':'','confirm_password':''},b'Enter your current or temporary password.'),
            ({'current_password':temporary,'new_password':'','confirm_password':''},b'Enter a new password.'),
            ({'current_password':temporary,'new_password':'short1','confirm_password':'short1'},b'Use 10'),
            ({'current_password':temporary,'new_password':'LongValid123','confirm_password':''},b'Confirm your new password.'),
            ({'current_password':temporary,'new_password':'LongValid123','confirm_password':'Different123'},b'New passwords do not match.'),
            ({'current_password':'WrongPassword1','new_password':'LongValid123','confirm_password':'LongValid123'},b'Incorrect current password.'),
            ({'current_password':temporary,'new_password':temporary,'confirm_password':temporary},b'Choose a different password.'),
        ]:
            with self.subTest(expected=expected):
                failed=post(client,'/settings',dict(save_section='password',**data))
                self.assertIn(expected,failed.data)
                self.assertNotIn(b'data-password-requirement',failed.data) # no second reminder after an invalid submission
                self.assertIn(b'data-password-locked="1"',failed.data)
                self.assertNotIn(b'Password updated successfully.',failed.data)
                self.assertEqual(system.query('SELECT name,password_hash,must_change_password,auth_version FROM users WHERE email=?',(email,))[0],before)
                self.assertEqual(client.get('/api/dashboard').status_code,403)
        updated=post(client,'/settings',dict(save_section='password',current_password=temporary,new_password='LongValid123',confirm_password='LongValid123'),follow_redirects=True)
        self.assertEqual(updated.status_code,200)
        self.assertIn(b'Password updated successfully.',updated.data)
        after=system.query('SELECT name,password_hash,must_change_password,auth_version FROM users WHERE email=?',(email,))[0]
        self.assertFalse(after['must_change_password'])
        self.assertNotEqual(after['password_hash'],before['password_hash'])
        self.assertEqual(after['auth_version'],before['auth_version']+1)
        self.assertEqual(client.get('/inventory').status_code,200)
        settings=client.get('/settings')
        self.assertNotIn(b'data-password-requirement',settings.data)
        self.assertIn(b'data-password-locked="0"',settings.data)
        # Profile is an independent form; no password fields needed.
        saved=post(client,'/settings',dict(save_section='profile',name='QA Encoder Renamed',phone='123'),follow_redirects=True)
        self.assertIn(b'Profile saved.',saved.data)
        self.assertEqual(system.query('SELECT name FROM users WHERE email=?',(email,))[0]['name'],'QA Encoder Renamed')
        signed_in=login(email,'LongValid123')
        self.assertEqual(signed_in.get('/inventory').status_code,200)
        self.assertNotIn(b'data-password-requirement',signed_in.get('/settings').data)
        login_page=system.app.test_client();login_page.get('/login')
        old=post(login_page,'/login',dict(email=email,password=temporary),follow_redirects=True)
        self.assertIn(b'Invalid email or password.',old.data)
        self.assertEqual(login_page.get('/inventory').status_code,302)

if __name__ == '__main__':
    unittest.main(verbosity=2)
