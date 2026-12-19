// File dropzone with client-side checks and upload progress.
import { t } from '../i18n.js';
import { apiUpload, ApiError } from '../api.js';
import { icon, esc, toast } from './ui.js';

const ALLOWED = ['image/jpeg', 'image/png', 'image/webp', 'application/pdf'];

export function validateFile(file, maxMb = 10) {
  if (!file) return t('error.invalid_type');
  if (!ALLOWED.includes(file.type)) return t('error.invalid_type');
  if (file.size > maxMb * 1024 * 1024) return t('error.too_large', { mb: maxMb });
  return '';
}

/**
 * Mount a dropzone into container. Calls onUploaded(documentJson) after a successful upload.
 */
export function mountDropzone(container, { requestId, docType, onUploaded, maxMb = 10 }) {
  container.innerHTML = `<div class="dropzone" data-dropzone>
    <label>
      ${icon('upload')}
      <span class="fw-600">${esc(t('citizen.upload_cta'))}</span>
      <small>${esc(t('citizen.drop_hint'))}</small>
      <input type="file" accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf" data-file-input aria-label="${esc(t('citizen.upload_cta'))}">
    </label>
    <div class="upload-progress" hidden><span></span></div>
    <p class="field-error" data-file-error hidden></p>
  </div>`;
  const zone = container.querySelector('[data-dropzone]');
  const input = zone.querySelector('[data-file-input]');
  const progress = zone.querySelector('.upload-progress');
  const bar = progress.querySelector('span');
  const errorEl = zone.querySelector('[data-file-error]');
  let busy = false;

  function setError(message) {
    errorEl.textContent = message || '';
    errorEl.hidden = !message;
  }

  async function upload(file) {
    if (busy) return;
    setError('');
    const problem = validateFile(file, maxMb);
    if (problem) { setError(problem); input.value = ''; return; }
    busy = true;
    progress.hidden = false;
    bar.style.width = '0%';
    input.disabled = true;
    const form = new FormData();
    form.append('doc_type', docType);
    form.append('file', file);
    try {
      const result = await apiUpload(`/requests/${requestId}/documents`, form, {
        onProgress: (pct) => { bar.style.width = `${pct}%`; },
      });
      if (result.code === 'FILE_INFECTED' || result.scan_status === 'infected') {
        setError(t('error.scan_infected'));
        toast(t('error.scan_infected'), 'danger');
        if (onUploaded) onUploaded(result);
      } else {
        bar.style.width = '100%';
        if (onUploaded) onUploaded(result);
      }
    } catch (error) {
      const message = error instanceof ApiError && error.code === 'FILE_TOO_LARGE'
        ? t('error.too_large', { mb: maxMb })
        : (error.code === 'INVALID_FILE_TYPE' ? t('error.invalid_type') : (error.code === 'FILE_INFECTED' ? t('error.scan_infected') : (error.detail || t('error.generic'))));
      setError(message);
      toast(message, 'danger');
    } finally {
      busy = false;
      input.disabled = false;
      input.value = '';
      progress.hidden = true;
      bar.style.width = '0%';
    }
  }

  input.addEventListener('change', () => { if (input.files && input.files[0]) upload(input.files[0]); });
  ['dragenter', 'dragover'].forEach((name) => zone.addEventListener(name, (event) => {
    event.preventDefault();
    zone.classList.add('dragging');
  }));
  ['dragleave', 'drop'].forEach((name) => zone.addEventListener(name, (event) => {
    event.preventDefault();
    zone.classList.remove('dragging');
  }));
  zone.addEventListener('drop', (event) => {
    const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (file) upload(file);
  });
}
