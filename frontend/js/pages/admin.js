// Admin pages: services & form builder, certificate templates, wards, users, holidays, branding,
// notification templates, audit logs and reports.
import { t, getLang, localizedName, formatDate, formatDateTime, formatDigits, money, errorMessage, statusLabel, getLang as gLang } from '../i18n.js';
import { api, ApiError, apiDownload, apiUpload, qs, newIdempotencyKey } from '../api.js';
import { icon, esc, statusBadge, emptyState, loadingBlock, alertBox, toast, confirmDialog, openModal, closeModal, pagination, setButtonLoading, dataTable, htmlToEl } from '../components/ui.js';
import { createBsDatePicker } from '../components/bs-datepicker.js';
import { mountFormBuilder, typeLabel } from '../components/form-builder.js';
import { mountTemplateEditor } from '../components/template-editor.js';
import { renderChart } from '../components/charts.js';
import { formatBsParts, BS_MONTHS_NE, BS_MONTHS_EN } from '../bs.js';
import { currentQuery } from '../router.js';

const CATEGORIES = ['civil', 'tax', 'social', 'land', 'recommendation', 'general'];
const GROUPS = ['citation', 'metrics'];
void GROUPS;
function categoryLabel(cat) { const key = `services.category_${cat}`; const v = t(key); return v === key ? cat : v; }
function head(title, sub, actions = '') { return `<div class="page-head"><div><h1>${esc(title)}</h1><p>${esc(sub)}</p></div><div class="page-actions">${actions}</div></div>`; }
function failHtml(error) { return `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) })}</div>`; }
function copyText(text) {
  if (navigator.clipboard) navigator.clipboard.writeText(text).then(() => toast(t('common.copied'), 'success')).catch(() => toast(text, 'info'));
  else toast(text, 'info');
}
function showSecret(title, label, value) {
  const wrap = document.createElement('div');
  wrap.className = 'stack-sm';
  wrap.innerHTML = `<p class="muted text-sm">${esc(t('auth.temp_password_text'))}</p><div class="field"><label>${esc(label)}</label><div class="input-group"><input class="input mono" readonly value="${esc(value)}"><button type="button" class="btn btn-secondary" data-copy>${icon('copy')}${esc(t('common.copy'))}</button></div></div>`;
  wrap.querySelector('[data-copy]').addEventListener('click', () => copyText(value));
  openModal({ title, body: wrap, actions: [{ label: t('common.close'), variant: 'secondary' }], onMount: ({ root }) => setTimeout(() => root.querySelector('[data-copy]')?.click(), 80) });
}

/** Modal with a form. onSubmit(values, form, errorEl) may throw ApiError; errors are shown in place. */
function formModal({ title, bodyHtml, submitLabel, onSubmit, size = '', onClose = null }) {
  const wrap = document.createElement('div');
  wrap.className = 'stack';
  wrap.innerHTML = `<div data-modal-error hidden></div><form data-modal-form class="stack" novalidate>${bodyHtml}<button type="submit" class="sr-only" tabindex="-1">${esc(submitLabel)}</button></form>`;
  const form = wrap.querySelector('form');
  const errorEl = wrap.querySelector('[data-modal-error]');
  const submit = async () => {
    errorEl.hidden = true;
    const values = Object.fromEntries(new FormData(form).entries());
    try {
      if (onSubmit) await onSubmit(values, form, errorEl);
      closeModal(true);
    } catch (error) {
      errorEl.innerHTML = alertBox(errorMessage(error), { tone: 'danger' });
      errorEl.hidden = false;
    }
  };
  form.addEventListener('submit', (event) => { event.preventDefault(); submit(); });
  const handle = openModal({
    title, body: wrap, size, onClose,
    actions: [
      { label: t('common.cancel'), variant: 'secondary' },
      { label: submitLabel, closeOnClick: false, onClick: async () => { await submit(); } },
    ],
  });
  return handle;
}

function errorList(error) {
  if (!error || !error.errors) return '';
  const entries = Object.entries(error.errors);
  if (!entries.length) return '';
  return `<ul class="field-error mt-2">${entries.slice(0, 8).map(([k, v]) => `<li>${esc(k)}: ${esc(String(v))}</li>`).join('')}</ul>`;
}

// ================================================================ services
export async function renderAdminServices(container, ctx) {
  container.innerHTML = loadingBlock();
  let items = [];
  try { items = (await api('/admin/services?include_inactive=true')).items || []; }
  catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.services_title'), t('admin.services_sub'), `<a class="btn" href="/admin/services/new" data-link>${icon('plus')}${esc(t('admin.new_service'))}</a>`) + `<div class="card" data-services-body></div>`;
  const body = container.querySelector('[data-services-body]');

  function render() {
    const columns = [
      { key: 'service', label: t('common.service'), render: (s) => `<div class="fw-600">${esc(localizedName(s, 'name'))}</div><div class="subtle text-xs mono">${esc(s.code)} · v${esc(formatDigits(s.version))}</div>` },
      { key: 'category', label: t('admin.category'), render: (s) => `<span class="pill">${esc(categoryLabel(s.category))}</span>` },
      { key: 'fee', label: t('common.fee'), render: (s) => esc(s.requires_payment && Number(s.fee_amount) > 0 ? money(s.fee_amount) : t('common.free')) },
      { key: 'sla', label: t('admin.sla_days'), render: (s) => esc(t('services.sla_days', { days: formatDigits(s.sla_days) })) },
      { key: 'status', label: t('common.status'), render: (s) => `<div class="row">${s.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>`}${s.is_verified ? `<span class="badge" data-status="SUBMITTED">${esc(t('common.verified'))}</span>` : `<span class="badge" data-status="DRAFT">${esc(t('common.unverified'))}</span>`}</div>` },
      { key: 'actions', label: '', className: 'text-right', render: (s) => `<div class="cell-actions"><a class="btn btn-secondary btn-sm" href="/admin/services/${s.id}" data-link>${icon('edit')}${esc(t('common.edit'))}</a>${s.is_active ? `<button type="button" class="btn btn-ghost btn-sm" data-service-act="deactivate" data-id="${s.id}">${esc(t('admin.deactivate'))}</button>` : `<button type="button" class="btn btn-ghost btn-sm" data-service-act="activate" data-id="${s.id}">${esc(t('admin.activate'))}</button>`}</div>` },
    ];
    body.innerHTML = '';
    body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ iconName: 'layers', title: t('services.empty_title'), text: t('landing.no_services'), action: { label: t('admin.new_service'), href: '/admin/services/new' } }) }));
    body.querySelectorAll('[data-service-act]').forEach((btn) => btn.addEventListener('click', async () => {
      const id = btn.dataset.id; const action = btn.dataset.serviceAct;
      if (action === 'deactivate') {
        const ok = await confirmDialog({ title: t('admin.deactivate'), message: t('admin.delete_confirm'), confirmLabel: t('admin.deactivate'), danger: true });
        if (!ok) return;
      }
      setButtonLoading(btn, true);
      try {
        await api(`/admin/services/${id}/${action}`, { method: 'POST' });
        toast(t(action === 'activate' ? 'admin.activated' : 'admin.deactivated'), 'success');
        items = (await api('/admin/services?include_inactive=true')).items || [];
        render();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  render();
  return null;
}

export async function renderAdminServiceEdit(container, ctx) {
  container.innerHTML = loadingBlock();
  const isNew = !ctx.params.id;
  let wards = []; let templates = []; let service = null;
  try {
    const requests = [api('/admin/wards'), api('/admin/certificate-templates')];
    if (!isNew) requests.push(api(`/admin/services/${ctx.params.id}`));
    const results = await Promise.all(requests);
    wards = results[0].items || []; templates = results[1].items || [];
    if (!isNew) service = results[2];
  } catch (error) { container.innerHTML = failHtml(error); return null; }

  if (isNew) service = {
    code: '', name_en: '', name_ne: '', description_en: '', description_ne: '', category: 'civil', fee_amount: 0,
    requires_payment: false, requires_officer_approval: true, sla_days: 3, required_documents: [], form_schema: { version: 1, fields: [] },
    certificate_template_id: templates.length ? templates[0].id : null, ward_ids: wards.filter((w) => w.is_active).map((w) => w.id), is_verified: false, is_active: true, version: 1, transitions: [], versions: [],
  };
  const state = { docs: JSON.parse(JSON.stringify(service.required_documents || [])), service };
  const selectedWards = new Set(service.ward_ids || []);

  container.innerHTML = `<div class="page-head"><div><h1>${esc(isNew ? t('admin.new_service') : t('admin.edit_service'))}</h1><p>${esc(t('admin.services_sub'))}</p></div><div class="page-actions"><a class="btn btn-secondary" href="/admin/services" data-link>${icon('arrowLeft')}${esc(t('admin.back_services'))}</a><button type="button" class="btn" data-save-service>${icon('check')}${esc(t('admin.save_service'))}</button></div></div>
    <div class="stack">
      <div data-service-error hidden></div>
      ${isNew ? '' : `<div class="row"><span class="pill">${esc(t('common.version'))} ${esc(formatDigits(service.version))}</span>${service.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>`}${service.versions && service.versions.length > 1 ? `<span class="subtle text-xs">${esc(service.versions.map((v) => `v${formatDigits(v.version)}${v.is_active ? '' : ' (inactive)'}`).join(' · '))}</span>` : ''}</div>`}
      <section class="card card-pad stack">
        <h2>${esc(t('admin.service_basics'))}</h2>
        <div class="form-grid-2">
          <div class="field"><label for="sv-name-en">${esc(t('admin.name_en'))}<span class="req">*</span></label><input class="input" id="sv-name-en" data-sf="name_en" value="${esc(service.name_en)}" maxlength="160"></div>
          <div class="field"><label for="sv-name-ne">${esc(t('admin.name_ne'))}<span class="req">*</span></label><input class="input" id="sv-name-ne" data-sf="name_ne" value="${esc(service.name_ne)}" maxlength="160"></div>
        </div>
        <div class="form-grid-2">
          <div class="field"><label for="sv-desc-en">${esc(t('admin.description_en'))}</label><textarea class="textarea" id="sv-desc-en" data-sf="description_en" maxlength="4000">${esc(service.description_en)}</textarea></div>
          <div class="field"><label for="sv-desc-ne">${esc(t('admin.description_ne'))}</label><textarea class="textarea" id="sv-desc-ne" data-sf="description_ne" maxlength="4000">${esc(service.description_ne)}</textarea></div>
        </div>
        <div class="form-grid-3">
          <div class="field"><label for="sv-code">${esc(t('admin.code'))}<span class="req">*</span></label><input class="input mono" id="sv-code" data-sf="code" value="${esc(service.code)}" ${isNew ? '' : 'disabled'} pattern="[a-z][a-z0-9_]*" maxlength="60"><span class="field-help">${esc(t('admin.code_hint'))}</span></div>
          <div class="field"><label for="sv-cat">${esc(t('admin.category'))}</label><select class="select" id="sv-cat" data-sf="category">${CATEGORIES.map((c) => `<option value="${c}" ${service.category === c ? 'selected' : ''}>${esc(categoryLabel(c))}</option>`).join('')}</select></div>
          <div class="field"><label for="sv-sla">${esc(t('admin.sla_days'))}<span class="req">*</span></label><input class="input" type="number" id="sv-sla" data-sf="sla_days" min="1" max="90" value="${esc(service.sla_days)}"></div>
        </div>
        <div class="form-grid-3">
          <div class="field"><label for="sv-fee">${esc(t('admin.fee_amount'))}</label><input class="input" type="number" id="sv-fee" data-sf="fee_amount" min="0" step="0.01" value="${esc(service.fee_amount)}"></div>
          <div class="field"><label for="sv-template">${esc(t('admin.certificate_template'))}</label><select class="select" id="sv-template" data-sf="certificate_template_id"><option value="">${esc(t('common.none'))}</option>${templates.map((tpl) => `<option value="${tpl.id}" ${Number(service.certificate_template_id) === tpl.id ? 'selected' : ''}>${esc(tpl.name)}</option>`).join('')}</select></div>
          <div class="stack-sm" style="justify-content:center;padding-top:1rem">
            <label class="checkbox-row"><input type="checkbox" data-sf="requires_payment" ${service.requires_payment ? 'checked' : ''}><span>${esc(t('admin.requires_payment'))}</span></label>
            <label class="checkbox-row"><input type="checkbox" data-sf="requires_officer_approval" ${service.requires_officer_approval ? 'checked' : ''}><span>${esc(t('admin.requires_officer_approval'))}</span></label>
          </div>
        </div>
        <label class="checkbox-row"><input type="checkbox" data-sf="is_verified" ${service.is_verified ? 'checked' : ''}><span><strong>${esc(t('admin.is_verified'))}</strong><br><span class="field-help">${esc(t('admin.verify_note'))}</span></span></label>
        <div class="field"><span class="field-label">${esc(t('admin.wards'))}<span class="req">*</span></span><div class="row" data-sv-wards>${wards.filter((w) => w.is_active || selectedWards.has(w.id)).map((w) => `<label class="checkbox-row"><input type="checkbox" value="${w.id}" ${selectedWards.has(w.id) ? 'checked' : ''}><span>${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(localizedName(w, 'name'))}${w.is_active ? '' : ` (${t('common.inactive')})`}</span></label>`).join('')}</div></div>
      </section>
      <section class="card card-pad stack">
        <div class="row-between"><div><h2>${esc(t('admin.required_documents'))}</h2></div><button type="button" class="btn btn-secondary btn-sm" data-add-doc>${icon('plus')}${esc(t('admin.add_document'))}</button></div>
        <div data-docs-editor class="stack-sm"></div>
      </section>
      <section class="card card-pad stack">
        <h2>${esc(t('admin.form_schema'))}</h2>
        <div data-form-builder></div>
      </section>
      ${service.transitions && service.transitions.length ? `<section class="card card-pad stack"><h2>${esc(t('admin.transitions_title'))}</h2><p class="subtle text-sm">${esc(t('admin.transitions_note'))}</p><div class="table-wrap"><table class="data-table"><thead><tr><th>${esc(t('common.status'))}</th><th>${esc(t('role.ward_clerk'))} / ${esc(t('role.ward_officer'))}</th><th>${esc(t('staff.remarks'))}</th></tr></thead><tbody>${service.transitions.map((tr) => `<tr><td>${esc(statusLabel(tr.from_status))} → ${esc(statusLabel(tr.to_status))}</td><td>${esc(t(`role.${tr.allowed_role}`))}</td><td>${tr.requires_remarks ? `<span class="badge" data-status="PAID">${esc(t('common.required'))}</span>` : `<span class="subtle">${esc(t('common.optional'))}</span>`}</td></tr>`).join('')}</tbody></table></div></section>` : ''}
    </div>`;

  const errorEl = container.querySelector('[data-service-error]');
  const docsEl = container.querySelector('[data-docs-editor]');
  const builder = mountFormBuilder(container.querySelector('[data-form-builder]'), service.form_schema || { fields: [] });

  function renderDocs() {
    docsEl.innerHTML = state.docs.length ? state.docs.map((doc, index) => `<div class="panel stack-sm" data-doc-row="${index}">
        <div class="row-between"><span class="pill">${esc(t('admin.doc_key'))}: <code>${esc(doc.key || '—')}</code></span><button type="button" class="btn btn-ghost btn-sm" data-doc-remove="${index}">${icon('trash')}${esc(t('common.remove'))}</button></div>
        <div class="form-grid-2">
          <div class="field"><label>${esc(t('admin.doc_key'))}</label><input class="input input-sm mono" data-doc-prop="key" data-index="${index}" value="${esc(doc.key || '')}" placeholder="citizenship_copy" maxlength="60"></div>
          <label class="checkbox-row" style="align-items:center;padding-top:1.2rem"><input type="checkbox" data-doc-prop="required" data-index="${index}" ${doc.required !== false ? 'checked' : ''}><span>${esc(t('admin.doc_required'))}</span></label>
          <div class="field"><label>${esc(t('admin.doc_label_en'))}</label><input class="input input-sm" data-doc-prop="label_en" data-index="${index}" value="${esc(doc.label_en || '')}" maxlength="160"></div>
          <div class="field"><label>${esc(t('admin.doc_label_ne'))}</label><input class="input input-sm" data-doc-prop="label_ne" data-index="${index}" value="${esc(doc.label_ne || '')}" maxlength="160"></div>
        </div>
      </div>`).join('') : `<p class="muted text-sm">${esc(t('common.none'))}</p>`;
  }
  renderDocs();
  docsEl.addEventListener('click', (event) => {
    const remove = event.target.closest('[data-doc-remove]');
    if (remove) { state.docs.splice(Number(remove.dataset.docRemove), 1); renderDocs(); }
  });
  docsEl.addEventListener('input', (event) => {
    const target = event.target.closest('[data-doc-prop]');
    if (!target) return;
    const doc = state.docs[Number(target.dataset.index)];
    if (!doc) return;
    doc[target.dataset.docProp] = target.type === 'checkbox' ? target.checked : target.value;
  });
  container.querySelector('[data-add-doc]').addEventListener('click', () => {
    state.docs.push({ key: `doc_${state.docs.length + 1}`, label_en: 'Supporting document', label_ne: 'समर्थक कागजात', required: true });
    renderDocs();
  });

  const showError = (error) => {
    errorEl.innerHTML = alertBox(`${esc(errorMessage(error))}${errorList(error)}`, { tone: 'danger', raw: true });
    errorEl.hidden = false;
    errorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };
  container.querySelector('[data-save-service]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    errorEl.hidden = true;
    const val = (name) => { const el = container.querySelector(`[data-sf="${name}"]`); return el ? (el.type === 'checkbox' ? el.checked : el.value) : ''; };
    const wardIds = Array.from(container.querySelectorAll('[data-sv-wards] input:checked')).map((cb) => Number(cb.value));
    const payload = {
      code: (isNew ? val('code') : service.code).trim().toLowerCase(), name_en: val('name_en').trim(), name_ne: val('name_ne').trim(),
      description_en: val('description_en').trim(), description_ne: val('description_ne').trim(), category: val('category'),
      fee_amount: Number(val('fee_amount') || 0), requires_payment: Boolean(val('requires_payment')), requires_officer_approval: Boolean(val('requires_officer_approval')),
      sla_days: Number(val('sla_days') || 0), required_documents: state.docs.map((d) => ({ key: (d.key || '').trim(), label_en: (d.label_en || '').trim(), label_ne: (d.label_ne || '').trim(), required: Boolean(d.required) })),
      form_schema: builder.getSchema(), certificate_template_id: val('certificate_template_id') ? Number(val('certificate_template_id')) : null,
      ward_ids: wardIds, is_verified: Boolean(val('is_verified')),
    };
    if (!payload.name_en || !payload.name_ne) { showError({ detail: t('error.validation'), errors: { name_en: t('common.required') } }); return; }
    if (!/^[a-z][a-z0-9_]{1,59}$/.test(payload.code)) { showError({ detail: t('error.validation'), errors: { code: t('admin.code_hint') } }); return; }
    if (!wardIds.length) { showError({ detail: t('admin.select_wards') }); return; }
    if (!Number.isInteger(payload.sla_days) || payload.sla_days < 1 || payload.sla_days > 90) { showError({ detail: t('error.validation'), errors: { sla_days: '1-90' } }); return; }
    if (payload.requires_payment && payload.fee_amount <= 0) { showError({ detail: t('error.validation'), errors: { fee_amount: t('admin.fee_amount') } }); return; }
    setButtonLoading(btn, true, t('common.saving'));
    try {
      const saved = isNew
        ? await api('/admin/services', { method: 'POST', body: payload })
        : await api(`/admin/services/${service.id}`, { method: 'PATCH', body: payload });
      toast(t(isNew ? 'admin.service_created' : 'admin.service_saved'), 'success');
      ctx.navigate(`/admin/services/${saved.id}`, { replace: true });
    } catch (error) { setButtonLoading(btn, false); showError(error); }
  });

  return () => builder.destroy();
}

// ================================================================ certificate templates
const DEFAULT_TEMPLATE = `<!doctype html>
<html lang="ne"><head><meta charset="utf-8"><style>
  @page { size: A4; margin: 18mm; }
  body { font-family: "Noto Sans Devanagari", "Noto Sans", sans-serif; color: #111; line-height: 1.8; }
  .frame { border: 3px double #1d4ed8; padding: 28px 34px; border-radius: 8px; }
  h1 { text-align: center; font-size: 26px; margin: 0; color: #1d4ed8; }
  h2 { text-align: center; font-size: 20px; margin: 6px 0 22px; letter-spacing: 1px; }
  .meta { display: flex; justify-content: space-between; font-size: 12px; color: #444; }
  .body { font-size: 15px; margin: 26px 0; min-height: 150px; }
  .row { display: flex; justify-content: space-between; align-items: flex-end; margin-top: 46px; }
  .sign { text-align: center; font-size: 12px; min-width: 190px; }
  .sign img { max-height: 52px; display: block; margin: 0 auto 4px; }
  .qr { text-align: center; font-size: 10px; }
  .qr img { width: 96px; height: 96px; }
  .footer { margin-top: 20px; font-size: 10px; color: #555; text-align: center; border-top: 1px solid #ccc; padding-top: 8px; }
</style></head><body>
  <div class="frame">
    <div class="meta"><span>{{ municipality.name_ne }} · {{ municipality.district }}, {{ municipality.province }}</span><span>{{ certificate_no }}</span></div>
    <h1>{{ municipality.name_ne }}</h1>
    <h2>प्रमाणपत्र</h2>
    <p style="text-align:center;font-size:13px">यो प्रमाणपत्र <strong>{{ applicant_name_ne }}</strong> लाई {{ issued_at_bs }} मा प्रदान गरिएको हो।</p>
    <div class="body">{{ purpose }}</div>
    <div class="row">
      <div class="sign">{{ ward.signature_data_uri ? '<img src="{{ ward.signature_data_uri }}" alt="signature">' : '' }}{{ ward.chairperson_name_ne }}<br>वडा अध्यक्ष, वडा {{ ward.ward_number }}</div>
      <div class="qr"><img src="{{ qr_data_uri }}" alt="QR"><br>{{ verification_url }}</div>
    </div>
    <div class="footer">प्रमाणपत्र नम्बर: {{ certificate_no }} · ट्र्याकिङ कोड: {{ tracking_code }} · जाँच कोड: {{ verification_code }}</div>
  </div>
</body></html>`;

export async function renderAdminTemplates(container, ctx) {
  container.innerHTML = loadingBlock();
  let items = [];
  try { items = (await api('/admin/certificate-templates')).items || []; }
  catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.templates_title'), t('admin.templates_sub'), `<a class="btn" href="/admin/certificate-templates/new" data-link>${icon('plus')}${esc(t('admin.new_template'))}</a>`) + `<div class="card" data-templates-body></div>`;
  const body = container.querySelector('[data-templates-body]');
  function render() {
    const columns = [
      { key: 'name', label: t('admin.template_name'), render: (tpl) => `<div class="fw-600">${esc(tpl.name)}</div><div class="subtle text-xs">${esc(t('common.updated'))}: ${esc(formatDate(tpl.updated_at))}</div>` },
      { key: 'actions', label: '', className: 'text-right', render: (tpl) => `<div class="cell-actions"><a class="btn btn-secondary btn-sm" href="/admin/certificate-templates/${tpl.id}" data-link>${icon('edit')}${esc(t('common.edit'))}</a><button type="button" class="btn btn-ghost btn-sm" data-template-delete="${tpl.id}">${icon('trash')}${esc(t('common.delete'))}</button></div>` },
    ];
    body.innerHTML = '';
    body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ iconName: 'file', title: t('common.no_results'), action: { label: t('admin.new_template'), href: '/admin/certificate-templates/new' } }) }));
    body.querySelectorAll('[data-template-delete]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('common.delete'), message: t('admin.template_in_use'), confirmLabel: t('common.delete'), danger: true });
      if (!ok) return;
      setButtonLoading(btn, true);
      try {
        await api(`/admin/certificate-templates/${btn.dataset.templateDelete}`, { method: 'DELETE' });
        items = (await api('/admin/certificate-templates')).items || [];
        toast(t('common.saved_ok'), 'success'); render();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  render();
  return null;
}

export async function renderAdminTemplateEdit(container, ctx) {
  container.innerHTML = loadingBlock();
  const isNew = !ctx.params.id;
  let template = null; let services = []; let wards = [];
  try {
    const requests = [api('/admin/certificate-templates'), api('/public/services?municipality_id=' + encodeURIComponent(ctx.user.municipality_id || ''), { auth: false }), api('/admin/wards')];
    const results = await Promise.all(requests);
    const templates = results[0].items || []; services = results[1].items || []; wards = results[2].items || [];
    if (!isNew) {
      template = templates.find((x) => x.id === Number(ctx.params.id));
      if (!template) { container.innerHTML = failHtml({ detail: t('common.not_found') }); return null; }
    }
  } catch (error) { container.innerHTML = failHtml(error); return null; }
  if (isNew) template = { id: null, name: '', html_template: DEFAULT_TEMPLATE };
  const serviceId = ctx.query.get('service_id') || (services[0] ? services[0].id : '');
  const wardId = ctx.query.get('ward_id') || (wards[0] ? wards[0].id : '');

  container.innerHTML = `<div class="page-head"><div><h1>${esc(isNew ? t('admin.new_template') : t('admin.templates_title'))}</h1><p>${esc(t('admin.templates_sub'))}</p></div><div class="page-actions"><a class="btn btn-secondary" href="/admin/certificate-templates" data-link>${icon('arrowLeft')}${esc(t('common.back'))}</a><button type="button" class="btn" data-save-template>${icon('check')}${esc(t('common.save'))}</button></div></div>
    <div class="stack">
      <div data-template-error hidden></div>
      <div class="card card-pad stack">
        <div class="field mw-420"><label for="tpl-name">${esc(t('admin.template_name'))}<span class="req">*</span></label><input class="input" id="tpl-name" data-template-name value="${esc(template.name)}" maxlength="160"></div>
        <div class="row">
          <div class="field"><label for="tpl-service">${esc(t('common.service'))}</label><select class="select" id="tpl-service" data-preview-service><option value="">${esc(t('admin.preview_title'))}</option>${services.map((s) => `<option value="${s.id}" ${String(s.id) === String(serviceId) ? 'selected' : ''}>${esc(localizedName(s, 'name'))}</option>`).join('')}</select></div>
          <div class="field"><label for="tpl-ward">${esc(t('common.ward'))}</label><select class="select" id="tpl-ward" data-preview-ward>${wards.map((w) => `<option value="${w.id}" ${String(w.id) === String(wardId) ? 'selected' : ''}>${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(localizedName(w, 'name'))}</option>`).join('')}</select></div>
        </div>
      </div>
      <div class="card card-pad" data-template-editor></div>
    </div>`;
  const errorEl = container.querySelector('[data-template-error]');
  const serviceSelect = container.querySelector('[data-preview-service]');
  const wardSelect = container.querySelector('[data-preview-ward]');
  const previewRequest = async (html) => {
    const result = await api('/admin/certificate-templates/preview', { method: 'POST', body: { html_template: html, service_id: serviceSelect.value ? Number(serviceSelect.value) : null, ward_id: wardSelect.value ? Number(wardSelect.value) : null } });
    return result.html;
  };
  const editor = mountTemplateEditor(container.querySelector('[data-template-editor]'), { html: template.html_template, onPreview: previewRequest });
  serviceSelect.addEventListener('change', () => editor.refreshPreview());
  wardSelect.addEventListener('change', () => editor.refreshPreview());
  container.querySelector('[data-save-template]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    errorEl.hidden = true;
    const name = container.querySelector('[data-template-name]').value.trim();
    const html = editor.getHtml();
    const showError = (error) => { errorEl.innerHTML = alertBox(`${esc(errorMessage(error))}${errorList(error)}`, { tone: 'danger', raw: true }); errorEl.hidden = false; errorEl.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); };
    if (name.length < 2) { showError({ detail: t('error.validation'), errors: { name: t('common.required') } }); return; }
    if (html.length < 20) { showError({ detail: t('error.validation'), errors: { html_template: t('common.required') } }); return; }
    setButtonLoading(btn, true, t('common.saving'));
    try {
      if (isNew) await api('/admin/certificate-templates', { method: 'POST', body: { name, html_template: html } });
      else await api(`/admin/certificate-templates/${template.id}`, { method: 'PUT', body: { name, html_template: html } });
      toast(t(isNew ? 'admin.template_created' : 'admin.template_saved'), 'success');
      ctx.navigate('/admin/certificate-templates', { replace: true });
    } catch (error) { setButtonLoading(btn, false); showError(error); }
  });
  return () => editor.destroy();
}

// ================================================================ wards
export async function renderAdminWards(container, ctx) {
  container.innerHTML = loadingBlock();
  let wards = [];
  try { wards = (await api('/admin/wards')).items || []; } catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.wards_title'), t('admin.wards_sub'), `<button type="button" class="btn" data-add-ward>${icon('plus')}${esc(t('admin.add_ward'))}</button>`) + `<div class="stack" data-wards-body></div>`;
  const body = container.querySelector('[data-wards-body]');
  const load = async () => { wards = (await api('/admin/wards')).items || []; render(); };

  function wardForm(ward = null) {
    return `<div class="form-grid-2">
      <div class="field"><label>${esc(t('admin.ward_number'))}<span class="req">*</span></label><input class="input" type="number" name="ward_number" min="1" max="99" value="${esc(ward ? ward.ward_number : '')}" ${ward ? 'disabled' : ''} required></div>
      <div class="field"><label>${esc(t('admin.chairperson'))}</label><input class="input" name="chairperson_name_ne" value="${esc(ward ? ward.chairperson_name_ne : '')}" maxlength="120"></div>
      <div class="field"><label>${esc(t('admin.ward_name_en'))}<span class="req">*</span></label><input class="input" name="name_en" value="${esc(ward ? ward.name_en : '')}" required maxlength="120" ${ward ? '' : `placeholder="Ward ${esc(ward ? '' : '1')}"`}></div>
      <div class="field"><label>${esc(t('admin.ward_name_ne'))}<span class="req">*</span></label><input class="input" name="name_ne" value="${esc(ward ? ward.name_ne : '')}" required maxlength="120"></div>
    </div>`;
  }

  function openWardModal(ward = null) {
    formModal({
      title: ward ? `${t('common.edit')} — ${localizedName(ward, 'name')}` : t('admin.add_ward'),
      bodyHtml: wardForm(ward), submitLabel: t('common.save'),
      onSubmit: async (values) => {
        const payload = { name_en: values.name_en.trim(), name_ne: values.name_ne.trim(), chairperson_name_ne: (values.chairperson_name_ne || '').trim() };
        if (!ward) payload.ward_number = Number(values.ward_number);
        if (!payload.name_en || !payload.name_ne) throw new ApiError(422, { code: 'VALIDATION_ERROR', detail: t('error.validation') });
        if (!ward) await api('/admin/wards', { method: 'POST', body: payload });
        else await api(`/admin/wards/${ward.id}`, { method: 'PATCH', body: payload });
        toast(t('admin.ward_saved'), 'success');
        await load();
      },
    });
  }
  function openWardEditor(ward) {
    const wrap = document.createElement('div');
    wrap.className = 'stack';
    wrap.innerHTML = `<div data-modal-error hidden></div>${wardForm(ward)}`;
    const form = wrap;
    let keep = openModal({
      title: `${t('common.edit')} — ${localizedName(ward, 'name')}`, body: wrap,
      actions: [
        { label: t('common.cancel'), variant: 'secondary' },
        { label: t('common.save'), closeOnClick: false, onClick: async () => {
          const err = wrap.querySelector('[data-modal-error]');
          const nameEn = wrap.querySelector('[name="name_en"]').value.trim();
          const nameNe = wrap.querySelector('[name="name_ne"]').value.trim();
          const chair = wrap.querySelector('[name="chairperson_name_ne"]').value.trim();
          if (!nameEn || !nameNe) { err.innerHTML = alertBox(t('error.validation'), { tone: 'danger' }); err.hidden = false; return; }
          try {
            await api(`/admin/wards/${ward.id}`, { method: 'PATCH', body: { name_en: nameEn, name_ne: nameNe, chairperson_name_ne: chair } });
            closeModal(true); toast(t('admin.ward_saved'), 'success'); await load();
          } catch (error) { err.innerHTML = alertBox(errorMessage(error), { tone: 'danger' }); err.hidden = false; }
        } },
      ],
    });
    void keep;
  }

  function render() {
    body.innerHTML = wards.length ? wards.map((w) => `<section class="card card-pad stack" data-ward="${w.id}">
        <div class="row-between"><div class="row"><span class="brand-mark" style="border-radius:50%;font-weight:700">${esc(formatDigits(w.ward_number))}</span><div><h3>${esc(localizedName(w, 'name'))}</h3><div class="subtle text-xs">${esc(w.name_en)} · ${esc(w.name_ne)}</div></div></div>
          <div class="row">${w.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>`}${w.has_signature ? `<span class="badge" data-status="SUBMITTED">${esc(t('admin.signature'))}</span>` : ''}</div></div>
        <dl class="summary-list"><div class="summary-row"><dt>${esc(t('admin.chairperson'))}</dt><dd>${esc(w.chairperson_name_ne || '—')}</dd></div></dl>
        <div class="row">
          <button type="button" class="btn btn-secondary btn-sm" data-ward-edit="${w.id}">${icon('edit')}${esc(t('common.edit'))}</button>
          <label class="btn btn-secondary btn-sm"><input type="file" accept="image/png,image/jpeg" data-ward-signature="${w.id}" class="sr-only">${icon('signature')}${esc(t('admin.upload_signature'))}</label>
          ${w.is_active ? `<button type="button" class="btn btn-ghost btn-sm" data-ward-toggle="${w.id}" data-active="false">${esc(t('admin.deactivate'))}</button>` : `<button type="button" class="btn btn-ghost btn-sm" data-ward-toggle="${w.id}" data-active="true">${esc(t('admin.activate'))}</button>`}
          <button type="button" class="btn btn-ghost btn-sm" data-ward-delete="${w.id}">${icon('trash')}${esc(t('common.delete'))}</button>
        </div>
        <p class="field-help">${esc(t('admin.signature_hint'))}</p>
      </section>`).join('') : `<div class="card">${emptyState({ iconName: 'mapPin', title: t('common.no_results'), actionLabel: t('admin.add_ward') })}</div>`;
    body.querySelectorAll('[data-ward-edit]').forEach((btn) => btn.addEventListener('click', () => {
      const ward = wards.find((w) => w.id === Number(btn.dataset.wardEdit)); if (ward) openWardEditor(ward);
    }));
    body.querySelectorAll('[data-ward-signature]').forEach((input) => input.addEventListener('change', async () => {
      const file = input.files && input.files[0]; if (!file) return;
      const form = new FormData(); form.append('file', file);
      try { await apiUpload(`/admin/wards/${input.dataset.wardSignature}/signature`, form); toast(t('admin.ward_saved'), 'success'); await load(); }
      catch (error) { toast(errorMessage(error), 'danger'); }
      finally { input.value = ''; }
    }));
    body.querySelectorAll('[data-ward-toggle]').forEach((btn) => btn.addEventListener('click', async () => {
      setButtonLoading(btn, true);
      try {
        await api(`/admin/wards/${btn.dataset.wardToggle}`, { method: 'PATCH', body: { is_active: btn.dataset.active === 'true' } });
        toast(t('admin.ward_saved'), 'success'); await load();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
    body.querySelectorAll('[data-ward-delete]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('common.delete'), message: t('admin.delete_confirm'), confirmLabel: t('common.delete'), danger: true });
      if (!ok) return;
      setButtonLoading(btn, true);
      try {
        const result = await api(`/admin/wards/${btn.dataset.wardDelete}`, { method: 'DELETE' });
        toast(result.code === 'WARD_DEACTIVATED' ? t('admin.ward_deactivated') : t('admin.ward_deleted'), 'success'); await load();
      } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  container.querySelector('[data-add-ward]').addEventListener('click', () => openWardModal());
  render();
  return null;
}

// ================================================================ users
export async function renderAdminUsers(container, ctx) {
  container.innerHTML = loadingBlock();
  let users = []; let wards = [];
  const load = async () => {
    const [u, w] = await Promise.all([api('/admin/users'), api('/admin/wards')]);
    users = u.items || []; wards = w.items || [];
  };
  try { await load(); } catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.users_title'), t('admin.users_sub'), `<button type="button" class="btn" data-invite-user>${icon('plus')}${esc(t('admin.invite_user'))}</button>`) + `<div class="card" data-users-body></div>`;
  const body = container.querySelector('[data-users-body]');

  function roleSelect(selected = 'ward_clerk') {
    return ['ward_clerk', 'ward_officer', 'municipality_admin'].map((r) => `<option value="${r}" ${r === selected ? 'selected' : ''}>${esc(t(`role.${r}`))}</option>`).join('');
  }
  function openInvite() {
    formModal({
      title: t('admin.invite_user'),
      bodyHtml: `<div class="form-grid-2">
        <div class="field"><label>${esc(t('admin.user_name'))} (EN)<span class="req">*</span></label><input class="input" name="full_name_en" required maxlength="160"></div>
        <div class="field"><label>${esc(t('admin.user_name'))} (नेपाली)</label><input class="input" name="full_name_ne" maxlength="160"></div>
        <div class="field"><label>${esc(t('admin.user_email'))}<span class="req">*</span></label><input class="input" type="email" name="email" required></div>
        <div class="field"><label>${esc(t('auth.phone'))}</label><input class="input" type="tel" name="phone" maxlength="20" placeholder="98XXXXXXXX"></div>
        <div class="field"><label>${esc(t('admin.user_role'))}</label><select class="select" name="role">${roleSelect()}</select></div>
        <div class="field"><label>${esc(t('admin.user_ward'))}</label><select class="select" name="ward_id"><option value="">${esc(t('common.none'))}</option>${wards.filter((w) => w.is_active).map((w) => `<option value="${w.id}">${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(localizedName(w, 'name'))}</option>`).join('')}</select><span class="field-help">${esc(t('admin.users_sub'))}</span></div>
      </div>`,
      submitLabel: t('admin.invite_user'),
      onSubmit: async (values) => {
        const payload = { email: values.email.trim(), full_name_en: values.full_name_en.trim(), full_name_ne: values.full_name_ne.trim(), phone: (values.phone || '').trim(), role: values.role, preferred_language: getLang() };
        if (['ward_clerk', 'ward_officer'].includes(values.role)) {
          if (!values.ward_id) throw new ApiError(422, { code: 'VALIDATION_ERROR', detail: t('admin.user_ward'), errors: { ward_id: t('common.required') } });
          payload.ward_id = Number(values.ward_id);
        }
        const result = await api('/admin/users', { method: 'POST', body: payload });
        await load(); render();
        toast(t('admin.invite_sent'), 'success');
        showSecret(t('auth.temp_password_title'), t('admin.temp_password'), result.temporary_password);
      },
    });
  }
  function openEdit(user) {
    const isWardRole = ['ward_clerk', 'ward_officer'].includes(user.role);
    formModal({
      title: `${t('common.edit')} — ${user.full_name_en}`,
      bodyHtml: `<div class="form-grid-2">
        <div class="field"><label>${esc(t('admin.user_name'))} (EN)<span class="req">*</span></label><input class="input" name="full_name_en" value="${esc(user.full_name_en)}" required maxlength="160"></div>
        <div class="field"><label>${esc(t('admin.user_name'))} (नेपाली)</label><input class="input" name="full_name_ne" value="${esc(user.full_name_ne || '')}" maxlength="160"></div>
        ${isWardRole ? `<div class="field"><label>${esc(t('admin.user_ward'))}</label><select class="select" name="ward_id">${wards.filter((w) => w.is_active || w.id === user.ward_id).map((w) => `<option value="${w.id}" ${w.id === user.ward_id ? 'selected' : ''}>${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(localizedName(w, 'name'))}</option>`).join('')}</select></div>` : `<div class="field"><span class="field-label">${esc(t('admin.user_role'))}</span><span class="pill">${esc(t(`role.${user.role}`))}</span></div>`}
      </div>`,
      submitLabel: t('common.save'),
      onSubmit: async (values) => {
        const payload = { full_name_en: values.full_name_en.trim(), full_name_ne: (values.full_name_ne || '').trim() };
        if (isWardRole) {
          if (!values.ward_id) throw new ApiError(422, { code: 'VALIDATION_ERROR', detail: t('admin.user_ward') });
          payload.ward_id = Number(values.ward_id);
        }
        await api(`/admin/users/${user.id}`, { method: 'PATCH', body: payload });
        toast(t('admin.user_updated'), 'success'); await load(); render();
      },
    });
  }
  function openResetPassword(user) {
    formModal({
      title: t('admin.reset_password'), bodyHtml: `<p class="muted text-sm">${esc(user.email)}</p><div class="field"><label>${esc(t('admin.new_temp_password'))}<span class="req">*</span></label><input class="input" type="text" name="new_password" minlength="10" maxlength="128" required autocomplete="off"></div><p class="field-help">${esc(t('auth.password_hint'))}</p>`,
      submitLabel: t('admin.reset_password'),
      onSubmit: async (values) => {
        if (!values.new_password || values.new_password.length < 10) throw new ApiError(422, { code: 'VALIDATION_ERROR', detail: t('auth.password_hint') });
        await api(`/admin/users/${user.id}/reset-password`, { method: 'POST', body: { new_password: values.new_password } });
        toast(t('admin.user_updated'), 'success');
      },
    });
  }

  function render() {
    const columns = [
      { key: 'name', label: t('admin.user_name'), render: (u) => `<div class="fw-600">${esc(getLang() === 'ne' ? (u.full_name_ne || u.full_name_en) : u.full_name_en)}</div><div class="subtle text-xs break-word">${esc(u.email)}</div>` },
      { key: 'role', label: t('admin.user_role'), render: (u) => `<span class="pill">${esc(t(`role.${u.role}`))}</span>${u.ward ? `<div class="subtle text-xs mt-2">${esc(t('common.ward'))} ${esc(formatDigits(u.ward.ward_number))}</div>` : ''}` },
      { key: 'status', label: t('common.status'), render: (u) => `<div class="row">${u.is_active ? `<span class="badge" data-status="APPROVED">${esc(t('common.active'))}</span>` : `<span class="badge" data-status="CANCELLED">${esc(t('common.inactive'))}</span>`}${u.totp_enabled ? `<span class="badge" data-status="SUBMITTED">2FA</span>` : ''}</div>` },
      { key: 'actions', label: '', className: 'text-right', render: (u) => `<div class="cell-actions"><button type="button" class="btn btn-secondary btn-sm" data-user-edit="${u.id}">${icon('edit')}${esc(t('common.edit'))}</button><button type="button" class="btn btn-ghost btn-sm" data-user-resetpw="${u.id}">${icon('key')}${esc(t('admin.reset_password'))}</button>${u.totp_enabled ? `<button type="button" class="btn btn-ghost btn-sm" data-user-reset2fa="${u.id}">${esc(t('admin.reset_2fa'))}</button>` : ''}<button type="button" class="btn btn-ghost btn-sm" data-user-toggle="${u.id}" data-active="${u.is_active ? 'false' : 'true'}">${esc(u.is_active ? t('admin.deactivate_user') : t('admin.activate_user'))}</button></div>` },
    ];
    body.innerHTML = '';
    body.appendChild(dataTable({ columns, rows: users, emptyHtml: emptyState({ iconName: 'users', title: t('common.no_results') }) }));
    body.querySelectorAll('[data-user-edit]').forEach((btn) => btn.addEventListener('click', () => { const user = users.find((u) => u.id === Number(btn.dataset.userEdit)); if (user) openEdit(user); }));
    body.querySelectorAll('[data-user-resetpw]').forEach((btn) => btn.addEventListener('click', () => { const user = users.find((u) => u.id === Number(btn.dataset.userResetpw)); if (user) openResetPassword(user); }));
    body.querySelectorAll('[data-user-reset2fa]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('admin.reset_2fa'), message: t('admin.user_updated'), confirmLabel: t('admin.reset_2fa') });
      if (!ok) return;
      setButtonLoading(btn, true);
      try { await api(`/admin/users/${btn.dataset.userReset2fa}/reset-2fa`, { method: 'POST' }); toast(t('admin.user_updated'), 'success'); await load(); render(); }
      catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
    body.querySelectorAll('[data-user-toggle]').forEach((btn) => btn.addEventListener('click', async () => {
      setButtonLoading(btn, true);
      try { await api(`/admin/users/${btn.dataset.userToggle}`, { method: 'PATCH', body: { is_active: btn.dataset.active === 'true' } }); toast(t('admin.user_updated'), 'success'); await load(); render(); }
      catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  container.querySelector('[data-invite-user]').addEventListener('click', openInvite);
  render();
  return null;
}

// ================================================================ holidays
export async function renderAdminHolidays(container, ctx) {
  container.innerHTML = loadingBlock();
  let items = [];
  try { items = (await api('/admin/holidays')).items || []; } catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.holidays_title'), t('admin.holidays_sub'), `<button type="button" class="btn" data-add-holiday>${icon('plus')}${esc(t('admin.add_holiday'))}</button>`) + `<div class="card" data-holidays-body></div>`;
  const body = container.querySelector('[data-holidays-body]');
  const load = async () => { items = (await api('/admin/holidays')).items || []; render(); };
  let picker = null;

  function bsLabel(bs) {
    const [y, m, d] = String(bs).split('-').map(Number);
    if (!y || !m || !d) return bs;
    const months = getLang() === 'ne' ? BS_MONTHS_NE : BS_MONTHS_EN;
    const text = getLang() === 'ne' ? `${y} ${months[m - 1]} ${d} गते` : `${d} ${months[m - 1]} ${y} BS`;
    return formatDigits(text);
  }
  function openAdd() {
    const wrap = document.createElement('div');
    wrap.className = 'stack';
    wrap.innerHTML = `<div data-modal-error hidden></div>
      <div class="stack-sm"><label class="field-label" for="holiday-date">${esc(t('admin.holiday_date_bs'))}<span class="req">*</span></label><div data-bsdp-slot></div><span class="field-help">${esc(t('admin.holiday_date_bs'))}</span></div>
      <div class="field"><label for="holiday-ne">${esc(t('admin.holiday_name_ne'))}<span class="req">*</span></label><input class="input" id="holiday-ne" name="name_ne" maxlength="120"></div>
      <div class="field"><label for="holiday-en">${esc(t('admin.holiday_name_en'))}<span class="req">*</span></label><input class="input" id="holiday-en" name="name_en" maxlength="120"></div>`;
    picker = createBsDatePicker({ id: 'holiday-date', required: true, ariaLabel: t('admin.holiday_date_bs') });
    wrap.querySelector('[data-bsdp-slot]').replaceWith(picker.el);
    openModal({
      title: t('admin.add_holiday'), body: wrap,
      onClose: () => { try { picker?.destroy(); } catch { /* ignore */ } picker = null; },
      actions: [
        { label: t('common.cancel'), variant: 'secondary' },
        { label: t('common.save'), closeOnClick: false, onClick: async () => {
          const err = wrap.querySelector('[data-modal-error]');
          const show = (message) => { err.innerHTML = alertBox(message, { tone: 'danger' }); err.hidden = false; };
          const dateBs = picker ? picker.getValue() : '';
          const nameNe = wrap.querySelector('[name="name_ne"]').value.trim();
          const nameEn = wrap.querySelector('[name="name_en"]').value.trim();
          if (!dateBs) { show(t('admin.holiday_date_bs')); return; }
          if (!nameNe || !nameEn) { show(t('error.validation')); return; }
          try {
            await api('/admin/holidays', { method: 'POST', body: { date_bs: dateBs, name_ne: nameNe, name_en: nameEn } });
            closeModal(true); toast(t('admin.holiday_saved'), 'success'); await load();
          } catch (error) { show(errorMessage(error)); }
        } },
      ],
    });
  }
  function render() {
    const columns = [
      { key: 'date', label: t('admin.holiday_date_bs'), render: (h) => `<div class="fw-600">${esc(bsLabel(h.date_bs))}</div><div class="subtle text-xs mono">${esc(h.date_bs)}</div>` },
      { key: 'ad', label: t('common.date'), render: (h) => esc(formatDate(h.date_ad)) },
      { key: 'name', label: t('admin.holiday_name_ne'), render: (h) => `<div>${esc(getLang() === 'ne' ? h.name_ne : h.name_en)}</div>${getLang() === 'ne' && h.name_en ? `<div class="subtle text-xs">${esc(h.name_en)}</div>` : ''}` },
      { key: 'actions', label: '', className: 'text-right', render: (h) => `<button type="button" class="btn btn-ghost btn-sm" data-holiday-delete="${h.id}">${icon('trash')}${esc(t('common.delete'))}</button>` },
    ];
    body.innerHTML = '';
    body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ iconName: 'calendar', title: t('common.no_results') }) }));
    body.querySelectorAll('[data-holiday-delete]').forEach((btn) => btn.addEventListener('click', async () => {
      const ok = await confirmDialog({ title: t('common.delete'), message: t('admin.holiday_deleted') + '?', confirmLabel: t('common.delete'), danger: true });
      if (!ok) return;
      setButtonLoading(btn, true);
      try { await api(`/admin/holidays/${btn.dataset.holidayDelete}`, { method: 'DELETE' }); toast(t('admin.holiday_deleted'), 'success'); await load(); }
      catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
    }));
  }
  container.querySelector('[data-add-holiday]').addEventListener('click', openAdd);
  render();
  return null;
}

// ================================================================ branding
export async function renderAdminBranding(container, ctx) {
  container.innerHTML = loadingBlock();
  let branding;
  try { branding = await api('/admin/branding'); } catch (error) { container.innerHTML = failHtml(error); return null; }
  const color = /^#[0-9a-fA-F]{6}$/.test(branding.primary_color) ? branding.primary_color.toLowerCase() : '#1d4ed8';
  container.innerHTML = head(t('admin.branding_title'), t('admin.branding_sub')) + `<div class="grid-sidebar">
    <form class="card card-pad stack" data-branding-form>
      <div data-branding-error hidden></div>
      <div class="form-grid-2">
        <div class="field"><label for="br-name-en">${esc(t('super.muni_name_en'))}<span class="req">*</span></label><input class="input" id="br-name-en" name="name_en" value="${esc(branding.name_en)}" required maxlength="160"></div>
        <div class="field"><label for="br-name-ne">${esc(t('super.muni_name_ne'))}<span class="req">*</span></label><input class="input" id="br-name-ne" name="name_ne" value="${esc(branding.name_ne)}" required maxlength="160"></div>
        <div class="field"><label for="br-district">${esc(t('super.district'))}<span class="req">*</span></label><input class="input" id="br-district" name="district" value="${esc(branding.district)}" required maxlength="80"></div>
        <div class="field"><label for="br-province">${esc(t('super.province'))}<span class="req">*</span></label><input class="input" id="br-province" name="province" value="${esc(branding.province)}" required maxlength="80"></div>
        <div class="field"><label for="br-color">${esc(t('admin.primary_color'))}</label><input class="input" type="color" id="br-color" name="primary_color" value="${esc(color)}"></div>
        <div class="field"><label for="br-hours">${esc(t('admin.office_hours'))}</label><input class="input" id="br-hours" name="office_hours" value="${esc(branding.office_hours || '')}" maxlength="255"></div>
        <div class="field"><label for="br-email">${esc(t('super.contact_email'))}</label><input class="input" type="email" id="br-email" name="contact_email" value="${esc(branding.contact_email || '')}"></div>
        <div class="field"><label for="br-phone">${esc(t('admin.contact_phone'))}</label><input class="input" id="br-phone" name="contact_phone" value="${esc(branding.contact_phone || '')}" maxlength="40"></div>
      </div>
      <div class="field"><label for="br-address">${esc(t('admin.address'))}</label><input class="input" id="br-address" name="address" value="${esc(branding.address || '')}" maxlength="255"></div>
      <div class="form-actions"><button type="submit" class="btn btn-lg">${icon('check')}${esc(t('common.save'))}</button></div>
    </form>
    <aside class="stack">
      <section class="card card-pad stack">
        <h2>${esc(t('admin.logo'))}</h2>
        <div class="panel text-center" data-logo-preview>${branding.logo_url ? `<img src="${esc(branding.logo_url)}" alt="${esc(t('admin.logo'))}" class="center-block" style="max-height:120px;max-width:100%">` : `<div class="empty-icon center-block" aria-hidden="true">${icon('building')}</div>`}</div>
        <label class="btn btn-secondary w-full"><input type="file" accept="image/png,image/jpeg" class="sr-only" data-logo-input>${icon('upload')}${esc(t('admin.upload_logo'))}</label>
        <p class="field-help">${esc(t('admin.signature_hint'))}</p>
      </section>
      <section class="panel stack-sm"><h3>${esc(t('admin.primary_color'))}</h3><div class="row"><span class="brand-mark" data-color-preview aria-hidden="true">${icon('palette')}</span><code data-color-value>${esc(color)}</code></div></section>
    </aside>
  </div>`;
  const form = container.querySelector('[data-branding-form]');
  const errorEl = container.querySelector('[data-branding-error]');
  const colorInput = form.primary_color;
  const preview = container.querySelector('[data-color-preview]');
  const colorValue = container.querySelector('[data-color-value]');
  colorInput.addEventListener('input', () => {
    preview.style.background = colorInput.value;
    colorValue.textContent = colorInput.value;
    document.documentElement.style.setProperty('--primary', colorInput.value);
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorEl.hidden = true;
    const values = Object.fromEntries(new FormData(form).entries());
    const payload = {
      name_en: values.name_en.trim(), name_ne: values.name_ne.trim(), district: values.district.trim(), province: values.province.trim(),
      primary_color: values.primary_color, address: values.address.trim(), contact_email: values.contact_email.trim() || null,
      contact_phone: values.contact_phone.trim(), office_hours: values.office_hours.trim(),
    };
    if (!payload.name_en || !payload.name_ne || !payload.district || !payload.province) { errorEl.innerHTML = alertBox(t('error.validation'), { tone: 'danger' }); errorEl.hidden = false; return; }
    const btn = form.querySelector('button[type="submit"]'); setButtonLoading(btn, true, t('common.saving'));
    try {
      branding = await api('/admin/branding', { method: 'PUT', body: payload });
      toast(t('admin.branding_saved'), 'success');
      ctx.refreshChrome?.();
    } catch (error) { setButtonLoading(btn, false); errorEl.innerHTML = alertBox(errorMessage(error), { tone: 'danger' }); errorEl.hidden = false; }
  });
  const logoInput = container.querySelector('[data-logo-input]');
  logoInput.addEventListener('change', async () => {
    const file = logoInput.files && logoInput.files[0]; if (!file) return;
    const data = new FormData(); data.append('file', file);
    try {
      const res = await apiUpload('/admin/branding/logo', data);
      const previewEl = container.querySelector('[data-logo-preview]');
      previewEl.innerHTML = `<img src="${esc(res.logo_url)}?t=${Date.now()}" alt="${esc(t('admin.logo'))}" class="center-block mw-logo">`;
      toast(t('admin.branding_saved'), 'success');
    } catch (error) { toast(errorMessage(error), 'danger'); }
    finally { logoInput.value = ''; }
  });
  return () => { ctx.refreshChrome?.(); };
}

// ================================================================ notification templates
export async function renderAdminNotificationTemplates(container, ctx) {
  container.innerHTML = loadingBlock();
  let data;
  try { data = await api('/admin/notification-templates'); } catch (error) { container.innerHTML = failHtml(error); return null; }
  container.innerHTML = head(t('admin.notif_templates_title'), t('admin.notif_templates_sub')) + `<div class="stack">
    <div class="panel subtle text-sm">${esc(t('admin.template_variables'))}</div>
    <div class="stack" data-nt-list></div></div>`;
  const list = container.querySelector('[data-nt-list]');
  list.innerHTML = (data.items || []).map((tpl) => `<section class="card card-pad stack" data-nt="${tpl.id ?? ''}">
      <div class="row-between"><div class="row">${statusBadge(tpl.status)}<span class="pill">${esc(t(`admin.${tpl.channel || 'in_app'}`) === `admin.${tpl.channel || 'in_app'}` ? t('admin.in_app') : t(`admin.${tpl.channel}`))}</span>${tpl.id ? '' : `<span class="badge" data-status="DRAFT">${esc(t('common.none'))}</span>`}</div><button type="button" class="btn btn-sm" data-save-nt ${tpl.id ? '' : 'disabled'}>${icon('check')}${esc(t('common.save'))}</button></div>
      <div class="form-grid-2">
        <div class="field"><label>${esc(t('admin.body_en'))}</label><textarea class="textarea" data-nt-en data-original="${esc(tpl.body_en)}" maxlength="4000">${esc(tpl.body_en)}</textarea></div>
        <div class="field"><label>${esc(t('admin.body_ne'))}</label><textarea class="textarea" data-nt-ne data-original="${esc(tpl.body_ne)}" maxlength="4000">${esc(tpl.body_ne)}</textarea></div>
      </div>
    </section>`).join('');
  list.querySelectorAll('[data-save-nt]').forEach((btn) => btn.addEventListener('click', async () => {
    const card = btn.closest('[data-nt]');
    const bodyEn = card.querySelector('[data-nt-en]').value.trim();
    const bodyNe = card.querySelector('[data-nt-ne]').value.trim();
    const status = (data.items || []).find((x) => String(x.id) === card.dataset.nt)?.status;
    if (!bodyEn || !bodyNe) { toast(t('error.validation'), 'danger'); return; }
    setButtonLoading(btn, true);
    try {
      await api(`/admin/notification-templates/${card.dataset.nt}`, { method: 'PUT', body: { status, channel: 'in_app', body_en: bodyEn, body_ne: bodyNe } });
      toast(t('admin.notif_template_saved'), 'success');
    } catch (error) { setButtonLoading(btn, false); toast(errorMessage(error), 'danger'); }
  }));
  return null;
}

// ================================================================ audit logs
export async function renderAdminAudit(container, ctx) {
  const initial = currentQuery();
  const state = { action: initial.get('action') || '', entity: initial.get('entity') || '', date_from: initial.get('date_from') || '', date_to: initial.get('date_to') || '', page: Math.max(1, Number(initial.get('page') || 1)), page_size: 25 };
  const ENTITIES = ['request', 'service', 'user', 'municipality', 'ward', 'payment', 'certificate', 'certificate_template', 'notification_template', 'holiday', 'report', 'audit_log', 'feedback'];
  container.innerHTML = head(t('admin.audit_title'), t('admin.audit_sub'), `<button type="button" class="btn btn-secondary" data-audit-export>${icon('download')}${esc(t('admin.export_csv'))}</button>`) + `<div class="card">
    <div class="table-toolbar">
      <div class="field"><label for="au-action">${esc(t('admin.audit_action'))}</label><input class="input" id="au-action" data-au="action" value="${esc(state.action)}" placeholder="request.transition"></div>
      <div class="field"><label for="au-entity">${esc(t('admin.audit_entity'))}</label><select class="select" id="au-entity" data-au="entity"><option value="">${esc(t('common.all'))}</option>${ENTITIES.map((e) => `<option value="${e}" ${state.entity === e ? 'selected' : ''}>${e}</option>`).join('')}</select></div>
      <div class="field"><label for="au-from">${esc(t('admin.date_from'))}</label><input class="input" type="date" id="au-from" data-au="date_from" value="${esc(state.date_from)}"></div>
      <div class="field"><label for="au-to">${esc(t('admin.date_to'))}</label><input class="input" type="date" id="au-to" data-au="date_to" value="${esc(state.date_to)}"></div>
      <div class="field" style="flex:0 1 auto"><button type="button" class="btn" data-audit-apply>${esc(t('admin.filter_apply'))}</button></div>
    </div>
    <div data-audit-body>${loadingBlock()}</div></div>`;
  const body = container.querySelector('[data-audit-body]');
  const params = () => ({ action: state.action || undefined, entity: state.entity || undefined, date_from: state.date_from || undefined, date_to: state.date_to || undefined });
  async function load() {
    body.innerHTML = loadingBlock();
    try { window.history.replaceState({}, '', `/admin/audit-logs${qs({ ...params(), page: state.page > 1 ? state.page : undefined })}`); } catch { /* ignore */ }
    try {
      const data = await api(`/admin/audit-logs${qs({ ...params(), page: state.page, page_size: state.page_size })}`);
      const items = data.items || [];
      const columns = [
        { key: 'when', label: t('admin.audit_when'), render: (r) => `<span class="nowrap text-xs">${esc(formatDateTime(r.created_at))}</span>` },
        { key: 'actor', label: t('admin.audit_actor'), render: (r) => `<span class="text-sm">${esc(r.user_name || (r.user_id ? `#${r.user_id}` : '—'))}</span>` },
        { key: 'action', label: t('admin.audit_action'), render: (r) => `<code class="text-xs">${esc(r.action)}</code>` },
        { key: 'entity', label: t('admin.audit_entity'), render: (r) => `<span class="text-xs">${esc(r.entity || '—')}${r.entity_id ? ` #${esc(r.entity_id)}` : ''}</span>` },
        { key: 'ip', label: t('admin.audit_ip'), render: (r) => `<span class="mono text-xs">${esc(r.ip_address || '—')}</span>` },
        { key: 'detail', label: t('admin.audit_detail'), render: (r) => r.details && Object.keys(r.details).length ? `<details><summary class="text-xs">${esc(JSON.stringify(r.details).slice(0, 48))}…</summary><pre class="text-xs">${esc(JSON.stringify(r.details, null, 2))}</pre></details>` : '—' },
      ];
      body.innerHTML = '';
      body.appendChild(dataTable({ columns, rows: items, emptyHtml: emptyState({ iconName: 'shield', title: t('common.no_results') }) }));
      body.appendChild(pagination({ page: data.page, pageSize: data.page_size, total: data.total, onPage: (p) => { state.page = p; load(); } }));
    } catch (error) { body.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) }); }
  }
  container.querySelector('[data-audit-apply]').addEventListener('click', () => {
    container.querySelectorAll('[data-au]').forEach((el) => { state[el.dataset.au] = el.value.trim(); });
    state.page = 1; load();
  });
  container.querySelectorAll('[data-au]').forEach((el) => { if (el.tagName === 'SELECT') el.addEventListener('change', () => container.querySelector('[data-audit-apply]').click()); });
  container.querySelector('[data-audit-export]').addEventListener('click', async (event) => {
    const btn = event.currentTarget; setButtonLoading(btn, true);
    try { await apiDownload(`/admin/audit-logs/export${qs(params())}`, 'sewa-audit-logs.csv'); }
    catch (error) { toast(errorMessage(error), 'danger'); }
    finally { setButtonLoading(btn, false); }
  });
  await load();
  return null;
}

// ================================================================ reports
export async function renderAdminReports(container, ctx) {
  container.innerHTML = head(t('admin.reports_title'), t('admin.reports_sub'), `
    <button type="button" class="btn btn-secondary" data-export-report="csv">${icon('download')}${esc(t('admin.report_export_csv'))}</button>
    <button type="button" class="btn btn-secondary" data-export-report="xlsx">${icon('download')}${esc(t('admin.report_export_xlsx'))}</button>`) + `
    <div class="stack">
      <div class="card card-pad stack">
        <div class="row">
          <div class="field mw-220"><label for="rp-mode">${esc(t('admin.report_period'))}</label><select class="select" id="rp-mode" data-rp-mode>
            <option value="all">${esc(t('admin.all_fy'))}</option>
            <option value="fy">${esc(t('admin.fiscal_year'))}</option>
            <option value="ad">${esc(t('admin.custom_range'))} (AD)</option>
            <option value="bs">${esc(t('admin.custom_range'))} (BS)</option>
          </select></div>
          <div class="field mw-180" data-rp-fy hidden><label for="rp-fy">${esc(t('admin.fiscal_year'))}</label><select class="select" id="rp-fy" data-rp-fy-select>${[2084, 2083, 2082, 2081, 2080].map((y) => `<option value="${y}" ${y === 2083 ? 'selected' : ''}>${esc(t('admin.fy_label', { year: formatDigits(y) }))}</option>`).join('')}</select></div>
          <div class="field mw-180" data-rp-from hidden><label for="rp-from">${esc(t('admin.date_from'))}</label><input class="input" id="rp-from" data-rp-from-input placeholder="YYYY-MM-DD" maxlength="10"></div>
          <div class="field mw-180" data-rp-to hidden><label for="rp-to">${esc(t('admin.date_to'))}</label><input class="input" id="rp-to" data-rp-to-input placeholder="YYYY-MM-DD" maxlength="10"></div>
          <div class="field" style="flex:0 1 auto"><button type="button" class="btn" data-rp-apply>${icon('chart')}${esc(t('admin.filter_apply'))}</button></div>
        </div>
        <div data-rp-error hidden></div>
      </div>
      <div data-report-body>${loadingBlock()}</div>
    </div>`;
  const body = container.querySelector('[data-report-body]');
  const errorEl = container.querySelector('[data-rp-error]');
  const modeSelect = container.querySelector('[data-rp-mode]');
  const fySelect = container.querySelector('[data-rp-fy-select]');
  const fromInput = container.querySelector('[data-rp-from-input]');
  const toInput = container.querySelector('[data-rp-to-input]');
  const show = (mode) => {
    container.querySelector('[data-rp-fy]').hidden = mode !== 'fy';
    container.querySelector('[data-rp-from]').hidden = !(mode === 'ad' || mode === 'bs');
    container.querySelector('[data-rp-to]').hidden = !(mode === 'ad' || mode === 'bs');
    fromInput.placeholder = mode === 'bs' ? '2083-09-01' : '2026-12-18';
    toInput.placeholder = mode === 'bs' ? '2083-09-30' : '2026-12-18';
  };
  modeSelect.addEventListener('change', () => show(modeSelect.value));
  let current = { mode: 'all', params: {} };

  function collect() {
    const mode = modeSelect.value;
    const params = {};
    if (mode === 'fy') params.fiscal_year = fySelect.value;
    else if (mode === 'ad' || mode === 'bs') {
      const fromVal = fromInput.value.trim(); const toVal = toInput.value.trim();
      if (!fromVal || !toVal) { errorEl.innerHTML = alertBox(t('error.validation'), { tone: 'danger' }); errorEl.hidden = false; return null; }
      if (mode === 'ad') { params.date_from = fromVal; params.date_to = toVal; }
      else { params.date_from_bs = fromVal; params.date_to_bs = toVal; }
    }
    return { mode, params };
  }

  let charts = [];
  async function load() {
    errorEl.hidden = true;
    body.innerHTML = loadingBlock();
    charts.forEach((c) => { try { c.destroy(); } catch { /* ignore */ } }); charts = [];
    const mode = modeSelect.value;
    const params = current.mode === mode ? current.params : collect()?.params || {};
    if (mode !== current.mode) current = { mode, params };
    let summary;
    try { summary = await api(`/admin/reports/summary${qs(params)}`); }
    catch (error) {
      body.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) });
      return;
    }
    const statusCount = (status) => Number((summary.by_status || []).find((s) => s.status === status)?.count || 0);
    const rejectedCount = statusCount('REJECTED');
    const inProgress = Math.max(0, Number(summary.total || 0) - Number(summary.completed || 0) - rejectedCount - statusCount('CANCELLED'));
    const cards = [
      ['report_total', 'file', formatDigits(summary.total || 0), ''], ['report_completed', 'checkCircle', formatDigits(summary.completed || 0), 'success'],
      ['report_pending', 'clock', formatDigits(inProgress), 'warning'], ['report_rejected', 'x', formatDigits(rejectedCount), 'danger'],
      ['report_fees', 'key', money(summary.fees_collected || 0), ''], ['report_avg_hours', 'chart', formatDigits(summary.avg_processing_hours ?? 0), ''],
    ].map(([key, ic, value, tone]) => `<div class="stat" data-tone="${tone}"><div class="stat-icon">${icon(ic)}</div><div><div class="stat-label">${esc(t(`admin.${key}`))}</div><div class="stat-value" style="font-size:1.25rem">${esc(value)}</div></div></div>`).join('');
    const serviceRows = summary.by_service || [];
    body.innerHTML = `<div class="stack">
      <div class="subtle text-sm">${esc(t('admin.report_generated', { time: formatDateTime(new Date().toISOString()) }))} · ${esc(formatDate(summary.date_from))} → ${esc(formatDate(summary.date_to))}</div>
      <div class="stat-grid">${cards}</div>
      <div class="chart-grid chart-grid-2">
        <section class="card card-pad stack-sm"><h2>${esc(t('admin.report_by_status'))}</h2><div class="chart-box"><canvas data-rp-chart="status" role="img" aria-label="${esc(t('admin.report_by_status'))}"></canvas></div></section>
        <section class="card card-pad stack-sm"><h2>${esc(t('admin.report_by_ward'))}</h2><div class="chart-box"><canvas data-rp-chart="ward" role="img" aria-label="${esc(t('admin.report_by_ward'))}"></canvas></div></section>
      </div>
      <section class="card"><div class="card-head"><h2>${esc(t('admin.report_by_service'))}</h2><span class="pill">${esc(t('admin.report_sla'))}</span></div>
        ${serviceRows.length ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>${esc(t('common.service'))}</th><th class="num">${esc(t('common.status'))}</th><th class="num">${esc(t('admin.report_completed'))}</th><th class="num">${esc(t('admin.report_pending'))}</th><th class="num">${esc(t('staff.stat_overdue'))}</th><th class="num">${esc(t('admin.report_fees'))}</th><th class="num">${esc(t('admin.report_avg_hours'))}</th></tr></thead><tbody>${serviceRows.map((s) => `<tr><td><div class="fw-600">${esc(getLang() === 'ne' ? (s.name_ne || s.name_en) : (s.name_en || s.name_ne))}</div><div class="subtle text-xs mono">${esc(s.code)}</div></td><td class="num">${esc(formatDigits(s.total))}</td><td class="num">${esc(formatDigits(s.completed))}</td><td class="num">${esc(formatDigits(s.in_progress))}</td><td class="num">${s.overdue ? `<span class="badge" data-status="REJECTED">${esc(formatDigits(s.overdue))}</span>` : formatDigits(0)}</td><td class="num">${esc(money(s.fees_collected))}</td><td class="num">${esc(formatDigits(s.avg_hours))}</td></tr>`).join('')}</tbody></table></div>` : emptyState({ iconName: 'chart', title: t('common.no_results') })}
      </section>
      <section class="card card-pad stack-sm"><h2>${esc(t('admin.report_by_ward'))}</h2>
        <div class="summary-list">${(summary.by_ward || []).map((w) => `<div class="summary-row"><dt>${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))}</dt><dd>${esc(formatDigits(w.count))}</dd></div>`).join('') || `<p class="muted">${esc(t('common.no_results'))}</p>`}</div>
        ${summary.feedback_average !== null && summary.feedback_average !== undefined ? `<p class="muted text-sm">${esc(t('citizen.feedback_title'))}: ${esc(formatDigits(summary.feedback_average))} / 5 (${esc(formatDigits(summary.feedback_count))})</p>` : ''}
      </section>
    </div>`;
    try {
      const statusRows = (summary.by_status || []).filter((r) => r.count > 0);
      if (statusRows.length) charts.push(await renderChart(body.querySelector('[data-rp-chart="status"]'), { kind: 'doughnut', labels: statusRows.map((r) => statusLabel(r.status)), datasets: [{ data: statusRows.map((r) => r.count) }] }));
      else body.querySelector('[data-rp-chart="status"]').parentElement.innerHTML = `<p class="muted">${esc(t('common.no_results'))}</p>`;
      if ((summary.by_ward || []).length) charts.push(await renderChart(body.querySelector('[data-rp-chart="ward"]'), { kind: 'bar', showLegend: false, labels: (summary.by_ward || []).map((w) => `${t('common.ward')} ${formatDigits(w.ward_number)}`), datasets: [{ data: (summary.by_ward || []).map((w) => w.count) }] }));
      else body.querySelector('[data-rp-chart="ward"]').parentElement.innerHTML = `<p class="muted">${esc(t('common.no_results'))}</p>`;
    } catch (error) { console.warn('report charts', error); }
  }
  container.querySelector('[data-rp-apply]').addEventListener('click', () => {
    const next = collect();
    if (!next) return;
    current = next; load();
  });
  container.querySelectorAll('[data-export-report]').forEach((btn) => btn.addEventListener('click', async () => {
    const next = collect();
    if (!next) return;
    setButtonLoading(btn, true);
    try { await apiDownload(`/admin/reports/export${qs({ format: btn.dataset.exportReport, ...next.params })}`, `sewa-report.${btn.dataset.exportReport}`); }
    catch (error) { toast(errorMessage(error), 'danger'); }
    finally { setButtonLoading(btn, false); }
  }));
  show('all');
  await load();
  return () => charts.forEach((c) => { try { c.destroy(); } catch { /* ignore */ } });
}

void emptyState; void gLang;
