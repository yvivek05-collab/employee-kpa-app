# Employee KPA Management System — Application Logic Guide

This guide describes the implemented logic in the current application. It is intended for administrators, business owners, developers, and reviewers.

## 1. Purpose

The application manages employee Key Performance Areas (KPAs) through a controlled lifecycle:

```mermaid
flowchart LR
  A[Organisation and employees] --> B[User account and security role]
  B --> C[Business role and KPA library]
  C --> D[Employee KPA plan]
  D --> E[Monthly target]
  E --> F[Actual and evidence]
  F --> G[Submit, review, approve]
  G --> H[Annual matrix and reports]
```

Every material change is written to the audit log.

## 2. Main user types

| User type | Main purpose | Typical access |
|---|---|---|
| System Administrator | Controls the whole application | Organisation, employees, KPAs, accounts, reports, audit log, configuration |
| Department Head | Monitors a department defined in the published organisation structure | Department dashboard, department KPA results, reviews where permitted |
| Reporting Officer / Reviewer | Reviews employee submissions in their permitted scope | Review and approval workspace |
| Employee | Updates own KPAs | Personal dashboard, KPA update, KPA matrix, evidence |
| Viewer / Auditor | Read-only oversight | Permitted reports and audit trail |

Permissions are granted through security roles. A role name alone does not grant access; its permission list and scope grant access.

## 3. Access scope logic

The application evaluates each permission with a scope:

| Scope | Data visible |
|---|---|
| `self` | The logged-in employee's own records |
| `reports` | Direct reporting or reviewing relationships |
| `department` | Employees in the logged-in employee's department |
| `organization` | All records in the user's organization |

Important controls:

- Employee and custom personal KPA roles use `self` scope.
- Organisation-level administration is required for master-data changes, account administration, and audit access.
- API permission checks enforce access even if a page is manually opened by URL.
- An administrator can separately toggle Dashboard and Reports & Analytics visibility for every employee account.

## 4. Authentication and sessions

1. A user signs in with email, employee number, or the local `Admin` alias.
2. The API validates the password, account status, employee status, and organization status.
3. The API issues a short-lived access token and an HttpOnly refresh cookie.
4. The browser stores the access token in memory and refreshes it using the cookie.
5. Password changes, password resets, and refresh-token replay revoke active sessions.
6. An account created without a chosen password starts with the employee's SAIL Personal Number as its password. Such an account can do nothing except change its password: every other API call returns 403 and every page redirects to Change password. The new password must differ from the old one and meet the 12-character rule. Existing accounts found still using the Personal Number were flagged the same way by migration `20261111_flag_default_passwords`.

Security controls include trusted-origin checks, password rules, login throttling, session idle timeout, and organization isolation.

## 5. Organisation and employee logic

### Organisation masters

The administrator can maintain:

- Plant
- Department
- Section
- Designation
- Grade
- Location

Departments belong to plants and sections belong to departments. Employee selections are validated against these relationships.

These lists are maintained in **Admin → System Settings → Organisation Masters**. After adding a plant, **Load standard departments** adds the organisation's standard department list under it; repeating it adds nothing twice. The Employee form's Department and Designation choices come from these lists, so a new installation must fill them first.

### Employee records

Each employee has a unique employee number within the organization. Employee history preserves dated assignments and transfers.

Employee states include Active, Inactive, Transferred, Retired, and Separated. Only Active and Transferred employees can use an active account.

### Published organisation structure

The Organisation Structure feature creates versioned structures. A version can move through Draft, Pending Approval, Approved, Published, and Archived states.

The published structure drives current reporting relationships and Department Head identification. A Department Head dashboard is enabled only when:

1. A current organisation structure version is published.
2. The employee is identified as the department head in that structure, either through a department head assignment or a department-head position. The structure node is linked to the employee's department by code or, more practically, by **name** (a node named "Projects" matches the PROJECTS department).
3. The account has department or organization performance visibility.

Without a published structure, the Head of Department dashboard shows a configuration message instead of organization-wide results.

## 6. Security roles, user management, and page access

User management is one sidebar entry, **Admin → Users & Roles**, with three tabs.

### User Role Assign

An account is linked to one employee. **Manage roles** on an employee row shows the current roles and one list to add another:

- **KPA roles** (custom roles) give the employee the KPAs linked to that role, always with `self` scope.
- **Review roles** allow approving other employees' submissions: Reporting Officer is granted with `reports` scope and Department Head with `department` scope.

Adding the first role creates the account. Removing a role from one employee ends the KPA assignment that role created from that day; saved monthly records, evidence and history are kept. An administrator cannot remove their own only administrative role.

### Role Creation

Custom security roles can be created and deleted. The application prevents a user from deleting their only administrative role. Deleting a custom role also removes its grants and deactivates related KPA mappings.

### Dashboard & Reports Access

For each employee account, an administrator can control:

- Dashboard visibility
- Reports & Analytics visibility

The setting affects navigation and API access. Administrators retain access to administration dashboards and controls.

## 7. KPA master logic

### KPA Library

The KPA Library stores reusable KPA definitions. A KPA includes:

- KPA code and name
- DARPAN department code and name
- Unit of measurement
- Security/business role mapping
- Evidence requirement
- Category, reporting frequency, and annual aggregation method

The library supports manual creation, Excel template download, preview, import confirmation, edit, and bulk deletion.

The import flow validates all rows before committing data. The preview token binds the submitted file to the current library state; the import is rejected if either changes before confirmation.

Deleted KPA codes remain reserved. If the same code is later re-created, the application generates a suffixed code such as `KPA001-1`.

### UoM Master

The Unit of Measurement Master controls the input type and annual aggregation behavior. Standard units include numbers, percentage, text, date, days, hours, money, Yes/No, and ratings.

### Role-wise KPA assignment

When a KPA is assigned to a role, every active account holding that role receives an employee KPA plan. The plan stores a snapshot of the KPA code, name, unit, value type, aggregation, evidence rule, and effective dates. Later KPA library edits do not rewrite historic employee plan snapshots.

A plan created by assigning a role starts on the first day of the current financial year (the Draft or Open year that contains today), so targets can be set for every month even when roles are assigned mid-year. If no such year exists yet, the plan starts on the day of assignment, so **create the financial year before assigning roles**.

## 8. Employee KPA plan and weightage logic

An Employee KPA Plan is the employee-level instance of a KPA. It is created from a role assignment or project assignment.

The plan contains an optional weightage value. The Weightage Master lets an administrator select an employee and financial year, then set every active KPA weightage.

Weightage validation:

- Every active KPA for the selected employee and financial year must be included.
- Each value must be between 0 and 100.
- Values can have at most two decimal places.
- The total must equal exactly 100%.
- Each accepted change is audited.

## 9. Financial years and monthly target logic

An Appraisal Cycle represents a financial year or another appraisal period. Valid cycle states are:

```mermaid
stateDiagram-v2
  Draft --> Open
  Open --> Closed
  Closed --> Archived
```

When a cycle is created, monthly or quarterly reporting periods are generated. A period has a submission deadline and grace period.

Financial years are created and opened in **Admin → System Settings → Financial Years**. The year selectors list only years that run 1 April to 31 March (the current year and the two before it), so a cycle with other dates is stored but never offered for selection. Employees can enter actuals only while the year is Open.

Administrators set monthly targets manually or use the target-upload workbook. Targets are required before employees can enter actual achievement or evidence.

## 10. Monthly KPA update and evidence

### Employee update flow

1. The employee opens KPA Update for a selected financial year and reporting month.
2. Each row shows whether evidence is **Required** or **Optional**, with an attach icon and a view icon. The employee double-clicks a KPA name (or clicks its status).
3. A popup opens with the target, editable monthly actual, one **Evidence (count)** button that opens the evidence window (upload, list, preview, download, remove), Save as Draft, Save, and a close button.
4. Save as Draft stores the actual as Draft.
5. Save submits the actual. For evidence-required KPAs, at least one valid evidence file must exist first.
6. The popup closes after a successful save.

The KPA status control turns green after an actual has been saved.

### Editing cutoff

Employees can edit actuals until the fifth day after month end. After the cutoff, only an authorized administrator can make a correction.

### Evidence logic

Evidence files are linked to one monthly KPA record. The application supports upload, replacement, download, preview for supported file types, verification, and deletion where permitted.

Evidence may be Required or Optional. Rejected evidence does not satisfy a required-evidence rule.

## 11. Monthly workflow and approval logic

The monthly record stores actuals, evidence counts, remarks, workflow status, and a version counter.

Typical workflow states are:

```mermaid
stateDiagram-v2
  [*] --> NotStarted
  NotStarted --> Draft
  Draft --> Submitted
  Submitted --> UnderReview
  UnderReview --> Approved
  UnderReview --> Returned
  Returned --> Draft
  Draft --> Resubmitted
  Resubmitted --> UnderReview
  Approved --> Locked
```

The available transition is validated by the API based on the actor's scope and the record's version. A stale version produces a conflict instead of overwriting another user's update.

## 12. Dashboards

### Individual user dashboard

The employee dashboard displays current-month KPAs, targets, actuals, achievement, evidence counts, progress trend, action items, and recent activity. Navigation lives in the sidebar only; dashboards do not repeat it. It only uses the logged-in employee's records.

Achievement is calculated as:

`actual / target × 100`

Status bands:

| Achievement | Display status |
|---:|---|
| 100% or more | On Target |
| 80% to less than 100% | At Risk |
| Less than 80% | Behind |
| Missing actual or non-numeric target | Pending |

### Head of Department dashboard

The department dashboard uses the published organization structure plus employee department membership. It displays department KPAs, employee submissions, evidence, monthly trend, risk KPAs, action items, and **employee-wise achievement** for the selected month (every department member, weakest first, with how many of their KPAs have figures).

It only shows the department owned by the current published head assignment. It does not substitute organization-wide data when that assignment is absent.

### Admin dashboard

The administrator dashboard uses organization-scoped data. It displays:

- Total employees, KPAs, and departments
- Submitted and pending employees
- On-target, at-risk, and delayed KPAs
- Overall achievement
- Organisation-wide department achievement
- KPA status distribution
- Monthly submission and achievement trends
- Focus areas and exceptions
- Recent audited administration activity

## 13. Reports and exports

The application supports individual KPA reports, project-wise reports, department dashboards, annual KPA matrix export, and Excel/PDF report exports.

Reports obey the same permission scope as other performance data. A user with Reports & Analytics disabled cannot use report pages or report-export endpoints.

There is no separate export page. Each report carries its own Export XLSX and Export PDF buttons: Individual KPA Report, Project-wise Performance, and the Annual KPA Matrix (Excel).

## 14. Audit trail

Audit events record the organization, actor, action, entity type, entity ID, previous value, new value, request ID, IP address, user agent, and creation time.

Audit Log is read-only and requires organization-scoped audit permission. PostgreSQL deployments also use an immutability control to prevent normal update or deletion of audit rows.

## 15. Validation and concurrency rules

- Organization boundaries are applied to all scoped data.
- Unique codes, emails, employee numbers, role names, and current assignments are validated.
- Date ranges must be valid and must not conflict with protected historical performance.
- Master records and business updates use version numbers to detect stale edits.
- Library imports and employee imports use preview-before-confirm workflows.
- KPA values are validated according to their configured value type and validation rules.
- Required evidence is checked before submission.

## 16. Key API groups

| API area | Purpose |
|---|---|
| `/api/v1/auth/*` | Login, refresh, logout, password change and reset |
| `/api/v1/employees`, `/accounts`, `/roles` | Employee and account management |
| `/api/v1/organization-*`, `/api/v1/structure/*` | Organisation masters and versioned organisation structure |
| `/api/v1/performance/library/*` | KPA Library |
| `/api/v1/performance/*` | KPA plans, targets, actuals, evidence, annual data |
| `/api/v1/performance/workflow/*` | Workflow, reviews, dashboards, reports, roles, page access, weightages |
| `/api/v1/audit-logs` | Read-only audit trail |

## 17. Local review operation

The local review application uses:

- Frontend: `http://127.0.0.1:5173`
- Backend: `http://127.0.0.1:8017`
- API documentation: `http://127.0.0.1:8017/docs`

The launcher is `Launch App.bat`. The local instance and its PostgreSQL database are for review and development only. Production deployment requires separate database credentials, TLS, backup/restore controls, secret management, and the production gates listed in `README.md`.

## 18. Source map

| Area | Main implementation |
|---|---|
| Frontend navigation and route selection | `frontend/src/navigation.ts`, `frontend/src/App.tsx` |
| Authentication context | `frontend/src/context/AuthContext.tsx` |
| Reporting period context | `frontend/src/context/ReportingContext.tsx` |
| KPA Update popup | `frontend/src/modules/performance/KpaUpdate.tsx` |
| Individual dashboard | `frontend/src/modules/performance/IndividualDashboard.tsx` |
| Department Head dashboard | `frontend/src/modules/performance/DepartmentHeadDashboard.tsx` |
| Admin dashboard | `frontend/src/modules/admin/AdminDashboard.tsx` |
| User, role, and page access control | `frontend/src/modules/admin/UserRoleManagement.tsx` |
| Weightage Master | `frontend/src/modules/admin/WeightageMaster.tsx` |
| API access control | `backend/app/core/permissions.py` |
| KPA and monthly performance services | `backend/app/services/performance.py`, `backend/app/services/workflow.py` |
| Workflow API | `backend/app/api/v1/workflow.py` |
| Foundation API | `backend/app/api/v1/foundation.py` |
| KPA Library API | `backend/app/api/v1/kpa_library.py` |

