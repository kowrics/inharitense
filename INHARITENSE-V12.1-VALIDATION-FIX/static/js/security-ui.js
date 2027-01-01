(() => {
  'use strict';

  // Accessible show/hide behavior shared by the sign-in and account settings forms.
  document.addEventListener('click', (event) => {
    const toggle = event.target.closest('[data-toggle-password]');
    if (!toggle) return;
    const wrapper = toggle.closest('.password-input-wrap');
    const input = wrapper?.querySelector('input');
    if (!input) return;
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    toggle.textContent = reveal ? 'Hide' : 'Show';
    toggle.setAttribute('aria-label', `${reveal ? 'Hide' : 'Show'} ${input.name.replaceAll('_', ' ')}`);
  });

  // Submission-only validation. Native validation is disabled only after
  // this handler is installed; with JavaScript disabled the HTML/backend checks
  // remain available. Reading validity never dispatches an "invalid" event.
  function validateOnSubmit(form, validate) {
    if (!form) return;
    let showingError = false;
    const clear = (field) => {
      field.classList.remove('field-invalid');
      field.removeAttribute('aria-invalid');
    };
    const clearEdited = (event) => {
      if (event.target.matches('input,select,textarea')) clear(event.target);
    };
    form.addEventListener('input', clearEdited);
    form.addEventListener('change', clearEdited);
    form.addEventListener('submit', (event) => {
      const errors = validate(form.elements);
      if (!errors.length) return;
      event.preventDefault();
      if (showingError) return;
      showingError = true;
      for (const [field, message] of errors) {
        field.classList.add('field-invalid');
        field.setAttribute('aria-invalid', 'true');
      }
      const messages = errors.map(([, message]) => message);
      const firstField = errors[0][0];
      const finish = () => { showingError = false; firstField.focus(); };
      if (window.ECMCI?.notice) {
        window.ECMCI.notice({title:'Please check the form', message:messages, tone:'error'})
          .then(finish, finish);
      } else {
        window.alert(messages.join('\n'));
        finish();
      }
    });
    form.noValidate = true;
  }

  validateOnSubmit(document.querySelector('[data-account-create-form]'), (fields) => {
    const errors = [];
    const name = fields.namedItem('name'), email = fields.namedItem('email');
    const role = fields.namedItem('role'), department = fields.namedItem('department');
    const nameText = name.value.trim(), emailText = email.value.trim();
    if (nameText.length < 2 || nameText.length > 100) errors.push([name, 'Enter an employee name of 2–100 characters.']);
    if (emailText.length > 254 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailText) || email.validity.typeMismatch)
      errors.push([email, 'Enter a valid work email address (e.g. name@company.com).']);
    if (!role.value) errors.push([role, 'Choose a system role.']);
    if (department.value.trim().length > 100) errors.push([department, 'Department must be 100 characters or fewer.']);
    return errors;
  });

  validateOnSubmit(document.querySelector('[data-settings-form]'), (fields) => {
    const errors = [];
    const current = fields.namedItem('current_password'), next = fields.namedItem('new_password'), confirm = fields.namedItem('confirm_password');
    const password = next.value, length = [...password].length;
    if (!current.value) errors.push([current, 'Enter your current or temporary password.']);
    if (!password) errors.push([next, 'Enter a new password.']);
    else if (length < 10 || length > 128 || !/\p{L}/u.test(password) || !/\p{N}/u.test(password))
      errors.push([next, 'Use 10–128 characters including at least one letter and one number.']);
    else if (password === current.value) errors.push([next, 'Choose a different password.']);
    if (!confirm.value) errors.push([confirm, 'Confirm your new password.']);
    else if (password !== confirm.value) errors.push([confirm, 'New passwords do not match.']);
    return errors;
  });

  // The temporary credential is only present in the immediate account-creation response.
  const copyButton = document.querySelector('[data-copy-temp-password]');
  if (copyButton) {
    copyButton.addEventListener('click', async () => {
      const value = document.getElementById('generatedTemporaryPassword')?.textContent?.trim();
      if (!value) return;
      try {
        await navigator.clipboard.writeText(value);
        copyButton.textContent = 'Copied';
      } catch (_) {
        copyButton.textContent = 'Select the password to copy';
      }
    });
  }

  // Client warning improves the experience; the signed, permanent Flask session
  // independently expires after 30 minutes without a request.
  const timeoutMs = Number(document.body.dataset.sessionTimeoutMs || 0);
  if (timeoutMs > 0) {
    const warningMs = Math.min(Number(document.body.dataset.sessionWarningMs || 120000), timeoutMs - 1000);
    let warningTimer;
    let logoutTimer;
    const logout = () => { window.location.assign('/logout'); };
    let lastActivityAt = Date.now();
    let lastKeepaliveAt = Date.now();
    const keepaliveUrl = document.body.dataset.sessionKeepaliveUrl;
    // An authenticated page load follows a user navigation/refresh. Establish the
    // server marker here so the browser warning and server-side timeout share a
    // consistent starting point; background API polling remains excluded.
    if (keepaliveUrl) {
      fetch(keepaliveUrl, { credentials: 'same-origin', cache: 'no-store' }).catch(() => {});
    }
    const noteActivity = () => {
      lastActivityAt = Date.now();
      resetTimers();
      if (keepaliveUrl && lastActivityAt - lastKeepaliveAt >= 60000) {
        lastKeepaliveAt = lastActivityAt;
        fetch(keepaliveUrl, { credentials: 'same-origin', cache: 'no-store' }).catch(() => {});
      }
    };
    const resetTimers = () => {
      window.clearTimeout(warningTimer);
      window.clearTimeout(logoutTimer);
      warningTimer = window.setTimeout(() => {
        const reminder = (window.ECMCI && window.ECMCI.confirm)
          ? window.ECMCI.confirm({
              eyebrow: 'SESSION REMINDER',
              title: 'Are you still there?',
              message: 'Your ECMCI session will expire soon because of inactivity. Stay signed in to keep working, or sign out now.',
              confirm: 'Stay signed in',
              cancel: 'Sign out'
            })
          : Promise.resolve(window.confirm('Your ECMCI session will expire soon because of inactivity. Select OK to continue working, or Cancel to sign out.'));
        reminder.then((keepWorking) => {
          if (keepWorking && keepaliveUrl) {
            // Only explicit confirmation refreshes the server-side activity marker.
            fetch(keepaliveUrl, { credentials: 'same-origin', cache: 'no-store' })
              .then((response) => { if (response.ok) window.location.reload(); else logout(); })
              .catch(logout);
          } else if (keepWorking) window.location.reload();
          else logout();
        });
      }, timeoutMs - warningMs);
      logoutTimer = window.setTimeout(logout, timeoutMs);
    };
    ['pointerdown', 'pointermove', 'keydown', 'scroll', 'touchstart'].forEach((name) => {
      document.addEventListener(name, noteActivity, { passive: true });
    });
    resetTimers();
  }
})();
