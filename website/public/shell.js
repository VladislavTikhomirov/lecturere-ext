/* ===================================================================
   Shared shell renderer.
   Every signed-in page calls Shell.mount({ activeView, ...opts }).
   The markup is identical across subjects/graph/account/admin — there
   is exactly one definition, here.
   =================================================================== */

(function () {
  'use strict';

  const VIEWS = [
    { id: 'chat',    label: 'Chat',    href: '/subjects', icon: 'chat' },
    { id: 'graph',   label: 'Graph',   href: '/graph',    icon: 'graph' },
    { id: 'account', label: 'Account', href: '/account',  icon: 'user' },
  ];

  // Inline icons — small set, all stroke currentColor.
  const ICONS = {
    chat:  '<path d="M2.5 4.5h11v7h-5.5l-3 2.5v-2.5h-2.5z"/>',
    graph: '<circle cx="4" cy="4" r="1.6"/><circle cx="12" cy="6" r="1.6"/><circle cx="6" cy="12" r="1.6"/><path d="M4.6 5.2l6 .4M5 11l1-5"/>',
    user:  '<circle cx="8" cy="6" r="2.6"/><path d="M3 14c.8-2.5 2.8-3.8 5-3.8s4.2 1.3 5 3.8"/>',
    plus:  '<path d="M8 3v10M3 8h10"/>',
    menu:  '<path d="M3 5h10M3 8h10M3 11h10"/>',
    dots:  '<circle cx="4" cy="8" r="1"/><circle cx="8" cy="8" r="1"/><circle cx="12" cy="8" r="1"/>',
    trash: '<path d="M3 4h10M6 4V3a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1v1M5 4v9a1 1 0 0 0 1 1h4a1 1 0 0 0 1-1V4"/>',
    edit:  '<path d="M3 13l1-4 7-7 3 3-7 7-4 1zM10 3l3 3"/>',
  };

  function icon(name, cls) {
    return '<svg class="icon ' + (cls || '') + '" viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round">' + (ICONS[name] || '') + '</svg>';
  }

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function initials(name) {
    const parts = String(name || '').trim().split(/\s+/);
    if (!parts.length || !parts[0]) return '–';
    const first = parts[0].charAt(0);
    const last = parts.length > 1 ? parts[parts.length - 1].charAt(0) : '';
    return (first + last).toUpperCase();
  }

  // Mode is set client-side so the chip never lies: it pulls from
  // <meta name="lecturer-mode" content="local|cloud:model">. The server
  // injects that into the page; until it does, we show a neutral state.
  function readMode() {
    const meta = document.querySelector('meta[name="lecturer-mode"]');
    const raw = (meta && meta.getAttribute('content') || 'local').toLowerCase();
    const [mode, model] = raw.split(':');
    const isCloud = mode === 'cloud';
    return {
      mode: isCloud ? 'Cloud' : 'Local',
      model: model || (isCloud ? 'sonnet' : 'gemma3:12b'),
      isCloud,
    };
  }

  function railView(view, activeView) {
    const isActive = view.id === activeView;
    return (
      '<a class="rail-view" href="' + view.href + '"' +
      (isActive ? ' aria-current="page"' : '') + '>' +
      icon(view.icon) + '<span>' + view.label + '</span></a>'
    );
  }

  function topbarHtml(opts) {
    const mode = readMode();
    return (
      '<header class="shell-topbar">' +
        '<div class="topbar-left" style="display:inline-flex;align-items:center;gap:12px">' +
          '<button class="btn btn-icon btn-ghost topbar-menu" aria-label="Open menu" id="shell-menu-btn">' + icon('menu') + '</button>' +
          '<a href="/" class="wordmark">Lecturer<span class="ai">AI</span></a>' +
        '</div>' +
        '<div class="topbar-right">' +
          '<span class="mode-chip ' + (mode.isCloud ? 'is-cloud' : '') + '" title="Set in Account">' +
            '<span class="dot"></span>' +
            escapeHtml(mode.mode) + ' · ' + escapeHtml(mode.model) +
          '</span>' +
          '<a href="/account" class="account-btn" id="shell-account-btn" title="Account">' +
            escapeHtml(initials(opts.userName)) +
          '</a>' +
        '</div>' +
      '</header>'
    );
  }

  function railHtml(opts) {
    const activeView = opts.activeView || 'chat';
    const showSubjects = opts.showSubjects !== false;
    return (
      '<aside class="shell-rail" id="shell-rail">' +
        '<div class="rail-section-label">Views</div>' +
        '<nav class="rail-views">' +
          VIEWS.map(v => railView(v, activeView)).join('') +
        '</nav>' +
        (showSubjects
          ? '<div class="rail-section-label">Subjects</div>' +
            '<div class="rail-subjects" id="rail-subjects">' +
              '<div class="empty" style="margin:8px 8px 0;padding:14px;font-size:13px">' +
                '<div class="empty-title" style="font-size:14px">No subjects yet</div>' +
                '<p class="empty-body" style="font-size:13px">Think of a subject like a folder for one course.</p>' +
              '</div>' +
            '</div>' +
            '<button class="rail-new" id="rail-new-subject">' + icon('plus') + 'New subject</button>'
          : '') +
      '</aside>'
    );
  }

  function mount(opts) {
    opts = opts || {};
    const target = document.getElementById('shell-root');
    if (!target) {
      console.error('Shell.mount: no #shell-root element');
      return;
    }
    target.innerHTML = topbarHtml(opts) + railHtml(opts) +
      '<main class="shell-main" id="shell-main">' + (opts.mainSlotHtml || '') + '</main>';

    // Menu (mobile)
    const menuBtn = document.getElementById('shell-menu-btn');
    const rail = document.getElementById('shell-rail');
    if (menuBtn && rail) {
      menuBtn.addEventListener('click', () => rail.classList.toggle('is-open'));
    }

    // Surface a hook so pages can render subject lists, listen for the
    // "new subject" action, etc.
    if (typeof opts.onMounted === 'function') opts.onMounted({ rail, main: target.querySelector('#shell-main') });
  }

  // Render a subject row in the rail.
  function renderSubjectRow(subject, activeId) {
    const id = String(subject.id);
    const isActive = String(activeId) === id;
    return (
      '<button class="rail-subject ' + (isActive ? 'is-active' : '') + '" data-subject-id="' + escapeHtml(id) + '">' +
        '<span class="name">' + escapeHtml(subject.name) + '</span>' +
        '<span class="actions">' +
          '<button data-action="rename" aria-label="Rename">' + icon('edit') + '</button>' +
          '<button data-action="delete" aria-label="Delete">' + icon('trash') + '</button>' +
        '</span>' +
      '</button>'
    );
  }

  function renderSubjects(list, activeId) {
    const host = document.getElementById('rail-subjects');
    if (!host) return;
    if (!list || !list.length) {
      host.innerHTML =
        '<div class="empty" style="margin:8px 8px 0;padding:14px;font-size:13px">' +
          '<div class="empty-title" style="font-size:14px">No subjects yet</div>' +
          '<p class="empty-body" style="font-size:13px">Create your first subject — think of it like a folder for one course.</p>' +
        '</div>';
      return;
    }
    host.innerHTML = list.map(s => renderSubjectRow(s, activeId)).join('');
  }

  // Simple confirm modal — used by subject/conversation deletes.
  // Returns a promise resolving to true (confirmed) or false (cancelled).
  function confirmDestructive(opts) {
    return new Promise((resolve) => {
      const node = document.createElement('div');
      node.className = 'modal-backdrop';
      node.innerHTML =
        '<div class="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title">' +
          '<h2 id="confirm-title">' + escapeHtml(opts.title || 'Are you sure?') + '</h2>' +
          '<p>' + escapeHtml(opts.body || 'This action cannot be undone.') + '</p>' +
          '<div class="form-actions">' +
            '<button class="btn btn-ghost" data-act="cancel">' + escapeHtml(opts.cancelLabel || 'Cancel') + '</button>' +
            '<button class="btn btn-danger" data-act="ok">' + escapeHtml(opts.confirmLabel || 'Delete') + '</button>' +
          '</div>' +
        '</div>';
      document.body.appendChild(node);
      requestAnimationFrame(() => node.classList.add('is-open'));

      function close(result) {
        node.classList.remove('is-open');
        setTimeout(() => node.remove(), 240);
        document.removeEventListener('keydown', onKey);
        resolve(result);
      }
      function onKey(e) {
        if (e.key === 'Escape') close(false);
        if (e.key === 'Enter') close(true);
      }
      node.addEventListener('click', (e) => {
        const btn = e.target.closest('[data-act]');
        if (btn) return close(btn.dataset.act === 'ok');
        if (e.target === node) close(false);
      });
      document.addEventListener('keydown', onKey);
      const okBtn = node.querySelector('[data-act="ok"]');
      if (okBtn) okBtn.focus();
    });
  }

  function toast(msg, opts) {
    opts = opts || {};
    const el = document.createElement('div');
    el.className = 'toast' + (opts.kind === 'error' ? ' is-error' : '');
    el.textContent = msg;
    document.body.appendChild(el);
    requestAnimationFrame(() => el.classList.add('is-open'));
    setTimeout(() => {
      el.classList.remove('is-open');
      setTimeout(() => el.remove(), 240);
    }, opts.duration || 2400);
  }

  window.Shell = {
    mount,
    renderSubjects,
    icon,
    confirmDestructive,
    toast,
  };
})();
