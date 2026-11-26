# Audit, Improvements and Launch Readiness

Review date: 10 November 2026. Scope: the complete existing codebase (FastAPI backend, React frontend, PostgreSQL schema, Docker/nginx deployment files, scripts and documentation), checked against `docs/APP_LOGIC_GUIDE.md`.

## 1. Verdict

**Ready for a controlled pilot. Not yet ready for organisation-wide launch.**

The security model, workflows and data integrity controls are sound and well tested at the API level. The defects found in this review are fixed and covered by tests. Before go-live, the gates in section 8 still need to be completed: a role-by-role browser test with real accounts, an HTTPS deployment rehearsal and SMTP configuration.

## 2. Audit summary

| Area | Finding | Status |
|---|---|---|
| Architecture | Clear split: API routers → services → SQLAlchemy models; versioned Alembic migrations; one React SPA. | Sound |
| Authentication | Argon2 hashing, 15-minute JWTs held only in memory, rotating HttpOnly refresh cookies with replay detection, idle and absolute expiry, origin checks. | Sound |
| Authorization | Every permission is evaluated per scope (`self` / `reports` / `department` / `organization`) on the server; self-approval is blocked; organisation isolation is applied to every query. | Sound |
| Data integrity | Version counters on edits (stale edit → 409), organisation row lock on writes, unique constraints, immutable audit trigger on PostgreSQL. | Sound |
| Workflow | Draft → Submitted → Under Review → Approved/Returned with evidence checks, month-end + 5 day edit window, admin corrections. | Sound |
| Uploads | Extension allow-list, magic-byte signature check, size limit while streaming, SHA-256 integrity check on download, sandboxed preview. | Sound |
| Performance | Monthly listing ran per-row queries and loaded every evidence file's bytes. | **Fixed** |
| Frontend bundle | A single 1.45 MB JavaScript file was loaded before sign-in. | **Fixed** |
| UI consistency | About 50 one-off gradients in six colour families, layered as later `!important` patches. | **Fixed** (design-system layer) |
| Deployment | nginx would reject evidence over 1 MB and block the evidence preview; the login limiter would lock out an office NAT. | **Fixed** |
| Backups | No automation existed. | **Fixed** (scripts plus a verified restore drill) |

## 3. Issues identified and resolved

### Security and access control
1. **Reports switch bypass.** `/api/v1/performance/export/{kind}` ignored the per-user "Reports & Analytics" switch. It is now enforced (test: `test_page_visibility`).
2. **Weak change-password rule.** Change Password allowed only 6–8 characters, weaker than the reset rule. Both now require 12+ characters with mixed case, a number and a symbol.
3. **Placeholder secret could reach production.** The API now refuses to start if `JWT_SECRET` still holds the `.env.example` placeholder.
4. **API docs exposed.** The new `API_DOCS=false` setting hides `/docs`, `/redoc` and `/openapi.json` in production.
5. **Unscoped lookup.** The Department Head dashboard looked up the financial year without an organisation check. It now uses the scoped lookup.
6. **Local credential files could be committed.** `.local-demo-access.json` and `*.log` were added to `.gitignore`.

### Business logic
7. **Annual matrix crash.** Annual totals crashed for Text, Date or Yes/No KPAs; non-numeric values now produce a blank total (test: `test_annual_aggregation`).
8. **Stale test.** A KPA Library test contradicted the current free-text unit behaviour; it was updated.

### Reliability and deployment
9. **Office lockout.** Successful sign-ins counted toward a 100-per-15-minute limit per IP address. Behind nginx (or a corporate NAT), every user shares one IP address, so a busy morning would lock out the whole organisation. Now only failed attempts count, and nginx forwards the real client IP to gunicorn (test: `test_login_throttle`).
10. **Uploads rejected in production.** nginx's default 1 MB body limit would reject evidence files (the policy allows 10 MB). The limit is now 25 MB.
11. **Evidence preview blocked in production.** nginx's Content-Security-Policy blocked the `blob:` URLs the preview uses; `blob:` is now allowed for images and frames only.
12. **PATCH blocked cross-origin.** CORS did not allow PATCH, which the KPA "evidence required" switch uses.
13. **Logout stuck.** Logout left the screen signed in if the session had already expired.
14. **Container gaps.** The backend container had no health check and a fixed worker count. A `HEALTHCHECK` was added, and `WEB_CONCURRENCY` and `FORWARDED_ALLOW_IPS` are now settings.
15. **Static assets.** nginx now compresses and long-caches hashed assets, and keeps `index.html` uncached so releases take effect immediately.

### Performance
16. **Per-row queries in monthly listings.** `monthly_rows`, which feeds every dashboard, report, review queue and export, ran 2+ extra queries per row and loaded the full bytes of every evidence file. Evidence metadata and review scope are now loaded once per request, file bytes are never loaded for listings, and cycle/period/employee/status filters run in SQL.
17. **Bundle size.** Pages are lazy-loaded. The initial download fell from 1,453 KB to 716 KB (gzip 439 → 229 KB), and the charts library (365 KB) loads only on dashboard pages.

### End-to-end process review (second pass)

Every sidebar entry was traced to its page and API, and the whole process was run as one test (`test_end_to_end_flow.py`): role → KPA Library → assign to user → first sign-in → target → actual and evidence → submit → verify → approve → dashboard, reports and exports → remove role. Gaps found and closed:

18. **Default password stayed forever.** Accounts are created with the SAIL Personal Number as the password, and nothing forced a change, so any colleague who knew a number could sign in as that person. Such accounts can now only change their password until they set their own. A migration flagged the 62 existing accounts in the review database that still used the default.
19. **No way to give anyone a review role.** The assign screen offered only custom KPA roles, so Reporting Officer and Department Head could not be granted from the app, and only the administrator could approve. Manage roles now offers both.
20. **No way to remove a role from one user.** The only option was deleting the role for everybody. Manage roles now removes a single role; the KPA assignment ends that day and records are kept.
21. **Financial years could not be created from the app.** The form existed but no page showed it, so targets and KPA Update could never start on a new installation. It is now a tab in System Settings.
22. **Evidence policy had no screen.** File size, allowed types and rating labels are now a tab in System Settings.
23. **A new installation could not add an employee.** The Employee form requires a department and designation, and no screen created them. Organisation Masters is now a tab in System Settings, with a one-click load of the standard department list.
24. **Sidebar repeats removed.** "User Management" and "Role & Access" opened the same page and are now one "Users & Roles" entry. The separate export page is gone; its four buttons moved onto the reports they export. "KPA" was renamed "Annual KPA Matrix", and "KPA Assignment" was renamed "Project Assignment" to match what the page does.
25. **KPA Update.** Each row now says Required or Optional in words. The popup's two evidence buttons became one that shows the file count, and the duplicate Cancel button was removed. The annual matrix's two identical evidence icons became one.
26. **Export buttons on the review queue** called a report endpoint that reviewers without report access cannot use; they now appear on the report only.
27. **Small fixes found in the browser check:** a confirmation on the sign-in page after a password change, the account name no longer wrapping onto five lines in the header, dashboards no longer logging an error before the year list loads, and a flaky frontend test given a realistic time limit.

28. **Formal reviews were unreachable.** The Mid-Year and Annual Review pages worked but had no sidebar entry. They are now under Key Performance Area for every user: the employee writes the self-assessment, and a reviewer finalises it.

### Full workflow rehearsal (third pass)

`scripts/simulate_workflow.py` runs the whole process through the API on an empty rehearsal database and checks 51 results. It builds a Projects Department: a HOD, a Reporting Officer, two engineers, and one Plate Mill employee for isolation checks. It sets 12-month targets, backfills April–October, has employees enter November with evidence, returns and resubmits one record, approves through the Reporting Officer and HOD, then compares the dashboards with values it computes itself. It refuses to run if the database already has employees. Defects it found, all fixed:

29. **Sign-in race and late commits (critical).** In this FastAPI version, the database commit ran *after* the response was sent. In 23 of 40 attempts, a request made straight after sign-in was rejected as "Session expired". The same timing meant any save could show stale data afterwards, or report "saved" for a change that then failed to commit. Every endpoint now commits before responding (0 of 40), and `test_commit_before_response.py` fails if any endpoint loses that setting.
30. **Annual targets blocked mid-year.** KPA plans started on the day a role was assigned, so roles given in November could not have April–October targets. Plans now start at the beginning of the current financial year (`test_process_setup.py`). Create the financial year before assigning roles.
31. **HOD dashboard could not be configured from the screens.** It matched the structure node to the department by internal code, and standard departments have generated codes such as `DEPT_3f9a…`. It now also matches by department name.
32. **HOD dashboard had no employee-level view.** "Focus Areas" grouped by KPA category, which is always "Other" for library KPAs. It is now **Employee-wise Achievement**: every department member, weakest first, coloured by status band, with "n of m KPAs updated".
33. **Employee dashboard layout.** A short KPA table left a large empty gap beside the charts; the two columns now stack independently. Recent activity names the KPA instead of its code.

## 4. UI/UX design system

`frontend/src/design-system.css` is loaded after every other stylesheet and applies one token palette across all windows:

- Light grey canvas (`#f4f6f9`), white surfaces, neutral borders, a single 10 px radius.
- Flat navy navigation, with a quiet highlight for the current page instead of a bright gradient bar.
- One flat primary blue for actions; no lift-on-hover animations.
- Page headers, hero banners, stat tiles, table headers, dialogs and the hierarchy designer all flattened from tinted gradients to the same white or neutral treatment. Colour is now reserved for status meaning.
- Visible keyboard focus everywhere, and motion switched off when the operating system requests reduced motion.
- The MUI theme palette now matches the tokens.

**Removed duplicates and decorative content**

- The top-bar title and subtitle repeated the plant and system name already shown in the sidebar brand, so they were removed. The top bar now shows only the current page.
- The decorative "Built on accountability" sidebar block and the footer slogan were removed.
- Sign out moved into the account menu next to Change password, replacing a separate icon button. The avatar is now part of the account button.
- The quick-link panels on the Admin dashboard (9 links), the Department Head dashboard and the Individual dashboard copied the sidebar, so they were removed.
- The Department Head "Employee-wise KPA Status" panel repeated the submitted/pending counts already shown in the summary tiles and alerts, so it was removed.

**Sign-in page**: rebuilt for the Rourkela Steel Plant appraisal team. A navy story panel shows the plant brand, a short purpose statement, the three appraisal stages (Targets → Achievement → Review) and an original line drawing of a blast furnace, stoves, stacks and a conveyor, with one molten-orange accent. The white sign-in card says "Personal ID, email or username", focuses that field on load and adds a help line for access problems. Checked at desktop and phone width (no sideways scroll) and with validation errors showing.

Existing text colours were kept, so contrast is unchanged. The login page was checked in the browser. Signed-in screens were reviewed in code only (see section 8).

## 5. Testing results

| Suite | Result |
|---|---|
| Browser check on a throwaway database | Admin: sidebar entries, System Settings tabs, plant creation, standard departments (112 loaded), Manage roles add and remove. Employee: forced password change, other pages blocked until changed, KPA Update with Required/Optional labels, Save refused without evidence, Save as Draft. Not driven in the browser: file upload (covered by the API test), reviewer approval screens, Department Head dashboard. |
| Fresh install | Migrations ran from an empty PostgreSQL database to head, and the seed created the first administrator. |
| Workflow rehearsal (`scripts/simulate_workflow.py`, PostgreSQL) | **51 of 51 checks**: masters, published structure, role-based KPA plans, 12-month targets, history, employee entry with required evidence, return and resubmit, Reporting Officer and HOD approvals, access isolation (own records, direct reports, own department, colleague evidence), admin overall achievement and status bands, HOD headcount, evidence, trend and employee-wise values, annual Sum/Average totals, and all report exports. |
| Dashboards in Chrome (rehearsal data) | Employee, HOD and Admin dashboards viewed in Google Chrome after all fixes, figures compared with the data. The visual check led to five more fixes: the HOD "Top KPAs" panel now spans the full width, the month selector no longer cuts off "November 2026", the Admin submission trend has a legend, the Admin tile counts "Departments with staff" (2) instead of every department in the master list (112), and recent activity shows plain words ("Evidence Verified") instead of codes. |
| Backend (pytest, isolated SQLite) | **85 passed** |
| Backend (pytest, dedicated PostgreSQL 18 `kpa_test_suite`) | **85 passed**. This first PostgreSQL run exposed three test-only defects, all fixed: a test held an open transaction that blocked the API's organisation row lock (deadlock); the test schema lacked the migration-defined `delete_custom_role` function (the fixture now installs it from the migration); and a timestamp assertion discarded PostgreSQL's `+05:30` offset instead of converting it. No application defects were found. |
| Frontend (vitest) | 12 passed |
| TypeScript (`tsc --noEmit`) | Clean |
| Production build (`vite build`) | Succeeds; entry chunk 716 KB |
| Live API smoke test | `/health/ready` 200 in 43 ms; dashboard, audit and export without a token → 401; forged token → 401; login from an untrusted origin → 403 |
| Backup and restore drill | Backup of the review DB (0.5 MB), checksum verified, restored into an empty DB: employees 75/75, monthly records 2/2, evidence 2/2, audit 2,086/2,086 |

## 6. Production deployment instructions

1. **Secrets.** Generate `JWT_SECRET` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) and the database passwords, and keep them in a secret manager. Never commit `.env`.
2. **Environment.** Set `COOKIE_SECURE=true`, `API_DOCS=false`, `CORS_ORIGINS=["https://<your-host>"]`, `FRONTEND_URL=https://<your-host>`, the SMTP settings and `ADMIN_LOGIN_EMAIL` (or leave it empty to disable the `Admin` alias).
3. **Database.** Use PostgreSQL 16 or newer on a private network. Create a migration-owner role and a separate non-owner runtime role (README, "Production deployment gate").
4. **Migrate once as a release step:** `python -m alembic upgrade head` with owner credentials.
5. **First administrator:** set `SEED_ADMIN_EMAIL` and `SEED_ADMIN_PASSWORD` in the shell, run `python -m app.seed`, then clear the variables.
6. **Run:** `docker compose build && docker compose up -d backend frontend`. Put a TLS-terminating ingress in front of the nginx container. If that ingress is another proxy, enable `ngx_http_realip_module` for its address so login throttling sees real client IPs.
7. **Verify:** `/health/ready` returns 200, sign in, the session refresh survives a page reload, and an evidence upload and preview work over HTTPS.
8. **Backups:** schedule `scripts/backup_db.ps1` daily, copy the archives off the server, and rehearse `scripts/restore_db.ps1` every quarter.
9. **Rollback:** keep the previous image tags. Take a backup before every migration. If needed, redeploy the previous images. Run `alembic downgrade` only when the migration's downgrade has been reviewed; otherwise restore the pre-release backup.

## 7. Remaining limitations

- **Notifications** are in-app only (the header badge plus the dashboard action lists). There is no email notification for submissions or returns, and SMTP is used only for password reset.
- **Login limiter** is database-backed; it can race under heavy concurrent attacks. Put a gateway rate limiter in front for internet-facing deployments.
- **Evidence in the database** keeps backups atomic, but it grows the database. Watch its size; the table can move to object storage later if volumes grow large.
- **Legacy CSS.** `styles.css` is about 2,400 lines of layered overrides. The design-system layer normalises the visual result, but the old rules should be removed screen by screen over time.
- **Status labels** on dashboards ("Delayed", "Not Started") differ from the guide ("Behind", "Pending"); choose one wording.

## 8. Launch gates still open

| Gate | Why it is open |
|---|---|
| Role-by-role browser test | Administrator and Employee screens were checked on a throwaway database. Still to walk through with real accounts: Reporting Officer approval, Department Head dashboard, evidence upload and preview, and the Organisation Structure designer. |
| HTTPS deployment rehearsal | Docker was not available here; the container build and nginx configuration need a real run behind TLS. |
| SMTP configuration | Password reset returns 503 until SMTP is configured. |
| User acceptance | Department users should confirm KPA definitions, targets and weightages before the first live month. |
