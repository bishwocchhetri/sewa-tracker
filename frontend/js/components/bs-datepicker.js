// Bikram Sambat date picker component (no external library).
import { BS_START_YEAR, BS_END_YEAR, BS_MONTHS_NE, BS_MONTHS_EN, BS_WEEKDAYS_NE, BS_WEEKDAYS_EN, bsMonthDays, bsToAd, adToBs, formatBsParts } from '../bs.js';
import { getLang, getNumerals, t, formatDigits, toNepaliDigits, fromNepaliDigits } from '../i18n.js';
import { icon, esc } from './ui.js';

/**
 * Create a BS date picker.
 * @param {object} opts { id, value (BS "YYYY-MM-DD" or ""), onChange(value), required, ariaLabel, placeholder, disabled }
 * @returns {{el: HTMLElement, getValue: () => string, setValue: (v: string) => void, destroy: () => void}}
 */
export function createBsDatePicker({ id, value = '', onChange = null, required = false, ariaLabel = '', placeholder = '', disabled = false } = {}) {
  const inputId = id || `bsdp-${Math.random().toString(36).slice(2, 9)}`;
  const lang = getLang();
  const numerals = getNumerals();
  const months = lang === 'ne' ? BS_MONTHS_NE : BS_MONTHS_EN;
  const weekdays = lang === 'ne' ? BS_WEEKDAYS_NE : BS_WEEKDAYS_EN;
  let currentValue = /^\d{4}-\d{2}-\d{2}$/.test(value || '') ? value : '';
  const today = adToBs(new Date(Date.UTC(new Date().getFullYear(), new Date().getMonth(), new Date().getDate())));
  let viewYear = today.year;
  let viewMonth = today.month;
  if (currentValue) {
    const [y, m] = currentValue.split('-').map(Number);
    if (y >= BS_START_YEAR && y <= BS_END_YEAR && m >= 1 && m <= 12) { viewYear = y; viewMonth = m; }
  }
  let open = false;

  const wrap = document.createElement('div');
  wrap.className = 'bsdp';
  wrap.innerHTML = `<input type="text" class="input" id="${esc(inputId)}" autocomplete="off" inputmode="numeric"
      placeholder="${esc(placeholder || toNepaliDigits('YYYY-MM-DD'))}" aria-label="${esc(ariaLabel)}" ${required ? 'required' : ''} ${disabled ? 'disabled' : ''}
      value="${esc(formatDisplay(currentValue))}">
    <input type="hidden" name="${esc(id || '')}" value="${esc(currentValue)}">
    <div class="bsdp-pop" role="dialog" aria-label="${esc(t('admin.holiday_date_bs'))}" hidden></div>`;
  const input = wrap.querySelector('input[type="text"]');
  const hidden = wrap.querySelector('input[type="hidden"]');
  const pop = wrap.querySelector('.bsdp-pop');

  function formatDisplay(v) {
    if (!v) return '';
    return getNumerals() === 'ne' ? toNepaliDigits(v) : v;
  }

  function setValue(v, { fire = false } = {}) {
    const valid = /^\d{4}-\d{2}-\d{2}$/.test(v || '') ? v : '';
    currentValue = valid;
    hidden.value = valid;
    input.value = formatDisplay(valid);
    input.removeAttribute('aria-invalid');
    if (valid) {
      const [y, m] = valid.split('-').map(Number);
      if (y >= BS_START_YEAR && y <= BS_END_YEAR) { viewYear = y; viewMonth = m; }
    }
    if (fire && onChange) onChange(valid);
  }

  function renderPop() {
    const days = bsMonthDays(viewYear, viewMonth);
    const firstWeekday = bsToAd(viewYear, viewMonth, 1).getUTCDay();
    const yearOptions = [];
    for (let y = BS_START_YEAR; y <= BS_END_YEAR; y += 1) yearOptions.push(`<option value="${y}" ${y === viewYear ? 'selected' : ''}>${formatDigits(y)}</option>`);
    const monthOptions = months.map((name, index) => `<option value="${index + 1}" ${index + 1 === viewMonth ? 'selected' : ''}>${esc(name)}</option>`).join('');
    let cells = weekdays.map((d) => `<span class="bsdp-wd">${esc(d)}</span>`).join('');
    for (let i = 0; i < firstWeekday; i += 1) cells += '<span></span>';
    for (let d = 1; d <= days; d += 1) {
      const iso = `${viewYear}-${String(viewMonth).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      const selected = currentValue === iso;
      const isToday = today.year === viewYear && today.month === viewMonth && today.day === d;
      cells += `<button type="button" class="bsdp-day${isToday ? ' today' : ''}" data-day="${d}" aria-selected="${selected}" aria-label="${esc(formatBsParts({ year: viewYear, month: viewMonth, day: d }, lang, numerals))}">${formatDigits(d)}</button>`;
    }
    pop.innerHTML = `<div class="bsdp-head">
        <button type="button" class="btn-icon btn-sm" data-nav="-1" aria-label="${esc(t('common.previous'))}">${icon('chevronLeft')}</button>
        <div class="row" style="gap:0.3rem;flex:1;justify-content:center">
          <select class="select" data-month aria-label="${esc(t('common.date'))}">${monthOptions}</select>
          <select class="select" data-year aria-label="${esc(t('common.date'))}">${yearOptions.join('')}</select>
        </div>
        <button type="button" class="btn-icon btn-sm" data-nav="1" aria-label="${esc(t('common.next'))}">${icon('chevronRight')}</button>
      </div>
      <div class="bsdp-grid">${cells}</div>
      <div class="bsdp-foot">
        <button type="button" class="btn btn-ghost btn-sm" data-action="clear">${esc(t('common.reset'))}</button>
        <button type="button" class="btn btn-secondary btn-sm" data-action="today">${esc(escToday())}</button>
      </div>`;
  }
  function escToday() { return lang === 'ne' ? 'आज' : 'Today'; }

  function openPop() {
    if (disabled) return;
    // Parse a typed value before opening so it becomes the visible month.
    const parsed = parseTyped(input.value);
    if (parsed) { viewYear = parsed.year; viewMonth = parsed.month; }
    open = true;
    renderPop();
    pop.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }
  function closePop() {
    open = false;
    pop.hidden = true;
    input.setAttribute('aria-expanded', 'false');
  }
  function parseTyped(text) {
    const clean = fromNepaliDigits(String(text || '').trim()).replace(/\//g, '-');
    const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(clean);
    if (!m) return null;
    const year = Number(m[1]), month = Number(m[2]), day = Number(m[3]);
    if (year < BS_START_YEAR || year > BS_END_YEAR || month < 1 || month > 12) return null;
    if (day < 1 || day > bsMonthDays(year, month)) return null;
    return { year, month, day };
  }

  input.addEventListener('focus', openPop);
  input.addEventListener('click', () => { if (!open) openPop(); });
  input.addEventListener('input', () => {
    const parsed = parseTyped(input.value);
    if (parsed) {
      viewYear = parsed.year; viewMonth = parsed.month;
      if (open) renderPop();
    }
  });
  input.addEventListener('blur', () => {
    // Validate/commit typed input on blur; defer closing so day clicks register first.
    setTimeout(() => {
      if (open || document.activeElement === input) return;
      const parsed = parseTyped(input.value);
      if (!parsed) {
        if (input.value.trim()) {
          input.setAttribute('aria-invalid', 'true');
          currentValue = ''; hidden.value = '';
          if (onChange) onChange('');
        } else if (currentValue) setValue('', { fire: true });
        return;
      }
      const iso = `${parsed.year}-${String(parsed.month).padStart(2, '0')}-${String(parsed.day).padStart(2, '0')}`;
      if (iso !== currentValue) setValue(iso, { fire: true });
      else setValue(iso);
    }, 160);
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') { closePop(); return; }
    if (event.key === 'ArrowDown' && !open) { event.preventDefault(); openPop(); return; }
    if (!open) return;
    if (event.key === 'PageUp' || event.key === 'PageDown') {
      event.preventDefault();
      shiftMonth(event.key === 'PageUp' ? -1 : 1);
    }
  });
  pop.addEventListener('click', (event) => {
    const dayBtn = event.target.closest('[data-day]');
    if (dayBtn) {
      const d = Number(dayBtn.dataset.day);
      const iso = `${viewYear}-${String(viewMonth).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      setValue(iso, { fire: true });
      closePop();
      input.focus();
      return;
    }
    const nav = event.target.closest('[data-nav]');
    if (nav) { shiftMonth(Number(nav.dataset.nav)); return; }
    const action = event.target.closest('[data-action]');
    if (action) {
      if (action.dataset.action === 'today') {
        const iso = `${today.year}-${String(today.month).padStart(2, '0')}-${String(today.day).padStart(2, '0')}`;
        setValue(iso, { fire: true });
        closePop();
      } else if (action.dataset.action === 'clear') {
        setValue('', { fire: true });
        closePop();
        input.focus();
      }
    }
  });
  pop.addEventListener('change', (event) => {
    if (event.target.matches('[data-month]')) viewMonth = Number(event.target.value);
    if (event.target.matches('[data-year]')) viewYear = Number(event.target.value);
    renderPop();
  });
  function shiftMonth(delta) {
    let m = viewMonth + delta;
    let y = viewYear;
    if (m < 1) { m = 12; y -= 1; }
    if (m > 12) { m = 1; y += 1; }
    if (y < BS_START_YEAR || y > BS_END_YEAR) return;
    viewYear = y; viewMonth = m;
    renderPop();
  }

  function outsideClick(event) {
    if (!wrap.isConnected) { document.removeEventListener('mousedown', outsideClick, true); return; }
    if (open && !wrap.contains(event.target)) closePop();
  }
  document.addEventListener('mousedown', outsideClick, true);

  setValue(currentValue);
  return {
    el: wrap,
    getValue: () => currentValue,
    setValue: (v) => setValue(v, { fire: false }),
    destroy: () => document.removeEventListener('mousedown', outsideClick, true),
  };
}
