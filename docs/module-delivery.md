# Business-flow implementation

## Working end to end

1. Administrator creates KPA definitions with a unit and evidence requirement.
2. Administrator creates business roles and maps KPAs to them.
3. Dated employee role assignments, optionally associated with a project, generate KPA plans automatically in the same transaction.
4. Administrator creates an appraisal cycle and enters targets manually or downloads a populated Excel planning sheet, uploads it, validates, previews and confirms.
5. The cycle is opened. Employees sign in with their SAIL personal number, enter actual achievement during open periods and upload evidence against the KPA/month.
6. Targets, actuals and evidence changes appear in KPA History. Annual consolidation uses each unit's Sum, Average or Latest rule. Reports download as CSV, Excel or PDF.

New mappings add missing plans to current and future assignments. Existing plans retain KPA/unit snapshots. Deactivating a directory entry or mapping prevents new automatic assignments; it does not delete historical plans. Employee-role edits allow an end-date change; role/project transfers require a new dated assignment. Overlapping assignments for the same employee/role/project are rejected.

## Access and storage

- `performance.manage` with organization scope is granted to System Administrator by the migration. Business roles do not affect security grants.
- Every performance list, detail, update, export and evidence download scopes by organization and, for nonadministrators, the authenticated employee ID. User-provided employee or plan IDs cannot broaden scope.
- Self-scoped employee accounts cannot access administrative foundation APIs. Employee accounts cannot be provisioned with organization scope.
- Evidence is persisted in PostgreSQL, size-limited to 10 MB, with a content hash and metadata. Downloads require authorization and use attachment responses. Evidence upload does not finalize or verify achievement.
- Imports are limited, validated on the server, and bound to the user, organization, contents and current record versions by an expiring preview token. Confirmed target batches save atomically.
- Existing audit records and separate performance history record changes. Runtime database grants do not allow changing history rows.

## Organization designer

Configurable level types, draft versions, nodes, drag/drop reparenting with confirmation, positions, employee position assignments and separate reporting relationships are available. Version changes are audited. Submit, approve and publish transitions preserve immutable published snapshots. Historical date filtering, zoom, full screen and subtree collapse are supported. Exports use the full selected hierarchy, not the viewport: SVG and PNG charts, PDF node register, CSV node register and Excel nodes/positions/assignments/reporting sheets.

Published reporting/reviewing relationships become effective by date and are resolved separately from employee identity. Editing personal details does not clear officers. Legacy employee organization master records remain separate from versioned structure snapshots.

## Remaining extensions from the longer module briefs

- Organization spreadsheet import, configurable paper sizes, graphical PDF tiling, and a unified organization-master/structure-node migration.
- Evidence URL references, deletion/retention controls, verification and formal monthly/annual approval workflows.
- Project master customization screens, project transfer/release UI, and project-specific dashboards. Project assignments can be created and viewed; the backend also supports dated revisions/releases.
- Granular nonadmin officer review permissions and advanced analytics charts. The current performance API intentionally limits nonadministrators to their own records.
- Additional system-wide policy settings and notifications are not presented as completed screens.

These extensions are not prerequisites for the implemented role-to-KPA, monthly target, employee achievement and file evidence flow.

## Deployment

Run Alembic migrations using the schema owner. Apply runtime SELECT/INSERT/UPDATE grants to new module tables, then revoke UPDATE on `performance_history`, `employee_project_assignment_history` and `organization_change_requests`, as for `audit_logs`. The local setup script includes those revocations. Install the updated dependency lock file and restart the backend. Existing credentials are unchanged.

The migration creates the tables, administrator permissions, default measurement units and project masters. Fresh organizations added later can receive defaults by running the idempotent `app.services.performance_seed.initialize` initializer with an administrator maintenance session.
