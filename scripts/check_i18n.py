#!/usr/bin/env python3
"""Check frontend i18n parity and static translation-key usage.

Fails when:
  * en.json and ne.json do not have the same set of keys;
  * a literal t('section.key') call references a key missing from either language;
  * both language files do not parse as JSON.

Dynamic keys built with template strings (e.g. `status.${status}`) are checked by
the backend/frontend tests and by listing the known prefixes here.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
DYNAMIC_PREFIXES = {
    "status.": ["SUBMITTED", "UNDER_REVIEW", "PAYMENT_PENDING", "NEEDS_CORRECTION", "PENDING_APPROVAL", "PAID", "APPROVED", "READY_FOR_COLLECTION", "COMPLETED", "REJECTED", "CANCELLED", "DRAFT"],
    "payment_status.": ["INITIATED", "PENDING", "PAID", "FAILED", "CANCELLED", "REFUNDED"],
    "role.": ["citizen", "ward_clerk", "ward_officer", "municipality_admin", "super_admin"],
    "services.category_": ["all", "civil", "tax", "social", "land", "recommendation", "general", "other"],
}


def flatten(obj: dict, prefix: str = "") -> dict[str, str]:
    out: dict[str, str] = {}
    for key, value in obj.items():
        full = f"{prefix}{key}"
        if isinstance(value, dict):
            out.update(flatten(value, full + "."))
        else:
            out[full] = value
    return out


def main() -> int:
    data: dict[str, dict[str, str]] = {}
    for lang in ("en", "ne"):
        try:
            raw = json.loads((FRONTEND / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"ERROR: i18n/{lang}.json is not valid JSON: {exc}", file=sys.stderr)
            return 1
        data[lang] = flatten(raw)
        if any(not isinstance(v, str) or not v.strip() for v in data[lang].values()):
            print(f"ERROR: i18n/{lang}.json has an empty or non-string value.", file=sys.stderr)
            return 1

    en_keys, ne_keys = set(data["en"]), set(data["ne"])
    errors: list[str] = []
    if en_keys != ne_keys:
        errors.append(f"Key mismatch: only in en={sorted(en_keys - ne_keys)[:15]}; only in ne={sorted(ne_keys - en_keys)[:15]}")

    used: set[str] = set()
    for path in sorted((FRONTEND / "js").rglob("*.js")):
        source = path.read_text(encoding="utf-8")
        for match in re.finditer(r"\bt\(\s*(['\"])([A-Za-z0-9_.]+)\1", source):
            used.add(match.group(2))
    missing = sorted(k for k in used if k not in data["en"] or k not in data["ne"])
    if missing:
        errors.append("Missing keys used in JS: " + ", ".join(missing))

    dyn_missing = []
    for prefix, suffixes in DYNAMIC_PREFIXES.items():
        for suffix in suffixes:
            key = prefix + suffix
            if key not in data["en"] or key not in data["ne"]:
                dyn_missing.append(key)
    if dyn_missing:
        errors.append("Missing dynamic keys: " + ", ".join(dyn_missing))

    if errors:
        print("i18n check failed:", file=sys.stderr)
        for err in errors:
            print(" -", err, file=sys.stderr)
        return 1
    print(f"i18n check passed: {len(en_keys)} keys in both languages, {len(used)} literal keys used in JS.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
