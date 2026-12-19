"""Append-only audit logging service."""
from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import client_ip_var, user_agent_var
from app.models import AuditLog, User

SENSITIVE_DETAIL_KEYS = {"password", "token", "secret", "totp", "citizenship_number", "phone"}


def _clean_details(details: dict[str, Any] | None) -> dict[str, Any]:
    """Remove sensitive keys from audit details (never store secrets)."""
    if not details:
        return {}
    clean: dict[str, Any] = {}
    for key, value in details.items():
        if any(word in key.lower() for word in SENSITIVE_DETAIL_KEYS):
            clean[key] = "[REDACTED]"
        elif isinstance(value, dict):
            clean[key] = _clean_details(value)
        else:
            clean[key] = value
    return clean


def audit(
    db: Session,
    action: str,
    entity: str,
    entity_id: int | str | None = None,
    *,
    user: User | None = None,
    municipality_id: int | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
    user_agent: str | None = None,
    flush: bool = True,
) -> AuditLog:
    """Add an audit log row to the current transaction.

    The row is flushed so it receives an id, but the caller controls commit so
    that business changes and their audit trail commit atomically.
    """
    row = AuditLog(
        municipality_id=municipality_id if municipality_id is not None else (user.municipality_id if user else None),
        user_id=user.id if user else None,
        action=action,
        entity=entity,
        entity_id=str(entity_id) if entity_id is not None else None,
        ip_address=ip_address or (client_ip_var.get() if client_ip_var.get() != "-" else None),
        user_agent=(user_agent or user_agent_var.get())[:255] if (user_agent or user_agent_var.get()) != "-" else None,
        details=_clean_details(details),
    )
    db.add(row)
    if flush:
        db.flush()
    return row
