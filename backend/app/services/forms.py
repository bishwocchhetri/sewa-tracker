"""Dynamic form schema validation, server-side data validation and field encryption."""
from __future__ import annotations

import copy
import re
from typing import Any

from app.core.encryption import decrypt_value, encrypt_value, is_encrypted
from app.core.errors import validation_error
from app.utils.bs_date import parse_bs
from app.utils.nepali import normalize_citizenship, normalize_phone

FIELD_TYPES: frozenset[str] = frozenset(
    {
        "text", "textarea", "number", "date_bs", "select", "radio", "checkbox",
        "phone", "citizenship_number", "address", "file",
    }
)
SENSITIVE_TYPES: frozenset[str] = frozenset({"phone", "citizenship_number"})
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")
_OPTION_VALUE_RE = re.compile(r"^[A-Za-z0-9_\-./ ]{1,80}$")


def option_values(field: dict[str, Any]) -> list[str]:
    """Return the list of allowed option values for a field."""
    options = field.get("options") or []
    return [str(o.get("value")) for o in options if isinstance(o, dict) and o.get("value") is not None]


def validate_form_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize an admin-authored form schema.

    Raises a 422 AppError when the schema is structurally invalid.
    """
    errors: dict[str, str] = {}
    if not isinstance(schema, dict):
        raise validation_error("Form schema must be an object.", {"schema": "Must be an object."})
    fields = schema.get("fields")
    if not isinstance(fields, list):
        raise validation_error("Form schema needs a fields list.", {"fields": "Must be a list."})
    if len(fields) > 80:
        raise validation_error("A form can have at most 80 fields.", {"fields": "Too many fields."})
    seen: set[str] = set()
    normalized_fields: list[dict[str, Any]] = []
    for index, raw in enumerate(fields):
        prefix = f"fields[{index}]"
        if not isinstance(raw, dict):
            errors[prefix] = "Field must be an object."
            continue
        field = copy.deepcopy(raw)
        key = str(field.get("key", "")).strip()
        if not _KEY_RE.match(key):
            errors[f"{prefix}.key"] = "Key must be lowercase letters, numbers and underscores (2-50 chars)."
        elif key in seen:
            errors[f"{prefix}.key"] = "Duplicate field key."
        field["key"] = key
        ftype = str(field.get("type", "")).strip()
        if ftype not in FIELD_TYPES:
            errors[f"{prefix}.type"] = f"Unsupported field type. Allowed: {', '.join(sorted(FIELD_TYPES))}."
        if not str(field.get("label_en", "")).strip():
            errors[f"{prefix}.label_en"] = "English label is required."
        if not str(field.get("label_ne", "")).strip():
            errors[f"{prefix}.label_ne"] = "Nepali label is required."
        field["required"] = bool(field.get("required", False))
        field["sensitive"] = bool(field.get("sensitive", False)) or ftype in SENSITIVE_TYPES
        if ftype in ("select", "radio"):
            options = field.get("options")
            if not isinstance(options, list) or len(options) < 1:
                errors[f"{prefix}.options"] = "At least one option is required."
            else:
                clean_options = []
                for opt in options:
                    if not isinstance(opt, dict) or not _OPTION_VALUE_RE.match(str(opt.get("value", ""))):
                        errors[f"{prefix}.options"] = "Each option needs a valid value and labels."
                        break
                    clean_options.append(
                        {
                            "value": str(opt["value"]),
                            "label_en": str(opt.get("label_en", opt["value"])),
                            "label_ne": str(opt.get("label_ne", opt.get("label_en", opt["value"]))),
                        }
                    )
                field["options"] = clean_options
        elif ftype == "checkbox":
            options = field.get("options")
            if options:
                if not isinstance(options, list):
                    errors[f"{prefix}.options"] = "Options must be a list."
                else:
                    field["options"] = [
                        {
                            "value": str(o.get("value", "")),
                            "label_en": str(o.get("label_en", o.get("value", ""))),
                            "label_ne": str(o.get("label_ne", o.get("label_en", o.get("value", "")))),
                        }
                        for o in options
                        if isinstance(o, dict) and _OPTION_VALUE_RE.match(str(o.get("value", "")))
                    ]
        validation = field.get("validation") or {}
        if not isinstance(validation, dict):
            errors[f"{prefix}.validation"] = "Validation rules must be an object."
            validation = {}
        clean_validation: dict[str, Any] = {}
        for rule in ("min", "max"):
            if rule in validation and validation[rule] is not None:
                try:
                    clean_validation[rule] = float(validation[rule])
                except (TypeError, ValueError):
                    errors[f"{prefix}.validation.{rule}"] = "Must be a number."
        if validation.get("pattern"):
            try:
                re.compile(str(validation["pattern"]))
                clean_validation["pattern"] = str(validation["pattern"])
            except re.error:
                errors[f"{prefix}.validation.pattern"] = "Invalid regular expression."
        field["validation"] = clean_validation
        visible_if = field.get("visible_if")
        if visible_if:
            if not isinstance(visible_if, dict) or not visible_if.get("field") or "equals" not in visible_if:
                errors[f"{prefix}.visible_if"] = "visible_if needs field and equals."
            elif str(visible_if["field"]) not in seen:
                errors[f"{prefix}.visible_if"] = "visible_if must reference an earlier field."
            else:
                field["visible_if"] = {"field": str(visible_if["field"]), "equals": visible_if["equals"]}
        else:
            field.pop("visible_if", None)
        field.setdefault("help_en", "")
        field.setdefault("help_ne", "")
        seen.add(key)
        normalized_fields.append(field)
    if errors:
        raise validation_error("Invalid form schema.", errors)
    return {"version": 1, "fields": normalized_fields}


def _is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def is_field_visible(field: dict[str, Any], data: dict[str, Any]) -> bool:
    """Evaluate the field's conditional visibility against current data."""
    condition = field.get("visible_if")
    if not condition:
        return True
    actual = data.get(condition.get("field"))
    expected = condition.get("equals")
    if isinstance(actual, list):
        return str(expected) in [str(v) for v in actual]
    if isinstance(actual, bool):
        return str(actual).lower() == str(expected).lower()
    return actual is not None and str(actual) == str(expected)


def _validate_address(value: Any, required: bool) -> tuple[dict[str, str] | None, str | None]:
    if not isinstance(value, dict):
        return None, "Address must be an object."
    allowed = {"province", "district", "municipality", "ward", "tole"}
    unknown = set(value.keys()) - allowed
    if unknown:
        return None, f"Unknown address parts: {', '.join(sorted(unknown))}."
    clean: dict[str, str] = {}
    for part in ("province", "district", "municipality", "ward", "tole"):
        item = value.get(part, "")
        if item is None:
            item = ""
        if not isinstance(item, (str, int)):
            return None, f"Address part {part} must be text."
        text = str(item).strip()
        if len(text) > (80 if part == "tole" else 60):
            return None, f"Address part {part} is too long."
        clean[part] = text
    if required:
        for part in ("province", "district", "municipality", "ward"):
            if not clean.get(part):
                return None, f"Address part {part} is required."
    if clean.get("ward"):
        if clean["ward"].isdigit() and not (1 <= int(clean["ward"]) <= 99):
            return None, "Ward number must be between 1 and 99."
    return clean, None


def _validate_value(field: dict[str, Any], value: Any, required: bool) -> tuple[Any, str | None]:
    """Validate one field value; returns ``(clean_value, error_message)``."""
    ftype = field["type"]
    label = field.get("label_en") or field["key"]
    rules = field.get("validation") or {}
    if _is_empty(value):
        if required and ftype != "file":
            return None, "This field is required."
        return value, None
    if ftype in ("text", "textarea"):
        if not isinstance(value, str):
            return None, f"{label} must be text."
        text = value.strip()
        max_len = int(rules.get("max", 5000 if ftype == "textarea" else 500))
        if len(text) < int(rules.get("min", 0)):
            return None, f"{label} must be at least {int(rules['min'])} characters."
        if len(text) > max_len:
            return None, f"{label} must be at most {max_len} characters."
        if rules.get("pattern") and not re.fullmatch(str(rules["pattern"]), text):
            return None, f"{label} has an invalid format."
        return text, None
    if ftype == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return None, f"{label} must be a number."
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None, f"{label} must be a number."
        if number != number or number in (float("inf"), float("-inf")):
            return None, f"{label} must be a valid number."
        low = rules.get("min")
        high = rules.get("max")
        if low is not None and number < float(low):
            return None, f"{label} must be at least {low:g}."
        if high is not None and number > float(high):
            return None, f"{label} must be at most {high:g}."
        return int(number) if number.is_integer() else number, None
    if ftype == "date_bs":
        try:
            year, month, day = parse_bs(str(value))
        except ValueError as exc:
            return None, f"{label}: {exc}"
        normalized = f"{year:04d}-{month:02d}-{day:02d}"
        if rules.get("min") and normalized < str(rules["min"]):
            return None, f"{label} is earlier than the allowed date."
        if rules.get("max") and normalized > str(rules["max"]):
            return None, f"{label} is later than the allowed date."
        return normalized, None
    if ftype in ("select", "radio"):
        if not isinstance(value, str) or value not in option_values(field):
            return None, f"{label} has an invalid choice."
        return value, None
    if ftype == "checkbox":
        options = option_values(field)
        if options:
            if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
                return None, f"{label} must be a list of choices."
            invalid = [v for v in value if v not in options]
            if invalid:
                return None, f"{label} has an invalid choice."
            return list(dict.fromkeys(value)), None
        if not isinstance(value, bool):
            return None, f"{label} must be true or false."
        if required and value is not True:
            return None, "This field is required."
        return value, None
    if ftype == "phone":
        normalized_phone = normalize_phone(str(value))
        if normalized_phone is None:
            return None, "Enter a valid Nepali mobile number (97/98 + 8 digits)."
        return normalized_phone, None
    if ftype == "citizenship_number":
        normalized_citizenship = normalize_citizenship(str(value))
        if normalized_citizenship is None:
            return None, "Enter a valid citizenship number."
        return normalized_citizenship, None
    if ftype == "address":
        return _validate_address(value, required)
    if ftype == "file":
        return None, None
    return None, "Unsupported field type."


def validate_form_data(
    schema: dict[str, Any],
    data: Any,
    *,
    require_required: bool = False,
    uploaded_doc_types: set[str] | None = None,
) -> dict[str, Any]:
    """Validate submitted form data against the stored schema.

    ``require_required=False`` is used for draft autosave (partial data).
    Unknown fields are always rejected. Returns the cleaned data.
    """
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise validation_error("Form data must be an object.", {"form_data": "Must be an object."})
    fields = schema.get("fields", []) if isinstance(schema, dict) else []
    field_map = {f["key"]: f for f in fields if "key" in f}
    errors: dict[str, str] = {}
    unknown = set(data.keys()) - set(field_map.keys())
    if unknown:
        raise validation_error(
            "Form contains unknown fields.", {key: "Unknown field." for key in sorted(unknown)[:20]}
        )
    clean: dict[str, Any] = {}
    docs = uploaded_doc_types or set()
    # First pass: clean visible provided values (needed for visibility checks).
    for field in fields:
        key = field["key"]
        visible = is_field_visible(field, data)
        ftype = field["type"]
        required = bool(field.get("required")) and require_required
        if ftype == "file":
            if required and visible and key not in docs:
                errors[key] = "Please upload the required file."
            continue
        if key not in data:
            if require_required and required and visible:
                errors[key] = "This field is required."
            continue
        value = data.get(key)
        if not visible:
            # Hidden fields are validated for type when supplied but never required.
            cleaned, error = _validate_value(field, value, False)
        else:
            cleaned, error = _validate_value(field, value, required)
        if error:
            errors[key] = error
        else:
            clean[key] = cleaned
    if errors:
        raise validation_error("Validation failed.", errors)
    return clean


def protect_form_data(schema: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Encrypt sensitive field values before storing in JSONB."""
    fields = {f["key"]: f for f in schema.get("fields", [])} if isinstance(schema, dict) else {}
    protected: dict[str, Any] = {}
    for key, value in data.items():
        field = fields.get(key, {})
        sensitive = bool(field.get("sensitive")) or field.get("type") in SENSITIVE_TYPES
        if sensitive and value not in (None, ""):
            if isinstance(value, list):
                protected[key] = [encrypt_value(str(v)) if not is_encrypted(v) else v for v in value]
            else:
                protected[key] = encrypt_value(str(value)) if not is_encrypted(value) else value
        else:
            protected[key] = value
    return protected


def reveal_form_data(schema: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Decrypt sensitive field values for authorized readers."""
    fields = {f["key"]: f for f in schema.get("fields", [])} if isinstance(schema, dict) else {}
    revealed: dict[str, Any] = {}
    for key, value in (data or {}).items():
        field = fields.get(key, {})
        sensitive = bool(field.get("sensitive")) or field.get("type") in SENSITIVE_TYPES or is_encrypted(value)
        if sensitive and isinstance(value, str) and is_encrypted(value):
            revealed[key] = decrypt_value(value)
        elif sensitive and isinstance(value, list):
            revealed[key] = [decrypt_value(v) if isinstance(v, str) and is_encrypted(v) else v for v in value]
        else:
            revealed[key] = value
    return revealed


def masked_form_data(schema: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    """Return form data with sensitive values masked to the last 3 characters."""
    from app.core.encryption import mask_value

    revealed = reveal_form_data(schema, data)
    fields = {f["key"]: f for f in schema.get("fields", [])} if isinstance(schema, dict) else {}
    for key, field in fields.items():
        if key in revealed and (field.get("sensitive") or field.get("type") in SENSITIVE_TYPES):
            value = revealed[key]
            revealed[key] = mask_value(str(value)) if not isinstance(value, list) else [mask_value(str(v)) for v in value]
    return revealed


def field_label(field: dict[str, Any], language: str = "en") -> str:
    """Return a field label in the requested language, falling back to English."""
    if language == "ne":
        return str(field.get("label_ne") or field.get("label_en") or field.get("key", ""))
    return str(field.get("label_en") or field.get("key", ""))


def readable_entries(schema: dict[str, Any], data: dict[str, Any], language: str = "en") -> list[dict[str, str]]:
    """Flatten visible form data into ``[{key,label,value}]`` for summaries/PDFs."""
    fields = schema.get("fields", []) if isinstance(schema, dict) else []
    rows: list[dict[str, str]] = []
    for field in fields:
        key = field["key"]
        if key not in data or field.get("type") == "file":
            continue
        value = data.get(key)
        if isinstance(value, dict):
            text = ", ".join(str(v) for v in value.values() if v not in (None, ""))
        elif isinstance(value, list):
            opts = {str(o.get("value")): option_label(o, language) for o in field.get("options") or []}
            text = ", ".join(opts.get(str(v), str(v)) for v in value)
        elif isinstance(value, bool):
            text = ("हो" if language == "ne" else "Yes") if value else ("होइन" if language == "ne" else "No")
        else:
            opts = {str(o.get("value")): option_label(o, language) for o in field.get("options") or []}
            text = opts.get(str(value), str(value if value is not None else ""))
        rows.append({"key": key, "label": field_label(field, language), "value": text})
    return rows


def option_label(option: dict[str, Any], language: str = "en") -> str:
    """Return an option label in the requested language."""
    if language == "ne":
        return str(option.get("label_ne") or option.get("label_en") or option.get("value", ""))
    return str(option.get("label_en") or option.get("value", ""))
