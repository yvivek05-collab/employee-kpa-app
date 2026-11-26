# MASTER DEVELOPMENT PROMPT
## Employee KPA Evidence Management & Performance Tracking System

You are a **Senior Full-Stack Software Architect, React Developer, Python/FastAPI Developer, PostgreSQL Database Architect, UI/UX Designer, Security Engineer, QA Engineer and DevOps Engineer**.

Your task is to design and develop from scratch a complete, production-ready enterprise web application named:

# KPA Evidence Management System

The application shall allow an organization to:

- Define KPAs/KPIs for employees.
- Assign annual KPA weightages and targets.
- Record monthly achievements against every KPA.
- Upload documentary evidence supporting achievements.
- Maintain evidence month-wise and KPA-wise.
- Submit monthly achievements for verification.
- Allow Reporting Officers to verify/reject/request clarification.
- Maintain complete evidence version history.
- Conduct monthly reviews.
- Automatically consolidate annual performance.
- Generate annual appraisal summaries.
- Generate management dashboards and reports.
- Maintain complete audit trails.
- Provide secure Role-Based Access Control.
- Prevent unauthorized viewing/modification of employee information.

The application must be designed for enterprise use and potentially thousands of employees.

---

# 1. TECHNOLOGY STACK

Use the following architecture.

## Frontend

```text
React
TypeScript
Vite
React Router
Axios
TanStack Query
React Hook Form
Zod
Material UI or Ant Design
Recharts
Lucide React Icons
Day.js
```

The frontend must be responsive for:

- Desktop
- Laptop
- Tablet

Desktop shall be the primary design target.

---

## Backend

```text
Python 3.12+
FastAPI
SQLAlchemy 2.x
Pydantic
Alembic
JWT Authentication
Passlib/Bcrypt or Argon2
Uvicorn
Gunicorn for production
```

Follow a clean modular architecture.

Do NOT place the complete backend inside one Python file.

---

## Database

Use:

```text
PostgreSQL
```

Use:

- Primary keys
- Foreign keys
- Unique constraints
- Check constraints
- Indexes
- Composite indexes
- Transaction management
- Soft delete where appropriate
- Created/updated timestamps
- Created/updated user IDs

---

## Evidence/File Storage

Do NOT store large evidence files directly inside PostgreSQL.

Support:

```text
Local Storage – Development
S3-compatible Object Storage – Production
```

The database shall contain:

- File metadata
- Object/file path
- MIME type
- Original filename
- Stored filename
- File size
- SHA-256 checksum
- Version
- Uploaded by
- Upload timestamp
- Evidence ID

Design a storage abstraction so local storage can later be replaced by:

- AWS S3
- MinIO
- Azure Blob
- Other S3-compatible storage

without rewriting business logic.

---

# 2. APPLICATION PURPOSE

The application solves the following problem:

Employees have annual KPAs, but evidence supporting their achievements is generated throughout the year.

The system must therefore maintain the hierarchy:

```text
Organization
    ↓
Department
    ↓
Section
    ↓
Employee
    ↓
Appraisal Cycle
    ↓
Employee KPA
    ↓
Monthly Target
    ↓
Monthly Achievement
    ↓
Evidence
    ↓
Employee Submission
    ↓
Reporting Officer Verification
    ↓
Monthly Review
    ↓
Annual Consolidation
    ↓
Annual Appraisal
```

Every piece of evidence must remain traceable to:

```text
Employee
KPA
Appraisal Year
Month
Achievement
Evidence
Evidence Version
Uploader
Submission
Verifier
Verification Date
```

---

# 3. APPRAISAL YEAR

The system must support configurable appraisal cycles.

Default example:

```text
01 April – 31 March
```

Example:

```text
2026–27
```

However, do NOT hard-code April–March.

Administrator shall configure:

```text
Cycle Name
Start Date
End Date
Status
Submission Frequency
Monthly Submission Deadline
Grace Period
```

Statuses:

```text
Draft
Open
Closed
Archived
```

---

# 4. APPLICATION NAVIGATION

Create a collapsible left sidebar.

Main modules:

```text
Dashboard

My KPA
    My KPAs
    Monthly Update
    KPA History

My Evidence
    Add Evidence
    Evidence Repository

Verification
    Pending Verification
    Verified
    Clarification Requested
    Rejected

Monthly Review

Annual Appraisal

Reports & Analytics

Administration
    Employee Master
    Department Master
    Designation Master
    KPA Library
    Employee KPA Assignment
    Appraisal Cycle
    User Management
    Role Management
    Workflow Configuration
    Notification Configuration
    System Configuration
    Audit Logs
```

Display modules based on permissions.

---

# 5. GLOBAL APPLICATION HEADER

Create a fixed top header.

Left:

```text
Application Logo
KPA Evidence Management
```

Right:

```text
Search
Notifications
Help
Current Appraisal Year
User Avatar
Employee Name
Role
Profile
Change Password
Logout
```

---

# 6. DASHBOARD

Dashboard must be role-specific.

## Employee Dashboard

Show KPI cards:

```text
Overall KPA Achievement
Total KPAs
Monthly Submissions
Evidence Uploaded
Verified Evidence
Pending Verification
Clarification Requested
Rejected Evidence
```

Show:

### Monthly Submission Status

Display all appraisal months:

```text
Apr May Jun Jul Aug Sep Oct Nov Dec Jan Feb Mar
```

Use statuses:

```text
Not Started
Draft
Submitted
Under Review
Verified
Clarification
Closed
```

---

## KPA-Wise Progress

Chart showing:

```text
KPA
Target
Actual
Achievement %
Weightage
Weighted Score
```

---

## Recent Activity

Examples:

```text
Evidence uploaded
Monthly update submitted
Evidence verified
Clarification requested
Comment received
Submission approved
```

---

## Reporting Officer Dashboard

Show:

```text
Employees Reporting
Pending Reviews
Pending Evidence Verification
Overdue Employees
Clarification Pending
Monthly Submission %
Verification %
```

Provide employee-level drill-down.

---

## HR/Admin Dashboard

Show:

```text
Total Employees
Active Appraisal Cycles
Submission %
Verification %
Department-wise Performance
Pending Evidence
Pending Reviews
Overdue Submissions
```

Provide charts for:

```text
Department-wise achievement
Monthly submission trend
Evidence verification trend
KPA achievement distribution
```

---

# 7. ORGANIZATION STRUCTURE

Create master tables for:

```text
Organization
Plant/Unit
Department
Section
Designation
Grade
Location
```

Maintain hierarchical relationships.

Example:

```text
Organization
    ↓
Plant
    ↓
Department
    ↓
Section
    ↓
Employee
```

---

# 8. EMPLOYEE MASTER

Employee fields:

```text
Employee ID
Employee Number
Full Name
Email
Mobile
Designation
Grade
Department
Section
Plant/Unit
Location

Reporting Officer
Reviewing Officer
HR Representative

Date of Joining
Employment Status

User Account
Profile Photograph

Created At
Created By
Updated At
Updated By
```

Status:

```text
Active
Inactive
Transferred
Retired
Separated
```

Employee ID must be unique.

Employee number must also support unique organizational employee numbers.

---

# 9. EMPLOYEE TRANSFER / REPORTING HISTORY

Do not simply overwrite organizational history.

Maintain:

```text
employee_assignment_history
```

Store:

```text
Employee
Department
Section
Designation
Reporting Officer
Reviewing Officer
Effective From
Effective To
Changed By
Reason
```

This is essential because historical appraisals must continue showing the correct reporting hierarchy applicable at that time.

---

# 10. KPA LIBRARY

Create central KPA master.

Fields:

```text
KPA ID
KPA Code
KPA Name
Description
Category
Measurement Type
Unit
Default Target
Default Weightage
Minimum Target
Maximum Target
Scoring Method
Higher/Lower is Better
Evidence Mandatory
Minimum Evidence Required
Applicable Department
Applicable Designation
Active/Inactive
```

Measurement types:

```text
Number
Percentage
Currency
Date
Milestone
Yes/No
Qualitative
Rating
Custom
```

---

# 11. KPA CATEGORIES

Allow configurable categories.

Example:

```text
Operational
Project
Financial
Safety
Quality
Productivity
Innovation
Learning & Development
Leadership
Compliance
Customer/Stakeholder
Sustainability
```

---

# 12. EMPLOYEE KPA ASSIGNMENT

HR/authorized manager shall assign KPAs to employees for an appraisal cycle.

Fields:

```text
Employee
Appraisal Cycle
KPA
Description
Weightage
Annual Target
Measurement Unit
Scoring Method
Effective From
Effective To
```

Validate:

```text
Total KPA Weightage = 100%
```

Provide configurable option to permit temporary incomplete allocation during Draft status.

Example:

```text
Project Monitoring        25%
Schedule Compliance       20%
MIS Reporting             15%
Safety                    10%
Cost Control              15%
Innovation                15%
--------------------------------
TOTAL                     100%
```

---

# 13. KPA APPROVAL

Optional workflow:

```text
HR/Manager assigns KPA
        ↓
Employee Reviews
        ↓
Employee Accepts / Comments
        ↓
Reporting Officer Approves
        ↓
KPA Locked
```

Store complete approval history.

---

# 14. MONTHLY TARGETS

Each employee KPA can contain month-wise targets.

Example:

| Month | Target |
|---|---:|
| April | 90 |
| May | 92 |
| June | 95 |
| July | 95 |

Support:

```text
Same target every month
Different monthly targets
Cumulative targets
Milestone-based targets
```

---

# 15. MONTHLY KPA UPDATE

This is one of the most important screens.

Top selectors:

```text
Employee
Appraisal Cycle
Month
```

Display employee KPAs vertically on left.

Example:

```text
Project Monitoring       25%
Schedule Compliance      20%
MIS Reporting            15%
Safety                    10%
Cost Control              15%
Innovation                15%
```

Selecting a KPA opens entry form.

Fields:

```text
Monthly Target
Actual Achievement
Achievement %
Status

Achievement Summary

Challenges / Constraints

Corrective Actions

Employee Remarks

Supporting Evidence
```

Buttons:

```text
Save Draft
Add Evidence
Submit
```

---

# 16. ACHIEVEMENT CALCULATION

Support configurable formulas.

For higher-is-better KPI:

```text
Achievement % =
Actual / Target × 100
```

For lower-is-better KPI:

```text
Achievement % =
Target / Actual × 100
```

Do not blindly apply this when Actual = 0.

Implement safe handling for:

```text
Target = 0
Actual = 0
Negative values
Missing values
Non-numeric KPAs
Milestone KPAs
Qualitative KPAs
```

Allow achievement caps such as:

```text
Maximum Achievement = 100%
Maximum Achievement = 120%
Unlimited
```

Admin shall configure this.

---

# 17. WEIGHTED KPA SCORE

Support:

```text
Weighted Score =
Achievement Factor × KPA Weightage
```

Example:

```text
KPA Weightage = 20%
Achievement = 95%

Weighted Score = 19
```

Do not permanently hard-code formulas.

Create configurable scoring rules.

---

# 18. MILESTONE KPA

Milestone KPA must support:

```text
Milestone Name
Planned Date
Actual Date
Status
Delay Days
Completion %
Evidence
Remarks
```

Status:

```text
Not Started
In Progress
Completed
Delayed
Deferred
```

---

# 19. EVIDENCE REPOSITORY

Evidence shall be a first-class entity.

Evidence types:

```text
Document
PDF
Spreadsheet
Presentation
Photograph
Screenshot
Email
Minutes of Meeting
Record Note
Certificate
Dashboard
System Report
Letter
Approval
Inspection Report
Video
URL
Other
```

Fields:

```text
Evidence ID
Employee
Appraisal Cycle
KPA
Month
Evidence Type
Title
Description
Achievement Supported
Evidence Date
File
URL
Remarks
Tags
Confidentiality Level
Uploaded By
Uploaded At
Version
Verification Status
```

---

# 20. EVIDENCE FILE UPLOAD

Allow:

```text
Drag & Drop
File Browser
Multiple Files
```

Configurable allowed formats:

```text
PDF
DOC
DOCX
XLS
XLSX
PPT
PPTX
JPG
JPEG
PNG
WEBP
TXT
CSV
MP4
```

Validate:

```text
File size
MIME type
Extension
Filename
Malicious filename/path
```

Maximum file size must be configurable.

---

# 21. EVIDENCE VERSIONING

Never silently overwrite submitted evidence.

Example:

```text
Evidence EV-2026-00125

Version 1
Uploaded 05-May-2026

Version 2
Uploaded 07-May-2026
Reason:
"Corrected progress report"
```

Store:

```text
Version Number
File
Checksum
Uploaded By
Uploaded At
Change Reason
```

Old versions must remain available to authorized users.

---

# 22. FILE CHECKSUM

Calculate SHA-256 for every uploaded file.

Use it to:

```text
Identify duplicate uploads
Verify file integrity
Maintain auditability
```

Do not automatically reject duplicates unless configured.

Warn user:

```text
"This file appears to have already been uploaded."
```

---

# 23. EVIDENCE STATUS

Use:

```text
Draft
Submitted
Pending Verification
Verified
Clarification Requested
Resubmitted
Rejected
Superseded
Archived
```

---

# 24. EVIDENCE VERIFICATION

Reporting Officer sees tabs:

```text
Pending
Verified
Clarification
Rejected
```

Filters:

```text
Employee
Department
KPA
Month
Evidence Type
Date
Status
```

Table:

```text
Employee ID
Employee
KPA
Month
Evidence Title
Uploaded Date
Status
Action
```

Action:

```text
View / Verify
```

---

# 25. EVIDENCE VERIFICATION WINDOW

Split screen.

Left:

```text
Evidence Preview
```

Right:

```text
Employee
KPA
Month
Target
Actual
Achievement
Evidence Title
Description
Uploaded Date
Version
```

Verification section:

```text
Status
Verifier Remarks
```

Actions:

```text
Verify
Request Clarification
Reject
Close
```

Remarks mandatory for:

```text
Clarification
Rejection
```

---

# 26. CLARIFICATION WORKFLOW

Workflow:

```text
Employee submits evidence
        ↓
Reporting Officer reviews
        ↓
Clarification Requested
        ↓
Employee receives notification
        ↓
Employee responds
        ↓
Employee uploads revised/additional evidence
        ↓
Resubmit
        ↓
Reporting Officer reviews
        ↓
Verified / Rejected
```

Maintain every comment.

Never delete previous comments.

---

# 27. COMMENT THREAD

Every evidence/submission should support threaded comments.

Store:

```text
Comment
Author
Role
Timestamp
Parent Comment
Visibility
Attachment
```

Do not allow users to modify comments after configurable lock period.

Maintain edit history if editing is permitted.

---

# 28. MONTHLY SUBMISSION

Employee should submit monthly KPA performance as one controlled submission.

Workflow:

```text
Draft
    ↓
Employee Submit
    ↓
Submitted
    ↓
Reporting Officer Review
    ↓
Approved
OR
Clarification Requested
    ↓
Employee Resubmits
    ↓
Approved
    ↓
Locked
```

Once submitted:

```text
Achievement values cannot be silently changed.
```

Changes must use:

```text
Return for Correction
Unlock with permission
Revision
```

Every such action must be audited.

---

# 29. MONTHLY REVIEW SCREEN

Show:

```text
Employee
Total KPAs
Completed KPAs
Submitted
Evidence Count
Verified Evidence
Pending Evidence
Clarification
Overall Achievement
Status
```

Status:

```text
On Track
Attention Required
Pending
Overdue
Completed
```

Avoid determining status only by colors; always show text labels/icons for accessibility.

---

# 30. ANNUAL APPRAISAL

At appraisal-cycle completion, consolidate monthly data.

Display:

```text
KPA
Weightage
Apr
May
Jun
Jul
Aug
Sep
Oct
Nov
Dec
Jan
Feb
Mar
Annual Achievement
Weighted Score
Evidence Count
Verified Evidence
```

---

# 31. ANNUAL ACHIEVEMENT CALCULATION

Support multiple methods:

```text
Average Monthly Achievement
Weighted Monthly Average
Year-End Achievement
Cumulative Target vs Actual
Milestone Completion
Manual Rating
Custom Formula
```

Each KPA shall define its annual calculation method.

---

# 32. ANNUAL APPRAISAL SUMMARY

Generate:

```text
Employee Details

KPA Performance

Major Achievements

Evidence Summary

Verified Evidence

Key Milestones

Challenges

Employee Comments

Reporting Officer Comments

Reviewing Officer Comments

Overall Score

Final Rating
```

---

# 33. RATING SCALE

Rating scales must be configurable.

Example only:

```text
5 – Outstanding
4 – Exceeds Expectations
3 – Meets Expectations
2 – Partially Meets
1 – Does Not Meet
```

Do not hard-code these values.

Admin shall configure:

```text
Rating Name
Minimum Score
Maximum Score
Description
```

---

# 34. REPORTING OFFICER REVIEW

Reporting Officer can:

```text
Review KPA performance
Review evidence
Add comments
Provide rating
Return for clarification
Submit recommendation
```

---

# 35. REVIEWING OFFICER

Reviewing Officer can:

```text
Review Reporting Officer assessment
Add comments
Modify rating if authorized
Approve
Return
Finalize
```

All changes must be logged.

---

# 36. ROLE-BASED ACCESS CONTROL

Create RBAC.

Default roles:

```text
Employee
Reporting Officer
Reviewing Officer
HR/KPA Administrator
Department Administrator
System Administrator
Auditor
Read Only
```

Do not hard-code permissions only by role name.

Create:

```text
roles
permissions
role_permissions
user_roles
```

Permission examples:

```text
employee.view
employee.create
employee.edit

kpa.view
kpa.create
kpa.assign
kpa.edit

achievement.create
achievement.edit
achievement.submit

evidence.create
evidence.view
evidence.edit
evidence.delete
evidence.verify

monthly_review.view
monthly_review.approve

appraisal.view
appraisal.review
appraisal.finalize

report.view
report.export

admin.users
admin.roles
admin.config

audit.view
```

---

# 37. DATA-LEVEL ACCESS CONTROL

RBAC alone is not sufficient.

Implement row-level business authorization.

Example:

Employee:

```text
Can view own KPA only.
```

Reporting Officer:

```text
Can view employees reporting to them.
```

Reviewing Officer:

```text
Can view employees under permitted reporting hierarchy.
```

HR:

```text
Can access permitted departments/organization.
```

Admin:

```text
Access according to assigned administrative scope.
```

Every backend endpoint must enforce authorization.

Never rely solely on hiding frontend buttons.

---

# 38. DELEGATION

Support temporary delegation.

Example:

```text
Reporting Officer A
Delegates review authority
to Reporting Officer B

From:
01-Oct-2026

To:
15-Oct-2026
```

Store:

```text
Delegator
Delegate
Permission Scope
Start
End
Reason
Created By
```

---

# 39. AUTHENTICATION

Implement secure login.

Fields:

```text
Employee ID / Email
Password
Captcha – configurable
```

Use:

```text
JWT Access Token
Refresh Token
Secure password hashing
```

Provide:

```text
Login
Logout
Refresh Token
Forgot Password
Reset Password
Change Password
```

---

# 40. PASSWORD POLICY

Configurable:

```text
Minimum Length
Uppercase
Lowercase
Number
Special Character
Password History
Password Expiry
Failed Login Limit
Account Lock Duration
```

Never store plaintext passwords.

---

# 41. SESSION SECURITY

Implement:

```text
Idle Session Timeout
Absolute Session Timeout
Refresh Token Rotation
Token Revocation
Logout All Sessions
```

Admin can configure idle timeout.

Example:

```text
60 minutes
```

---

# 42. AUDIT TRAIL

This is mandatory.

Audit:

```text
Login
Logout
Failed Login

Employee Create/Edit
KPA Create/Edit
KPA Assignment

Monthly Update
Submission
Approval
Return

Evidence Upload
Evidence Version
Evidence Verification
Evidence Rejection

Rating Change

User Creation
Role Change
Permission Change

Configuration Change
```

Store:

```text
Audit ID
Timestamp
User ID
Employee ID
Action
Module
Entity Type
Entity ID
Old Value
New Value
IP Address
User Agent
Correlation/Request ID
```

Audit logs must be append-only from normal application functions.

---

# 43. NOTIFICATION SYSTEM

Create in-app notifications.

Events:

```text
KPA Assigned
Monthly Submission Due
Submission Overdue
Monthly Submission Received
Evidence Submitted
Evidence Verified
Clarification Requested
Evidence Rejected
Review Completed
Appraisal Finalized
```

Notification fields:

```text
Recipient
Title
Message
Type
Entity
Entity ID
Read/Unread
Created At
Read At
```

---

# 44. EMAIL NOTIFICATIONS

Create pluggable email service.

Configuration:

```text
SMTP Host
SMTP Port
SMTP Username
SMTP Password/Secret Reference
TLS/SSL
From Name
From Email
```

Do not expose SMTP password through frontend APIs after saving.

Support email templates.

---

# 45. REMINDERS

Create scheduled reminders.

Example:

```text
Monthly KPA submission due in 5 days.
Monthly submission due tomorrow.
Submission overdue.
Clarification pending.
Verification pending for 3 days.
```

Use a background-job mechanism.

Suitable options:

```text
Celery + Redis
or
APScheduler for simpler deployment
```

Abstract scheduling logic so it can scale later.

---

# 46. REPORTS

Create reports for:

```text
Employee-wise KPA
Department-wise KPA
KPA-wise Performance
Monthly Achievement
Annual Achievement
Evidence Summary
Evidence Verification
Pending Verification
Clarification Report
Submission Status
Overdue Submission
Reporting Officer Pending Actions
Appraisal Status
Audit Report
```

---

# 47. REPORT FILTERS

Every report should support appropriate filters:

```text
Appraisal Cycle
Organization
Plant
Department
Section
Employee
Reporting Officer
KPA
Month
Status
Date Range
```

---

# 48. EXPORT

Support:

```text
Excel
PDF
CSV
Print
```

Exports must honor the current user's access permissions.

Do not expose hidden/unauthorized employee records through exports.

---

# 49. SEARCH

Create global search.

Search:

```text
Employee ID
Employee Name
KPA
Evidence Title
Evidence ID
Department
```

Respect authorization scope.

---

# 50. ADVANCED FILTERING

Tables should support:

```text
Search
Filter
Sort
Pagination
Column selection
Reset filters
Saved filters – optional
```

---

# 51. UI DESIGN

Create a professional enterprise UI.

Use:

```text
White
Ivory/Cream
Corporate Navy
Blue
Amber
Teal
Neutral Gray
```

Avoid excessive bright colors.

Do not use color alone to convey meaning.

Design characteristics:

```text
Clean
Minimal
Professional
Enterprise
High information density
Readable
Consistent
Responsive
Accessible
```

---

# 52. STATUS COLORS

Use semantic status indicators consistently.

Example:

```text
Verified        → success
Pending         → warning
Rejected        → error
Draft           → neutral
Clarification   → amber/orange
Submitted       → information
```

Always accompany color with:

```text
Text
Icon
or both
```

---

# 53. FORM VALIDATION

Provide frontend and backend validation.

Examples:

```text
Required fields
Valid date
Valid number
Weightage range
Total weightage
Target limits
File format
File size
Duplicate employee
Duplicate KPA assignment
Submission deadline
Permission validation
```

Backend remains the source of truth.

---

# 54. DATABASE DESIGN

Create normalized tables including, but not limited to:

```text
organizations
plants
departments
sections
designations
grades

employees
employee_assignment_history

users
roles
permissions
user_roles
role_permissions

appraisal_cycles

kpa_categories
kpa_master
employee_kpas
kpa_monthly_targets

monthly_kpa_achievements
monthly_submissions
monthly_submission_items

evidence
evidence_files
evidence_versions
evidence_links
evidence_comments
evidence_verifications

monthly_reviews

annual_appraisals
annual_kpa_results
appraisal_reviews

delegations

notifications
notification_templates

system_settings

audit_logs
```

Create appropriate indexes.

---

# 55. IMPORTANT DATABASE CONSTRAINTS

Examples:

```text
employee_id UNIQUE

kpa_code UNIQUE

employee + appraisal_cycle + kpa UNIQUE

monthly achievement:
employee_kpa + month UNIQUE

evidence version:
evidence_id + version UNIQUE

role + permission UNIQUE
```

Prevent duplicate active assignments where business rules prohibit them.

---

# 56. SOFT DELETE

Use soft deletion for business masters where historical references must remain.

Fields:

```text
is_active
deleted_at
deleted_by
```

Do not physically delete evidence that has participated in an approved appraisal.

---

# 57. TRANSACTION MANAGEMENT

Critical operations must be transactional.

Examples:

```text
Submit Monthly Appraisal
Verify Evidence
Finalize Annual Appraisal
Assign KPA
Change Reporting Officer
```

If one part fails, rollback the transaction.

---

# 58. CONCURRENCY CONTROL

Prevent two reviewers from overwriting each other's actions.

Use:

```text
updated_at
version_number
or optimistic locking
```

Return conflict response if stale data is submitted.

---

# 59. API ARCHITECTURE

Use:

```text
/api/v1/
```

Example endpoints:

```text
POST   /api/v1/auth/login
POST   /api/v1/auth/refresh
POST   /api/v1/auth/logout

GET    /api/v1/employees
POST   /api/v1/employees
GET    /api/v1/employees/{id}
PUT    /api/v1/employees/{id}

GET    /api/v1/kpas
POST   /api/v1/kpas

POST   /api/v1/employee-kpas
GET    /api/v1/employee-kpas/{employee_id}

GET    /api/v1/monthly-achievements
POST   /api/v1/monthly-achievements
PUT    /api/v1/monthly-achievements/{id}

POST   /api/v1/monthly-submissions/{id}/submit

POST   /api/v1/evidence
GET    /api/v1/evidence
GET    /api/v1/evidence/{id}

POST   /api/v1/evidence/{id}/versions

POST   /api/v1/evidence/{id}/verify
POST   /api/v1/evidence/{id}/clarification
POST   /api/v1/evidence/{id}/reject

GET    /api/v1/monthly-reviews

GET    /api/v1/appraisals/{employee_id}

GET    /api/v1/reports/employee
GET    /api/v1/reports/department

GET    /api/v1/audit-logs
```

Use REST conventions consistently.

---

# 60. API RESPONSE FORMAT

Use standardized responses.

Success:

```json
{
  "success": true,
  "message": "Evidence uploaded successfully",
  "data": {}
}
```

Error:

```json
{
  "success": false,
  "message": "Validation failed",
  "errors": {
    "field": ["Error description"]
  }
}
```

Include correlation/request ID for server-side traceability where appropriate.

---

# 61. HTTP STATUS CODES

Use correct codes:

```text
200 OK
201 Created
204 No Content
400 Bad Request
401 Unauthorized
403 Forbidden
404 Not Found
409 Conflict
422 Validation Error
429 Too Many Requests
500 Internal Server Error
```

---

# 62. BACKEND FOLDER STRUCTURE

Use approximately:

```text
backend/
│
├── app/
│   ├── main.py
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── permissions.py
│   │   └── logging.py
│   │
│   ├── db/
│   │   ├── session.py
│   │   └── base.py
│   │
│   ├── models/
│   ├── schemas/
│   ├── repositories/
│   ├── services/
│   ├── api/
│   │   └── v1/
│   ├── middleware/
│   ├── storage/
│   ├── notifications/
│   ├── reports/
│   ├── jobs/
│   └── utils/
│
├── migrations/
├── tests/
├── requirements.txt
├── .env.example
└── README.md
```

Use:

```text
Router
↓
Service
↓
Repository
↓
Database
```

Business rules belong primarily in service layer.

---

# 63. FRONTEND FOLDER STRUCTURE

Use approximately:

```text
frontend/
│
├── src/
│   ├── api/
│   ├── assets/
│   ├── components/
│   ├── layouts/
│   ├── pages/
│   ├── modules/
│   │   ├── auth/
│   │   ├── dashboard/
│   │   ├── employees/
│   │   ├── kpa/
│   │   ├── achievements/
│   │   ├── evidence/
│   │   ├── verification/
│   │   ├── reviews/
│   │   ├── appraisal/
│   │   ├── reports/
│   │   └── admin/
│   ├── hooks/
│   ├── context/
│   ├── store/
│   ├── routes/
│   ├── types/
│   ├── utils/
│   ├── validation/
│   ├── App.tsx
│   └── main.tsx
│
├── public/
├── .env.example
├── package.json
└── README.md
```

---

# 64. REUSABLE FRONTEND COMPONENTS

Create:

```text
AppTable
PageHeader
Breadcrumb
KpiCard
StatusBadge
EmployeeSelector
DepartmentSelector
KpaSelector
MonthSelector
AppraisalCycleSelector
EvidenceUploader
EvidenceViewer
CommentThread
ConfirmationDialog
PermissionGuard
EmptyState
LoadingSkeleton
ErrorState
Pagination
FilterPanel
ExportMenu
NotificationPanel
AuditTimeline
```

Do not duplicate UI code across pages.

---

# 65. ROUTING

Example:

```text
/login

/dashboard

/my-kpa
/my-kpa/monthly
/my-kpa/history

/evidence
/evidence/add
/evidence/:id

/verification
/verification/:id

/monthly-review

/appraisal
/appraisal/:employeeId

/reports

/admin/employees
/admin/kpa-library
/admin/kpa-assignment
/admin/appraisal-cycle
/admin/users
/admin/roles
/admin/settings
/admin/audit
```

Use protected routes.

---

# 66. EVIDENCE PREVIEW

Support in-browser preview where technically safe/possible.

Examples:

```text
PDF
Images
Text
```

For unsupported files provide controlled download/open action.

Never execute uploaded HTML, JavaScript, executable files or macros in the application.

---

# 67. SECURITY

Implement OWASP-oriented protections.

Include:

```text
Input validation
Output encoding
SQL injection protection
XSS protection
CSRF strategy appropriate to token storage
Secure headers
CORS allow-list
Rate limiting
Brute-force protection
Secure password storage
File upload validation
Authorization on every protected endpoint
Sensitive-data logging controls
```

Do not log:

```text
Passwords
Access tokens
Refresh tokens
SMTP secrets
Sensitive file contents
```

---

# 68. FILE SECURITY

Evidence URLs must not be publicly guessable.

Use:

```text
Authorized download endpoints
or
short-lived signed URLs
```

Check access permission before returning a file.

---

# 69. DATABASE SECURITY

Use separate database credentials for application runtime.

Do not use PostgreSQL superuser credentials.

Secrets must come from:

```text
Environment Variables
or
Secret Manager
```

Never hard-code secrets.

---

# 70. CONFIGURATION

Create system configuration screen.

Configurable items:

```text
Organization Name
Logo
Appraisal Year
Date Format
Timezone
Currency
Maximum Upload Size
Allowed Extensions
Submission Deadline
Grace Period
Achievement Cap
Session Timeout
Email Settings
Reminder Settings
Password Policy
```

---

# 71. TIMEZONE

Store timestamps in UTC.

Display using configured organizational/user timezone.

Do not store ambiguous local timestamps.

---

# 72. EXCEL IMPORT

Provide Excel import for:

```text
Employees
KPA Library
Employee KPA Assignment
Monthly Targets
```

Flow:

```text
Download Template
Upload
Validate
Preview Errors
Confirm Import
Import
Generate Result Report
```

Never directly import invalid rows.

---

# 73. BULK OPERATIONS

Authorized administrators can:

```text
Bulk assign KPA
Bulk activate/deactivate employees
Bulk change Reporting Officer
Bulk import targets
Bulk send reminders
```

Every bulk operation must be audited.

---

# 74. DASHBOARD DRILL-DOWN

Charts/cards must be clickable where appropriate.

Example:

```text
Pending Verification = 12
```

Click opens:

```text
Verification screen
Status = Pending
```

---

# 75. DATA VISUALIZATION

Create charts for:

```text
KPA Performance
Monthly Trend
Department Comparison
Submission Status
Evidence Verification
Appraisal Completion
```

Charts must include accessible text/table alternatives where practical.

---

# 76. ANNUAL PERFORMANCE TREND

Allow authorized users to compare employee performance across appraisal cycles.

Example:

```text
2024–25
2025–26
2026–27
```

Historical data must remain immutable after final closure except through a controlled administrative correction process.

---

# 77. LOCKING

Support:

```text
Monthly Lock
Annual Lock
```

Once locked:

```text
Employee cannot edit.
```

Authorized administrator may unlock.

Unlock requires:

```text
Reason
Authorized By
Date/Time
```

Audit every unlock.

---

# 78. DEADLINE MANAGEMENT

Each monthly period should contain:

```text
Period Start
Submission Open Date
Submission Deadline
Grace Deadline
Verification Deadline
Lock Date
```

Status should automatically reflect deadlines.

---

# 79. ESCALATION

Configurable escalation.

Example:

```text
Employee overdue
        ↓
Notify Employee
        ↓
3 days
        ↓
Notify Reporting Officer
        ↓
7 days
        ↓
Notify Department Administrator
```

Do not hard-code escalation intervals.

---

# 80. EVIDENCE COMPLETENESS

Display evidence completeness for each KPA.

Example:

```text
Required Evidence: 3
Uploaded: 2

Status:
Incomplete
```

Prevent submission if evidence is mandatory and minimum evidence requirements are not met, unless an authorized override exists.

---

# 81. OVERRIDE

Authorized users may override selected validation rules.

Require:

```text
Override Reason
User
Date
Original Rule
```

Maintain audit record.

---

# 82. ACTIVITY TIMELINE

For each employee appraisal, display:

```text
KPA Assigned
Target Updated
Achievement Saved
Evidence Uploaded
Submitted
Clarification Requested
Resubmitted
Verified
Monthly Review Completed
Annual Review Completed
```

---

# 83. USER EXPERIENCE

Provide:

```text
Loading states
Skeleton loaders
Empty states
Error states
Confirmation dialogs
Success messages
Validation messages
Unsaved changes warning
Keyboard navigation
Tooltips
Breadcrumbs
```

---

# 84. AUTO SAVE

For long monthly achievement forms, optionally auto-save drafts.

Never auto-submit.

Show:

```text
Last saved at 10:42 AM
```

---

# 85. RESPONSIVE DESIGN

Desktop:

```text
Full sidebar
Detailed tables
Charts
```

Tablet:

```text
Collapsible sidebar
Responsive tables/cards
```

Mobile support can be secondary, but core employee actions should remain usable.

---

# 86. ACCESSIBILITY

Target WCAG 2.1 AA principles.

Include:

```text
Keyboard navigation
Proper labels
Focus indicators
ARIA where required
Sufficient contrast
Screen-reader friendly status
```

---

# 87. LOGGING

Implement structured application logging.

Include:

```text
Timestamp
Level
Request ID
Endpoint
User ID where appropriate
Execution Time
Error
```

Do not log confidential evidence contents.

---

# 88. ERROR HANDLING

Create global backend exception handling.

Frontend should display friendly errors.

Never expose:

```text
Database passwords
SQL stack traces
Server filesystem paths
Internal secrets
```

to end users.

---

# 89. HEALTH CHECK

Create:

```text
GET /health
```

Return application status.

Optionally:

```text
GET /health/ready
GET /health/live
```

for production deployment.

---

# 90. DATABASE MIGRATIONS

Use Alembic.

Every database change must have a migration.

Never instruct production users to manually modify database tables.

---

# 91. SEED DATA

Create seed script containing:

```text
Default System Administrator
Default Roles
Default Permissions
Default KPA Categories
Default Configuration
Demo Organization
```

Do not put production passwords in source code.

---

# 92. TESTING

Create automated tests.

Backend:

```text
pytest
```

Test:

```text
Authentication
Authorization
KPA Assignment
Weightage Validation
Monthly Achievement
Evidence Upload
Evidence Verification
Clarification Workflow
Annual Calculation
Locking
Audit Logs
```

Frontend:

```text
Vitest
React Testing Library
```

Test critical components/workflows.

Add end-to-end testing using:

```text
Playwright
```

for major workflows.

---

# 93. CRITICAL END-TO-END TEST

Implement test:

```text
Admin creates Employee
        ↓
Admin creates KPA
        ↓
Admin assigns KPA
        ↓
Employee logs in
        ↓
Employee enters monthly achievement
        ↓
Employee uploads evidence
        ↓
Employee submits
        ↓
Reporting Officer logs in
        ↓
Reporting Officer reviews evidence
        ↓
Requests clarification
        ↓
Employee responds
        ↓
Employee uploads Version 2
        ↓
Resubmits
        ↓
Reporting Officer verifies
        ↓
Monthly Review completed
        ↓
Annual Appraisal consolidates result
```

This workflow must work before declaring the application complete.

---

# 94. PERFORMANCE

Design for at least:

```text
10,000+ employees
Multiple appraisal cycles
Hundreds of thousands of evidence records
Millions of audit records
```

Use:

```text
Pagination
Indexes
Lazy loading
Query optimization
Caching where appropriate
Background processing
```

Do not load entire datasets into the browser.

---

# 95. BACKUP

Document backup strategy for:

```text
PostgreSQL
Evidence/Object Storage
Configuration
```

Database backup without evidence storage backup is insufficient.

---

# 96. DOCKER

Provide:

```text
Dockerfile – Frontend
Dockerfile – Backend
docker-compose.yml
```

Development compose may contain:

```text
Frontend
Backend
PostgreSQL
Redis
MinIO
```

---

# 97. PRODUCTION ARCHITECTURE

Design deployment approximately as:

```text
User
 ↓
HTTPS
 ↓
Reverse Proxy
Nginx
 ↓
 ┌────────────────────┐
 │                    │
React              FastAPI
Frontend              API
                       ↓
              ┌──────────────┐
              │ PostgreSQL   │
              └──────────────┘
                       ↓
              Object Storage

FastAPI
   ↓
Redis / Worker
   ↓
Notifications / Scheduled Jobs
```

---

# 98. ENVIRONMENT FILES

Provide:

```text
.env.example
```

Example variables:

```text
DATABASE_URL=
JWT_SECRET=
JWT_ALGORITHM=
ACCESS_TOKEN_EXPIRE_MINUTES=
REFRESH_TOKEN_EXPIRE_DAYS=

STORAGE_TYPE=
STORAGE_PATH=

S3_ENDPOINT=
S3_BUCKET=
S3_ACCESS_KEY=
S3_SECRET_KEY=

SMTP_HOST=
SMTP_PORT=
SMTP_USERNAME=
SMTP_PASSWORD=

REDIS_URL=
```

Never commit real secrets.

---

# 99. README

Create detailed README containing:

```text
Application Overview
Architecture
Prerequisites
Installation
PostgreSQL Setup
Environment Variables
Database Migration
Seed Data
Frontend Start
Backend Start
Docker Setup
Production Deployment
Backup
Testing
Troubleshooting
```

Instructions must be suitable for someone who is not an expert developer.

---

# 100. OPTIONAL AI MODULE – FUTURE READY

Design architecture so AI can later be added without rewriting core application.

Possible AI capabilities:

```text
Summarize monthly achievements
Generate annual achievement summary
Identify missing evidence
Identify weakly supported claims
Search evidence semantically
Generate appraisal draft
Compare achievement against KPA
Extract metadata from evidence
```

AI-generated information must always be clearly identified as generated content and remain subject to human review.

AI must never automatically change verified evidence or final appraisal scores.

---

# 101. FUTURE RAG ARCHITECTURE

Future evidence search may support:

```text
Document
   ↓
Text Extraction
   ↓
Chunking
   ↓
Embedding
   ↓
Vector Database
   ↓
Role-Aware Retrieval
   ↓
AI Assistant
```

Every retrieved document must first pass authorization checks.

Never allow vector search to bypass employee-level permissions.

---

# 102. SECURITY PRINCIPLE

Follow:

```text
Frontend visibility ≠ authorization.
```

Every protected backend operation must independently verify:

```text
Who is the user?
What permission do they have?
Which employee/department can they access?
What appraisal cycle is involved?
Is the period locked?
Is the workflow state valid?
```

---

# 103. BUSINESS RULE ENGINE

Avoid scattering appraisal rules throughout React components.

Backend should control:

```text
KPA weightage
Achievement formulas
Submission eligibility
Evidence requirements
Deadlines
Locking
Workflow transitions
Ratings
Permissions
```

Frontend consumes these rules through APIs.

---

# 104. WORKFLOW STATE MACHINE

Implement explicit allowed transitions.

Example evidence:

```text
DRAFT
  ↓
SUBMITTED
  ↓
PENDING_VERIFICATION
  ├── VERIFIED
  ├── CLARIFICATION_REQUESTED
  │        ↓
  │    RESUBMITTED
  │        ↓
  │    PENDING_VERIFICATION
  │
  └── REJECTED
```

Reject invalid transitions at backend level.

---

# 105. MONTHLY SUBMISSION STATE MACHINE

```text
DRAFT
  ↓
SUBMITTED
  ↓
UNDER_REVIEW
  ├── APPROVED
  │      ↓
  │    LOCKED
  │
  └── CLARIFICATION_REQUESTED
          ↓
      RESUBMITTED
          ↓
      UNDER_REVIEW
```

---

# 106. ANNUAL APPRAISAL STATE MACHINE

```text
NOT_STARTED
     ↓
EMPLOYEE_SUBMITTED
     ↓
REPORTING_OFFICER_REVIEW
     ↓
REVIEWING_OFFICER_REVIEW
     ↓
HR_REVIEW
     ↓
FINALIZED
     ↓
LOCKED
```

Allow organization-specific workflow configuration later.

---

# 107. USER INTERFACE WINDOWS TO BUILD

Build complete UI screens for:

```text
01 Login
02 Forgot Password
03 Dashboard
04 My KPA
05 Monthly KPA Update
06 Add Evidence
07 Evidence Repository
08 Evidence Details
09 Evidence Version History
10 Evidence Verification Queue
11 Evidence Verification Window
12 Monthly Review
13 Annual Appraisal
14 Employee Master
15 Add/Edit Employee
16 KPA Library
17 Add/Edit KPA
18 Employee KPA Assignment
19 Appraisal Cycle
20 Reports
21 Analytics
22 Notifications
23 User Management
24 Role Management
25 Permission Matrix
26 System Settings
27 Audit Logs
28 User Profile
29 Change Password
30 Activity Timeline
```

Do not leave any page as an empty placeholder.

---

# 108. TABLE STANDARD

All major tables should consistently support:

```text
Search
Sort
Filters
Pagination
Rows per page
Export where authorized
Column visibility
Refresh
```

Use server-side pagination for large tables.

---

# 109. CONFIRMATION

Require confirmation for important actions:

```text
Submit
Verify
Reject
Finalize
Unlock
Delete Draft
Deactivate User
Change Reporting Officer
```

---

# 110. DELETE POLICY

Use physical deletion only for safe temporary/draft data when business rules permit.

Submitted/verified appraisal evidence must not be physically deleted through normal UI.

Instead use:

```text
Superseded
Withdrawn
Archived
```

with reason and audit trail.

---

# 111. EMPLOYEE VIEW

An employee must have a simple landing page showing:

```text
My Overall Achievement

My KPAs

Current Month

Pending Actions

Evidence Status

Upcoming Deadline

Notifications
```

The employee should be able to understand what action is required without navigating multiple screens.

---

# 112. REPORTING OFFICER VIEW

Reporting Officer home page should answer:

```text
Who has not submitted?
What is awaiting my verification?
Who has requested clarification pending?
Which submissions are overdue?
Which KPA requires attention?
```

Provide direct action links.

---

# 113. ADMIN VIEW

Admin dashboard should answer:

```text
What percentage of employees submitted?
Which departments are pending?
How many evidences are unverified?
How many appraisals are completed?
What configuration/workflow issues require attention?
```

---

# 114. EVIDENCE TRACEABILITY

Every annual performance statement should be traceable.

Example:

```text
Annual Achievement
      ↓
Monthly Achievement
      ↓
Evidence
      ↓
Evidence Version
      ↓
Verification
      ↓
Verifier
      ↓
Timestamp
```

Create clickable drill-down where permitted.

---

# 115. ANNUAL EVIDENCE BOOK

Provide functionality to generate an employee's annual evidence book.

Suggested structure:

```text
Cover Page
Employee Details
Appraisal Cycle
KPA Summary
KPA 1
   Monthly Achievements
   Evidence Index
KPA 2
   Monthly Achievements
   Evidence Index
...
Verification Summary
Annual Performance Summary
```

Generate PDF with references to evidence records.

---

# 116. REPORT AUDITABILITY

Generated reports should optionally include:

```text
Generated By
Generated At
Filters Applied
Appraisal Cycle
Report ID
```

---

# 117. FINAL UI QUALITY

Do not create a generic prototype appearance.

The application should look like a polished enterprise HR/performance platform.

Maintain consistent:

```text
Spacing
Typography
Form controls
Tables
Dialogs
Cards
Buttons
Status badges
Icons
Navigation
```

---

# 118. DEVELOPMENT PHASES

Develop in phases.

## Phase 1 – Foundation

Build:

```text
Project structure
Database
Authentication
RBAC
Organization Master
Employee Master
Appraisal Cycle
```

Test before continuing.

## Phase 2 – KPA

Build:

```text
KPA Library
KPA Assignment
Weightage validation
Monthly Targets
```

Test.

## Phase 3 – Monthly Achievement

Build:

```text
Monthly KPA Update
Achievement calculations
Draft
Submission
```

Test.

## Phase 4 – Evidence

Build:

```text
Evidence Upload
Repository
Preview
Versioning
Checksum
Comments
```

Test.

## Phase 5 – Verification

Build:

```text
Verification Queue
Verify
Clarification
Reject
Resubmit
```

Test full workflow.

## Phase 6 – Reviews

Build:

```text
Monthly Review
Annual Consolidation
Annual Appraisal
Ratings
```

Test.

## Phase 7 – Analytics

Build:

```text
Dashboards
Reports
Exports
```

## Phase 8 – Enterprise Features

Build:

```text
Notifications
Email
Reminders
Escalation
Audit
Bulk Import
Delegation
Locking
```

## Phase 9 – Production

Complete:

```text
Security Review
Performance Testing
Docker
Deployment
Backup
Documentation
```

---

# 119. CODING INSTRUCTIONS

When generating code:

1. Generate production-quality code, not pseudo-code.
2. Do not leave core functionality as TODO.
3. Do not combine the entire backend into `main.py`.
4. Do not combine the entire frontend into `App.tsx`.
5. Use reusable components.
6. Use typed TypeScript models.
7. Use Pydantic schemas.
8. Use SQLAlchemy relationships correctly.
9. Use Alembic migrations.
10. Validate permissions server-side.
11. Handle errors properly.
12. Include tests.
13. Include loading/error states.
14. Maintain auditability.
15. Maintain database integrity.
16. Document important business logic.

---

# 120. IMPLEMENTATION ORDER FOR THE CODING AGENT

Do NOT attempt to generate the entire application as one giant code response.

Proceed sequentially:

```text
STEP 1
Show complete architecture.

STEP 2
Show complete folder structure.

STEP 3
Design PostgreSQL ER model.

STEP 4
Generate SQLAlchemy models.

STEP 5
Generate Alembic migration.

STEP 6
Build Authentication + RBAC.

STEP 7
Build Organization + Employee module.

STEP 8
Build Appraisal Cycle.

STEP 9
Build KPA Library.

STEP 10
Build Employee KPA Assignment.

STEP 11
Build Monthly Target and Achievement.

STEP 12
Build Evidence Repository.

STEP 13
Build Evidence Versioning.

STEP 14
Build Verification workflow.

STEP 15
Build Monthly Review.

STEP 16
Build Annual Appraisal.

STEP 17
Build Dashboard.

STEP 18
Build Reports.

STEP 19
Build Audit Trail.

STEP 20
Build Notifications.

STEP 21
Build Administration.

STEP 22
Implement testing.

STEP 23
Dockerize.

STEP 24
Provide production deployment instructions.
```

At each step:

```text
Generate actual files.
Mention file paths.
Explain installation commands.
Provide database migration commands.
Provide testing commands.
Check integration with previous modules.
```

Do not redesign previously completed modules unnecessarily.

---

# 121. FIRST EXECUTION INSTRUCTION

Start development now.

First produce:

```text
1. Final system architecture
2. Complete frontend/backend folder structure
3. PostgreSQL ERD
4. Complete database table relationships
5. API module architecture
6. RBAC architecture
7. Evidence workflow architecture
8. Monthly/Annual appraisal workflow
9. Development sequence
```

Then begin implementation with:

```text
Authentication
+
Organization Master
+
Employee Master
+
Appraisal Cycle
```

Do not skip directly to UI mockups.

Build the actual application incrementally and ensure each module is functional before proceeding to the next module.

# END OF MASTER DEVELOPMENT PROMPT