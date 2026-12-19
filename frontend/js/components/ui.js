// Reusable DOM helpers and UI components (no framework).
import { t, statusLabel, formatDateTime } from '../i18n.js';

export function esc(value) {
  return String(value ?? '').replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
}

export function htmlToEl(html) {
  const template = document.createElement('template');
  template.innerHTML = String(html).trim();
  return template.content.firstElementChild;
}

export function mount(container, html) {
  container.innerHTML = html;
  return container;
}

// ---------------------------------------------------------------- icons (inline SVG, stroke = currentColor)
const ICONS = {
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V21h14V9.5"/><path d="M9.5 21v-6h5v6"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
  file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h5"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/>',
  users: '<circle cx="9" cy="8" r="4"/><path d="M2 21a7 7 0 0 1 14 0"/><path d="M16 4.5a4 4 0 0 1 0 7"/><path d="M19 15a6 6 0 0 1 3 5"/>',
  logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="m16 17 5-5-5-5"/><path d="M21 12H9"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18"/><path d="M12 3a14 14 0 0 0 0 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>',
  trash: '<path d="M3 6h18"/><path d="M8 6V4h8v2"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6M14 11v6"/>',
  download: '<path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M4 21h16"/>',
  upload: '<path d="M12 21V9"/><path d="m7 14 5-5 5 5"/><path d="M4 3h16"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
  checkCircle: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  alertCircle: '<circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16.5v.5"/>',
  alertTriangle: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17v.5"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.5"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>',
  mapPin: '<path d="M20 10c0 6-8 12-8 12s-8-6-8-12a8 8 0 0 1 16 0z"/><circle cx="12" cy="10" r="3"/>',
  phone: '<path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z"/>',
  mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m2 7 10 6 10-6"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
  chevronLeft: '<path d="m15 18-6-6 6-6"/>',
  chevronRight: '<path d="m9 18 6-6-6-6"/>',
  chevronDown: '<path d="m6 9 6 6 6-6"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.9l.1.1a2 2 0 0 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.9-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 0 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.9.3l-.1.1a2 2 0 0 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.9 1.7 1.7 0 0 0-1.5-1H3a2 2 0 0 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.9l-.1-.1a2 2 0 0 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.9.3h.1a1.7 1.7 0 0 0 1-1.5V3a2 2 0 0 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.9-.3l.1-.1a2 2 0 0 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.9v.1a1.7 1.7 0 0 0 1.5 1H21a2 2 0 0 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
  layers: '<path d="m12 2 9 5-9 5-9-5 9-5z"/><path d="m3 12 9 5 9-5"/><path d="m3 17 9 5 9-5"/>',
  clipboard: '<rect x="5" y="4" width="14" height="18" rx="2"/><path d="M9 4V2h6v2"/><path d="M9 10h6M9 14h6M9 18h4"/>',
  chart: '<path d="M3 3v18h18"/><path d="M7 16v-5M12 16V8M17 16v-8"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><path d="m9 12 2 2 4-4"/>',
  building: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M9 7h1M14 7h1M9 11h1M14 11h1M9 15h1M14 15h1M10 21v-3h4v3"/>',
  eye: '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  eyeOff: '<path d="m3 3 18 18"/><path d="M10.6 5.1A10.9 10.9 0 0 1 12 5c6 0 10 7 10 7a17 17 0 0 1-3.2 4.1M6.6 6.6A17 17 0 0 0 2 12s4 7 10 7a10 10 0 0 0 5.4-1.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  send: '<path d="m22 2-7 20-4-9-9-4z"/><path d="M22 2 11 13"/>',
  printer: '<path d="M6 9V2h12v7"/><rect x="6" y="14" width="12" height="8"/><path d="M6 18H4a2 2 0 0 1-2-2v-3a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v3a2 2 0 0 1-2 2h-2"/>',
  grip: '<circle cx="9" cy="6" r="1"/><circle cx="15" cy="6" r="1"/><circle cx="9" cy="12" r="1"/><circle cx="15" cy="12" r="1"/><circle cx="9" cy="18" r="1"/><circle cx="15" cy="18" r="1"/>',
  refresh: '<path d="M21 12a9 9 0 1 1-2.6-6.4"/><path d="M21 3v6h-6"/>',
  arrowLeft: '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
  arrowRight: '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
  external: '<path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  star: '<path d="m12 2 3.1 6.3 6.9 1-5 4.9 1.2 6.8-6.2-3.2L5.8 21 7 14.2 2 9.3l6.9-1z"/>',
  dashboard: '<rect x="3" y="3" width="7" height="9" rx="1"/><rect x="14" y="3" width="7" height="5" rx="1"/><rect x="14" y="12" width="7" height="9" rx="1"/><rect x="3" y="16" width="7" height="5" rx="1"/>',
  inbox: '<path d="M22 12h-6l-2 3h-4l-2-3H2"/><path d="M5.5 5.5 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.5-6.5A2 2 0 0 0 16.8 4H7.2a2 2 0 0 0-1.7 1.5z"/>',
  signature: '<path d="M3 17c3 0 4-9 7-9s2 7 5 7 3-4 6-4"/><path d="M3 21h18"/>',
  megaphone: '<path d="m3 11 18-7v16L3 13z"/><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6"/>',
  palette: '<circle cx="12" cy="12" r="9"/><circle cx="7.5" cy="11" r="1"/><circle cx="12" cy="7.5" r="1"/><circle cx="16.5" cy="11" r="1"/><circle cx="10" cy="16" r="1"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.5 12.5 8-8"/><path d="m16 7 3 3"/><path d="m18 5 2 2"/>',
};
export function icon(name, extraClass = '') {
  const body = ICONS[name] || ICONS.info;
  return `<svg class="${extraClass}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${body}</svg>`;
}

// ---------------------------------------------------------------- small components
export function statusBadge(status, { dot = true } = {}) {
  return `<span class="badge${dot ? ' badge-dot' : ''}" data-status="${esc(status)}">${esc(statusLabel(status))}</span>`;
}

export function paymentBadge(status) {
  const map = { COMPLETED: 'PAID', PAID: 'PAID', FAILED: 'PAYMENT_FAILED', INITIATED: 'INITIATED', PENDING: 'INITIATED', CANCELLED: 'CANCELLED', REFUNDED: 'CANCELLED' };
  return `<span class="badge badge-dot" data-status="${map[status] || 'DRAFT'}">${esc(t(`payment_status.${status === 'COMPLETED' ? 'PAID' : status}`))}</span>`;
}

export function stepper(steps, current, { dangerAt = [] } = {}) {
  return `<ol class="stepper" aria-label="${esc(t('track.timeline_title'))}">${steps.map((label, index) => {
    let state = 'todo';
    if (dangerAt.includes(index)) state = 'danger';
    else if (index < current) state = 'done';
    else if (index === current) state = 'current';
    const dot = state === 'done' ? icon('check') : (state === 'danger' ? icon('x') : String(index + 1));
    return `<li class="stepper-item" data-state="${state}"${state === 'current' ? ' aria-current="step"' : ''}><span class="stepper-dot">${dot}</span><span>${esc(label)}</span></li>`;
  }).join('')}</ol>`;
}

const TONES = { COMPLETED: 'success', APPROVED: 'success', READY_FOR_COLLECTION: 'success', REJECTED: 'danger', CANCELLED: 'danger', NEEDS_CORRECTION: 'warning' };
export function timeline(history, { emptyText = '' } = {}) {
  if (!history || !history.length) return `<p class="muted">${esc(emptyText || t('common.no_results'))}</p>`;
  return `<div class="timeline">${[...history].reverse().map((item, index) => `
    <div class="timeline-item" data-latest="${index === 0}" data-tone="${TONES[item.to_status] || ''}">
      <span class="timeline-dot" aria-hidden="true"></span>
      <div class="timeline-head">
        ${statusBadge(item.to_status)}
        ${item.from_status ? `<span class="subtle">${esc(statusLabel(item.from_status))} →</span>` : ''}
        <time class="timeline-time" datetime="${esc(item.changed_at || '')}">${esc(formatDateTime(item.changed_at))}</time>
      </div>
      ${item.remarks ? `<p class="timeline-body">${esc(item.remarks)}</p>` : ''}
    </div>`).join('')}</div>`;
}

export function emptyState({ iconName = 'inbox', title, text = '', action = null }) {
  const actionHtml = action ? `<a class="btn mt-2" href="${esc(action.href || '#')}"${action.href ? '' : ' role="button"'}>${esc(action.label)}</a>` : '';
  return `<div class="empty"><div class="empty-icon" aria-hidden="true">${icon(iconName)}</div><h3>${esc(title)}</h3>${text ? `<p>${esc(text)}</p>` : ''}${actionHtml}</div>`;
}

export function skeletonCards(count = 3) {
  return `<div class="grid grid-3">${Array.from({ length: count }, () => '<div class="skeleton skeleton-card"></div>').join('')}</div>`;
}
export function skeletonRows(count = 4) {
  return `<div class="stack-sm">${Array.from({ length: count }, () => '<div class="skeleton" style="height:46px"></div>').join('')}</div>`;
}

export function loadingBlock(label = '') {
  return `<div class="empty"><span class="spinner" aria-hidden="true"></span><p>${esc(label || t('common.loading'))}</p></div>`;
}

export function alertBox(message, { tone = 'info', iconName = '', dismissible = false, raw = false } = {}) {
  const iconMap = { info: 'info', warning: 'alertTriangle', danger: 'alertCircle', success: 'checkCircle' };
  const cls = tone === 'info' ? 'alert' : `alert alert-${tone}`;
  return `<div class="${cls}" role="${tone === 'danger' ? 'alert' : 'status'}">${icon(iconName || iconMap[tone] || 'info')}<div class="grow">${raw ? message : esc(message)}</div>${dismissible ? `<button type="button" class="btn-icon btn-sm" data-dismiss aria-label="${esc(t('common.close'))}">${icon('x')}</button>` : ''}</div>`;
}

// ---------------------------------------------------------------- toasts
export function toast(message, tone = 'info', { duration = 4500, action = null } = {}) {
  const root = document.getElementById('toast-root');
  if (!root) return;
  const node = document.createElement('div');
  node.className = 'toast';
  node.dataset.tone = tone;
  node.setAttribute('role', tone === 'danger' ? 'alert' : 'status');
  const iconName = tone === 'success' ? 'checkCircle' : (tone === 'danger' ? 'alertCircle' : 'info');
  node.innerHTML = `${icon(iconName)}<span class="grow">${esc(message)}</span>`;
  if (action) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = action.label;
    btn.addEventListener('click', () => { action.onClick(); node.remove(); });
    node.appendChild(btn);
  }
  root.appendChild(node);
  while (root.children.length > 4) root.firstElementChild.remove();
  const remove = () => { node.style.opacity = '0'; node.style.transform = 'translateY(6px)'; setTimeout(() => node.remove(), 180); };
  const timer = setTimeout(remove, duration);
  node.addEventListener('click', (event) => { if (event.target === node) { clearTimeout(timer); remove(); } });
  return node;
}

// ---------------------------------------------------------------- modal
let modalState = null;
export function closeModal(result = null) {
  if (!modalState) return;
  const { root, previousFocus, onClose } = modalState;
  modalState = null;
  document.removeEventListener('keydown', modalKeydown, true);
  root.remove();
  document.body.style.removeProperty('overflow');
  if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus();
  if (onClose) onClose(result);
}

function modalKeydown(event) {
  if (!modalState) return;
  if (event.key === 'Escape') { event.preventDefault(); closeModal(null); return; }
  if (event.key !== 'Tab') return;
  const focusables = modalState.root.querySelectorAll('a[href], button:not([disabled]), textarea, input, select, [tabindex]:not([tabindex="-1"])');
  if (!focusables.length) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
}

/**
 * Open a modal.
 * @returns {{root: HTMLElement, body: HTMLElement, close: Function}}
 */
export function openModal({ title, body, actions = [], size = '', onMount = null, dismissOnBackdrop = true, onClose = null }) {
  closeModal(null);
  const root = document.createElement('div');
  root.className = 'modal-root';
  root.setAttribute('role', 'dialog');
  root.setAttribute('aria-modal', 'true');
  const titleId = `modal-title-${Date.now()}`;
  root.innerHTML = `<div class="modal ${size === 'lg' ? 'modal-lg' : ''}" aria-labelledby="${titleId}">
    <div class="modal-head"><h2 id="${titleId}">${esc(title)}</h2><button type="button" class="btn-icon" data-modal-close aria-label="${esc(t('common.close'))}">${icon('x')}</button></div>
    <div class="modal-body"></div><div class="modal-foot"></div></div>`;
  const bodyEl = root.querySelector('.modal-body');
  if (typeof body === 'string') bodyEl.innerHTML = body;
  else if (body instanceof Node) bodyEl.appendChild(body);
  const foot = root.querySelector('.modal-foot');
  const modalEl = root.querySelector('.modal');
  const state = { root, body: bodyEl, previousFocus: document.activeElement, onClose };
  modalState = state;
  actions.forEach((action) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `btn ${action.variant ? `btn-${action.variant}` : ''}`;
    btn.textContent = action.label;
    if (action.id) btn.dataset.action = action.id;
    btn.addEventListener('click', async () => {
      if (action.onClick) {
        const result = await action.onClick({ root, body: bodyEl, close: (value) => closeModal(value), button: btn });
        if (result === false) return;
      }
      if (action.closeOnClick !== false) closeModal(action.value !== undefined ? action.value : true);
    });
    foot.appendChild(btn);
  });
  if (!actions.length) foot.remove();
  root.addEventListener('mousedown', (event) => { if (dismissOnBackdrop && event.target === root) closeModal(null); });
  root.querySelector('[data-modal-close]').addEventListener('click', () => closeModal(null));
  document.getElementById('modal-root').appendChild(root);
  document.body.style.overflow = 'hidden';
  document.addEventListener('keydown', modalKeydown, true);
  if (onMount) onMount({ root, body: bodyEl, modal: modalEl, close: closeModal });
  const focusTarget = modalEl.querySelector('[autofocus], input:not([type="hidden"]), select, textarea, button:not(.btn-icon)') || root.querySelector('[data-modal-close]');
  if (focusTarget) setTimeout(() => focusTarget.focus(), 30);
  return { root, body: bodyEl, close: closeModal };
}

/**
 * Confirmation / prompt dialog. Resolves with true (no input), the entered string (with input), or null when cancelled.
 */
export function confirmDialog({ title, message = '', confirmLabel, cancelLabel, danger = false, input = null }) {
  return new Promise((resolve) => {
    const body = document.createElement('div');
    body.className = 'stack';
    if (message) { const p = document.createElement('p'); p.textContent = message; body.appendChild(p); }
    let inputEl = null;
    if (input) {
      const field = document.createElement('div');
      field.className = 'field';
      const label = document.createElement('label');
      label.htmlFor = 'confirm-input';
      label.textContent = input.label;
      field.appendChild(label);
      inputEl = document.createElement(input.multiline ? 'textarea' : 'input');
      inputEl.className = input.multiline ? 'textarea' : 'input';
      inputEl.id = 'confirm-input';
      if (input.placeholder) inputEl.placeholder = input.placeholder;
      if (input.value) inputEl.value = input.value;
      if (input.maxLength) inputEl.maxLength = input.maxLength;
      field.appendChild(inputEl);
      const error = document.createElement('span');
      error.className = 'field-error';
      error.hidden = true;
      field.appendChild(error);
      body.appendChild(field);
    }
    const confirm = () => {
      if (inputEl && input && input.required && !inputEl.value.trim()) {
        const error = body.querySelector('.field-error');
        if (error) { error.textContent = input.requiredMessage || t('common.required'); error.hidden = false; }
        inputEl.setAttribute('aria-invalid', 'true');
        inputEl.focus();
        return;
      }
      closeModal(inputEl ? inputEl.value.trim() : true);
    };
    openModal({
      title, body,
      onClose: (result) => resolve(result === null || result === undefined ? null : result),
      actions: [
        { label: cancelLabel || t('common.cancel'), variant: 'secondary', onClick: () => closeModal(null) },
        { label: confirmLabel || t('common.confirm'), variant: danger ? 'danger' : '', onClick: confirm },
      ],
      onMount: () => {
        if (inputEl) {
          inputEl.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' && !input.multiline) { event.preventDefault(); confirm(); }
          });
          setTimeout(() => inputEl.focus(), 60);
        }
      },
    });
  });
}

// ---------------------------------------------------------------- pagination & data table
export function pagination({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(total, page * pageSize);
  const wrap = document.createElement('div');
  wrap.className = 'pagination';
  wrap.innerHTML = `<span>${esc(t('common.showing', { from, to, total }))}</span>
    <div class="row" style="gap:0.4rem">
      <button type="button" class="btn btn-secondary btn-sm" data-page="prev" ${page <= 1 ? 'disabled' : ''}>${icon('chevronLeft')}${esc(t('common.previous'))}</button>
      <span class="subtle">${esc(t('common.page', { page, pages }))}</span>
      <button type="button" class="btn btn-secondary btn-sm" data-page="next" ${page >= pages ? 'disabled' : ''}>${esc(t('common.next'))}${icon('chevronRight')}</button>
    </div>`;
  wrap.querySelector('[data-page="prev"]').addEventListener('click', () => onPage(Math.max(1, page - 1)));
  wrap.querySelector('[data-page="next"]').addEventListener('click', () => onPage(Math.min(pages, page + 1)));
  return wrap;
}

/**
 * Render a responsive data table: real table on wide screens, stacked cards on narrow screens.
 * columns: [{ key, label, sortable, className, render(row) }]
 */
export function dataTable({ columns, rows, emptyHtml = '', sortBy = '', sortDir = 'asc', onSort = null, rowKey = 'id' }) {
  const wrap = document.createElement('div');
  if (!rows.length) { wrap.innerHTML = emptyHtml || emptyState({ title: t('common.no_results') }); return wrap; }
  const head = columns.map((col) => {
    const sortable = col.sortable && onSort;
    const active = sortBy === col.key;
    const arrow = active ? (sortDir === 'asc' ? '↑' : '↓') : '↕';
    const label = sortable
      ? `<button type="button" data-sort="${esc(col.key)}" aria-label="${esc(col.label)}">${esc(col.label)} <span aria-hidden="true">${arrow}</span></button>`
      : esc(col.label);
    return `<th scope="col" class="${esc(col.className || '')}">${label}</th>`;
  }).join('');
  const body = rows.map((row) => `<tr data-id="${esc(row[rowKey])}">${columns.map((col) => `<td class="${esc(col.className || '')}">${col.render(row)}</td>`).join('')}</tr>`).join('');
  const cards = rows.map((row) => `<div class="mobile-card" data-id="${esc(row[rowKey])}">${columns.map((col) => `<div class="mc-row"><span>${esc(col.label)}</span><span>${col.render(row)}</span></div>`).join('')}</div>`).join('');
  wrap.innerHTML = `<div class="table-wrap table-only-wide"><table class="data-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div><div class="mobile-cards cards-only-narrow">${cards}</div>`;
  if (onSort) wrap.querySelectorAll('[data-sort]').forEach((btn) => btn.addEventListener('click', () => {
    const key = btn.dataset.sort;
    onSort(key, sortBy === key && sortDir === 'asc' ? 'desc' : 'asc');
  }));
  return wrap;
}

export function setButtonLoading(button, loading, label) {
  if (!button) return;
  if (loading) {
    button.dataset.originalHtml = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="spinner spinner-sm" aria-hidden="true"></span>${label ? `<span>${esc(label)}</span>` : ''}`;
  } else {
    button.disabled = false;
    if (button.dataset.originalHtml) button.innerHTML = button.dataset.originalHtml;
  }
}
