"""Notifications, editable bilingual templates, email delivery and reminders."""
from __future__ import annotations

import logging
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import as_utc
from app.models import Notification, NotificationTemplate, Request, User, utcnow

logger = logging.getLogger(__name__)

ALL_STATUSES = (
    "DRAFT", "SUBMITTED", "PAYMENT_PENDING", "UNDER_REVIEW", "NEEDS_CORRECTION",
    "PENDING_APPROVAL", "APPROVED", "REJECTED", "READY_FOR_COLLECTION", "COMPLETED", "CANCELLED",
)

DEFAULT_TEMPLATES: dict[str, tuple[str, str]] = {
    "DRAFT": (
        "Your request {tracking_code} for {service_en} has been saved as a draft.",
        "तपाईंको {service_ne} सम्बन्धी अनुरोध {tracking_code} मस्यौदाको रूपमा सुरक्षित भएको छ।",
    ),
    "SUBMITTED": (
        "Your request {tracking_code} for {service_en} has been submitted. You can track it online.",
        "तपाईंको {service_ne} सम्बन्धी अनुरोध {tracking_code} पेश भएको छ। तपाईं यसलाई अनलाइनबाट ट्रयाक गर्न सक्नुहुन्छ।",
    ),
    "PAYMENT_PENDING": (
        "Payment is pending for request {tracking_code} ({service_en}). Please pay the fee to continue.",
        "अनुरोध {tracking_code} ({service_ne}) को शुल्क भुक्तानी बाँकी छ। अगाडि बढ्न शुल्क तिर्नुहोस्।",
    ),
    "UNDER_REVIEW": (
        "Your request {tracking_code} for {service_en} is now under review.",
        "तपाईंको {service_ne} सम्बन्धी अनुरोध {tracking_code} अब समीक्षामा छ।",
    ),
    "NEEDS_CORRECTION": (
        "Your request {tracking_code} needs correction: {remarks}. Please update and resubmit it.",
        "तपाईंको अनुरोध {tracking_code} मा सुधार आवश्यक छ: {remarks}। कृपया सच्याएर पुनः पेश गर्नुहोस्।",
    ),
    "PENDING_APPROVAL": (
        "Your request {tracking_code} has been forwarded to the ward officer for approval.",
        "तपाईंको अनुरोध {tracking_code} स्वीकृतिका लागि वडा अधिकृतसमक्ष पठाइएको छ।",
    ),
    "APPROVED": (
        "Your request {tracking_code} has been approved. Your certificate is being prepared.",
        "तपाईंको अनुरोध {tracking_code} स्वीकृत भएको छ। प्रमाणपत्र तयार हुँदैछ।",
    ),
    "REJECTED": (
        "Your request {tracking_code} was rejected: {remarks}. You may start a new request with the same details.",
        "तपाईंको अनुरोध {tracking_code} अस्वीकृत भयो: {remarks}। तपाईं उही विवरणसहित नयाँ अनुरोध सुरु गर्न सक्नुहुन्छ।",
    ),
    "READY_FOR_COLLECTION": (
        "Your certificate for request {tracking_code} is ready. Download it from your dashboard or collect it at the ward office.",
        "अनुरोध {tracking_code} को प्रमाणपत्र तयार छ। ड्यासबोर्डबाट डाउनलोड गर्नुहोस् वा वडा कार्यालयबाट लिनुहोस्।",
    ),
    "COMPLETED": (
        "Your request {tracking_code} is completed. Thank you for using Sewa Tracker.",
        "तपाईंको अनुरोध {tracking_code} सम्पन्न भएको छ। सेवा ट्रयाकर प्रयोग गर्नुभएकोमा धन्यवाद।",
    ),
    "CANCELLED": (
        "Your request {tracking_code} has been cancelled.",
        "तपाईंको अनुरोध {tracking_code} रद्द गरिएको छ।",
    ),
}


class _SafeDict(dict):  # type: ignore[type-arg]
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_body(body: str, context: dict[str, Any]) -> str:
    """Fill a notification body template; unknown placeholders are preserved."""
    try:
        return body.format_map(_SafeDict({k: ("" if v is None else str(v)) for k, v in context.items()}))
    except (ValueError, IndexError):
        return body


def template_context(request: Request, remarks: str | None = None) -> dict[str, Any]:
    """Build the placeholder context for a request notification."""
    service = request.service
    municipality = request.municipality
    return {
        "tracking_code": request.tracking_code,
        "service_en": service.name_en if service else "",
        "service_ne": service.name_ne if service else "",
        "remarks": remarks or "",
        "municipality_en": municipality.name_en if municipality else "",
        "municipality_ne": municipality.name_ne if municipality else "",
        "ward": request.ward.ward_number if request.ward else "",
    }


def get_template(db: Session, municipality_id: int, status: str, channel: str = "in_app") -> tuple[str, str]:
    """Return the editable template for a status, falling back to defaults."""
    row = db.execute(
        select(NotificationTemplate).where(
            NotificationTemplate.municipality_id == municipality_id,
            NotificationTemplate.status == status,
            NotificationTemplate.channel == channel,
        )
    ).scalar_one_or_none()
    if row is not None:
        return row.body_en, row.body_ne
    return DEFAULT_TEMPLATES.get(status, ("You have an update on request {tracking_code}.", "अनुरोध {tracking_code} मा अद्यावधिक जानकारी छ।"))


def create_notification(
    db: Session,
    *,
    user_id: int,
    request_id: int | None,
    message_en: str,
    message_ne: str,
    channel: str = "in_app",
) -> Notification:
    """Create a notification row in the current transaction."""
    row = Notification(
        user_id=user_id,
        request_id=request_id,
        message_en=message_en[:4000],
        message_ne=message_ne[:4000],
        channel=channel,
    )
    db.add(row)
    db.flush()
    return row


def notify_status_change(db: Session, request: Request, status: str, remarks: str | None = None) -> Notification:
    """Create the in-app notification for a citizen on a status change."""
    context = template_context(request, remarks)
    body_en, body_ne = get_template(db, request.municipality_id, status)
    return create_notification(
        db,
        user_id=request.citizen_id,
        request_id=request.id,
        message_en=render_body(body_en, context),
        message_ne=render_body(body_ne, context),
    )


def dispatch_email_for_notification(notification_id: int) -> None:
    """Deliver a stored notification by e-mail and SMS when the user has contacts."""
    from app.core.db import SessionLocal
    from app.core.encryption import decrypt_value
    from app.models import Request
    from app.services.sms import send_sms

    with SessionLocal() as db:
        notification = db.get(Notification, notification_id)
        if notification is None:
            return
        user = db.get(User, notification.user_id)
        if user is None:
            return
        req = db.get(Request, notification.request_id) if notification.request_id else None
        lang = user.preferred_language or "ne"
        body = notification.message_ne if lang == "ne" else notification.message_en
        delivered = False
        if user.email:
            subject = "सेवा ट्रयाकर अद्यावधिक" if lang == "ne" else "Sewa Tracker update"
            mail_body = body
            if req is not None:
                mail_body += f"\n\n{req.tracking_code}\n{settings.frontend_url.rstrip('/')}/requests/{req.id}"
            if send_email(user.email, subject, mail_body):
                delivered = True
        if settings.sms_notifications and user.phone:
            phone = decrypt_value(user.phone)
            if phone:
                sms_body = f"Sewa Tracker: {body}"
                if req is not None:
                    sms_body += f" [{req.tracking_code}]"
                if send_sms(phone, sms_body[:320]):
                    delivered = True
        if delivered:
            notification.sent_at = utcnow()
            db.commit()


def send_email(to_email: str, subject: str, body: str) -> bool:
    """Send a plain-text email through SMTP. Falls back to a redacted log line."""
    if not settings.smtp_host:
        logger.info("email_console_fallback", extra={"extra_data": {"to": to_email, "subject": subject}})
        return False
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to_email
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_starttls:
                smtp.starttls()
            if settings.smtp_user:
                smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.send_message(message)
        return True
    except Exception as exc:  # pragma: no cover - depends on external SMTP
        logger.error("email_send_failed", extra={"extra_data": {"to": to_email, "error": str(exc)}})
        return False


def send_password_reset_email(to_email: str, reset_url: str) -> bool:
    """Send the password reset link. The response to the caller never depends on this."""
    return send_email(
        to_email,
        "Reset your Sewa Tracker password / पासवर्ड रिसेट गर्नुहोस्",
        "Use this single-use link within 30 minutes to reset your password:\n"
        f"{reset_url}\n\nयो लिङ्क ३० मिनेटभित्र एक पटक मात्र प्रयोग गर्न सकिन्छ।\n",
    )


def create_reminder_notification(db: Session, request: Request, message_en: str, message_ne: str) -> Notification:
    """Create a reminder notification for a request's citizen."""
    return create_notification(
        db, user_id=request.citizen_id, request_id=request.id, message_en=message_en, message_ne=message_ne
    )


def sla_reminders(db: Session, now: datetime | None = None) -> list[Notification]:
    """Create reminders for active requests due within the next 24 hours.

    Deduplicates by checking for an existing notification for the request
    created in the last 20 hours.
    """
    moment = now or utcnow()
    horizon = moment + timedelta(hours=24)
    rows = db.execute(
        select(Request).where(
            Request.status.in_(["SUBMITTED", "UNDER_REVIEW", "NEEDS_CORRECTION", "PENDING_APPROVAL", "APPROVED"]),
            Request.due_date.is_not(None),
            Request.due_date <= horizon,
            Request.due_date >= moment,
        )
    ).scalars().all()
    created: list[Notification] = []
    for req in rows:
        recent = db.execute(
            select(Notification.id).where(
                Notification.request_id == req.id,
                Notification.created_at >= moment - timedelta(hours=20),
                Notification.message_en.like("Reminder:%"),
            )
        ).first()
        if recent:
            continue
        en = f"Reminder: request {req.tracking_code} is due within 24 hours."
        ne = f"सम्झना: अनुरोध {req.tracking_code} को समय सीमा २४ घण्टाभित्र पुग्दैछ।"
        created.append(create_reminder_notification(db, req, en, ne))
    return created


def needs_correction_reminders(db: Session, now: datetime | None = None) -> list[Notification]:
    """Remind citizens whose requests have waited 3+ days in NEEDS_CORRECTION."""
    from app.models import StatusHistory

    moment = now or utcnow()
    cutoff = moment - timedelta(days=3)
    rows = db.execute(select(Request).where(Request.status == "NEEDS_CORRECTION")).scalars().all()
    created: list[Notification] = []
    for req in rows:
        entered = db.execute(
            select(func.max(StatusHistory.changed_at)).where(
                StatusHistory.request_id == req.id, StatusHistory.to_status == "NEEDS_CORRECTION"
            )
        ).scalar_one_or_none()
        entered_at = as_utc(entered)
        if entered_at is None or entered_at > cutoff:
            continue
        recent = db.execute(
            select(Notification.id).where(
                Notification.request_id == req.id,
                Notification.created_at >= cutoff,
                Notification.message_en.like("Action needed:%"),
            )
        ).first()
        if recent:
            continue
        en = f"Action needed: request {req.tracking_code} is waiting for your corrections."
        ne = f"कारबाही आवश्यक: अनुरोध {req.tracking_code} तपाईंको सुधारको प्रतीक्षामा छ।"
        created.append(create_reminder_notification(db, req, en, ne))
    return created


def overdue_digest(db: Session, now: datetime | None = None) -> list[Notification]:
    """Create one daily overdue digest notification per ward staff member."""
    moment = now or utcnow()
    rows = db.execute(
        select(Request).where(
            Request.status.in_(["SUBMITTED", "UNDER_REVIEW", "NEEDS_CORRECTION", "PENDING_APPROVAL", "APPROVED"]),
            Request.due_date.is_not(None),
            Request.due_date < moment,
        )
    ).scalars().all()
    by_ward: dict[int, list[Request]] = {}
    for req in rows:
        by_ward.setdefault(req.ward_id, []).append(req)
    created: list[Notification] = []
    for ward_id, requests in by_ward.items():
        staff = db.execute(
            select(User).where(
                User.ward_id == ward_id,
                User.is_active.is_(True),
                User.role.in_(["ward_clerk", "ward_officer"]),
            )
        ).scalars().all()
        count = len(requests)
        for user in staff:
            already = db.execute(
                select(Notification.id).where(
                    Notification.user_id == user.id,
                    Notification.request_id.is_(None),
                    Notification.created_at >= moment - timedelta(hours=20),
                    Notification.message_en.like("Daily digest:%"),
                )
            ).first()
            if already:
                continue
            en = f"Daily digest: {count} request(s) in your ward are overdue."
            ne = f"दैनिक जानकारी: तपाईंको वडामा {count} अनुरोधको समय सीमा नाघेको छ।"
            created.append(create_notification(db, user_id=user.id, request_id=None, message_en=en, message_ne=ne))
    return created


def unread_count(db: Session, user_id: int) -> int:
    """Return the number of unread notifications for a user."""
    return int(
        db.execute(
            select(func.count(Notification.id)).where(Notification.user_id == user_id, Notification.is_read.is_(False))
        ).scalar_one()
    )
