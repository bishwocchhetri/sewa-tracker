// Authentication pages and profile/security page.
import { t, getLang, setLang, getTheme, setTheme, getNumerals, setNumerals, getLang as langNow, errorMessage, roleLabel, formatDate, formatDigits } from '../i18n.js';
import { api, ApiError, getCsrf } from '../api.js';
import { login, register, logout, changePassword, homeForRole, reloadUser, clearSession, getUser } from '../auth.js';
import { icon, esc, alertBox, loadingBlock, setButtonLoading, toast } from '../components/ui.js';
import { currentQuery, navigate } from '../router.js';

const DEMO_PASSWORD = 'SewaDemo#2026';
const DEMO_ACCOUNTS = [
  ['citizen@example.com', 'demo_citizen'],
  ['clerk@shivrajmun.gov.np', 'demo_clerk'],
  ['officer@shivrajmun.gov.np', 'demo_officer'],
  ['admin@shivrajmun.gov.np', 'demo_admin'],
  ['superadmin@sewa.gov.np', 'demo_super'],
];

function authPage(container, inner, { wide = false } = {}) {
  const main = container.closest('main') || container;
  main.classList.remove('page');
  main.innerHTML = `<div class="auth-wrap"><div class="auth-card${wide ? ' auth-card-wide' : ''}">
    <div class="auth-head">
      <span class="brand-mark" aria-hidden="true"><img src="/assets/icons/nepal-emblem.svg" alt=""></span>
      <h1 data-auth-title></h1><p data-auth-sub></p>
    </div>
    <div data-auth-body>${inner}</div>
  </div></div>`;
  return {
    main,
    body: main.querySelector('[data-auth-body]'),
    setHead: (title, sub) => { main.querySelector('[data-auth-title]').textContent = title; main.querySelector('[data-auth-sub]').textContent = sub; },
  };
}

function showFormError(el, error) {
  if (!el) return;
  el.innerHTML = alertBox(errorMessage(error), { tone: 'danger' });
  el.hidden = false;
}

// ---------------------------------------------------------------- login
export async function renderLogin(container, ctx) {
  const demoBox = ctx.demoMode ? `
    <div class="demo-box">
      <strong>${esc(t('auth.demo_title'))}</strong>
      <p class="mt-2">${esc(t('auth.demo_text', { password: '' }))}<code>${esc(DEMO_PASSWORD)}</code></p>
      <div class="stack-sm mt-2" data-demo-list>${DEMO_ACCOUNTS.map(([email, key]) => `<div class="row-between"><span>${esc(t(`auth.${key}`))} · <code>${esc(email)}</code></span><button type="button" class="btn btn-secondary btn-sm" data-demo-email="${esc(email)}">${esc(t('auth.login_btn'))}</button></div>`).join('')}</div>
    </div>` : '';
  const page = authPage(container, `
    <form class="stack" data-login-form novalidate>
      <div data-login-error hidden></div>
      <div class="field"><label for="login-email">${esc(t('auth.email'))}</label><input class="input" type="email" id="login-email" name="email" autocomplete="username" required></div>
      <div class="field"><label for="login-password">${esc(t('auth.password'))}</label><input class="input" type="password" id="login-password" name="password" autocomplete="current-password" required></div>
      <div class="field" data-totp-field hidden>
        <label for="login-totp">${esc(t('auth.totp'))}</label>
        <input class="input mono" type="text" id="login-totp" name="totp" inputmode="numeric" autocomplete="one-time-code" maxlength="8" placeholder="123456">
        <span class="field-help">${esc(t('auth.totp_hint'))}</span>
      </div>
      <button class="btn btn-lg w-full" type="submit">${esc(t('auth.login_btn'))}</button>
      <div class="auth-links"><a href="/forgot-password" data-link>${esc(t('auth.forgot_link'))}</a><span>${esc(t('auth.no_account'))} <a href="/register" data-link>${esc(t('auth.register_link'))}</a></span></div>
    </form>
    ${demoBox}`);
  page.setHead(t('auth.login_title'), t('auth.login_sub'));

  const form = page.main.querySelector('[data-login-form]');
  const errorEl = page.main.querySelector('[data-login-error]');
  const totpField = page.main.querySelector('[data-totp-field]');
  const submit = form.querySelector('button[type="submit"]');
  const next = ctx.query.get('next') || '';
  const safeNext = next.startsWith('/') && !next.startsWith('//') ? next : '';

  page.main.querySelectorAll('[data-demo-email]').forEach((btn) => btn.addEventListener('click', () => {
    form.email.value = btn.dataset.demoEmail;
    form.password.value = DEMO_PASSWORD;
    form.password.focus();
  }));

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorEl.hidden = true;
    const email = form.email.value.trim();
    const password = form.password.value;
    const totp = form.totp.value.trim();
    if (!email || !password) { showFormError(errorEl, { detail: t('error.validation') }); return; }
    setButtonLoading(submit, true, t('auth.login_btn'));
    try {
      const result = await login(email, password, totpField.hidden ? undefined : totp);
      if (result && result.requires_2fa) {
        totpField.hidden = false;
        totpField.querySelector('input').focus();
        setButtonLoading(submit, false);
        toast(t('auth.totp_required'), 'info');
        return;
      }
      const user = getUser();
      toast(t('auth.login_success'), 'success');
      navigate(safeNext || homeForRole(user.role), { replace: true });
    } catch (error) {
      setButtonLoading(submit, false);
      if (error instanceof ApiError && (error.code === 'TOTP_REQUIRED' || (error.status === 401 && /two-factor|totp/i.test(error.detail || '') && !totpField.hidden === false))) {
        // Most servers return requires_2fa from the login endpoint; this covers explicit errors.
        if (error.code === 'TOTP_REQUIRED') { totpField.hidden = false; totpField.querySelector('input').focus(); }
      }
      if (error instanceof ApiError && /two-factor|authenticator/i.test(error.detail || '') && error.code !== 'INVALID_TOTP') {
        totpField.hidden = false;
        totpField.querySelector('input').focus();
      }
      showFormError(errorEl, error);
    }
  });
  return null;
}

// ---------------------------------------------------------------- register
function passwordScore(value) {
  if (!value) return { score: 0, label: '', color: 'var(--surface-3)' };
  let score = 0;
  if (value.length >= 10) score += 1;
  if (value.length >= 14) score += 1;
  if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score += 1;
  if (/\d/.test(value)) score += 1;
  if (/[^A-Za-z0-9]/.test(value)) score += 1;
  if (score <= 1) return { score: 1, label: t('auth.password_weak'), color: 'var(--danger-fg)' };
  if (score <= 2) return { score: 2, label: t('auth.password_fair'), color: 'var(--warning-fg)' };
  if (score <= 3) return { score: 3, label: t('auth.password_good'), color: 'var(--info-fg)' };
  return { score: 4, label: t('auth.password_strong'), color: 'var(--success-fg)' };
}

export async function renderRegister(container, ctx) {
  let municipalities = ctx.municipalities || [];
  if (!municipalities.length) {
    try { municipalities = (await api('/public/municipalities', { auth: false })).items || []; } catch { municipalities = []; }
  }
  const page = authPage(container, `
    <form class="stack" data-register-form novalidate>
      <div data-register-error hidden></div>
      <div class="form-grid-2">
        <div class="field"><label for="reg-muni">${esc(t('auth.municipality'))}<span class="req">*</span></label>
          <select class="select" id="reg-muni" name="municipality_id" required><option value="">${esc(t('auth.select_municipality'))}</option>${municipalities.map((m) => `<option value="${m.id}" ${ctx.municipality && ctx.municipality.id === m.id ? 'selected' : ''}>${esc(getLang() === 'ne' ? (m.name_ne || m.name_en) : (m.name_en || m.name_ne))}</option>`).join('')}</select></div>
        <div class="field"><label for="reg-ward">${esc(t('auth.ward'))}<span class="req">*</span></label><select class="select" id="reg-ward" name="ward_id" required><option value="">${esc(t('auth.select_ward'))}</option></select></div>
      </div>
      <div class="form-grid-2">
        <div class="field"><label for="reg-name-ne">${esc(t('auth.full_name_ne'))}<span class="req">*</span></label><input class="input" id="reg-name-ne" name="full_name_ne" autocomplete="name" required maxlength="160"></div>
        <div class="field"><label for="reg-name-en">${esc(t('auth.full_name_en'))}<span class="req">*</span></label><input class="input" id="reg-name-en" name="full_name_en" autocomplete="name" required maxlength="160"></div>
      </div>
      <div class="form-grid-2">
        <div class="field"><label for="reg-email">${esc(t('auth.email'))}<span class="req">*</span></label><input class="input" type="email" id="reg-email" name="email" autocomplete="email" required></div>
        <div class="field"><label for="reg-phone">${esc(t('auth.phone'))} <span class="subtle">(${esc(t('common.optional'))})</span></label>
          <div class="row" style="gap:.5rem;flex-wrap:nowrap">
            <input class="input grow" type="tel" id="reg-phone" name="phone" inputmode="numeric" autocomplete="tel" placeholder="98XXXXXXXX" maxlength="20">
            ${ctx.phoneVerification ? `<button type="button" class="btn btn-secondary nowrap" data-send-otp>${esc(t('auth.send_otp'))}</button>` : ''}
          </div>
        </div>
      </div>
      ${ctx.phoneVerification ? `<div class="field"><label for="reg-otp">${esc(t('auth.otp'))}</label><input class="input mono" id="reg-otp" name="phone_otp" inputmode="numeric" autocomplete="one-time-code" maxlength="6" placeholder="123456" aria-describedby="reg-otp-help"><span class="field-help" id="reg-otp-help">${esc(t('auth.otp_hint'))}</span></div>` : ''}
      <div class="field"><label for="reg-password">${esc(t('auth.password'))}<span class="req">*</span></label><input class="input" type="password" id="reg-password" name="password" autocomplete="new-password" required minlength="10" aria-describedby="reg-pw-help"></div>
      <div class="stack-sm"><div class="password-meter" aria-hidden="true"><span data-meter-bar></span></div><div class="row-between"><span class="field-help" id="reg-pw-help">${esc(t('auth.password_hint'))}</span><span class="field-help fw-600" data-meter-label></span></div></div>
      <div class="field"><label for="reg-confirm">${esc(t('auth.confirm_password'))}<span class="req">*</span></label><input class="input" type="password" id="reg-confirm" name="confirm_password" autocomplete="new-password" required minlength="10"></div>
      <label class="checkbox-row"><input type="checkbox" name="terms" required><span>${esc(t('auth.register_sub'))} <a href="/terms" data-link>${esc(t('help.terms_title'))}</a> · <a href="/privacy" data-link>${esc(t('help.privacy_title'))}</a></span></label>
      <button class="btn btn-lg w-full" type="submit">${esc(t('auth.register_btn'))}</button>
      <div class="auth-links"><span>${esc(t('auth.have_account'))} <a href="/login" data-link>${esc(t('auth.login_link'))}</a></span><a href="/help" data-link>${esc(t('nav.help'))}</a></div>
    </form>`, { wide: true });
  page.setHead(t('auth.register_title'), t('auth.register_sub'));

  const form = page.main.querySelector('[data-register-form]');
  const errorEl = page.main.querySelector('[data-register-error]');
  const muniSelect = form.municipality_id;
  const wardSelect = form.ward_id;
  const submit = form.querySelector('button[type="submit"]');
  const meterBar = page.main.querySelector('[data-meter-bar]');
  const meterLabel = page.main.querySelector('[data-meter-label]');

  function fillWards() {
    const m = municipalities.find((x) => x.id === Number(muniSelect.value));
    const wards = (m && m.wards) || [];
    wardSelect.innerHTML = `<option value="">${esc(t('auth.select_ward'))}</option>${wards.map((w) => `<option value="${w.id}">${esc(t('common.ward'))} ${esc(formatDigits(w.ward_number))} — ${esc(getLang() === 'ne' ? (w.name_ne || w.name_en) : (w.name_en || w.name_ne))}</option>`).join('')}`;
  }
  muniSelect.addEventListener('change', fillWards);
  fillWards();

  const sendOtp = form.querySelector('[data-send-otp]');
  if (sendOtp) {
    sendOtp.addEventListener('click', async () => {
      errorEl.hidden = true;
      const phone = form.phone.value.trim();
      if (!phone) { showFormError(errorEl, { detail: t('auth.phone_required') }); form.phone.focus(); return; }
      setButtonLoading(sendOtp, true, t('auth.send_otp'));
      try {
        await api('/auth/phone-otp', { method: 'POST', auth: false, body: { phone } });
        toast(t('auth.otp_sent'), 'success');
        form.phone_otp.focus();
      } catch (error) {
        showFormError(errorEl, error);
      } finally {
        setButtonLoading(sendOtp, false, t('auth.send_otp'));
      }
    });
  }

  form.password.addEventListener('input', () => {
    const info = passwordScore(form.password.value);
    meterBar.style.width = `${info.score * 25}%`;
    meterBar.style.background = info.color;
    meterLabel.textContent = info.label;
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorEl.hidden = true;
    const data = Object.fromEntries(new FormData(form).entries());
    if (!data.municipality_id || !data.ward_id || !data.full_name_en.trim() || !data.email.trim() || !data.password) {
      showFormError(errorEl, { detail: t('error.validation') });
      return;
    }
    if (data.full_name_ne.trim().length < 2) { showFormError(errorEl, { detail: t('error.validation') }); form.full_name_ne.focus(); return; }
    if (data.password.length < 10) { showFormError(errorEl, { detail: t('auth.password_hint') }); form.password.focus(); return; }
    if (data.password !== data.confirm_password) { showFormError(errorEl, { detail: t('auth.confirm_password') + ' = ' + t('error.validation') }); form.confirm_password.focus(); return; }
    if (!form.terms.checked) { showFormError(errorEl, { detail: t('help.terms_title') }); return; }
    if (ctx.phoneVerification && data.phone.trim() && !data.phone_otp.trim()) { showFormError(errorEl, { detail: t('auth.otp_hint') }); form.phone_otp.focus(); return; }
    setButtonLoading(submit, true, t('auth.register_btn'));
    try {
      await register({
        email: data.email.trim(), password: data.password, full_name_en: data.full_name_en.trim(), full_name_ne: data.full_name_ne.trim(),
        phone: data.phone.trim(), phone_otp: ctx.phoneVerification ? data.phone_otp.trim() || undefined : undefined,
        municipality_id: Number(data.municipality_id), ward_id: Number(data.ward_id), preferred_language: getLang(),
      });
      toast(t('auth.register_success'), 'success');
      navigate('/dashboard', { replace: true });
    } catch (error) {
      setButtonLoading(submit, false);
      showFormError(errorEl, error);
    }
  });
  return null;
}

// ---------------------------------------------------------------- forgot / reset
export async function renderForgot(container) {
  const page = authPage(container, `<form class="stack" data-forgot-form novalidate>
      <div data-forgot-error hidden></div>
      <div data-forgot-done hidden></div>
      <div class="field"><label for="forgot-email">${esc(t('auth.email'))}</label><input class="input" type="email" id="forgot-email" name="email" autocomplete="email" required></div>
      <button class="btn btn-lg w-full" type="submit">${esc(t('auth.forgot_btn'))}</button>
      <div class="auth-links"><a href="/login" data-link>${esc(t('auth.back_login'))}</a></div>
    </form>`);
  page.setHead(t('auth.forgot_title'), t('auth.forgot_sub'));
  const form = page.main.querySelector('[data-forgot-form]');
  const errorEl = page.main.querySelector('[data-forgot-error]');
  const doneEl = page.main.querySelector('[data-forgot-done]');
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorEl.hidden = true;
    const email = form.email.value.trim();
    if (!email) return;
    const submit = form.querySelector('button[type="submit"]');
    setButtonLoading(submit, true, t('auth.forgot_btn'));
    try {
      await api('/auth/forgot-password', { method: 'POST', body: { email }, auth: false, retry: false });
      doneEl.innerHTML = alertBox(t('auth.reset_sent'), { tone: 'success' });
      doneEl.hidden = false;
      form.reset();
    } catch (error) { showFormError(errorEl, error); }
    finally { setButtonLoading(submit, false); }
  });
  return null;
}

export async function renderReset(container, ctx) {
  const token = ctx.query.get('token') || '';
  const page = authPage(container, `<form class="stack" data-reset-form novalidate>
      <div data-reset-error hidden></div>
      ${!token ? alertBox(t('auth.reset_invalid'), { tone: 'warning' }) : ''}
      <div class="field"><label for="reset-password">${esc(t('auth.new_password'))}</label><input class="input" type="password" id="reset-password" name="password" autocomplete="new-password" minlength="10" required ${token ? '' : 'disabled'}></div>
      <div class="stack-sm"><div class="password-meter" aria-hidden="true"><span data-meter-bar></span></div><span class="field-help">${esc(t('auth.password_hint'))}</span></div>
      <div class="field"><label for="reset-confirm">${esc(t('auth.confirm_password'))}</label><input class="input" type="password" id="reset-confirm" name="confirm_password" autocomplete="new-password" minlength="10" required ${token ? '' : 'disabled'}></div>
      <button class="btn btn-lg w-full" type="submit" ${token ? '' : 'disabled'}>${esc(t('auth.reset_btn'))}</button>
      <div class="auth-links"><a href="/login" data-link>${esc(t('auth.back_login'))}</a></div>
    </form>`);
  page.setHead(t('auth.reset_title'), t('auth.reset_sub'));
  const form = page.main.querySelector('[data-reset-form]');
  const errorEl = page.main.querySelector('[data-reset-error]');
  const submit = form.querySelector('button[type="submit"]');
  const meterBar = page.main.querySelector('[data-meter-bar]');
  form.password.addEventListener('input', () => {
    const info = passwordScore(form.password.value);
    meterBar.style.width = `${info.score * 25}%`;
    meterBar.style.background = info.color;
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    errorEl.hidden = true;
    if (form.password.value.length < 10) { showFormError(errorEl, { detail: t('auth.password_hint') }); form.password.focus(); return; }
    if (form.password.value !== form.confirm_password.value) { showFormError(errorEl, { detail: t('error.validation') }); form.confirm_password.focus(); return; }
    setButtonLoading(submit, true, t('auth.reset_btn'));
    try {
      await api('/auth/reset-password', { method: 'POST', body: { token, new_password: form.password.value }, auth: false, retry: false });
      toast(t('auth.reset_done'), 'success');
      navigate('/login', { replace: true });
    } catch (error) {
      setButtonLoading(submit, false);
      showFormError(errorEl, error instanceof ApiError && error.status === 400 ? { code: 'INVALID_TOKEN' } : error);
    }
  });
  return null;
}

// ---------------------------------------------------------------- profile & security
export async function renderProfile(container, ctx) {
  let user = ctx.user;
  container.classList.add('container-narrow');
  const wrap = document.createElement('div');
  wrap.className = 'stack';
  wrap.innerHTML = `<div class="page-head"><div><h1>${esc(t('auth.profile_title'))}</h1><p>${esc(t('auth.profile_sub'))}</p></div></div>
    <div id="profile-grid" class="grid grid-2"></div>`;
  container.innerHTML = '';
  container.appendChild(wrap);
  const grid = wrap.querySelector('#profile-grid');

  function accountCard() {
    const u = ctx.user;
    return `<section class="card card-pad stack">
      <h2>${esc(t('auth.account_info'))}</h2>
      <dl class="summary-list">
        <div class="summary-row"><dt>${esc(t('auth.full_name_ne'))}</dt><dd>${esc(u.full_name_ne || '—')}</dd></div>
        <div class="summary-row"><dt>${esc(t('auth.full_name_en'))}</dt><dd>${esc(u.full_name_en || '—')}</dd></div>
        <div class="summary-row"><dt>${esc(t('auth.email'))}</dt><dd>${esc(u.email)}</dd></div>
        <div class="summary-row"><dt>${esc(t('auth.phone'))}</dt><dd>${esc(u.phone || '—')}</dd></div>
        <div class="summary-row"><dt>${esc(t('admin.user_role'))}</dt><dd>${esc(roleLabel(u.role))}</dd></div>
        <div class="summary-row"><dt>${esc(t('common.municipality'))}</dt><dd>${esc(u.municipality ? (getLang() === 'ne' ? (u.municipality.name_ne || u.municipality.name_en) : (u.municipality.name_en || u.municipality.name_ne)) : '—')}</dd></div>
        ${u.ward ? `<div class="summary-row"><dt>${esc(t('common.ward'))}</dt><dd>${esc(formatDigits(u.ward.ward_number))} — ${esc(getLang() === 'ne' ? (u.ward.name_ne || u.ward.name_en) : (u.ward.name_en || u.ward.name_ne))}</dd></div>` : ''}
        <div class="summary-row"><dt>${esc(t('common.created'))}</dt><dd>${esc(formatDate(u.created_at))}</dd></div>
      </dl>
    </section>`;
  }

  function passwordCard() {
    return `<section class="card card-pad stack">
      <h2>${esc(t('auth.change_password'))}</h2>
      <form data-password-form class="stack-sm" novalidate>
        <div data-password-error hidden></div>
        <div class="field"><label for="cp-current">${esc(t('auth.current_password'))}</label><input class="input" type="password" id="cp-current" name="current" autocomplete="current-password" required></div>
        <div class="field"><label for="cp-new">${esc(t('auth.new_password'))}</label><input class="input" type="password" id="cp-new" name="new" autocomplete="new-password" minlength="10" required></div>
        <div class="stack-sm"><div class="password-meter" aria-hidden="true"><span data-meter-bar></span></div><span class="field-help">${esc(t('auth.password_hint'))}</span></div>
        <div class="field"><label for="cp-confirm">${esc(t('auth.confirm_password'))}</label><input class="input" type="password" id="cp-confirm" name="confirm" autocomplete="new-password" minlength="10" required></div>
        <p class="field-help">${esc(t('auth.sessions_note'))}</p>
        <div><button type="submit" class="btn">${esc(t('auth.change_password'))}</button></div>
      </form>
    </section>`;
  }

  function securityCard() {
    const u = ctx.user;
    return `<section class="card card-pad stack">
      <h2>${esc(t('auth.security'))}</h2>
      ${u.totp_enabled
        ? alertBox(t('auth.twofa_enabled'), { tone: 'success' })
        : `<p class="muted text-sm">${esc(t('auth.twofa_setup_text'))}</p><div><button type="button" class="btn btn-secondary" data-2fa-start>${icon('shield')}${esc(t('auth.twofa_setup_title'))}</button></div>`}
      <div data-2fa-box hidden class="stack-sm">
        <div class="field"><label for="tfa-secret">${esc(t('auth.twofa_secret'))}</label><div class="input-group"><input class="input mono" id="tfa-secret" readonly data-2fa-secret><button type="button" class="btn btn-secondary" data-copy-secret>${icon('copy')}${esc(t('common.copy'))}</button></div></div>
        <div class="field"><label for="tfa-uri">${esc(t('auth.twofa_uri'))}</label><input class="input mono text-xs" id="tfa-uri" readonly data-2fa-uri></div>
        <form data-2fa-form class="stack-sm" novalidate>
          <div class="field"><label for="tfa-code">${esc(t('auth.twofa_code'))}</label><input class="input mono" id="tfa-code" name="code" inputmode="numeric" maxlength="8" autocomplete="one-time-code" required></div>
          <div><button type="submit" class="btn">${esc(t('auth.twofa_enable'))}</button></div>
        </form>
      </div>
    </section>`;
  }

  function prefsCard() {
    return `<section class="card card-pad stack">
      <h2>${esc(t('auth.preferences'))}</h2>
      <div class="field"><label for="pref-lang">${esc(t('auth.language'))}</label><select class="select" id="pref-lang" data-pref="lang"><option value="ne" ${getLang() === 'ne' ? 'selected' : ''}>नेपाली</option><option value="en" ${getLang() === 'en' ? 'selected' : ''}>English</option></select></div>
      <div class="field"><label for="pref-theme">${esc(t('auth.theme'))}</label><select class="select" id="pref-theme" data-pref="theme"><option value="light" ${getTheme() === 'light' ? 'selected' : ''}>${esc(t('auth.light'))}</option><option value="dark" ${getTheme() === 'dark' ? 'selected' : ''}>${esc(t('auth.dark'))}</option></select></div>
      <div class="field"><label for="pref-numerals">${esc(t('auth.numerals'))}</label><select class="select" id="pref-numerals" data-pref="numerals"><option value="ne" ${getNumerals() === 'ne' ? 'selected' : ''}>${esc(t('auth.numerals_ne'))}</option><option value="en" ${getNumerals() === 'en' ? 'selected' : ''}>${esc(t('auth.numerals_en'))}</option></select></div>
    </section>`;
  }

  function render() {
    grid.innerHTML = `${accountCard()}${passwordCard()}${securityCard()}${prefsCard()}`;
    wire();
  }

  function wire() {
    const pwForm = grid.querySelector('[data-password-form]');
    const pwError = grid.querySelector('[data-password-error]');
    const bar = pwForm.querySelector('[data-meter-bar]');
    pwForm.new.addEventListener('input', () => {
      const info = passwordScore(pwForm.new.value);
      bar.style.width = `${info.score * 25}%`; bar.style.background = info.color;
    });
    pwForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      pwError.hidden = true;
      if (pwForm.new.value.length < 10) { showFormError(pwError, { detail: t('auth.password_hint') }); return; }
      if (pwForm.new.value !== pwForm.confirm.value) { showFormError(pwError, { detail: t('error.validation') }); return; }
      const submit = pwForm.querySelector('button[type="submit"]');
      setButtonLoading(submit, true);
      try {
        await changePassword(pwForm.current.value, pwForm.new.value);
        toast(t('auth.password_changed'), 'success');
        navigate('/login', { replace: true });
      } catch (error) { setButtonLoading(submit, false); showFormError(pwError, error); }
    });

    const start2fa = grid.querySelector('[data-2fa-start]');
    if (start2fa) start2fa.addEventListener('click', async () => {
      setButtonLoading(start2fa, true);
      try {
        const data = await api('/auth/2fa/setup', { method: 'POST' });
        const box = grid.querySelector('[data-2fa-box]');
        box.hidden = false;
        grid.querySelector('[data-2fa-secret]').value = data.secret;
        grid.querySelector('[data-2fa-uri]').value = data.otpauth_uri;
        textToClipboard(data.secret);
        box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      } catch (error) { toast(errorMessage(error), 'danger'); }
      finally { setButtonLoading(start2fa, false); }
    });
    const copyBtn = grid.querySelector('[data-copy-secret]');
    if (copyBtn) copyBtn.addEventListener('click', () => { textToClipboard(grid.querySelector('[data-2fa-secret]').value); toast(t('common.copied'), 'success'); });
    const tfaForm = grid.querySelector('[data-2fa-form]');
    if (tfaForm) tfaForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const submit = tfaForm.querySelector('button[type="submit"]');
      setButtonLoading(submit, true);
      try {
        await api('/auth/2fa/verify', { method: 'POST', body: { code: tfaForm.code.value.trim() } });
        toast(t('auth.twofa_enabled_success'), 'success');
        ctx.user.totp_enabled = true;
        await reloadUser();
        render();
      } catch (error) { setButtonLoading(submit, false); toast(errorMessage(error), 'danger'); }
    });

    grid.querySelectorAll('[data-pref]').forEach((select) => select.addEventListener('change', async () => {
      const pref = select.dataset.pref;
      if (pref === 'lang') await setLang(select.value);
      else if (pref === 'theme') setTheme(select.value);
      else if (pref === 'numerals') setNumerals(select.value);
      navigate('/profile', { replace: true });
    }));
  }

  render();
  return null;
}

async function textToClipboard(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {
    const area = document.createElement('textarea');
    area.value = text; area.setAttribute('readonly', ''); area.className = 'sr-only';
    document.body.appendChild(area); area.select();
    try { document.execCommand('copy'); } catch { /* ignore */ }
    area.remove();
  }
}

void getCsrf; void langNow; void loadingBlock; void clearSession; void logout;
