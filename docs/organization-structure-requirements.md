# ADDITIONAL MODULE — ORGANIZATION STRUCTURE DESIGNER & DOWNLOAD

Add a complete **Organization Structure Designer** module to the KPA Evidence Management System.

The system must allow authorized administrators to **create, edit, visualize, maintain, version, import, export and download the complete organizational hierarchy**.

The organization structure must also control employee hierarchy, Reporting Officer relationships, Reviewing Officer relationships, KPA visibility, approval routing and dashboard/report access.

---

# 122. ORGANIZATION STRUCTURE MODULE

Add sidebar menu:

```text
Organization Structure
    ├── Organization Chart
    ├── Structure Designer
    ├── Units / Plants
    ├── Departments
    ├── Sections
    ├── Positions
    ├── Reporting Hierarchy
    ├── Structure History
    └── Import / Export
```

Only authorized users can modify the structure.

Employees may be given read-only access to the published organization chart.

---

# 123. ORGANIZATION HIERARCHY

Do NOT hard-code a fixed number of organizational levels.

The application must support a configurable hierarchy such as:

```text
Organization
    ↓
Business Unit
    ↓
Plant / Location
    ↓
Division
    ↓
Department
    ↓
Section
    ↓
Sub-Section
    ↓
Team
    ↓
Position
    ↓
Employee
```

For example:

```text
SAIL
│
└── Rourkela Steel Plant
    │
    ├── Projects
    │   │
    │   ├── Project Planning & Monitoring
    │   │   ├── Head – PPM
    │   │   ├── Sr. Manager
    │   │   └── Manager
    │   │
    │   ├── Coke Oven Projects
    │   └── Blast Furnace Projects
    │
    ├── Finance
    ├── Personnel
    ├── Safety
    └── Materials Management
```

These names are examples only.

The organization must be able to configure its own hierarchy.

---

# 124. ORGANIZATION STRUCTURE DESIGNER

Develop a graphical organization structure designer.

The screen should contain:

```text
--------------------------------------------------------------
Organization Structure                     [Edit] [Download]
--------------------------------------------------------------

Search Employee / Department     FY/Effective Date: [Current ▼]

[+] Add Node       [Expand All]       [Collapse All]

                        Organization
                             │
             ┌───────────────┼───────────────┐
             │               │               │
          Plant A          Plant B         Corporate
             │
        Department
             │
        ┌────┴────┐
        │         │
     Section A  Section B
        │
      Manager
        │
   ┌────┴─────┐
 Employee A Employee B
```

The organization chart must be interactive.

---

# 125. ORGANIZATION NODE

Every organization node should support:

```text
Node ID
Node Code
Node Name
Node Type

Parent Node

Organization
Business Unit
Plant
Division
Department
Section
Sub-Section
Team

Head of Node
Position
Employee

Effective From
Effective To

Display Order

Active / Inactive

Description
```

Use a generic tree architecture so additional hierarchy types can be created later.

---

# 126. CONFIGURABLE ORGANIZATION LEVELS

Create:

```text
organization_level_types
```

Fields:

```text
ID
Name
Code
Level Order
Icon
Description
Is Active
```

Administrator may define:

```text
Level 1 – Organization
Level 2 – Plant
Level 3 – Department
Level 4 – Section
Level 5 – Team
```

Another organization may configure:

```text
Company
Region
Zone
Branch
Department
Team
```

Therefore hierarchy names must not be permanently hard-coded.

---

# 127. DRAG-AND-DROP STRUCTURE DESIGNER

Allow authorized administrators to reorganize the structure through drag-and-drop.

Example:

```text
Projects
│
├── PPM
├── Coke Oven
└── Blast Furnace
```

Admin can drag:

```text
Coke Oven
```

to another permitted parent.

Before saving show:

```text
Move "Coke Oven Projects"

From:
Projects

To:
Major Projects

Effective From:
[ Date ]

Reason:
[____________________________]

                [Cancel] [Confirm Move]
```

Every structural change must be audited.

---

# 128. ADD ORGANIZATION NODE

Button:

```text
+ Add Node
```

Open form:

```text
Node Type *
Node Code *
Node Name *

Parent Node *

Head of Unit
Position

Effective From *

Description

Display Order

Status
```

Buttons:

```text
Cancel
Save Draft
Save & Publish
```

---

# 129. EMPLOYEE POSITION IN ORGANIZATION CHART

Organization chart should optionally display employees.

Example:

```text
Project Planning & Monitoring
           │
      Head of PPM
           │
     Rajesh Kumar
           │
     ┌─────┴─────┐
     │           │
Sr. Manager    Manager
     │
Vivek Kumar
```

Employee card may display:

```text
Employee Photograph
Employee Name
Employee ID
Designation
Department
Position
Reporting Officer
```

Visibility of personal details must depend on permissions.

---

# 130. POSITION-BASED ORGANIZATION DESIGN

Separate:

```text
Employee
```

from:

```text
Position
```

This is important.

Example:

```text
Position:
Head – Project Planning

Current Employee:
Employee A
```

When Employee A transfers, the position continues to exist.

Therefore create:

```text
positions
position_assignments
```

---

# 131. POSITION MASTER

Fields:

```text
Position ID
Position Code
Position Name

Organization Node

Designation
Grade

Reports To Position

Position Type

Sanctioned Strength

Status

Effective From
Effective To
```

Position Type examples:

```text
Head
Managerial
Executive
Supervisor
Staff
Contractual
Other
```

---

# 132. POSITION ASSIGNMENT

Store:

```text
Position
Employee

Effective From
Effective To

Assignment Type

Primary / Additional Charge

Order / Reference Number

Remarks
```

This allows the system to maintain historical organization structures.

---

# 133. REPORTING HIERARCHY

Do not assume that organization hierarchy and reporting hierarchy are always identical.

Maintain separately:

```text
Administrative Hierarchy
```

and:

```text
Reporting Hierarchy
```

Example:

```text
Employee
   ↓
Reporting Officer
   ↓
Reviewing Officer
   ↓
Department Head
```

This reporting hierarchy shall drive KPA workflows.

---

# 134. MATRIX REPORTING

Support optional matrix reporting.

An employee may have:

```text
Primary Reporting Officer
Functional Reporting Officer
Project Reporting Officer
Reviewing Officer
```

Each relationship must have:

```text
Relationship Type
Effective From
Effective To
```

---

# 135. ORGANIZATION CHART VIEWS

Provide multiple views.

### Department View

```text
Organization
    ↓
Plant
    ↓
Department
    ↓
Section
```

### Employee View

```text
Department
    ↓
Department Head
    ↓
Managers
    ↓
Employees
```

### Reporting View

```text
Reviewing Officer
      ↓
Reporting Officer
      ↓
Employees
```

### Position View

```text
Department
    ↓
Positions
    ↓
Assigned Employees
```

---

# 136. ORGANIZATION CHART CONTROLS

Provide:

```text
Zoom In
Zoom Out
Fit to Screen
Center
Expand All
Collapse All
Expand Level
Fullscreen
Search
Reset
```

Allow expanding/collapsing individual nodes.

---

# 137. ORGANIZATION SEARCH

Search by:

```text
Employee Name
Employee ID
Position
Designation
Department
Section
Plant
Node Code
```

When a result is selected:

```text
Automatically expand hierarchy
↓
Navigate to node
↓
Highlight selected node
```

---

# 138. ORGANIZATION STRUCTURE FILTERS

Provide:

```text
Organization
Plant
Department
Section
Node Type
Position
Employee
Status
Effective Date
```

The Effective Date filter is important for historical structure.

---

# 139. HISTORICAL ORGANIZATION STRUCTURE

The application must allow users with permission to view the structure as it existed on a previous date.

Example:

```text
Organization Structure As On:

[ 01-Apr-2026 ]
```

The application reconstructs the hierarchy using effective dates.

This is required so historical KPA/appraisal records remain understandable after transfers or restructuring.

---

# 140. ORGANIZATION STRUCTURE VERSIONING

Maintain organization structure versions.

Example:

```text
Version 1
Effective 01-Apr-2026

Version 2
Effective 01-Jul-2026

Version 3
Effective 01-Oct-2026
```

Store:

```text
Version Number
Effective Date
Created By
Approved By
Published At
Reason for Change
Status
```

Statuses:

```text
Draft
Pending Approval
Published
Superseded
Archived
```

---

# 141. STRUCTURE CHANGE WORKFLOW

For controlled organizations support:

```text
Administrator proposes change
        ↓
Draft Structure
        ↓
Authorized Officer Reviews
        ↓
Approve / Return
        ↓
Publish
        ↓
Previous Version Preserved
```

Allow organizations to disable approval workflow if not required.

---

# 142. DOWNLOAD ORGANIZATION STRUCTURE

This is mandatory.

Provide button:

```text
Download ▼
```

Options:

```text
PDF
PNG
SVG
Excel
CSV
```

Where technically appropriate also support:

```text
Print
```

---

# 143. DOWNLOAD ORGANIZATION CHART AS PDF

PDF output should include:

```text
Organization Logo

Organization Name

Title:
Organization Structure

Effective Date

Generated Date

Generated By

Organization Chart

Page Number
```

For large structures support:

```text
A4
A3
A2
A1
Landscape
Portrait
Fit to Page
Multi-page
```

Large charts must remain readable.

Prefer vector output for lines/text where practical.

---

# 144. DOWNLOAD ORGANIZATION CHART AS PNG

Allow:

```text
Current View
Selected Department
Complete Structure
```

Options:

```text
Standard Resolution
High Resolution
```

The PNG must include the complete selected hierarchy, not only the currently visible browser viewport.

---

# 145. DOWNLOAD AS SVG

SVG is strongly recommended for organization charts.

Benefits:

```text
Vector quality
Infinite zoom
High-quality printing
Editable in compatible design applications
```

SVG export should preserve:

```text
Nodes
Text
Connections
Hierarchy
```

---

# 146. DOWNLOAD AS EXCEL

Excel should represent organizational structure in tabular format.

Columns:

```text
Node Code
Node Name
Node Type
Parent Node Code
Parent Node Name
Hierarchy Level
Plant
Department
Section
Position Code
Position
Employee ID
Employee Name
Designation
Reporting Officer
Reviewing Officer
Effective From
Effective To
Status
```

---

# 147. ORGANIZATION STRUCTURE EXCEL TEMPLATE

Provide:

```text
Download Import Template
```

Template columns:

```text
Node Code *
Node Name *
Node Type *
Parent Node Code

Position Code
Position Name

Employee ID

Reporting Officer Employee ID

Reviewing Officer Employee ID

Effective From *
Effective To

Status
```

---

# 148. BULK ORGANIZATION IMPORT

Workflow:

```text
Download Template
        ↓
Populate Excel
        ↓
Upload
        ↓
Validate
        ↓
Preview Structure
        ↓
Display Errors
        ↓
Confirm
        ↓
Create Draft Structure
        ↓
Publish
```

Never directly publish imported organizational data without validation.

---

# 149. IMPORT VALIDATION

Validate:

```text
Duplicate Node Code
Invalid Parent
Circular Hierarchy
Missing Employee
Duplicate Employee Assignment
Invalid Reporting Officer
Invalid Effective Date
Invalid Node Type
Invalid Position
Self Reporting
Invalid Reporting Chain
```

---

# 150. CIRCULAR HIERARCHY PROTECTION

Never permit:

```text
Department A
    ↓
Department B
    ↓
Department A
```

Similarly never permit:

```text
Employee A reports to Employee B
Employee B reports to Employee A
```

Backend must detect hierarchy cycles before saving.

---

# 151. ORGANIZATION STRUCTURE DATABASE

Add tables:

```text
organization_level_types

organization_nodes

organization_structure_versions

organization_node_versions

positions

position_assignments

employee_reporting_relationships

organization_change_requests
```

---

# 152. ORGANIZATION NODE TABLE

Example:

```text
organization_nodes

id
organization_id
node_code
node_name
node_type_id

parent_node_id

description

display_order

effective_from
effective_to

is_active

created_at
created_by
updated_at
updated_by
```

Use self-referencing foreign key:

```text
parent_node_id
      ↓
organization_nodes.id
```

---

# 153. POSITION TABLE

```text
positions

id
position_code
position_name

organization_node_id

designation_id
grade_id

reports_to_position_id

position_type

sanctioned_strength

effective_from
effective_to

is_active
```

---

# 154. POSITION ASSIGNMENT TABLE

```text
position_assignments

id

position_id
employee_id

assignment_type

effective_from
effective_to

order_reference
remarks

created_at
created_by
```

---

# 155. REPORTING RELATIONSHIP TABLE

```text
employee_reporting_relationships

id

employee_id
manager_employee_id

relationship_type

effective_from
effective_to

is_primary

created_at
created_by
```

Relationship types:

```text
REPORTING_OFFICER
REVIEWING_OFFICER
FUNCTIONAL_MANAGER
PROJECT_MANAGER
DEPARTMENT_HEAD
```

---

# 156. ORGANIZATION STRUCTURE API

Create APIs such as:

```text
GET    /api/v1/organization-structure

GET    /api/v1/organization-structure/tree

GET    /api/v1/organization-structure/tree?as_of=2026-10-01

POST   /api/v1/organization-nodes

PUT    /api/v1/organization-nodes/{id}

POST   /api/v1/organization-nodes/{id}/move

GET    /api/v1/organization-nodes/{id}/children

GET    /api/v1/organization-nodes/{id}/employees

GET    /api/v1/organization-structure/search

POST   /api/v1/organization-structure/import

POST   /api/v1/organization-structure/validate

POST   /api/v1/organization-structure/publish

GET    /api/v1/organization-structure/export/pdf

GET    /api/v1/organization-structure/export/excel

GET    /api/v1/organization-structure/export/png

GET    /api/v1/organization-structure/export/svg
```

---

# 157. FRONTEND COMPONENTS

Create reusable React components:

```text
OrganizationTree
OrganizationNode
OrganizationNodeCard
OrganizationToolbar
OrganizationSearch
OrganizationFilters

StructureDesigner
StructureEditor

PositionCard
EmployeeOrgCard

ReportingTree

StructureVersionSelector
EffectiveDateSelector

OrgImportWizard
OrgExportDialog

MoveNodeDialog
AddNodeDialog
EditNodeDialog
```

Use an appropriate React tree/graph library or implement the hierarchy using a maintainable visualization layer.

The library must support:

```text
Large trees
Zoom
Pan
Expand/Collapse
Custom nodes
Search highlighting
Export
Responsive rendering
```

---

# 158. ORGANIZATION STRUCTURE SCREEN

Design the screen approximately as:

```text
┌──────────────────────────────────────────────────────────────────────┐
│ ORGANIZATION STRUCTURE                                               │
│                                                                      │
│ [Search...] [As On: 04-Oct-2026]      [+ Add] [Edit] [Download ▼]  │
├──────────────────────────────────────────────────────────────────────┤
│                                                                      │
│               ┌──────────────────────────┐                           │
│               │      ORGANIZATION        │                           │
│               └────────────┬─────────────┘                           │
│                            │                                         │
│            ┌───────────────┼───────────────┐                         │
│            │               │               │                         │
│        ┌───▼────┐      ┌───▼────┐      ┌───▼────┐                  │
│        │Plant A │      │Plant B │      │Corporate│                  │
│        └───┬────┘      └────────┘      └────────┘                  │
│            │                                                         │
│      ┌─────┴─────────┐                                               │
│      │               │                                               │
│ ┌────▼─────┐    ┌────▼─────┐                                        │
│ │ Projects │    │ Finance  │                                        │
│ └────┬─────┘    └──────────┘                                        │
│      │                                                               │
│ ┌────▼──────────────────────┐                                        │
│ │ Project Planning &       │                                        │
│ │ Monitoring               │                                        │
│ └───────────┬───────────────┘                                        │
│             │                                                        │
│        Employee / Position                                          │
│                                                                      │
├──────────────────────────────────────────────────────────────────────┤
│ [-] [+] [Fit] [Expand All] [Collapse All] [Fullscreen]              │
└──────────────────────────────────────────────────────────────────────┘
```

---

# 159. DOWNLOAD DIALOG

Clicking:

```text
Download
```

opens:

```text
Download Organization Structure

Scope:
○ Complete Organization
○ Current Branch
○ Current Department
○ Current View

View:
○ Department Structure
○ Position Structure
○ Employee Structure
○ Reporting Structure

Format:
○ PDF
○ PNG
○ SVG
○ Excel
○ CSV

Effective Date:
[04-Oct-2026]

Include:
☑ Employee Name
☑ Employee ID
☑ Designation
☑ Position
☐ Photograph
☑ Reporting Lines

PDF Page Size:
[A3 ▼]

Orientation:
[Landscape ▼]

                     [Cancel] [Download]
```

---

# 160. ORGANIZATION STRUCTURE & KPA INTEGRATION

Organization structure must not be an isolated diagram.

It must control application behavior.

Example:

```text
Organization Structure
        ↓
Employee Position
        ↓
Reporting Officer
        ↓
KPA Assignment
        ↓
Monthly Submission
        ↓
Evidence Verification
        ↓
Annual Appraisal
```

If employee A reports to manager B, manager B should automatically receive the appropriate KPA verification/review tasks, subject to configured workflow.

---

# 161. EMPLOYEE TRANSFER

When transferring an employee:

```text
Employee
Current Department
Current Position

Transfer To:
New Department
New Position

New Reporting Officer
New Reviewing Officer

Effective Date

Order Reference
Reason
```

The system must preserve the old assignment.

Never overwrite historical organization/appraisal relationships.

---

# 162. EFFECT OF TRANSFER ON KPA

When an employee is transferred during an appraisal year, show administrator options such as:

```text
○ Continue existing KPA
○ Close existing KPA and assign new KPA
○ Transfer selected KPAs
○ Create revised KPA plan
```

Preserve all evidence collected before transfer.

Never detach historical evidence from its original KPA.

---

# 163. VACANT POSITIONS

Organization structure must support vacant positions.

Example:

```text
Manager – Project Planning

Status:
VACANT
```

This is why positions must exist independently from employees.

---

# 164. ADDITIONAL CHARGE

Support an employee holding multiple positions.

Example:

```text
Primary:
Sr. Manager – Projects

Additional Charge:
Head – Planning
```

Display this correctly in organization chart.

---

# 165. SANCTIONED VS ACTUAL STRENGTH

At each organizational node show, where authorized:

```text
Sanctioned Strength: 25
Actual Strength:     22
Vacancy:              3
```

Provide reports for:

```text
Department
Section
Position
Grade
Designation
```

---

# 166. ORGANIZATION STRUCTURE ANALYTICS

Provide cards:

```text
Total Employees
Total Departments
Total Sections
Total Positions
Filled Positions
Vacant Positions
```

Optional charts:

```text
Department-wise Manpower
Grade Distribution
Designation Distribution
Vacancy Analysis
```

---

# 167. ORGANIZATION STRUCTURE PERMISSIONS

Add permissions:

```text
org_structure.view
org_structure.create
org_structure.edit
org_structure.move
org_structure.publish

org_structure.history

org_structure.import
org_structure.export

position.view
position.create
position.edit

reporting_structure.view
reporting_structure.edit
```

Every backend endpoint must verify these permissions.

---

# 168. ORGANIZATION STRUCTURE AUDIT

Audit:

```text
Node Created
Node Renamed
Node Moved
Node Deactivated

Department Created
Section Created

Position Created
Position Changed

Employee Assigned
Employee Transferred

Reporting Officer Changed
Reviewing Officer Changed

Structure Imported
Structure Published
Structure Exported
```

Store old and new values.

---

# 169. IMPORTANT ARCHITECTURAL RULE

Do NOT model organization structure only using fields such as:

```text
employee.department_id
employee.section_id
employee.reporting_officer_id
```

Those fields alone are insufficient for historical and enterprise organization management.

Use:

```text
Organization Nodes
+
Positions
+
Position Assignments
+
Reporting Relationships
+
Effective Dates
+
Structure Versions
```

The employee record may contain current values for fast retrieval, but historical truth must be maintained in assignment/history tables.

---

# 170. FINAL EXPECTED WORKFLOW

The completed organization module shall support:

```text
Create Organization
        ↓
Define Organization Levels
        ↓
Create Plant / Unit
        ↓
Create Departments
        ↓
Create Sections
        ↓
Create Positions
        ↓
Define Reporting Positions
        ↓
Assign Employees
        ↓
Define Reporting / Reviewing Officers
        ↓
Preview Organization Chart
        ↓
Validate Structure
        ↓
Publish Structure
        ↓
Use Structure for KPA Workflow
        ↓
Download Organization Structure
        ↓
PDF / PNG / SVG / Excel / CSV
```

The complete organization hierarchy must remain searchable, auditable, version-controlled and historically reconstructable.

# END OF ORGANIZATION STRUCTURE MODULE