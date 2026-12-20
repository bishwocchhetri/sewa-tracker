// Internationalisation (Nepali default, English toggle), numerals, dates and theme preferences.
import { isoToBs, formatBsParts, toNepaliDigits, fromNepaliDigits } from './bs.js';

const STRINGS = {};
const listeners = new Set();
const warned = new Set();
// Awadhi is written in Devanagari like Nepali and falls back to it for missing strings.
const LANGS = ['ne', 'en', 'awa'];
const FALLBACKS = { ne: [], en: [], awa: ['ne'] };
let lang = 'ne';
let numerals = 'ne';

const PREF_KEYS = { lang: 'sewa.lang', numerals: 'sewa.numerals', theme: 'sewa.theme' };

function lookup(dict, key) {
  if (!dict) return undefined;
  return key.split('.').reduce((acc, part) => (acc && typeof acc === 'object' ? acc[part] : undefined), dict);
}

async function loadLanguage(code) {
  if (STRINGS[code]) return;
  const response = await fetch(`/i18n/${code}.json`, { cache: 'no-cache' });
  if (!response.ok) throw new Error(`Failed to load language ${code}`);
  STRINGS[code] = await response.json();
}

export async function initI18n() {
  const saved = localStorage.getItem(PREF_KEYS.lang);
  lang = LANGS.includes(saved) ? saved : 'ne';
  numerals = localStorage.getItem(PREF_KEYS.numerals) === 'en' ? 'en' : 'ne';
  const needed = [...new Set([lang, 'ne', 'en', ...(FALLBACKS[lang] || [])])];
  await Promise.all(needed.map((code) => loadLanguage(code)));
  document.documentElement.lang = lang;
  applyStatic();
  return lang;
}

export function getLang() { return lang; }
export function getNumerals() { return numerals; }

export async function setLang(code) {
  if (!LANGS.includes(code)) return;
  await loadLanguage(code);
  lang = code;
  localStorage.setItem(PREF_KEYS.lang, code);
  document.documentElement.lang = code;
  applyStatic();
  emit();
}

export function setNumerals(value) {
  numerals = value === 'en' ? 'en' : 'ne';
  localStorage.setItem(PREF_KEYS.numerals, numerals);
  emit();
}

export function getTheme() {
  const saved = localStorage.getItem(PREF_KEYS.theme);
  if (saved === 'dark' || saved === 'light') return saved;
  return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

export function applyTheme(theme = getTheme()) {
  document.documentElement.dataset.theme = theme === 'dark' ? 'dark' : 'light';
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', theme === 'dark' ? '#0b1120' : '#1d4ed8');
}

export function setTheme(theme) {
  const value = theme === 'dark' ? 'dark' : 'light';
  localStorage.setItem(PREF_KEYS.theme, value);
  applyTheme(value);
  emit();
}

export function onLocaleChange(fn) { listeners.add(fn); return () => listeners.delete(fn); }
function emit() {
  listeners.forEach((fn) => { try { fn(); } catch (error) { console.error(error); } });
  window.dispatchEvent(new CustomEvent('sewa:locale'));
}

export function t(key, vars = {}) {
  let value = lookup(STRINGS[lang], key);
  for (const fallback of FALLBACKS[lang] || []) {
    if (value === undefined) value = lookup(STRINGS[fallback], key);
  }
  if (value === undefined) value = lookup(STRINGS.en, key);
  if (value === undefined) {
    if (!warned.has(key)) { warned.add(key); console.warn(`[i18n] missing key: ${key}`); }
    return key;
  }
  if (typeof value !== 'string') return key;
  return value.replace(/\{(\w+)\}/g, (_, name) => (vars[name] !== undefined && vars[name] !== null ? String(vars[name]) : `{${name}}`));
}

export function applyStatic(root = document) {
  root.querySelectorAll('[data-i18n]').forEach((el) => { el.textContent = t(el.dataset.i18n); });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => { el.setAttribute('placeholder', t(el.dataset.i18nPlaceholder)); });
  root.querySelectorAll('[data-i18n-aria]').forEach((el) => { el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
  root.querySelectorAll('[data-i18n-title]').forEach((el) => { el.setAttribute('title', t(el.dataset.i18nTitle)); });
}

// ---------------------------------------------------------------- formatting
export function num(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return '';
  const formatted = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(Number(value));
  return numerals === 'ne' ? toNepaliDigits(formatted) : formatted;
}

export function money(value) {
  const n = Number(value || 0);
  return lang === 'ne' || lang === 'awa' ? `रु. ${num(n)}` : `NPR ${num(n)}`;
}

export function formatDigits(text) {
  return numerals === 'ne' ? toNepaliDigits(String(text)) : String(text);
}

export function formatDate(iso) {
  if (!iso) return '—';
  try {
    const parts = isoToBs(iso);
    return formatBsParts(parts, lang, numerals);
  } catch {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    return formatDigits(d.toISOString().slice(0, 10));
  }
}

export function formatDateTime(iso) {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  let time = '';
  try {
    time = new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kathmandu', hour: '2-digit', minute: '2-digit', hour12: false }).format(d);
  } catch { time = `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`; }
  return `${formatDate(iso)}, ${formatDigits(time)}`;
}

export function formatTime(iso) {
  const d = iso ? new Date(iso) : new Date();
  try {
    return formatDigits(new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Kathmandu', hour: '2-digit', minute: '2-digit', hour12: false }).format(d));
  } catch { return formatDigits(`${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`); }
}

export function statusLabel(status) { return t(`status.${status}`); }
export function paymentStatusLabel(status) { return t(`payment_status.${status}`); }
export function roleLabel(role) { return t(`role.${role}`); }
export function localizedName(obj, base = 'name') {
  if (!obj) return '';
  return lang === 'en' ? (obj[`${base}_en`] || obj[`${base}_ne`] || '') : (obj[`${base}_ne`] || obj[`${base}_en`] || '');
}

export function slaInfo(request) {
  const now = Date.now();
  const due = request.due_date ? new Date(request.due_date).getTime() : null;
  const active = !['COMPLETED', 'REJECTED', 'CANCELLED', 'DRAFT'].includes(request.status);
  if (!due || !active) return null;
  const diff = due - now;
  const days = Math.ceil(Math.abs(diff) / 86400000);
  if (request.is_overdue || diff < 0) return { tone: 'overdue', text: t('sla.overdue', { days: formatDigits(days) }) };
  if (diff <= 24 * 3600000) return { tone: 'soon', text: diff <= 0 ? t('sla.due_on') : t('sla.due_soon', { hours: formatDigits(Math.ceil(diff / 3600000)) }) };
  return { tone: 'ok', text: t('sla.on_track', { days: formatDigits(days) }) };
}

export function errorMessage(error) {
  const code = error && error.code;
  if (code) {
    const key = `error.${String(code).toLowerCase()}`;
    const translated = lookup(STRINGS[lang], key) ?? lookup(STRINGS.en, key);
    if (typeof translated === 'string' && translated !== key) return t(key, { mb: error.meta?.mb || 10 });
  }
  if (error && error.status === 0) return t('error.network');
  return (error && (error.detail || error.message)) || t('error.generic');
}

export function greetingName(user) {
  if (!user) return '';
  return lang === 'en' ? (user.full_name_en || user.full_name_ne) : (user.full_name_ne || user.full_name_en);
}

export function applyBranding(municipality) {
  if (!municipality) return;
  const color = municipality.primary_color;
  if (color && /^#[0-9a-fA-F]{6}$/.test(color)) {
    const shade = (hex, factor) => {
      const n = parseInt(hex.slice(1), 16);
      const r = Math.round(((n >> 16) & 255) * factor);
      const g = Math.round(((n >> 8) & 255) * factor);
      const b = Math.round((n & 255) * factor);
      return `#${[r, g, b].map((v) => Math.min(255, v).toString(16).padStart(2, '0')).join('')}`;
    };
    const root = document.documentElement.style;
    // Only override when the brand colour is dark enough for white foreground text.
    const n = parseInt(color.slice(1), 16);
    const luminance = (0.299 * ((n >> 16) & 255) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
    if (getTheme() !== 'dark' && luminance < 0.72) {
      root.setProperty('--primary', color);
      root.setProperty('--primary-600', shade(color, 0.9));
      root.setProperty('--primary-700', shade(color, 0.78));
    }
  }
}

export { toNepaliDigits, fromNepaliDigits };
