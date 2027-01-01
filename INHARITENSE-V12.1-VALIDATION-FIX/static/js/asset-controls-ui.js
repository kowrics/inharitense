/* ==========================================================================
   Stock Corrections / Asset Disposal page behaviour (frontend only)
   - Disposal review panel (click a queue row -> details + Approve/Decline)
   - New Disposal Request form (item details card, 0/100 counter, validation popup)
   - Decline asks for a reason in a popup
   - Server banners become popups (handled globally in records-ui.js)
   Persistence: the selected queue row is remembered across reloads
   (and deep links like #disposal-12 from notifications still work).
   ========================================================================== */
(function () {
  'use strict';
  var E = window.ECMCI || {};
  var store = E.state || { get: function () { return null; }, set: function () {}, del: function () {} };
  var scope = E.scope || location.pathname;

  function $(s, r) { return (r || document).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function setText(root, name, value) {
    var n = $('[data-r="' + name + '"]', root);
    if (n) n.textContent = value == null || value === '' ? '—' : value;
  }

  /* ---------- 1. Disposal review panel ---------- */
  function initReview() {
    var panel = $('#disposalReview');
    if (!panel) return;
    var rows = $$('[data-disposal-row]');
    var empty = $('[data-review-empty]', panel);
    var form = $('[data-decision-form]', panel);
    var selectedKey = 'disposal-selected:' + scope;
    if (!rows.length) return;

    function formatDate(v) {
      var d = new Date(String(v || '').replace(' ', 'T'));
      return isNaN(d) ? (v || '') : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
    }

    function select(row, opts) {
      opts = opts || {};
      rows.forEach(function (r) { r.classList.toggle('is-selected', r === row); r.setAttribute('aria-selected', String(r === row)); });
      var d = row.dataset;
      var source = document.getElementById('disposalSource');
      if(source){var locs=JSON.parse(d.locations||'[]');source.replaceChildren(new Option('Choose source for approval',''));locs.forEach(function(l){source.add(new Option(l.location+' ('+l.quantity+')',l.location));});if(locs.length===1)source.value=locs[0].location;}

      var pill = $('[data-r="status"]', panel);
      pill.className = 'status-pill ' + d.tone;
      pill.textContent = d.label;
      setText(panel, 'item', d.item);
      setText(panel, 'itemno', d.itemNo + ' · ' + d.item);
      setText(panel, 'ref', d.ref);
      setText(panel, 'category', d.category);
      setText(panel, 'current', d.current);
      setText(panel, 'qty', d.qty);
      setText(panel, 'unit', d.unit);
      setText(panel, 'by', d.by);
      setText(panel, 'date', formatDate(d.date));
      setText(panel, 'reason', d.reason);

      var decided = $('[data-r-decided]', panel);
      if (d.tone === 'pending') decided.hidden = true;
      else {
        decided.hidden = false;
        setText(panel, 'decided', d.decidedBy ? d.decidedBy + (d.note ? ' — ' + d.note : '') : (d.note || '—'));
      }
      var actions = $('[data-review-actions]', panel);
      if (actions) actions.hidden = d.tone !== 'pending';

      form.action = d.decisionUrl;
      form.elements.decision_note.value = '';
      empty.hidden = true;
      form.hidden = false;

      store.set(selectedKey, d.did);
      if (opts.reveal !== false) {
        var box = row.closest('[data-paginate]');
        if (box && box.__pager) box.__pager.reveal(row);
      }
    }

    rows.forEach(function (row) {
      row.addEventListener('click', function () { select(row); });
      row.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(row); }
      });
    });

    /* Which row to show first:
       deep link (#disposal-12, jumps to that page) > remembered row on this page > first pending on this page */
    var visible = rows.filter(function (r) { return !r.hidden; });
    var hashMatch = /^#disposal-([0-9a-f-]+)$/.exec(location.hash);
    var initial = null, reveal = false;
    if (hashMatch) {
      initial = rows.filter(function (r) { return r.dataset.did === hashMatch[1]; })[0];
      reveal = !!initial;
    }
    if (!initial && E.restoring) {
      var saved = store.get(selectedKey);
      initial = visible.filter(function (r) { return r.dataset.did === saved; })[0];
    }
    if (!initial) initial = visible.filter(function (r) { return r.dataset.tone === 'pending'; })[0] || visible[0] || rows[0];
    if (initial) select(initial, { reveal: reveal });
  }

  /* ---------- 2. Request form ---------- */
  function initRequestForm() {
    var form = $('#disposalForm');
    if (!form) return;
    var item = $('#disposalItem'), qty = $('#disposalQty'), reason = $('#disposalReason'), count = $('#reasonCount');
    var card = $('#itemDetails');

    function paintItem() {
      var opt = item.options[item.selectedIndex];
      var has = opt && opt.value;
      var d = has ? opt.dataset : {};
      $('[data-i="name"]', card).textContent = has ? d.name : 'SELECT ITEM';
      $('[data-i="category"]', card).textContent = has ? (d.category || '—') : 'CATEGORY';
      $('[data-i="ref"]', card).textContent = has ? d.itemNo : 'REFERENCE';
      $('[data-i="qty"]', card).textContent = has ? d.qty : '0';
      qty.max = has ? d.qty : '';
      card.classList.toggle('is-filled', !!has);
    }
    function paintCount() { count.textContent = String(reason.value.length); }

    item.addEventListener('change', paintItem);
    reason.addEventListener('input', paintCount);
    form.addEventListener('reset', function () { setTimeout(function () { paintItem(); paintCount(); }, 0); });
    $('[data-reset-form]', form).addEventListener('click', function () { form.reset(); });
    paintItem(); paintCount();

    form.addEventListener('submit', function (e) {
      var missing = !item.value || !qty.value || !reason.value.trim();
      if (missing) {
        e.preventDefault();
        E.notice({ eyebrow: form.dataset.noticeEyebrow, title: form.dataset.noticeTitle, message: 'Please fill all required fields!', tone: 'error' });
        return;
      }
      var max = parseInt(qty.max, 10), val = parseInt(qty.value, 10);
      if (!(val > 0) || (max > -1 && val > max)) {
        e.preventDefault();
        E.notice({ eyebrow: form.dataset.noticeEyebrow, title: form.dataset.noticeTitle, message: 'Quantity must be between 1 and the available stock (' + (isNaN(max) ? '—' : max) + ').', tone: 'error' });
        return;
      }
      if (reason.value.trim().length < 5) {
        e.preventDefault();
        E.notice({ eyebrow: form.dataset.noticeEyebrow, title: form.dataset.noticeTitle, message: 'Please explain the reason in at least 5 characters.', tone: 'error' });
      }
    });
  }

  /* Stock-correction dialog: same "fill all required fields" popup */
  function initCorrectionForm() {
    $$('dialog form[data-notice-title]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        var bad = $$('[required]', form).some(function (f) { return !String(f.value).trim(); });
        if (bad) {
          e.preventDefault();
          E.notice({ eyebrow: form.dataset.noticeEyebrow, title: form.dataset.noticeTitle, message: 'Please fill all required fields!', tone: 'error' });
        }
      });
    });
  }

  /* ---------- 3. Approve / Decline (rows and review panel) ---------- */
  function initDecisions() {
    $$('form[data-decision-form]').forEach(function (form) {
      form.addEventListener('submit', function (e) {
        var btn = e.submitter;
        if (!btn || btn.value !== 'reject') return;
        var note = form.elements.decision_note;
        if (note && note.value.trim().length >= 5) return;      /* reason already collected */
        e.preventDefault();
        var eyebrow = form.dataset.noticeEyebrow || 'Asset Disposal';
        E.prompt({ eyebrow: eyebrow, title: 'Enter reason for declining', label: 'Reason', minLength: 5,
                   confirm: 'Confirm Decline', footnote: 'The requester will be able to see this reason.' })
          .then(function (text) {
            if (!text) return;
            note.value = text;
            if (form.requestSubmit) form.requestSubmit(btn); else { btn.click(); }
          });
      });
    });
  }

  function boot() {
    initReview();
    initRequestForm();
    initCorrectionForm();
    initDecisions();
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
