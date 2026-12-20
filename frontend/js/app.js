// Application bootstrap: shell layouts, router, navigation, PWA registration and global error handling.
import { initI18n, t, applyStatic, applyTheme, getTheme, setTheme, setLang, getLang, getNumerals, setNumerals, localizedName, formatDigits, errorMessage, applyBranding } from './i18n.js';
import { api, ApiError } from './api.js';
import { getUser, restoreSession, logout, homeForRole, hasRole, clearSession, onAuthChange } from './auth.js';
import { matchRoute, navigate, currentQuery, installLinkInterceptor, currentPath } from './router.js';
import { icon, esc, toast, htmlToEl, loadingBlock, emptyState } from './components/ui.js';

const appState = { municipalities: [], currentMunicipality: null, demoMode: false, phoneVerification: false, cleanup: null, renderToken: 0, unread: 0, routeSeq: 0 };

const publicPages = () => import('./pages/public.js');
const authPages = () => import('./pages/auth.js');
const citizenPages = () => import('./pages/citizen.js');
const staffPages = () => import('./pages/staff.js');
const adminPages = () => import('./pages/admin.js');
const superPages = () => import('./pages/super.js');
const STAFF_ROLES = ['ward_clerk', 'ward_officer', 'municipality_admin'];

const ROUTES = [
  { path: '/', layout: 'public', titleKey: 'app.name', load: publicPages, fn: 'renderLanding' },
  { path: '/services', layout: 'public', titleKey: 'services.title', load: publicPages, fn: 'renderServices' },
  { path: '/services/:id', layout: 'public', titleKey: 'services.title', load: publicPages, fn: 'renderServiceDetail' },
  { path: '/track', layout: 'public', titleKey: 'track.title', load: publicPages, fn: 'renderTrack' },
  { path: '/track/:code', layout: 'public', titleKey: 'track.title', load: publicPages, fn: 'renderTrack' },
  { path: '/verify', layout: 'public', titleKey: 'verify.title', load: publicPages, fn: 'renderVerify' },
  { path: '/verify/:code', layout: 'public', titleKey: 'verify.title', load: publicPages, fn: 'renderVerify' },
  { path: '/payments/result', layout: 'public', titleKey: 'payment.result_title', load: publicPages, fn: 'renderPaymentResult' },
  { path: '/help', layout: 'public', titleKey: 'help.title', load: publicPages, fn: 'renderHelp' },
  { path: '/privacy', layout: 'public', titleKey: 'help.privacy_title', load: publicPages, fn: 'renderPrivacy' },
  { path: '/terms', layout: 'public', titleKey: 'help.terms_title', load: publicPages, fn: 'renderTerms' },

  { path: '/login', layout: 'auth', titleKey: 'auth.login_title', load: authPages, fn: 'renderLogin', guestOnly: true },
  { path: '/register', layout: 'auth', titleKey: 'auth.register_title', load: authPages, fn: 'renderRegister', guestOnly: true },
  { path: '/forgot-password', layout: 'auth', titleKey: 'auth.forgot_title', load: authPages, fn: 'renderForgot', guestOnly: true },
  { path: '/reset-password', layout: 'auth', titleKey: 'auth.reset_title', load: authPages, fn: 'renderReset', guestOnly: true },

  { path: '/dashboard', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.dash_title', load: citizenPages, fn: 'renderDashboard' },
  { path: '/requests', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.my_requests_title', load: citizenPages, fn: 'renderMyRequests' },
  { path: '/requests/new', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.wizard_title', load: citizenPages, fn: 'renderWizard' },
  { path: '/requests/:id/edit', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.edit_wizard_title', load: citizenPages, fn: 'renderWizard', props: { edit: true } },
  { path: '/requests/:id', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.detail_title', load: citizenPages, fn: 'renderRequestDetail' },
  { path: '/notifications', layout: 'citizen', roles: ['citizen'], titleKey: 'citizen.notifications_title', load: citizenPages, fn: 'renderNotifications' },
  { path: '/profile', layout: 'citizen', roles: ['citizen', 'ward_clerk', 'ward_officer', 'municipality_admin', 'super_admin'], titleKey: 'auth.profile_title', load: authPages, fn: 'renderProfile' },

  { path: '/staff', layout: 'staff', roles: STAFF_ROLES, titleKey: 'staff.dash_title', load: staffPages, fn: 'renderStaffDashboard' },
  { path: '/staff/queue', layout: 'staff', roles: STAFF_ROLES, titleKey: 'staff.queue_title', load: staffPages, fn: 'renderQueue' },
  { path: '/staff/my-work', layout: 'staff', roles: STAFF_ROLES, titleKey: 'staff.my_work_title', load: staffPages, fn: 'renderQueue', props: { assignedTo: 'me' } },
  { path: '/staff/requests/:id', layout: 'staff', roles: STAFF_ROLES, titleKey: 'staff.detail_title', load: staffPages, fn: 'renderStaffRequest' },

  { path: '/admin', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.dash_title', load: staffPages, fn: 'renderStaffDashboard', props: { adminOverview: true } },
  { path: '/admin/services', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.services_title', load: adminPages, fn: 'renderAdminServices' },
  { path: '/admin/services/new', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.new_service', load: adminPages, fn: 'renderAdminServiceEdit' },
  { path: '/admin/services/:id', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.edit_service', load: adminPages, fn: 'renderAdminServiceEdit' },
  { path: '/admin/certificate-templates', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.templates_title', load: adminPages, fn: 'renderAdminTemplates' },
  { path: '/admin/certificate-templates/new', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.new_template', load: adminPages, fn: 'renderAdminTemplateEdit' },
  { path: '/admin/certificate-templates/:id', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.templates_title', load: adminPages, fn: 'renderAdminTemplateEdit' },
  { path: '/admin/wards', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.wards_title', load: adminPages, fn: 'renderAdminWards' },
  { path: '/admin/users', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.users_title', load: adminPages, fn: 'renderAdminUsers' },
  { path: '/admin/holidays', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.holidays_title', load: adminPages, fn: 'renderAdminHolidays' },
  { path: '/admin/branding', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.branding_title', load: adminPages, fn: 'renderAdminBranding' },
  { path: '/admin/notification-templates', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.notif_templates_title', load: adminPages, fn: 'renderAdminNotificationTemplates' },
  { path: '/admin/audit-logs', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.audit_title', load: adminPages, fn: 'renderAdminAudit' },
  { path: '/admin/reports', layout: 'admin', roles: ['municipality_admin'], titleKey: 'admin.reports_title', load: adminPages, fn: 'renderAdminReports' },

  { path: '/super', layout: 'super', roles: ['super_admin'], titleKey: 'super.title', load: superPages, fn: 'renderSuperHome' },
  { path: '/super/municipalities/new', layout: 'super', roles: ['super_admin'], titleKey: 'super.add_municipality', load: superPages, fn: 'renderSuperMunicipalityEdit' },
  { path: '/super/municipalities/:id', layout: 'super', roles: ['super_admin'], titleKey: 'super.edit_municipality', load: superPages, fn: 'renderSuperMunicipalityEdit' },
  { path: '/super/admins', layout: 'super', roles: ['super_admin'], titleKey: 'super.admins_title', load: superPages, fn: 'renderSuperAdmins' },
];

// ---------------------------------------------------------------- navigation model
function navFor(role) {
  if (role === 'super_admin') {
    return {
      sections: [
        { label: t('super.title'), items: [
          { href: '/super', label: t('super.municipalities_title'), icon: 'building' },
          { href: '/super/admins', label: t('super.admins_title'), icon: 'users' },
        ] },
      ],
      home: '/super',
    };
  }
  if (role === 'municipality_admin') {
    return {
      sections: [
        { label: t('admin.section_general'), items: [
          { href: '/admin', label: t('admin.dash_title'), icon: 'dashboard' },
          { href: '/staff/queue', label: t('staff.queue_title'), icon: 'inbox' },
          { href: '/staff/my-work', label: t('staff.my_work_title'), icon: 'clipboard' },
        ] },
        { label: t('admin.section_services'), items: [
          { href: '/admin/services', label: t('admin.services_title'), icon: 'layers' },
          { href: '/admin/certificate-templates', label: t('admin.templates_title'), icon: 'file' },
          { href: '/admin/notification-templates', label: t('admin.notif_templates_title'), icon: 'bell' },
        ] },
        { label: t('admin.section_people'), items: [
          { href: '/admin/wards', label: t('admin.wards_title'), icon: 'mapPin' },
          { href: '/admin/users', label: t('admin.users_title'), icon: 'users' },
          { href: '/admin/holidays', label: t('admin.holidays_title'), icon: 'calendar' },
        ] },
        { label: t('admin.section_content'), items: [
          { href: '/admin/branding', label: t('admin.branding_title'), icon: 'palette' },
          { href: '/admin/reports', label: t('admin.reports_title'), icon: 'chart' },
          { href: '/admin/audit-logs', label: t('admin.audit_title'), icon: 'shield' },
        ] },
      ],
      home: '/admin',
    };
  }
  return {
    sections: [
      { label: t('nav.staff'), items: [
        { href: '/staff', label: t('staff.dash_title'), icon: 'dashboard' },
        { href: '/staff/queue', label: t('staff.queue_title'), icon: 'inbox' },
        { href: '/staff/my-work', label: t('staff.my_work_title'), icon: 'clipboard' },
      ] },
    ],
    home: '/staff',
  };
}

function brandMark() { return `<span class="brand-mark" aria-hidden="true"><img src="/assets/icons/nepal-emblem.svg" alt=""></span>`; }

function municipalityName() {
  const m = appState.currentMunicipality;
  return m ? localizedName(m, 'name') : t('app.name');
}

function publicBrand() {
  return `<a class="brand" href="/" data-link>${brandMark()}<span class="brand-text"><strong>${esc(t('app.name'))}</strong><small>${esc(municipalityName())}</small></span></a>`;
}

function toolsHtml() {
  const dark = getTheme() === 'dark';
  return `<button type="button" class="btn-icon" data-action="toggle-numerals" data-tip="${esc(t('a11y.numerals'))}" aria-label="${esc(t('a11y.numerals'))}" title="${esc(t('a11y.numerals'))}"><span class="fw-600 text-xs">${getNumerals() === 'ne' ? '०१' : '01'}</span></button>
    <button type="button" class="btn-icon" data-action="toggle-theme" data-tip="${esc(t('a11y.theme'))}" aria-label="${esc(t('a11y.theme'))}" title="${esc(t('a11y.theme'))}">${icon(dark ? 'sun' : 'moon')}</button>
    <button type="button" class="btn btn-ghost btn-sm" data-action="toggle-lang" data-tip="${esc(t('a11y.language'))}" aria-label="${esc(t('a11y.language'))}">${icon('globe')}<span>${getLang() === 'ne' ? 'EN' : getLang() === 'en' ? 'अवधी' : 'नेपाली'}</span></button>`;
}

function bellHtml(user) {
  const unread = appState.unread || 0;
  return `<button type="button" class="btn-icon" data-action="go-notifications" aria-label="${esc(t('nav.notifications'))}" title="${esc(t('nav.notifications'))}" style="position:relative">${icon('bell')}${unread > 0 ? `<span class="badge" style="position:absolute;top:-2px;right:-2px;padding:0 5px;font-size:0.62rem">${esc(formatDigits(unread > 99 ? '99+' : unread))}</span>` : ''}</button>`;
}

function userMenuHtml(user) {
  return `<div class="user-menu">
    <button type="button" class="btn btn-secondary btn-sm" data-action="toggle-user-menu" aria-haspopup="menu" aria-expanded="false"><span class="fw-600" style="max-width:110px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(localizedUserName(user))}</span>${icon('chevronDown')}</button>
    <div class="user-menu-pop" role="menu" hidden data-user-menu>
      <div class="um-head"><strong>${esc(localizedUserName(user))}</strong><span>${esc(user.email)}</span><span class="badge mt-2" data-status="DRAFT">${esc(t(`role.${user.role}`))}</span></div>
      <a href="/profile" data-link role="menuitem">${icon('user')}${esc(t('nav.profile'))}</a>
      <a href="/notifications" data-link role="menuitem">${icon('bell')}${esc(t('nav.notifications'))}</a>
      <button type="button" data-action="logout" role="menuitem">${icon('logout')}${esc(t('nav.logout'))}</button>
    </div>
  </div>`;
}
function localizedUserName(user) {
  const lang = getLang();
  return lang === 'ne' ? (user.full_name_ne || user.full_name_en) : (user.full_name_en || user.full_name_ne);
}

function publicHeader(user) {
  const p = currentPath();
  const link = (href, key) => `<a href="${href}" data-link ${p === href ? 'aria-current="page"' : ''}>${esc(t(key))}</a>`;
  return `<header class="site-header"><div class="container header-inner">
    ${publicBrand()}
    <nav class="nav-links" aria-label="${esc(t('nav.home'))}">
      ${link('/services', 'nav.services')}${link('/track', 'nav.track')}${link('/verify', 'nav.verify')}${link('/help', 'nav.help')}
    </nav>
    <div class="header-tools">
      ${toolsHtml()}
      ${user ? bellHtml(user) : ''}
      <div class="header-actions">
        ${user ? `<a class="btn btn-secondary btn-sm" href="${homeForRole(user.role)}" data-link>${icon('dashboard')}${esc(t('nav.dashboard'))}</a>${userMenuHtml(user)}`
          : `<a class="btn btn-ghost btn-sm" href="/login" data-link>${esc(t('nav.login'))}</a><a class="btn btn-sm" href="/register" data-link>${esc(t('nav.register'))}</a>`}
      </div>
      <button type="button" class="btn-icon menu-btn" data-action="open-drawer" aria-label="${esc(t('a11y.menu'))}">${icon('menu')}</button>
    </div>
  </div></header>`;
}

function publicFooter() {
  const m = appState.currentMunicipality;
  const year = new Date().getFullYear();
  return `<footer class="site-footer"><div class="container">
    <div class="footer-grid">
      <div><a class="brand" href="/" data-link>${brandMark()}<span class="brand-text"><strong>${esc(t('app.name'))}</strong><small>${esc(municipalityName())}</small></span></a>
        <p class="mt-2" style="max-width:46ch">${esc(t('footer.about_text'))}</p></div>
      <div><h4>${esc(t('footer.quick_links'))}</h4><a href="/services" data-link>${esc(t('nav.services'))}</a><a href="/track" data-link>${esc(t('nav.track'))}</a><a href="/verify" data-link>${esc(t('nav.verify'))}</a><a href="/register" data-link>${esc(t('nav.register'))}</a></div>
      <div><h4>${esc(t('footer.support'))}</h4><a href="/help" data-link>${esc(t('nav.help'))}</a><a href="/privacy" data-link>${esc(t('footer.privacy'))}</a><a href="/terms" data-link>${esc(t('footer.terms'))}</a></div>
      <div><h4>${esc(t('footer.contact'))}</h4>
        ${m && m.address ? `<p class="subtle">${esc(m.address)}</p>` : ''}
        ${m && m.contact_phone ? `<p class="subtle">${esc(m.contact_phone)}</p>` : ''}
        ${m && m.contact_email ? `<p class="subtle">${esc(m.contact_email)}</p>` : ''}
        ${m && m.office_hours ? `<p class="subtle">${esc(m.office_hours)}</p>` : ''}
      </div>
    </div>
    <div class="footer-bottom"><span>${esc(t('footer.rights', { year: formatDigits(year), municipality: municipalityName() }))}</span>${appState.demoMode ? `<span>${esc(t('footer.demo_note'))}</span>` : ''}</div>
  </div></footer>`;
}

function bottomNav(user) {
  const p = currentPath();
  const item = (href, key, iconName, exact = true) => `<a href="${href}" data-link ${(exact ? p === href : p.startsWith(href)) ? 'aria-current="page"' : ''}>${icon(iconName)}<span>${esc(t(key))}</span></a>`;
  return `<nav class="bottom-nav" aria-label="${esc(t('nav.dashboard'))}">
    ${item('/dashboard', 'nav.home', 'home')}${item('/requests', 'nav.requests', 'file', false)}${item('/requests/new', 'nav.new_request', 'plus')}${item('/notifications', 'nav.notifications', 'bell')}${item('/profile', 'nav.profile', 'user')}
  </nav>`;
}

function drawerHtml(user, workspace = false) {
  const nav = workspace && user ? navFor(user.role) : null;
  const publicLinks = `<a href="/" data-link>${icon('home')}${esc(t('nav.home'))}</a><a href="/services" data-link>${icon('layers')}${esc(t('nav.services'))}</a><a href="/track" data-link>${icon('search')}${esc(t('nav.track'))}</a><a href="/verify" data-link>${icon('shield')}${esc(t('nav.verify'))}</a><a href="/help" data-link>${icon('info')}${esc(t('nav.help'))}</a>`;
  let navHtml = publicLinks;
  if (workspace && nav) {
    navHtml = nav.sections.map((section) => `<div class="side-nav-label">${esc(section.label)}</div>${section.items.map((it) => `<a href="${it.href}" data-link>${icon(it.icon)}${esc(it.label)}</a>`).join('')}`).join('');
  } else if (user) {
    navHtml = `<a href="${homeForRole(user.role)}" data-link>${icon('dashboard')}${esc(t('nav.dashboard'))}</a>${publicLinks}`;
  }
  return `<div class="drawer-backdrop" data-drawer-close></div>
    <aside class="drawer open" role="dialog" aria-modal="true" aria-label="${esc(t('a11y.menu'))}">
      <div class="drawer-head">${publicBrand()}<button type="button" class="btn-icon" data-drawer-close aria-label="${esc(t('common.close'))}">${icon('x')}</button></div>
      <nav>${navHtml}</nav>
      <div class="drawer-section row">
        ${toolsHtml()}
      </div>
      <div class="drawer-section">
        ${user ? `<button type="button" class="btn btn-secondary w-full" data-action="logout">${icon('logout')}${esc(t('nav.logout'))}</button>` : `<a class="btn w-full" href="/login" data-link>${esc(t('nav.login'))}</a><a class="btn btn-secondary w-full mt-2" href="/register" data-link>${esc(t('nav.register'))}</a>`}
      </div>
    </aside>`;
}

function openDrawer(user, workspace = false) {
  const wrap = htmlToEl(`<div data-drawer-root>${drawerHtml(user, workspace)}</div>`);
  document.body.appendChild(wrap);
  applyStatic(wrap);
  const close = () => { wrap.remove(); document.removeEventListener('keydown', escHandler); };
  const escHandler = (event) => { if (event.key === 'Escape') close(); };
  document.addEventListener('keydown', escHandler);
  wrap.querySelectorAll('[data-drawer-close]').forEach((el) => el.addEventListener('click', close));
  wrap.querySelectorAll('a[data-link]').forEach((a) => a.addEventListener('click', close));
  wrap.querySelectorAll('[data-action="logout"]').forEach((btn) => btn.addEventListener('click', () => { close(); doLogout(); }));
  const focusable = wrap.querySelector('a, button');
  if (focusable) focusable.focus();
}

function workspaceShell(user, layout) {
  const nav = navFor(user.role);
  const p = currentPath();
  const active = (href) => {
    if (href === nav.home) return p === href;
    if (href === '/staff/queue') return p === '/staff/queue' || /^\/staff\/requests\/\d+/.test(p);
    return p === href || p.startsWith(`${href}/`);
  };
  const side = nav.sections.map((section) => `<div class="side-nav-label">${esc(section.label)}</div>${section.items.map((it) => `<a href="${it.href}" data-link ${active(it.href) ? 'aria-current="page"' : ''}>${icon(it.icon)}<span>${esc(it.label)}</span></a>`).join('')}`).join('');
  return `<div class="workspace">
    <aside class="sidebar" aria-label="${esc(t('admin.menu'))}">
      <a class="brand" href="${nav.home}" data-link>${brandMark()}<span class="brand-text"><strong>${esc(t('app.name'))}</strong><small>${esc(municipalityName())}</small></span></a>
      <nav class="side-nav" aria-label="${esc(t('admin.menu'))}">${side}</nav>
      <div class="sidebar-foot">
        <a class="btn btn-ghost btn-sm w-full" href="/" data-link>${icon('globe')}${esc(t('nav.public_site'))}</a>
      </div>
    </aside>
    <div class="workspace-main">
      <header class="workspace-topbar">
        <button type="button" class="btn-icon menu-btn" data-action="open-drawer" aria-label="${esc(t('a11y.menu'))}">${icon('menu')}</button>
        <span class="tb-title grow">${esc(municipalityName())} · ${esc(t(`role.${user.role}`))}</span>
        ${toolsHtml()}
        ${bellHtml(user)}
        ${userMenuHtml(user)}
      </header>
      <main id="main" class="workspace-content" tabindex="-1"></main>
    </div>
  </div>`;
}

function layoutHtml(route, user) {
  if (route.layout === 'staff' || route.layout === 'admin' || route.layout === 'super') return workspaceShell(user, route.layout);
  const offline = `<div class="offline-banner" data-offline-banner hidden>${esc(t('common.offline'))}</div>`;
  if (route.layout === 'citizen' && user) {
    return `<div class="app-shell">${publicHeader(user)}${offline}<main id="main" class="page container has-bottom-nav" tabindex="-1"></main>${publicFooter()}${bottomNav(user)}</div>`;
  }
  return `<div class="app-shell">${publicHeader(user)}${offline}<main id="main" class="page" tabindex="-1"><div class="container"></div></main>${publicFooter()}</div>`;
}

function setBanner() {
  document.querySelectorAll('[data-offline-banner]').forEach((el) => { el.hidden = navigator.onLine; });
}

async function loadRuntimeConfig() {
  try {
    const cfg = await api('/public/config', { auth: false, retry: false });
    appState.demoMode = cfg.demo_mode === true;
    appState.phoneVerification = cfg.phone_verification === true;
  } catch {
    appState.demoMode = false;
    appState.phoneVerification = false;
  }
}

// ---------------------------------------------------------------- page render
async function loadBranding(force = false) {
  try {
    const data = await api('/public/municipalities', { auth: false, retry: false });
    appState.municipalities = data.items || [];
    try { localStorage.setItem('sewa.municipalities', JSON.stringify(appState.municipalities)); } catch { /* quota */ }
  } catch {
    try { appState.municipalities = JSON.parse(localStorage.getItem('sewa.municipalities') || '[]'); } catch { appState.municipalities = []; }
  }
  pickMunicipality(force);
}

function pickMunicipality(force = false) {
  const user = getUser();
  const list = appState.municipalities;
  if (!list.length) { appState.currentMunicipality = null; return; }
  if (user && user.municipality_id) {
    const own = list.find((m) => m.id === user.municipality_id);
    if (own) { appState.currentMunicipality = own; return; }
  }
  if (!force && appState.currentMunicipality) {
    const again = list.find((m) => m.id === appState.currentMunicipality.id);
    if (again) { appState.currentMunicipality = again; return; }
  }
  const savedId = Number(localStorage.getItem('sewa.municipality') || 0);
  appState.currentMunicipality = list.find((m) => m.id === savedId) || list[0];
}

export function selectMunicipality(id) {
  const found = appState.municipalities.find((m) => m.id === Number(id));
  if (!found) return;
  appState.currentMunicipality = found;
  try { localStorage.setItem('sewa.municipality', String(found.id)); } catch { /* ignore */ }
  applyBrandingSafe();
}

function applyBrandingSafe() {
  const root = document.documentElement.style;
  ['--primary', '--primary-600', '--primary-700'].forEach((p) => root.removeProperty(p));
  const m = appState.currentMunicipality;
  if (m) applyBranding(m);
}

async function refreshUnread() {
  const user = getUser();
  if (!user) { appState.unread = 0; return; }
  try {
    const data = await api('/notifications?page_size=1', { retry: false });
    appState.unread = data.unread || 0;
  } catch { appState.unread = 0; }
}

function refreshBell() {
  document.querySelectorAll('[data-action="go-notifications"]').forEach((old) => {
    const user = getUser();
    if (!user) return;
    old.outerHTML = bellHtml(user);
  });
}

async function renderApp({ preserveScroll = false } = {}) {
  const token = ++appState.routeSeq;
  const path = window.location.pathname;
  const query = currentQuery();
  const matched = matchRoute(ROUTES, path);
  const user = getUser();
  if (appState.cleanup) {
    try { appState.cleanup(); } catch (error) { console.error(error); }
    appState.cleanup = null;
  }
  const scrollY = preserveScroll ? window.scrollY : 0;

  if (!matched) {
    appState.cleanup = showStandalone(user, notFoundHtml(user, path));
    return;
  }
  const { route, params } = matched;

  if (route.guestOnly && user) { navigate(homeForRole(user.role), { replace: true }); return; }
  if (route.roles && !user) {
    const next = encodeURIComponent(`${path}${window.location.search}`);
    navigate(`/login?next=${next}`, { replace: true });
    toast(t('common.session_expired'), 'info');
    return;
  }
  if (route.roles && !route.roles.includes(user.role)) {
    appState.cleanup = showStandalone(user, forbiddenHtml(user, route));
    return;
  }

  // Build the shell.
  const root = document.getElementById('app');
  root.innerHTML = layoutHtml(route, user);
  applyTheme(getTheme());
  applyBrandingSafe();
  applyStatic(root);
  setBanner();
  setActiveNav();
  const main = document.getElementById('main');
  const container = main.querySelector('.container') || main;
  container.innerHTML = loadingBlock();

  const ctx = {
    params, query, user, navigate,
    get municipality() { return appState.currentMunicipality; },
    get municipalities() { return appState.municipalities; },
    get demoMode() { return appState.demoMode; },
    get phoneVerification() { return appState.phoneVerification; },
    selectMunicipality,
    reloadShell: async () => { await refreshUnread(); refreshBell(); },
    refreshChrome: () => { try { applyTheme(getTheme()); applyBrandingSafe(); } catch { /* ignore */ } refreshBell(); },
    setPageTitle: (title) => { document.title = `${title} · ${t('app.name')}`; },
  };

  try {
    const mod = await route.load();
    if (token !== appState.routeSeq) return;
    const renderer = mod[route.fn];
    if (typeof renderer !== 'function') throw new Error(`Missing page renderer: ${route.fn}`);
    const cleanup = await renderer(container, ctx, route.props || {});
    if (token !== appState.routeSeq) { if (typeof cleanup === 'function') cleanup(); return; }
    appState.cleanup = typeof cleanup === 'function' ? cleanup : null;
  } catch (error) {
    if (token !== appState.routeSeq) return;
    console.error(error);
    if (error instanceof ApiError && error.status === 401) return; // global handler redirects
    if (error instanceof ApiError && error.status === 403) { container.innerHTML = forbiddenHtml(user, route); return; }
    container.innerHTML = `<div class="container-narrow"><div class="card empty"><div class="empty-icon" aria-hidden="true">${icon('alertTriangle')}</div><h2>${esc(t('common.something_wrong'))}</h2><p>${esc(errorMessage(error))}</p><button type="button" class="btn mt-2" data-action="reload">${icon('refresh')}${esc(t('common.retry'))}</button></div></div>`;
  }
  document.title = `${t(route.titleKey || 'app.name')} · ${t('app.name')}`;
  if (preserveScroll) window.scrollTo({ top: scrollY, behavior: 'instant' });
  else window.scrollTo({ top: 0, behavior: 'instant' });
  void refreshUnread().then(() => { if (token === appState.routeSeq) refreshBell(); });
}

function setActiveNav() {
  // aria-current is set by nav builders from currentPath; anchors inside content are page-level.
}

function showStandalone(user, html) {
  const root = document.getElementById('app');
  root.innerHTML = `<div class="app-shell">${publicHeader(user)}<main id="main" class="page" tabindex="-1"><div class="container">${html}</div></main>${publicFooter()}</div>`;
  applyStatic(root);
  return null;
}

function notFoundHtml(user, path) {
  return `<div class="card empty"><div class="empty-icon" aria-hidden="true">${icon('search')}</div><h1>${esc(t('common.not_found'))}</h1><p>${esc(path)}</p><a class="btn mt-2" href="${user ? homeForRole(user.role) : '/'}" data-link>${esc(t('nav.home'))}</a></div>`;
}
function forbiddenHtml(user, route) {
  return `<div class="card empty"><div class="empty-icon" aria-hidden="true">${icon('lock')}</div><h1>${esc(t('common.forbidden'))}</h1><p>${esc(t(`role.${user.role}`))} · ${esc(route.path)}</p><a class="btn mt-2" href="${homeForRole(user.role)}" data-link>${esc(t('nav.dashboard'))}</a></div>`;
}

async function doLogout() {
  await logout();
  toast(t('auth.logout_success'), 'success');
  navigate('/login', { replace: true });
}

// ---------------------------------------------------------------- global actions
async function toggleThemeAction() {
  setTheme(getTheme() === 'dark' ? 'light' : 'dark');
  await renderApp({ preserveScroll: true });
}

function actionHandler(event) {
  const target = event.target.closest('[data-action]');
  if (!target) return;
  const action = target.dataset.action;
  if (action === 'toggle-theme') { event.preventDefault(); toggleThemeAction(); }
  else if (action === 'toggle-lang') { event.preventDefault(); setLang(getLang() === 'ne' ? 'en' : getLang() === 'en' ? 'awa' : 'ne').then(() => renderApp({ preserveScroll: true })); }
  else if (action === 'toggle-numerals') { event.preventDefault(); setNumerals(getNumerals() === 'ne' ? 'en' : 'ne'); renderApp({ preserveScroll: true }); }
  else if (action === 'toggle-user-menu') {
    event.preventDefault();
    const menu = target.closest('.user-menu').querySelector('[data-user-menu]');
    const willOpen = menu.hidden;
    document.querySelectorAll('[data-user-menu]').forEach((m) => { m.hidden = true; });
    document.querySelectorAll('[data-action="toggle-user-menu"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
    menu.hidden = !willOpen;
    target.setAttribute('aria-expanded', String(willOpen));
  } else if (action === 'open-drawer') {
    event.preventDefault();
    const inWorkspace = Boolean(target.closest('.workspace'));
    openDrawer(getUser(), inWorkspace);
  } else if (action === 'logout') { event.preventDefault(); doLogout(); }
  else if (action === 'go-notifications') {
    event.preventDefault();
    const user = getUser();
    if (!user) { navigate('/login'); return; }
    navigate(user.role === 'citizen' ? '/notifications' : '/profile');
  } else if (action === 'reload') { event.preventDefault(); renderApp({ preserveScroll: true }); }
}

function installGlobalListeners() {
  document.addEventListener('click', actionHandler);
  document.addEventListener('click', (event) => {
    if (!event.target.closest('.user-menu')) {
      document.querySelectorAll('[data-user-menu]').forEach((m) => { m.hidden = true; });
      document.querySelectorAll('[data-action="toggle-user-menu"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
    }
  });
  window.addEventListener('popstate', () => renderApp());
  window.addEventListener('online', () => { setBanner(); toast(t('common.online'), 'success', { duration: 2500 }); });
  window.addEventListener('offline', () => { setBanner(); toast(t('common.offline'), 'warning', { duration: 5000 }); });
  window.addEventListener('sewa:unauthorized', () => {
    clearSession();
    const path = window.location.pathname;
    if (!['/login', '/register', '/forgot-password', '/reset-password'].includes(path)) {
      const isProtected = ROUTES.some((r) => r.roles && matchRoute([r], path));
      if (isProtected) navigate(`/login?next=${encodeURIComponent(path + window.location.search)}`, { replace: true });
    }
  });
  window.addEventListener('sewa:password-change-required', () => {
    toast(t('auth.sessions_note'), 'warning');
    navigate('/profile', { replace: true });
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && getUser()) refreshUnread().then(refreshBell);
  });
}

function installServiceWorker() {
  if (!('serviceWorker' in navigator)) return;
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').then((registration) => {
      registration.addEventListener('updatefound', () => {
        const sw = registration.installing;
        if (!sw) return;
        sw.addEventListener('statechange', () => {
          if (sw.state === 'installed' && navigator.serviceWorker.controller) {
            const node = toast(t('app.name'), 'info', { duration: 12000, action: { label: t('common.refresh'), onClick: () => window.location.reload() } });
            if (node) node.dataset.update = 'true';
          }
        });
      });
    }).catch(() => { /* PWA is optional */ });
  });
}

async function bootstrap() {
  applyTheme(getTheme());
  try {
    await initI18n();
  } catch (error) {
    console.error('i18n init failed', error);
  }
  installGlobalListeners();
  installLinkInterceptor();
  await restoreSession();
  await loadRuntimeConfig();
  await loadBranding(true);
  applyBrandingSafe();
  installServiceWorker();
  if (!document.getElementById('app').querySelector('.app-shell')) { /* initial boot splash replaced below */ }
  await renderApp();
}

onAuthChange(() => { /* navigation handled by callers */ });
void hasRole;
void STAFF_ROLES;
void bootstrap();
