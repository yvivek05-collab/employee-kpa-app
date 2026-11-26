# KPA Evidence Management System

A React/TypeScript and FastAPI/PostgreSQL application for traceable employee performance reviews. This delivery is the first development increment requested by the brief: architecture plus authentication, scoped RBAC, organization, employees and appraisal cycles. It is not the complete enterprise application and is not yet approved for production use.

- [System architecture, full folder plan, ERD, relationships and workflows](docs/architecture.md)
- [Delivery status and remaining gates](docs/delivery-status.md)
- [Original requirements](docs/requirements.md)

## What works now

Sign in with email or an unambiguous employee number; rotating refresh cookies; logout and logout-all; password change/reset; role permissions with self/report/department/organization scope; organization masters; employee creation/editing and dated assignment history; account provisioning; cycle creation and forward state transitions; monthly/quarterly period generation; pagination/search/sort; read-only audit log; PostgreSQL migrations and immutable audit trigger.

The UI has no mock performance numbers or placeholder evidence pages. Next development phase is KPA library, employee KPA assignments, weightage validation and monthly targets.

## Local review instance created in this workspace

Open http://127.0.0.1:5173 while the local servers are running. The generated administrator credentials are in `.local-access.txt`, which is ignored by Git. No production password is in source code. The API listens on port **8017** because port 8000 was unavailable on this machine. API docs: http://127.0.0.1:8017/docs.

The local review database is a disposable PostgreSQL cluster under `.postgres-test`, listening only on 127.0.0.1:55432. It uses local trust authentication, with a separate restricted `kpa_app` application role. Do not expose or deploy this cluster. Browser test records use the E2E prefix and can remain as review examples.

To restart this particular local instance in separate PowerShell windows from the project root:

```powershell
& 'C:\Program Files\PostgreSQL\18\bin\postgres.exe' -D '.postgres-test' -p 55432 -h 127.0.0.1
```

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8017
```

```powershell
$env:API_PROXY_URL='http://127.0.0.1:8017'
Set-Location frontend
npm run dev
```

Stop servers with Ctrl+C. Stop this isolated database gracefully with `pg_ctl -D .postgres-test stop -m fast` using the PostgreSQL bin path. Never delete a running database directory.

## Fresh installation prerequisites

Python 3.12+, Node.js 22.12+ (Node 24 tested), PostgreSQL 16+ (18 tested), Git optional. Docker Desktop with Compose is an alternative. Open a terminal in the project folder; commands below use PowerShell. Python may be named `py -3.12`, `python`, or an absolute Python path on your machine.

### 1. Install backend dependencies

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.lock.txt
Copy-Item backend/.env.example backend/.env
```

The lock file records the tested versions. `requirements.txt` contains allowed dependency ranges. Do not overwrite an existing `.env` with secrets you want to preserve.

### 2. Create a PostgreSQL database

Using pgAdmin or psql as your database administrator, create a database called `kpa` and a migration owner. Use your own passwords. For an isolated development database, its owner can run migrations and the application. Production must use a separate runtime role, described below.

Edit `backend/.env`: set `DATABASE_URL` to `postgresql+psycopg://USER:PASSWORD@localhost:5432/kpa`. URL-encode special characters in the password. Set a random JWT secret of at least 32 characters; generate one with:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set `COOKIE_SECURE=false` only for localhost HTTP. The default production setting is true. `CORS_ORIGINS` is a JSON array of exact trusted browser origins. Vite proxies `/api` to the backend; frontend and API are served from one browser origin. Never put JWT or SMTP secrets in frontend environment variables.

### 3. Apply database migrations and seed

```powershell
Set-Location backend
..\.venv\Scripts\python.exe -m alembic upgrade head
$env:SEED_ADMIN_EMAIL='your-admin@example.org'
$env:SEED_ADMIN_PASSWORD='YOUR_OWN_STRONG_PASSWORD'
..\.venv\Scripts\python.exe -m app.seed
Remove-Item Env:SEED_ADMIN_PASSWORD
..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Passwords require 12+ characters including uppercase, lowercase, number and symbol. Seeding is idempotent and does not reset existing credentials. It creates a demo organization, eight roles, foundation permissions and an organization-scoped administrator. Seed data does not invent employees or performance results. API documentation is at `/docs`. Readiness is `/health/ready`; liveness is `/health/live`.

### 4. Start frontend

In another terminal, from the project root:

```powershell
Set-Location frontend
npm ci --cache ../.npm-cache
npm run dev
```

Open http://127.0.0.1:5173. If using another API port, set `API_PROXY_URL` before starting Vite. First configure organization masters (plant, department, section, designation, grade, location), create employees, provision accounts and create an appraisal cycle. Departments require a plant; sections require a department. Set matching plant/department/section fields when assigning employees.

## Business rules in this increment

- Each permission is evaluated with the scope of the role that grants it; a broad read grant never expands an unrelated write grant.
- Employees can view their own record; officer scope covers direct reporting/reviewing relationships; organization boundaries always apply.
- Master creation/editing and account provisioning require organization scope. Role names alone confer no authority.
- Employee transfers require a reason and effective date later than the current assignment start. Future-dated transfers are intentionally rejected pending scheduled-transfer support. Earlier assignment snapshots are preserved. No normal delete API exists.
- Edits include a version counter; stale edits receive 409. Organization locks serialize concurrent reporting changes.
- Cycles begin as Draft. Only Draft â†’ Open â†’ Closed â†’ Archived is allowed. Dates/frequency/deadlines become immutable after opening.
- Monthly periods use calendar month boundaries, clipping the first/last period to cycle dates. Quarterly periods span three calendar months. Submission is due on the configured day of the following month, plus grace. Verification/lock offsets are currently 7/14 days after grace and will become configurable in the workflow phase.
- Password reset email requires SMTP STARTTLS. Without SMTP, the API reports reset delivery unavailable; it never returns a reset token in the response.
- Password changes and resets revoke all sessions. Rotating refresh token replay revokes its session. Access tokens stay in browser memory, refresh cookies are HttpOnly/SameSite=Strict, and cookie operations require an allowlisted Origin.

## Tests and migration checks

Before a release, also run the full process rehearsal against an **empty** rehearsal database (it refuses to run if employees exist). It builds a small department and runs a financial year end to end, checking 51 results:

```powershell
$env:SIM_ADMIN_EMAIL='rehearsal-admin@example.org'; $env:SIM_ADMIN_PASSWORD='<that admin password>'
.\.venv\Scripts\python.exe scripts\simulate_workflow.py --base-url http://127.0.0.1:8021 --origin http://localhost:5176
```


From backend:

```powershell
..\.venv\Scripts\python.exe -m pytest -q
..\.venv\Scripts\python.exe -m alembic check
```

Default tests create isolated in-memory SQLite databases with foreign keys enabled. For PostgreSQL, create a dedicated **kpa_test_suite** database and set:

```powershell
$env:KPA_TEST_DATABASE_URL='postgresql+psycopg://TEST_OWNER:PASSWORD@localhost:5432/kpa_test_suite'
..\.venv\Scripts\python.exe -m pytest -q
```

Tests drop/recreate tables in that dedicated database. Never point them at real data. The fixture refuses other database names. Alembic check uses the normal configured database; use migration-owner credentials, not restricted runtime credentials, to upgrade/downgrade. To roll back a disposable test database: `python -m alembic downgrade base`, followed by `upgrade head`.

From frontend:

```powershell
npm test
npm run build
$env:E2E_EMAIL='your-test-admin@example.org'
$env:E2E_PASSWORD='YOUR_TEST_PASSWORD'
npm run test:e2e
```

The browser test uses installed Chrome, expects frontend/API running, and creates test employee/cycle records. Set `E2E_URL` for another frontend URL. It verifies login â†’ create employee â†’ view history â†’ create cycle â†’ view periods â†’ logout, and captures desktop/tablet screenshots. The complete evidence/clarification/annual workflow test belongs to later phases and is not claimed complete.

## Docker development

Copy `.env.example` to `.env` at the root; set your JWT secret and `POSTGRES_PASSWORD` (use a URL-safe random password). Set `FRONTEND_URL=http://localhost:8080` and include that origin in `CORS_ORIGINS`.

```powershell
docker compose up -d database
docker compose build
docker compose run --rm backend python -m alembic upgrade head
# Set seed credentials in your shell, then pass them without saving in source:
docker compose run --rm -e SEED_ADMIN_EMAIL -e SEED_ADMIN_PASSWORD backend python -m app.seed
docker compose up -d backend frontend
```

Open http://localhost:8080. Compose is a development topology; its database owner account is not a production runtime account. Docker was not available in the implementation environment, so container builds still need verification.

## Production deployment gate

Complete remaining modules and the security/performance gates in delivery-status.md before production. Use a TLS ingress in front of Nginx, explicit trusted origins, secure cookies, a secret manager and a private database network. Do not expose database or API ports publicly. Run migrations once as a release job with owner credentials; run Gunicorn workers with a separate non-owner runtime role. Grant runtime only CONNECT, schema USAGE, SELECT/INSERT/UPDATE on required domain tables, DELETE only on safe draft period rows and authentication-attempt cleanup, SELECT/INSERT on audit_logs, and no DDL/TRUNCATE privileges. The migration also installs a PostgreSQL trigger rejecting audit UPDATE/DELETE. Restrict role/permission master mutation to the migration/administration path. Keep infrastructure access audited.

Configure SMTP, enforce HTTPS, and add a distributed gateway rate limiter before scaling workers. The current database-backed login limiter is suitable for functional validation but has a concurrent-check race and needs an atomic limiter for adversarial production traffic. Configure trusted proxies explicitly before deriving client IP from forwarded headers. Enable structured-log collection and alerts; never log payloads, passwords or tokens. The supplied Nginx configuration adds CSP and safe headers. Pin container images by digest during release qualification.

## Backup and restore

Evidence files are stored inside PostgreSQL (`performance_evidence`), so one database backup covers all records and documents.

- `scripts/backup_db.ps1` writes a compressed `pg_dump -Fc` archive with a SHA-256 checksum, verifies that the archive is readable, and removes dumps older than `-KeepDays` (default 30). Schedule it daily with Windows Task Scheduler. Supply the password through `PGPASSWORD` or a pgpass file, never on the command line.
- `scripts/restore_db.ps1` checks the checksum and refuses to restore into a database that already has tables. After restoring, run `alembic upgrade head` and compare row counts.

Copy backups off the server and encrypt them at rest. For tighter recovery points, add WAL archiving/PITR. Rehearse a restore into an isolated database every quarter and record how long it takes. See [docs/LAUNCH_READINESS.md](docs/LAUNCH_READINESS.md) for the full deployment checklist.

## Troubleshooting

- 401: sign in again; verify clocks, cookie secure setting, exact origin and idle/absolute timeout.
- 403: check the accountâ€™s role permission **and** scope. Frontend visibility is not authorization.
- 409: refresh stale rows, use unique codes/email, and check legal cycle transitions.
- 422 on employee: ensure department belongs to selected plant, section to department, and transfer date is valid.
- 503 on password reset: configure SMTP with STARTTLS and verify credentials/connectivity.
- Readiness 503: verify database connection and run Alembic migrations.
- npm cache permission error: use `npm ci --cache ../.npm-cache` from frontend, or change directories inside a terminal opened at the project root.
- Port 8000 unavailable: run Uvicorn on a free port, and set Vite `API_PROXY_URL` to match.
- Errors include a request ID; find it in the structured API logs without exposing secrets.


### Administrator login alias

The local administrator can sign in with `Admin` (case-insensitive) or `admin@example.org`, using the same password. `ADMIN_LOGIN_EMAIL` configures the account email associated with this alias; leave it empty to disable the alias. Both identifiers share the same failed-login limit and account-status checks.

## Uploading an employee list

In **Employees**, authorized organization administrators can choose **Upload employee list**.

1. Download the Excel template and fill the `Employees` sheet (the second sheet contains instructions).
2. Use the six columns: **SAIL Personal ID**, **Plant ID**, **Reporting Officer SAIL ID**, **Reviewing Officer SAIL ID**, **Email ID**, **Mobile Number**. SAIL Personal ID, Plant ID and Email ID are required. Keep IDs and mobile numbers as text to preserve leading zeros.
3. Plant ID means the employee’s **local plant ID**, not the organization’s plant code. Officer IDs reference existing employees’ SAIL Personal IDs; import officers first. Officer IDs and Mobile Number may be blank. New records default to Active and assignment history begins on creation; no name or joining date is invented.
4. Upload an XLSX or UTF-8 CSV file, up to 500 employees / 2 MB, and select **Validate & preview**.
5. Fix any row errors in the source file and upload again. Download the results CSV if needed.
6. Select **Import employees**, then **Confirm import**. All rows are revalidated and committed together with individual creation/history/audit records.

Preview never saves employees. Imports create new employees only; duplicates are rejected and existing records are never overwritten. Login accounts are provisioned separately. A preview is bound to its file, organization and administrator, and expires after 15 minutes. Import permission uses organization-scoped `employee.create`, the same policy as manual employee creation. The six-field revision requires `alembic upgrade head` to add the local Plant ID and allow uncollected names/joining dates.

Endpoints: `GET /api/v1/employee-import/template`, `POST /api/v1/employee-import/preview`, `POST /api/v1/employee-import/confirm`. Uploads send the raw file body with a filename query parameter; confirmation supplies the preview token in `X-Import-Preview` so it does not appear in URL access logs.


### Simplified employee details (latest UI)

The Employees table, add/edit form, upload template, preview and result download use only the six details above. Existing names, joining dates and organization assignments remain stored and survive edits. Local Plant ID is unique within the organization and stored separately from the plant master relation. Names and joining dates are nullable for new records; linked accounts display SAIL Personal ID when no name is stored. Reviewing Officer SAIL ID is validated with the same organization/active-officer/cycle checks as Reporting Officer SAIL ID. Old extended API payloads remain supported for compatibility. Each assignment change remains audited; same-day history revisions retain their creation timestamps and close on that date.

## Employee Name and Delete (latest update)

Employee Name has been restored to the employee form, directory, upload preview/results and Excel template, alongside the six ID/contact fields. Download the latest seven-column template before importing; Employee Name is required in the UI and import. Existing stored names are retained when omitted by older API clients.

Authorized organization administrators can choose **Delete** on an employee row, enter a reason and confirm. The employee disappears from the active directory; linked login accounts are disabled and sessions revoked. Employee, assignment and audit records remain stored for traceability, and identifiers remain reserved. No permanent removal of historical records is performed. The API requires organization-scoped `employee.delete`, a current record version, and a reason. Existing employee-edit administrator roles receive this separate permission through migration `20261004_employee_delete`. Run `alembic upgrade head` when upgrading another installation.

## Running on a PC without installed Node.js or PostgreSQL (portable tools)

`Launch App.bat` looks for portable copies in a `kpa-tools` folder next to the project (`node-v*-win-x64`, `pg18\pgsql`, `pgdata`). To create the local database the first time:

```powershell
& '..\kpa-tools\pg18\pgsql\bin\initdb.exe' -D '..\kpa-tools\pgdata' -U postgres -A trust -E UTF8 --locale=C
& '..\kpa-tools\pg18\pgsql\bin\pg_ctl.exe' -D '..\kpa-tools\pgdata' -l '..\kpa-tools\logs\postgres.log' -o '-p 55432 -h 127.0.0.1' -w start
.\.venv\Scripts\python.exe scripts\setup_local_pc.py
```

The script creates an owner role for migrations and a restricted runtime role, applies all migrations, seeds the first administrator and writes the sign-in details to `.local-access.txt`. It refuses to run if the `kpa` database already exists.

## Deploying to an Ubuntu server

See [deploy/ubuntu/README.md](deploy/ubuntu/README.md). In short: build the package with `scripts\build_ubuntu_package.ps1`, copy `deploy\out\kpa-deploy.tar.gz` to the server and run `sudo bash kpa-deploy/install.sh`.
