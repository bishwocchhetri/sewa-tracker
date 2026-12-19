// Staff workspace: dashboard, queue, my work, request review and actions.
import { t, getLang, localizedName, formatDate, formatDateTime, formatDigits, money, errorMessage, statusLabel, paymentStatusLabel, slaInfo, getLang as langNow } from '../i18n.js';
import { api, ApiError, apiDownload, qs } from '../api.js';
import { icon, esc, statusBadge, timeline, emptyState, loadingBlock, alertBox, toast, confirmDialog, pagination, setButtonLoading, dataTable, openModal } from '../components/ui.js';
import { formatFormData, fieldLabel } from '../components/forms.js';
import { svcName, slaChip, docListHtml, wireDocList, downloadCertificate, paymentSummaryList, dueText, scanBadge } from '../components/request-parts.js';
import { renderChart } from '../components/charts.js';
import { currentQuery } from '../router.js';

function pageHead(title, sub, actionsHtml = '') {
  return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="page-actions">${actionsHtml}</div></div>`;
}

// ---------------------------------------------------------------- dashboard
export async function renderStaffDashboard(container, ctx, props = {}) {
  container.innerHTML = loadingBlock();
  let stats;
  try { stats = await api('/staff/dashboard/stats'); }
  catch (error) {
    container.innerHTML = `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) })}
      ${error instanceof ApiError && error.code === 'TOTP_SETUP_REQUIRED' ? `<div class="text-center pb-4"><a class="btn" href="/profile" data-link>${icon('shield')}${esc(t('auth.twofa_setup_title'))}</a></div>` : ''}</div>`;
    return null;
  }
  const c = stats.cards || {};
  const cards = [
    ['stat_new', 'inbox', c.new, ''],
    ['stat_in_review', 'clock', c.in_review, 'warning'],
    ['stat_pending_approval', 'send', c.pending_approval, ''],
    ['stat_ready', 'checkCircle', c.ready, 'success'],
    ['stat_overdue', 'alertTriangle', c.overdue, 'danger'],
    ['stat_total', 'layers', c.total, ''],
  ].map(([key, ic, value, tone]) => `<div class="stat" data-tone="${tone}"><div class="stat-icon">${icon(ic)}</div><div><div class="stat-label">${esc(t(`staff.${key}`))}</div><div class="stat-value">${esc(formatDigits(value ?? 0))}</div>${key === 'stat_overdue' ? `<div class="stat-hint">${esc(t('staff.overdue_sub'))}</div>` : ''}</div></div>`).join('');
  const overdue = stats.overdue_list || [];
  const overdueHtml = overdue.length
    ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>${esc(t('common.tracking_code'))}</th><th>${esc(t('common.service'))}</th><th>${esc(t('common.applicant'))}</th><th>${esc(t('common.due'))}</th><th></th></tr></thead><tbody>${overdue.map((r) => `<tr><td><div class="mono text-xs">${esc(r.tracking_code)}</div>${statusBadge(r.status)}</td><td>${esc(svcName(r))}<div class="subtle text-xs">${esc(t('common.ward'))} ${esc(formatDigits(r.ward.ward_number))}</div></td><td>${esc(r.applicant.name || r.applicant.full_name_en || '—')}</td><td><span class="nowrap">${esc(dueText(r))}</span><div>${slaChip(r)}</div></td><td class="text-right"><a class="btn btn-secondary btn-sm" href="/staff/requests/${r.id}" data-link>${icon('eye')}${esc(t('common.view'))}</a></td></tr>`).join('')}</tbody></table></div>`
    : `<div class="empty"><div class="empty-icon" aria-hidden="true">${icon('checkCircle')}</div><p>${esc(t('staff.no_overdue'))}</p></div>`;
  const adminLinks = props.adminOverview ? `<div class="panel stack-sm"><h3>${esc(t('nav.admin'))}</h3><div class="row"><a class="btn btn-secondary btn-sm" href="/admin/services" data-link>${icon('layers')}${esc(t('admin.services_title'))}</a><a class="btn btn-secondary btn-sm" href="/admin/reports" data-link>${icon('chart')}${esc(t('admin.reports_title'))}</a><a class="btn btn-secondary btn-sm" href="/admin/users" data-link>${icon('users')}${esc(t('admin.users_title'))}</a><a class="btn btn-secondary btn-sm" href="/admin/audit-logs" data-link>${icon('shield')}${esc(t('admin.audit_title'))}</a></div></div>` : '';
  container.innerHTML = `${pageHead(props.adminOverview ? t('admin.dash_title') : t('staff.dash_title'), props.adminOverview ? t('admin.dash_sub') : t('staff.dash_sub'), `<a class="btn" href="/staff/queue" data-link>${icon('inbox')}${esc(t('staff.queue_title'))}</a>`)}
    <div class="stack">
      <div class="stat-grid">${cards}</div>
      ${adminLinks}
      <div class="chart-grid chart-grid-2">
        <section class="card card-pad stack-sm"><h2>${esc(t('staff.charts_status'))}</h2><div class="chart-box"><canvas data-chart="status" role="img" aria-label="${esc(t('staff.charts_status'))}"></canvas></div></section>
        <section class="card card-pad stack-sm"><h2>${esc(t('staff.charts_service'))}</h2><div class="chart-box"><canvas data-chart="service" role="img" aria-label="${esc(t('staff.charts_service'))}"></canvas></div></section>
      </div>
      <section class="card card-pad stack-sm"><h2>${esc(t('staff.charts_trend'))}</h2><div class="chart-box"><canvas data-chart="trend" role="img" aria-label="${esc(t('staff.charts_trend'))}"></canvas></div></section>
      <section class="card"><div class="card-head"><div><h2>${esc(t('staff.overdue_title'))}</h2><p class="subtle text-sm">${esc(t('staff.overdue_sub'))}</p></div><a class="btn btn-ghost btn-sm" href="/staff/queue?overdue=true" data-link>${esc(t('citizen.view_all'))} ${icon('arrowRight')}</a></div><div class="card-body">${overdueHtml}</div></section>
    </div>`;
  const charts = [];
  try {
    const statusRows = (stats.by_status || []).filter((r) => r.count > 0);
    if (statusRows.length) {
      charts.push(await renderChart(container.querySelector('[data-chart="status"]'), {
        kind: 'doughnut', labels: statusRows.map((r) => statusLabel(r.status)), datasets: [{ data: statusRows.map((r) => r.count) }],
      }));
    } else { container.querySelector('[data-chart="status"]').parentElement.innerHTML = `<p class="muted">${esc(t('common.no_results'))}</p>`; }
    const services = (stats.by_service || []).slice(0, 8);
    if (services.length) {
      charts.push(await renderChart(container.querySelector('[data-chart="service"]'), {
        kind: 'bar', horizontal: true, showLegend: false,
        labels: services.map((s) => (getLang() === 'ne' ? (s.name_ne || s.name_en) : (s.name_en || s.name_ne))),
        datasets: [{ data: services.map((s) => s.count) }],
      }));
    } else { container.querySelector('[data-chart="service"]').parentElement.innerHTML = `<p class="muted">${esc(t('common.no_results'))}</p>`; }
    const trend = stats.trend || [];
    charts.push(await renderChart(container.querySelector('[data-chart="trend"]'), {
      kind: 'line', showLegend: false, labels: trend.map((row) => formatDate(row.week_start)), datasets: [{ data: trend.map((row) => row.count) }],
    }));
  } catch (error) {
    console.warn('charts failed', error);
    container.querySelectorAll('.chart-box').forEach((box) => { box.innerHTML = `<p class="muted">${esc(t('common.loading_error'))}</p>`; });
  }
  return () => charts.forEach((chart) => { try { chart.destroy(); } catch { /* ignore */ } });
}

// ---------------------------------------------------------------- queue
const STATUS_TABS = [
  ['', 'staff.queue_all_status'],
  ['SUBMITTED,PAYMENT_PENDING', 'staff.queue_new'],
  ['UNDER_REVIEW', 'staff.queue_review'],
  ['PENDING_APPROVAL', 'staff.queue_approval'],
  ['NEEDS_CORRECTION', 'staff.queue_correction'],
  ['READY_FOR_COLLECTION', 'staff.queue_ready'],
];
const VIEWS_KEY = 'sewa.queue.views.v1';

function readViews() { try { return JSON.parse(localStorage.getItem(VIEWS_KEY) || '[]'); } catch { return []; } }
function writeViews(views) { try { localStorage.setItem(VIEWS_KEY, JSON.stringify(views)); } catch { /* ignore */ } }

export async function renderQueue(container, ctx, props = {}) {
  const myWork = props.assignedTo === 'me';
  const initial = currentQuery();
  const state = {
    status: initial.get('status') || '',
    search: initial.get('search') || '',
    service_id: initial.get('service_id') || '',
    overdue: initial.get('overdue') === 'true',
    sort_by: initial.get('sort_by') || 'due_date',
    sort_dir: initial.get('sort_dir') === 'desc' ? 'desc' : 'asc',
    page: Math.max(1, Number(initial.get('page') || 1)),
    page_size: 15,
    assigned: myWork ? 'me' : (initial.get('assigned_to') || ''),
  };
  let services = [];
  try { services = (await api(`/public/services?municipality_id=${encodeURIComponent(ctx.user.municipality_id || '')}`, { auth: false })).items || []; } catch { services = []; }
  const selected = new Map();
  let rows = [];

  const title = myWork ? t('staff.my_work_title') : t('staff.queue_title');
  const sub = myWork ? t('staff.my_work_sub') : t('staff.queue_sub');
  container.innerHTML = `${pageHead(title, sub, `<a class="btn btn-secondary" href="/staff/requests/export" hidden data-export-link></a><button type="button" class="btn btn-secondary" data-export>${icon('download')}${esc(t('staff.export_csv'))}</button><button type="button" class="btn btn-ghost" data-refresh>${icon('refresh')}${esc(t('common.refresh'))}</button>`)}
    <div class="card">
      <div class="tabs" role="tablist" aria-label="${esc(t('common.status'))}">
        ${STATUS_TABS.map(([value, key]) => `<button type="button" role="tab" data-status-tab="${value}" aria-selected="${state.status === value}">${esc(t(key))}</button>`).join('')}
        <button type="button" role="tab" data-overdue-tab aria-selected="${state.overdue}">${esc(t('staff.queue_overdue'))}</button>
      </div>
      <div class="table-toolbar">
        <div class="field grow"><label for="q-search">${esc(t('common.search'))}</label><div class="input-affix">${icon('search')}<input class="input" type="search" id="q-search" data-q-search value="${esc(state.search)}" placeholder="${esc(t('staff.queue_search'))}"></div></div>
        <div class="field"><label for="q-service">${esc(t('common.service'))}</label><select class="select" id="q-service" data-q-service><option value="">${esc(t('common.all'))}</option>${services.map((s) => `<option value="${s.id}" ${String(s.id) === String(state.service_id) ? 'selected' : ''}>${esc(localizedName(s, 'name'))}</option>`).join('')}</select></div>
        <div class="field"><label for="q-sort">${esc(t('common.filter'))}</label><select class="select" id="q-sort" data-q-sort>
          <option value="due_date:asc" ${state.sort_by === 'due_date' && state.sort_dir === 'asc' ? 'selected' : ''}>${esc(t('staff.sort_due'))}</option>
          <option value="created_at:desc" ${state.sort_by === 'created_at' && state.sort_dir === 'desc' ? 'selected' : ''}>${esc(t('staff.sort_newest'))}</option>
          <option value="created_at:asc" ${state.sort_by === 'created_at' && state.sort_dir === 'asc' ? 'selected' : ''}>${esc(t('staff.sort_oldest'))}</option>
          <option value="status:asc" ${state.sort_by === 'status' ? 'selected' : ''}>${esc(t('common.status'))}</option>
        </select></div>
        <div class="field" style="flex:0 1 auto"><button type="button" class="btn btn-secondary" data-save-view>${icon('plus')}${esc(t('common.save'))}</button></div>
        <div class="field" style="flex:0 1 auto"><button type="button" class="btn btn-ghost" data-clear-filters>${esc(t('common.reset'))}</button></div>
      </div>
      <div class="row" data-saved-views hidden></div>
      <div class="row-between" data-bulk-bar hidden>
        <span class="fw-600 text-sm" data-bulk-count></span>
        <div class="row">
          <button type="button" class="btn btn-sm" data-bulk="UNDER_REVIEW">${icon('clock')}${esc(t('staff.bulk_start_review'))}</button>
          <button type="button" class="btn btn-secondary btn-sm" data-bulk="PENDING_APPROVAL">${icon('send')}${esc(t('staff.bulk_forward'))}</button>
          <button type="button" class="btn btn-ghost btn-sm" data-bulk-clear>${esc(t('staff.bulk_clear'))}</button>
        </div>
      </div>
      <div data-queue-body>${loadingBlock()}</div>
    </div>`;
  const body = container.querySelector('[data-queue-body]');
  const searchInput = container.querySelector('[data-q-search]');
  const serviceSelect = container.querySelector('[data-q-service]');
  const sortSelect = container.querySelector('[data-q-sort]');
  const bulkBar = container.querySelector('[data-bulk-bar]');
  const bulkCount = container.querySelector('[data-bulk-count]');
  const savedViewsEl = container.querySelector('[data-saved-views]');
  const overdueTab = container.querySelector('[data-overdue-tab]');

  function filterParams(includePage = true) {
    const params = {
      status: state.status || undefined, search: state.search || undefined, service_id: state.service_id || undefined,
      overdue: state.overdue ? 'true' : undefined, assigned_to: state.assigned || undefined,
      sort_by: state.sort_by, sort_dir: state.sort_dir,
    };
    if (includePage) { params.page = state.page; params.page_size = state.page_size; }
    return params;
  }

  function syncUrl() {
    try { window.history.replaceState({}, '', `${window.location.pathname}${qs(filterParams(true))}`); } catch { /* ignore */ }
  }

  function renderSavedViews() {
    const views = readViews();
    if (!views.length) { savedViewsEl.hidden = true; savedViewsEl.innerHTML = ''; return; }
    savedViewsEl.hidden = false;
    savedViewsEl.innerHTML = `<span class="subtle text-xs">${esc(t('common.filter'))}:</span>${views.map((v, i) => `<span class="chip">${esc(v.name)} <button type="button" class="copy-btn" data-view-apply="${i}" aria-label="${esc(v.name)}">${icon('chevronRight')}</button><button type="button" class="copy-btn" data-view-delete="${i}" aria-label="${esc(t('common.remove'))}">${icon('x')}</button></span>`).join('')}`;
    savedViewsEl.querySelectorAll('[data-view-apply]').forEach((btn) => btn.addEventListener('click', () => {
      const view = readViews()[Number(btn.dataset.viewApply)];
      if (!view) return;
      Object.assign(state, { page: 1, status: '', search: '', service_id: '', overdue: false, sort_by: 'due_date', sort_dir: 'asc', assigned: myWork ? 'me' : '' }, view.params, { page: 1 });
      if (myWork) state.assigned = 'me';
      searchInput.value = state.search; serviceSelect.value = state.service_id; sortSelect.value = `${state.sort_by}:${state.sort_dir}`;
      container.querySelectorAll('[data-status-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.statusTab === state.status)));
      overdueTab.setAttribute('aria-selected', String(state.overdue));
      load();
    }));
    savedViewsEl.querySelectorAll('[data-view-delete]').forEach((btn) => btn.addEventListener('click', () => {
      const views = readViews(); views.splice(Number(btn.dataset.viewDelete), 1); writeViews(views); renderSavedViews();
    }));
  }

  function updateBulkBar() {
    bulkBar.hidden = selected.size === 0;
    bulkCount.textContent = t('staff.bulk_selected', { count: formatDigits(selected.size) });
  }

  async function load({ keepSelection = false } = {}) {
    if (!keepSelection) selected.clear();
    updateBulkBar();
    syncUrl();
    body.innerHTML = loadingBlock();
    try {
      const data = await api(`/staff/requests${qs(filterParams(true))}`);
      rows = data.items || [];
      const columns = [
        { key: 'select', label: '', render: (r) => `<input type="checkbox" data-row-select="${r.id}" aria-label="${esc(r.tracking_code)}" ${selected.has(r.id) ? 'checked' : ''}>` },
        { key: 'request', label: t('staff.table_request'), sortable: true, render: (r) => `<div class="fw-600">${esc(r.applicant.name || r.applicant.full_name_en || '—')}</div><div class="subtle text-xs">${esc(svcName(r))} · ${esc(t('common.ward'))} ${esc(formatDigits(r.ward.ward_number))}</div><div class="mono text-xs mt-2">${esc(r.tracking_code)}</div>` },
        { key: 'status', label: t('staff.table_status'), sortable: true, render: (r) => `${statusBadge(r.status)}<div class="mt-2">${slaChip(r)}</div>` },
        { key: 'assigned', label: t('staff.table_assigned'), render: (r) => r.assigned_to ? `<span class="text-sm">${esc(r.assigned_to === ctx.user.id ? t('staff.claimed_by_you') : (r.assigned_to_name || '—'))}</span>` : `<span class="subtle text-sm">${esc(t('staff.unassigned'))}</span>` },
        { key: 'created_at', label: t('staff.table_created'), sortable: true, render: (r) => `<span class="nowrap">${esc(formatDate(r.submitted_at || r.created_at))}</span>` },
        { key: 'due_date', label: t('staff.table_due'), sortable: true, render: (r) => `<span class="nowrap">${esc(dueText(r))}</span>` },
        { key: 'actions', label: '', className: 'text-right', render: (r) => `<div class="cell-actions"><a class="btn btn-secondary btn-sm" href="/staff/requests/${r.id}" data-link>${icon('eye')}${esc(t('common.view'))}</a>${r.assigned_to === null && ctx.user.role !== 'municipality_admin' ? `<button type="button" class="btn btn-ghost btn-sm" data-claim="${r.id}">${esc(t('staff.claim'))}</button>` : ''}</div>` },
      ];
      body.innerHTML = '';
      const table = dataTable({
        columns, rows: data.items || [], sortBy: state.sort_by, sortDir: state.sort_dir,
        emptyHtml: emptyState({ iconName: 'inbox', title: t('staff.queue_empty_title'), text: t('staff.queue_empty_text') }),
        onSort: (key, dir) => {
          const mapped = key === 'request' ? 'created_at' : key;
          if (!['created_at', 'due_date', 'status'].includes(mapped)) return;
          state.sort_by = key === 'request' ? 'created_at' : key; state.sort_dir = dir; state.page = 1;
          sortSelect.value = 'due_date:asc'; // custom state no longer matches a preset
          load();
        },
      });
      body.appendChild(table);
      if ((data.items || []).length) {
        const selectAll = document.createElement('div');
        selectAll.className = 'row';
        selectAll.innerHTML = `<label class="checkbox-row"><input type="checkbox" data-select-all><span>${esc(t('staff.select_all'))}</span></label><span class="subtle text-xs">${esc(t('staff.keyboard_hint'))}</span>`;
        body.prepend(selectAll);
        body.appendChild(pagination({ page: data.page, pageSize: data.page_size, total: data.total, onPage: (p) => { state.page = p; load(); } }));
      }
      body.querySelectorAll('[data-row-select]').forEach((cb) => cb.addEventListener('change', () => {
        const id = Number(cb.dataset.rowSelect);
        if (cb.checked) selected.set(id, rows.find((r) => r.id === id)); else selected.delete(id);
        body.querySelectorAll(`[data-row-select="${id}"]`).forEach((other) => { other.checked = cb.checked; });
        updateBulkBar();
      }));
      const all = body.querySelector('[data-select-all]');
      if (all) all.addEventListener('change', () => {
        const check = all.checked;
        (rows || []).forEach((r) => { if (check) selected.set(r.id, r); else selected.delete(r.id); });
        body.querySelectorAll('[data-row-select]').forEach((cb) => { cb.checked = check; });
        updateBulkBar();
      });
      body.querySelectorAll('[data-claim]').forEach((btn) => btn.addEventListener('click', async () => {
        setButtonLoading(btn, true);
        try {
          await api(`/staff/requests/${btn.dataset.claim}/claim`, { method: 'POST' });
          toast(t('staff.claim_success'), 'success');
          await load({ keepSelection: true });
        } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
      }));
    } catch (error) {
      body.innerHTML = `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) })}${error instanceof ApiError && error.code === 'TOTP_SETUP_REQUIRED' ? `<div class="text-center pb-4"><a class="btn" href="/profile" data-link>${icon('shield')}${esc(t('auth.twofa_setup_title'))}</a></div>` : ''}</div>`;
    }
  }

  // filters
  let searchTimer = null;
  searchInput.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { state.search = searchInput.value.trim(); state.page = 1; load(); }, 300);
  });
  serviceSelect.addEventListener('change', () => { state.service_id = serviceSelect.value; state.page = 1; load(); });
  sortSelect.addEventListener('change', () => {
    const [by, dir] = sortSelect.value.split(':');
    state.sort_by = by; state.sort_dir = dir; state.page = 1; load();
  });
  container.querySelectorAll('[data-status-tab]').forEach((btn) => btn.addEventListener('click', () => {
    state.status = btn.dataset.statusTab; state.overdue = false; state.page = 1;
    container.querySelectorAll('[data-status-tab]').forEach((b) => b.setAttribute('aria-selected', String(b === btn)));
    overdueTab.setAttribute('aria-selected', 'false');
    load();
  }));
  overdueTab.addEventListener('click', () => {
    state.overdue = !state.overdue; state.page = 1;
    overdueTab.setAttribute('aria-selected', String(state.overdue));
    load();
  });
  container.querySelector('[data-clear-filters]').addEventListener('click', () => {
    Object.assign(state, { status: '', search: '', service_id: '', overdue: false, sort_by: 'due_date', sort_dir: 'asc', page: 1, assigned: myWork ? 'me' : '' });
    searchInput.value = ''; serviceSelect.value = ''; sortSelect.value = 'due_date:asc';
    container.querySelectorAll('[data-status-tab]').forEach((b) => b.setAttribute('aria-selected', String(b.dataset.statusTab === '')));
    overdueTab.setAttribute('aria-selected', 'false');
    load();
  });
  container.querySelector('[data-refresh]').addEventListener('click', () => load());
  container.querySelector('[data-export]').addEventListener('click', async (event) => {
    const btn = event.currentTarget; setButtonLoading(btn, true);
    try { await apiDownload(`/staff/requests/export${qs(filterParams(false))}`, 'sewa-requests.csv'); }
    catch (error) { toast(errorMessage(error), 'danger'); }
    finally { setButtonLoading(btn, false); }
  });
  container.querySelector('[data-save-view]').addEventListener('click', async () => {
    const name = await confirmDialog({ title: t('common.save'), message: t('common.filter'), confirmLabel: t('common.save'), input: { label: t('common.filter'), required: true, maxLength: 40, value: state.search || t('staff.queue_title') } });
    if (!name) return;
    const views = readViews();
    const params = filterParams(false);
    const existing = views.findIndex((v) => v.name === name);
    const entry = { name, params };
    if (existing >= 0) views[existing] = entry; else views.push(entry);
    writeViews(views.slice(-10));
    renderSavedViews();
    toast(t('common.saved_ok'), 'success');
  });
  container.querySelectorAll('[data-bulk]').forEach((btn) => btn.addEventListener('click', async () => {
    if (!selected.size) { toast(t('staff.bulk_selected', { count: '0' }), 'info'); return; }
    const label = btn.dataset.bulk === 'UNDER_REVIEW' ? t('staff.bulk_start_review') : t('staff.bulk_forward');
    const ok = await confirmDialog({ title: label, message: t('staff.bulk_selected', { count: formatDigits(selected.size) }), confirmLabel: label });
    if (!ok) return;
    setButtonLoading(btn, true);
    try {
      const result = await api('/staff/requests/bulk-transition', { method: 'POST', body: { request_ids: Array.from(selected.keys()), to_status: btn.dataset.bulk } });
      toast(t('staff.bulk_result', { ok: formatDigits(result.succeeded), failed: formatDigits(result.failed) }), result.failed ? 'warning' : 'success');
      await load();
    } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
  }));
  container.querySelector('[data-bulk-clear]').addEventListener('click', () => {
    selected.clear();
    body.querySelectorAll('[data-row-select], [data-select-all]').forEach((cb) => { cb.checked = false; });
    updateBulkBar();
  });

  const keyHandler = (event) => {
    if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = (event.target.tagName || '').toLowerCase();
    if (['input', 'textarea', 'select'].includes(tag) || event.target.isContentEditable) return;
    event.preventDefault();
    searchInput.focus();
  };
  document.addEventListener('keydown', keyHandler);
  renderSavedViews();
  await load();
  return () => { clearTimeout(searchTimer); document.removeEventListener('keydown', keyHandler); };
}

// ---------------------------------------------------------------- staff request detail
export async function renderStaffRequest(container, ctx) {
  container.classList.add('container-narrow');
  const wrap = document.createElement('div');
  wrap.className = 'stack';
  container.innerHTML = '';
  container.appendChild(wrap);
  let revealed = false;

  async function load({ scroll = false } = {}) {
    wrap.innerHTML = loadingBlock();
    let req;
    try { req = await api(`/staff/requests/${ctx.params.id}?reveal_sensitive=${revealed ? 'true' : 'false'}`); }
    catch (error) {
      wrap.innerHTML = `<div class="card">${emptyState({ iconName: 'search', title: t('staff.request_not_found'), text: errorMessage(error) })}<div class="text-center pb-4"><a class="btn btn-secondary" href="/staff/queue" data-link>${icon('arrowLeft')}${esc(t('staff.back_queue'))}</a></div></div>`;
      return;
    }
    const schema = req.form_schema || { fields: [] };
    const transitions = req.allowed_transitions || [];
    const isAdmin = ctx.user.role === 'municipality_admin';
    const cert = req.certificate;
    const manualPayment = (req.latest_payment && req.latest_payment.gateway === 'manual' && !['COMPLETED', 'PAID'].includes(req.latest_payment.status)) ? req.latest_payment : null;
    const lastRemarks = req.history && req.history.length ? [...req.history].reverse().find((h) => h.remarks) : null;

    const paymentPanel = req.latest_payment ? `<section class="card card-pad stack">
        <div class="row-between"><h2>${esc(t('staff.payment_section'))}</h2>${manualPayment ? `<span class="badge" data-status="PAYMENT_PENDING">${esc(t('payment_status.INITIATED'))}</span>` : ''}</div>
        ${paymentSummaryList(req)}
        ${manualPayment ? alertBox(t('staff.manual_pending'), { tone: 'warning' }) : ''}
        ${manualPayment && !isAdmin ? `<div><button type="button" class="btn btn-success" data-confirm-manual>${icon('check')}${esc(t('staff.confirm_manual_payment'))}</button></div>` : ''}
      </section>` : '';

    const certPanel = cert ? `<section class="card card-pad stack">
        <h2>${esc(t('staff.certificate_section'))}</h2>
        <dl class="summary-list">
          <div class="summary-row"><dt>${esc(t('verify.cert_no'))}</dt><dd class="mono">${esc(cert.certificate_no)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.issued_bs'))}</dt><dd>${esc(formatDate(cert.issued_at))}</dd></div>
          <div class="summary-row"><dt>${esc(t('common.status'))}</dt><dd>${cert.revoked_at ? `<span class="badge" data-status="REVOKED">${esc(t('status.REJECTED'))}</span>` : `<span class="badge" data-status="APPROVED">${esc(t('verify.valid_title'))}</span>`}</dd></div>
        </dl>
        <div class="row">
          <button type="button" class="btn btn-secondary btn-sm" data-download-cert>${icon('download')}${esc(t('common.download'))}</button>
          ${cert.verification_code ? `<a class="btn btn-ghost btn-sm" href="/verify/${encodeURIComponent(cert.verification_code)}" data-link>${icon('shield')}${esc(t('citizen.verify_certificate'))}</a>` : ''}
          ${!cert.revoked_at && ['ward_officer', 'municipality_admin'].includes(ctx.user.role) ? `<button type="button" class="btn btn-danger btn-sm" data-revoke-cert>${icon('x')}${esc(t('staff.revoke_certificate'))}</button>` : ''}
        </div>
        ${cert.revoked_at ? `<p class="field-error">${esc(cert.revocation_reason || '')}</p>` : ''}
      </section>` : '';

    const actionsPanel = `<section class="card card-pad stack sticky-side">
        <h2>${esc(t('staff.actions_title'))}</h2>
        <div class="stack-sm">
          ${req.assigned_to === ctx.user.id ? `<span class="badge" data-status="UNDER_REVIEW">${icon('check')}${esc(t('staff.claimed_by_you'))}</span>` : (req.assigned_to ? `<span class="pill">${esc(t('staff.claimed_by', { name: req.assigned_to_name || '—' }))}</span>` : `<span class="pill">${esc(t('staff.unassigned'))}</span>`)}
        </div>
        ${req.assigned_to === null && !isAdmin ? `<button type="button" class="btn btn-secondary w-full" data-claim>${icon('user')}${esc(t('staff.claim'))}</button><p class="subtle text-xs">${esc(t('staff.claim_hint'))}</p>` : ''}
        ${transitions.length ? `
          <div class="field"><label for="staff-remarks">${esc(t('staff.remarks'))}</label><textarea class="textarea" id="staff-remarks" data-remarks placeholder="${esc(t('staff.remarks_placeholder'))}" maxlength="2000"></textarea></div>
          <div class="stack-sm">${transitions.map((tr) => `<button type="button" class="btn ${['REJECTED', 'CANCELLED'].includes(tr.to) ? 'btn-danger' : (['COMPLETED', 'APPROVED', 'READY_FOR_COLLECTION'].includes(tr.to) ? 'btn-success' : '')} w-full" data-transition="${esc(tr.to)}" data-requires-remarks="${tr.requires_remarks}" data-label="${esc(getLang() === 'ne' ? (tr.label_ne || tr.label_en) : (tr.label_en || tr.label_ne))}">${icon(['REJECTED', 'CANCELLED'].includes(tr.to) ? 'x' : 'arrowRight')}${esc(getLang() === 'ne' ? (tr.label_ne || tr.label_en) : (tr.label_en || tr.label_ne))}${tr.requires_remarks ? ' *' : ''}</button>`).join('')}</div>
          <p class="subtle text-xs">${esc(t('staff.transitions_note'))}</p>`
        : `<p class="muted text-sm">${esc(t('staff.no_actions'))}</p>`}
        <div data-action-error hidden></div>
      </section>`;

    wrap.innerHTML = `<div class="page-head no-print"><div><div class="subtle text-xs">${esc(t('common.tracking_code'))}</div><div class="row"><h1>${esc(t('staff.detail_title'))}</h1>${statusBadge(req.status)}</div><div class="mono fw-600 mt-2">${esc(req.tracking_code)}</div></div>
        <div class="page-actions"><a class="btn btn-secondary btn-sm" href="${isAdmin ? '/staff/queue' : '/staff/queue'}" data-link>${icon('arrowLeft')}${esc(t('staff.back_queue'))}</a><a class="btn btn-ghost btn-sm" href="/staff" data-link>${icon('dashboard')}${esc(t('nav.dashboard'))}</a></div></div>
      <div class="grid-sidebar">
        <div class="stack">
          <section class="card card-pad stack">
            <div class="row-between"><h2>${esc(t('staff.applicant_details'))}</h2><button type="button" class="btn btn-secondary btn-sm" data-reveal>${icon(revealed ? 'eyeOff' : 'eye')}${esc(revealed ? t('staff.hide') : t('staff.reveal'))}</button></div>
            <dl class="summary-list">
              <div class="summary-row"><dt>${esc(t('common.applicant'))}</dt><dd>${esc(req.applicant.name || req.applicant.full_name_en || '—')}</dd></div>
              <div class="summary-row"><dt>${esc(t('auth.email'))}</dt><dd class="break-word">${esc(req.applicant.email || '—')}</dd></div>
              <div class="summary-row"><dt>${esc(t('auth.phone'))}</dt><dd class="mono">${esc(req.applicant.phone || '—')}</dd></div>
              <div class="summary-row"><dt>${esc(t('common.service'))}</dt><dd>${esc(svcName(req))}</dd></div>
              <div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(t('common.ward'))} ${esc(formatDigits(req.ward.ward_number))} — ${esc(localizedName(req.ward, 'name'))}</dd></div>
              <div class="summary-row"><dt>${esc(t('track.submitted'))}</dt><dd>${esc(formatDate(req.submitted_at))}</dd></div>
              <div class="summary-row"><dt>${esc(t('track.due'))}</dt><dd>${esc(formatDate(req.due_date))} ${slaChip(req)}</dd></div>
              <div class="summary-row"><dt>${esc(t('common.fee'))}</dt><dd>${esc(req.service.requires_payment && Number(req.service.fee_amount) > 0 ? money(req.service.fee_amount) : t('common.free'))}</dd></div>
            </dl>
            <p class="field-help">${esc(t('staff.reveal_note'))}</p>
          </section>
          ${lastRemarks ? alertBox(`${t('citizen.notes_from_staff')}: ${lastRemarks.remarks}`, { tone: 'info' }) : ''}
          <section class="card card-pad stack"><h2>${esc(t('staff.form_section'))}</h2>${formatFormData(schema, req.form_data || {})}</section>
          <section class="card card-pad stack"><h2>${esc(t('staff.documents'))}</h2><div data-docs></div></section>
          ${paymentPanel}
          ${certPanel}
          <section class="card card-pad stack"><h2>${esc(t('staff.note_title'))}</h2><div data-notes></div>
            <div class="field"><label class="sr-only" for="staff-note">${esc(t('staff.add_note'))}</label><textarea class="textarea" id="staff-note" data-note-input placeholder="${esc(t('staff.note_placeholder'))}" maxlength="4000"></textarea></div>
            <div><button type="button" class="btn btn-secondary btn-sm" data-add-note>${icon('plus')}${esc(t('staff.add_note'))}</button> <span class="subtle text-xs">${esc(t('staff.internal_only'))}</span></div>
          </section>
          <section class="card card-pad stack"><h2>${esc(t('staff.timeline_section'))}</h2>${timeline(req.history || [])}</section>
        </div>
        ${actionsPanel}
      </div>`;
    if (scroll) window.scrollTo({ top: 0, behavior: 'instant' });

    // documents
    const docs = req.documents || [];
    const docsEl = wrap.querySelector('[data-docs]');
    docsEl.innerHTML = docListHtml(req, docs, { staff: true });
    wireDocList(docsEl, req, docs, { staff: true });
    docsEl.querySelectorAll('.doc-row').forEach((row) => {
      const docId = Number(row.dataset.docId);
      const doc = docs.find((d) => d.id === docId);
      if (!doc || doc.scan_status !== 'clean') return;
      const actions = row.querySelector('.row:last-child');
      if (!actions) return;
      const verified = Boolean(doc.verified);
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `btn btn-sm ${verified ? 'btn-ghost' : 'btn-success'}`;
      btn.innerHTML = verified ? `${icon('x')}${esc(t('staff.reject_doc'))}` : `${icon('check')}${esc(t('staff.verify_doc'))}`;
      btn.addEventListener('click', async () => {
        const ok = await confirmDialog({ title: verified ? t('staff.reject_doc') : t('staff.verify_doc'), message: verified ? t('staff.reject_confirm') : t('staff.verify_confirm'), confirmLabel: verified ? t('staff.reject_doc') : t('staff.verify_doc'), danger: verified, input: verified ? { label: t('staff.doc_reason'), multiline: true, required: false } : null });
        if (ok === null || ok === false) return;
        btn.disabled = true;
        try {
          await api(`/staff/documents/${docId}/verify`, { method: 'PATCH', body: { verified: !verified } });
          if (verified && typeof ok === 'string' && ok.trim()) {
            await api(`/staff/requests/${req.id}/notes`, { method: 'POST', body: { body: `${t('staff.doc_rejected')}: ${doc.original_filename || doc.doc_type} — ${ok.trim()}` } }).catch(() => null);
          }
          toast(t('common.saved_ok'), 'success');
          await load();
        } catch (error) { btn.disabled = false; toast(errorMessage(error), 'danger'); }
      });
      actions.appendChild(btn);
    });

    // notes
    const notesEl = wrap.querySelector('[data-notes]');
    const notes = req.notes || [];
    notesEl.innerHTML = notes.length ? `<div class="stack-sm">${notes.map((n) => `<div class="timeline-note"><div class="text-sm">${esc(n.body)}</div><div class="subtle text-xs">${esc(n.author_name || '')} · ${esc(formatDateTime(n.created_at))}</div></div>`).join('')}</div>` : `<p class="muted text-sm">${esc(t('common.none'))}</p>`;

    // actions
    const errorEl = wrap.querySelector('[data-action-error]');
    const notif = (message, tone = 'danger') => { if (!errorEl) { toast(message, tone); return; } errorEl.innerHTML = alertBox(message, { tone }); errorEl.hidden = false; };
    wrap.querySelector('[data-reveal]')?.addEventListener('click', () => { revealed = !revealed; load(); });
    wrap.querySelector('[data-claim]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget; setButtonLoading(btn, true);
      try { await api(`/staff/requests/${req.id}/claim`, { method: 'POST' }); toast(t('staff.claim_success'), 'success'); await load(); }
      catch (error) { setButtonLoading(btn, false); notif(errorMessage(error)); }
    });
    const remarksEl = wrap.querySelector('[data-remarks]');
    wrap.querySelectorAll('[data-transition]').forEach((btn) => btn.addEventListener('click', async () => {
      const requires = btn.dataset.requiresRemarks === 'true';
      const remarks = (remarksEl?.value || '').trim();
      if (requires && !remarks) { notif(t('staff.remarks_required'), 'warning'); if (remarksEl) { remarksEl.focus(); remarksEl.setAttribute('aria-invalid', 'true'); } return; }
      const to = btn.dataset.transition;
      const label = btn.dataset.label || statusLabel(to);
      const ok = await confirmDialog({ title: label, message: t('staff.transition_confirm', { status: label }), confirmLabel: label, danger: ['REJECTED', 'CANCELLED'].includes(to) });
      if (!ok) return;
      setButtonLoading(btn, true);
      try {
        await api(`/staff/requests/${req.id}/transition`, { method: 'POST', body: { to_status: to, remarks: remarks || null } });
        toast(t('staff.transition_success', { status: statusLabel(to) }), 'success');
        revealed = false;
        await load();
      } catch (error) { setButtonLoading(btn, false); notif(errorMessage(error)); }
    }));
    wrap.querySelector('[data-confirm-manual]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      const ok = await confirmDialog({ title: t('staff.confirm_manual_payment'), message: t('staff.confirm_payment_text', { amount: money(manualPayment.amount) }), confirmLabel: t('staff.confirm_manual_payment') });
      if (!ok) return;
      setButtonLoading(btn, true);
      try { await api(`/staff/payments/${manualPayment.id}/confirm-manual`, { method: 'POST' }); toast(t('staff.transition_success', { status: statusLabel('SUBMITTED') }), 'success'); await load(); }
      catch (error) { setButtonLoading(btn, false); notif(errorMessage(error)); }
    });
    wrap.querySelector('[data-download-cert]')?.addEventListener('click', () => downloadCertificate(req.id, cert.certificate_no, { staff: true }));
    wrap.querySelector('[data-revoke-cert]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      const reason = await confirmDialog({ title: t('staff.revoke_certificate'), message: t('staff.revoke_confirm'), confirmLabel: t('staff.revoke_certificate'), danger: true, input: { label: t('staff.revoke_reason'), multiline: true, required: true, maxLength: 1000 } });
      if (!reason) return;
      setButtonLoading(btn, true);
      try { await api(`/staff/requests/${req.id}/certificate/revoke`, { method: 'POST', body: { reason } }); toast(t('staff.revoked_ok'), 'success'); await load(); }
      catch (error) { setButtonLoading(btn, false); notif(errorMessage(error)); }
    });
    wrap.querySelector('[data-add-note]')?.addEventListener('click', async (event) => {
      const input = wrap.querySelector('[data-note-input]');
      const body = input.value.trim();
      if (!body) { input.focus(); return; }
      const btn = event.currentTarget; setButtonLoading(btn, true);
      try { await api(`/staff/requests/${req.id}/notes`, { method: 'POST', body: { body } }); toast(t('staff.note_added'), 'success'); input.value = ''; await load(); }
      catch (error) { setButtonLoading(btn, false); notif(errorMessage(error)); }
    });
  }
  await load();
  return () => { container.classList.remove('container-narrow'); };
}

void openModal; void scanBadge; void fieldLabel; void langNow;
