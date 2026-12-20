"""Certificate template rendering, PDF generation, verification and revocation."""
from __future__ import annotations

import base64
import io
import logging
import os
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import qrcode
from jinja2 import Environment, select_autoescape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import BASE_DIR, settings
from app.core.errors import AppError, not_found
from app.core.security import as_utc
from app.models import Certificate, CertificateTemplate, Municipality, Request, Service, User, Ward, utcnow
from app.services import storage
from app.services.audit import audit
from app.services.forms import readable_entries, reveal_form_data
from app.utils.bs_date import to_bs_long, to_bs_str
from app.utils.nepali import name_initial

logger = logging.getLogger(__name__)
_jinja = Environment(autoescape=select_autoescape(default=True, default_for_string=True))

DEFAULT_CERTIFICATE_TEMPLATE = """<!DOCTYPE html>
<html lang="ne">
<head>
<meta charset="utf-8">
<style>
{{ font_face_css | safe }}
@page { size: A4; margin: 0; }
* { box-sizing: border-box; }
body { margin: 0; font-family: 'Noto Sans Devanagari', 'Noto Sans', sans-serif; color: #0f172a; background: #ffffff; line-height: 1.65; }
.sheet { position: relative; width: 210mm; min-height: 297mm; padding: 12mm; }
.frame { border: 2.5pt solid #1d4ed8; border-radius: 4mm; padding: 9mm 11mm; min-height: 273mm; position: relative; background: #fbfcff; }
.frame:before { content: ''; position: absolute; inset: 2.2mm; border: 0.6pt solid #dc143c; border-radius: 2.5mm; pointer-events: none; }
.header { display: flex; align-items: center; gap: 6mm; border-bottom: 1.2pt solid #cbd5e1; padding-bottom: 5mm; }
.logo { width: 24mm; height: 24mm; object-fit: contain; }
.logo-fallback { width: 24mm; height: 24mm; border-radius: 50%; background: #1d4ed8; color: #fff; font-size: 16pt; font-weight: 700; text-align: center; line-height: 24mm; }
.muni { flex: 1; text-align: center; }
.muni .ne { font-size: 20pt; font-weight: 700; color: #1d4ed8; margin: 0; }
.muni .en { font-size: 10pt; letter-spacing: .12em; text-transform: uppercase; color: #475569; margin: 1mm 0 0; }
.muni .meta { font-size: 8.5pt; color: #64748b; margin-top: 1mm; }
.title { text-align: center; margin: 9mm 0 3mm; }
.title .np { font-size: 24pt; font-weight: 700; color: #b91c1c; margin: 0; }
.title .en { font-size: 9pt; letter-spacing: .22em; text-transform: uppercase; color: #64748b; margin-top: 1mm; }
.cert-no { text-align: center; font-size: 9pt; color: #475569; margin-bottom: 6mm; }
.cert-no b { color: #0f172a; }
.body-text { font-size: 11.5pt; margin: 0 0 5mm; text-align: justify; }
.subject { border: 1pt solid #cbd5e1; background: #ffffff; border-radius: 3mm; padding: 5mm 6mm; margin-bottom: 5mm; }
.subject h3 { margin: 0 0 3mm; font-size: 11pt; color: #1d4ed8; }
table.details { width: 100%; border-collapse: collapse; font-size: 9.8pt; }
table.details td { padding: 1.6mm 2mm; border-bottom: 0.5pt solid #e2e8f0; vertical-align: top; }
table.details td.label { width: 38%; color: #475569; font-weight: 600; }
.signature-row { display: flex; justify-content: space-between; align-items: flex-end; margin-top: 12mm; }
.sign { width: 62mm; text-align: center; font-size: 9pt; color: #334155; }
.sign img { max-height: 16mm; max-width: 52mm; display: block; margin: 0 auto 1mm; }
.sign .line { border-top: 0.7pt solid #64748b; margin-top: 1mm; padding-top: 1.5mm; }
.qr-box { width: 48mm; text-align: center; font-size: 7.8pt; color: #475569; }
.qr-box img { width: 30mm; height: 30mm; display: block; margin: 0 auto 1.5mm; }
.verify { word-break: break-all; font-size: 7pt; }
.footer { margin-top: 7mm; border-top: 0.7pt solid #e2e8f0; padding-top: 2.5mm; font-size: 7.6pt; color: #64748b; text-align: center; }
</style>
</head>
<body>
<div class="sheet">
  <div class="frame">
    <div class="header">
      {% if logo_data_uri %}<img class="logo" src="{{ logo_data_uri }}" alt="Logo">{% else %}<div class="logo-fallback">से</div>{% endif %}
      <div class="muni">
        <p class="ne">{{ municipality.name_ne }}</p>
        <p class="en">{{ municipality.name_en }}</p>
        <p class="meta">{{ municipality.address }}{% if municipality.district %} · {{ municipality.district }}, {{ municipality.province }}{% endif %}</p>
      </div>
      <div style="width:24mm"></div>
    </div>

    <div class="title">
      <p class="np">{{ service.name_ne }} — प्रमाणपत्र</p>
      <p class="en">{{ service.name_en }} Certificate</p>
    </div>
    <p class="cert-no">प्रमाणपत्र नं. / Certificate No.: <b>{{ certificate_no }}</b> &nbsp;·&nbsp; मिति / Date: <b>{{ issued_date_bs_ne }}</b> ({{ issued_date_bs }})</p>

    <p class="body-text">
      यस <b>{{ municipality.name_ne }}</b>, वडा नं. {{ ward.ward_number }} कार्यालयबाट यो प्रमाणपत्र दिइएको छ कि
      <b>{{ applicant_name }}</b> को मिति <b>{{ issued_date_bs_ne }}</b> मा दर्ता भएको तपसिलमा उल्लेखित विवरणको आधारमा
      <b>{{ service.name_ne }}</b> प्रदान गरिएको छ। यो प्रमाणपत्र डिजिटल प्रणालीबाट जारी गरिएको हो र यसको वैधता
      क्युआर कोड वा तल दिइएको वेबसाइटबाट जाँच गर्न सकिन्छ।
    </p>

    <div class="subject">
      <h3>विवरण / Particulars</h3>
      <table class="details">
        {% for entry in entries_ne %}
        <tr><td class="label">{{ entry.label }}</td><td>{{ entry.value }}</td></tr>
        {% endfor %}
      </table>
    </div>

    <div class="signature-row">
      <div class="sign">
        {% if signature_data_uri %}<img src="{{ signature_data_uri }}" alt="Signature">{% endif %}
        <div class="line">{{ ward.chairperson_name_ne }}</div>
        <div>वडा अध्यक्ष, वडा नं. {{ ward.ward_number }}</div>
        <div>{{ municipality.name_ne }}</div>
      </div>
      <div class="qr-box">
        <img src="{{ qr_data_uri }}" alt="Verification QR code">
        <div>स्क्यान गरी प्रमाणपत्र जाँच्नुहोस्</div>
        <div class="verify">{{ verify_url }}</div>
      </div>
    </div>

    <div class="footer">
      पेश / Submitted: {{ tracking_code }} · जारी मिति (AD): {{ issued_date_ad }} · यो प्रमाणपत्र सेवा ट्रयाकर प्रणालीबाट जारी गरिएको हो।
    </div>
  </div>
</div>
</body>
</html>
"""


def font_face_css() -> str:
    """Return CSS that embeds the bundled Devanagari font in generated PDFs."""
    font_path = (settings.frontend_dir / "assets" / "fonts" / "NotoSansDevanagari.ttf").resolve()
    if not font_path.is_file():
        font_path = Path(settings.frontend_dir / "assets" / "fonts" / "NotoSansDevanagari-Regular.ttf")
    return (
        "@font-face { font-family: 'Noto Sans Devanagari'; "
        f"src: url('{font_path.as_uri()}'); font-weight: 100 900; }}"
    )


def _safe_url_fetcher(url: str) -> dict[str, Any]:
    """Only allow data URIs and local font assets when rendering PDFs."""
    from weasyprint.urls import default_url_fetcher

    if url.startswith("data:"):
        return default_url_fetcher(url)
    if url.startswith("file://"):
        path = Path(unquote(urlparse(url).path)).resolve()
        allowed = [(settings.frontend_dir / "assets").resolve(), (settings.storage_dir / "branding").resolve()]
        if any(root == path or root in path.parents for root in allowed):
            return default_url_fetcher(url)
    raise ValueError("Blocked external resource in certificate template")


def render_html(template_html: str, context: dict[str, Any]) -> str:
    """Render a certificate Jinja template with autoescaping."""
    template = _jinja.from_string(template_html)
    return template.render(**context)


def qr_data_uri(text: str) -> str:
    """Return a PNG QR code as a data URI."""
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=6, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def build_context(
    *,
    municipality: Municipality,
    ward: Ward,
    service: Service,
    fields: dict[str, Any],
    certificate_no: str,
    verification_code: str,
    tracking_code: str,
    issued_at: datetime,
    issuer_role: str = "ward_officer",
) -> dict[str, Any]:
    """Build the template context for a certificate."""
    schema = service.form_schema or {}
    entries_ne = readable_entries(schema, fields, "ne")
    entries_en = readable_entries(schema, fields, "en")
    applicant = ""
    for key in ("child_name_ne", "child_name_en", "applicant_full_name_ne", "applicant_full_name_en"):
        if fields.get(key):
            applicant = str(fields[key])
            break
    if not applicant:
        for entry in entries_ne:
            if entry["value"]:
                applicant = entry["value"]
                break
    nepal_time = issued_at.astimezone(timezone.utc) + timedelta(hours=5, minutes=45)
    verify_base = settings.public_url.rstrip("/")
    verify_url = f"{verify_base}/verify/{verification_code}"
    logo_key = municipality.logo_path
    if logo_key and not logo_key.startswith(("branding/", "uploads/")):
        logo_key = f"branding/{logo_key}"
    sig_key = ward.signature_path
    if sig_key and not sig_key.startswith(("branding/", "uploads/")):
        sig_key = f"branding/{sig_key}"
    return {
        "municipality": {
            "name_ne": municipality.name_ne,
            "name_en": municipality.name_en,
            "district": municipality.district,
            "province": municipality.province,
            "address": municipality.address,
            "contact_email": municipality.contact_email,
            "contact_phone": municipality.contact_phone,
        },
        "ward": {
            "ward_number": ward.ward_number,
            "name_ne": ward.name_ne,
            "name_en": ward.name_en,
            "chairperson_name_ne": ward.chairperson_name_ne,
        },
        "service": {"name_ne": service.name_ne, "name_en": service.name_en, "code": service.code},
        "certificate_no": certificate_no,
        "verification_code": verification_code,
        "verify_url": verify_url,
        "tracking_code": tracking_code,
        "qr_data_uri": qr_data_uri(verify_url),
        "logo_data_uri": storage.read_asset_data_uri(logo_key) if logo_key else "",
        "signature_data_uri": storage.read_asset_data_uri(sig_key) if sig_key else "",
        "issued_date_bs": to_bs_str(nepal_time),
        "issued_date_bs_ne": to_bs_long(nepal_time, nepali=True),
        "issued_date_ad": nepal_time.strftime("%Y-%m-%d"),
        "applicant_name": applicant,
        "fields": fields,
        "entries_ne": entries_ne,
        "entries_en": entries_en,
        "font_face_css": font_face_css(),
        "issuer_role": issuer_role,
    }


def _register_gtk_dlls() -> None:
    """On Windows, make the GTK runtime visible to ctypes/cffi before importing WeasyPrint.

    Since Python 3.8, PATH is not searched for DLL dependencies of ctypes-loaded
    libraries, so the GTK bin directory must be registered explicitly.
    """
    if os.name != "nt" or not settings.gtk_bin_dir:
        return
    path = Path(settings.gtk_bin_dir)
    if path.is_dir() and hasattr(os, "add_dll_directory"):
        try:
            os.add_dll_directory(str(path))
        except OSError:  # pragma: no cover - defensive
            pass


def render_pdf(html: str) -> bytes:
    """Render HTML to PDF with WeasyPrint. Raises 503 if native libs are missing."""
    _register_gtk_dlls()
    try:
        from weasyprint import HTML
    except Exception as exc:  # pragma: no cover - depends on host libraries
        logger.error("weasyprint_unavailable", extra={"extra_data": {"error": str(exc)}})
        raise AppError(
            503,
            "PDF engine is not available on this server. Install Pango/Cairo (see docs/DEPLOYMENT.md).",
            "PDF_ENGINE_UNAVAILABLE",
        ) from exc
    return HTML(string=html, base_url=str(BASE_DIR), url_fetcher=_safe_url_fetcher).write_pdf()


def template_html_for_service(db: Session, service: Service, municipality_id: int) -> str:
    """Return the service's template HTML or the built-in fallback."""
    template = None
    if service.certificate_template_id:
        template = db.get(CertificateTemplate, service.certificate_template_id)
    if template is None:
        template = db.execute(
            select(CertificateTemplate).where(CertificateTemplate.municipality_id == municipality_id).limit(1)
        ).scalar_one_or_none()
    return template.html_template if template else DEFAULT_CERTIFICATE_TEMPLATE


def generate_certificate(db: Session, request: Request, issued_by: User | None) -> Certificate:
    """Create the certificate row and PDF inside the current transaction."""
    if request.certificate is not None:
        return request.certificate
    now = utcnow()
    nepal_date = now + timedelta(hours=5, minutes=45)
    bs_year = nepal_date.year + 57  # Baishakh 1 falls in mid-April; handled precisely below.
    issued_bs = (nepal_date.date())
    from app.utils.bs_date import ad_to_bs

    bs_year = ad_to_bs(issued_bs)[0]
    certificate_no = f"ST-{bs_year}-{request.ward.ward_number:02d}-{request.id:06d}"
    verification_code = secrets.token_urlsafe(24)
    service = request.service
    schema = service.form_schema or {}
    fields = reveal_form_data(schema, request.form_data or {})
    context = build_context(
        municipality=request.municipality,
        ward=request.ward,
        service=service,
        fields=fields,
        certificate_no=certificate_no,
        verification_code=verification_code,
        tracking_code=request.tracking_code,
        issued_at=now,
        issuer_role=issued_by.role if issued_by else "system",
    )
    html = render_html(template_html_for_service(db, service, request.municipality_id), context)
    pdf_bytes = render_pdf(html)
    pdf_key = f"certificates/{request.municipality_id}/{uuid.uuid4().hex}.pdf"
    storage.storage.save(pdf_key, pdf_bytes)
    cert = Certificate(
        request_id=request.id,
        certificate_no=certificate_no,
        pdf_path=pdf_key,
        verification_code=verification_code,
        issued_by=issued_by.id if issued_by else None,
        issued_at=now,
    )
    db.add(cert)
    db.flush()
    request.certificate = cert
    audit(
        db,
        "certificate.issued",
        "certificate",
        cert.id,
        user=issued_by,
        municipality_id=request.municipality_id,
        details={"request_id": request.id, "certificate_no": certificate_no, "tracking_code": request.tracking_code},
    )
    return cert


def revoke_certificate(db: Session, certificate: Certificate, actor: User, reason: str) -> Certificate:
    """Revoke a certificate. The verification page then reports it as revoked."""
    if certificate.revoked_at is not None:
        return certificate
    certificate.revoked_at = utcnow()
    certificate.revoked_by = actor.id
    certificate.revocation_reason = reason[:1000]
    audit(
        db,
        "certificate.revoked",
        "certificate",
        certificate.id,
        user=actor,
        municipality_id=actor.municipality_id,
        details={"certificate_no": certificate.certificate_no, "reason": reason[:200]},
    )
    return certificate


def _holder_name(request: Request) -> str:
    fields = reveal_form_data(request.service.form_schema or {}, request.form_data or {})
    for key in ("child_name_ne", "child_name_en", "applicant_full_name_ne", "applicant_full_name_en"):
        if fields.get(key):
            return str(fields[key])
    for value in fields.values():
        if isinstance(value, str) and value.strip():
            return value
    return ""


def verify_certificate(db: Session, code: str) -> dict[str, Any]:
    """Return the public verification result. Never exposes personal data beyond an initial."""
    cert = db.execute(
        select(Certificate).where(Certificate.verification_code == code.strip())
    ).scalar_one_or_none()
    if cert is None:
        return {"valid": False, "status": "not_found"}
    req = cert.request
    nepal_time = as_utc(cert.issued_at or utcnow())
    assert nepal_time is not None
    result: dict[str, Any] = {
        "valid": cert.revoked_at is None,
        "status": "valid" if cert.revoked_at is None else "revoked",
        "certificate_no": cert.certificate_no,
        "service_name_en": req.service.name_en,
        "service_name_ne": req.service.name_ne,
        "issued_at": nepal_time.isoformat(),
        "issued_at_bs": to_bs_str(nepal_time + timedelta(hours=5, minutes=45)),
        "municipality_name_en": req.municipality.name_en,
        "municipality_name_ne": req.municipality.name_ne,
        "ward_number": req.ward.ward_number,
        "holder_initial": name_initial(_holder_name(req)),
    }
    if cert.revoked_at is not None:
        revoked_at = as_utc(cert.revoked_at)
        result["revoked_at"] = revoked_at.isoformat() if revoked_at else None
    return result


def preview_context(municipality: Municipality, service: Service | None, ward: Ward | None) -> dict[str, Any]:
    """Build a fake-data context for the admin template preview."""
    sample_schema = (service.form_schema if service else None) or {
        "fields": [
            {"key": "applicant_full_name_ne", "type": "text", "label_ne": "आवेदकको पूरा नाम (नेपाली)", "label_en": "Applicant full name (Nepali)"},
            {"key": "applicant_full_name_en", "type": "text", "label_ne": "आवेदकको पूरा नाम (अंग्रेजी)", "label_en": "Applicant full name (English)"},
            {"key": "purpose", "type": "textarea", "label_ne": "निवेदनको प्रयोजन", "label_en": "Purpose"},
        ]
    }
    demo_values = {
        "applicant_full_name_ne": "राम बहादुर श्रेष्ठ",
        "applicant_full_name_en": "Ram Bahadur Shrestha",
        "child_name_ne": "सीता श्रेष्ठ",
        "child_name_en": "Sita Shrestha",
        "purpose": "शैक्षिक प्रयोजनका लागि सिफारिस",
        "purpose_of_request": "शैक्षिक प्रयोजनका लागि सिफारिस",
    }
    fields: dict[str, Any] = {}
    for field in sample_schema.get("fields", []):
        key = field["key"]
        if field["type"] == "file":
            continue
        if key in demo_values:
            fields[key] = demo_values[key]
        elif field["type"] == "date_bs":
            fields[key] = "2083-09-03"
        elif field["type"] == "phone":
            fields[key] = "+9779800000001"
        elif field["type"] == "citizenship_number":
            fields[key] = "01-02-000000-00000"
        elif field["type"] == "number":
            fields[key] = 1
        elif field["type"] == "checkbox":
            fields[key] = True if not field.get("options") else [field["options"][0]["value"]]
        elif field["type"] in ("select", "radio"):
            fields[key] = field["options"][0]["value"] if field.get("options") else ""
        elif field["type"] == "address":
            fields[key] = {"province": "बागमती", "district": "काठमाडौं", "municipality": municipality.name_ne, "ward": "1", "tole": "नमुना टोल"}
        else:
            fields[key] = str(field.get("label_ne") or "नमुना")
    demo_service = service
    if demo_service is None:
        demo_service = Service(
            id=0, municipality_id=municipality.id, code="PREVIEW", version=1,
            name_en="Sample Service", name_ne="नमुना सेवा", description_en="", description_ne="",
            category="general", fee_amount=0, requires_payment=False, requires_officer_approval=True,
            sla_days=3, required_documents=[], form_schema=sample_schema, is_active=True, is_verified=False,
        )
    demo_ward = ward or Ward(
        id=0, municipality_id=municipality.id, ward_number=1, name_en="Ward 1", name_ne="वडा नं. १",
        chairperson_name_ne="श्री नमुना अध्यक्ष", signature_path=None,
    )
    return build_context(
        municipality=municipality,
        ward=demo_ward,
        service=demo_service,
        fields=fields,
        certificate_no="ST-2083-01-000123",
        verification_code="SAMPLE-VERIFICATION-CODE",
        tracking_code="W1-2083-000123-K7",
        issued_at=utcnow(),
    )


def no_certificate() -> AppError:
    """Return the standard 404 when no certificate has been issued yet."""
    return not_found("Certificate")
