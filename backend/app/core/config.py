"""Application configuration.

All values come from environment variables or a local ``.env`` file. Production
start-up is refused when development defaults are still in use.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = BASE_DIR / "backend"

DEV_SECRET_KEY = "dev-only-secret-key-change-me-0123456789abcdef0123456789abcdef"
DEV_JWT_SECRET = "dev-only-jwt-secret-change-me-0123456789abcdef0123456789abcdef"
DEV_FERNET_KEY = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="


class Settings(BaseSettings):
    """Typed application settings loaded from the environment."""

    model_config = SettingsConfigDict(
        env_file=(str(BASE_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "Sewa Tracker"
    app_env: Literal["development", "test", "production"] = "development"
    debug: bool = True
    public_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:8000"
    allowed_origins: str = "http://localhost:8000,http://localhost:3000"

    secret_key: str = DEV_SECRET_KEY
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    tracking_secret: str = ""
    metrics_token: str = "dev-metrics-token"

    fernet_keys: str = DEV_FERNET_KEY
    database_url: str = f"sqlite:///{BASE_DIR / 'storage' / 'sewa.db'}"
    redis_url: str = ""
    db_pool_size: int = 10
    db_max_overflow: int = 20

    storage_dir: Path = BASE_DIR / "storage"
    upload_dir: Path = BASE_DIR / "storage" / "uploads"
    certificate_dir: Path = BASE_DIR / "storage" / "certificates"
    branding_dir: Path = BASE_DIR / "storage" / "branding"
    frontend_dir: Path = BASE_DIR / "frontend"
    # Windows only: GTK3 bin directory for WeasyPrint PDF rendering (ignored elsewhere).
    gtk_bin_dir: str = ""
    max_upload_bytes: int = 5 * 1024 * 1024
    max_files_per_request: int = 10

    cookie_secure: bool = False
    cookie_domain: str | None = None

    require_2fa_for_staff: bool = False
    rate_limit_enabled: bool = True
    captcha_enabled: bool = False
    captcha_secret: str = ""
    data_retention_days: int = 3650

    # Seeding: demo accounts are for development only. In production the seed
    # creates the initial admin accounts with passwords supplied below.
    seed_demo_users: bool = True
    admin_email: str = "admin@shivrajmun.gov.np"
    admin_password: str = ""
    superadmin_email: str = "superadmin@sewa.gov.np"
    superadmin_password: str = ""

    smtp_host: str = ""
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = False
    email_from: str = "Sewa Tracker <no-reply@sewa.local>"

    # Mobile verification: 6-digit OTP for account registration.
    phone_verification: bool = True
    sms_notifications: bool = True
    otp_valid_minutes: int = 10
    sms_provider: Literal["console", "sparrow"] = "console"
    sparrow_sms_url: str = "https://api.sparrowsms.com/v2/sms/"
    sparrow_sms_token: str = ""
    sparrow_sms_identity: str = ""

    clamav_host: str = ""
    clamav_port: int = 3310

    payment_gateway: Literal["fake", "esewa", "khalti"] = "fake"
    esewa_secret_key: str = "8gBm/:&EnhH.1/q"
    esewa_product_code: str = "EPAYTEST"
    esewa_base_url: str = "https://rc-epay.esewa.com.np/api/epay/main/v2/form"
    esewa_status_url: str = "https://rc.esewa.com.np/api/epay/transaction/status/"
    khalti_secret_key: str = "live_secret_key_68791341fdd94846a146f0457ff7b455"
    khalti_base_url: str = "https://dev.khalti.com/api/v2"
    fake_gateway_secret: str = "fake-gateway-secret"

    sentry_dsn: str = ""
    log_level: str = "INFO"

    # Rate limits (requests per window seconds)
    login_limit: int = 20
    register_limit: int = 5
    forgot_limit: int = 5
    tracking_limit: int = 60
    verify_limit: int = 60
    upload_limit: int = 30
    payment_limit: int = 20

    @field_validator("database_url")
    @classmethod
    def _normalize_database_url(cls, value: str) -> str:
        """Accept standard postgres URLs from hosting providers (Render, Heroku...)."""
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value[len("postgres://"):]
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value[len("postgresql://"):]
        return value

    @field_validator("tracking_secret", mode="after")
    @classmethod
    def _default_tracking_secret(cls, value: str, info: object) -> str:
        if value:
            return value
        data = getattr(info, "data", {})
        return str(data.get("secret_key", DEV_SECRET_KEY)) + ":tracking"

    @field_validator("debug")
    @classmethod
    def _no_debug_in_prod(cls, value: bool) -> bool:
        return value

    @model_validator(mode="after")
    def _resolve_relative_paths(self) -> "Settings":
        """Resolve relative storage/frontend paths against the project root, not the CWD."""
        for name in ("storage_dir", "upload_dir", "certificate_dir", "branding_dir", "frontend_dir"):
            path = getattr(self, name)
            if not path.is_absolute():
                setattr(self, name, (BASE_DIR / path).resolve())
        return self

    @property
    def is_production(self) -> bool:
        """Return True when running with the production profile."""
        return self.app_env == "production"

    @property
    def is_test(self) -> bool:
        """Return True when running tests."""
        return self.app_env == "test"

    @property
    def fernet_key_list(self) -> list[str]:
        """Return Fernet keys in rotation order (first key encrypts)."""
        return [k.strip() for k in self.fernet_keys.split(",") if k.strip()]

    @property
    def cors_origins(self) -> list[str]:
        """Return the CORS allow-list as a list."""
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    def validate_production(self) -> None:
        """Raise RuntimeError if production safeguards are not met."""
        if not self.is_production:
            return
        problems: list[str] = []
        if self.debug:
            problems.append("DEBUG must be false")
        if self.secret_key == DEV_SECRET_KEY or len(self.secret_key) < 32:
            problems.append("SECRET_KEY must be set to a long random value")
        if self.jwt_secret == DEV_JWT_SECRET or len(self.jwt_secret) < 32:
            problems.append("JWT_SECRET must be set to a long random value")
        if DEV_FERNET_KEY in self.fernet_key_list:
            problems.append("FERNET_KEYS must not use the development key")
        if self.metrics_token == "dev-metrics-token":
            problems.append("METRICS_TOKEN must be set")
        if not self.cookie_secure:
            problems.append("COOKIE_SECURE must be true")
        if self.require_2fa_for_staff is False:
            problems.append("REQUIRE_2FA_FOR_STAFF must be true")
        if self.seed_demo_users:
            problems.append("SEED_DEMO_USERS must be false (demo accounts use a public password)")
        if self.phone_verification and self.sms_provider == "console":
            problems.append("SMS_PROVIDER must be a real provider when PHONE_VERIFICATION is enabled")
        if self.sms_provider == "sparrow" and not (self.sparrow_sms_token and self.sparrow_sms_identity):
            problems.append("SPARROW_SMS_TOKEN and SPARROW_SMS_IDENTITY are required for the sparrow SMS provider")
        if self.captcha_enabled and not self.captcha_secret:
            problems.append("CAPTCHA_SECRET is required when CAPTCHA_ENABLED is true")
        if problems:
            raise RuntimeError("Refusing to start in production: " + "; ".join(problems))


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings object."""
    return Settings()


settings = get_settings()
