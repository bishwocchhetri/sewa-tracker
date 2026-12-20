// Public pages: landing, service catalog, tracking, verification, payment result, help and legal pages.
import { t, getLang, localizedName, formatDate, formatDigits, money, errorMessage, statusLabel, slaInfo } from '../i18n.js';
import { api, ApiError } from '../api.js';
import { getUser } from '../auth.js';
import { icon, esc, statusBadge, stepper, timeline, emptyState, loadingBlock, toast, alertBox } from '../components/ui.js';

const CATEGORIES = ['civil', 'tax', 'social', 'land', 'general'];

function categoryLabel(cat) {
  const key = `services.category_${cat}`;
  const translated = t(key);
  return translated === key ? cat : translated;
}
function serviceName(service) { return localizedName(service, 'name'); }
function serviceDescription(service) { return getLang() === 'ne' ? (service.description_ne || service.description_en || '') : (service.description_en || service.description_ne || ''); }
function muniLabel() {
  return '';
}

function trackUrl(serviceId) {
  const user = getUser();
  const next = `/requests/new?service=${serviceId}`;
  if (!user) return `/login?next=${encodeURIComponent(next)}`;
  if (user.role === 'citizen') return next;
  return '';
}

function serviceCard(service) {
  const fee = service.requires_payment && Number(service.fee_amount) > 0 ? money(service.fee_amount) : t('common.free');
  return `<a class="service-card" href="/services/${service.id}" data-link>
    <div class="service-meta">
      <span class="pill">${esc(categoryLabel(service.category))}</span>
      ${service.is_verified ? '' : `<span class="badge" data-status="DRAFT">${esc(t('common.unverified'))}</span>`}
    </div>
    <h3>${esc(serviceName(service))}</h3>
    <p>${esc(serviceDescription(service))}</p>
    <div class="service-meta">
      <span class="pill">${icon('clock')}${esc(t('services.sla_days', { days: formatDigits(service.sla_days) }))}</span>
      <span class="pill">${icon('file')}${esc(fee)}</span>
    </div>
    <div class="card-cta"><span>${esc(t('common.apply'))}</span><span aria-hidden="true">${icon('arrowRight')}</span></div>
  </a>`;
}

function municipalitySelect(ctx, id = 'muni-select') {
  const list = ctx.municipalities || [];
  if (list.length < 2) return '';
  const current = ctx.municipality ? ctx.municipality.id : '';
  return `<div class="field" style="max-width:320px"><label for="${id}">${esc(t('landing.choose_municipality'))}</label>
    <select class="select" id="${id}" data-muni-select>${list.map((m) => `<option value="${m.id}" ${m.id === current ? 'selected' : ''}>${esc(localizedName(m, 'name'))}</option>`).join('')}</select></div>`;
}

function officeDetails(m) {
  if (!m) return '';
  return `<div class="contact-grid">
    ${m.address ? `<div class="contact-item">${icon('mapPin')}<div><strong>${esc(t('landing.office_address'))}</strong>${esc(m.address)}</div></div>` : ''}
    ${m.office_hours ? `<div class="contact-item">${icon('clock')}<div><strong>${esc(t('landing.office_hours'))}</strong>${esc(m.office_hours)}</div></div>` : ''}
    ${m.contact_phone ? `<div class="contact-item">${icon('phone')}<div><strong>${esc(t('footer.contact'))}</strong><a href="tel:${esc(m.contact_phone)}">${esc(m.contact_phone)}</a></div></div>` : ''}
    ${m.contact_email ? `<div class="contact-item">${icon('mail')}<div><strong>${esc(t('footer.contact'))}</strong><a href="mailto:${esc(m.contact_email)}">${esc(m.contact_email)}</a></div></div>` : ''}
  </div>`;
}

// ---------------------------------------------------------------- landing
export async function renderLanding(container, ctx) {
  container.classList.add('container');
  container.innerHTML = loadingBlock();
  const m = ctx.municipality;
  let services = [];
  try {
    services = (await api(`/public/services${m ? `?municipality_id=${m.id}` : ''}`, { auth: false })).items || [];
  } catch { services = []; }
  const wardCount = m && Array.isArray(m.wards) ? m.wards.length : 0;
  const hero = `<section class="hero">
    <div class="hero-grid">
      <div>
        <div class="hero-badges">
          <span class="pill">${icon('shield')}${esc(t('landing.hero_badge_1'))}</span>
          <span class="pill">${icon('bell')}${esc(t('landing.hero_badge_2'))}</span>
          <span class="pill">${icon('checkCircle')}${esc(t('landing.hero_badge_3'))}</span>
        </div>
        <h1>${esc(t('landing.hero_title'))}</h1>
        <p class="lead">${esc(t('landing.hero_text'))}</p>
        <div class="hero-actions">
          <a class="btn btn-accent btn-lg" href="#services">${icon('layers')}${esc(t('landing.apply_cta'))}</a>
          <a class="btn btn-secondary btn-lg" href="/track" data-link>${icon('search')}${esc(t('landing.track_cta'))}</a>
        </div>
        <div class="hero-stats">
          ${wardCount ? `<div><strong>${formatDigits(wardCount)}</strong><span>${esc(t('landing.stats_wards'))}</span></div>` : ''}
          ${services.length ? `<div><strong>${formatDigits(services.length)}</strong><span>${esc(t('landing.stats_services'))}</span></div>` : ''}
          <div><strong>24/7</strong><span>${esc(t('landing.stats_online'))}</span></div>
        </div>
      </div>
      <div class="hero-panel">
        ${m ? `<p class="pill" style="margin-bottom:0.75rem">${icon('building')}${esc(localizedName(m, 'name'))} · ${esc(m.district)}</p>` : ''}
        <form data-track-form novalidate>
          <label for="hero-track">${esc(t('landing.track_label'))}</label>
          <div class="input-group">
            <input class="input mono" id="hero-track" name="code" placeholder="${esc(t('landing.track_placeholder'))}" autocomplete="off" spellcheck="false" maxlength="40">
            <button class="btn btn-accent" type="submit">${esc(t('track.button'))}</button>
          </div>
          <p class="hint">${esc(t('landing.track_hint'))}</p>
        </form>
        <p class="hint">${icon('shield')} ${esc(t('track.privacy_note'))}</p>
      </div>
    </div>
  </section>`;

  const servicesGrid = services.length
    ? `<div class="grid grid-3">${services.slice(0, 8).map(serviceCard).join('')}</div>`
    : emptyState({ iconName: 'layers', title: t('landing.no_services') });

  const steps = [
    ['step1_title', 'step1_text', 'layers'], ['step2_title', 'step2_text', 'edit'],
    ['step3_title', 'step3_text', 'upload'], ['step4_title', 'step4_text', 'checkCircle'],
  ].map(([title, text, ic], index) => `<div class="step-card"><div class="step-num">${formatDigits(index + 1)}</div><h3>${esc(t(`landing.${title}`))}</h3><p class="muted mt-2 text-sm">${esc(t(`landing.${text}`))}</p></div>`).join('');
  const trust = [
    ['shield', 'trust1_title', 'trust1_text'], ['lock', 'trust2_title', 'trust2_text'],
    ['phone', 'trust3_title', 'trust3_text'], ['checkCircle', 'trust4_title', 'trust4_text'],
  ].map(([ic, title, text]) => `<div class="trust-item">${icon(ic)}<div><strong>${esc(t(`landing.${title}`))}</strong><span>${esc(t(`landing.${text}`))}</span></div></div>`).join('');

  const quick = [
    ['/track', 'search', 'quick_track_title', 'quick_track_text'],
    ['/verify', 'checkCircle', 'quick_verify_title', 'quick_verify_text'],
    ['/help', 'info', 'quick_help_title', 'quick_help_text'],
  ].map(([href, ic, title, text]) => `<a class="quick-card" href="${href}" data-link>${icon(ic)}<div><strong>${esc(t(`landing.${title}`))}</strong><span>${esc(t(`landing.${text}`))}</span></div>${icon('arrowRight')}</a>`).join('');

  container.innerHTML = `<div class="stack">
    ${hero}
    <section class="section"><div class="quick-grid">${quick}</div></section>
    <section class="section" id="services">
      <div class="section-head"><div><h2>${esc(t('landing.services_title'))}</h2><p>${esc(t('landing.services_sub'))}</p></div>
        <div class="row">${municipalitySelect(ctx, 'landing-muni')}<a class="btn btn-secondary btn-sm" href="/services" data-link>${esc(t('landing.all_services'))} ${icon('arrowRight')}</a></div></div>
      ${servicesGrid}
    </section>
    <section class="section"><div class="section-head"><div><h2>${esc(t('landing.steps_title'))}</h2><p>${esc(t('landing.steps_sub'))}</p></div></div><div class="steps-grid">${steps}</div></section>
    <section class="section"><div class="section-head"><div><h2>${esc(t('landing.trust_title'))}</h2></div></div><div class="trust-row">${trust}</div></section>
    ${m ? `<section class="section"><div class="panel"><div class="section-head"><div><h2>${esc(t('landing.office_title'))}</h2><p>${esc(localizedName(m, 'name'))}, ${esc(m.district)}, ${esc(m.province)}</p></div><a class="btn btn-secondary btn-sm" href="/help" data-link>${icon('info')}${esc(t('nav.help'))}</a></div>${officeDetails(m)}</div></section>` : ''}
  </div>`;

  const form = container.querySelector('[data-track-form]');
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const code = form.code.value.trim();
    if (!code) { form.code.focus(); return; }
    ctx.navigate(`/track/${encodeURIComponent(code)}`);
  });
  wireMunicipalitySelect(container, ctx, () => ctx.navigate('/', { replace: true }));
  return null;
}

function wireMunicipalitySelect(container, ctx, rerender) {
  const select = container.querySelector('[data-muni-select]');
  if (!select) return;
  select.addEventListener('change', () => {
    ctx.selectMunicipality(select.value);
    rerender();
  });
}

// ---------------------------------------------------------------- services catalog
export async function renderServices(container, ctx) {
  const state = {
    search: ctx.query.get('search') || '',
    category: ctx.query.get('category') || '',
  };
  let categories = [];
  try {
    const all = await api(`/public/services${ctx.municipality ? `?municipality_id=${ctx.municipality.id}` : ''}`, { auth: false });
    categories = [...new Set((all.items || []).map((s) => s.category).filter(Boolean))];
  } catch { categories = CATEGORIES.slice(); }
  if (state.category && !categories.includes(state.category)) categories.push(state.category);
  container.innerHTML = `<div class="page-head"><div><h1>${esc(t('services.title'))}</h1><p>${esc(t('services.sub'))}</p></div>${municipalitySelect(ctx, 'services-muni')}</div>
    <div class="card card-pad stack">
      <div class="row">
        <div class="input-affix grow" style="min-width:220px">${icon('search')}<input class="input" type="search" id="svc-search" placeholder="${esc(t('services.search_placeholder'))}" value="${esc(state.search)}" aria-label="${esc(t('common.search'))}"></div>
        <div class="chips" role="group" aria-label="${esc(t('common.filter'))}">
          <button type="button" class="chip" data-cat="" aria-pressed="${state.category === ''}">${esc(t('services.category_all'))}</button>
          ${categories.map((cat) => `<button type="button" class="chip" data-cat="${esc(cat)}" aria-pressed="${state.category === cat}">${esc(categoryLabel(cat))}</button>`).join('')}
        </div>
      </div>
    </div>
    <div id="svc-results" class="mt-4">${loadingBlock()}</div>`;
  const input = container.querySelector('#svc-search');
  const results = container.querySelector('#svc-results');

  async function load() {
    const params = new URLSearchParams();
    if (ctx.municipality) params.set('municipality_id', ctx.municipality.id);
    if (state.search) params.set('search', state.search);
    if (state.category) params.set('category', state.category);
    const qs = params.toString();
    try { window.history.replaceState({}, '', `/services${qs ? `?${qs}` : ''}`); } catch { /* ignore */ }
    results.innerHTML = loadingBlock();
    try {
      const data = await api(`/public/services${qs ? `?${qs}` : ''}`, { auth: false });
      const items = data.items || [];
      results.innerHTML = items.length
        ? `<p class="subtle mb-4">${esc(t('common.showing', { from: items.length ? 1 : 0, to: items.length, total: data.total }))}</p><div class="grid grid-3">${items.map(serviceCard).join('')}</div>`
        : emptyState({ iconName: 'search', title: t('services.empty_title'), text: t('services.empty_text') });
    } catch (error) {
      results.innerHTML = emptyState({ iconName: 'alertTriangle', title: t('common.loading_error'), text: errorMessage(error) });
    }
  }
  let timer = null;
  input.addEventListener('input', () => {
    state.search = input.value.trim();
    clearTimeout(timer);
    timer = setTimeout(load, 250);
  });
  container.querySelectorAll('[data-cat]').forEach((btn) => btn.addEventListener('click', () => {
    state.category = btn.dataset.cat;
    container.querySelectorAll('[data-cat]').forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
    load();
  }));
  wireMunicipalitySelect(container, ctx, () => ctx.navigate('/services', { replace: true }));
  await load();
  return () => clearTimeout(timer);
}

// ---------------------------------------------------------------- service detail
export async function renderServiceDetail(container, ctx) {
  container.innerHTML = loadingBlock();
  let service;
  try {
    service = await api(`/public/services/${ctx.params.id}`, { auth: false });
  } catch (error) {
    container.innerHTML = `<div class="card">${emptyState({ iconName: 'layers', title: t('services.empty_title'), text: errorMessage(error) })}<div class="text-center" style="padding-bottom:2rem"><a class="btn btn-secondary" href="/services" data-link>${icon('arrowLeft')}${esc(t('landing.all_services'))}</a></div></div>`;
    return null;
  }
  const fee = service.requires_payment && Number(service.fee_amount) > 0 ? money(service.fee_amount) : t('common.free');
  const docs = service.required_documents || [];
  const applyUrl = trackUrl(service.id);
  const user = getUser();
  let applyBlock = '';
  if (applyUrl) applyBlock = `<a class="btn btn-lg w-full" href="${applyUrl}" data-link>${icon('edit')}${esc(t('services.start_application'))}</a>`;
  else if (user) applyBlock = alertBox(t('common.forbidden'), { tone: 'info' });
  const documentList = docs.length
    ? `<ul class="stack-sm">${docs.map((d) => `<li class="row" style="gap:0.5rem;align-items:flex-start">${icon('checkCircle')}<span>${esc(localizedLabel(d))}${d.required === false ? ` <span class="subtle">(${esc(t('common.optional'))})</span>` : ''}</span></li>`).join('')}</ul>`
    : `<p class="muted">${esc(t('services.no_docs'))}</p>`;
  const formFields = (service.form_schema && service.form_schema.fields) || [];
  container.innerHTML = `<nav class="subtle mb-4 text-sm" aria-label="${esc(t('common.back'))}"><a href="/services" data-link>${esc(t('nav.services'))}</a> / <span>${esc(serviceName(service))}</span></nav>
    <div class="grid-sidebar">
      <div class="stack">
        <div class="card card-pad stack">
          <div class="service-meta"><span class="pill">${esc(categoryLabel(service.category))}</span>${service.is_verified ? `<span class="badge" data-status="APPROVED">${icon('check')}${esc(t('common.verified'))}</span>` : `<span class="badge" data-status="DRAFT">${esc(t('common.unverified'))}</span>`}</div>
          <h1>${esc(serviceName(service))}</h1>
          <p class="muted">${esc(serviceDescription(service))}</p>
          ${service.is_verified ? '' : alertBox(t('services.not_verified_note'), { tone: 'warning' })}
          <div class="stat-grid">
            <div class="stat"><div class="stat-icon">${icon('clock')}</div><div><div class="stat-label">${esc(t('services.processing'))}</div><div class="stat-value" style="font-size:1.15rem">${esc(t('services.sla_days', { days: formatDigits(service.sla_days) }))}</div></div></div>
            <div class="stat"><div class="stat-icon">${icon('file')}</div><div><div class="stat-label">${esc(t('common.fee'))}</div><div class="stat-value" style="font-size:1.15rem">${esc(fee)}</div></div></div>
            <div class="stat"><div class="stat-icon">${icon('layers')}</div><div><div class="stat-label">${esc(t('services.required_docs'))}</div><div class="stat-value" style="font-size:1.15rem">${esc(formatDigits(docs.length))}</div></div></div>
          </div>
        </div>
        <div class="card card-pad stack">
          <h2>${esc(t('services.required_docs'))}</h2>
          ${documentList}
        </div>
        <div class="card card-pad stack">
          <h2>${esc(t('citizen.form_details'))}</h2>
          <p class="muted text-sm">${esc(t('admin.form_schema'))}: ${esc(formatDigits(formFields.length))} · ${esc(t('common.version'))} ${esc(formatDigits(service.version))}</p>
          <div class="summary-list">${formFields.map((f) => `<div class="summary-row"><dt>${esc(localizedLabel(f, 'label'))}</dt><dd>${f.required ? `<span class="badge" data-status="SUBMITTED">${esc(t('common.required'))}</span>` : `<span class="subtle">${esc(t('common.optional'))}</span>`}</dd></div>`).join('')}</div>
        </div>
      </div>
      <aside class="sticky-side stack">
        <div class="panel stack">
          <h3>${esc(serviceName(service))}</h3>
          <p class="muted text-sm">${esc(t('services.sub'))}</p>
          ${applyBlock}
          <a class="btn btn-secondary w-full" href="/track" data-link>${icon('search')}${esc(t('landing.track_cta'))}</a>
          ${service.municipality ? `<div class="divider"></div><div class="subtle text-sm">${esc(localizedName(service.municipality, 'name'))}<br>${esc(service.municipality.district)}, ${esc(service.municipality.province)}</div>` : ''}
        </div>
      </aside>
    </div>`;
  return null;
}

function localizedLabel(obj, base = 'label') {
  const lang = getLang();
  return lang === 'ne' ? (obj[`${base}_ne`] || obj[`${base}_en`] || obj.key || '') : (obj[`${base}_en`] || obj[`${base}_ne`] || obj.key || '');
}

// ---------------------------------------------------------------- tracking
export async function renderTrack(container, ctx) {
  const code = (ctx.params.code || ctx.query.get('code') || '').trim();
  let result = null;
  let error = null;
  if (code) {
    container.innerHTML = loadingBlock();
    try { result = await api(`/public/track/${encodeURIComponent(code)}`, { auth: false }); }
    catch (err) { error = err; }
  }
  const form = `<div class="card card-pad stack">
    <form data-track-form novalidate class="stack-sm">
      <label class="field-label" for="track-code">${esc(t('track.code_label'))}</label>
      <div class="input-group"><input class="input mono" id="track-code" name="code" value="${esc(code)}" placeholder="${esc(t('track.placeholder'))}" autocomplete="off" spellcheck="false" maxlength="40" aria-label="${esc(t('track.code_label'))}"><button class="btn" type="submit">${icon('search')}${esc(t('track.button'))}</button></div>
    </form>
    <p class="subtle text-sm">${icon('shield')} ${esc(t('track.privacy_note'))}</p>
    <div class="subtle text-xs">${esc(t('track.privacy_note'))}</div>
  </div>`;

  let body = '';
  if (code && !result) {
    if (error instanceof ApiError && error.status === 429) body = alertBox(t('error.rate_limited'), { tone: 'warning' });
    else if (error && error.status === 404) body = `<div class="card">${emptyState({ iconName: 'search', title: t('track.not_found_title'), text: t('track.not_found_text') })}</div>`;
    else if (error) body = alertBox(errorMessage(error), { tone: 'danger' });
  } else if (result) {
    const history = result.history || [];
    const statuses = history.map((h) => h.to_status);
    if (!statuses.includes(result.status)) statuses.push(result.status);
    const current = statuses.length - 1;
    const dangerAt = ['REJECTED', 'CANCELLED', 'NEEDS_CORRECTION'].includes(result.status) ? [current] : [];
    const overdue = result.is_overdue && !['COMPLETED', 'REJECTED', 'CANCELLED'].includes(result.status);
    body = `<div class="grid-sidebar">
      <div class="stack">
        <div class="card card-pad stack">
          <div class="row-between"><div><div class="subtle text-xs">${esc(t('common.tracking_code'))}</div><div class="mono fw-600" style="font-size:1.1rem">${esc(result.tracking_code)}</div></div>${statusBadge(result.status)}</div>
          <div class="divider"></div>
          <div class="summary-list">
            <div class="summary-row"><dt>${esc(t('common.service'))}</dt><dd>${esc(getLang() === 'ne' ? result.service_name_ne : result.service_name_en)}</dd></div>
            <div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(formatDigits(result.ward_number))}</dd></div>
            <div class="summary-row"><dt>${esc(t('common.municipality'))}</dt><dd>${esc(getLang() === 'ne' ? result.municipality_name_ne : result.municipality_name_en)}</dd></div>
            <div class="summary-row"><dt>${esc(t('track.submitted'))}</dt><dd>${esc(formatDate(result.submitted_at))}</dd></div>
            <div class="summary-row"><dt>${esc(t('track.due'))}</dt><dd>${esc(formatDate(result.due_date))}</dd></div>
          </div>
          ${overdue ? `<div class="mt-2">${alertBox(t('sla.overdue', { days: '…' }), { tone: 'warning' })}</div>` : ''}
        </div>
        <div class="card card-pad"><h2 class="mb-4">${esc(t('track.timeline_title'))}</h2>${timeline(history)}</div>
      </div>
      <aside class="sticky-side card card-pad stack">
        <h3>${esc(t('track.status_title'))}</h3>
        ${statusBadge(result.status)}
        <p class="muted text-sm">${esc(t('track.privacy_note'))}</p>
        <a class="btn btn-secondary w-full" href="/track" data-link>${icon('search')}${esc(t('track.continue_tracking'))}</a>
        ${getUser() && getUser().role === 'citizen' ? `<a class="btn btn-ghost w-full" href="/requests" data-link>${esc(t('citizen.my_requests_title'))}</a>` : `<a class="btn btn-ghost w-full" href="/login" data-link>${esc(t('nav.login'))}</a>`}
      </aside>
    </div>`;
  }

  container.innerHTML = `<div class="container-narrow" style="padding:0"><div class="page-head"><div><h1>${esc(t('track.title'))}</h1><p>${esc(t('track.sub'))}</p></div></div><div class="stack">${form}${body}</div></div>`;
  const trackForm = container.querySelector('[data-track-form]');
  trackForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const value = trackForm.code.value.trim();
    if (!value) { trackForm.code.focus(); return; }
    ctx.navigate(`/track/${encodeURIComponent(value)}`);
  });
  return null;
}

// ---------------------------------------------------------------- verification
export async function renderVerify(container, ctx) {
  const code = (ctx.params.code || ctx.query.get('code') || '').trim();
  let result = null;
  let error = null;
  if (code) {
    try { result = await api(`/public/verify/${encodeURIComponent(code)}`, { auth: false }); }
    catch (err) { error = err; }
  }
  const form = `<div class="card card-pad">
    <form data-verify-form novalidate class="stack-sm">
      <label class="field-label" for="verify-code">${esc(t('verify.code_label'))}</label>
      <div class="input-group"><input class="input mono" id="verify-code" name="code" value="${esc(code)}" placeholder="${esc(t('verify.placeholder'))}" autocomplete="off" spellcheck="false" maxlength="80" aria-label="${esc(t('verify.code_label'))}"><button class="btn" type="submit">${icon('shield')}${esc(t('verify.button'))}</button></div>
    </form>
  </div>`;

  let body = '';
  if (error instanceof ApiError && error.status === 429) body = alertBox(t('error.rate_limited'), { tone: 'warning' });
  else if (error) body = alertBox(errorMessage(error), { tone: 'danger' });
  else if (result) {
    if (result.status === 'valid') {
      body = `<div class="card"><div class="result-hero" style="padding-bottom:1rem">
          <div class="result-icon" data-tone="success">${icon('checkCircle')}</div>
          <h2>${esc(t('verify.valid_title'))}</h2>
          <p class="muted mt-2">${esc(t('verify.valid_text'))}</p>
        </div>
        <div class="card-body" style="padding-top:0"><div class="card card-pad"><dl class="summary-list">
          <div class="summary-row"><dt>${esc(t('verify.cert_no'))}</dt><dd class="mono">${esc(result.certificate_no)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.holder'))}</dt><dd>${esc(result.holder_initial)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.service'))}</dt><dd>${esc(getLang() === 'ne' ? result.service_name_ne : result.service_name_en)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.municipality'))}</dt><dd>${esc(getLang() === 'ne' ? result.municipality_name_ne : result.municipality_name_en)} — ${esc(t('common.ward'))} ${esc(formatDigits(result.ward_number))}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.issued_bs'))}</dt><dd>${esc(formatBsText(result.issued_at_bs))}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.status'))}</dt><dd><span class="badge" data-status="APPROVED">${esc(t('status.COMPLETED'))}</span></dd></div>
        </dl></div></div>
      </div>`;
    } else if (result.status === 'revoked') {
      body = `<div class="card"><div class="result-hero" style="padding-bottom:1rem">
          <div class="result-icon" data-tone="danger">${icon('alertCircle')}</div>
          <h2>${esc(t('verify.revoked_title'))}</h2>
          <p class="muted mt-2">${esc(t('verify.revoked_text'))}</p>
        </div>
        <div class="card-body" style="padding-top:0"><div class="card card-pad"><dl class="summary-list">
          <div class="summary-row"><dt>${esc(t('verify.cert_no'))}</dt><dd class="mono">${esc(result.certificate_no)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.holder'))}</dt><dd>${esc(result.holder_initial)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.service'))}</dt><dd>${esc(getLang() === 'ne' ? result.service_name_ne : result.service_name_en)}</dd></div>
          <div class="summary-row"><dt>${esc(t('verify.status'))}</dt><dd><span class="badge" data-status="REVOKED">${esc(t('status.REJECTED'))}</span></dd></div>
        </dl></div></div>
      </div>`;
    } else {
      body = `<div class="card">${emptyState({ iconName: 'alertTriangle', title: t('verify.not_found_title'), text: t('verify.not_found_text') })}</div>`;
    }
    body += `<div class="text-center mt-4"><a class="btn btn-secondary" href="/verify" data-link>${icon('shield')}${esc(t('verify.do_another'))}</a></div>`;
  }

  container.innerHTML = `<div class="container-narrow" style="padding:0"><div class="page-head"><div><h1>${esc(t('verify.title'))}</h1><p>${esc(t('verify.sub'))}</p></div></div><div class="stack">${form}${body}</div></div>`;
  const verifyForm = container.querySelector('[data-verify-form]');
  verifyForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const value = verifyForm.code.value.trim();
    if (!value) { verifyForm.code.focus(); return; }
    ctx.navigate(`/verify/${encodeURIComponent(value)}`);
  });
  return null;
}

function formatBsText(bs) {
  // issued_at_bs is "YYYY-MM-DD" in BS; present it with localized numerals.
  if (!bs) return '—';
  const parts = String(bs).split('-').map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return formatDigits(bs);
  const months = getLang() === 'ne'
    ? ['वैशाख', 'जेठ', 'असार', 'श्रावण', 'भदौ', 'असोज', 'कार्तिक', 'मंसिर', 'पुष', 'माघ', 'फागुन', 'चैत']
    : ['Baishakh', 'Jestha', 'Asar', 'Shrawan', 'Bhadra', 'Asoj', 'Kartik', 'Mangsir', 'Poush', 'Magh', 'Falgun', 'Chaitra'];
  const text = getLang() === 'ne' ? `${parts[0]} ${months[parts[1] - 1]} ${parts[2]} गते` : `${parts[2]} ${months[parts[1] - 1]} ${parts[0]} BS`;
  return getNumerals() === 'ne' ? formatDigits(text) : text;
}

// ---------------------------------------------------------------- payment result
export async function renderPaymentResult(container, ctx) {
  const status = (ctx.query.get('status') || '').toLowerCase();
  const requestId = ctx.query.get('request_id');
  const user = getUser();
  let tone = 'info'; let iconName = 'clock'; let title = t('payment.pending_title'); let text = t('payment.pending_text');
  if (status === 'success') { tone = 'success'; iconName = 'checkCircle'; title = t('payment.success_title'); text = t('payment.success_text'); }
  else if (status === 'failed') { tone = 'danger'; iconName = 'alertCircle'; title = t('payment.failed_title'); text = t('payment.failed_text'); }
  const backHref = user && user.role === 'citizen' && requestId ? `/requests/${requestId}` : (user && user.role === 'citizen' ? '/requests' : '/track');
  container.innerHTML = `<div class="container-narrow" style="padding:0"><div class="card"><div class="result-hero">
      <div class="result-icon" data-tone="${tone}">${icon(iconName)}</div>
      <h1>${esc(title)}</h1>
      <p class="muted mt-2" style="max-width:52ch;margin-inline:auto">${esc(text)}</p>
      <div class="row mt-6" style="justify-content:center">
        <a class="btn" href="${backHref}" data-link>${esc(user && user.role === 'citizen' && requestId ? t('payment.back_to_request') : t('landing.track_cta'))}</a>
        ${user && user.role === 'citizen' ? `<a class="btn btn-secondary" href="/requests" data-link>${esc(t('payment.view_my_requests'))}</a>` : `<a class="btn btn-secondary" href="/" data-link>${esc(t('nav.home'))}</a>`}
      </div>
    </div></div></div>`;
  return null;
}

// ---------------------------------------------------------------- help & legal
export async function renderHelp(container, ctx) {
  const m = ctx.municipality;
  container.innerHTML = `<div class="container-narrow" style="padding:0">
    <div class="page-head"><div><h1>${esc(t('help.title'))}</h1><p>${esc(t('help.sub'))}</p></div></div>
    <div class="faq">${Array.from({ length: 8 }, (_, i) => `<details ${i === 0 ? 'open' : ''}><summary>${esc(t(`help.q${i + 1}`))}</summary><div class="faq-body">${esc(t(`help.a${i + 1}`))}</div></details>`).join('')}</div>
    <div class="panel mt-6 stack"><h2>${esc(t('help.contact_title'))}</h2><p class="muted">${esc(t('help.contact_text'))}</p>${officeDetails(m)}</div>
  </div>`;
  return null;
}

export async function renderPrivacy(container) {
  container.innerHTML = `<div class="container-narrow" style="padding:0"><div class="page-head"><div><h1>${esc(t('help.privacy_title'))}</h1><p>${esc(t('help.privacy_updated'))}</p></div></div>
    <div class="card card-pad prose">${Array.from({ length: 5 }, (_, i) => `<p>${esc(t(`help.privacy_p${i + 1}`))}</p>`).join('')}</div></div>`;
  return null;
}

export async function renderTerms(container) {
  container.innerHTML = `<div class="container-narrow" style="padding:0"><div class="page-head"><div><h1>${esc(t('help.terms_title'))}</h1><p>${esc(t('help.terms_updated'))}</p></div></div>
    <div class="card card-pad prose">${Array.from({ length: 4 }, (_, i) => `<p>${esc(t(`help.terms_p${i + 1}`))}</p>`).join('')}</div></div>`;
  return null;
}
