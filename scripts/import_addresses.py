#!/usr/bin/env python3
"""Import municipalities and wards from a CSV file.

Expected columns (header row required):
  municipality_name_en, municipality_name_ne, district, province, primary_color,
  ward_number, ward_name_en, ward_name_ne, chairperson_name_ne

One row = one ward. Rows with the same (district, municipality_name_en) create one
municipality and its wards. Existing municipalities/wards are updated, not duplicated.

Usage (from the repository root, inside the backend environment or container):
  backend/.venv/bin/python scripts/import_addresses.py --file samples/addresses-sample.csv
  backend/.venv/bin/python scripts/import_addresses.py --file data.csv --dry-run
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlalchemy import select  # noqa: E402

from app.core.db import SessionLocal  # noqa: E402
from app.models import Municipality, Ward  # noqa: E402

COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
REQUIRED = ["municipality_name_en", "municipality_name_ne", "district", "province", "ward_number", "ward_name_en", "ward_name_ne"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Import municipalities and wards from CSV.")
    parser.add_argument("--file", required=True, help="CSV file path")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print changes without writing to the database")
    args = parser.parse_args()

    path = Path(args.file)
    if not path.is_file():
        print(f"ERROR: file not found: {path}", file=sys.stderr)
        return 1

    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED if c not in headers]
        if missing:
            print(f"ERROR: missing CSV columns: {', '.join(missing)}", file=sys.stderr)
            return 1
        rows = [{k.strip(): (v or "").strip() for k, v in row.items() if k} for row in reader]

    if not rows:
        print("ERROR: CSV has no data rows.", file=sys.stderr)
        return 1

    grouped: "OrderedDict[tuple[str, str], list[dict[str, str]]]" = OrderedDict()
    errors: list[str] = []
    for line_no, row in enumerate(rows, start=2):
        for col in REQUIRED:
            if not row.get(col):
                errors.append(f"line {line_no}: '{col}' is empty")
        if not re.fullmatch(r"[1-9][0-9]?", row.get("ward_number", "")):
            errors.append(f"line {line_no}: ward_number must be 1-99")
        color = row.get("primary_color") or "#1d4ed8"
        if not COLOR_RE.match(color):
            errors.append(f"line {line_no}: primary_color must be #RRGGBB")
        key = (row.get("district", ""), row.get("municipality_name_en", ""))
        grouped.setdefault(key, []).append(row)

    if errors:
        print("Validation failed:", file=sys.stderr)
        for err in errors[:30]:
            print(f"  - {err}", file=sys.stderr)
        return 1

    created_m = updated_m = created_w = updated_w = 0
    with SessionLocal() as db:
        for (district, name_en), group in grouped.items():
            first = group[0]
            color = (first.get("primary_color") or "#1d4ed8").lower()
            muni = db.execute(
                select(Municipality).where(Municipality.district == district, Municipality.name_en == name_en)
            ).scalar_one_or_none()
            if muni is None:
                muni = Municipality(
                    name_en=name_en, name_ne=first["municipality_name_ne"], district=district, province=first["province"],
                    primary_color=color, address="", contact_email="", contact_phone="", office_hours="", is_active=True,
                )
                db.add(muni)
                db.flush()
                created_m += 1
                print(f"[new] municipality: {name_en} ({district})")
            else:
                muni.name_ne = first["municipality_name_ne"]
                muni.province = first["province"]
                muni.primary_color = color
                updated_m += 1
                print(f"[update] municipality: {name_en} ({district})")

            for row in group:
                ward_number = int(row["ward_number"])
                ward = db.execute(
                    select(Ward).where(Ward.municipality_id == muni.id, Ward.ward_number == ward_number)
                ).scalar_one_or_none()
                if ward is None:
                    ward = Ward(
                        municipality_id=muni.id, ward_number=ward_number, name_en=row["ward_name_en"], name_ne=row["ward_name_ne"],
                        chairperson_name_ne=row.get("chairperson_name_ne") or "", is_active=True,
                    )
                    db.add(ward)
                    created_w += 1
                else:
                    ward.name_en = row["ward_name_en"]
                    ward.name_ne = row["ward_name_ne"]
                    if row.get("chairperson_name_ne"):
                        ward.chairperson_name_ne = row["chairperson_name_ne"]
                    updated_w += 1
        if args.dry_run:
            db.rollback()
            print("DRY RUN: no changes were written.")
        else:
            db.commit()
            print("Committed.")

    print(f"Summary: municipalities +{created_m} new / {updated_m} updated; wards +{created_w} new / {updated_w} updated.")
    print("Note: notification templates and staff accounts are not created here. Use super-admin to add municipality admins; default templates are created by POST /super/municipalities.")
    if args.dry_run and created_m:
        print("For new municipalities prefer creating them through the super-admin API/UI so notification templates are seeded automatically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
