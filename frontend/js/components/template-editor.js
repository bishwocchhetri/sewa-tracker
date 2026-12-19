// Certificate template editor: HTML textarea, placeholder buttons and sandboxed live preview.
import { t } from '../i18n.js';
import { esc, icon, htmlToEl } from './ui.js';

export const PLACEHOLDERS = [
  '{{ municipality.name_ne }}', '{{ municipality.name_en }}', '{{ municipality.district }}', '{{ municipality.province }}',
  '{{ municipality.address }}', '{{ municipality.contact_phone }}', '{{ municipality.logo_url }}', '{{ municipality.logo_data_uri }}',
  '{{ ward.ward_number }}', '{{ ward.name_ne }}', '{{ ward.name_en }}', '{{ ward.chairperson_name_ne }}', '{{ ward.signature_data_uri }}',
  '{{ certificate_no }}', '{{ tracking_code }}', '{{ issued_at_bs }}', '{{ issued_at_ad }}', '{{ service.name_ne }}', '{{ service.name_en }}',
  '{{ applicant_name_ne }}', '{{ applicant_name_en }}', '{{ purpose }}', '{{ remarks }}',
  '{{ verification_url }}', '{{ verification_code }}', '{{ qr_data_uri }}', '{{ verify_qr }}',
];

/**
 * Mount a template editor.
 * @param {HTMLElement} container
 * @param {object} opts { html, serviceId, wardId, onPreview: async (html) => renderedHtml, onChange }
 */
export function mountTemplateEditor(container, { html = '', serviceId = null, wardId = null, onPreview, onChange = null } = {}) {
  const id = `tpl-${Math.random().toString(36).slice(2, 8)}`;
  container.innerHTML = `<div class="template-editor">
    <div class="stack-sm">
      <div class="row-between"><label class="field-label" for="${id}">${esc(t('admin.template_html'))}</label><span class="subtle">${esc(t('admin.preview_note'))}</span></div>
      <div class="placeholder-btns">${PLACEHOLDERS.map((p) => `<button type="button" class="btn btn-secondary btn-sm" data-placeholder="${esc(p)}">${esc(p.replace(/[{}]/g, ''))}</button>`).join('')}</div>
      <textarea class="textarea" id="${id}" spellcheck="false" aria-label="${esc(t('admin.template_html'))}">${esc(html)}</textarea>
    </div>
    <div class="stack-sm">
      <div class="row-between"><span class="field-label">${esc(t('admin.preview'))}</span><button type="button" class="btn btn-secondary btn-sm" data-refresh-preview>${icon('refresh')}${esc(t('admin.preview'))}</button></div>
      <iframe class="template-frame" sandbox="" title="${esc(t('admin.preview'))}" data-preview-frame></iframe>
      <p class="field-error" data-preview-error hidden></p>
    </div>
  </div>`;
  const textarea = container.querySelector('textarea');
  const frame = container.querySelector('[data-preview-frame]');
  const errorEl = container.querySelector('[data-preview-error]');
  let timer = null;
  let seq = 0;

  async function refreshPreview() {
    const value = textarea.value;
    if (!onPreview) { frame.srcdoc = value; return; }
    const current = ++seq;
    try {
      const result = await onPreview(value);
      if (current !== seq) return;
      frame.srcdoc = typeof result === 'string' ? result : (result.html || '');
      errorEl.hidden = true;
      frame.hidden = false;
    } catch (error) {
      if (current !== seq) return;
      errorEl.textContent = error && (error.detail || error.message) || t('error.generic');
      errorEl.hidden = false;
    }
  }
  function schedulePreview() {
    clearTimeout(timer);
    timer = setTimeout(refreshPreview, 500);
  }

  container.querySelectorAll('[data-placeholder]').forEach((btn) => btn.addEventListener('click', () => {
    const token = btn.dataset.placeholder;
    const start = textarea.selectionStart ?? textarea.value.length;
    const end = textarea.selectionEnd ?? textarea.value.length;
    textarea.value = `${textarea.value.slice(0, start)}${token}${textarea.value.slice(end)}`;
    const pos = start + token.length;
    textarea.focus();
    textarea.setSelectionRange(pos, pos);
    if (onChange) onChange(textarea.value);
    schedulePreview();
  }));
  textarea.addEventListener('input', () => { if (onChange) onChange(textarea.value); schedulePreview(); });
  container.querySelector('[data-refresh-preview]').addEventListener('click', refreshPreview);

  return {
    getHtml: () => textarea.value,
    setHtml: (value) => { textarea.value = value || ''; refreshPreview(); },
    refreshPreview,
    setContext: (ctx) => { serviceId = ctx.serviceId; wardId = ctx.wardId; refreshPreview(); },
    destroy: () => clearTimeout(timer),
  };
}
