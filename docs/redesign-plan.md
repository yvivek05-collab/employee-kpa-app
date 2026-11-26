# Projects Department redesign

The interface is being rebuilt for the October 2026 specification. Existing PostgreSQL records, employee identities, authentication, evidence bytes and audit trails are retained. No database reset is part of this redesign.

## Audit and implementation mapping

| Requirement | Existing implementation | Change |
|---|---|---|
| Organization tree and history | Versioned structure designer, positions, reporting relationships, exports | Retain and expose under Organisation Management |
| Employees and accounts | Employee CRUD/import, scoped role grants, SAIL login | Retain; extend profile context |
| Projects and membership | Project masters, dated assignments and history | Project/KPA mapping and assignment synchronization |
| KPA library | Definitions, measurement units, role mappings | Workbook preview/confirmation, provenance, per-KPA categories and aggregation |
| Targets and monthly actuals | Versioned targets/actuals and target workbook import | Formal submission, return/resubmit, approval and locking |
| Evidence | Private PostgreSQL files, hash, authenticated downloads | Immutable versions and verification |
| Reporting | Employee monthly/annual CSV/XLSX/PDF | Approved-only reporting, project actuals counted once, dashboard filters |
| Reviews | No formal review entities | Persistent self-assessment, officer comments, finalization |

## Sequence and validation

1. Add backward-compatible schema extensions. Back up the local PostgreSQL database before applying migrations. Compare existing employee, actual and evidence counts afterwards.
2. Build library import and project/role mapping. Preserve source codes/descriptions and store unmapped historical actuals as import provenance, never as employee achievements.
3. Implement transactional monthly submission/approval and immutable approved data. Review permission and project entry permission are independent.
4. Rebuild the application shell, reporting selectors, navigation and operational screens in navy/ivory/blue.
5. Add approved-data dashboards, authoritative project actuals and formal reviews.
6. Run regression tests, workflow/access tests, frontend build and browser verification.

## Calculation impact

Legacy annual consolidation remains available for historical comparison. New review/report calculations use approved records only. Project achievements use a separate authoritative project actual keyed by project, KPA and reporting period, rather than summing employee contributions. Aggregation is configurable per KPA; no appraisal rating formula is invented.

## External input

The specification names `AC_actual_details_2026_10_08_10_59_55.csv.xlsx`; it is not present in the workspace or attached requirements. Original workbook codes, descriptions, April–June historical actuals and the example project mappings must be checked against that file before activation. No KPA codes or historical achievements will be seeded from the examples.
