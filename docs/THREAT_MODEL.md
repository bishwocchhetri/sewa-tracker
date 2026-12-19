# Threat Model

Scope: Sewa Tracker web platform (FastAPI API, SPA/PWA, PostgreSQL, Redis, ClamAV,
file storage, nginx, ARQ worker, payment gateway integration) operated by or for a
Nepali municipality. This is a lightweight, engineering-focused threat model to be
reviewed with the municipality's IT/security owner before go-live.

## 1. Assets

| Asset | Why it matters | Classification |
| --- | --- | --- |
| Citizen identity data (name, phone, citizenship number, address, form answers) | Privacy, legal identity documents, potential fraud | Confidential / personal |
| Uploaded documents (citizenship, birth slips, marriage certificates, etc.) | Identity theft, extortion, tampering | Confidential |
| Certificates and verification codes | Forgery could grant benefits or false credentials | Integrity-critical |
| Audit logs | Accountability, investigation, legal evidence | Integrity-critical |
| Staff/admin accounts and 2FA secrets | Takeover enables mass data access or fraud | Secret |
| Service configurations, fees, workflows, certificate templates | Manipulation changes what citizens are told/charged | Integrity-critical |
| Payment records and gateway credentials | Financial fraud, reconciliation errors | Confidential / financial |
| Encryption keys, JWT secret, DB/SMTP credentials | Compromise unlocks data and sessions | Secret |
| Availability of portal | Service disruption, citizen trust, office workload | Important |

## 2. Actors and trust levels

- **Anonymous internet user:** can view public services, track by code, verify
  certificates. Untrusted.
- **Citizen:** owns their account and requests. Untrusted input; may attempt IDOR,
  parameter tampering, upload malware, abuse rate limits.
- **Ward clerk / ward officer (staff):** trusted for their ward, but least-privilege
  boundaries must hold; may attempt to access other wards/municipalities or reveal
  data without cause (audited).
- **Municipality admin:** trusted for one municipality (configuration, staff,
  reports, audit logs). Could attempt cross-tenant access or abuse exports.
- **Super admin:** manages tenants and municipality admin accounts. High privilege;
  no routine access to citizen request data through the API.
- **Payment gateway:** external, semi-trusted; callbacks can be forged or replayed.
- **Hosting/operators:** access to containers, DB, backups and secrets. Must be
  vetted; supply-chain and insider risks remain.
- **Attackers:** external criminals, curious users, insiders, automated bots.

## 3. Trust boundaries and data flow

```
Internet ──HTTPS──▶ nginx ──HTTP(internal)──▶ API ──▶ PostgreSQL
                                              │  ├──▶ Redis (cache/limits/queue)
                                              │  ├──▶ ClamAV (scan)
                                              │  ├──▶ file storage volume
                                              │  ├──▶ SMTP relay
                                              │  └──▶ eSewa/Khalti
                                              ▼
                                    WeasyPrint PDF + QR → file storage
Worker ──▶ PostgreSQL / Redis / SMTP
Operators ──SSH/Docker──▶ host, .env.prod, backups, volumes
```

Boundaries: browser↔nginx (untrusted network), nginx↔API (private network; API
still authenticates/authorizes every call), API↔DB/Redis/ClamAV/storage (private;
credentials via environment), API↔payment gateway (untrusted callbacks verified
server-side), operators↔host (privileged access, secrets, backups), backups↔
off-host storage (must be encrypted and access-controlled).

## 4. STRIDE analysis

### Spoofing
- **Threat:** credential stuffing, brute force, session hijacking, forged payment
  callbacks, fake staff accounts, phishing.
- **Controls:** argon2id, lockout after 5 failures/15 min, per-IP/account rate
  limits, CSRF double-submit, HttpOnly+Secure+SameSite=Strict refresh cookie, short
  JWT lifetime, refresh rotation with reuse detection, TOTP 2FA mandatory for staff
  in production, payment callback signature/lookup verification, idempotency,
  audit of logins and failures, no account enumeration on password reset.
- **Residual:** no CAPTCHA configured by default (optional hook); phishing of
  staff credentials depends on training/2FA; login endpoint itself is not
  CSRF-protected (login CSRF could log a victim into an attacker-controlled
  citizen account — low impact, no sensitive data attached; revisit if needed).

### Tampering
- **Threat:** citizens altering their own or others' requests/status/docs; staff
  editing records outside authority; SQL injection; XSS; template injection;
  audit tampering; file tampering.
- **Controls:** SQLAlchemy parameterized queries, Pydantic validation on every
  input, server-side authorization with tenant/ward scoping, workflow state machine
  rejecting illegal transitions (409/422), optimistic conflict checks and row
  locks, idempotency keys, encryption + HMAC on sensitive values, output escaping
  and CSP, append-only audit triggers (UPDATE/DELETE blocked in SQLite and
  PostgreSQL), file magic-byte checks and randomized stored names, certificates
  generated server-side with verification codes.
- **Residual:** municipality admins control certificate templates (by design);
  changes are audited but not dual-approved. Admin accounts with weak passwords/2FA
  remain a risk; enforce 2FA and review audit logs.

### Repudiation
- **Threat:** staff/citizens denying an action (approval, payment confirmation,
  sensitive reveal, certificate issuance/revocation).
- **Controls:** append-only audit log with actor, IP, user agent, timestamp and
  details; status history with remarks; internal notes; sensitive reveals audited;
  payment records with gateway references; evidence preserved for the request
  lifecycle.
- **Residual:** shared staff accounts destroy attribution — mandate individual
  accounts and no sharing; log retention must meet legal requirements.

### Information disclosure
- **Threat:** IDOR/cross-ward/cross-municipality access, public tracking exposing
  personal data, sensitive reveal by unauthorized staff, secret leakage in logs or
  repo, backup theft, XSS, side channels via error messages.
- **Controls:** object-level authorization and tests, public tracking returns only
  status/service/ward/timeline, masked sensitive values by default with audited
  reveal, encrypted sensitive fields at rest, decrypted phone only for the owning
  profile/serializers, log hygiene, git-ignored secrets and ZIP exclusions, HTTPS,
  security headers, error envelope without stack traces, role-scoped exports.
- **Residual:** exports (CSV/XLSX) and backups are plaintext by design once
  downloaded; operators must protect them and use disk encryption. Admin/DB access
  by operators is privileged and not application-audited.

### Denial of service
- **Threat:** credential stuffing/registration floods, tracking/verify scraping,
  large uploads, PDF generation abuse (large templates/many requests), ClamAV/Redis
  outage, disk exhaustion with uploads/backups, worker backlog.
- **Controls:** API rate limits per IP/account/endpoint and nginx edge limits,
  upload size/count limits and image bomb protection, request timeouts, ClamAV
  fail-closed, Redis-backed limits, pagination, nginx body/timeout limits, health
  checks and runbook.
- **Residual:** a determined botnet with many IPs can still load the system; add
  WAF/CDN or upstream rate limiting at the hosting provider for public deployments.
  Single-host compose is a single point of failure unless paired with restarts and
  backups; load testing at scale (>10 concurrent users) was not performed.

### Elevation of privilege
- **Threat:** citizen registering as staff/admin, staff calling admin endpoints,
  admin acting across municipalities, super-admin abusing access, privilege
  escalation via mass assignment or parameter tampering.
- **Controls:** role fixed at registration; explicit dependency checks per router,
  service-layer tenant/ward filters, tested IDOR/role matrix, separate workspaces
  by role, no citizen request browsing for super-admin, 2FA for staff, admin
  resets/deactivation audited, JWT role claims re-validated against the DB user
  (inactive/anonymized users rejected).
- **Residual:** compromise of a super-admin or DB/host yields broad power; key
  management, least-privilege operator access and incident response are essential.

## 5. Key abuse cases and controls

| Abuse case | Control | Test/evidence |
| --- | --- | --- |
| Citizen opens another citizen's request (`/requests/{id}`) | owner check + 403/404 | `test_authorization.py` |
| Clerk views/transitions a request in another ward | ward filter + assignment checks | `test_authorization.py`, `test_workflow.py` |
| Admin accesses another municipality's data | tenant filter from JWT user | `test_authorization.py`, `test_admin.py` |
| Citizen tries to register as staff or patch role | schema rejects role/forbidden fields | `test_auth.py` |
| Replay old refresh token | reuse detection revokes family | `test_auth.py` |
| Staff exports all sensitive data via queue CSV | role/ward scoping, masked by default | tests + service code |
| EICAR/upload malware | ClamAV/EICAR scanner blocks, `scan_status` infected | `test_uploads.py` |
| Oversized/wrong-type file | size/type validation | `test_uploads.py` |
| XSS in form fields/notes/names | `esc()` on render + CSP | code review + i18n/browser check |
| Forged duplicate payment callback | signature/lookup verification + idempotency | `test_payments_certificates.py` |
| Audit log UPDATE/DELETE | DB trigger blocks; ORM guard | `test_admin.py` / migration |
| Double submission / duplicate payment | idempotency keys + replay header | workflow/payment tests |
| Public tracking leaks identity | response limited to non-personal fields | `test_tracking_and_sla.py` |

## 6. Residual risks and remediation roadmap

1. **Outdated pinned dependencies (highest priority):** `pip-audit` reports 164
   advisories across pillow, pypdf, pyjwt, cryptography, python-multipart,
   starlette and weasyprint. Upgrade FastAPI/Starlette together with the other
   libraries, re-run all tests/E2E, and repeat before go-live. See SECURITY.md §5.
2. **Production infrastructure unverified on the build host:** Docker, PostgreSQL,
   Redis, ClamAV, nginx, backups/restore and payment gateways must be exercised in
   staging, including nginx config validation and real gateway test payments.
3. **No WAF/CDN/DDoS protection by default:** add upstream protections for public
   internet exposure; tune rate limits with real traffic.
4. **No SMS channel / no CAPTCHA by default:** add provider integration if required
   for citizen communication and bot mitigation.
5. **Operator/DB insider access:** use disk encryption, restricted SSH, secret
   vault, break-glass procedure, audit operator commands, and least-privilege DB
   roles for backups/monitoring.
6. **Accessibility/assistive-tech audit pending:** security-adjacent usability
   risk (phishing detection, error recovery); commission an accessibility review.
7. **No formal penetration test:** commission an independent application/network
   penetration test and vulnerability disclosure channel before processing
   sensitive citizen data at scale.
8. **Backup confidentiality:** dumps contain personal data (encrypted sensitive
   columns plus non-encrypted names/forms). Encrypt copies off-host; restrict
   restore access; test restore.
