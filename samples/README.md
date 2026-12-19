# Samples

This folder contains optional input data for operating Sewa Tracker. No real
municipality service definitions were supplied with the project brief, so the
seeded demo services are **unverified examples** (`is_verified=false`) and must
be reviewed by each municipality before launch.

## `addresses-sample.csv`

A template for bulk-importing municipalities and wards with
`scripts/import_addresses.py`.

Columns (one row per ward):

| Column | Required | Notes |
| --- | --- | --- |
| `municipality_name_en` | yes | Used with `district` to find or create the municipality |
| `municipality_name_ne` | yes | Nepali name |
| `district` | yes | District name |
| `province` | yes | Province name |
| `primary_color` | no | `#RRGGBB`, defaults to `#1d4ed8` |
| `ward_number` | yes | Integer 1–99, unique within the municipality |
| `ward_name_en`, `ward_name_ne` | yes | Ward display names |
| `chairperson_name_ne` | no | Printed on certificates above the signature |

```bash
# Validate only
backend/.venv/bin/python scripts/import_addresses.py --file samples/addresses-sample.csv --dry-run
# Import into the configured database
backend/.venv/bin/python scripts/import_addresses.py --file samples/addresses-sample.csv
```

For **new** municipalities prefer the super-admin UI or
`POST /api/v1/super/municipalities`, because that also seeds the default
notification templates. The CSV importer is best for adding wards to existing
municipalities or migrating lists prepared by the municipality.

## Service definitions and certificate templates

The brief mentions that service definitions, certificate HTML templates and
logo files may be provided under `samples/`; none were present in the build
workspace. Default examples live in `backend/app/seed.py`:

- 6 services (birth registration, recommendation, residence, relationship,
  tax clearance, migration), all marked unverified.
- Default certificate HTML template, seeded per service.
- Demo branding: Shivraj Municipality, 11 wards, demo staff and citizen accounts.

Replace them through **Administration → Services / Certificate templates /
Branding**, then tick “Verified” only after the municipality approves the form,
documents, fee and legal wording.
