# ADDITIONAL MODULE — PROJECT MASTER & EMPLOYEE PROJECT ASSIGNMENT

Add a complete **Project Master and Project Assignment** module.

The application must allow authorized users to create projects and assign employees, KPAs, monthly achievements and evidence to projects.

Project assignment shall be **optional** because some KPAs may be departmental/general KPAs rather than project-specific.

---

# 171. PROJECT MASTER

Add menu:

```text id="2p3pjj"
Projects
    ├── Project Master
    ├── Employee Project Assignment
    ├── Project Team
    ├── Project-wise KPA
    └── Project Performance
```

Project Master fields:

```text id="bttjpd"
Project ID
Project Code *
Project Name *

Project Short Name

Project Description

Project Category
Project Type

Organization
Plant / Unit
Department

Project Manager
Project Head

Start Date
Planned Completion Date
Actual Completion Date

Project Status

Project Value
Currency

Customer / Internal Department

Contractor / Agency – Optional

Priority

Remarks

Active / Inactive
```

Project Code must be unique.

---

# 172. PROJECT STATUS

Support configurable statuses such as:

```text id="17i8fo"
Planning
Tendering
Awarded
Ongoing
Commissioning
Completed
On Hold
Closed
Cancelled
```

Do not permanently hard-code the statuses.

---

# 173. EMPLOYEE PROJECT ASSIGNMENT

An employee can be assigned to:

```text id="m7o7mk"
One Project
or
Multiple Projects
```

Example:

```text id="hjy1fd"
Employee: Vivek Kumar Yadav

Assigned Projects

Project A – Coke Oven Project
Role: Planning & Monitoring
Allocation: 50%

Project B – Water Treatment Plant
Role: Project Coordinator
Allocation: 30%

Project C – CDCP
Role: Planning
Allocation: 20%
```

---

# 174. PROJECT ASSIGNMENT FIELDS

Store:

```text id="u57h3c"
Employee
Project

Project Role

Project Responsibility

Allocation %

Effective From
Effective To

Primary Project – Yes/No

Reporting Officer for Project

Project Manager

Remarks

Status
```

Validate allocation based on configurable organizational rules.

Do NOT always force total allocation to 100%, because organizations may use project allocation only as indicative information.

---

# 175. PROJECT ROLES

Create configurable Project Role Master.

Examples:

```text id="fhylax"
Project Head
Project Manager
Planning Manager
Project Coordinator
Site Engineer
Safety Officer
Quality Engineer
Contracts Engineer
Finance Representative
Team Member
Reviewer
Other
```

Admin can create additional roles.

---

# 176. PROJECT TEAM WINDOW

Each project should have a team screen.

Example:

```text id="gt3h8g"
PROJECT: Coke Oven Battery Project

Project Head:        Employee A
Project Manager:     Employee B

----------------------------------------------------
Employee       Role                    Allocation
----------------------------------------------------
Employee A     Project Head               30%
Employee B     Project Manager            70%
Employee C     Planning Manager           50%
Employee D     Site Engineer             100%
Employee E     Safety Officer             40%
----------------------------------------------------

                         [+ Assign Employee]
```

---

# 177. PROJECT LINKAGE DURING KPA ASSIGNMENT

When assigning a KPA to an employee, provide:

```text id="6e08yn"
KPA Assignment

Employee *
Appraisal Cycle *
KPA *

KPA Scope *
○ General / Departmental
○ Project Specific
○ Multiple Projects
```

If `Project Specific` is selected:

```text id="sgtkyg"
Project Name *
[Select Project ▼]
```

If `Multiple Projects` is selected:

```text id="62bzt4"
Select Projects

☑ Coke Oven Project
☑ CDCP Project
☐ WTP Project
☐ Blast Furnace Project
```

---

# 178. PROJECT-SPECIFIC KPA

Example:

```text id="37wjmo"
Employee:
Vivek Kumar Yadav

KPA:
Project Planning & Monitoring

Weightage:
25%

Scope:
Project Specific

Project:
Coke Oven Project

Target:
Monthly Progress Monitoring & Reporting

Evidence Required:
Yes
```

---

# 179. SAME KPA FOR MULTIPLE PROJECTS

The system must support the same KPA against different projects.

Example:

```text id="0p6gwh"
Project Planning & Monitoring

├── Coke Oven Project
│     Target: 95%
│
├── CDCP Project
│     Target: 90%
│
└── WTP Project
      Target: 100%
```

These must remain separately measurable if configured that way.

---

# 180. MONTHLY KPA UPDATE WITH PROJECT

Modify Monthly KPA Update screen.

Top selectors:

```text id="t66r8x"
Employee
Appraisal Cycle
Month
Project
```

Project dropdown options:

```text id="a6jckb"
All Projects
General / Non-Project
Coke Oven Project
CDCP Project
WTP Project
...
```

Selecting a project filters the relevant KPAs.

---

# 181. MONTHLY ACHIEVEMENT PROJECT LINK

Store project reference against monthly achievement where applicable.

Relationship:

```text id="kt9rls"
Employee
   ↓
Employee KPA
   ↓
Project
   ↓
Month
   ↓
Target
   ↓
Achievement
   ↓
Evidence
```

---

# 182. EVIDENCE PROJECT LINKAGE

Modify Add Evidence window.

Fields:

```text id="oc6tpn"
Employee *

Appraisal Cycle *

Month *

KPA *

Project
[Select Project ▼]

Evidence Type *

Evidence Title *

Description

Achievement Supported

Evidence Date

Upload File
```

Project shall automatically populate when evidence is added from a project-specific KPA.

---

# 183. PROJECT-WISE EVIDENCE REPOSITORY

Allow filters:

```text id="x6vh3f"
Project
Employee
KPA
Month
Evidence Type
Verification Status
```

Example hierarchy:

```text id="flfl2h"
Coke Oven Project
   ↓
Employee
   ↓
KPA
   ↓
Month
   ↓
Evidence
```

---

# 184. PROJECT DASHBOARD

Each project should have a dashboard.

Show:

```text id="lfhhw7"
Project Name

Project Manager

Project Status

Team Members

Employees with Project KPAs

Total Project KPAs

Monthly Submissions

Evidence Uploaded

Verified Evidence

Pending Verification

Average KPA Achievement
```

---

# 185. PROJECT-WISE PERFORMANCE

Provide project-wise employee performance view:

```text id="3i2w7s"
PROJECT: Coke Oven Project

Employee        KPA               Weight   Achievement
-------------------------------------------------------
Employee A      Planning            20%       96%
Employee B      Execution           25%       91%
Employee C      Safety              15%      100%
Employee D      Quality             20%       95%
```

Provide drill-down to supporting evidence where authorized.

---

# 186. EMPLOYEE DASHBOARD — PROJECT VIEW

Employee dashboard should provide:

```text id="sw9gvl"
My Projects
```

Example:

```text id="pbhfg1"
┌──────────────────────┐
│ Coke Oven Project    │
│ Role: Planning       │
│ KPA Achievement: 96% │
│ Evidence: 24         │
└──────────────────────┘

┌──────────────────────┐
│ CDCP Project         │
│ Role: Coordinator    │
│ KPA Achievement: 91% │
│ Evidence: 17         │
└──────────────────────┘
```

Clicking the card opens project-specific KPA/evidence details.

---

# 187. PROJECT ASSIGNMENT FROM EMPLOYEE MASTER

Employee profile should contain tabs:

```text id="olc4ae"
Profile
Organization
Projects
KPA
Evidence
Appraisal
History
```

`Projects` tab displays:

```text id="1et7md"
Project
Project Role
Allocation
Project Manager
From
To
Status
```

Provide:

```text id="d4h6r4"
+ Assign Project
```

subject to permission.

---

# 188. PROJECT ASSIGNMENT FROM PROJECT MASTER

Support assignment in both directions.

From Employee:

```text id="c15q1y"
Employee
   ↓
Assign Project
```

and from Project:

```text id="iw0wwl"
Project
   ↓
Add Team Member
```

Both operations must create the same backend assignment entity.

Do not create duplicate business logic.

---

# 189. PROJECT HISTORY

Maintain employee project-assignment history.

Never overwrite previous project assignments.

Example:

```text id="wqw0ny"
Employee: Employee A

Project A
01-Apr-2026 → 30-Jun-2026

Project B
01-Jul-2026 → Present
```

---

# 190. PROJECT TRANSFER / RELEASE

Provide actions:

```text id="yppwzn"
Transfer
Release from Project
Extend Assignment
Change Role
Change Allocation
```

Each action requires:

```text id="9g72y5"
Effective Date
Reason
Changed By
```

Maintain audit history.

---

# 191. PROJECT + ORGANIZATION STRUCTURE

Do not force projects to become organization-tree nodes.

Maintain them as a separate business dimension.

Correct architecture:

```text id="tyf96n"
                    Organization
                         │
              ┌──────────┴──────────┐
              │                     │
          Department             Projects
              │                     │
          Employees ────────────────┘
              │
             KPA
              │
        Monthly Achievement
              │
           Evidence
```

An employee belongs to an organizational hierarchy but may simultaneously work on multiple projects.

---

# 192. DATABASE TABLES

Add:

```text id="8oxsq4"
project_categories

project_statuses

projects

project_roles

employee_project_assignments

employee_project_assignment_history

employee_kpa_projects
```

---

# 193. PROJECT TABLE

Example:

```text id="z5u78p"
projects

id
project_code
project_name
short_name

description

project_category_id
project_status_id

organization_id
plant_id
department_id

project_head_employee_id
project_manager_employee_id

start_date
planned_completion_date
actual_completion_date

project_value
currency

priority

is_active

created_at
created_by
updated_at
updated_by
```

---

# 194. EMPLOYEE PROJECT ASSIGNMENT TABLE

```text id="zkq50c"
employee_project_assignments

id

employee_id
project_id

project_role_id

responsibility

allocation_percentage

primary_project

project_reporting_officer_id

effective_from
effective_to

status

remarks

created_at
created_by
updated_at
updated_by
```

Add indexes for:

```text id="g5n1g2"
employee_id
project_id
employee_id + project_id
effective dates
status
```

---

# 195. KPA-PROJECT RELATIONSHIP

Create:

```text id="ikflsp"
employee_kpa_projects

id

employee_kpa_id
project_id

target
weightage_if_applicable

effective_from
effective_to

created_at
created_by
```

Do not duplicate the entire KPA master merely because it applies to another project.

---

# 196. PROJECT APIs

Add:

```text id="mh2owk"
GET    /api/v1/projects
POST   /api/v1/projects

GET    /api/v1/projects/{id}
PUT    /api/v1/projects/{id}

GET    /api/v1/projects/{id}/team

POST   /api/v1/projects/{id}/employees

PUT    /api/v1/project-assignments/{id}

POST   /api/v1/project-assignments/{id}/release

GET    /api/v1/employees/{id}/projects

POST   /api/v1/employees/{id}/projects

GET    /api/v1/projects/{id}/kpas

GET    /api/v1/projects/{id}/evidence

GET    /api/v1/projects/{id}/performance
```

---

# 197. PROJECT REPORTS

Add reports:

```text id="gvazns"
Project-wise Employee List

Employee-wise Project Assignment

Project Team Report

Project-wise KPA

Project-wise Achievement

Project-wise Evidence

Project-wise Pending Verification

Project-wise Monthly Performance

Project-wise Annual Performance
```

Export:

```text id="44bt97"
Excel
PDF
CSV
```

---

# 198. PROJECT FILTER ACROSS APPLICATION

Where relevant, add:

```text id="06j5pj"
Project
```

as a standard filter.

Applicable modules include:

```text id="h4q8yv"
Dashboard
Monthly KPA
Evidence Repository
Evidence Verification
Monthly Review
Annual Appraisal
Reports
Analytics
```

---

# 199. PROJECT PERMISSIONS

Add:

```text id="knhq3m"
project.view
project.create
project.edit
project.close

project.employee.assign
project.employee.release

project.kpa.assign

project.performance.view

project.report.export
```

Data-level authorization must also be applied.

---

# 200. PROJECT AUDIT TRAIL

Audit:

```text id="mt7bzt"
Project Created
Project Edited
Project Status Changed

Employee Assigned
Employee Released
Project Role Changed
Allocation Changed

KPA Linked to Project
KPA Removed from Project

Project Evidence Added
Project Evidence Verified
```

---

# 201. PROJECT SELECTOR UX

Do not show thousands of projects in a basic dropdown.

Create searchable selector:

```text id="elrvdz"
Search Project...

Project Code | Project Name | Status
```

Support filters:

```text id="ofixej"
Active Projects
My Projects
Department Projects
Completed Projects
All Projects
```

---

# 202. IMPORTANT BUSINESS RULE

Project must remain **optional** at KPA level.

The system must support all three cases:

```text id="h29sqx"
CASE 1
Employee
   ↓
General KPA

CASE 2
Employee
   ↓
KPA
   ↓
Single Project

CASE 3
Employee
   ↓
KPA
   ↓
Multiple Projects
```

Do not force every KPA to have a project.

---

# 203. PROJECT-WISE ANNUAL APPRAISAL

Annual appraisal should allow drill-down:

```text id="dtzmex"
Overall Employee Performance
        ↓
KPA
        ↓
Project
        ↓
Monthly Achievement
        ↓
Evidence
```

Example:

```text id="pk7lvy"
Project Planning & Monitoring – 25%

Coke Oven Project     96%
CDCP Project          92%
WTP Project           98%

Overall KPA           95.3%
```

The aggregation method must be configurable.

Possible methods:

```text id="51jyxp"
Simple Average
Allocation Weighted
Target Weighted
Project Weight Weighted
Manual Consolidation
Custom Formula
```

---

# 204. PROJECT WEIGHTAGE

Optionally allow weightage among projects under the same KPA.

Example:

```text id="n20blh"
KPA: Project Monitoring

Coke Oven        40%
CDCP             35%
WTP              25%

Total           100%
```

This is separate from the employee's overall KPA weightage.

---

# 205. PROJECT ASSIGNMENT UI

Design window:

```text id="2qk5aa"
┌─────────────────────────────────────────────────────────────┐
│ ASSIGN PROJECT TO EMPLOYEE                                 │
├─────────────────────────────────────────────────────────────┤
│ Employee *                                                 │
│ [Vivek Kumar Yadav - EMP001                         ▼]      │
│                                                            │
│ Project *                                                  │
│ [Search / Select Project                            ▼]      │
│                                                            │
│ Project Role *                                             │
│ [Planning & Monitoring                              ▼]      │
│                                                            │
│ Responsibility                                             │
│ [_______________________________________________]           │
│                                                            │
│ Allocation %              Primary Project                  │
│ [50]                      [✓]                              │
│                                                            │
│ Project Reporting Officer                                  │
│ [Select Employee                                    ▼]      │
│                                                            │
│ Effective From             Effective To                    │
│ [01-Apr-2026]              [____________]                  │
│                                                            │
│ Remarks                                                    │
│ [_______________________________________________]           │
│                                                            │
│                          [Cancel] [Assign Project]          │
└─────────────────────────────────────────────────────────────┘
```

---

# 206. FINAL INTEGRATED DATA MODEL

The application architecture should now follow:

```text id="8zd2fc"
                    ORGANIZATION
                         │
               ORGANIZATION STRUCTURE
                         │
                     POSITION
                         │
                      EMPLOYEE
                    /    │     \
                   /     │      \
                  /      │       \
            PROJECT     KPA    REPORTING
               │         │     HIERARCHY
               └────┬────┘
                    │
             MONTHLY TARGET
                    │
             MONTHLY ACHIEVEMENT
                    │
                 EVIDENCE
                    │
              VERIFICATION
                    │
              MONTHLY REVIEW
                    │
             ANNUAL APPRAISAL
                    │
              REPORT / ANALYTICS
```

The database and APIs must preserve the distinction between:

```text id="5l11zu"
Organization Structure
Employee Position
Employee Reporting Relationship
Project Assignment
KPA Assignment
Project-specific KPA
Monthly Achievement
Evidence
Verification
```

Do not merge these concepts into a single table.

# END OF PROJECT MASTER & ASSIGNMENT MODULE