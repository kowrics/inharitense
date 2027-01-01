"""Optional real-browser regression; needs Playwright and Chromium (not runtime deps).

pip install playwright
python -m playwright install chromium
python tests/test_validation_browser.py

Or set BROWSER_EXECUTABLE_PATH and BROWSER_ARGS (JSON array) for an installed browser.
Uses a temporary copy of the demo database; does not touch deployed data.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
TMP=tempfile.TemporaryDirectory()
db_path=Path(TMP.name)/'browser-test.db'
shutil.copy2(ROOT/'inharitense.db',db_path)
os.environ['INHARITENSE_DB_PATH']=str(db_path)
os.environ['APP_ENV']='development'
os.environ.pop('DATABASE_URL',None)
os.environ.pop('SMTP_HOST',None)
import app as system

server=make_server('127.0.0.1',0,system.app,threaded=True)
server_thread=threading.Thread(target=server.serve_forever,daemon=True)
server_thread.start()
base=f'http://127.0.0.1:{server.server_port}'

def check_no_popup(page):
    page.wait_for_timeout(250)
    expect(page.locator('dialog.notice-dialog[open]')).to_have_count(0)

def dismiss(page,text):
    popup=page.locator('dialog.notice-dialog[open]')
    expect(popup).to_have_count(1)
    expect(popup).to_contain_text(text)
    popup.get_by_role('button',name='Okay').click(timeout=12000)
    expect(popup).to_have_count(0)

def login(page,email,pw):
    page.goto(base+'/login')
    page.locator('input[name=email]').first.fill(email)
    page.locator('input[name=password]').fill(pw)
    page.get_by_role('button',name='Sign in to Inventory System').click()
    page.wait_for_load_state('domcontentloaded')

def type_chars(field,text):
    field.press_sequentially(text,delay=28)

def main():
    with sync_playwright() as p:
        options={'headless':True}
        if os.environ.get('BROWSER_EXECUTABLE_PATH'):options['executable_path']=os.environ['BROWSER_EXECUTABLE_PATH']
        if os.environ.get('BROWSER_ARGS'):options['args']=json.loads(os.environ['BROWSER_ARGS'])
        browser=p.chromium.launch(**options)
        print('Chromium version:',browser.version,flush=True)
        errors=[]
        def context():
            c=browser.new_context(viewport={'width':1280,'height':850})
            c.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base) else route.abort())
            return c
        c=context();page=c.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
        login(page,'hr@ecmci.com','hr123')
        page.goto(base+'/users')
        page.get_by_role('button',name='Create Account').click()
        form=page.locator('[data-account-create-form]')
        create=form.get_by_role('button',name='Create Account')
        expect(form).to_be_visible()
        create.click()
        dismiss(page,'Enter an employee name')
        check_no_popup(page)
        type_chars(form.locator('input[name=name]'),'Browser QA Encoder')
        type_chars(form.locator('input[name=email]'),'browserqa')
        form.locator('input[name=department]').click()
        check_no_popup(page)
        create.click()
        dismiss(page,'Enter a valid work email address')
        check_no_popup(page)
        type_chars(form.locator('input[name=email]'),'@example.com')
        form.locator('select[name=role]').select_option('Encoder')
        form.locator('input[name=department]').fill('QA')
        check_no_popup(page)
        # Server-side duplicate: reopen with entered values rather than losing them.
        form.locator('input[name=email]').fill('hr@ecmci.com')
        create.click()
        page.wait_for_load_state('domcontentloaded')
        dismiss(page,'That email already exists.')
        expect(form).to_be_visible()
        expect(form.locator('input[name=name]')).to_have_value('Browser QA Encoder')
        expect(form.locator('select[name=role]')).to_have_value('Encoder')
        form.locator('input[name=email]').fill('browserqa@example.com')
        check_no_popup(page)
        create.click()
        credential=page.locator('dialog.credential-dialog[open]')
        expect(credential).to_be_visible()
        expect(credential).to_contain_text('Account Created',ignore_case=True)
        temporary=page.locator('#credentialData').get_attribute('data-password')
        assert temporary
        credential.locator('.credential-check input').check()
        credential.locator('.credential-next').click()
        credential.locator('.credential-done').click()
        expect(credential).to_have_count(0)
        print('PASS: account creation required/email validation occurs once on submit; typing is quiet; duplicate reopens form; successful creation.',flush=True)

        # A second context signs in as the new account.
        nc=context();np=nc.new_page();np.on('pageerror',lambda e:errors.append(str(e)))
        login(np,'browserqa@example.com',temporary)
        expect(np).to_have_url(base+'/settings')
        mandatory=np.locator('dialog.notice-dialog[open]')
        expect(mandatory).to_contain_text('Action required')
        expect(mandatory).to_contain_text('must change your temporary password')
        expect(mandatory.locator('.notice-x')).to_have_count(0)
        np.keyboard.press('Escape')
        expect(mandatory).to_be_visible()
        np.mouse.click(5,5)
        expect(mandatory).to_be_visible()
        if os.environ.get('BROWSER_TEST_SCREENSHOT_DIR'):
            np.screenshot(path=str(Path(os.environ['BROWSER_TEST_SCREENSHOT_DIR'])/'mandatory-password.png'))
        mandatory.get_by_role('button',name='Proceed to Password Update').click()
        expect(mandatory).to_have_count(0)
        expect(np.locator('[data-current-password]')).to_be_focused()
        expect(np.locator('#navToggle')).to_be_disabled()
        expect(np.locator('#backButton')).to_be_disabled()
        expect(np.locator('[data-profile-form] button[type=submit]')).to_be_disabled()
        assert nc.request.get(base+'/api/dashboard').status==403
        np.goto(base+'/inventory')
        expect(np).to_have_url(base+'/settings')
        expect(mandatory).to_be_visible()
        mandatory.get_by_role('button',name='Proceed to Password Update').click()
        expect(mandatory).to_have_count(0)
        print('PASS: mandatory modal on first sign-in; Esc and backdrop cannot close; proceeding focuses password form; direct route/API access blocked.',flush=True)

        # Invalid empty submit, then typing short password, confirm mismatch, successful update.
        password_form=np.locator('[data-settings-form]')
        update=password_form.get_by_role('button',name='Update Password')
        update.click()
        dismiss(np,'Enter your current or temporary password.')
        password_form.locator('[data-current-password]').fill(temporary)
        type_chars(password_form.locator('[data-new-password]'),'short1')
        password_form.locator('[data-confirm-password]').click()
        check_no_popup(np)
        update.click()
        dismiss(np,'Use 10–128 characters')
        check_no_popup(np)
        password_form.locator('[data-new-password]').fill('')
        type_chars(password_form.locator('[data-new-password]'),'BrowserValid123')
        type_chars(password_form.locator('[data-confirm-password]'),'Different123')
        check_no_popup(np)
        update.click()
        dismiss(np,'New passwords do not match.')
        check_no_popup(np)
        password_form.locator('[data-confirm-password]').fill('BrowserValid123')
        check_no_popup(np)
        # A server-side failure also produces only the submitted error, not another lock popup.
        password_form.locator('[data-current-password]').fill('WrongPassword123')
        update.click()
        np.wait_for_load_state('domcontentloaded')
        dismiss(np,'Incorrect current password.')
        check_no_popup(np)
        assert nc.request.get(base+'/api/dashboard').status==403
        password_form.locator('[data-current-password]').fill(temporary)
        type_chars(password_form.locator('[data-new-password]'),'BrowserValid123')
        type_chars(password_form.locator('[data-confirm-password]'),'BrowserValid123')
        check_no_popup(np)
        update.click()
        np.wait_for_load_state('domcontentloaded')
        expect(np).to_have_url(base+'/')
        dismiss(np,'Password updated successfully.')
        expect(np.locator('#navToggle')).to_be_enabled()
        assert nc.request.get(base+'/api/dashboard').status==200
        np.goto(base+'/settings')
        check_no_popup(np)
        expect(np.locator('[data-password-requirement]')).to_have_count(0)
        profile=np.locator('[data-profile-form]')
        profile.locator('input[name=name]').fill('Browser QA Profile')
        profile.get_by_role('button',name='Save Changes').click()
        np.wait_for_load_state('domcontentloaded')
        dismiss(np,'Profile saved.')
        check_no_popup(np)
        print('PASS: empty/weak/mismatched/wrong current password errors only after submission; valid update unlocks modules; notice does not recur; profile independently saves.',flush=True)

        # Other native forms on the same global input/change handler.
        np.goto(base+'/inventory')
        np.get_by_role('button',name='+ Add item',exact=False).click()
        inv=np.locator('#itemForm')
        expect(inv).to_be_visible()
        name=inv.locator('input[name=name]')
        type_chars(name,'Test')
        name.fill('')
        inv.locator('[name=category]').click()
        check_no_popup(np)
        inv.locator('[name=category]').select_option(index=1)
        expect(inv.locator('#fItemNo')).not_to_have_value('')
        expect(inv.locator('#fCode')).not_to_have_value('')
        check_no_popup(np)
        # Force native form submission with blank required name; validation notice is still present.
        inv.locator('button[type=submit]').click()
        modal=np.locator('dialog.notice-dialog[open]')
        expect(modal).to_have_count(1)
        expect(modal).to_contain_text('Please check the form')
        modal.get_by_role('button',name='Okay').click()
        expect(modal).to_have_count(0)
        type_chars(name,'New item')
        check_no_popup(np)
        print('PASS: native Inventory Add Item form also stays quiet during typing and change; failed submit still displays one validation modal.',flush=True)
        # Representative native forms elsewhere in the system, including dependent
        # fields and numeric constraints. They must not generate premature notices.
        np.goto(base+'/requests')
        req=np.locator('[data-draft-form="stock-request"]')
        req.locator('[name=quantity]').fill('0')
        type_chars(req.locator('[name=purpose]'),'Additional QA supplies')
        check_no_popup(np)
        req.locator('[name=inventory_id]').select_option(index=1)
        check_no_popup(np)
        req.get_by_role('button',name='Submit request').click()
        dismiss(np,'Please check the form')
        req.locator('[name=quantity]').fill('1')
        check_no_popup(np)

        np.goto(base+'/asset-operations?view=circulation')
        transfer=np.locator('[data-draft-form="asset-transfer"]')
        transfer.locator('[name=inventory_id]').select_option(index=1)
        transfer.locator('[name=quantity]').fill('0')
        type_chars(transfer.locator('[name=to_department]'),'QA Department')
        check_no_popup(np)
        transfer.get_by_role('button',name='Submit Request').click()
        dismiss(np,'Please check the form')
        transfer.locator('[name=quantity]').fill('1')
        check_no_popup(np)
        print('PASS: Stock Requests and Asset Circulation also validate only after submission.',flush=True)
        assert not errors,errors
        print('PASS: no page script errors detected in tested workflows.',flush=True)
        browser.close()

try:
    main()
finally:
    server.shutdown()
    TMP.cleanup()
