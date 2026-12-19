// Super-admin pages: municipality tenants and municipality admin accounts.
import { t, getLang, localizedName, formatDate, formatDigits, errorMessage } from '../i18n.js';
import { api, ApiError, qs } from '../api.js';
import { icon, esc, emptyState, loadingBlock, alertBox, toast, confirmDialog, openModal, closeModal, setButtonLoading, dataTable } from '../components/ui.js';
void qs;

function head(title, sub, actions = '') { return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="page-actions">${actions}</div></div>`; }
function failHtml(error) { return `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) })}</div>`; }
function errorList(error) {
  if (!error || !error.errors) return '';
  const entries = Object.entries(error.errors);
  return entries.length ? `<ul class="field-error mt-2">${entries.slice(0, 8).map(([k, v]) => `<li>${esc(k)}: ${esc(String(v))}</li>`).join('')}</ul>` : '';
}
function copyText(text) {
  if (navigator.clipboard) navigator.clipboard.writeText(text).then(() => toast(t('common.copied'), 'success')).catch(() => toast(text, 'info'));
  else toast(text, 'info');
}
function showSecret(title, value) {
  const wrap = document.createElement('div');
  wrap.className = 'stack-sm';
  wrap.innerHTML = `<p class="muted text-sm">${esc(t('auth.temp_password_text'))}</p><div class="field"><label>${esc(t('admin.temp_password'))}</label><div class="input-group"><input class="input mono" readonly value="${esc(value)}"><button type="button" class="btn btn-secondary" data-copy>${icon('copy')}${esc(t('common.copy'))}</button></div></div>`;
  wrap.querySelector('[data-copy]').addEventListener('click', () => copyText(value));
  openModal({ title, body: wrap, actions: [{ label: t('common.close'), variant: 'secondary' }] });
}
function formModal({ title, bodyHtml, submitLabel, onSubmit, size = '' }) {
  const wrap = document.createElement('div');
  wrap.className = 'stack';
  wrap.innerHTML = `<div data-modal-error hidden></div><form data-modal-form class="stack" novalidate>${bodyHtml}<button type="submit" class="sr-only" tabindex="-1">${esc(submitLabel)}</button></form>`;
  const form = wrap.querySelector('form');
  const err = wrap.querySelector('[data-modal-error]');
  const submit = async () => {
    err.hidden = true;
    const values = Object.fromEntries(new FormData(form).entries());
    try { await onSubmit(values, form, err); closeModal(true); }
    catch (error) { err.innerHTML = alertBox(`${esc(errorMessage(error))}${errorList(error)}`, { tone: 'danger', raw: true }); err.hidden = false; }
  };
  form.addEventListener('submit', (e) => { e.preventDefault(); submit(); });
  openModal({ title, body: wrap, size, actions: [{ label: t('common.cancel'), variant: 'secondary' }, { label: submitLabel, closeOnClick: false, onClick: async () => { await submit(); } }] });
}

// ================================================================ home
export async function renderSuperHome(container, ctx) {
  container.innerHTML = loadingBlock();
  let items = [];
  try { items = (await api('/super/municipalities')).items || []; }
  catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('super.title'), t('super.sub'), `<a class="btn" href="/super/municipalities/new" data-link>${icon('plus')}${esc(t('super.add_municipality'))}</a>`) + `<div class="stack">
    <div class="stat-grid" data-super-stats></div>
    <div class="card" data-super-body></div>
  </div>`;
  const statsEl = container.querySelector('[data-super-stats]');
  const body = container.querySelector('[data-super-body]');

  function render() {
    const active = items.filter((m) => m.is_active).length;
    const admins = items.reduce((sum, m) => sum + Number(m.counts?.admins || 0), 0);
    const requests = items.reduce((sum, m) => sum + Number(m.counts?.requests || 0), 0);
    statsEl.innerHTML = [
      ['super.stats_munis', 'building', formatDigits(items.length)], ['super.stats_active', 'checkCircle', formatDigits(active)],
      ['super.stats_admins', 'users', formatDigits(admins)], ['staff.stat_total', 'file', formatDigits(requests)],
    ].map(([key, ic, value]) => `<div class="stat"><div class="stat-icon">${icon(ic)}</div><div><div class="stat-label">${esc(t(key))}</div><div class="stat-value">${esc(value)}</div></div></div>`).join('');
    const columns = [
      { key: 'name', label: t('super.municipalities_title'), render: (m) => `<div class="row"><span class="brand-mark" style="background:${esc(/^#[0-9a-fA-F]{6}$/.test(m.primary_color) ? m.primary_color : '#1d4ed8')}">${esc((m.name_ne || m.name_en || '?').slice(0, 1))}</span><div><div class="fw-600">${esc(getLang() === 'ne' ? (m.name_ne || m.name_en) : m.name_en)}</div><div class="subtle text-xs">${esc(m.district)}, ${esc(m.province)}</div></div></div>` },
      { key: 'counts', label: t('super.wards_count'), render: (m) => `<div class="row"><span class="pill">${esc(t('super.wards_count'))}: ${esc(formatDigits(m.counts?.wards || 0))}</span><span class="pill">${esc(t('super.stats_admins'))}: ${esc(formatDigits(m.counts?.admins || 0))}</span></div>` },
      { key: 'status', label: t('common.status'), render: (m) => m.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>` },
      { key: 'actions', label: '', className: 'text-right', render: (m) => `<div class="cell-actions"><a class="btn btn-secondary btn-sm" href="/super/municipalities/${m.id}" data-link>${icon('edit')}${esc(t('common.edit'))}</a>${m.is_active ? `<button type="button" class="btn btn-ghost btn-sm" data-muni-deactivate="${m.id}">${esc(t('admin.deactivate'))}</button>` : `<button type="button" class="btn btn-ghost btn-sm" data-muni-activate="${m.id}">${esc(t('admin.activate'))}</button>`}</div>` },
    ];
    body.innerHTML = '';
    if (!items.length) { body.innerHTML = emptyState({ iconName: 'building', title: t('super.no_municipalities'), action: { label: t('super.add_municipality'), href: '/super/municipalities/new' } }); return; }
    body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ iconName: 'building', title: t('super.no_municipalities') }) }));
    body.querySelectorAll('[data-muni-deactivate]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('admin.deactivate'), message: t('super.muni_deactivate_confirm'), confirmLabel: t('admin.deactivate'), danger: true });
      if (!ok) return;
      setButtonLoading(btn, true);
      try {
        await api(`/super/municipalities/${btn.dataset.muniDeactivate}`, { method: 'DELETE' });
        items = (await api('/super/municipalities')).items || []; toast(t('super.muni_saved'), 'success'); render();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
    body.querySelectorAll('[data-muni-activate]').forEach((btn) => btn.addEventListener('click', async () => {
      setButtonLoading(btn, true);
      try {
        await api(`/super/municipalities/${btn.dataset.muniActivate}`, { method: 'PATCH', body: { is_active: true } });
        items = (await api('/super/municipalities')).items || []; toast(t('super.muni_saved'), 'success'); render();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  ctx.setPageTitle?.(t('super.title'));
  render();
  return null;
}

// ================================================================ municipality create/edit
export async function renderSuperMunicipalityEdit(container, ctx) {
  container.innerHTML = loadingBlock();
  const isNew = !ctx.params.id;
  let muni = null;
  if (!isNew) {
    try {
      const items = (await api('/super/municipalities')).items || [];
      muni = items.find((m) => m.id === Number(ctx.params.id));
      if (!muni) { container.innerHTML = failHtml({ detail: t('common.not_found') }); return null; }
    } catch (error) { container.innerHTML = failHtml(error); return null; }
  }
  const value = (key, fallback = '') => esc(muni ? (muni[key] ?? fallback) : fallback);
  const color = /^#[0-9a-fA-F]{6}$/.test(muni?.primary_color || '') ? muni.primary_color.toLowerCase() : '#1d4ed8';
  container.innerHTML = `<div class="page-head"><div><h1>${esc(isNew ? t('super.add_municipality') : t('super.edit_municipality'))}</h1><p>${esc(t('super.sub'))}</p></div><div class="page-actions"><a class="btn btn-secondary" href="/super" data-link>${icon('arrowLeft')}${esc(t('super.back_list'))}</a><button type="button" class="btn" data-save-muni>${icon('check')}${esc(t('common.save'))}</button></div></div>
    <form class="card card-pad stack" data-muni-form novalidate>
      <div data-muni-error hidden></div>
      <div class="form-grid-2">
        <div class="field"><label for="mu-name-en">${esc(t('super.muni_name_en'))}<span class="req">*</span></label><input class="input" id="mu-name-en" name="name_en" value="${value('name_en')}" required maxlength="160"></div>
        <div class="field"><label for="mu-name-ne">${esc(t('super.muni_name_ne'))}<span class="req">*</span></label><input class="input" id="mu-name-ne" name="name_ne" value="${value('name_ne')}" required maxlength="160"></div>
        <div class="field"><label for="mu-district">${esc(t('super.district'))}<span class="req">*</span></label><input class="input" id="mu-district" name="district" value="${value('district')}" required maxlength="80"></div>
        <div class="field"><label for="mu-province">${esc(t('super.province'))}<span class="req">*</span></label><input class="input" id="mu-province" name="province" value="${value('province')}" required maxlength="80"></div>
        <div class="field"><label for="mu-color">${esc(t('admin.primary_color'))}</label><input class="input" type="color" id="mu-color" name="primary_color" value="${esc(color)}"></div>
        <div class="field"><label for="mu-email">${esc(t('super.admin_email'))}</label><input class="input" type="email" id="mu-email" name="contact_email" value="${value('contact_email')}"><span class="field-help">${esc(t('common.optional'))}</span></div>
        <div class="field"><label for="mu-phone">${esc(t('admin.contact_phone'))}</label><input class="input" id="mu-phone" name="contact_phone" value="${value('contact_phone')}" maxlength="40"></div>
        <div class="field"><label for="mu-hours">${esc(t('admin.office_hours'))}</label><input class="input" id="mu-hours" name="office_hours" value="${value('office_hours')}" maxlength="255"></div>
      </div>
      <div class="field"><label for="mu-address">${esc(t('admin.address'))}</label><input class="input" id="mu-address" name="address" value="${value('address')}" maxlength="255"></div>
      <div class="form-actions"><button type="submit" class="btn btn-lg">${icon('check')}${esc(t('common.save'))}</button></div>
    </form>`;
  const form = container.querySelector('[data-muni-form]');
  const errorEl = container.querySelector('[data-muni-error]');
  const showError = (error) => { errorEl.innerHTML = alertBox(`${esc(errorMessage(error))}${errorList(error)}`, { tone: 'danger', raw: true }); errorEl.hidden = false; errorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); };
  const submit = async () => {
    errorEl.hidden = true;
    const values = Object.fromEntries(new FormData(form).entries());
    const payload = {
      name_en: (values.name_en || '').trim(), name_ne: (values.name_ne || '').trim(), district: (values.district || '').trim(), province: (values.province || '').trim(),
      primary_color: values.primary_color, address: (values.address || '').trim(), contact_email: (values.contact_email || '').trim() || null,
      contact_phone: (values.contact_phone || '').trim(), office_hours: (values.office_hours || '').trim(),
    };
    if (!payload.name_en || !payload.name_ne || !payload.district || !payload.province) { showError({ detail: t('error.validation') }); return; }
    const btn = container.querySelector('[data-save-muni]'); setButtonLoading(btn, true, t('common.saving'));
    try {
      const saved = isNew ? await api('/super/municipalities', { method: 'POST', body: payload }) : await api(`/super/municipalities/${muni.id}`, { method: 'PATCH', body: payload });
      toast(t(isNew ? 'super.muni_created' : 'super.muni_saved'), 'success');
      ctx.navigate(`/super/municipalities/${saved.id}`, { replace: true });
    } catch (error) { setButtonLoading(btn, false); showError(error); }
  };
  form.addEventListener('submit', (event) => { event.preventDefault(); submit(); });
  container.querySelector('[data-save-muni]').addEventListener('click', submit);
  return null;
}

// ================================================================ municipality admins
export async function renderSuperAdmins(container, ctx) {
  container.innerHTML = loadingBlock();
  let admins = []; let munis = [];
  const load = async () => {
    const [a, m] = await Promise.all([api('/super/municipality-admins'), api('/super/municipalities')]);
    admins = a.items || []; munis = m.items || [];
  };
  try { await load(); } catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('super.admins_title'), t('super.admins_sub'), `<button type="button" class="btn" data-add-admin>${icon('plus')}${esc(t('super.add_admin'))}</button>`) + `<div class="card" data-admins-body></div>`;
  const body = container.querySelector('[data-admins-body]');

  function muniOptions(selected) {
    return `<option value="">${esc(t('super.select_municipality'))}</option>${munis.map((m) => `<option value="${m.id}" ${Number(selected) === m.id ? 'selected' : ''}>${esc(getLang() === 'ne' ? (m.name_ne || m.name_en) : m.name_en)}${m.is_active ? '' : ` (${t('common.inactive')})`}</option>`).join('')}`;
  }
  function openAdd() {
    formModal({
      title: t('super.add_admin'),
      bodyHtml: `<div class="form-grid-2">
        <div class="field"><label>${esc(t('super.admin_name'))} (EN)<span class="req">*</span></label><input class="input" name="full_name_en" required maxlength="160"></div>
        <div class="field"><label>${esc(t('super.admin_name'))} (नेपाली)</label><input class="input" name="full_name_ne" maxlength="160"></div>
        <div class="field"><label>${esc(t('super.admin_email'))}<span class="req">*</span></label><input class="input" type="email" name="email" required></div>
        <div class="field"><label>${esc(t('super.admin_phone'))}</label><input class="input" type="tel" name="phone" maxlength="20" placeholder="98XXXXXXXX"></div>
      </div>
      <div class="field"><label>${esc(t('super.admin_municipality'))}<span class="req">*</span></label><select class="select" name="municipality_id" required>${muniOptions('')}</select></div>`,
      submitLabel: t('super.add_admin'),
      onSubmit: async (values) => {
        if (!values.full_name_en.trim() || !values.email.trim() || !values.municipality_id) throw new ApiError(422, { code: 'VALIDATION_ERROR', detail: t('error.validation') });
        const result = await api('/super/municipality-admins', { method: 'POST', body: { email: values.email.trim(), full_name_en: values.full_name_en.trim(), full_name_ne: (values.full_name_ne || '').trim(), municipality_id: Number(values.municipality_id), phone: (values.phone || '').trim(), preferred_language: getLang() } });
        toast(t('super.admin_created'), 'success');
        await load(); render();
        showSecret(t('auth.temp_password_title'), result.temporary_password);
      },
    });
  }
  function openEdit(admin) {
    formModal({
      title: `${t('common.edit')} — ${admin.full_name_en}`,
      bodyHtml: `<div class="form-grid-2">
        <div class="field"><label>${esc(t('super.admin_name'))} (EN)<span class="req">*</span></label><input class="input" name="full_name_en" value="${esc(admin.full_name_en)}" required maxlength="160"></div>
        <div class="field"><label>${esc(t('super.admin_name'))} (नेपाली)</label><input class="input" name="full_name_ne" value="${esc(admin.full_name_ne || '')}" maxlength="160"></div>
      </div>
      <div class="field"><label>${esc(t('super.admin_municipality'))}</label><select class="select" name="municipality_id">${muniOptions(admin.municipality_id)}</select></div>`,
      submitLabel: t('common.save'),
      onSubmit: async (values) => {
        const payload = { full_name_en: values.full_name_en.trim(), full_name_ne: (values.full_name_ne || '').trim() };
        if (values.municipality_id) payload.municipality_id = Number(values.municipality_id);
        await api(`/super/municipality-admins/${admin.id}`, { method: 'PATCH', body: payload });
        toast(t('super.admin_saved'), 'success'); await load(); render();
      },
    });
  }

  function render() {
    const columns = [
      { key: 'name', label: t('super.admin_name'), render: (a) => `<div class="fw-600">${esc(getLang() === 'ne' ? (a.full_name_ne || a.full_name_en) : a.full_name_en)}</div><div class="subtle text-xs break-word">${esc(a.email)}</div>` },
      { key: 'municipality', label: t('super.admin_municipality'), render: (a) => `<span class="pill">${esc(getLang() === 'ne' ? (munis.find((m) => m.id === a.municipality_id)?.name_ne || a.municipality_name_en || '—') : (a.municipality_name_en || '—'))}</span>` },
      { key: 'status', label: t('common.status'), render: (a) => `<div class="row">${a.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>`}${a.totp_enabled ? `<span class="badge" data-status="SUBMITTED">2FA</span>` : ''}</div>` },
      { key: 'actions', label: '', className: 'text-right', render: (a) => `<div class="cell-actions"><button type="button" class="btn btn-secondary btn-sm" data-admin-edit="${a.id}">${icon('edit')}${esc(t('common.edit'))}</button>${a.is_active ? `<button type="button" class="btn btn-ghost btn-sm" data-admin-deactivate="${a.id}">${esc(t('super.deactivate_admin'))}</button>` : `<button type="button" class="btn btn-ghost btn-sm" data-admin-activate="${a.id}">${esc(t('super.activate_admin'))}</button>`}</div>` },
    ];
    body.innerHTML = '';
    if (!admins.length) { body.innerHTML = emptyState({ iconName: 'users', title: t('super.no_admins'), action: { label: t('super.add_admin'), onClick: openAdd } }); if (body.querySelector('.empty-action')) body.querySelector('.empty-action').addEventListener('click', openAdd); }
    else body.appendChild(dataTable({ columns, rows: admins, emptyHtml: emptyState({ iconName: 'users', title: t('super.no_admins') }) }));
    body.querySelectorAll('[data-admin-edit]').forEach((btn) => btn.addEventListener('click', () => { const a = admins.find((x) => x.id === Number(btn.dataset.adminEdit)); if (a) openEdit(a); }));
    body.querySelectorAll('[data-admin-deactivate]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('super.deactivate_admin'), message: t('super.delete_admin_confirm'), confirmLabel: t('super.deactivate_admin'), danger: true });
      if (!ok) return;
      setButtonLoading(btn, true);
      try { await api(`/super/municipality-admins/${btn.dataset.adminDeactivate}`, { method: 'DELETE' }); toast(t('super.admin_saved'), 'success'); await load(); render(); }
      catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
    body.querySelectorAll('[data-admin-activate]').forEach((btn) => btn.addEventListener('click', async () => {
      setButtonLoading(btn, true);
      try { await api(`/super/municipality-admins/${btn.dataset.adminActivate}`, { method: 'PATCH', body: { is_active: true } }); toast(t('super.admin_saved'), 'success'); await load(); render(); }
      catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  container.querySelector('[data-add-admin]').addEventListener('click', openAdd);
  render();
  return null;
}
