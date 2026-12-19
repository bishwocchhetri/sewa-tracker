// Visual form builder: palette, reorderable field list, field settings, live preview.
import { t, getLang } from '../i18n.js';
import { esc, icon, toast } from './ui.js';
import { renderDynamicForm } from './forms.js';

export const FIELD_TYPES = ['text', 'textarea', 'number', 'date_bs', 'select', 'radio', 'checkbox', 'phone', 'citizenship_number', 'address', 'file'];
const TYPE_LABEL_KEYS = {
  text: 'admin.types_text', textarea: 'admin.types_textarea', number: 'admin.types_number', date_bs: 'admin.types_bs_date',
  select: 'admin.types_select', radio: 'admin.types_radio', checkbox: 'admin.types_checkbox', phone: 'admin.types_phone',
  citizenship_number: 'admin.types_citizenship', address: 'admin.types_address', file: 'admin.types_file',
};
export function typeLabel(type) { return t(TYPE_LABEL_KEYS[type] || 'admin.types_text'); }

function uniqueKey(fields, base = 'field') {
  const existing = new Set(fields.map((f) => f.key));
  let n = fields.length + 1;
  while (existing.has(`${base}_${n}`)) n += 1;
  return `${base}_${n}`;
}

function newField(type, fields) {
  const field = {
    key: uniqueKey(fields, type === 'address' ? 'address' : 'field'), type,
    label_en: `${typeLabel(type)} ${fields.length + 1}`, label_ne: `${typeLabel(type)} ${fields.length + 1}`,
    placeholder_en: '', placeholder_ne: '', help_en: '', help_ne: '', required: false, sensitive: ['phone', 'citizenship_number'].includes(type), validation: {},
  };
  if (type === 'select' || type === 'radio' || type === 'checkbox') {
    field.options = [{ value: 'yes', label_en: 'Yes', label_ne: 'हो' }, { value: 'no', label_en: 'No', label_ne: 'होइन' }];
  }
  return field;
}

function optionsToText(options) {
  return (options || []).map((o) => `${o.value}|${o.label_en || o.value}|${o.label_ne || ''}`).join('\n');
}
function textToOptions(text) {
  return String(text || '').split('\n').map((line) => line.trim()).filter(Boolean).map((line) => {
    const [value, en, ne] = line.split('|').map((s) => (s || '').trim());
    return { value: value || '', label_en: en || value || '', label_ne: ne || en || value || '' };
  }).filter((o) => o.value);
}

/**
 * Mount the form builder.
 * @returns {{getSchema: () => object, setSchema: (schema: object) => void}}
 */
export function mountFormBuilder(container, initialSchema = { fields: [] }, { onChange = null } = {}) {
  const state = { fields: JSON.parse(JSON.stringify(initialSchema.fields || [])), selected: initialSchema.fields && initialSchema.fields.length ? 0 : -1 };
  let previewTimer = null;
  let dragIndex = null;

  container.innerHTML = `<div class="builder">
    <div class="panel stack-sm">
      <h3>${esc(t('admin.add_field'))}</h3>
      <p class="subtle">${esc(t('admin.drag_hint'))}</p>
      <div class="builder-palette" data-palette>${FIELD_TYPES.map((type) => `<button type="button" class="chip" data-add-type="${type}">${icon('plus')} ${esc(typeLabel(type))}</button>`).join('')}</div>
    </div>
    <div class="panel stack-sm">
      <div class="row-between"><h3>${esc(t('admin.form_schema'))}</h3><span class="subtle">${esc(t('admin.drag_hint'))}</span></div>
      <div class="builder-list" data-builder-list></div>
      <div class="divider"></div>
      <h3>${esc(t('admin.preview_title'))}</h3>
      <div class="card card-body" data-builder-preview></div>
    </div>
    <div class="panel stack-sm" data-builder-editor></div>
  </div>`;
  const palette = container.querySelector('[data-palette]');
  const listEl = container.querySelector('[data-builder-list]');
  const editorEl = container.querySelector('[data-builder-editor]');
  const previewEl = container.querySelector('[data-builder-preview]');

  const emitChange = () => { if (onChange) onChange({ version: 1, fields: state.fields }); };

  function renderList() {
    listEl.innerHTML = state.fields.length ? state.fields.map((field, index) => `
      <div class="builder-item" draggable="true" data-index="${index}" aria-current="${index === state.selected}" tabindex="0">
        <span class="drag-handle" aria-hidden="true">${icon('grip')}</span>
        <div class="grow" style="min-width:0">
          <div class="bi-type">${esc(typeLabel(field.type))}</div>
          <div class="bi-label">${esc(getLang() === 'ne' ? (field.label_ne || field.label_en) : (field.label_en || field.label_ne) || field.key)}</div>
        </div>
        ${field.required ? '<span class="req" title="required">*</span>' : ''}
        <span class="subtle mono text-xs">${esc(field.key)}</span>
      </div>`).join('') : `<p class="muted">${esc(t('admin.no_fields'))}</p>`;
    listEl.querySelectorAll('.builder-item').forEach((item) => {
      const index = Number(item.dataset.index);
      item.addEventListener('click', () => select(index));
      item.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(index); } });
      item.addEventListener('dragstart', (event) => { dragIndex = index; item.classList.add('dragging'); event.dataTransfer.effectAllowed = 'move'; try { event.dataTransfer.setData('text/plain', String(index)); } catch { /* ignore */ } });
      item.addEventListener('dragend', () => { item.classList.remove('dragging'); listEl.querySelectorAll('.drop-target').forEach((el) => el.classList.remove('drop-target')); dragIndex = null; });
      item.addEventListener('dragover', (event) => { event.preventDefault(); item.classList.add('drop-target'); });
      item.addEventListener('dragleave', () => item.classList.remove('drop-target'));
      item.addEventListener('drop', (event) => {
        event.preventDefault();
        const from = dragIndex !== null ? dragIndex : Number(event.dataTransfer.getData('text/plain'));
        reorder(from, index);
      });
    });
  }

  function reorder(from, to) {
    if (Number.isNaN(from) || from === to || from < 0 || to < 0 || from >= state.fields.length || to >= state.fields.length) return;
    const [moved] = state.fields.splice(from, 1);
    state.fields.splice(to, 0, moved);
    // Drop visibility conditions that now reference a field appearing later.
    state.fields.forEach((field, index) => {
      if (field.visible_if && !state.fields.slice(0, index).some((f) => f.key === field.visible_if.field)) delete field.visible_if;
    });
    state.selected = to;
    renderAll();
    emitChange();
  }

  function select(index) {
    state.selected = index;
    renderAll();
  }

  function renderEditor() {
    const field = state.fields[state.selected];
    if (!field) {
      editorEl.innerHTML = `<h3>${esc(t('admin.field_editor'))}</h3><p class="muted">${esc(t('admin.select_field_hint'))}</p>`;
      return;
    }
    const index = state.selected;
    const previous = state.fields.slice(0, index);
    const rules = field.validation || {};
    const isOptionType = ['select', 'radio', 'checkbox'].includes(field.type);
    editorEl.innerHTML = `<div class="row-between"><h3>${esc(t('admin.field_editor'))}</h3><span class="pill">${esc(typeLabel(field.type))}</span></div>
      <div class="field"><label for="bf_key">${esc(t('admin.field_key'))}</label><input class="input input-sm" id="bf_key" data-prop="key" value="${esc(field.key)}" pattern="[a-z][a-z0-9_]{1,49}"></div>
      <div class="field"><label for="bf_type">${esc(t('admin.field_type'))}</label><select class="select select-sm" id="bf_type" data-prop="type">${FIELD_TYPES.map((type) => `<option value="${type}" ${type === field.type ? 'selected' : ''}>${esc(typeLabel(type))}</option>`).join('')}</select></div>
      <div class="field"><label for="bf_le">${esc(t('admin.field_label_en'))}</label><input class="input input-sm" id="bf_le" data-prop="label_en" value="${esc(field.label_en || '')}"></div>
      <div class="field"><label for="bf_ln">${esc(t('admin.field_label_ne'))}</label><input class="input input-sm" id="bf_ln" data-prop="label_ne" value="${esc(field.label_ne || '')}"></div>
      <div class="field"><label for="bf_pe">${esc(t('admin.field_placeholder_en'))}</label><input class="input input-sm" id="bf_pe" data-prop="placeholder_en" value="${esc(field.placeholder_en || '')}"></div>
      <div class="field"><label for="bf_pn">${esc(t('admin.field_placeholder_ne'))}</label><input class="input input-sm" id="bf_pn" data-prop="placeholder_ne" value="${esc(field.placeholder_ne || '')}"></div>
      <div class="field"><label for="bf_he">${esc(t('admin.field_help_en'))}</label><input class="input input-sm" id="bf_he" data-prop="help_en" value="${esc(field.help_en || '')}"></div>
      <div class="field"><label for="bf_hn">${esc(t('admin.field_help_ne'))}</label><input class="input input-sm" id="bf_hn" data-prop="help_ne" value="${esc(field.help_ne || '')}"></div>
      <label class="checkbox-row"><input type="checkbox" data-prop="required" ${field.required ? 'checked' : ''}><span>${esc(t('admin.field_required'))}</span></label>
      <label class="checkbox-row"><input type="checkbox" data-prop="sensitive" ${field.sensitive ? 'checked' : ''}><span>${esc(t('admin.field_sensitive'))}</span></label>
      ${isOptionType ? `<div class="field"><label for="bf_opts">${esc(t('admin.field_options'))}</label><textarea class="textarea input-sm" id="bf_opts" data-prop="options" rows="5" style="min-height:110px">${esc(optionsToText(field.options))}</textarea></div>` : ''}
      ${field.type === 'number' ? `<div class="form-grid-2">
        <div class="field"><label for="bf_min">${esc(t('admin.field_min'))}</label><input class="input input-sm" type="number" step="any" id="bf_min" data-prop="validation.min" value="${rules.min ?? ''}"></div>
        <div class="field"><label for="bf_max">${esc(t('admin.field_max'))}</label><input class="input input-sm" type="number" step="any" id="bf_max" data-prop="validation.max" value="${rules.max ?? ''}"></div>
      </div>` : ''}
      ${['text', 'textarea', 'phone', 'citizenship_number'].includes(field.type) ? `<div class="field"><label for="bf_pattern">${esc(t('admin.field_pattern'))}</label><input class="input input-sm" id="bf_pattern" data-prop="validation.pattern" value="${esc(rules.pattern || '')}" placeholder="^[0-9]+$"></div>` : ''}
      ${previous.length ? `<div class="divider"></div><div class="field"><label for="bf_vi">${esc(t('admin.field_visible_if'))}</label><select class="select select-sm" id="bf_vi" data-prop="visible_if.field"><option value="">—</option>${previous.map((f) => `<option value="${esc(f.key)}" ${field.visible_if && field.visible_if.field === f.key ? 'selected' : ''}>${esc(getLang() === 'ne' ? (f.label_ne || f.key) : (f.label_en || f.key))} (${esc(f.key)})</option>`).join('')}</select></div>
        <div class="field"><label for="bf_ve">${esc(t('admin.field_visible_value'))}</label><input class="input input-sm" id="bf_ve" data-prop="visible_if.equals" value="${esc(field.visible_if ? field.visible_if.equals : '')}"></div>` : ''}
      <div class="row" style="margin-top:0.5rem">
        <button type="button" class="btn btn-secondary btn-sm" data-field-action="duplicate">${icon('copy')}${esc(t('admin.field_duplicate'))}</button>
        <button type="button" class="btn btn-danger btn-sm" data-field-action="remove">${icon('trash')}${esc(t('admin.field_remove'))}</button>
      </div>`;
  }

  function renderPreview() {
    if (previewEl) previewEl.innerHTML = '';
    renderDynamicForm(previewEl, { fields: state.fields }, {}, {
      onChange: () => {},
    });
  }
  function schedulePreview() {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(renderPreview, 180);
  }

  function renderAll() {
    renderList();
    renderEditor();
    renderPreview();
  }

  palette.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-add-type]');
    if (!btn) return;
    const field = newField(btn.dataset.addType, state.fields);
    state.fields.push(field);
    state.selected = state.fields.length - 1;
    renderAll();
    emitChange();
  });

  editorEl.addEventListener('input', (event) => {
    const target = event.target.closest('[data-prop]');
    const field = state.fields[state.selected];
    if (!target || !field) return;
    if (target.type === 'checkbox') return; // handled on change
    const prop = target.dataset.prop;
    const value = target.value;
    if (prop === 'key') {
      const clean = value.toLowerCase().replace(/[^a-z0-9_]/g, '_');
      field.key = clean;
    } else if (prop === 'validation.min' || prop === 'validation.max') {
      field.validation = { ...(field.validation || {}) };
      if (value === '') delete field.validation[prop.split('.')[1]];
      else field.validation[prop.split('.')[1]] = Number(value);
    } else if (prop === 'validation.pattern') {
      field.validation = { ...(field.validation || {}) };
      if (value) field.validation.pattern = value; else delete field.validation.pattern;
    } else if (prop === 'visible_if.field') {
      if (value) field.visible_if = { field: value, equals: (field.visible_if && field.visible_if.equals) || '' };
      else delete field.visible_if;
    } else if (prop === 'visible_if.equals') {
      if (field.visible_if) field.visible_if.equals = value;
    } else if (prop === 'options') {
      field.options = textToOptions(value);
    } else {
      field[prop] = value;
    }
    renderList();
    schedulePreview();
    emitChange();
  });

  editorEl.addEventListener('change', (event) => {
    const target = event.target.closest('[data-prop]');
    const field = state.fields[state.selected];
    if (!target || !field) return;
    const prop = target.dataset.prop;
    if (target.type === 'checkbox') {
      field[prop] = target.checked;
      renderList(); schedulePreview(); emitChange();
    } else if (prop === 'type') {
      const type = target.value;
      field.type = type;
      field.sensitive = ['phone', 'citizenship_number'].includes(type);
      if (['select', 'radio', 'checkbox'].includes(type) && !(field.options && field.options.length)) {
        field.options = [{ value: 'yes', label_en: 'Yes', label_ne: 'हो' }, { value: 'no', label_en: 'No', label_ne: 'होइन' }];
      }
      if (!['select', 'radio', 'checkbox'].includes(type)) delete field.options;
      if (type !== 'number') { if (field.validation) { delete field.validation.min; delete field.validation.max; } }
      renderAll(); emitChange();
    } else if (prop === 'visible_if.field') {
      renderEditor(); schedulePreview(); emitChange();
    } else if (prop === 'key') {
      const clean = field.key;
      if (!/^[a-z][a-z0-9_]{1,49}$/.test(clean)) { toast(t('error.validation'), 'danger'); return; }
      if (state.fields.some((f, i) => i !== state.selected && f.key === clean)) { toast(t('error.conflict'), 'danger'); field.key = uniqueKey(state.fields.filter((_, i) => i !== state.selected), clean.replace(/_\d+$/, '') || 'field'); }
      // Update references in later fields.
      state.fields.forEach((f, i) => {
        if (i > state.selected && f.visible_if && f.visible_if.field === target.dataset.oldKey) f.visible_if.field = field.key;
      });
      renderAll(); emitChange();
    }
  });

  editorEl.addEventListener('focusin', (event) => {
    if (event.target.matches('[data-prop="key"]')) event.target.dataset.oldKey = event.target.value;
  });

  editorEl.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-field-action]');
    if (!btn) return;
    const field = state.fields[state.selected];
    if (!field) return;
    if (btn.dataset.fieldAction === 'remove') {
      state.fields.splice(state.selected, 1);
      state.fields.forEach((f) => { if (f.visible_if && !state.fields.some((x) => x.key === f.visible_if.field)) delete f.visible_if; });
      state.selected = Math.min(state.selected, state.fields.length - 1);
      renderAll(); emitChange();
    } else if (btn.dataset.fieldAction === 'duplicate') {
      const copy = JSON.parse(JSON.stringify(field));
      copy.key = uniqueKey(state.fields, `${field.key.replace(/_\d+$/, '')}_copy`);
      copy.label_en = `${field.label_en} (copy)`;
      copy.label_ne = `${field.label_ne} (प्रतिलिपि)`;
      state.fields.splice(state.selected + 1, 0, copy);
      state.selected += 1;
      renderAll(); emitChange();
    }
  });

  renderAll();
  return {
    getSchema: () => ({ version: 1, fields: JSON.parse(JSON.stringify(state.fields)) }),
    setSchema: (schema) => {
      state.fields = JSON.parse(JSON.stringify((schema && schema.fields) || []));
      state.selected = state.fields.length ? 0 : -1;
      renderAll();
    },
    destroy: () => clearTimeout(previewTimer),
  };
}
