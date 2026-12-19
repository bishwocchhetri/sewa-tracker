# स्टाफ प्रयोगकर्ता निर्देशिका / Staff User Guide

## नेपालीमा

### भूमिका
- **वडा सहायक (ward_clerk):** आफ्नो वडाका नयाँ आवेदन समीक्षा सुरु गर्ने, कैफियत माग्ने, वडा अधिकृतकहाँ अगाडि बढाउने।
- **वडा अधिकृत (ward_officer):** अगाडि बढाइएका आवेदन स्वीकृत/अस्वीकृत गर्ने, प्रमाणपत्र रद्द गर्ने।
- **नगरपालिका प्रशासक (municipality_admin):** पूरै नगरपालिकाको ड्यासबोर्ड हेर्ने र प्रशासन पृष्ठबाट सेवा, कर्मचारी, प्रतिवेदन व्यवस्थापन गर्ने।

### लग इन र २FA
1. **लग इन** पृष्ठमा स्टाफ इमेल र पासवर्ड हाल्नुहोस्। पहिलो पटक प्रशासकले दिएको अस्थायी पासवर्ड बदल्नुहोस्।
2. उत्पादनमा 2FA अनिवार्य छ: **प्रोफाइल → सुरक्षा → 2FA खोल्नुहोस्**, QR स्क्यान गरी कोड पुष्टि गर्नुहोस्। लग इन गर्दा ६ अंकको कोड आवश्यक हुन्छ।

### ड्यासबोर्ड र आवेदन सूची
- **ड्यासबोर्ड** मा आफ्नो वडाका नयाँ, समीक्षामा, अधिकृतकहाँ, जारी गर्न तयार र म्याद नाघेका आवेदनको गणना र चार्ट हुन्छन्।
- **आवेदन सूची** मा स्थिति/सेवा/म्याद/खोज अनुसार फिल्टर गर्नुहोस्। `/` थिच्दा खोज बक्समा पुगिन्छ। आफ्नो मनपर्ने फिल्टर **सुरक्षित दृश्य** को रूपमा राख्न सक्नुहुन्छ।
- बहु-चयन गरी **समीक्षा सुरु** वा **अधिकृतकहाँ पठाउनुहोस्** (बल्क कार्य) गर्न सकिन्छ। **CSV निर्यात** ले हालको फिल्टर अनुसारको सूची डाउनलोड गर्छ (संवेदनशील मान मास्क गरिएको हुन्छ)।

### आवेदन समीक्षा (विस्तृत पृष्ठ)
1. सूचीबाट आवेदन खोल्नुहोस्। माथि ट्र्याकिङ कोड, सेवा, वडा, म्याद (बाँकी/ढिलो) र स्थिति देखिन्छ।
2. आवश्यक परे **आफ्नो जिम्मा लिनुहोस्** थिच्नुहोस्; अन्यथा अर्को कर्मचारीले लिन सक्छ। जिम्मा लिएपछि मात्र स्थिति परिवर्तन गर्नुहोस्।
3. **आवेदक विवरण** मा फोन नम्बर र नागरिकता नम्बर मास्क हुन्छ। जाँच्नै परे **संवेदनशील मान देखाउनुहोस्** थिच्नुहोस् — यो कार्य लेखापरीक्षण लगमा लेखिन्छ, त्यसैले आवश्यक भएमा मात्र प्रयोग गर्नुहोस्।
4. **आवेदन फाराम** मा नागरिकले भरेको विवरण, **कागजात** मा अपलोड भएका फाइल र तिनको स्क्यान स्थिति देखिन्छ। फाइल खोलेर जाँच्नुहोस् र आवश्यक भए **जाँचिएको** वा **अस्वीकृत** (कारणसहित) चिन्ह लगाउनुहोस्।
5. **कार्य** प्यानलमा भूमिका र स्थिति अनुसार उपलब्ध बटनहरू देखिन्छन् (जस्तै “समीक्षा सुरु गर्नुहोस्”, “वडा अधिकृतकहाँ पठाउनुहोस्”, “कैफियत माग्नुहोस्”, “स्वीकृत गर्नुहोस्”, “अस्वीकृत गर्नुहोस्”)। * भएको कार्यमा कैफियत अनिवार्य छ; कैफियत नागरिकलाई सूचनामा देखिन्छ।
6. **आन्तरिक नोट** स्टाफलाई मात्र देखिन्छ; नागरिकलाई जानकारी दिन कैफियत वा स्थिति प्रयोग गर्नुहोस्।
7. **शुल्क भुक्तानी:** काउन्टरमा नगद बुझेपछि मात्र **काउन्टर भुक्तानी पुष्टि** थिच्नुहोस्। अनलाइन भुक्तानी स्वतः पुष्टि हुन्छ। शंकास्पद भए प्रमाण जाँच्नुहोस्।
8. **प्रमाणपत्र:** तयार भएपछि डाउनलोड गर्न वा रद्द गर्न (कारणसहित) सकिन्छ। रद्द गरेपछि सार्वजनिक जाँचमा तुरुन्तै “रद्द” देखिन्छ।
9. **इतिहास** मा कसले कहिले के गर्‍यो भन्ने समयरेखा र कैफियत देखिन्छ। **प्रिन्ट** ले आवेदन पर्ची प्रिन्ट गर्छ।

### महत्त्वपूर्ण कुरा
- अर्को वडा वा अर्को नगरपालिकाको आवेदन तपाईंलाई देखिँदैन; लिंक साझा गरेर पनि खुल्दैन।
- दुई जनाले एउटै आवेदन एकैसाथ परिवर्तन गर्दा “पहिले नै परिवर्तन भइसक्यो” सन्देश आउन सक्छ — पृष्ठ रिफ्रेस गरी पुनः प्रयास गर्नुहोस्।
- आफ्नो खाता/पासवर्ड साझा नगर्नुहोस्; कार्यालय छोड्दा लग आउट गर्नुहोस्। 2FA र प्रशासनको पासवर्ड रिसेट सुविधा प्रयोग गर्नुहोस्।
- सहायता: नगरपालिका प्रशासक वा प्रणाली सञ्चालक; आपतकालीन प्रक्रियाका लागि RUNBOOK हेर्नुहोस्।

---

## English

### Roles
- **Ward clerk (ward_clerk):** start review on new applications in their ward, request corrections, forward to the ward officer.
- **Ward officer (ward_officer):** approve/reject forwarded applications, revoke certificates.
- **Municipality admin (municipality_admin):** view the whole municipality dashboard and manage services, staff, content and reports in the admin workspace.

### Sign-in and 2FA
1. Sign in with your staff e-mail and password; change the temporary password issued by the administrator on first use.
2. In production 2FA is mandatory: **Profile → Security → Enable 2FA**, scan the QR and confirm a code. A 6-digit code is required at each sign-in.

### Dashboard and queue
- **Dashboard** shows counts and charts for your ward: new, under review, at officer, ready for collection and overdue requests.
- **Queue** filters by status, service, due status and search. Press `/` to jump to search. Save favourite filters as **saved views**.
- Use checkboxes for **bulk** “Start review” or “Forward to officer”. **Export CSV** downloads the current filtered list (sensitive values masked).

### Reviewing a request (detail page)
1. Open a request from the queue. The header shows tracking code, service, ward, due date (time left/overdue) and status.
2. Press **Claim** to assign the request to yourself; otherwise another staff member may claim it. Change status only after claiming.
3. Phone and citizenship values are masked in **Applicant details**. Press **Reveal sensitive values** only when necessary — every reveal is written to the audit log.
4. **Application form** shows what the citizen entered; **Documents** lists uploads with scan status. Open files to check them and mark **Verified** or **Rejected** (with a reason).
5. The **Actions** panel lists transitions allowed for your role and the current status (for example “Start review”, “Forward to officer”, “Request correction”, “Approve”, “Reject”). A remark is required where marked *; remarks are shown to the citizen in notifications.
6. **Internal notes** are staff-only; use remarks or status changes to communicate with citizens.
7. **Payment:** press **Confirm counter payment** only after cash is received. Online payments confirm automatically. Check evidence if anything looks wrong.
8. **Certificate:** download it when ready, or revoke it with a reason. Revocation immediately makes public verification show “revoked”.
9. **History** shows who did what and when, with remarks. **Print** prints the application slip.

### Important notes
- Requests from other wards or municipalities are not visible to you, even through shared links.
- If two staff edit the same request, you may see a “changed by someone else” conflict — refresh and retry.
- Never share your account or password; sign out when leaving a shared computer. Use admin password/2FA resets when needed.
- Support: your municipality administrator or system operator; see the RUNBOOK for incident procedures.
