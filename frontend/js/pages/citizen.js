// Citizen pages: dashboard, my requests, new/edit request wizard, request detail and notifications.
import { t, getLang, localizedName, formatDate, formatDateTime, formatDigits, formatTime, money, errorMessage, greetingName, statusLabel, paymentStatusLabel, slaInfo, fromNepaliDigits } from '../i18n.js';
import { api, ApiError, apiDownload, newIdempotencyKey, postToGateway } from '../api.js';
import { icon, esc, statusBadge, stepper, timeline, emptyState, loadingBlock, alertBox, toast, confirmDialog, openModal, pagination, setButtonLoading, dataTable } from '../components/ui.js';
import { renderDynamicForm, formatFormData, fieldLabel, optionLabel } from '../components/forms.js';
import { mountDropzone } from '../components/dropzone.js';
import { svcName, slaChip, scanBadge, docListHtml, wireDocList, downloadDocument, downloadCertificate, paymentSummaryList, dueText, requestMetaRow } from '../components/request-parts.js';
import { currentPath, navigate } from '../router.js';

function requestCardHtml(req) {
  return `<a class="card card-pad stack-sm" href="/requests/${req.id}" data-link style="text-decoration:none;color:inherit">
    <div class="row-between"><div><div class="subtle text-xs">${esc(t('common.tracking_code'))}</div><div class="mono fw-600 text-sm">${esc(req.tracking_code)}</div></div>${statusBadge(req.status)}</div>
    <div class="fw-600">${esc(svcName(req))}</div>
    <div class="row-between"><span class="subtle text-xs">${esc(formatDate(req.created_at))}</span>${slaChip(req)}</div>
  </a>`;
}
void requestCardHtml;

function requestRowCells(req) {
  return [
    `<div class="fw-600">${esc(svcName(req))}</div><div class="mono text-xs subtle">${esc(req.tracking_code)}</div>`,
    statusBadge(req.status),
    `<span class="nowrap">${esc(formatDate(req.submitted_at || req.created_at))}</span>`,
    `<div class="row" style="gap:0.3rem"><span class="nowrap">${esc(dueText(req))}</span>${slaChip(req)}</div>`,
    `<a class="btn btn-secondary btn-sm" href="/requests/${req.id}" data-link>${icon('eye')}${esc(t('common.view'))}</a>`,
  ];
}

// ---------------------------------------------------------------- dashboard
export async function renderDashboard(container, ctx) {
  container.innerHTML = loadingBlock();
  let requests = [];
  let notifications = { items: [], unread: 0 };
  try {
    const [reqData, notifData] = await Promise.all([
      api('/requests/mine?page_size=100'),
      api('/notifications?page_size=5').catch(() => ({ items: [], unread: 0 })),
    ]);
    requests = reqData.items || [];
    notifications = notifData;
  } catch (error) {
    container.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) });
    return null;
  }
  const ACTIVE = ['SUBMITTED', 'PAYMENT_PENDING', 'PAID', 'UNDER_REVIEW', 'NEEDS_CORRECTION', 'PENDING_APPROVAL', 'APPROVED', 'READY_FOR_COLLECTION'];
  const ACTION = ['DRAFT', 'NEEDS_CORRECTION', 'PAYMENT_PENDING'];
  const stats = {
    total: requests.length,
    active: requests.filter((r) => ACTIVE.includes(r.status)).length,
    completed: requests.filter((r) => r.status === 'COMPLETED').length,
    action: requests.filter((r) => ACTION.includes(r.status)).length,
  };
  const recent = requests.slice(0, 5);
  const statCards = [
    ['stat_total', 'file', 'total', ''], ['stat_active', 'clock', 'active', 'warning'], ['stat_completed', 'checkCircle', 'completed', 'success'], ['stat_action', 'alertCircle', 'action', 'danger'],
  ].map(([key, ic, field, tone]) => `<div class="stat" data-tone="${tone}"><div class="stat-icon">${icon(ic)}</div><div><div class="stat-label">${esc(t(`citizen.${key}`))}</div><div class="stat-value">${esc(formatDigits(stats[field]))}</div></div></div>`).join('');
  const activeList = recent.length
    ? `<div class="cards-only-narrow mobile-cards">${recent.map(requestCardHtml).join('')}</div>
       <div class="table-only-wide table-wrap"><table class="data-table"><thead><tr><th>${esc(t('common.service'))}</th><th>${esc(t('common.status'))}</th><th>${esc(t('track.submitted'))}</th><th>${esc(t('common.due'))}</th><th></th></tr></thead><tbody>${recent.map((r) => `<tr>${requestRowCells(r).map((c) => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
    : emptyState({ iconName: 'file', title: t('citizen.no_requests_title'), text: t('citizen.no_requests_text'), action: { label: t('citizen.start_new'), href: '/requests/new' } });
  const notifPreview = (notifications.items || []).length
    ? `<div class="stack-sm">${notifications.items.map((n) => `<div class="row" style="gap:0.5rem;align-items:flex-start">${n.is_read ? icon('bell') : '<span class="badge" data-status="SUBMITTED">•</span>'}<div class="grow"><div class="text-sm">${esc(getLang() === 'ne' ? (n.message_ne || n.message_en) : (n.message_en || n.message_ne))}</div><div class="subtle text-xs">${esc(formatDateTime(n.created_at))}</div></div></div>`).join('')}</div><a class="btn btn-secondary btn-sm mt-2" href="/notifications" data-link>${esc(t('citizen.view_all'))}</a>`
    : `<p class="muted text-sm">${esc(t('citizen.no_notifications_text'))}</p>`;

  container.innerHTML = `<div class="page-head"><div><h1>${esc(t('citizen.welcome', { name: greetingName(ctx.user) }))}</h1><p>${esc(t('citizen.dash_sub'))}</p></div><div class="page-actions"><a class="btn" href="/requests/new" data-link>${icon('plus')}${esc(t('citizen.start_new'))}</a></div></div>
    <div class="stack">
      <div class="stat-grid">${statCards}</div>
      <div class="grid-sidebar">
        <section class="card"><div class="card-head"><h2>${esc(t('citizen.recent_requests'))}</h2><a class="btn btn-ghost btn-sm" href="/requests" data-link>${esc(t('citizen.view_all'))} ${icon('arrowRight')}</a></div><div class="card-body">${activeList}</div></section>
        <aside class="card"><div class="card-head"><h2>${esc(t('citizen.notifications_title'))}</h2>${notifications.unread ? `<span class="badge" data-status="SUBMITTED">${esc(formatDigits(notifications.unread))}</span>` : ''}</div><div class="card-body">${notifPreview}</div></aside>
      </div>
    </div>`;
  return null;
}

// ---------------------------------------------------------------- my requests
export async function renderMyRequests(container, ctx) {
  const state = { status: ctx.query.get('status') || '', page: 1, pageSize: 10 };
  const tabDefs = [
    ['', t('citizen.filter_all')],
    ['DRAFT,NEEDS_CORRECTION,PAYMENT_PENDING', t('citizen.stat_action')],
    ['SUBMITTED,PAYMENT_PENDING,PAID,UNDER_REVIEW,PENDING_APPROVAL,APPROVED,READY_FOR_COLLECTION', t('citizen.stat_active')],
    ['COMPLETED', t('citizen.stat_completed')],
    ['REJECTED,CANCELLED', `${statusLabel('REJECTED')} / ${statusLabel('CANCELLED')}`],
  ];
  container.innerHTML = `<div class="page-head"><div><h1>${esc(t('citizen.my_requests_title'))}</h1><p>${esc(t('citizen.my_requests_sub'))}</p></div><div class="page-actions"><a class="btn" href="/requests/new" data-link>${icon('plus')}${esc(t('citizen.start_new'))}</a></div></div>
    <div class="card"><div class="tabs" role="tablist" aria-label="${esc(t('common.filter'))}">${tabDefs.map(([value, label]) => `<button type="button" role="tab" data-status-tab="${value}" aria-selected="${state.status === value}">${esc(label)}</button>`).join('')}</div>
    <div class="card-body" data-requests-body>${loadingBlock()}</div></div>`;

  const body = container.querySelector('[data-requests-body]');
  async function load() {
    body.innerHTML = loadingBlock();
    const q = new URLSearchParams();
    if (state.status) q.set('status', state.status);
    q.set('page', state.page); q.set('page_size', state.pageSize);
    try { window.history.replaceState({}, '', `/requests${q.toString() ? `?${q}` : ''}`); } catch { /* ignore */ }
    try {
      const data = await api(`/requests/mine?${q}`);
      const items = data.items || [];
      if (!items.length) {
        body.innerHTML = emptyState({ iconName: 'file', title: state.status ? t('common.no_results') : t('citizen.no_requests_title'), text: state.status ? t('citizen.my_requests_sub') : t('citizen.no_requests_text'), action: { label: t('citizen.start_new'), href: '/requests/new' } });
        return;
      }
      const columns = [
        { key: 'service', label: t('common.service'), render: (r) => requestRowCells(r)[0] },
        { key: 'status', label: t('common.status'), render: (r) => requestRowCells(r)[1] },
        { key: 'submitted', label: t('track.submitted'), render: (r) => requestRowCells(r)[2] },
        { key: 'due', label: t('common.due'), render: (r) => requestRowCells(r)[3] },
        { key: 'actions', label: '', render: (r) => requestRowCells(r)[4] },
      ];
      body.innerHTML = '';
      body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ title: t('common.no_results') }) }));
      body.appendChild(pagination({ page: data.page, pageSize: data.page_size, total: data.total, onPage: (p) => { state.page = p; load(); } }));
    } catch (error) {
      body.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) });
    }
  }
  container.querySelectorAll('[data-status-tab]').forEach((btn) => btn.addEventListener('click', () => {
    state.status = btn.dataset.statusTab; state.page = 1;
    container.querySelectorAll('[data-status-tab]').forEach((b) => b.setAttribute('aria-selected', String(b === btn)));
    load();
  }));
  await load();
  return null;
}

// ---------------------------------------------------------------- notifications
export async function renderNotifications(container, ctx) {
  const state = { page: 1, pageSize: 15 };
  container.innerHTML = `<div class="page-head"><div><h1>${esc(t('citizen.notifications_title'))}</h1><p>${esc(t('citizen.notifications_sub'))}</p></div><div class="page-actions"><button type="button" class="btn btn-secondary" data-read-all>${icon('check')}${esc(t('citizen.mark_all_read'))}</button></div></div><div class="card"><div class="card-body" data-notif-body>${loadingBlock()}</div></div>`;
  const body = container.querySelector('[data-notif-body]');
  const readAll = container.querySelector('[data-read-all]');
  async function load() {
    body.innerHTML = loadingBlock();
    try {
      const data = await api(`/notifications?page=${state.page}&page_size=${state.pageSize}`);
      const items = data.items || [];
      readAll.disabled = !data.unread;
      if (!items.length) { body.innerHTML = emptyState({ iconName: 'bell', title: t('citizen.no_notifications_title'), text: t('citizen.no_notifications_text') }); return; }
      body.innerHTML = `<div class="stack-sm">${items.map((n) => `
        <article class="panel stack-sm" data-notif-id="${n.id}" data-read="${n.is_read}">
          <div class="row-between"><div class="row" style="gap:0.45rem">${!n.is_read ? '<span class="badge" data-status="SUBMITTED">●</span>' : ''}<span class="subtle text-xs">${esc(formatDateTime(n.created_at))}</span></div>
            <div class="row">${n.request_id ? `<a class="btn btn-ghost btn-sm" href="/requests/${n.request_id}" data-link>${esc(t('common.view'))}</a>` : ''}${!n.is_read ? `<button type="button" class="btn btn-secondary btn-sm" data-mark-read="${n.id}">${esc(t('citizen.mark_read'))}</button>` : ''}</div></div>
          <p class="text-sm">${esc(getLang() === 'ne' ? (n.message_ne || n.message_en) : (n.message_en || n.message_ne))}</p>
        </article>`).join('')}</div>`;
      body.querySelectorAll('[data-mark-read]').forEach((btn) => btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
          await api(`/notifications/${btn.dataset.markRead}/read`, { method: 'PATCH' });
          await load(); if (ctx.reloadShell) ctx.reloadShell();
        } catch (error) { btn.disabled = false; toast(errorMessage(error), 'danger'); }
      }));
      body.appendChild(pagination({ page: data.page, pageSize: data.page_size, total: data.total, onPage: (p) => { state.page = p; load(); } }));
    } catch (error) { body.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) }); }
  }
  readAll.addEventListener('click', async () => {
    readAll.disabled = true;
    try { await api('/notifications/read-all', { method: 'POST' }); await load(); if (ctx.reloadShell) ctx.reloadShell(); }
    catch (error) { readAll.disabled = false; toast(errorMessage(error), 'danger'); }
  });
  await load();
  return null;
}

// ---------------------------------------------------------------- wizard
function mergeDocs(schema, requiredDocuments) {
  const list = [...(requiredDocuments || [])];
  ((schema && schema.fields) || []).forEach((field) => {
    if (field.type === 'file' && !list.some((d) => d.key === field.key)) {
      list.push({ key: field.key, label_en: field.label_en, label_ne: field.label_ne, required: Boolean(field.required) });
    }
  });
  return list;
}

function mapServerErrors(container, errors) {
  if (!container || !errors) return;
  container.querySelectorAll('[data-error-for]').forEach((el) => el.remove());
  Object.entries(errors).forEach(([key, message]) => {
    const fieldKey = key.replace(/^form_data\./, '').replace(/^fields\[\d+\]\./, '');
    const wrap = container.querySelector(`[data-field-wrap="${CSS.escape(fieldKey)}"]`);
    if (!wrap) return;
    if (wrap.querySelector(`[data-error-for="${CSS.escape(fieldKey)}"]`)) return;
    const span = document.createElement('span');
    span.className = 'field-error';
    span.dataset.errorFor = fieldKey;
    span.textContent = message;
    wrap.appendChild(span);
    wrap.querySelectorAll('input, select, textarea').forEach((el) => el.setAttribute('aria-invalid', 'true'));
  });
}

function showWizardNotice(el, message, tone = 'danger') {
  if (!el) return;
  if (!message) { el.innerHTML = ''; el.hidden = true; return; }
  el.innerHTML = alertBox(message, { tone });
  el.hidden = false;
}

export async function renderWizard(container, ctx, props = {}) {
  const editMode = Boolean(props.edit || ctx.params.id);
  const isCitizen = ctx.user.role === 'citizen';
  if (!isCitizen) { container.innerHTML = emptyState({ iconName: 'lock', title: t('common.forbidden') }); return null; }
  const state = {
    edit: editMode, step: editMode ? 0 : 0, request: null, service: null, serviceId: null, wardId: null,
    services: [], form: null, formData: {}, timer: null, dirty: false, saving: false, submitKey: null,
    autosaveAt: null, error: '', done: false, gateways: [],
  };
  container.innerHTML = loadingBlock();

  if (editMode) {
    try {
      const req = await api(`/requests/${ctx.params.id}`);
      if (!req.can_edit) {
        container.innerHTML = `<div class="card">${emptyState({ iconName: 'lock', title: t('common.forbidden'), text: t('citizen.request_not_found') })}<div class="text-center" style="padding-bottom:2rem"><a class="btn btn-secondary" href="/requests/${req.id}" data-link>${icon('arrowLeft')}${esc(t('staff.back_queue'))}</a></div></div>`;
        return null;
      }
      state.request = req; state.formData = req.form_data || {}; state.service = req.service; state.wardId = req.ward.id;
    } catch (error) {
      container.innerHTML = `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('citizen.request_not_found'), text: errorMessage(error) })}<div class="text-center" style="padding-bottom:2rem"><a class="btn btn-secondary" href="/requests" data-link>${icon('arrowLeft')}${esc(t('citizen.my_requests_title'))}</a></div></div>`;
      return null;
    }
    state.step = 1;
  } else {
    try {
      state.services = (await api(`/public/services${ctx.municipality ? `?municipality_id=${ctx.municipality.id}` : ''}`, { auth: false })).items || [];
    } catch { state.services = []; }
    const wanted = Number(ctx.query.get('service') || 0);
    if (wanted) {
      try {
        state.service = await api(`/public/services/${wanted}`, { auth: false });
        state.serviceId = wanted;
        const allowedWards = (ctx.municipality ? ctx.municipality.wards : []).filter((w) => (state.service.ward_ids || []).includes(w.id));
        state.wardId = allowedWards.some((w) => w.id === ctx.user.ward_id) ? ctx.user.ward_id : (allowedWards.length === 1 ? allowedWards[0].id : null);
      } catch { state.service = null; }
    }
    state.step = 0;
  }

  const stepLabels = editMode
    ? [t('citizen.step_details'), t('citizen.step_documents'), t('citizen.step_review')]
    : [t('citizen.step_service'), t('citizen.step_details'), t('citizen.step_documents'), t('citizen.step_review'), t('citizen.step_done')];

  function displayIndex() { return editMode ? Math.max(0, state.step - 1) : state.step; }

  function updateAutosaveUi(mode, timeText = '') {
    const el = container.querySelector('[data-autosave]');
    if (!el) return;
    if (mode === 'saved') el.innerHTML = `${icon('checkCircle')}<span>${esc(t('citizen.autosave_saved', { time: timeText || formatTime() }))}</span>`;
    else if (mode === 'error') el.innerHTML = `${icon('alertTriangle')}<span>${esc(t('citizen.autosave_error'))}</span>`;
    else el.innerHTML = `<span class="spinner spinner-sm" aria-hidden="true"></span><span>${esc(t('citizen.autosave_saving'))}</span>`;
  }

  function destroyForm() { if (state.form) { state.form.destroy(); state.form = null; } }

  function goStep(step) {
    if (state.step === 1 && state.form) state.formData = state.form.getData();
    destroyForm();
    state.step = step;
    renderFrame();
  }

  function renderFrame() {
    const title = editMode ? t('citizen.edit_wizard_title') : t('citizen.wizard_title');
    container.innerHTML = `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(t('citizen.wizard_sub'))}</p></div><div class="page-actions"><span class="autosave" data-autosave></span></div></div>
      <div class="wizard-steps">${stepper(stepLabels, displayIndex(), { dangerAt: [] })}</div>
      <div class="wizard-body" data-wizard-content></div>`;
    renderStep();
    if (state.step === 1) updateAutosaveUi('saved', state.autosaveAt || '');
  }

  async function refreshRequest() {
    state.request = await api(`/requests/${state.request.id}`);
    state.formData = state.request.form_data || state.formData;
    return state.request;
  }

  // ---------- Step 0 (new): service + ward
  function renderServiceStep(content) {
    const wards = (ctx.municipality ? ctx.municipality.wards : []).filter((w) => !state.service || (state.service.ward_ids || []).includes(w.id));
    const serviceCards = state.services.length
      ? state.services.map((svc) => `<button type="button" class="service-card" data-pick-service="${svc.id}" aria-pressed="${state.serviceId === svc.id}">
          <div class="service-meta"><span class="pill">${esc(categoryText(svc.category))}</span>${svc.is_verified ? '' : `<span class="badge" data-status="DRAFT">${esc(t('common.unverified'))}</span>`}</div>
          <h3>${esc(localizedName(svc, 'name'))}</h3>
          <p>${esc(getLang() === 'ne' ? (svc.description_ne || svc.description_en) : (svc.description_en || svc.description_ne))}</p>
          <div class="service-meta"><span class="pill">${icon('clock')}${esc(t('services.sla_days', { days: formatDigits(svc.sla_days) }))}</span><span class="pill">${esc(svc.requires_payment && Number(svc.fee_amount) > 0 ? money(svc.fee_amount) : t('common.free'))}</span></div>
        </button>`).join('')
      : emptyState({ iconName: 'layers', title: t('landing.no_services') });
    const detail = state.service ? `<div class="panel stack-sm">
        <div class="row-between"><h3>${esc(localizedName(state.service, 'name'))}</h3><span class="pill">${esc(t('common.fee'))}: ${esc(state.service.requires_payment && Number(state.service.fee_amount) > 0 ? money(state.service.fee_amount) : t('common.free'))}</span></div>
        <p class="muted text-sm">${esc(getLang() === 'ne' ? (state.service.description_ne || state.service.description_en) : (state.service.description_en || state.service.description_ne))}</p>
        <div class="row"><span class="pill">${icon('clock')}${esc(t('services.sla_days', { days: formatDigits(state.service.sla_days) }))}</span><span class="pill">${icon('file')}${esc(t('citizen.required_documents_count', { count: formatDigits(mergeDocs(state.service.form_schema, state.service.required_documents).length) }))}</span></div>
        ${state.service.is_verified ? '' : alertBox(t('services.not_verified_note'), { tone: 'warning' })}
      </div>` : '';
    content.innerHTML = `<div class="stack">
      <div class="card card-pad stack"><h2>${esc(t('citizen.choose_service'))}</h2><div class="grid grid-3">${serviceCards}</div></div>
      ${detail}
      <div class="card card-pad stack">
        <div class="field mw-380"><label for="wiz-ward">${esc(t('citizen.choose_ward'))}<span class="req">*</span></label>
          <select class="select" id="wiz-ward" ${state.service ? '' : 'disabled'}>${wards.length ? `<option value="">${esc(t('auth.select_ward'))}</option>${wards.map((w) => `<option value="${w.id}" ${w.id === state.wardId ? 'selected' : ''}>${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(localizedName(w, 'name'))}</option>`).join('')}` : `<option value="">${esc(t('citizen.no_ward'))}</option>`}</select></div>
        <div data-wizard-error hidden></div>
        <div class="row-between"><span></span><button type="button" class="btn btn-lg" data-wizard-next>${esc(t('common.continue'))}${icon('arrowRight')}</button></div>
      </div>
    </div>`;
    const errorEl = content.querySelector('[data-wizard-error]');
    const wardSelect = content.querySelector('#wiz-ward');
    wardSelect?.addEventListener('change', () => { state.wardId = wardSelect.value ? Number(wardSelect.value) : null; });
    content.querySelectorAll('[data-pick-service]').forEach((btn) => btn.addEventListener('click', async () => {
      const id = Number(btn.dataset.pickService);
      if (state.serviceId === id) return;
      showWizardNotice(errorEl, '');
      try {
        state.service = await api(`/public/services/${id}`, { auth: false });
        state.serviceId = id;
        const allowed = (ctx.municipality ? ctx.municipality.wards : []).filter((w) => (state.service.ward_ids || []).includes(w.id));
        state.wardId = allowed.some((w) => w.id === ctx.user.ward_id) ? ctx.user.ward_id : (allowed.length === 1 ? allowed[0].id : null);
        renderStep();
      } catch (error) { showWizardNotice(errorEl, errorMessage(error)); }
    }));
    content.querySelector('[data-wizard-next]').addEventListener('click', async (event) => {
      showWizardNotice(errorEl, '');
      if (!state.serviceId) { showWizardNotice(errorEl, t('citizen.choose_service')); return; }
      if (!state.wardId) { showWizardNotice(errorEl, t('citizen.choose_ward')); return; }
      const btn = event.currentTarget;
      setButtonLoading(btn, true);
      try {
        const req = await api('/requests', { method: 'POST', body: { service_id: state.serviceId, ward_id: state.wardId } });
        state.request = req; state.formData = req.form_data || {};
        state.autosaveAt = formatTime();
        goStep(1);
        toast(t('citizen.autosave_on'), 'info');
      } catch (error) { setButtonLoading(btn, false); showWizardNotice(errorEl, errorMessage(error)); }
    });
  }

  function categoryText(cat) {
    const key = `services.category_${cat}`;
    const tr = t(key);
    return tr === key ? cat : tr;
  }

  // ---------- Step Details
  function renderDetailsStep(content) {
    const req = state.request;
    const schema = req.form_schema || (state.service && state.service.form_schema) || { fields: [] };
    const fields = (schema.fields || []).filter((f) => f.type !== 'file');
    content.innerHTML = `<div class="card card-pad stack">
      <div class="row-between"><div><h2>${esc(t('citizen.fill_details'))}</h2><p class="subtle text-sm">${esc(svcName(req))} · ${esc(t('common.ward'))} ${esc(formatDigits(req.ward.ward_number))}</p></div><span class="autosave" data-autosave></span></div>
      <div data-wizard-error hidden></div>
      ${fields.length ? '<div data-dynamic-form></div>' : alertBox(t('admin.no_fields'), { tone: 'info' })}
      <div class="form-actions">
        ${!editMode ? `<button type="button" class="btn btn-secondary" data-wizard-back>${icon('arrowLeft')}${esc(t('common.back'))}</button>` : ''}
        <button type="button" class="btn" data-wizard-next>${esc(t('citizen.continue_docs'))}${icon('arrowRight')}</button>
      </div>
    </div>`;
    updateAutosaveUi('saved', state.autosaveAt || t('citizen.autosave_on'));
    const formEl = content.querySelector('[data-dynamic-form]');
    const errorEl = content.querySelector('[data-wizard-error]');
    if (formEl) {
      state.form = renderDynamicForm(formEl, schema, state.formData, {
        onChange: (data) => { state.formData = data; scheduleAutosave(); },
      });
    }
    // Back/next
    const backBtn = content.querySelector('[data-wizard-back]');
    if (backBtn) backBtn.addEventListener('click', async () => {
      if (state.dirty) await saveDraft();
      goStep(0);
    });
    content.querySelector('[data-wizard-next]').addEventListener('click', async (event) => {
      showWizardNotice(errorEl, '');
      if (state.form) {
        const errs = state.form.validate();
        if (Object.keys(errs).length) { showWizardNotice(errorEl, t('citizen.fix_errors')); toast(t('citizen.fix_errors'), 'danger'); return; }
        state.formData = state.form.getData();
      }
      const btn = event.currentTarget;
      setButtonLoading(btn, true, t('common.saving'));
      try {
        const ok = await flushAutosave();
        if (!ok) { setButtonLoading(btn, false); return; }
        state.formData = state.form ? state.form.getData() : state.formData;
        goStep(2);
      } catch (error) {
        setButtonLoading(btn, false);
        if (error instanceof ApiError && error.errors) mapServerErrors(formEl, error.errors);
        showWizardNotice(errorEl, errorMessage(error));
      }
    });
  }

  function scheduleAutosave() {
    if (!state.request || state.step !== 1) return;
    state.dirty = true;
    updateAutosaveUi('saving');
    clearTimeout(state.timer);
    state.timer = setTimeout(() => { saveDraft().catch(() => {}); }, 850);
  }

  async function saveDraft() {
    clearTimeout(state.timer);
    if (!state.request || !state.form) { state.dirty = false; return true; }
    if (state.saving) return true;
    state.saving = true;
    const data = state.form.getData();
    try {
      const updated = await api(`/requests/${state.request.id}`, { method: 'PUT', body: { form_data: data } });
      state.request = { ...state.request, ...updated };
      state.dirty = false;
      state.autosaveAt = formatTime();
      updateAutosaveUi('saved', state.autosaveAt);
      return true;
    } catch (error) {
      state.dirty = true;
      updateAutosaveUi('error');
      if (error instanceof ApiError && error.errors) {
        const formEl = container.querySelector('[data-dynamic-form]');
        if (formEl) mapServerErrors(formEl, error.errors);
      }
      throw error;
    } finally { state.saving = false; }
  }

  async function flushAutosave() {
    clearTimeout(state.timer);
    if (!state.dirty) return true;
    try { return await saveDraft(); }
    catch (error) {
      const errorEl = container.querySelector('[data-wizard-error]');
      showWizardNotice(errorEl, error.detail || errorMessage(error));
      return false;
    }
  }

  // ---------- Step Documents
  async function renderDocumentsStep(content) {
    try { await refreshRequest(); } catch { /* use cached */ }
    const req = state.request;
    const docsList = mergeDocs(req.form_schema, req.required_documents);
    const schema = req.form_schema || { fields: [] };
    const fileFields = (schema.fields || []).filter((f) => f.type === 'file');
    // Render file fields note if any (they need a value of true? backend ignores file fields in clean data)
    content.innerHTML = `<div class="stack">
      <div class="card card-pad stack">
        <div><h2>${esc(t('citizen.upload_docs_title'))}</h2><p class="muted text-sm">${esc(t('citizen.upload_docs_text'))}</p></div>
        <div data-wizard-error hidden></div>
        ${docsList.length ? `<div class="stack" data-doc-sections></div>` : alertBox(t('citizen.no_docs_required'), { tone: 'info' })}
        ${fileFields.length ? `<p class="subtle text-xs">${esc(t('admin.types_file'))}: ${fileFields.map((f) => esc(fieldLabel(f))).join(', ')}</p>` : ''}
        <div class="form-actions">
          <button type="button" class="btn btn-secondary" data-wizard-back>${icon('arrowLeft')}${esc(t('common.back'))}</button>
          <button type="button" class="btn btn-secondary" data-refresh-docs>${icon('refresh')}${esc(t('common.refresh'))}</button>
          <button type="button" class="btn" data-wizard-next>${icon('arrowRight')}${esc(t('citizen.step_review'))}</button>
        </div>
      </div>
      <div class="subtle text-xs">${esc(t('citizen.upload_docs_text'))}</div>
    </div>`;
    const sections = content.querySelector('[data-doc-sections]');
    if (sections) {
      sections.innerHTML = docsList.map((docDef) => {
        const uploaded = (req.documents || []).filter((d) => d.doc_type === docDef.key);
        const label = localizedDocLabel(docDef);
        return `<section class="panel stack-sm" data-doc-section="${esc(docDef.key)}">
          <div class="row-between"><div><h3 class="text-base">${esc(label)} ${docDef.required === false ? `<span class="subtle text-xs">(${esc(t('common.optional'))})</span>` : '<span class="req">*</span>'}</h3></div>${uploaded.some((d) => d.scan_status === 'clean') ? `<span class="badge" data-status="APPROVED">${icon('check')}${esc(t('citizen.uploaded'))}</span>` : ''}</div>
          <div data-doc-list></div>
          <div data-dropzone-slot></div>
        </section>`;
      }).join('');
      sections.querySelectorAll('[data-doc-section]').forEach((section) => {
        const key = section.dataset.docSection;
        const uploaded = ((state.request.documents) || []).filter((d) => d.doc_type === key);
        const listEl = section.querySelector('[data-doc-list]');
        listEl.innerHTML = uploaded.length ? docListHtml(req, uploaded, { canDelete: true }) : '';
        wireDocList(section, req, uploaded, { canDelete: true, onDelete: async (docId, btn) => {
          const ok = await confirmDialog({ title: t('citizen.remove_doc'), message: t('citizen.remove_doc') + '?', danger: true, confirmLabel: t('common.remove') });
          if (!ok) return;
          setButtonLoading(btn, true);
          try { await api(`/requests/${req.id}/documents/${docId}`, { method: 'DELETE' }); await refreshRequest(); renderStep(); }
          catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
        } });
        if (uploaded.some((d) => ['infected', 'error'].includes(d.scan_status))) listEl.insertAdjacentHTML('beforeend', `<p class="field-error mt-2">${esc(t('citizen.scan_failed'))}</p>`);
        const slot = section.querySelector('[data-dropzone-slot]');
        mountDropzone(slot, {
          requestId: req.id, docType: key,
          onUploaded: async () => {
            try { await refreshRequest(); } catch { /* ignore */ }
            renderStep();
          },
        });
      });
    }
    const errorEl = content.querySelector('[data-wizard-error]');
    content.querySelector('[data-wizard-back]').addEventListener('click', () => goStep(1));
    content.querySelector('[data-refresh-docs]').addEventListener('click', async () => { try { await refreshRequest(); renderStep(); toast(t('common.refresh'), 'success', { duration: 1500 }); } catch (error) { toast(errorMessage(error), 'danger'); } });
    content.querySelector('[data-wizard-next]').addEventListener('click', async (event) => {
      showWizardNotice(errorEl, '');
      let fresh;
      try { fresh = await refreshRequest(); } catch (error) { showWizardNotice(errorEl, errorMessage(error)); return; }
      const clean = new Set((fresh.documents || []).filter((d) => d.scan_status === 'clean').map((d) => d.doc_type));
      const pending = new Set((fresh.documents || []).filter((d) => d.scan_status === 'pending').map((d) => d.doc_type));
      const missing = mergeDocs(fresh.form_schema, fresh.required_documents).filter((d) => d.required !== false && !clean.has(d.key));
      if (missing.length) {
        if (missing.some((d) => pending.has(d.key))) showWizardNotice(errorEl, `${t('error.document_required')} (${t('citizen.scan_pending')})`, 'warning');
        else showWizardNotice(errorEl, `${t('error.document_required')}: ${missing.map(localizedDocLabel).join(', ')}`);
        toast(t('error.document_required'), 'danger');
        return;
      }
      const btn = event.currentTarget;
      setButtonLoading(btn, true);
      try { await api(`/requests/${fresh.id}`, { method: 'PUT', body: { form_data: state.form ? state.form.getData() : state.formData } }).catch(() => null); } catch { /* handled at submit */ }
      setButtonLoading(btn, false);
      goStep(3);
    });
  }

  function localizedDocLabel(d) {
    return getLang() === 'ne' ? (d.label_ne || d.label_en || d.key) : (d.label_en || d.label_ne || d.key);
  }

  // ---------- Step Review & submit
  function renderReviewStep(content) {
    const req = state.request;
    const schema = req.form_schema || { fields: [] };
    const docs = req.documents || [];
    const fee = req.service && req.service.requires_payment && Number(req.service.fee_amount) > 0 ? money(req.service.fee_amount) : t('common.free');
    content.innerHTML = `<div class="stack">
      <div class="card card-pad stack">
        <div><h2>${esc(t('citizen.review_title'))}</h2><p class="muted text-sm">${esc(t('citizen.review_text'))}</p></div>
        <div data-wizard-error hidden></div>
        <div class="grid grid-2">
          <section class="panel stack-sm"><h3>${esc(t('citizen.review_service'))}</h3>
            <dl class="summary-list"><div class="summary-row"><dt>${esc(t('common.service'))}</dt><dd>${esc(svcName(req))}</dd></div><div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(t('common.ward'))} ${esc(formatDigits(req.ward.ward_number))} — ${esc(localizedName(req.ward, 'name'))}</dd></div><div class="summary-row"><dt>${esc(t('common.fee'))}</dt><dd>${esc(fee)}</dd></div></dl>
          </section>
          <section class="panel stack-sm"><h3>${esc(t('citizen.review_docs'))}</h3>${docs.length ? `<div class="stack-sm">${docs.map((d) => `<div class="row-between"><span class="text-sm break-word">${esc(d.original_filename || d.doc_type)}</span>${scanBadge(d)}</div>`).join('')}</div>` : `<p class="muted text-sm">${esc(t('common.none'))}</p>`}</section>
        </div>
        <section class="panel stack-sm"><h3>${esc(t('citizen.review_details'))}</h3>${formatFormData(schema, req.form_data || state.formData || {})}</section>
        ${req.service && req.service.requires_payment && Number(req.service.fee_amount) > 0 ? alertBox(`${t('payment.payment_required')} — ${t('payment.fee_amount')}: ${money(req.service.fee_amount)}`, { tone: 'info' }) : ''}
        <label class="checkbox-row"><input type="checkbox" data-declaration><span>${esc(t('citizen.declaration_text'))}</span></label>
        <div class="form-actions">
          <button type="button" class="btn btn-secondary" data-wizard-back>${icon('arrowLeft')}${esc(t('common.back'))}</button>
          <button type="button" class="btn btn-success btn-lg" data-submit-request>${icon('send')}${esc(t('citizen.submit_btn'))}</button>
        </div>
      </div>
    </div>`;
    const errorEl = content.querySelector('[data-wizard-error]');
    const submitBtn = content.querySelector('[data-submit-request]');
    content.querySelector('[data-wizard-back]').addEventListener('click', async () => {
      if (state.form) { /* form was destroyed; data is saved */ }
      try { await refreshRequest(); state.formData = state.request.form_data || state.formData; } catch { /* ignore */ }
      goStep(2);
    });
    submitBtn.addEventListener('click', async () => {
      showWizardNotice(errorEl, '');
      if (!content.querySelector('[data-declaration]').checked) { showWizardNotice(errorEl, t('citizen.declaration')); toast(t('citizen.declaration'), 'warning'); return; }
      if (!state.submitKey) state.submitKey = newIdempotencyKey('submit');
      setButtonLoading(submitBtn, true, t('citizen.submitting'));
      try {
        const updated = await api(`/requests/${req.id}/submit`, { method: 'POST', idempotencyKey: state.submitKey });
        state.request = updated;
        if (editMode) {
          toast(t('staff.transition_success', { status: statusLabel(updated.status) }), 'success');
          navigate(`/requests/${updated.id}`, { replace: true });
          return;
        }
        state.done = true;
        goStep(4);
      } catch (error) {
        setButtonLoading(submitBtn, false);
        if (error instanceof ApiError && error.code === 'PAYMENT_PENDING') { state.request = await refreshRequest().catch(() => req); goStep(4); return; }
        showWizardNotice(errorEl, errorMessage(error));
      }
    });
  }

  // ---------- Step Done
  function renderDoneStep(content) {
    const req = state.request;
    const needsPay = req.status === 'PAYMENT_PENDING' && req.can_pay;
    content.innerHTML = `<div class="card"><div class="success-panel">
      <div class="success-icon" aria-hidden="true">${icon('checkCircle')}</div>
      <h2>${esc(t('citizen.success_title'))}</h2>
      <p class="muted mt-2 mw-52ch center-block">${esc(t('citizen.success_text'))}</p>
      <div class="row" style="justify-content:center;margin-top:1.25rem"><span class="tracking-code"><span class="mono">${esc(req.tracking_code)}</span><button type="button" class="copy-btn" data-copy-code aria-label="${esc(t('common.copy'))}">${icon('copy')}</button></span></div>
      <div class="row" style="justify-content:center;margin-top:1.25rem">
        ${needsPay ? `<a class="btn btn-accent btn-lg" href="/requests/${req.id}" data-link>${icon('key')}${esc(t('citizen.pay_fee'))}</a>` : ''}
        <a class="btn ${needsPay ? 'btn-secondary' : ''} btn-lg" href="/requests/${req.id}" data-link>${icon('eye')}${esc(t('citizen.view_request'))}</a>
        <button type="button" class="btn btn-secondary btn-lg" data-print-slip>${icon('printer')}${esc(t('citizen.print_slip'))}</button>
      </div>
      <p class="subtle text-sm mt-4">${esc(t('citizen.tracking_note'))}</p>
      <div class="mt-4"><a class="btn btn-ghost" href="/requests/new" data-link>${icon('plus')}${esc(t('citizen.another_request'))}</a></div>
      <div class="print-slip mt-6">
        <hr class="divider"><h3>${esc(t('app.name'))}</h3>
        <dl class="summary-list"><div class="summary-row"><dt>${esc(t('common.tracking_code'))}</dt><dd class="mono">${esc(req.tracking_code)}</dd></div><div class="summary-row"><dt>${esc(t('common.service'))}</dt><dd>${esc(svcName(req))}</dd></div><div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(formatDigits(req.ward.ward_number))}</dd></div><div class="summary-row"><dt>${esc(t('track.submitted'))}</dt><dd>${esc(formatDate(req.submitted_at || new Date().toISOString()))}</dd></div><div class="summary-row"><dt>${esc(t('common.fee'))}</dt><dd>${esc(req.service && req.service.requires_payment ? money(req.service.fee_amount) : t('common.free'))}</dd></div></dl>
      </div>
    </div></div>`;
    const copy = content.querySelector('[data-copy-code]');
    copy?.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(req.tracking_code); toast(t('common.copied'), 'success'); }
      catch { toast(req.tracking_code, 'info'); }
    });
    content.querySelector('[data-print-slip]')?.addEventListener('click', () => window.print());
    if (ctx.reloadShell) ctx.reloadShell();
  }

  function renderStep() {
    const content = container.querySelector('[data-wizard-content]');
    if (!content) { renderFrame(); return; }
    if (state.step === 0 && !editMode) return renderServiceStep(content);
    if (state.step === 1) return renderDetailsStep(content);
    if (state.step === 2) return renderDocumentsStep(content);
    if (state.step === 3) return renderReviewStep(content);
    if (state.step === 4 && !editMode) return renderDoneStep(content);
    return renderFrame();
  }

  renderFrame();

  const beforeUnload = (event) => { if (state.dirty) { event.preventDefault(); event.returnValue = ''; } };
  window.addEventListener('beforeunload', beforeUnload);
  return () => {
    clearTimeout(state.timer);
    window.removeEventListener('beforeunload', beforeUnload);
    destroyForm();
  };
}

// ---------------------------------------------------------------- request detail
export async function renderRequestDetail(container, ctx) {
  container.classList.add('container-narrow');
  const wrap = document.createElement('div');
  wrap.className = 'stack';
  container.innerHTML = '';
  container.appendChild(wrap);

  async function load() {
    wrap.innerHTML = loadingBlock();
    const id = ctx.params.id;
    let req;
    let gateways = [];
    try {
      [req, gateways] = await Promise.all([
        api(`/requests/${id}`),
        api('/public/payment-methods', { auth: false }).then((d) => d.items || []).catch(() => []),
      ]);
    } catch (error) {
      wrap.innerHTML = `<div class="card">${emptyState({ iconName: 'file', title: t('citizen.request_not_found'), text: errorMessage(error) })}<div class="text-center pb-4"><a class="btn btn-secondary" href="/requests" data-link>${icon('arrowLeft')}${esc(t('citizen.my_requests_title'))}</a></div></div>`;
      return;
    }
    const schema = req.form_schema || { fields: [] };
    const cert = req.certificate;
    const canPay = req.can_pay;
    const manualPending = canPay && req.latest_payment && req.latest_payment.gateway === 'manual' && ['INITIATED', 'PENDING'].includes(req.latest_payment.status);

    const paymentPanel = canPay ? `<section class="card card-pad stack" id="payment-panel">
        <div class="row-between"><h2>${esc(t('citizen.payment_title'))}</h2><span class="badge" data-status="PAYMENT_PENDING">${esc(t('payment.payment_required'))}</span></div>
        <p class="muted text-sm">${esc(t('citizen.payment_unpaid', { fee: money(req.service.fee_amount) }))}</p>
        ${manualPending ? alertBox(t('payment.manual_instructions'), { tone: 'info' }) : `
        <fieldset class="fieldset"><legend>${esc(t('payment.choose_method'))}</legend>
          <div class="radio-cards" data-gateway-options>
            ${gateways.map((g) => `<label class="radio-card"><input type="radio" name="gateway" value="${esc(g)}" ${!manualPending && g === gateways[0] ? 'checked' : ''}><span><strong>${esc(t(`payment.gateway_${g}`))}</strong><small>${esc(g === 'fake' ? t('payment.gateway_fake_hint') : (g === 'manual' ? t('payment.manual_instructions') : ''))}</small></span></label>`).join('')}
          </div>
        </fieldset>
        <div data-payment-error hidden></div>
        <div class="form-actions"><button type="button" class="btn btn-accent btn-lg" data-pay-now>${icon('key')}${esc(t('citizen.pay_fee_btn', { fee: money(req.service.fee_amount) }))}</button></div>`}
        <div id="payment-history" class="stack-sm"><h3 class="text-base">${esc(t('citizen.payment_title'))}</h3>${paymentSummaryList(req)}</div>
      </section>` : '';

    const certPanel = cert && !cert.revoked_at ? `<section class="card card-pad stack">
        <h2>${esc(t('citizen.certificate_title'))}</h2>
        <dl class="summary-list"><div class="summary-row"><dt>${esc(t('verify.cert_no'))}</dt><dd class="mono">${esc(cert.certificate_no)}</dd></div><div class="summary-row"><dt>${esc(t('verify.issued_bs'))}</dt><dd>${esc(formatDate(cert.issued_at))}</dd></div></dl>
        <div class="row"><button type="button" class="btn" data-download-cert>${icon('download')}${esc(t('citizen.download_certificate'))}</button>${cert.verification_code ? `<a class="btn btn-secondary" href="/verify/${encodeURIComponent(cert.verification_code)}" data-link>${icon('shield')}${esc(t('citizen.verify_certificate'))}</a>` : ''}</div>
      </section>` : (cert && cert.revoked_at ? alertBox(`${t('verify.revoked_title')} (${formatDate(cert.revoked_at)})`, { tone: 'danger' }) : '');

    const feedbackPanel = req.can_feedback ? `<section class="card card-pad stack">
        <h2>${esc(t('citizen.feedback_title'))}</h2><p class="muted text-sm">${esc(t('citizen.feedback_prompt'))}</p>
        <div class="row" role="radiogroup" aria-label="${esc(t('citizen.rating'))}" data-stars>${[1, 2, 3, 4, 5].map((n) => `<button type="button" class="btn-icon" data-star="${n}" aria-label="${n}" aria-pressed="false">${icon('star')}</button>`).join('')}</div>
        <textarea class="textarea" data-feedback-comment placeholder="${esc(t('citizen.feedback_prompt'))}" maxlength="2000"></textarea>
        <div><button type="button" class="btn" data-feedback-submit>${esc(t('citizen.feedback_submit'))}</button></div>
        <div data-feedback-error hidden></div>
      </section>` : (req.feedback ? `<section class="card card-pad stack"><h2>${esc(t('citizen.feedback_title'))}</h2><div class="row">${Array.from({ length: 5 }, (_, i) => `<span class="star ${i < req.feedback.rating ? 'star-on' : ''}">${icon('star')}</span>`).join('')}</div><p class="muted text-sm">${esc(t('citizen.feedback_thanks'))}</p>${req.feedback.comment ? `<p class="text-sm">“${esc(req.feedback.comment)}”</p>` : ''}</section>` : '');

    wrap.innerHTML = `<div class="page-head"><div><div class="subtle text-xs">${esc(t('common.tracking_code'))}</div><div class="row"><h1>${esc(svcName(req))}</h1>${statusBadge(req.status)}</div><div class="mono fw-600 mt-2">${esc(req.tracking_code)} <button type="button" class="copy-btn" data-copy-code aria-label="${esc(t('common.copy'))}" title="${esc(t('common.copy'))}">${icon('copy')}</button></div></div>
        <div class="page-actions no-print"><a class="btn btn-secondary btn-sm" href="/requests" data-link>${icon('arrowLeft')}${esc(t('citizen.my_requests_title'))}</a>
          ${req.can_edit ? `<a class="btn btn-sm" href="/requests/${req.id}/edit" data-link>${icon('edit')}${esc(t('citizen.edit_request'))}</a>` : ''}
          ${req.can_cancel ? `<button type="button" class="btn btn-ghost btn-sm" data-cancel-request>${icon('x')}${esc(t('citizen.cancel_request'))}</button>` : ''}
          <button type="button" class="btn btn-ghost btn-sm" data-print-page>${icon('printer')}${esc(t('common.print'))}</button>
        </div></div>
      ${req.status === 'NEEDS_CORRECTION' ? alertBox(`${t('citizen.needs_correction_note')} ${req.history && req.history.length && req.history[req.history.length - 1].remarks ? `“${req.history[req.history.length - 1].remarks}”` : ''}`, { tone: 'warning', raw: false }) : ''}
      ${req.status === 'REJECTED' ? `<div class="alert alert-danger">${icon('alertCircle')}<div class="grow"><strong>${esc(t('status.REJECTED'))}</strong>${req.history && req.history.length && req.history[req.history.length - 1].remarks ? `<div>${esc(req.history[req.history.length - 1].remarks)}</div>` : ''}</div></div>` : ''}
      <div class="grid-sidebar">
        <div class="stack">
          ${paymentPanel}
          ${certPanel}
          <section class="card card-pad stack"><h2>${esc(t('citizen.form_details'))}</h2>${formatFormData(schema, req.form_data || {})}</section>
          <section class="card card-pad stack"><h2>${esc(t('citizen.documents_title'))}</h2><div data-docs></div></section>
          <section class="card card-pad stack"><h2>${esc(t('citizen.timeline_title'))}</h2>${timeline(req.history || [])}</section>
          ${feedbackPanel}
        </div>
        <aside class="sticky-side stack">
          <div class="panel stack-sm">
            <h3>${esc(t('citizen.detail_title'))}</h3>
            <dl class="summary-list">
              <div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(formatDigits(req.ward.ward_number))} — ${esc(localizedName(req.ward, 'name'))}</dd></div>
              <div class="summary-row"><dt>${esc(t('track.submitted'))}</dt><dd>${esc(formatDate(req.submitted_at))}</dd></div>
              <div class="summary-row"><dt>${esc(t('track.due'))}</dt><dd>${esc(formatDate(req.due_date))}</dd></div>
              <div class="summary-row"><dt>${esc(t('common.fee'))}</dt><dd>${esc(req.service.requires_payment && Number(req.service.fee_amount) > 0 ? money(req.service.fee_amount) : t('common.free'))}</dd></div>
              <div class="summary-row"><dt>${esc(t('common.version'))}</dt><dd>${esc(formatDigits(req.service.version))}</dd></div>
            </dl>
            ${slaChip(req) ? `<div class="mt-2">${slaChip(req)}</div>` : ''}
          </div>
          ${req.status === 'REJECTED' ? `<div class="panel stack-sm"><h3>${esc(t('citizen.copy_request'))}</h3><p class="muted text-sm">${esc(t('citizen.copy_request_hint'))}</p><button type="button" class="btn btn-secondary w-full" data-copy-request>${icon('copy')}${esc(t('citizen.copy_request'))}</button></div>` : ''}
        </aside>
      </div>`;

    // documents
    const docsEl = wrap.querySelector('[data-docs]');
    docsEl.innerHTML = docListHtml(req, req.documents || [], {});
    wireDocList(docsEl, req, req.documents || []);

    // copy tracking code
    wrap.querySelector('[data-copy-code]')?.addEventListener('click', async () => {
      try { await navigator.clipboard.writeText(req.tracking_code); toast(t('common.copied'), 'success'); } catch { toast(req.tracking_code, 'info'); }
    });
    wrap.querySelector('[data-print-page]')?.addEventListener('click', () => window.print());
    wrap.querySelector('[data-download-cert]')?.addEventListener('click', () => downloadCertificate(req.id, cert.certificate_no));

    wrap.querySelector('[data-cancel-request]')?.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('citizen.cancel_request'), message: t('citizen.cancel_confirm'), confirmLabel: t('citizen.cancel_request'), danger: true });
      if (!ok) return;
      try { await api(`/requests/${req.id}/cancel`, { method: 'POST' }); toast(t('status.CANCELLED'), 'success'); load(); }
      catch (error) { toast(errorMessage(error), 'danger'); }
    });

    wrap.querySelector('[data-copy-request]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      setButtonLoading(btn, true);
      try {
        const created = await api('/requests', { method: 'POST', body: { copy_from_id: req.id }, idempotencyKey: newIdempotencyKey('copy') });
        navigate(`/requests/${created.id}/edit`);
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    });

    // payment
    const payBtn = wrap.querySelector('[data-pay-now]');
    const payError = wrap.querySelector('[data-payment-error]');
    if (payBtn) payBtn.addEventListener('click', async () => {
      showWizardNotice(payError, '');
      const selected = wrap.querySelector('[data-gateway-options] input[name="gateway"]:checked');
      if (!selected) { showWizardNotice(payError, t('payment.method_required')); return; }
      setButtonLoading(payBtn, true, t('payment.initiating'));
      try {
        const result = await api(`/requests/${req.id}/pay`, { method: 'POST', body: { gateway: selected.value }, idempotencyKey: newIdempotencyKey('pay') });
        if (result.method === 'POST' && result.form_fields) { postToGateway(result.payment_url, result.form_fields); return; }
        if (result.payment_url && result.gateway !== 'manual') { window.location.assign(result.payment_url); return; }
        toast(result.instructions_en || t('payment.manual_instructions'), 'info', { duration: 6000 });
        await load();
      } catch (error) { setButtonLoading(payBtn, false); showWizardNotice(payError, errorMessage(error)); }
    });
    wrap.querySelectorAll('[data-gateway-options] input[name="gateway"]').forEach((input) => input.addEventListener('change', () => {
      if (payBtn) payBtn.innerHTML = `${icon('key')}${esc(t('payment.pay_now'))}`;
    }));

    // feedback
    const starsWrap = wrap.querySelector('[data-stars]');
    if (starsWrap) {
      let rating = 0;
      const paint = () => starsWrap.querySelectorAll('[data-star]').forEach((b) => {
        b.setAttribute('aria-pressed', String(Number(b.dataset.star) <= rating));
        b.classList.toggle('star-on', Number(b.dataset.star) <= rating);
      });
      starsWrap.querySelectorAll('[data-star]').forEach((b) => b.addEventListener('click', () => { rating = Number(b.dataset.star); paint(); }));
      wrap.querySelector('[data-feedback-submit]')?.addEventListener('click', async (event) => {
        const fbError = wrap.querySelector('[data-feedback-error]');
        if (!rating) { showWizardNotice(fbError, t('citizen.rating')); return; }
        const btn = event.currentTarget; setButtonLoading(btn, true);
        try {
          await api(`/requests/${req.id}/feedback`, { method: 'POST', body: { rating, comment: wrap.querySelector('[data-feedback-comment]').value.trim() } });
          toast(t('citizen.feedback_thanks'), 'success');
          load();
        } catch (error) { setButtonLoading(btn, false); showWizardNotice(fbError, errorMessage(error)); }
      });
    }
  }
  await load();
  return () => { container.classList.remove('container-narrow'); };
}

void currentPath;
