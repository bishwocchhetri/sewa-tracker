// Shared pieces for request lists and detail views (citizen and staff).
import { t, getLang, localizedName, formatDate, formatDateTime, formatDigits, money, slaInfo, statusLabel, paymentStatusLabel } from '../i18n.js';
import { apiDownload } from '../api.js';
import { icon, esc, statusBadge, toast } from './ui.js';
import { errorMessage } from '../i18n.js';

export function svcName(req) { return localizedName(req.service, 'name'); }

export function slaChip(req) {
  const info = slaInfo(req);
  if (!info) return '';
  return `<span class="sla-chip" data-sla="${info.tone}">${icon('clock')}${esc(info.text)}</span>`;
}

export function scanBadge(doc) {
  const map = {
    clean: ['APPROVED', 'citizen.scan_verified'],
    pending: ['PAYMENT_PENDING', 'citizen.scan_pending'],
    infected: ['REJECTED', 'citizen.scan_infected'],
    error: ['PAYMENT_FAILED', 'citizen.scan_failed'],
    rejected: ['REJECTED', 'citizen.scan_rejected'],
  };
  const [status, key] = map[doc.scan_status] || ['DRAFT', 'citizen.scan_pending'];
  return `<span class="badge" data-status="${status}">${esc(t(key))}</span>`;
}

export function docIcon(mime) {
  return mime === 'application/pdf' ? 'file' : 'eye';
}

export async function downloadDocument(requestId, doc, { staff = false } = {}) {
  const base = staff ? `/staff/requests/${requestId}/documents/${doc.id}/download` : `/requests/${requestId}/documents/${doc.id}/download`;
  try { await apiDownload(base, doc.original_filename || `document-${doc.id}`); }
  catch (error) { toast(errorMessage(error), 'danger'); }
}

export async function downloadCertificate(requestId, certificateNo, { staff = false } = {}) {
  const base = staff ? `/staff/requests/${requestId}/certificate` : `/requests/${requestId}/certificate`;
  try { await apiDownload(base, `${certificateNo || 'certificate'}.pdf`); }
  catch (error) { toast(errorMessage(error), 'danger'); }
}

export function docListHtml(request, docs, { staff = false, canDelete = false, hiddenDocTypes = [] } = {}) {
  const visible = (docs || []).filter((d) => !hiddenDocTypes.includes(d.doc_type));
  if (!visible.length) return `<p class="muted text-sm">${esc(t('common.none'))}</p>`;
  return `<div class="doc-list">${visible.map((doc) => `
    <div class="doc-row" data-status="${doc.scan_status === 'clean' ? 'verified' : (['infected', 'error', 'rejected'].includes(doc.scan_status) ? 'rejected' : '')}" data-doc-id="${doc.id}">
      <span class="doc-icon" aria-hidden="true">${icon(docIcon(doc.mime_type))}</span>
      <div class="grow">
        <div class="fw-600 text-sm break-word">${esc(doc.original_filename || doc.doc_type)}</div>
        <div class="row" style="gap:0.4rem;margin-top:0.15rem">${scanBadge(doc)}${doc.verified ? `<span class="badge" data-status="APPROVED">${icon('check')}${esc(t('staff.doc_verified'))}</span>` : ''}<span class="subtle text-xs">${esc(formatDigits(Math.max(1, Math.round((doc.size_bytes || 0) / 1024))))} KB</span></div>
      </div>
      <div class="row">
        ${doc.scan_status === 'clean' || staff ? `<button type="button" class="btn btn-secondary btn-sm" data-download-doc="${doc.id}">${icon('download')}${esc(t('common.download'))}</button>` : ''}
        ${canDelete && doc.scan_status !== 'pending' ? `<button type="button" class="btn btn-ghost btn-sm" data-delete-doc="${doc.id}" data-doc-type="${esc(doc.doc_type)}">${icon('trash')}${esc(t('common.remove'))}</button>` : ''}
      </div>
    </div>`).join('')}</div>`;
}

export function wireDocList(container, request, docs, { staff = false, canDelete = false, onDelete = null } = {}) {
  container.querySelectorAll('[data-download-doc]').forEach((btn) => btn.addEventListener('click', () => {
    const doc = (docs || []).find((d) => d.id === Number(btn.dataset.downloadDoc));
    if (doc) downloadDocument(request.id, doc, { staff });
  }));
  if (canDelete && onDelete) {
    container.querySelectorAll('[data-delete-doc]').forEach((btn) => btn.addEventListener('click', () => onDelete(Number(btn.dataset.deleteDoc), btn)));
  }
}

export function paymentSummaryList(req) {
  const payments = req.payments || (req.latest_payment ? [req.latest_payment] : []);
  if (!payments.length) return `<p class="muted text-sm">${esc(t('common.none'))}</p>`;
  return `<dl class="summary-list">${payments.map((p) => `
    <div class="summary-row"><dt>${esc(t('common.amount'))}</dt><dd>${esc(money(p.amount))} · <span class="mono text-xs">${esc(p.gateway || '')}</span></dd></div>
    <div class="summary-row"><dt>${esc(t('common.status'))}</dt><dd><span class="badge" data-status="${p.status === 'COMPLETED' || p.status === 'PAID' ? 'PAID' : (p.status === 'FAILED' ? 'PAYMENT_FAILED' : 'INITIATED')}">${esc(paymentStatusLabel(p.status === 'COMPLETED' ? 'PAID' : p.status))}</span> ${p.created_at ? `<span class="subtle text-xs">${esc(formatDateTime(p.created_at))}</span>` : ''}</dd></div>
    ${p.transaction_id ? `<div class="summary-row"><dt>${esc(t('payment.receipt'))}</dt><dd class="mono text-xs break-word">${esc(p.transaction_id)}</dd></div>` : ''}`).join('')}</dl>`;
}

export function requestMetaRow(req) {
  return `<div class="row" style="gap:0.45rem">${statusBadge(req.status)}${slaChip(req)}</div>`;
}

export function dueText(req) {
  if (!req.due_date) return '—';
  return formatDate(req.due_date);
}

export { formatDate, formatDateTime };
