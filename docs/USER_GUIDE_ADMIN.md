# प्रशासक प्रयोगकर्ता निर्देशिका / Administrator Guide

## नेपालीमा

यो निर्देशिका नगरपालिका प्रशासक (municipality_admin) र सुपर प्रशासक (super_admin) दुवैका लागि हो।

### नगरपालिका प्रशासक (Admin workspace: `/admin`)

**पहिलो पटक**
1. `admin@...` खाताबाट लग इन गरी **प्रोफाइल → सुरक्षा** मा पासवर्ड बदल्नुहोस् र 2FA खोल्नुहोस्।
2. **ब्रान्डिङ र कार्यालय विवरण** मा नाम (ने/EN), जिल्ला, प्रदेश, मुख्य रङ, लोगो, सम्पर्क फोन/इमेल, ठेगाना र कार्यालय समय राख्नुहोस्।
3. **वडाहरू** मा प्रत्येक वडाको नम्बर, नाम र अध्यक्षको नाम राख्नुहोस् र अध्यक्षको हस्ताक्षर PNG/JPG अपलोड गर्नुहोस् (प्रमाणपत्रमा प्रयोग हुन्छ)।
4. **प्रयोगकर्ता** मा स्टाफलाई निमन्त्रणा दिनुहोस्: पूरा नाम, इमेल, फोन, भूमिका (वडा सहायक/वडा अधिकृत/नगरपालिका प्रशासक) र वडा तोक्नुहोस्। अस्थायी पासवर्ड एक पटक देखिन्छ — सुरक्षित माध्यमबाट पठाउनुहोस् र पहिलो लग इनमा बदल्न लगाउनुहोस्।

**सेवा र फाराम**
- **सेवाहरू → नयाँ सेवा:** कोड (सानो अक्षर, जस्तै `birth_registration`), नाम ने/EN, विवरण, श्रेणी, शुल्क, शुल्क लाग्ने हो/होइन, अधिकृत स्वीकृति आवश्यक हो/होइन, SLA कार्य दिन (१–९०), कागजात, वडा, प्रमाणपत्र ढाँचा र “प्रमाणित” चिन्ह।
- **आवश्यक कागजात:** प्रत्येक कागजातको key (अंग्रेजी, अद्वितीय), नाम ने/EN र अनिवार्य हो/होइन। नागरिकले अपलोड गर्दा यही key प्रयोग हुन्छ।
- **फाराम निर्माणकर्ता:** फिल्ड थप्नुहोस् — प्रकार (text, textarea, number, date_bs, select, radio, checkbox, phone, citizenship_number, address, file), key, लेबल ने/EN, अनिवार्य, विकल्प (select/radio/checkbox का लागि), संवेदनशील (encrypt गरिन्छ), र `visible_if` (कुनै अघिल्लो फिल्डको मान बराबर भए मात्र देखिने)। फिल्ड क्रम मिलाउनुहोस्।
- **संस्करण:** सेवा सम्पादन गरी सुरक्षित गर्दा नयाँ संस्करण बन्छ; पुराना आवेदनले आफ्नो समयको फाराम/शुल्क नै राख्छन्। निष्क्रिय सेवा नागरिकबाट लुक्छ। मेटाउनुको सट्टा निष्क्रिय गर्नु राम्रो हो।
- **महत्त्वपूर्ण:** सेवा सुरु गर्नुअघि कानुनी/नियमावली अनुसार शुल्क, कागजात, फाराम र SLA नगरपालिकाबाट स्वीकृत गराएर मात्र “प्रमाणित” गर्नुहोस्।

**प्रमाणपत्र ढाँचा**
- **प्रमाणपत्र ढाँचा → नयाँ/सम्पादन:** HTML लेख्नुहोस् वा प्लेसहोल्डर बटनबाट थप्नुहोस् (जस्तै `{{ municipality.name_ne }}`, `{{ applicant_name_ne }}`, `{{ certificate_no }}`, `{{ issued_at_bs }}`, `{{ ward.chairperson_name_ne }}`, `{{ ward.signature_data_uri }}`, `{{ qr_data_uri }}`, `{{ verification_url }}`)।
- दायाँपट्टिको **प्रत्यक्ष झलक** मा नमूना डाटासहित कसरी देखिन्छ हेर्नुहोस्; सेवा/वडा बदलेर पनि जाँच्न सकिन्छ। वास्तविक प्रमाणपत्र निकाल्नुअघि परीक्षण आवेदनबाट PDF जाँच्नुहोस्।
- प्रयोगमा रहेको ढाँचा मेट्न मिल्दैन (पहिले सेवाबाट हटाउनुहोस्)।

**अन्य व्यवस्थापन**
- **सार्वजनिक बिदा:** वि.सं. मिति (YYYY-MM-DD) छानी नाम ने/EN राख्नुहोस्। शनिबार र यी बिदा SLA गणनामा छुट्छन्।
- **सूचना ढाँचा:** प्रत्येक स्थितिका लागि ने/EN सन्देश; प्लेसहोल्डर `{tracking_code}`, `{service_en}`, `{service_ne}`, `{remarks}`, `{municipality_en}`, `{municipality_ne}`, `{ward}` प्रयोग गर्नुहोस्।
- **प्रतिवेदन:** अवधि (सबै/आर्थिक वर्ष/AD वा BS दायरा) छानी कुल, सम्पन्न, प्रक्रियामा, अस्वीकृत, शुल्क, औसत घण्टा, स्थिति/सेवा/वडा विवरण र SLA हेर्नुहोस्; CSV/XLSX निर्यात गर्नुहोस्।
- **लेखापरीक्षण लग:** कार्य, वस्तु, मिति र पृष्ठ अनुसार खोज्नुहोस्; CSV निर्यात गर्नुहोस्। लग अपरिवर्तनीय (append-only) छ — कसैले पनि सम्पादन/मेट्न सक्दैन।
- **प्रयोगकर्ता:** खाता सम्पादन, अस्थायी पासवर्ड रिसेट, 2FA रिसेट, निष्क्रिय/सक्रिय। आफ्नै खाता निष्क्रिय गर्न मिल्दैन। नागरिक खाता **अनामीकरण** गर्दा व्यक्तिगत पहिचान हट्छ र सत्र रद्द हुन्छ; अनुरोध अभिलेख/तथ्याङ्कका लागि रहन्छ।

### सुपर प्रशासक (`/super`)
- **नगरपालिका थप्नुहोस्/सम्पादन:** नाम ने/EN, जिल्ला, प्रदेश, रङ, सम्पर्क विवरण। नयाँ नगरपालिका बनाउँदा सूचना ढाँचाहरू स्वतः बन्छन्। निष्क्रिय गरेपछि त्यो नगरपालिकाका प्रयोगकर्ता लग इन गर्न सक्दैनन्।
- **नगरपालिका प्रशासक:** प्रशासक खाता बनाउनुहोस् (अस्थायी पासवर्ड एक पटक देखिन्छ), नाम/नगरपालिका सम्पादन, निष्क्रिय/सक्रिय।
- सुपर प्रशासकले नागरिकका आवेदन सीधै हेर्दैनन्; दैनिक सञ्चालन नगरपालिका प्रशासकले गर्छ।

### सुरक्षा र सञ्चालन
- 2FA अनिवार्य; पासवर्ड व्यवस्थापक (password manager) मा राख्नुहोस्; साझा खाता प्रयोग नगर्नुहोस्।
- डेमो खाता/पासवर्ड (`SewaDemo#2026`) उत्पादनमा तुरुन्तै बदल्नुहोस् वा निष्क्रिय गर्नुहोस्।
- नियमित ब्याकअप (RUNBOOK), वडा/स्टाफ समीक्षा र लग निगरानी गर्नुहोस्। आपतकालीन प्रक्रियाका लागि RUNBOOK र SECURITY दस्तावेज हेर्नुहोस्।

---

## English

This guide covers both the municipality administrator (`municipality_admin`) and the super administrator (`super_admin`).

### Municipality admin (`/admin`)

**First-run setup**
1. Sign in with your `admin@...` account, change the password under **Profile → Security**, and enable 2FA.
2. In **Branding & office details**, set the name (ne/en), district, province, primary colour, logo, contact phone/e-mail, address and office hours.
3. In **Wards**, add each ward's number, name and chairperson name, and upload the chairperson's signature (PNG/JPG) — used on certificates.
4. In **Users**, invite staff: full name, e-mail, phone, role (ward clerk / ward officer / municipality admin) and ward. The temporary password is shown once — send it securely and require a change at first sign-in.

**Services and forms**
- **Services → New service:** code (lowercase, e.g. `birth_registration`), name ne/en, descriptions, category, fee, requires-payment, requires-officer-approval, SLA working days (1–90), documents, wards, certificate template and “Verified”.
- **Required documents:** each document needs a unique English `key`, labels ne/en and required/optional. Citizens' uploads use this key.
- **Form builder:** add fields — type (text, textarea, number, date_bs, select, radio, checkbox, phone, citizenship_number, address, file), key, labels ne/en, required, options (for select/radio/checkbox), sensitive (encrypted), and `visible_if` (show only when an earlier field equals a value). Keep fields in logical order.
- **Versioning:** saving changes creates a new service version; existing requests keep the form/fee they were submitted with. Deactivated services disappear from the public catalogue. Prefer deactivating to deleting.
- **Important:** get the fee, documents, form and SLA approved under municipal rules before ticking “Verified”.

**Certificate templates**
- **Certificate templates → New/Edit:** write HTML or insert placeholders with the buttons (e.g. `{{ municipality.name_ne }}`, `{{ applicant_name_ne }}`, `{{ certificate_no }}`, `{{ issued_at_bs }}`, `{{ ward.chairperson_name_ne }}`, `{{ ward.signature_data_uri }}`, `{{ qr_data_uri }}`, `{{ verification_url }}`).
- Use the **live preview** on the right with sample data; switch service/ward to check variants. Generate a test certificate PDF before relying on the template.
- Templates in use cannot be deleted (remove them from services first).

**Other administration**
- **Public holidays:** pick a BS date (YYYY-MM-DD), add names ne/en. Saturdays and these holidays are skipped in SLA calculations.
- **Notification templates:** ne/en message per status; use placeholders `{tracking_code}`, `{service_en}`, `{service_ne}`, `{remarks}`, `{municipality_en}`, `{municipality_ne}`, `{ward}`.
- **Reports:** choose a period (all / fiscal year / AD or BS range) to see total, completed, in progress, rejected, fees, average hours, status/service/ward breakdown and SLA; export CSV/XLSX.
- **Audit log:** filter by action, entity, date and page; export CSV. The log is append-only — nobody can edit or delete rows.
- **Users:** edit accounts, reset temporary passwords, reset 2FA, activate/deactivate. You cannot deactivate yourself. **Anonymizing** a citizen removes personal identifiers and revokes sessions; requests remain for audit/statistics in scrubbed form.

### Super admin (`/super`)
- **Add/edit municipality:** name ne/en, district, province, colour, contact details. Creating a municipality seeds its notification templates. Deactivating it blocks its users from signing in.
- **Municipality admins:** create admin accounts (temporary password shown once), edit name/municipality, deactivate/reactivate.
- Super-admin does not browse citizen requests; day-to-day operations belong to the municipality admin.

### Security and operations
- 2FA is mandatory; use a password manager; do not share accounts.
- Replace or deactivate the demo accounts/passwords (`SewaDemo#2026`) immediately in production.
- Keep backups (see RUNBOOK), review staff/ward assignments and monitor the audit log regularly. Read RUNBOOK and SECURITY for incident procedures.
