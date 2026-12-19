"""Pydantic v2 request schemas. All models reject unknown fields."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.utils.nepali import is_valid_phone, normalize_language


class StrictModel(BaseModel):
    """Base model that rejects unknown fields everywhere."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ---------------------------------------------------------------- auth
class RegisterIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name_en: str = Field(min_length=2, max_length=160)
    full_name_ne: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=30)
    phone_otp: str | None = Field(default=None, max_length=8)
    municipality_id: int = Field(gt=0)
    ward_id: int | None = Field(default=None, gt=0)
    preferred_language: str = "ne"
    captcha_token: str | None = Field(default=None, max_length=4000)

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, value: str) -> str:
        return normalize_language(value)


class PhoneOtpIn(StrictModel):
    phone: str = Field(min_length=7, max_length=30)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        if not is_valid_phone(value):
            raise ValueError("Invalid Nepali mobile number.")
        return value


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, max_length=10)


class ForgotPasswordIn(StrictModel):
    email: EmailStr
    captcha_token: str | None = Field(default=None, max_length=4000)


class ResetPasswordIn(StrictModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=10, max_length=128)


class ChangePasswordIn(StrictModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=10, max_length=128)


class TotpVerifyIn(StrictModel):
    code: str = Field(min_length=6, max_length=8)


# ---------------------------------------------------------------- requests
class RequestCreateIn(StrictModel):
    service_id: int | None = Field(default=None, gt=0)
    ward_id: int | None = Field(default=None, gt=0)
    copy_from_id: int | None = Field(default=None, gt=0)


class RequestUpdateIn(StrictModel):
    form_data: dict[str, Any]


class PayIn(StrictModel):
    gateway: Literal["fake", "manual", "esewa", "khalti"] = "fake"


class FeedbackIn(StrictModel):
    rating: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=2000)


# ---------------------------------------------------------------- staff
class TransitionIn(StrictModel):
    to_status: str = Field(min_length=3, max_length=32)
    remarks: str | None = Field(default=None, max_length=2000)


class BulkTransitionIn(StrictModel):
    request_ids: list[int] = Field(min_length=1, max_length=100)
    to_status: str = Field(min_length=3, max_length=32)
    remarks: str | None = Field(default=None, max_length=2000)


class NoteIn(StrictModel):
    body: str = Field(min_length=1, max_length=4000)


class VerifyDocumentIn(StrictModel):
    verified: bool


class RevokeCertificateIn(StrictModel):
    reason: str = Field(min_length=3, max_length=1000)


# ---------------------------------------------------------------- admin
class ServiceIn(StrictModel):
    code: str = Field(min_length=2, max_length=60, pattern=r"^[a-z][a-z0-9_]*$")
    name_en: str = Field(min_length=2, max_length=160)
    name_ne: str = Field(min_length=1, max_length=160)
    description_en: str = Field(default="", max_length=4000)
    description_ne: str = Field(default="", max_length=4000)
    category: str = Field(default="general", max_length=40)
    fee_amount: float = Field(default=0, ge=0, le=1_000_000)
    requires_payment: bool = False
    requires_officer_approval: bool = True
    sla_days: int = Field(default=3, ge=1, le=90)
    required_documents: list[dict[str, Any]] = Field(default_factory=list, max_length=30)
    form_schema: dict[str, Any] = Field(default_factory=dict)
    certificate_template_id: int | None = Field(default=None, gt=0)
    ward_ids: list[int] = Field(default_factory=list, max_length=99)
    is_verified: bool = False

    @field_validator("required_documents")
    @classmethod
    def _docs(cls, docs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        clean: list[dict[str, Any]] = []
        seen: set[str] = set()
        for doc in docs:
            key = str(doc.get("key", "")).strip()
            if not key or key in seen:
                raise ValueError("Each required document needs a unique key.")
            seen.add(key)
            clean.append(
                {
                    "key": key[:60],
                    "label_en": str(doc.get("label_en") or key)[:160],
                    "label_ne": str(doc.get("label_ne") or doc.get("label_en") or key)[:160],
                    "required": bool(doc.get("required", True)),
                }
            )
        return clean


class FormSchemaIn(StrictModel):
    form_schema: dict[str, Any]


class TemplateIn(StrictModel):
    name: str = Field(min_length=2, max_length=160)
    html_template: str = Field(min_length=20, max_length=100_000)


class TemplatePreviewIn(StrictModel):
    html_template: str = Field(min_length=20, max_length=100_000)
    service_id: int | None = Field(default=None, gt=0)
    ward_id: int | None = Field(default=None, gt=0)


class WardIn(StrictModel):
    ward_number: int = Field(ge=1, le=99)
    name_en: str = Field(min_length=2, max_length=120)
    name_ne: str = Field(min_length=1, max_length=120)
    chairperson_name_ne: str = Field(default="", max_length=120)


class WardUpdateIn(StrictModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=120)
    name_ne: str | None = Field(default=None, min_length=1, max_length=120)
    chairperson_name_ne: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None


class UserInviteIn(StrictModel):
    email: EmailStr
    full_name_en: str = Field(min_length=2, max_length=160)
    full_name_ne: str = Field(default="", max_length=160)
    phone: str = Field(default="", max_length=30)
    role: Literal["ward_clerk", "ward_officer", "municipality_admin"]
    ward_id: int | None = Field(default=None, gt=0)
    preferred_language: str = "ne"

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str) -> str:
        if value and not is_valid_phone(value):
            raise ValueError("Enter a valid Nepali mobile number.")
        return value

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, value: str) -> str:
        return normalize_language(value)


class UserUpdateIn(StrictModel):
    full_name_en: str | None = Field(default=None, min_length=2, max_length=160)
    full_name_ne: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=30)
    ward_id: int | None = Field(default=None, gt=0)
    is_active: bool | None = None
    preferred_language: str | None = None

    @field_validator("phone")
    @classmethod
    def _phone(cls, value: str | None) -> str | None:
        if value and not is_valid_phone(value):
            raise ValueError("Enter a valid Nepali mobile number.")
        return value


class AdminResetPasswordIn(StrictModel):
    new_password: str = Field(min_length=10, max_length=128)


class HolidayIn(StrictModel):
    date_bs: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    name_ne: str = Field(min_length=1, max_length=120)
    name_en: str = Field(min_length=1, max_length=120)


class NotificationTemplateIn(StrictModel):
    status: str = Field(min_length=3, max_length=32)
    channel: str = Field(default="in_app", max_length=20)
    body_en: str = Field(min_length=1, max_length=4000)
    body_ne: str = Field(min_length=1, max_length=4000)


class BrandingIn(StrictModel):
    name_en: str = Field(min_length=2, max_length=160)
    name_ne: str = Field(min_length=1, max_length=160)
    district: str = Field(min_length=1, max_length=80)
    province: str = Field(min_length=1, max_length=80)
    primary_color: str = Field(pattern=r"^#[0-9a-fA-F]{6}$")
    address: str = Field(default="", max_length=255)
    contact_email: EmailStr | None = None
    contact_phone: str = Field(default="", max_length=40)
    office_hours: str = Field(default="", max_length=255)


class MunicipalityIn(StrictModel):
    name_en: str = Field(min_length=2, max_length=160)
    name_ne: str = Field(min_length=1, max_length=160)
    district: str = Field(min_length=1, max_length=80)
    province: str = Field(min_length=1, max_length=80)
    primary_color: str = Field(default="#1d4ed8", pattern=r"^#[0-9a-fA-F]{6}$")
    address: str = Field(default="", max_length=255)
    contact_email: EmailStr | None = None
    contact_phone: str = Field(default="", max_length=40)
    office_hours: str = Field(default="", max_length=255)


class MunicipalityUpdateIn(StrictModel):
    name_en: str | None = Field(default=None, min_length=2, max_length=160)
    name_ne: str | None = Field(default=None, min_length=1, max_length=160)
    district: str | None = Field(default=None, min_length=1, max_length=80)
    province: str | None = Field(default=None, min_length=1, max_length=80)
    primary_color: str | None = Field(default=None, pattern=r"^#[0-9a-fA-F]{6}$")
    address: str | None = Field(default=None, max_length=255)
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(default=None, max_length=40)
    office_hours: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None


class MunicipalityAdminIn(StrictModel):
    email: EmailStr
    full_name_en: str = Field(min_length=2, max_length=160)
    full_name_ne: str = Field(default="", max_length=160)
    municipality_id: int = Field(gt=0)
    phone: str = Field(default="", max_length=30)
    preferred_language: str = "ne"

    @field_validator("preferred_language")
    @classmethod
    def _lang(cls, value: str) -> str:
        return normalize_language(value)


class MunicipalityAdminUpdateIn(StrictModel):
    full_name_en: str | None = Field(default=None, min_length=2, max_length=160)
    full_name_ne: str | None = Field(default=None, max_length=160)
    is_active: bool | None = None
    municipality_id: int | None = Field(default=None, gt=0)
