# System architecture and implementation contract

This document describes the complete target system. The first delivery implements Phase 1 only; planned entities below are explicitly distinguished from migrated entities. The original brief is preserved in requirements.md.

## Runtime architecture

```mermaid
flowchart TB
    Browser[React + TypeScript / MUI] --> Proxy[Nginx / TLS]
    Proxy --> API[FastAPI / api/v1]
    API --> Policy[Permission + row scope + workflow policy]
    Policy --> Services[Transactional domain services]
    Services --> Repositories[SQLAlchemy repositories]
    Repositories --> DB[(PostgreSQL)]
    Services --> Storage[Private storage adapter]
    Storage --> Local[Local development storage]
    Storage --> S3[S3 / MinIO production]
    Services --> Outbox[(Transactional notification outbox)]
    Outbox --> Worker[Worker / Redis scheduler]
    Worker --> SMTP[SMTP]
```

The browser never calculates authoritative scores or determines authorization. Routers validate input, dependencies resolve identity/permissions, services enforce business invariants, and repositories scope queries. Mutations and their audit entries commit atomically. All timestamps use UTC. Deploy the UI and API on the same origin. Access JWTs live in memory; rotating opaque refresh tokens use HttpOnly, SameSite=Strict cookies. Cookie mutations require an allowlisted Origin. JWTs reference a revocable database session. Argon2 hashes passwords. Authentication failures are generic and throttled; no credentials are logged.

## Full folder plan

`[implemented]` denotes Phase 1. Other modules are planned, not empty routes.

```text
backend/
  app/
    main.py                         [implemented] app assembly / errors / request logging
    core/{config,security,permissions}.py [implemented]
    db/{base,session}.py             [implemented]
    models/{identity,organization,appraisal}.py [implemented]
    schemas/foundation.py           [implemented]
    repositories/foundation.py      [implemented]
    services/{auth,foundation,audit}.py [implemented]
    api/v1/{auth,foundation}.py      [implemented]
    models/{kpa,achievement,evidence,review,notification}.py
    schemas/{kpa,achievement,evidence,review,report}.py
    services/{scoring,submission,evidence,verification,annual,delegation}.py
    api/v1/{kpa,achievement,evidence,verification,review,report,admin}.py
    storage/{base,local,s3}.py
    notifications/{outbox,email,templates}.py
    jobs/{reminders,escalations,exports}.py
    reports/{csv,excel,pdf,evidence_book}.py
  migrations/versions/              [implemented]
  tests/                            [implemented]
frontend/
  src/
    api/client.ts                   [implemented]
    context/AuthContext.tsx         [implemented]
    components/{DataTable,ResourcePage}.tsx [implemented]
    layouts/AppLayout.tsx           [implemented]
    modules/auth/                   [implemented]
    modules/admin/                  [implemented] organizations / employees / cycles
    modules/{dashboard,kpa,achievements,evidence,verification,reviews,appraisal,reports}/
    types/                          [implemented]
    App.tsx                         [implemented]
  tests/                            [implemented]
docs/{architecture,delivery-status,requirements}.md
compose.yaml
README.md
```

## PostgreSQL ERD

Phase 1 migrates organizations, organization_nodes (typed plant/department/section/designation/grade/location masters), employees, employee_assignment_history, users, roles, permissions, user_roles, role_permissions, auth_sessions, refresh_tokens, password_resets, login_attempts, appraisal_cycles, appraisal_periods, audit_logs. Typed organization nodes share one constrained table to avoid six identical CRUD implementations. Parent validation is enforced by the service; all master references are foreign keys.

```mermaid
erDiagram
    organizations ||--o{ organization_nodes : owns
    organization_nodes |o--o{ organization_nodes : parent
    organizations ||--o{ employees : employs
    organization_nodes |o--o{ employees : department
    employees |o--o{ employees : reports_to
    employees ||--o{ employee_assignment_history : history
    employees |o--o| users : account
    organizations ||--o{ users : scopes
    users ||--o{ user_roles : holds
    roles ||--o{ user_roles : assigned
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : defines
    users ||--o{ auth_sessions : starts
    auth_sessions ||--o{ refresh_tokens : rotates
    users ||--o{ password_resets : requests
    organizations ||--o{ appraisal_cycles : configures
    appraisal_cycles ||--|{ appraisal_periods : divides
    users |o--o{ audit_logs : acts
    kpa_categories ||--o{ kpa_master : categorizes
    employees ||--o{ employee_kpas : assigned
    appraisal_cycles ||--o{ employee_kpas : contains
    kpa_master ||--o{ employee_kpas : snapshots
    employee_kpas ||--o{ kpa_monthly_targets : plans
    appraisal_periods ||--o{ kpa_monthly_targets : dates
    employee_kpas ||--o{ monthly_kpa_achievements : achieves
    monthly_submissions ||--o{ monthly_submission_items : snapshots
    monthly_kpa_achievements ||--o{ monthly_submission_items : versions
    monthly_kpa_achievements ||--o{ evidence : supports
    evidence ||--|{ evidence_versions : versions
    evidence_versions ||--o{ evidence_files : stores
    evidence_versions ||--o{ evidence_links : references
    evidence ||--o{ evidence_comments : discusses
    evidence_versions ||--o{ evidence_verifications : verifies
    monthly_submissions ||--o{ monthly_reviews : reviews
    employees ||--o{ annual_appraisals : appraises
    annual_appraisals ||--o{ annual_kpa_results : consolidates
    annual_appraisals ||--o{ appraisal_reviews : approves
    users ||--o{ delegations : delegates
    users ||--o{ notifications : receives
    notification_templates ||--o{ notifications : formats
    organizations ||--o{ system_settings : configures
```

## Relationship and integrity contract

All domain rows use UUID identities; human codes have organization-scoped unique constraints. Masters are deactivated, never physically deleted through normal APIs. Referenced submitted data uses RESTRICT foreign keys. Tracked masters record creation/update actor and timestamp. Optimistic integer versions protect edits. History rows and audit events have no edit/delete API.

| Tables | Keys, relationships and invariants |
|---|---|
| organizations, organization_nodes | unique organization code; unique (organization, kind, code); plant -> department -> section; designation/grade/location are organization roots |
| employees | globally unique ID; unique (organization, employee number) and email; department/section/plant/designation/grade/location FKs; reporting/reviewing/HR employee FKs; no self-report or reporting cycles |
| employee_assignment_history | employee and all assignment FKs; effective-from/to range; one current assignment; transfer reason and author required; old hierarchy preserved |
| users, roles, permissions | unique email, role name, permission code; user employee FK unique; organization FK; scoped user-role grants, default deny |
| auth_sessions, refresh_tokens, password_resets | hashed opaque tokens; expiry, revocation and rotation; session idle and absolute expiry; reset single-use |
| appraisal_cycles, appraisal_periods | organization + name unique; start <= end; status constrained; period (cycle, start) unique; configurable deadlines/grace |
| kpa_categories, kpa_master | organization FK; unique organization + code; typed scoring rule/config JSON validated against a schema; no eval expressions |
| employee_kpas | employee + cycle + KPA unique; snapshot of target, weight, rules, effective range; lock only when total weight = 100 using a locked employee-cycle aggregate |
| kpa_monthly_targets | unique assignment + period; mode (fixed/varying/cumulative/milestone); target and optional monthly weight |
| monthly_kpa_achievements | unique assignment + period; revision counter; typed numeric/milestone/rating value; summary, challenges and corrections |
| monthly_submissions, monthly_submission_items | unique employee + cycle + period; immutable per-revision snapshots reference achievement and exact evidence versions |
| evidence | employee, assignment, cycle, period, achievement FKs; title/type/confidentiality/status; indexed employee + cycle + period and queue status |
| evidence_versions | unique evidence + version; immutable uploader/time/reason; previous versions remain accessible |
| evidence_files, evidence_links | version FK; object key, filename, MIME, bytes, SHA-256; URL allowlist; checksum indexed, duplicate warning policy |
| evidence_comments | evidence/submission FK with exactly-one-parent check; author and optional parent FK; immutable revisions and visibility scope |
| evidence_verifications | exact version FK; reviewer, outcome, time, remarks; no overwrite |
| monthly_reviews | submission revision FK; reviewer, comment, score and workflow state; version check |
| annual_appraisals, annual_kpa_results | unique employee + cycle; unique appraisal + assignment; locked rule version and source submission versions |
| appraisal_reviews | appraisal FK; stage, actor, prior/new rating and mandatory change reason |
| delegations | delegator/delegate FKs; permission/scope; dated non-amplifying grant; no self-delegation |
| notifications, notification_templates | user recipient FK; event/entity reference; delivery/read timestamps; template code/version unique |
| system_settings | unique organization + key; validated typed values; secrets stored in secret manager, never returned |
| audit_logs | actor, employee/entity references, action, before/after, request ID, IP, user agent; append-only runtime grants; partition monthly at scale |

## API module architecture

All routes use `/api/v1`; success envelopes contain `success`, `message`, `data`, and lists include items/total/page/page_size. Errors carry a safe message and request ID. List limits are bounded at 100, ordering fields allowlisted. 401 = unauthenticated, 403 = permission denied, 404 = absent/out-of-scope, 409 = duplicate/stale/invalid transition, 422 = invalid fields.

| Module | Routes / operations |
|---|---|
| auth | login, refresh, logout, logout-all, me, forgot-password, reset-password, change-password |
| organizations | organization list/create/edit; typed node list/create/edit |
| employees | scoped list/detail/create/edit; dated history; provisioning linked account |
| cycles | list/create/edit; generated period list; forward status transitions |
| kpas / employee-kpas | library CRUD; assignment approval and allocation validation; monthly targets |
| achievements / submissions | save draft; revise; submit; return; approve; lock/unlock with reason |
| evidence | paginated repository; metadata; multipart upload; versions; authorized download; comments |
| verification | queue; verify; clarify; reject; immutable decision history |
| reviews / appraisals | monthly review; annual consolidation; staged reviews; final lock |
| reports | scoped datasets and asynchronous CSV/XLSX/PDF/evidence-book jobs |
| administration | users, role/permission matrix, delegation, settings, audit, notifications |

## RBAC architecture

A user-role grant contains an access scope: self, reports, department, organization. Permissions are data, never inferred from role names. The effective scope is computed for the requested permission from the grants that actually provide that permission. Organization boundaries apply to every grant. Phase 1 supports own employee and direct reporting/reviewing relationships; recursive hierarchy and dated delegation are later deliverables. Foundation master administration requires organization scope. Department-scoped employees can view their department but cannot create/move employees. Provisioning cannot grant privileges the actor lacks.

Default roles: Employee, Reporting Officer, Reviewing Officer, HR/KPA Administrator, Department Administrator, System Administrator, Auditor, Read Only. The bootstrap administrator is scoped to the initial organization; creating another organization does not implicitly grant cross-organization access.

## Evidence workflow architecture

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> PendingVerification: submit snapshot
    PendingVerification --> Verified: verify exact version
    PendingVerification --> ClarificationRequested: reason required
    PendingVerification --> Rejected: reason required
    ClarificationRequested --> Resubmitted: reply and new version
    Resubmitted --> PendingVerification
    Verified --> Superseded: controlled revision
```

Upload streams into quarantine with bounded size; validate extension, MIME and signature, sanitize display filename, generate object key, compute SHA-256, scan for malware, then publish metadata transactionally. Failed uploads are cleaned by a reconciliation job. Preview only safe types with sandboxed content; downloads require the same scoped authorization as metadata. Object storage is private; signed URLs expire quickly. Storage exposes put/open/delete-temporary/sign-download, independent of provider. Verification always addresses the submitted version and uses optimistic concurrency. No normal physical delete of submitted evidence.

## Monthly and annual workflow

Monthly: Draft -> Submitted -> UnderReview -> Approved -> Locked; UnderReview -> ClarificationRequested -> Resubmitted -> UnderReview. Submission atomically snapshots all KPA values and evidence versions, verifies active assignment weight=100, evidence completeness, open cycle/period and deadline. Return/unlock requires permission, reason and audit. Future revisions never mutate old snapshots.

Annual: NotStarted -> EmployeeSubmitted -> ReportingOfficerReview -> ReviewingOfficerReview -> HRReview -> Finalized -> Locked. Consolidation uses approved monthly snapshots only. Average, weighted average, year-end, cumulative, milestone and manual methods are typed strategies with versioned configuration. Missing values remain missing, not zero. Numeric zero/negative rules are explicit, including lower-is-better actual=0. Rating bands cannot overlap. Finalization records calculation provenance and exact source version IDs. Closed cycles disallow normal edits; a separate audited correction workflow creates revisions.

## Development sequence and gates

1. Foundation: architecture, migrated PostgreSQL schema, auth/RBAC, organization, employee/history, cycle/periods, working React administration. Test isolation, scope, session lifecycle, validation and stale edits.
2. KPA: library, assignment/approval, weight total, monthly targets. Test transaction/concurrency and date scope.
3. Achievements: typed scoring strategies, drafts, controlled submissions. Test edge values and snapshots.
4. Evidence: private uploads, checksums, versioned repository, preview and comments. Test hostile files and unauthorized downloads.
5. Verification: clarification/revision/resubmit and reviewer decisions. Test the brief's complete end-to-end workflow.
6. Reviews: monthly review, annual strategies/ratings/staged approval and locking. Test provenance and lock enforcement.
7. Analytics: live role dashboards, scoped reports and audited exports/evidence book.
8. Enterprise: outbox/email/scheduled escalation, imports, delegation, configuration and overrides.
9. Production: PostgreSQL integration/concurrency tests, accessibility checks, load tests at 10,000 employees, threat review, container deployment and restore drill.

No module or production-readiness claim is complete before its gate passes. See delivery-status.md for actual verification and remaining work.
