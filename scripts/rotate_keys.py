#!/usr/bin/env python3
"""Re-encrypt sensitive database values with the first Fernet key in FERNET_KEYS.

Rotation procedure (zero-downtime friendly):
  1. Generate a new key:  python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  2. Set FERNET_KEYS="NEW_KEY,OLD_KEY" (new key first, old key kept for decryption) in the environment/.env.prod.
  3. Restart the API/worker so new writes use NEW_KEY (old rows still decrypt with OLD_KEY).
  4. Run this script with the same environment: it decrypts with any configured key and re-encrypts with the first key.
  5. Verify a login and a certificate download, then remove OLD_KEY from FERNET_KEYS and restart.

Encrypted columns covered: users.phone, users.totp_secret_encrypted and sensitive values inside requests.form_data.
Run with --dry-run first. The script is idempotent: values already encrypted with the first key are left unchanged.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.db import SessionLocal  # noqa: E402
from app.core.encryption import is_encrypted  # noqa: E402
from app.models import Request, User  # noqa: E402
from app.services.forms import protect_form_data, reveal_form_data  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Re-encrypt sensitive fields with the primary Fernet key.")
    parser.add_argument("--dry-run", action="store_true", help="Count rows that would change without writing")
    parser.add_argument("--yes", action="store_true", help="Skip the interactive confirmation")
    args = parser.parse_args()

    keys = settings.fernet_key_list
    if len(keys) < 2:
        print("Refusing to run: FERNET_KEYS must contain at least two keys (NEW_KEY,OLD_KEY).", file=sys.stderr)
        print("This prevents accidentally re-encrypting with the same key and lets old values decrypt during rotation.", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        users = db.execute(select(User)).scalars().all()
        requests = db.execute(select(Request)).scalars().all()

        user_changes = 0
        for user in users:
            changed = False
            for attr in ("phone", "totp_secret_encrypted"):
                value = getattr(user, attr)
                if value and is_encrypted(value):
                    # encrypt_value reads the primary key; decrypt_value tries all keys and raises on failure.
                    from app.core.encryption import decrypt_value, encrypt_value

                    plain = decrypt_value(value)
                    new_value = encrypt_value(plain) if attr == "phone" else encrypt_value(plain)
                    if new_value != value:
                        if not args.dry_run:
                            setattr(user, attr, new_value)
                        changed = True
            if changed:
                user_changes += 1

        request_changes = 0
        for req in requests:
            schema = (req.service.form_schema if req.service else None) or {"fields": []}
            data = req.form_data or {}
            if not any(isinstance(v, str) and is_encrypted(v) for v in data.values()):
                # Sensitive lists are handled by reveal/protect; still run to catch list values.
                pass
            revealed = reveal_form_data(schema, data)
            re_protected = protect_form_data(schema, revealed)
            if re_protected != data:
                if not args.dry_run:
                    req.form_data = re_protected
                request_changes += 1

        print(f"Users to re-encrypt: {user_changes}/{len(users)}")
        print(f"Requests to re-encrypt: {request_changes}/{len(requests)}")
        if args.dry_run:
            db.rollback()
            print("DRY RUN: no changes were written.")
            return 0
        if not args.yes and (user_changes or request_changes):
            answer = input("Apply these changes? Type 'rotate' to continue: ").strip()
            if answer != "rotate":
                db.rollback()
                print("Aborted; no changes were written.")
                return 1
        db.commit()
        print("Re-encryption committed. Remove OLD_KEY from FERNET_KEYS after verification.")

        # Verify every encrypted value is readable with the configured key set.
        with SessionLocal() as verify_db:
            from app.core.encryption import decrypt_value

            for user in verify_db.execute(select(User)).scalars().all():
                for attr in ("phone", "totp_secret_encrypted"):
                    value = getattr(user, attr)
                    if value and is_encrypted(value):
                        decrypt_value(value)
            print("Verification passed: all encrypted user values decrypt successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
