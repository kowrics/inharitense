/* ==========================================================================
   ECMCI records UI (frontend only)
   1. Pagination for record tables/lists   -> <div data-paginate="10"> ... </div>
   2. "Stay where I was" after a reload     -> page number, scroll position, active tab
   3. Notice / prompt popups                -> ECMCI.notice(), ECMCI.prompt()

   HOW PERSISTENCE WORKS
   - Page number lives in the URL (?page=3) so reload, copy-link and back/forward all work.
   - Scroll position + active tab live in sessionStorage and are restored on reload,
     back/forward, and after a form post that redirects to the same page.
   - Opening a page from the menu always starts fresh (page 1, top).

   BACKEND LATER: when real server-side pagination exists, render the same
   <nav class="pager"> markup from Jinja and drop data-paginate from that table.
   ========================================================================== */
(function () {
  'use strict';

  /* ---------- helpers ---------- */
  var PATH = location.pathname;
  var nav = (performance.getEntriesByType && performance.getEntriesByType('navigation')[0]) || null;
  var navType = nav ? nav.type : 'navigate';
  var sameDoc = false;
  try { sameDoc = !!document.referrer && new URL(document.referrer).pathname === PATH; } catch (_) { /* ignore */ }
  var restoring = navType === 'reload' || navType === 'back_forward' || sameDoc;

  var store = {
    get: function (k) { try { return sessionStorage.getItem('ecmci:' + k); } catch (_) { return null; } },
    set: function (k, v) { try { sessionStorage.setItem('ecmci:' + k, v); } catch (_) { /* storage may be unavailable */ } },
    del: function (k) { try { sessionStorage.removeItem('ecmci:' + k); } catch (_) { /* ignore */ } }
  };
  var pref = {
    get: function (k) { try { return localStorage.getItem('ecmci:' + k); } catch (_) { return null; } },
    set: function (k, v) { try { localStorage.setItem('ecmci:' + k, v); } catch (_) { /* ignore */ } }
  };

  /* A page "scope" = path + tab query (view/stage), ignoring page numbers */
  var scope = (function () {
    var u = new URL(location.href), keep = [];
    u.searchParams.forEach(function (v, k) { if (!/page$/.test(k)) keep.push(k + '=' + v); });
    return PATH + (keep.length ? '?' + keep.join('&') : '');
  })();

  function el(tag, cls, html) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }

  /* ---------- 1. Pagination ---------- */
  var pagers = [];

  function initPager(box, index) {
    var baseSize = parseInt(box.dataset.paginate, 10) || 10;
    var sizeOptions = Array.from(new Set([10, 25, 50, baseSize])).sort(function (a, b) { return a - b; });
    var key = box.dataset.pageKey || (index ? 'p' + (index + 1) : '');
    var param = key ? key + '_page' : 'page';
    var itemSelector = box.dataset.items || 'tbody > tr';
    var size = parseInt(pref.get('pager-size') || '', 10);
    if (sizeOptions.indexOf(size) === -1) size = baseSize;
    if (box.hasAttribute('data-paginate-fixed')) size = baseSize;

    var page = 1;
    var fromUrl = parseInt(new URL(location.href).searchParams.get(param), 10);
    if (fromUrl > 0) page = fromUrl;
    else if (restoring) {
      var saved = parseInt(store.get('page:' + scope + ':' + param) || '', 10);
      if (saved > 0) page = saved;
    }

    var anchor = box.closest('.figma-table-shell, .table-wrap, .cl-scroll, .report-table-wrap') || box;
    var pager = el('nav', 'pager');
    pager.setAttribute('aria-label', 'Pagination');
    anchor.insertAdjacentElement('afterend', pager);

    function allItems() {
      return Array.from(box.querySelectorAll(itemSelector)).filter(function (r) {
        return !r.matches('[data-no-paginate], .empty') && !r.querySelector(':scope > td.empty');
      });
    }
    function matching() {
      return allItems().filter(function (r) { return r.style.display !== 'none' && !r.dataset.filtered; });
    }
    function pageWindow(current, pages) {
      var set = {}, out = [], i;
      [1, pages, current - 1, current, current + 1].forEach(function (n) { if (n >= 1 && n <= pages) set[n] = true; });
      var nums = Object.keys(set).map(Number).sort(function (a, b) { return a - b; });
      for (i = 0; i < nums.length; i++) {
        if (i && nums[i] - nums[i - 1] > 1) out.push('…');
        out.push(nums[i]);
      }
      return out;
    }
    function remember() {
      var u = new URL(location.href);
      if (page > 1) u.searchParams.set(param, String(page)); else u.searchParams.delete(param);
      try { history.replaceState(history.state, '', u.pathname + u.search + u.hash); } catch (_) { /* e.g. opened from disk (file://) */ }
      store.set('page:' + scope + ':' + param, String(page));
    }

    function render(scrollIntoView) {
      var all = allItems(), rows = matching();
      var total = rows.length, pages = Math.max(1, Math.ceil(total / size));
      page = Math.min(Math.max(1, page), pages);
      all.forEach(function (r) { r.hidden = true; });
      rows.slice((page - 1) * size, page * size).forEach(function (r) { r.hidden = false; });

      var first = total ? (page - 1) * size + 1 : 0, last = Math.min(page * size, total);
      var showBar = total > sizeOptions[0];
      pager.hidden = !showBar;
      if (showBar) {
        var btns = '<button type="button" class="pager-btn" data-go="' + (page - 1) + '"' + (page <= 1 ? ' disabled' : '') + ' aria-label="Previous page">‹ Prev</button>';
        pageWindow(page, pages).forEach(function (n) {
          btns += n === '…'
            ? '<span class="pager-gap" aria-hidden="true">…</span>'
            : '<button type="button" class="pager-btn' + (n === page ? ' is-active' : '') + '" data-go="' + n + '"' + (n === page ? ' aria-current="page"' : '') + ' aria-label="Page ' + n + '">' + n + '</button>';
        });
        btns += '<button type="button" class="pager-btn" data-go="' + (page + 1) + '"' + (page >= pages ? ' disabled' : '') + ' aria-label="Next page">Next ›</button>';
        var sizeSelect = box.hasAttribute('data-paginate-fixed') ? '' :
          '<label class="pager-size">Rows <select aria-label="Rows per page">' +
          sizeOptions.map(function (n) { return '<option value="' + n + '"' + (n === size ? ' selected' : '') + '>' + n + '</option>'; }).join('') +
          '</select></label>';
        pager.innerHTML =
          '<div class="pager-info">Showing <b>' + first + '–' + last + '</b> of <b>' + total + '</b> records</div>' +
          '<div class="pager-controls">' + btns + '</div>' + sizeSelect;
      }
      remember();
      if (scrollIntoView && box.getBoundingClientRect().top < 0) {
        (anchor).scrollIntoView({ block: 'start', behavior: 'smooth' });
      }
      box.dispatchEvent(new CustomEvent('pager:render', { bubbles: true, detail: { page: page, pages: pages, total: total } }));
    }

    pager.addEventListener('click', function (e) {
      var b = e.target.closest('[data-go]');
      if (!b || b.disabled) return;
      page = parseInt(b.dataset.go, 10);
      render(true);
    });
    pager.addEventListener('change', function (e) {
      if (!e.target.matches('.pager-size select')) return;
      size = parseInt(e.target.value, 10);
      pref.set('pager-size', String(size));
      page = 1;
      render(false);
      pagers.forEach(function (p) { if (p.box !== box && !p.fixed) p.setSize(size); });
    });

    /* Other scripts may hide rows with style.display (e.g. the inventory search). Re-page after them. */
    (box.dataset.paginateFilter || '').split(',').forEach(function (sel) {
      sel = sel.trim();
      if (!sel) return;
      document.querySelectorAll(sel).forEach(function (input) {
        ['input', 'change'].forEach(function (evt) {
          input.addEventListener(evt, function () { setTimeout(function () { page = 1; render(false); }, 0); });
        });
      });
    });

    var api = {
      box: box,
      fixed: box.hasAttribute('data-paginate-fixed'),
      render: render,
      setSize: function (n) { if (sizeOptions.indexOf(n) > -1) { size = n; page = 1; render(false); } },
      /* make sure a given row/item is on the visible page */
      reveal: function (item) {
        var idx = matching().indexOf(item);
        if (idx < 0) return;
        var target = Math.floor(idx / size) + 1;
        if (target !== page) { page = target; render(false); }
      }
    };
    box.__pager = api;
    pagers.push(api);
    render(false);
  }

  /* ---------- 2. Scroll + tab persistence ---------- */
  function initPersistence() {
    if ('scrollRestoration' in history) history.scrollRestoration = 'manual';
    var scrollKey = 'scroll:' + scope, timer;
    window.addEventListener('scroll', function () {
      clearTimeout(timer);
      timer = setTimeout(function () { store.set(scrollKey, String(window.scrollY)); }, 120);
    }, { passive: true });
    window.addEventListener('pagehide', function () { store.set(scrollKey, String(window.scrollY)); });

    document.querySelectorAll('[data-ui-tabs]').forEach(function (tabset) {
      var key = 'tab:' + scope + ':' + tabset.dataset.uiTabs;
      tabset.addEventListener('click', function (e) {
        var b = e.target.closest('[data-tab-target]');
        if (b) store.set(key, b.dataset.tabTarget);
      });
      if (restoring) {
        var v = store.get(key);
        var b = v && tabset.querySelector('[data-tab-target="' + String(v).replace(/"/g, '') + '"]');
        if (b) b.click();
      }
    });

    function restoreScroll() {
      if (!restoring) return;
      var y = parseInt(store.get(scrollKey) || '', 10);
      if (y > 0) { window.scrollTo(0, y); requestAnimationFrame(function () { window.scrollTo(0, y); }); }
    }
    restoreScroll();
    window.addEventListener('load', restoreScroll);
  }

  /* ---------- 3. Popups (Figma style) ----------
     ECMCI.notice({eyebrow,title,message,tone})       result popup with an Okay button
     ECMCI.confirm({eyebrow,title,message,confirm,cancel,tone}) -> Promise<boolean>
     ECMCI.prompt({eyebrow,title,label,minLength,confirm,tone}) -> Promise<string|null>
     ECMCI.credential({eyebrow,title,name,password})  one-time temporary password popup
     ECMCI.toast(message, kind)                       replaces the old corner toast
     Flash banners rendered by the server are converted into popups automatically.
     Popups are queued so none is lost when several arrive together. */
  var queue = Promise.resolve();
  function enqueue(job) {
    var run = queue.then(job, job);
    queue = run.then(function () {}, function () {});
    return run;
  }
  function pageEyebrow() {
    var custom = document.body && document.body.dataset.noticeEyebrow;
    if (custom) return custom.toUpperCase();
    var h = document.querySelector('.page-heading h1, main h1, h1');
    var t = h ? h.textContent.trim() : '';
    return (t || 'ECMCI Inventory').toUpperCase();
  }
  function lines(message) {
    return [].concat(message == null ? [] : message).filter(Boolean).map(function (m) {
      return '<p class="notice-message">' + esc(m) + '</p>';
    }).join('');
  }
  function head(o) {
    return (o.eyebrow !== false ? '<div class="notice-eyebrow">' + esc(o.eyebrow || pageEyebrow()) + '</div>' : '') +
      '<h2 class="notice-title">' + esc(o.title || '') + '</h2>';
  }
  function makeDialog(cls, inner, locked) {
    var d = el('dialog', 'notice-dialog ' + cls);
    d.innerHTML = (locked ? '' : '<button type="button" class="notice-x" aria-label="Close">×</button>') + inner;
    d.setAttribute('aria-label', d.querySelector('.notice-title')?.textContent || 'System notification');
    document.body.appendChild(d);
    if (locked) {
      d.addEventListener('cancel', function (e) { e.preventDefault(); });      /* Esc cannot dismiss */
    } else {
      d.querySelector('.notice-x').addEventListener('click', function () { d.close(); });
      d.addEventListener('click', function (e) { if (e.target === d) d.close(); });
    }
    d.addEventListener('close', function () { d.remove(); });
    if (typeof d.showModal === 'function') d.showModal(); else d.setAttribute('open', '');
    return d;
  }

  function notice(o) {
    o = o || {};
    return enqueue(function () {
      return new Promise(function (resolve) {
        var d = makeDialog('tone-' + (o.tone || 'info'),
          head(o) + '<div class="notice-state-icon" aria-hidden="true">' + ({success:'✓',warning:'!',error:'×',info:'i'}[o.tone || 'info'] || 'i') + '</div>' + lines(o.message) + '<button type="button" class="btn-soft notice-ok">' + esc(o.button || 'Okay') + '</button>', o.locked === true);
        var timer;
        d.addEventListener('close', function () { clearTimeout(timer); resolve(); });
        d.querySelector('.notice-ok').addEventListener('click', function () { d.close(); });
        if (o.autoClose) timer = setTimeout(function () { if (d.open) d.close(); }, o.autoClose);
        d.querySelector('.notice-ok').focus();
      });
    });
  }

  function confirmPopup(o) {
    o = o || {};
    return enqueue(function () {
      return new Promise(function (resolve) {
        var ok = false, danger = o.tone === 'danger';
        var d = makeDialog('confirm-dialog tone-' + (o.tone || 'info'),
          head(o) + lines(o.message) +
          '<div class="notice-actions"><button type="button" class="btn-pill-secondary confirm-cancel">' + esc(o.cancel || 'Cancel') + '</button>' +
          '<button type="button" class="' + (danger ? 'btn-danger-solid' : 'btn-soft') + ' confirm-ok">' + esc(o.confirm || 'Confirm') + '</button></div>');
        d.querySelector('.confirm-cancel').addEventListener('click', function () { d.close(); });
        d.querySelector('.confirm-ok').addEventListener('click', function () { ok = true; d.close(); });
        d.addEventListener('close', function () { resolve(ok); });
        d.querySelector(danger ? '.confirm-cancel' : '.confirm-ok').focus();
      });
    });
  }

  /* Figma "Enter reason for rejection": reason box, Cancel, red confirm button */
  function ask(o) {
    o = o || {};
    return enqueue(function () {
      return new Promise(function (resolve) {
        var min = o.minLength || 0, result = null, danger = o.tone !== 'neutral';
        var d = makeDialog('prompt-dialog',
          head(o) +
          '<label class="prompt-label">' + esc(o.label || 'Reason') +
          '<textarea rows="3" maxlength="' + (o.maxLength || 1000) + '" placeholder="' + esc(o.placeholder || '') + '"></textarea></label>' +
          '<p class="notice-message tone-error prompt-error" hidden></p>' +
          '<div class="notice-actions"><button type="button" class="btn-pill-secondary prompt-cancel">Cancel</button>' +
          '<button type="button" class="' + (danger ? 'btn-danger-solid' : 'btn-soft') + ' prompt-ok">' + esc(o.confirm || 'Confirm') + '</button></div>' +
          (o.footnote ? '<p class="notice-foot">' + esc(o.footnote) + '</p>' : ''));
        var ta = d.querySelector('textarea'), err = d.querySelector('.prompt-error');
        d.querySelector('.prompt-cancel').addEventListener('click', function () { d.close(); });
        d.querySelector('.prompt-ok').addEventListener('click', function () {
          var v = ta.value.trim();
          if (v.length < min) {
            err.textContent = 'Please enter at least ' + min + ' characters.';
            err.hidden = false; ta.focus(); return;
          }
          result = v; d.close();
        });
        d.addEventListener('close', function () { resolve(result); });
        ta.focus();
      });
    });
  }

  /* Copy that also works on plain http:// pages. The Clipboard API only exists on HTTPS / localhost,
     so fall back to a hidden textarea INSIDE the open dialog (everything outside a modal dialog is inert). */
  function copyText(text, host) {
    return new Promise(function (resolve) {
      function legacy() {
        var ta = document.createElement('textarea');
        ta.value = text; ta.setAttribute('readonly', '');
        ta.style.cssText = 'position:absolute;left:-9999px;top:0;opacity:0';
        host.appendChild(ta); ta.focus(); ta.select(); ta.setSelectionRange(0, text.length);
        var ok = false;
        try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
        ta.remove(); resolve(ok);
      }
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(function () { resolve(true); }, legacy);
      else legacy();
    });
  }

  /* One-time temporary password. Cannot be dismissed by Esc or by clicking outside, and needs
     three deliberate steps to close: copy/write it down -> tick the box -> confirm "Are you sure?" */
  function credential(o) {
    o = o || {};
    return enqueue(function () {
      return new Promise(function (resolve) {
        var pwd = o.password || '', eyebrow = esc(o.eyebrow || pageEyebrow());
        var d = makeDialog('credential-dialog tone-success',
          '<div class="credential-step" data-step="1">' + head(o) +
            lines(o.message || ('Share this temporary password with ' + (o.name || 'the account holder') + ' through an approved secure channel. ' +
              'It is shown only once and cannot be viewed again after you close this window.')) +
            (o.email ? '<p class="credential-meta">' + esc(o.name || '') + ' · ' + esc(o.email) + '</p>' : '') +
            '<div class="credential-box"><code>' + esc(pwd) + '</code>' +
            '<button type="button" class="btn-pill-secondary credential-copy">Copy</button></div>' +
            '<p class="credential-status" role="status" aria-live="polite"></p>' +
            '<label class="credential-check"><input type="checkbox"><span>I have copied or written down this password.</span></label>' +
            '<p class="credential-hint">The account holder must choose a new password the first time they sign in.</p>' +
            '<button type="button" class="btn-soft credential-next" disabled>I have saved the password</button></div>' +
          '<div class="credential-step" data-step="2" hidden>' +
            '<div class="notice-eyebrow">' + eyebrow + '</div><h2 class="notice-title">Are you sure?</h2>' +
            '<p class="notice-message">This password will not be shown again. If it is lost, a Super User will need to reset the account again.</p>' +
            '<div class="notice-actions"><button type="button" class="btn-pill-secondary credential-back">Go back</button>' +
            '<button type="button" class="btn-soft credential-done">Yes, I saved it</button></div></div>', true);

        var step1 = d.querySelector('[data-step="1"]'), step2 = d.querySelector('[data-step="2"]');
        var copy = d.querySelector('.credential-copy'), status = d.querySelector('.credential-status');
        var check = d.querySelector('.credential-check input'), next = d.querySelector('.credential-next');
        var code = d.querySelector('code');

        function selectCode() {
          var r = document.createRange(); r.selectNodeContents(code);
          var sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
        }
        function sync() { next.disabled = !check.checked; }

        copy.addEventListener('click', function () {
          copy.disabled = true;
          copyText(pwd, d).then(function (ok) {
            copy.disabled = false;
            if (ok) {
              copy.textContent = 'Copied ✓'; copy.classList.add('is-done');
              status.className = 'credential-status is-ok'; status.textContent = 'Copied to the clipboard.';
              check.checked = true; sync();
              setTimeout(function () { copy.textContent = 'Copy'; copy.classList.remove('is-done'); }, 2500);
            } else {
              selectCode();
              status.className = 'credential-status is-error';
              status.textContent = 'This browser blocked automatic copying. The password is selected: press Ctrl+C (Cmd+C on Mac) to copy it, or write it down.';
            }
            copy.focus();
          });
        });
        check.addEventListener('change', sync);
        next.addEventListener('click', function () { if (next.disabled) return; step1.hidden = true; step2.hidden = false; d.querySelector('.credential-back').focus(); });
        d.querySelector('.credential-back').addEventListener('click', function () { step2.hidden = true; step1.hidden = false; check.focus(); });
        d.querySelector('.credential-done').addEventListener('click', function () { d.close(); });
        d.addEventListener('close', function () { resolve(); });
        copy.focus();
      });
    });
  }

  /* Wording: approvals are "declined", not "rejected". Used for text that still comes from the server.
     Only applied to request / approval wording, never to delivery inspection ("rejected quantity"). */
  function declineWording(text, context) {
    var t = String(text == null ? '' : text), ctx = (context == null ? '' : String(context)) + ' ' + t;
    if (!/(request|disposal|adjustment|requisition|correction|\b(REQ|ADJ|DIS|DSP|PR)-\d)/i.test(ctx)) return t;
    if (/(deliver|receiv|inspect|accepted)/i.test(ctx)) return t;
    return t.replace(/\brejectd\b/gi, function (m) { return m[0] === 'R' ? 'Declined' : 'declined'; })
            .replace(/\breject(ed|ion)\b/gi, function (m, s2) { return (m[0] === 'R' ? 'Declin' : 'declin') + (s2.toLowerCase() === 'ed' ? 'ed' : 'e'); })
            .replace(/\brejects?\b/gi, function (m) { return (m[0] === 'R' ? 'Decline' : 'decline') + (/s$/i.test(m) ? 's' : ''); });
  }

  /* Titles that read like the Figma popups ("Request Rejected", "Request Approved" ...) */
  function titleFor(tone, text, count) {
    if (/^\/login/.test(location.pathname) && tone === 'error') return /too many/i.test(text) ? 'Too many attempts' : 'Sign-in failed';
    if (count > 1) return tone === 'error' ? 'Please check the following' : 'Please review';
    if (tone === 'success') {
      if (/(reject|declin)/i.test(text)) return 'Request Declined';
      if (/approv/i.test(text)) return 'Request Approved';
      if (/(submitted|requested|recorded|\bsent to\b)/i.test(text)) return 'Request Submitted';
      return 'Success';
    }
    if (tone === 'error') return /too many/i.test(text) ? 'Too many attempts' : 'Action not completed';
    if (tone === 'warning') return 'Reminder';
    return 'Notice';
  }
  function toneOf(node) {
    var c = node.className || '';
    return /\b(error|danger)\b/.test(c) ? 'error' : /\bwarning\b/.test(c) ? 'warning' : /\bsuccess\b/.test(c) ? 'success' : 'info';
  }

  var lastToast = { key: '', at: 0 };
  function toastPopup(message, kind) {
    var tone = kind === 'error' ? 'error' : kind === 'warning' ? 'warning' : kind === 'success' ? 'success' : 'info';
    var key = tone + '|' + message, now = Date.now();
    if (lastToast.key === key && now - lastToast.at < 1500) return Promise.resolve();   /* de-duplicate */
    lastToast = { key: key, at: now };
    message = declineWording(message);
    return notice({ title: titleFor(tone, String(message), 1), message: String(message), tone: tone,
                    autoClose: tone === 'info' ? 3500 : 0 });
  }

  /* Server banners (.flash) -> popups. Nodes stay in the DOM (hidden by CSS) so other scripts can still read them. */
  function convertFlashes(root) {
    var groups = {}, order = [];
    Array.prototype.slice.call((root || document).querySelectorAll('.flash:not([data-popup-done])')).forEach(function (n) {
      if (n.classList.contains('one-time-credential')) return;
      var text = (n.textContent || '').replace(/\s+/g, ' ').trim();
      if (!text) return;
      var tone = toneOf(n);
      if(tone==='info'){n.setAttribute('data-popup-done','info');return;}
      n.setAttribute('data-popup-done', '1'); n.setAttribute('aria-hidden', 'true');
      if (!groups[tone]) { groups[tone] = []; order.push(tone); }
      groups[tone].push(text);
    });
    return Promise.all(order.map(function (tone) {
      var msgs = groups[tone];
      msgs = msgs.map(declineWording);
      return notice({ title: titleFor(tone, msgs[0], msgs.length), message: msgs, tone: tone });
    }));
  }

  function initFlashPopups() {
    // After server-side validation failure, show a single notice first, then
    // return to the populated account form without stacking two initial modals.
    const accountDialog = document.querySelector('[data-reopen-account]');

    const requirement = document.querySelector('[data-password-requirement]');
    if (requirement) {
      notice({eyebrow:'ACCOUNT SECURITY', title:requirement.dataset.title,
        message:requirement.dataset.message, tone:'warning', locked:true,
        button:'Proceed to Password Update'}).then(function () {
          const field = document.querySelector('[data-current-password]');
          field?.focus();
          field?.scrollIntoView({block:'center', behavior:'auto'});
        });
    }
    convertFlashes(document).then(function () {
      if (accountDialog && !accountDialog.open && typeof accountDialog.showModal === 'function') accountDialog.showModal();
    });
    let validating=false;
    document.addEventListener('invalid', function(event){
      const field=event.target;
      if(!field.form || field.form.noValidate)return;
      event.preventDefault();if(validating)return;validating=true;
      const label=field.closest('label')?.textContent.trim().split('\n')[0] || field.name || 'Required field';
      notice({title:'Please check the form',message:label+': '+field.validationMessage,tone:'error'}).then(()=>{validating=false;field.focus();});
    },true);
    if (!('MutationObserver' in window)) return;
    new MutationObserver(function (muts) {
      var found = false;
      muts.forEach(function (m) {
        Array.prototype.forEach.call(m.addedNodes, function (n) {
          if (n.nodeType === 1 && (n.matches('.flash') || n.querySelector('.flash'))) found = true;
        });
      });
      if (found) convertFlashes(document);
    }).observe(document.body, { childList: true, subtree: true });
  }

  function initCredential() {
    var box = document.getElementById('credentialData');
    if (!box) return;
    var reset = box.dataset.kind === 'reset';
    credential({ eyebrow: pageEyebrow(), title: reset ? 'Password Reset' : 'Account Created',
                 name: box.dataset.name, email: box.dataset.email, password: box.dataset.password });
  }

  function initFileInputs() {
    document.querySelectorAll('[data-file-input]').forEach(function (input) {
      var label = input.closest('label'), out = label && label.querySelector('[data-file-name]');
      if (!out) return;
      input.addEventListener('change', function () {
        var f = input.files && input.files[0];
        out.textContent = f ? f.name : 'No file chosen';
        label.classList.toggle('has-file', !!f);
      });
    });
  }

  /* Time-of-day greeting from the device clock: morning 5:00-11:59, afternoon 12:00-17:59, otherwise evening.
     The dashboard paints it immediately with a tiny inline script; this keeps it right if the tab stays open. */
  function initGreeting() {
    var els = document.querySelectorAll('[data-greeting]');
    if (!els.length) return;
    function paint() {
      var h = new Date().getHours();
      var g = h < 5 ? 'Good evening' : h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
      els.forEach(function (e) { e.textContent = g; });
    }
    paint();
    document.addEventListener('visibilitychange', function () { if (!document.hidden) paint(); });
    setInterval(paint, 5 * 60 * 1000);
  }

  function initForgotPassword() {
    document.querySelectorAll('[data-forgot-password]').forEach(function (b) {
      b.addEventListener('click', function () {
        notice({ eyebrow: 'SECURE ACCESS', title: 'Forgot your password?', tone: 'info',
          message: ['Only a Super User can reset a password.',
                    'Please contact your Super User and ask them to reset your account. They will give you a temporary password, and you will be asked to choose a new one when you sign in.'] });
      });
    });
  }

  /* ---------- 4. Dates ---------- */
  function formatDates() {
    document.querySelectorAll('time[datetime]').forEach(function (t) {
      var d = new Date(t.getAttribute('datetime').replace(' ', 'T'));
      if (!isNaN(d)) t.textContent = d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    });
  }

  /* ---------- boot ---------- */
  function boot() {
    document.querySelectorAll('[data-paginate]').forEach(initPager);
    initPersistence();
    formatDates();
    initForgotPassword();
    initFileInputs();
    initGreeting();
    window.addEventListener('storage', function (e) {
      if (e.key === 'inharitense-theme') document.body.classList.toggle('dark', e.newValue === 'dark');
    });
    initCredential();
    initFlashPopups();
    /* the old corner toast now opens a popup; app.js defines window.toast, so replace it after it has loaded */
    window.toast = toastPopup;
  }

  window.ECMCI = window.ECMCI || {};
  window.ECMCI.state = store;
  window.ECMCI.scope = scope;
  window.ECMCI.restoring = restoring;
  window.ECMCI.pagers = pagers;
  window.ECMCI.decline = declineWording;
  window.ECMCI.notice = notice;
  window.ECMCI.confirm = confirmPopup;
  window.ECMCI.prompt = ask;
  window.ECMCI.credential = credential;
  window.ECMCI.toast = toastPopup;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
