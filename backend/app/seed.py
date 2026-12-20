"""Seed initial data: Shivraj Municipality, 11 wards, 6 services, templates and demo users.

Run with ``make seed`` (after migrations). Demo password for every account is
``SewaDemo#2026`` - change or deactivate the demo accounts before production use.
"""
from __future__ import annotations

import io
from decimal import Decimal
from typing import Any

from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.encryption import encrypt_value
from app.core.security import hash_password
from app.models import (
    CertificateTemplate,
    Holiday,
    Municipality,
    NotificationTemplate,
    Service,
    ServiceWard,
    User,
    Ward,
)
from app.services import certificates, forms, notifications, storage, workflow
from app.services.audit import audit
from app.utils.bs_date import bs_to_ad, today_bs
from app.utils.nepali import normalize_phone

DEMO_PASSWORD = "SewaDemo#2026"


def _text(key: str, en: str, ne: str, required: bool = True, **extra: Any) -> dict[str, Any]:
    return {"key": key, "type": "text", "label_en": en, "label_ne": ne, "required": required, "help_en": "", "help_ne": "", **extra}


def _base_fields() -> list[dict[str, Any]]:
    return [
        _text("applicant_full_name_ne", "Applicant full name (Nepali)", "आवेदकको पूरा नाम (नेपाली)"),
        _text("applicant_full_name_en", "Applicant full name (English)", "आवेदकको पूरा नाम (अंग्रेजी)"),
        _text("father_name_ne", "Father's name", "बुबाको नाम"),
        _text("mother_name_ne", "Mother's name", "आमाको नाम"),
        _text("grandfather_name_ne", "Grandfather's name", "बाजेको नाम", required=False),
        {"key": "citizenship_number", "type": "citizenship_number", "label_en": "Citizenship number", "label_ne": "नागरिकता नम्बर", "required": True, "help_en": "As printed on your citizenship certificate.", "help_ne": "नागरिकता प्रमाणपत्रमा लेखिएको नम्बर।", "sensitive": True},
        _text("citizenship_issue_district", "Citizenship issue district", "नागरिकता जारी जिल्ला"),
        {"key": "permanent_address", "type": "address", "label_en": "Permanent address", "label_ne": "स्थायी ठेगाना", "required": True, "help_en": "", "help_ne": ""},
        {"key": "phone", "type": "phone", "label_en": "Mobile number", "label_ne": "मोबाइल नम्बर", "required": True, "help_en": "Nepali mobile number (97/98).", "help_ne": "नेपाली मोबाइल नम्बर (९७/९८)।", "sensitive": True},
        {"key": "purpose_of_request", "type": "textarea", "label_en": "Purpose of request", "label_ne": "निवेदनको प्रयोजन", "required": True, "help_en": "", "help_ne": ""},
    ]


def _doc(key: str, en: str, ne: str, required: bool = True) -> dict[str, Any]:
    return {"key": key, "label_en": en, "label_ne": ne, "required": required}


def _service_definitions() -> list[dict[str, Any]]:
    return [
        {
            "code": "birth_registration",
            "name_en": "Birth Registration",
            "name_ne": "जन्म दर्ता",
            "description_en": "Register a child's birth and receive a birth registration certificate.",
            "description_ne": "बालबालिकाको जन्म दर्ता गरी जन्म दर्ता प्रमाणपत्र प्राप्त गर्नुहोस्।",
            "category": "civil",
            "fee_amount": 0,
            "requires_payment": False,
            "sla_days": 3,
            "required_documents": [
                _doc("hospital_birth_slip", "Hospital birth slip or ward verification", "अस्पतालको जन्म प्रमाणपत्र वा वडा प्रमाणीकरण"),
                _doc("parents_citizenship", "Parents' citizenship copies", "बुबा आमाको नागरिकताको प्रतिलिपि"),
                _doc("marriage_certificate", "Parents' marriage certificate", "बुबा आमाको विवाह दर्ता प्रमाणपत्र", required=False),
            ],
            "fields": _base_fields()
            + [
                _text("child_name_ne", "Child's name (Nepali)", "बालबालिकाको नाम (नेपाली)"),
                _text("child_name_en", "Child's name (English)", "बालबालिकाको नाम (अंग्रेजी)"),
                {"key": "sex", "type": "radio", "label_en": "Sex", "label_ne": "लिङ्ग", "required": True, "options": [{"value": "male", "label_en": "Male", "label_ne": "पुरुष"}, {"value": "female", "label_en": "Female", "label_ne": "महिला"}, {"value": "other", "label_en": "Other", "label_ne": "अन्य"}], "help_en": "", "help_ne": ""},
                {"key": "date_of_birth_bs", "type": "date_bs", "label_en": "Date of birth (BS)", "label_ne": "जन्म मिति (वि.सं.)", "required": True, "help_en": "", "help_ne": ""},
                _text("place_of_birth", "Place of birth", "जन्मस्थान"),
                _text("father_citizenship_number", "Father's citizenship number", "बुबाको नागरिकता नम्बर", sensitive=True),
                _text("mother_citizenship_number", "Mother's citizenship number", "आमाको नागरिकता नम्बर", sensitive=True),
                _text("informant_name", "Informant's name", "जानकारी दिने व्यक्तिको नाम"),
                _text("informant_relation", "Informant's relation", "जानकारीसँगको नाता"),
            ],
        },
        {
            "code": "recommendation_letter",
            "name_en": "Recommendation Letter",
            "name_ne": "सिफारिस",
            "description_en": "Request a ward recommendation letter for school, bank, scholarship or other purposes.",
            "description_ne": "विद्यालय, बैंक, छात्रवृत्ति वा अन्य प्रयोजनका लागि वडा सिफारिस पत्र माग्नुहोस्।",
            "category": "recommendation",
            "fee_amount": 0,
            "requires_payment": False,
            "sla_days": 2,
            "required_documents": [
                _doc("citizenship_copy", "Citizenship copy", "नागरिकताको प्रतिलिपि"),
                _doc("photo", "Passport-size photo", "पासपोर्ट साइजको फोटो"),
                _doc("supporting_letter", "Supporting letter (if any)", "सहयोगी पत्र (भए)", required=False),
            ],
            "fields": _base_fields()
            + [
                {"key": "recommendation_type", "type": "select", "label_en": "Recommendation type", "label_ne": "सिफारिसको प्रकार", "required": True, "options": [{"value": "school_admission", "label_en": "School admission", "label_ne": "विद्यालय भर्ना"}, {"value": "bank", "label_en": "Bank", "label_ne": "बैंक"}, {"value": "scholarship", "label_en": "Scholarship", "label_ne": "छात्रवृत्ति"}, {"value": "other", "label_en": "Other", "label_ne": "अन्य"}], "help_en": "", "help_ne": ""},
                _text("other_recommendation_type", "Please specify the type", "कृपया प्रकार खुलाउनुहोस्", required=True, visible_if={"field": "recommendation_type", "equals": "other"}),
                _text("addressed_to", "Addressed to", "सम्बोधन गरिएको निकाय"),
                {"key": "purpose_details", "type": "textarea", "label_en": "Purpose details", "label_ne": "प्रयोजनको विस्तृत विवरण", "required": True, "help_en": "", "help_ne": ""},
            ],
        },
        {
            "code": "residence_certificate",
            "name_en": "Residence Certificate",
            "name_ne": "बसोबास प्रमाणित",
            "description_en": "Certificate confirming your residence in the municipality.",
            "description_ne": "नगरपालिकामा तपाईंको बसोबास पुष्टि गर्ने प्रमाणपत्र।",
            "category": "civil",
            "fee_amount": 0,
            "requires_payment": False,
            "sla_days": 3,
            "required_documents": [
                _doc("citizenship_copy", "Citizenship copy", "नागरिकताको प्रतिलिपि"),
                _doc("land_or_rent", "Land ownership certificate or rent agreement", "जग्गा धनी प्रमाणपत्र वा भाडा सम्झौता"),
                _doc("photo", "Passport-size photo", "पासपोर्ट साइजको फोटो"),
            ],
            "fields": _base_fields()
            + [
                {"key": "years_of_residence", "type": "number", "label_en": "Years of residence", "label_ne": "बसोबास गरेको वर्ष", "required": True, "validation": {"min": 0, "max": 100}, "help_en": "", "help_ne": ""},
                {"key": "current_address", "type": "address", "label_en": "Current address", "label_ne": "हालको ठेगाना", "required": True, "help_en": "", "help_ne": ""},
                {"key": "ownership_status", "type": "radio", "label_en": "You live as", "label_ne": "तपाईं बस्नुहुन्छ", "required": True, "options": [{"value": "owner", "label_en": "Owner", "label_ne": "घरधनी"}, {"value": "tenant", "label_en": "Tenant", "label_ne": "भाडावाल"}], "help_en": "", "help_ne": ""},
                {"key": "residence_purpose", "type": "textarea", "label_en": "Purpose", "label_ne": "प्रयोजन", "required": True, "help_en": "", "help_ne": ""},
            ],
        },
        {
            "code": "relationship_certificate",
            "name_en": "Relationship Certificate",
            "name_ne": "नाता प्रमाणित",
            "description_en": "Certificate proving the relationship between two people.",
            "description_ne": "दुई व्यक्तिबीचको नाता पुष्टि गर्ने प्रमाणपत्र।",
            "category": "civil",
            "fee_amount": 0,
            "requires_payment": False,
            "sla_days": 3,
            "required_documents": [
                _doc("both_citizenship", "Citizenship copies of both persons", "दुवै व्यक्तिको नागरिकताको प्रतिलिपि"),
                _doc("photo", "Passport-size photo", "पासपोर्ट साइजको फोटो"),
            ],
            "fields": _base_fields()
            + [
                _text("relative_name_ne", "Relative's name (Nepali)", "नातेदारको नाम (नेपाली)"),
                _text("relative_name_en", "Relative's name (English)", "नातेदारको नाम (अंग्रेजी)"),
                {"key": "relationship_type", "type": "select", "label_en": "Relationship", "label_ne": "नाता", "required": True, "options": [{"value": "father", "label_en": "Father", "label_ne": "बुबा"}, {"value": "mother", "label_en": "Mother", "label_ne": "आमा"}, {"value": "son", "label_en": "Son", "label_ne": "छोरा"}, {"value": "daughter", "label_en": "Daughter", "label_ne": "छोरी"}, {"value": "brother", "label_en": "Brother", "label_ne": "भाइ"}, {"value": "sister", "label_en": "Sister", "label_ne": "बहिनी"}, {"value": "husband", "label_en": "Husband", "label_ne": "श्रीमान"}, {"value": "wife", "label_en": "Wife", "label_ne": "श्रीमती"}, {"value": "other", "label_en": "Other", "label_ne": "अन्य"}], "help_en": "", "help_ne": ""},
                _text("relative_citizenship_number", "Relative's citizenship number", "नातेदारको नागरिकता नम्बर", sensitive=True),
                {"key": "relationship_purpose", "type": "textarea", "label_en": "Purpose", "label_ne": "प्रयोजन", "required": True, "help_en": "", "help_ne": ""},
            ],
        },
        {
            "code": "tax_clearance",
            "name_en": "Tax Clearance",
            "name_ne": "कर चुक्ता",
            "description_en": "Apply for a property or business tax clearance certificate. Fee: NPR 500.",
            "description_ne": "घर, जग्गा वा व्यवसायको कर चुक्ता प्रमाणपत्रका लागि आवेदन दिनुहोस्। शुल्क: रु. ५००।",
            "category": "tax",
            "fee_amount": 500,
            "requires_payment": True,
            "sla_days": 5,
            "required_documents": [
                _doc("land_ownership", "Land ownership certificate", "जग्गा धनी प्रमाणपत्र"),
                _doc("previous_tax_receipt", "Previous tax receipt", "अघिल्लो कर तिरेको रसिद"),
                _doc("citizenship_copy", "Citizenship copy", "नागरिकताको प्रतिलिपि"),
            ],
            "fields": _base_fields()
            + [
                {"key": "tax_type", "type": "select", "label_en": "Tax type", "label_ne": "करको प्रकार", "required": True, "options": [{"value": "house", "label_en": "House", "label_ne": "घर"}, {"value": "land", "label_en": "Land", "label_ne": "जग्गा"}, {"value": "business", "label_en": "Business", "label_ne": "व्यवसाय"}], "help_en": "", "help_ne": ""},
                _text("property_identifier", "Property identifier (kitta number)", "सम्पत्ति पहिचान (कित्ता नम्बर)"),
                _text("area", "Area", "क्षेत्रफल"),
                {"key": "fiscal_year_bs", "type": "select", "label_en": "Fiscal year (BS)", "label_ne": "आर्थिक वर्ष (वि.सं.)", "required": True, "options": [{"value": "2081/082", "label_en": "2081/082", "label_ne": "२०८१/०८२"}, {"value": "2082/083", "label_en": "2082/083", "label_ne": "२०८२/०८३"}, {"value": "2083/084", "label_en": "2083/084", "label_ne": "२०८३/०८४"}], "help_en": "", "help_ne": ""},
                {"key": "amount_paid", "type": "number", "label_en": "Amount paid (NPR)", "label_ne": "तिरेको रकम (रु.)", "required": True, "validation": {"min": 0}, "help_en": "", "help_ne": ""},
                _text("business_registration_number", "Business registration number", "व्यवसाय दर्ता नम्बर", required=True, visible_if={"field": "tax_type", "equals": "business"}),
            ],
        },
        {
            "code": "migration_certificate",
            "name_en": "Migration Certificate",
            "name_ne": "बसाइँसराइ",
            "description_en": "Certificate for migrating from one ward or municipality to another.",
            "description_ne": "एक वडा वा नगरपालिकाबाट अर्को ठाउँमा बसाइँ सर्दा लाग्ने प्रमाणपत्र।",
            "category": "civil",
            "fee_amount": 0,
            "requires_payment": False,
            "sla_days": 5,
            "required_documents": [
                _doc("citizenship_copy", "Citizenship copy", "नागरिकताको प्रतिलिपि"),
                _doc("photo", "Passport-size photo", "पासपोर्ट साइजको फोटो"),
                _doc("supporting_documents", "Supporting documents", "सहयोगी कागजात", required=False),
            ],
            "fields": _base_fields()
            + [
                {"key": "from_address", "type": "address", "label_en": "Migrating from", "label_ne": "बसाइँ सर्ने ठाउँ (हालको)", "required": True, "help_en": "", "help_ne": ""},
                {"key": "to_address", "type": "address", "label_en": "Migrating to", "label_ne": "बसाइँ सर्ने ठाउँ (नयाँ)", "required": True, "help_en": "", "help_ne": ""},
                {"key": "migration_reason", "type": "textarea", "label_en": "Reason for migration", "label_ne": "बसाइँ सर्नुको कारण", "required": True, "help_en": "", "help_ne": ""},
                {"key": "family_members_moving", "type": "number", "label_en": "Family members moving", "label_ne": "सर्ने परिवारका सदस्य संख्या", "required": True, "validation": {"min": 1, "max": 50}, "help_en": "", "help_ne": ""},
            ],
        },
        {
            "code": "building_permit",
            "name_en": "Building Permit (Naksa Pass)",
            "name_ne": "भवन निर्माण अनुमति (नक्सा पास)",
            "description_en": "Apply for approval to construct or renovate a house, shop or other building.",
            "description_ne": "घर, पसल वा अन्य भवन निर्माण वा पुनर्निर्माणको स्वीकृतिका लागि आवेदन दिनुहोस्।",
            "category": "construction",
            "fee_amount": 1000,
            "requires_payment": True,
            "sla_days": 15,
            "required_documents": [
                _doc("citizenship_copy", "Citizenship copy", "नागरिकताको प्रतिलिपि"),
                _doc("land_ownership", "Land ownership certificate (lalpurja)", "जग्गा धनी प्रमाणपुर्जा (लालपुर्जा)"),
                _doc("building_blueprint", "Building blueprint / design", "भवनको नक्सा / डिजाइन"),
                _doc("neighbour_consent", "Neighbour consent letter", "छिमेकीको सहमति पत्र"),
                _doc("tax_clearance", "Land tax clearance", "मालपोत / जग्गा कर चुक्ता प्रमाण", required=False),
                _doc("engineer_design", "Engineer's structural design (multi-storey)", "इन्जिनियरको संरचनात्मक डिजाइन (बहुतल्ला)", required=False),
            ],
            "fields": _base_fields()
            + [
                _text("land_plot_number", "Plot number (kitta no.)", "जग्गा कित्ता नम्बर"),
                {"key": "land_area_sqm", "type": "number", "label_en": "Land area (sq. m.)", "label_ne": "जग्गाको क्षेत्रफल (वर्ग मि.)", "required": True, "validation": {"min": 1, "max": 1000000}, "help_en": "", "help_ne": ""},
                {"key": "building_type", "type": "select", "label_en": "Building type", "label_ne": "भवनको प्रकार", "required": True, "options": [{"value": "residential", "label_en": "Residential", "label_ne": "आवासीय"}, {"value": "commercial", "label_en": "Commercial", "label_ne": "व्यावसायिक"}, {"value": "mixed", "label_en": "Mixed use", "label_ne": "मिश्रित"}, {"value": "industrial", "label_en": "Industrial", "label_ne": "औद्योगिक"}], "help_en": "", "help_ne": ""},
                {"key": "number_of_floors", "type": "number", "label_en": "Number of floors", "label_ne": "तल्ला संख्या", "required": True, "validation": {"min": 1, "max": 20}, "help_en": "", "help_ne": ""},
                {"key": "construction_area_sqft", "type": "number", "label_en": "Construction area (sq. ft.)", "label_ne": "निर्माण क्षेत्रफल (वर्ग फिट)", "required": True, "validation": {"min": 1, "max": 1000000}, "help_en": "", "help_ne": ""},
                {"key": "estimated_cost_npr", "type": "number", "label_en": "Estimated construction cost (Rs.)", "label_ne": "अनुमानित निर्माण लागत (रु.)", "required": True, "validation": {"min": 0, "max": 10000000000}, "help_en": "", "help_ne": ""},
                _text("engineer_name", "Design engineer / contractor", "डिजाइन इन्जिनियर / ठेकेदार", required=False),
                {"key": "construction_start_bs", "type": "date_bs", "label_en": "Planned start date (BS)", "label_ne": "निर्माण सुरु गर्ने मिति (वि.सं.)", "required": False, "help_en": "", "help_ne": ""},
            ],
        },
    ]


def _make_logo(path_key: str) -> None:
    """Draw a simple fake municipal emblem (no real logo)."""
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse((8, 8, 248, 248), fill=(29, 78, 216, 255), outline=(220, 20, 60, 255), width=8)
    draw.polygon([(48, 176), (104, 92), (140, 146), (166, 108), (212, 176)], fill=(255, 255, 255, 255))
    draw.rectangle((48, 186, 212, 198), fill=(220, 20, 60, 255))
    draw.ellipse((168, 48, 204, 84), fill=(255, 255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    storage.storage.save(path_key, buf.getvalue())


def _make_signature(path_key: str) -> None:
    """Draw a fake signature scribble for demo certificates."""
    img = Image.new("RGBA", (420, 140), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    draw.line([(30, 96), (70, 52), (96, 100), (132, 40), (160, 96), (206, 58), (232, 94), (286, 48), (320, 92), (376, 64)], fill=(15, 23, 42, 255), width=5, joint="curve")
    draw.line([(60, 116), (340, 112)], fill=(15, 23, 42, 200), width=2)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    storage.storage.save(path_key, buf.getvalue())


def _holidays_for_year(year: int) -> list[tuple[str, str, str]]:
    return [
        (f"{year}-01-01", "नेपाली नयाँ वर्ष", "Nepali New Year"),
        (f"{year}-01-11", "लोकतन्त्र दिवस", "Democracy Day"),
        (f"{year}-02-15", "गणतन्त्र दिवस", "Republic Day"),
        (f"{year}-06-03", "संविधान दिवस", "Constitution Day"),
        (f"{year}-07-01", "विजया दशमी", "Vijaya Dashami"),
        (f"{year}-08-15", "छठ पर्व", "Chhath Parva"),
    ]


def seed_database(db: Session) -> dict[str, Any]:
    """Insert demo data if it is not already present. Returns a summary."""
    existing = db.execute(select(Municipality).where(Municipality.name_en == "Shivraj Municipality")).scalar_one_or_none()
    if existing is not None:
        return {"status": "already_seeded", "municipality_id": existing.id}
    municipality = Municipality(
        name_en="Shivraj Municipality",
        name_ne="शिवराज नगरपालिका",
        district="Kapilvastu",
        province="Lumbini",
        primary_color="#1d4ed8",
        address="चन्द्रौटा बजार, शिवराज नगरपालिका, कपिलवस्तु, लुम्बिनी प्रदेश",
        contact_email="info@shivarajmun.gov.np",
        contact_phone="+977-076-540118",
        office_hours="आइतबार–बिहिबार: १०:००–१७:००, शुक्रबार: १०:००–१५:००",
        is_active=True,
    )
    db.add(municipality)
    db.flush()
    logo_key = f"branding/logo-{municipality.id}.png"
    _make_logo(logo_key)
    municipality.logo_path = logo_key

    # Ward chairpersons as published on shivrajmun.gov.np (verify and update in Admin after elections).
    chairpersons = [
        "श्री खिम बिक्रम के.सी.",
        "श्री राम बहादुर चौधरी",
        "श्री टेकलाल सापकोटा",
        "श्री नसीम अहमद खाँ",
        "श्री नेत्र प्रसाद बेल्वासे",
        "श्री माहेताब आलम खाँ",
        "श्री अनुप कुमार चौधरी",
        "श्री रिजवान अहमद",
        "श्री राम गोपाल चौधरी (थारु)",
        "श्री मञ्जु मिश्र",
        "श्री रमेश्वर प्रसाद वर्मा",
    ]
    wards: list[Ward] = []
    for number in range(1, 12):
        ward = Ward(
            municipality_id=municipality.id,
            ward_number=number,
            name_en=f"Ward {number}",
            name_ne=f"वडा नं. {number}",
            chairperson_name_ne=chairpersons[number - 1],
            is_active=True,
        )
        db.add(ward)
        db.flush()
        sig_key = f"branding/ward-{ward.id}-signature.png"
        _make_signature(sig_key)
        ward.signature_path = sig_key
        wards.append(ward)

    # Notification templates for every status.
    for status in notifications.ALL_STATUSES:
        body_en, body_ne = notifications.DEFAULT_TEMPLATES.get(status, ("", ""))
        db.add(NotificationTemplate(municipality_id=municipality.id, status=status, channel="in_app", body_en=body_en, body_ne=body_ne))

    # Certificate templates and services.
    service_ids: list[int] = []
    for definition in _service_definitions():
        template = CertificateTemplate(
            municipality_id=municipality.id,
            name=f"{definition['name_en']} Certificate",
            html_template=certificates.DEFAULT_CERTIFICATE_TEMPLATE,
        )
        db.add(template)
        db.flush()
        schema = forms.validate_form_schema({"version": 1, "fields": definition["fields"]})
        service = Service(
            municipality_id=municipality.id,
            code=definition["code"],
            version=1,
            name_en=definition["name_en"],
            name_ne=definition["name_ne"],
            description_en=definition["description_en"],
            description_ne=definition["description_ne"],
            category=definition["category"],
            fee_amount=Decimal(str(definition["fee_amount"])),
            requires_payment=definition["requires_payment"],
            requires_officer_approval=True,
            sla_days=definition["sla_days"],
            required_documents=definition["required_documents"],
            form_schema=schema,
            certificate_template_id=template.id,
            is_active=True,
            is_verified=False,  # default definitions are unverified until checked against real forms
        )
        db.add(service)
        db.flush()
        for ward in wards:
            db.add(ServiceWard(service_id=service.id, ward_id=ward.id))
        db.flush()
        workflow.configure_service_transitions(db, service)
        service_ids.append(service.id)

    # Holidays for the current BS year.
    current_bs_year = today_bs()[0]
    for date_bs, name_ne, name_en in _holidays_for_year(current_bs_year):
        year, month, day = (int(x) for x in date_bs.split("-"))
        db.add(
            Holiday(
                municipality_id=municipality.id,
                date_bs=date_bs,
                date_ad=bs_to_ad(year, month, day).isoformat(),
                name_ne=name_ne,
                name_en=name_en,
            )
        )

    if settings.seed_demo_users:
        password_hash = hash_password(DEMO_PASSWORD)
        users = [
            User(municipality_id=None, full_name_en="Platform Super Admin", full_name_ne="प्लेटफर्म सुपर एडमिन", email="superadmin@sewa.gov.np", phone=None, password_hash=password_hash, role="super_admin", is_active=True, preferred_language="en"),
            User(municipality_id=municipality.id, full_name_en="Shivraj Municipality Admin", full_name_ne="शिवराज नगरपालिका प्रशासक", email="admin@shivrajmun.gov.np", phone=encrypt_value(normalize_phone("9800000002") or ""), password_hash=password_hash, role="municipality_admin", is_active=True, preferred_language="ne"),
            User(municipality_id=municipality.id, full_name_en="Ward Clerk (Ward 1)", full_name_ne="वडा सहायक (वडा १)", email="clerk@shivrajmun.gov.np", phone=encrypt_value(normalize_phone("9800000003") or ""), password_hash=password_hash, role="ward_clerk", ward_id=wards[0].id, is_active=True, preferred_language="ne"),
            User(municipality_id=municipality.id, full_name_en="Ward Officer (Ward 1)", full_name_ne="वडा अधिकृत (वडा १)", email="officer@shivrajmun.gov.np", phone=encrypt_value(normalize_phone("9800000004") or ""), password_hash=password_hash, role="ward_officer", ward_id=wards[0].id, is_active=True, preferred_language="ne"),
            User(municipality_id=municipality.id, full_name_en="Demo Citizen", full_name_ne="नमुना नागरिक", email="citizen@example.com", phone=encrypt_value(normalize_phone("9800000001") or ""), password_hash=password_hash, role="citizen", ward_id=wards[0].id, is_active=True, preferred_language="ne"),
        ]
    else:
        if not settings.admin_password:
            raise RuntimeError("ADMIN_PASSWORD must be set when SEED_DEMO_USERS is false (initial admin account).")
        users = [
            User(municipality_id=municipality.id, full_name_en="Shivraj Municipality Admin", full_name_ne="शिवराज नगरपालिका प्रशासक", email=settings.admin_email, phone=None, password_hash=hash_password(settings.admin_password), role="municipality_admin", is_active=True, preferred_language="ne"),
        ]
        if settings.superadmin_password:
            users.append(User(municipality_id=None, full_name_en="Platform Super Admin", full_name_ne="प्लेटफर्म सुपर एडमिन", email=settings.superadmin_email, phone=None, password_hash=hash_password(settings.superadmin_password), role="super_admin", is_active=True, preferred_language="en"))
    for user in users:
        db.add(user)
    db.flush()
    audit(db, "system.seeded", "municipality", municipality.id, municipality_id=municipality.id, details={"services": len(service_ids), "wards": len(wards), "users": len(users)})
    db.commit()
    return {
        "status": "seeded",
        "municipality_id": municipality.id,
        "ward_ids": [w.id for w in wards],
        "service_ids": service_ids,
        "bs_year": current_bs_year,
        "demo_password": DEMO_PASSWORD,
    }


def main() -> None:
    """CLI entry point."""
    with SessionLocal() as db:
        result = seed_database(db)
    print("Seed result:", result)
    if result["status"] == "seeded" and settings.seed_demo_users:
        print("Demo accounts (password: SewaDemo#2026):")
        for email in ("superadmin@sewa.gov.np", "admin@shivrajmun.gov.np", "clerk@shivrajmun.gov.np", "officer@shivrajmun.gov.np", "citizen@example.com"):
            print(" -", email)


if __name__ == "__main__":
    main()
