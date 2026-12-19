// Dynamic form renderer shared by the citizen wizard and the admin form builder preview.
import { t, getLang, localizedName, formatDigits } from '../i18n.js';
import { esc, icon } from './ui.js';
import { createBsDatePicker } from './bs-datepicker.js';

export function fieldLabel(field) {
  return getLang() === 'ne' ? (field.label_ne || field.label_en || field.key) : (field.label_en || field.label_ne || field.key);
}
export function fieldHelp(field) {
  return getLang() === 'ne' ? (field.help_ne || field.help_en || '') : (field.help_en || field.help_ne || '');
}
export function fieldPlaceholder(field) {
  return getLang() === 'ne' ? (field.placeholder_ne || field.placeholder_en || '') : (field.placeholder_en || field.placeholder_ne || '');
}
export function optionLabel(opt) {
  return getLang() === 'ne' ? (opt.label_ne || opt.label_en || opt.value) : (opt.label_en || opt.label_ne || opt.value);
}
export function isFieldVisible(field, data) {
  const cond = field.visible_if;
  if (!cond || !cond.field) return true;
  const actual = data[cond.field];
  if (Array.isArray(actual)) return actual.map(String).includes(String(cond.equals));
  if (typeof actual === 'boolean') return String(actual).toLowerCase() === String(cond.equals).toLowerCase();
  return actual !== undefined && actual !== null && String(actual) === String(cond.equals);
}

const ADDRESS_PARTS = [
  { key: 'province', labelKey: 'address_province' },
  { key: 'district', labelKey: 'address_district' },
  { key: 'municipality', labelKey: 'address_municipality' },
  { key: 'ward', labelKey: 'address_ward' },
  { key: 'tole', labelKey: 'address_tole' },
];
const ADDRESS_FALLBACK = {
  address_province: { ne: 'प्रदेश', en: 'Province' },
  address_district: { ne: 'जिल्ला', en: 'District' },
  address_municipality: { ne: 'नगरपालिका', en: 'Municipality' },
  address_ward: { ne: 'वडा', en: 'Ward' },
  address_tole: { ne: 'टोल / बस्ती', en: 'Tole / street' },
};
function addressLabel(key) {
  const lang = getLang();
  const translated = t(key);
  if (translated !== key) return translated;
  return ADDRESS_FALLBACK[key][lang] || ADDRESS_FALLBACK[key].en;
}

function controlHtml(field, value, { disabled, errors }) {
  const key = esc(field.key);
  const id = `f_${key}`;
  const invalid = errors[field.key] ? 'aria-invalid="true"' : '';
  const req = field.required ? 'required' : '';
  const dis = disabled ? 'disabled' : '';
  const ph = esc(fieldPlaceholder(field));
  const type = field.type;
  if (type === 'textarea') {
    return `<textarea class="textarea" id="${id}" name="${key}" data-field="${key}" placeholder="${ph}" ${req} ${dis} ${invalid}>${esc(value || '')}</textarea>`;
  }
  if (type === 'select') {
    const options = (field.options || []).map((o) => `<option value="${esc(o.value)}" ${String(value) === String(o.value) ? 'selected' : ''}>${esc(optionLabel(o))}</option>`).join('');
    return `<select class="select" id="${id}" name="${key}" data-field="${key}" ${req} ${dis} ${invalid}><option value="">${esc(t('common.choose'))}</option>${options}</select>`;
  }
  if (type === 'radio') {
    return `<div class="radio-cards" role="radiogroup" aria-label="${esc(fieldLabel(field))}">${(field.options || []).map((o) => `
      <label class="radio-card"><input type="radio" name="${key}" value="${esc(o.value)}" data-field="${key}" ${String(value) === String(o.value) ? 'checked' : ''} ${dis}><span>${esc(optionLabel(o))}</span></label>`).join('')}</div>`;
  }
  if (type === 'checkbox') {
    if (field.options && field.options.length) {
      const selected = Array.isArray(value) ? value.map(String) : [];
      return `<div class="stack-sm">${field.options.map((o) => `
        <label class="checkbox-row"><input type="checkbox" name="${key}" value="${esc(o.value)}" data-field="${key}" data-multi="true" ${selected.includes(String(o.value)) ? 'checked' : ''} ${dis}><span>${esc(optionLabel(o))}</span></label>`).join('')}</div>`;
    }
    return `<label class="checkbox-row"><input type="checkbox" name="${key}" data-field="${key}" data-bool="true" ${value === true ? 'checked' : ''} ${dis}><span>${esc(fieldLabel(field))}</span></label>`;
  }
  if (type === 'address') {
    const obj = value && typeof value === 'object' ? value : {};
    return `<div class="form-grid-2">${ADDRESS_PARTS.map((part) => `
      <div class="field"><label for="${id}_${part.key}">${esc(addressLabel(part.labelKey))}${field.required && part.key !== 'tole' ? '<span class="req">*</span>' : ''}</label>
      <input class="input" type="text" id="${id}_${part.key}" data-field="${key}" data-address="${part.key}" value="${esc(obj[part.key] || '')}" ${field.required && part.key !== 'tole' ? 'required' : ''} ${dis}></div>`).join('')}</div>`;
  }
  if (type === 'date_bs') {
    return `<div class="bsdp-slot" data-bsdp="${key}" data-value="${esc(value || '')}"></div>`;
  }
  if (type === 'file') {
    return `<div class="alert alert-info">${icon('upload')}<div>${esc(t('citizen.upload_docs_text'))}</div></div>`;
  }
  let inputType = 'text';
  let extra = '';
  if (type === 'number') { inputType = 'number'; extra = 'step="any"'; }
  if (type === 'phone') { inputType = 'tel'; extra = 'inputmode="numeric" placeholder="98XXXXXXXX"'; }
  if (type === 'citizenship_number') { inputType = 'text'; extra = 'placeholder="00-00-000000-00000"'; }
  return `<input class="input" type="${inputType}" id="${id}" name="${key}" data-field="${key}" value="${esc(value ?? '')}" placeholder="${type === 'phone' ? '' : ph}" ${extra} ${req} ${dis} ${invalid}>`;
}

/**
 * Render a dynamic form into `container`.
 * @returns {{getData: () => object, setData: (d: object) => void, validate: () => object, refreshVisibility: () => void, destroy: () => void}}
 */
export function renderDynamicForm(container, schema, data = {}, { onChange = null, disabled = false, errors = {} } = {}) {
  const fields = (schema && schema.fields) || [];
  const state = { ...(data || {}) };
  const pickers = [];

  function render() {
    pickers.splice(0).forEach((p) => p.destroy());
    const html = fields.map((field, index) => {
      if (field.type === 'file') return ''; // handled in the documents step
      const label = esc(fieldLabel(field));
      const help = fieldHelp(field) ? `<span class="field-help">${esc(fieldHelp(field))}</span>` : '';
      const error = errors[field.key] ? `<span class="field-error" data-error-for="${esc(field.key)}">${esc(errors[field.key])}</span>` : '';
      const control = controlHtml(field, state[field.key], { disabled, errors });
      const labelHtml = field.type === 'checkbox' && !(field.options && field.options.length)
        ? ''
        : `<label for="f_${esc(field.key)}">${label}${field.required ? '<span class="req" aria-hidden="true">*</span>' : ''}</label>`;
      return `<div class="field" data-field-wrap="${esc(field.key)}" data-index="${index}">${labelHtml}${help}${control}${error}</div>`;
    }).join('');
    container.innerHTML = `<div class="form-grid">${html || `<p class="muted">${esc(t('admin.no_fields'))}</p>`}</div>`;
    container.querySelectorAll('[data-bsdp]').forEach((slot) => {
      const field = fields.find((f) => f.key === slot.dataset.bsdp);
      const picker = createBsDatePicker({
        id: `f_${field.key}`, value: slot.dataset.value || '', required: Boolean(field.required), disabled,
        ariaLabel: fieldLabel(field),
        onChange: (val) => { state[field.key] = val; if (onChange) onChange(state); },
      });
      picker.el.dataset.field = field.key;
      picker.el.dataset.fieldWrap = field.key;
      slot.replaceWith(picker.el);
      pickers.push(picker);
    });
    refreshVisibility();
  }

  function refreshVisibility() {
    fields.forEach((field) => {
      const visible = isFieldVisible(field, state);
      container.querySelectorAll(`[data-field-wrap="${CSS.escape(field.key)}"]`).forEach((el) => { el.hidden = !visible; });
      if (!visible) {
        // Clear hidden values so stale data never blocks validation.
        container.querySelectorAll(`[data-field="${CSS.escape(field.key)}"]`).forEach((el) => {
          if (el.type === 'checkbox') el.checked = false;
          else if (el.tagName !== 'DIV') el.value = '';
        });
      }
    });
  }

  function commitField(target) {
    const field = fields.find((f) => f.key === target.dataset.field);
    if (!field) return;
    if (target.dataset.address) {
      const obj = { ...(state[field.key] && typeof state[field.key] === 'object' ? state[field.key] : {}) };
      obj[target.dataset.address] = target.value;
      state[field.key] = obj;
    } else if (field.type === 'checkbox' && target.dataset.multi) {
      const checked = Array.from(container.querySelectorAll(`[data-field="${CSS.escape(field.key)}"][data-multi="true"]:checked`)).map((el) => el.value);
      state[field.key] = checked;
    } else if (field.type === 'checkbox' && target.dataset.bool) {
      state[field.key] = target.checked;
    } else if (field.type === 'address') {
      return;
    } else if (field.type === 'radio') {
      state[field.key] = target.value;
    } else {
      state[field.key] = target.value;
    }
    refreshVisibility();
    if (onChange) onChange(state);
  }

  container.addEventListener('input', (event) => {
    const target = event.target.closest('[data-field]');
    if (target && target.tagName !== 'DIV') commitField(target);
  });
  container.addEventListener('change', (event) => {
    const target = event.target.closest('[data-field]');
    if (target && target.tagName !== 'DIV') commitField(target);
  });

  render();

  return {
    getData: () => {
      // Keep only visible fields, and drop empty optional values.
      const out = {};
      fields.forEach((field) => {
        if (field.type === 'file' || !isFieldVisible(field, state)) return;
        const val = state[field.key];
        if (val === undefined || val === null || val === '') return;
        if (field.type === 'address') {
          if (typeof val === 'object') {
            const clean = Object.fromEntries(Object.entries(val).filter(([, v]) => v !== '' && v !== null && v !== undefined));
            if (Object.keys(clean).length) out[field.key] = clean;
          }
        } else if (field.type === 'checkbox' && Array.isArray(val)) {
          if (val.length) out[field.key] = val;
        } else if (field.type === 'checkbox' && typeof val === 'boolean') {
          out[field.key] = val;
        } else {
          out[field.key] = val;
        }
      });
      return out;
    },
    setData: (next) => { Object.assign(state, next || {}); render(); },
    validate: () => {
      const nextErrors = {};
      fields.forEach((field) => {
        if (field.type === 'file' || !isFieldVisible(field, state)) return;
        const val = state[field.key];
        const empty = val === undefined || val === null || val === '' || val === [] || (typeof val === 'object' && !Array.isArray(val) && Object.values(val).every((v) => !v));
        if (field.required && field.type !== 'checkbox' && empty) nextErrors[field.key] = t('common.required');
        if (field.required && field.type === 'checkbox') {
          if (field.options && field.options.length) { if (!Array.isArray(val) || !val.length) nextErrors[field.key] = t('common.required'); }
          else if (val !== true) nextErrors[field.key] = t('common.required');
        }
        const rules = field.validation || {};
        if (!empty && typeof val === 'string') {
          if (rules.pattern) { try { if (!new RegExp(rules.pattern).test(val)) nextErrors[field.key] = t('error.validation'); } catch { /* server validates too */ } }
          if (field.type === 'number') {
            const n = Number(val);
            if (rules.min !== undefined && n < rules.min) nextErrors[field.key] = `${t('admin.field_min')}: ${formatDigits(rules.min)}`;
            if (rules.max !== undefined && n > rules.max) nextErrors[field.key] = `${t('admin.field_max')}: ${formatDigits(rules.max)}`;
          }
        }
      });
      // Show errors in place.
      container.querySelectorAll('[data-error-for]').forEach((el) => el.remove());
      container.querySelectorAll('[aria-invalid="true"]').forEach((el) => el.removeAttribute('aria-invalid'));
      Object.entries(nextErrors).forEach(([key, message]) => {
        const wrap = container.querySelector(`[data-field-wrap="${CSS.escape(key)}"]`);
        if (!wrap) return;
        const span = document.createElement('span');
        span.className = 'field-error';
        span.dataset.errorFor = key;
        span.textContent = message;
        wrap.appendChild(span);
        wrap.querySelectorAll('input, select, textarea').forEach((el) => el.setAttribute('aria-invalid', 'true'));
      });
      return nextErrors;
    },
    refreshVisibility,
    destroy: () => { pickers.splice(0).forEach((p) => p.destroy()); },
  };
}

/** Present a form data object as a readable definition list. */
export function formatFormData(schema, data) {
  const fields = (schema && schema.fields) || [];
  const rows = [];
  fields.forEach((field) => {
    if (field.type === 'file' || field.type === 'section') return;
    let value = data ? data[field.key] : undefined;
    if (value === undefined || value === null || value === '' || (Array.isArray(value) && !value.length)) return;
    if (field.type === 'address' && typeof value === 'object') {
      value = ['province', 'district', 'municipality', 'ward', 'tole'].map((p) => value[p]).filter(Boolean).join(', ');
    } else if (field.type === 'checkbox' && Array.isArray(value)) {
      const opts = field.options || [];
      value = value.map((v) => { const o = opts.find((x) => String(x.value) === String(v)); return o ? optionLabel(o) : v; }).join(', ');
    } else if (field.type === 'checkbox' && typeof value === 'boolean') {
      value = value ? t('common.yes') : t('common.no');
    } else if ((field.type === 'select' || field.type === 'radio') && field.options) {
      const o = field.options.find((x) => String(x.value) === String(value));
      if (o) value = optionLabel(o);
    } else if (field.type === 'date_bs') {
      value = formatDigits(value);
    }
    rows.push(`<div class="summary-row"><dt>${esc(fieldLabel(field))}</dt><dd>${esc(String(value))}</dd></div>`);
  });
  // Include any values present in data but not described by the schema (legacy versions).
  Object.entries(data || {}).forEach(([key, value]) => {
    if (fields.some((f) => f.key === key) || value === null || value === '' || typeof value === 'object') return;
    rows.push(`<div class="summary-row"><dt>${esc(key)}</dt><dd>${esc(String(value))}</dd></div>`);
  });
  if (!rows.length) return `<p class="muted">${esc(t('common.none'))}</p>`;
  return `<dl class="summary-list">${rows.join('')}</dl>`;
}

export { localizedName };
