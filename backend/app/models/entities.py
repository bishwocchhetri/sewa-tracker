"""SQLAlchemy 2.x ORM models for Sewa Tracker.

All tenant-owned rows carry ``municipality_id``. Every request query in the
service layer is scoped by municipality and, for ward staff, by ward.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    """Return the current UTC time."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Declarative base for all models."""


class Municipality(Base):
    """A local government (palika) tenant."""

    __tablename__ = "municipalities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_ne: Mapped[str] = mapped_column(String(160), nullable=False)
    district: Mapped[str] = mapped_column(String(80), nullable=False)
    province: Mapped[str] = mapped_column(String(80), nullable=False)
    logo_path: Mapped[str | None] = mapped_column(String(255))
    primary_color: Mapped[str] = mapped_column(String(20), nullable=False, default="#1d4ed8")
    address: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    contact_email: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    contact_phone: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    office_hours: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    wards: Mapped[list["Ward"]] = relationship(back_populates="municipality", cascade="all, delete-orphan")


class Ward(Base):
    """A ward inside a municipality."""

    __tablename__ = "wards"
    __table_args__ = (
        UniqueConstraint("municipality_id", "ward_number", name="uq_ward_municipality_number"),
        CheckConstraint("ward_number >= 1 AND ward_number <= 99", name="ck_ward_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), nullable=False, index=True)
    ward_number: Mapped[int] = mapped_column(Integer, nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_ne: Mapped[str] = mapped_column(String(120), nullable=False)
    chairperson_name_ne: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    signature_path: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    municipality: Mapped["Municipality"] = relationship(back_populates="wards")


class User(Base):
    """A platform user with a single explicit role."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "role IN ('citizen','ward_clerk','ward_officer','municipality_admin','super_admin')",
            name="ck_user_role",
        ),
        Index("ix_users_municipality_role", "municipality_id", "role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int | None] = mapped_column(ForeignKey("municipalities.id", ondelete="SET NULL"), nullable=True, index=True)
    full_name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    full_name_ne: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    phone: Mapped[str | None] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default="citizen")
    ward_id: Mapped[int | None] = mapped_column(ForeignKey("wards.id", ondelete="SET NULL"), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_logins: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    totp_secret_encrypted: Mapped[str | None] = mapped_column(String(512))
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    preferred_language: Mapped[str] = mapped_column(String(5), nullable=False, default="ne")
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    municipality: Mapped["Municipality | None"] = relationship(lazy="joined")
    ward: Mapped["Ward | None"] = relationship(lazy="joined", foreign_keys=[ward_id])


class PasswordResetToken(Base):
    """Single-use, hashed password reset token."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RefreshToken(Base):
    """Opaque refresh token, stored hashed, grouped into rotation families."""

    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    family_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped["User"] = relationship(lazy="joined")


class CertificateTemplate(Base):
    """Admin-editable Jinja2 HTML template used to render certificates."""

    __tablename__ = "certificate_templates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    html_template: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Service(Base):
    """A municipality service definition. Each edit creates a new version row."""

    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("municipality_id", "code", "version", name="uq_service_code_version"),
        CheckConstraint("sla_days >= 1 AND sla_days <= 90", name="ck_service_sla"),
        CheckConstraint("fee_amount >= 0", name="ck_service_fee"),
        Index("ix_services_municipality_active", "municipality_id", "is_active"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(60), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_ne: Mapped[str] = mapped_column(String(160), nullable=False)
    description_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    description_ne: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="general")
    fee_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0"))
    requires_payment: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_officer_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sla_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    required_documents: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False, default=list)
    form_schema: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    certificate_template_id: Mapped[int | None] = mapped_column(ForeignKey("certificate_templates.id", ondelete="SET NULL"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    ward_links: Mapped[list["ServiceWard"]] = relationship(
        back_populates="service", cascade="all, delete-orphan", lazy="selectin"
    )
    template: Mapped["CertificateTemplate | None"] = relationship(lazy="joined", foreign_keys=[certificate_template_id])


class ServiceWard(Base):
    """Which wards offer a service."""

    __tablename__ = "service_wards"

    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), primary_key=True)
    ward_id: Mapped[int] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), primary_key=True, index=True)

    service: Mapped["Service"] = relationship(back_populates="ward_links")
    ward: Mapped["Ward"] = relationship(lazy="joined")


class WorkflowTransition(Base):
    """Data-driven workflow transitions, configured per service version."""

    __tablename__ = "workflow_transitions"
    __table_args__ = (
        UniqueConstraint("service_id", "from_status", "to_status", name="uq_transition_service_edge"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    allowed_role: Mapped[str] = mapped_column(String(32), nullable=False)
    requires_remarks: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    label_en: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    label_ne: Mapped[str] = mapped_column(String(80), nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Request(Base):
    """A citizen service request."""

    __tablename__ = "requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('DRAFT','SUBMITTED','PAYMENT_PENDING','UNDER_REVIEW','NEEDS_CORRECTION',"
            "'PENDING_APPROVAL','APPROVED','REJECTED','READY_FOR_COLLECTION','COMPLETED','CANCELLED')",
            name="ck_request_status",
        ),
        Index("ix_requests_queue", "municipality_id", "ward_id", "status", "due_date"),
        Index("ix_requests_created", "created_at"),
        Index("ix_requests_assigned", "assigned_to"),
        Index("ix_requests_citizen", "citizen_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="RESTRICT"), nullable=False, index=True)
    tracking_code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    citizen_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="RESTRICT"), nullable=False, index=True)
    service_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    ward_id: Mapped[int] = mapped_column(ForeignKey("wards.id", ondelete="RESTRICT"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="DRAFT", index=True)
    form_data: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    assigned_to: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    service: Mapped["Service"] = relationship(lazy="joined", foreign_keys=[service_id])
    ward: Mapped["Ward"] = relationship(lazy="joined", foreign_keys=[ward_id])
    municipality: Mapped["Municipality"] = relationship(lazy="joined", foreign_keys=[municipality_id])
    citizen: Mapped["User"] = relationship(lazy="joined", foreign_keys=[citizen_id])
    assignee: Mapped["User | None"] = relationship(lazy="joined", foreign_keys=[assigned_to])
    documents: Mapped[list["RequestDocument"]] = relationship(back_populates="request", cascade="all, delete-orphan", lazy="selectin")
    history: Mapped[list["StatusHistory"]] = relationship(back_populates="request", cascade="all, delete-orphan", lazy="selectin", order_by="StatusHistory.changed_at")
    payments: Mapped[list["Payment"]] = relationship(back_populates="request", cascade="all, delete-orphan", lazy="selectin")
    certificate: Mapped["Certificate | None"] = relationship(back_populates="request", uselist=False, lazy="selectin")
    feedback: Mapped["Feedback | None"] = relationship(back_populates="request", uselist=False, lazy="selectin")
    notes: Mapped[list["RequestNote"]] = relationship(back_populates="request", cascade="all, delete-orphan", lazy="selectin", order_by="RequestNote.created_at")


class RequestDocument(Base):
    """An uploaded supporting document."""

    __tablename__ = "request_documents"
    __table_args__ = (
        CheckConstraint("scan_status IN ('pending','clean','infected','error')", name="ck_document_scan_status"),
        Index("ix_documents_request", "request_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False, index=True)
    doc_type: Mapped[str] = mapped_column(String(80), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(120), nullable=False, unique=True)
    storage_key: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    mime_type: Mapped[str] = mapped_column(String(80), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    scan_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verified_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    request: Mapped["Request"] = relationship(back_populates="documents")


class StatusHistory(Base):
    """Append-only record of each workflow transition."""

    __tablename__ = "status_history"
    __table_args__ = (Index("ix_status_history_request", "request_id", "changed_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False, index=True)
    from_status: Mapped[str | None] = mapped_column(String(32))
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    remarks: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    request: Mapped["Request"] = relationship(back_populates="history")


class Certificate(Base):
    """An issued certificate with a public verification code."""

    __tablename__ = "certificates"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    certificate_no: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    pdf_path: Mapped[str] = mapped_column(String(400), nullable=False)
    verification_code: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    issued_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    revocation_reason: Mapped[str | None] = mapped_column(Text)

    request: Mapped["Request"] = relationship(back_populates="certificate")


class Payment(Base):
    """A payment attempt against a request."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("gateway IN ('esewa','khalti','manual','fake')", name="ck_payment_gateway"),
        CheckConstraint("status IN ('INITIATED','PENDING','COMPLETED','FAILED')", name="ck_payment_status"),
        Index("ix_payments_request", "request_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False, index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    gateway: Mapped[str] = mapped_column(String(20), nullable=False)
    gateway_ref: Mapped[str | None] = mapped_column(String(160))
    transaction_id: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="INITIATED")
    raw_response: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    request: Mapped["Request"] = relationship(back_populates="payments")


class Notification(Base):
    """In-app or email notification for a user."""

    __tablename__ = "notifications"
    __table_args__ = (Index("ix_notifications_user", "user_id", "is_read", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id: Mapped[int | None] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=True)
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    message_ne: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="in_app")
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class NotificationTemplate(Base):
    """Editable bilingual notification body per status and channel."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        UniqueConstraint("municipality_id", "status", "channel", name="uq_notification_template"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, default="in_app")
    body_en: Mapped[str] = mapped_column(Text, nullable=False)
    body_ne: Mapped[str] = mapped_column(Text, nullable=False)


class AuditLog(Base):
    """Append-only audit trail. Database triggers block UPDATE and DELETE."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_municipality_created", "municipality_id", "created_at"),
        Index("ix_audit_logs_entity", "entity", "entity_id"),
        Index("ix_audit_logs_action", "action"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int | None] = mapped_column(ForeignKey("municipalities.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    entity: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class Holiday(Base):
    """Public holiday in BS and AD dates, used by the SLA calculator."""

    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("municipality_id", "date_bs", name="uq_holiday_municipality_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    municipality_id: Mapped[int] = mapped_column(ForeignKey("municipalities.id", ondelete="CASCADE"), nullable=False, index=True)
    date_bs: Mapped[str] = mapped_column(String(10), nullable=False)
    date_ad: Mapped[str] = mapped_column(String(10), nullable=False)
    name_ne: Mapped[str] = mapped_column(String(120), nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)


class Feedback(Base):
    """Citizen feedback after a request is completed."""

    __tablename__ = "feedback"
    __table_args__ = (CheckConstraint("rating >= 1 AND rating <= 5", name="ck_feedback_rating"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False, unique=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    request: Mapped["Request"] = relationship(back_populates="feedback")


class RequestNote(Base):
    """Internal staff note. Never returned to citizens."""

    __tablename__ = "request_notes"
    __table_args__ = (Index("ix_request_notes_request", "request_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("requests.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    request: Mapped["Request"] = relationship(back_populates="notes")


class TrackingCounter(Base):
    """Per-ward, per-BS-year counter for concurrency-safe tracking codes."""

    __tablename__ = "tracking_counters"

    ward_id: Mapped[int] = mapped_column(ForeignKey("wards.id", ondelete="CASCADE"), primary_key=True)
    bs_year: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_value: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class IdempotencyKey(Base):
    """Stored response for idempotent POST requests."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (UniqueConstraint("user_id", "endpoint", "key", name="uq_idempotency_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(160), nullable=False)
    key: Mapped[str] = mapped_column(String(128), nullable=False)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# ORM-level guard: an AuditLog row can never be updated or deleted through the ORM.
@event.listens_for(AuditLog, "before_update")
def _block_audit_update(mapper: object, connection: object, target: object) -> None:
    raise RuntimeError("audit_logs is append-only; UPDATE is not allowed")


@event.listens_for(AuditLog, "before_delete")
def _block_audit_delete(mapper: object, connection: object, target: object) -> None:
    raise RuntimeError("audit_logs is append-only; DELETE is not allowed")
