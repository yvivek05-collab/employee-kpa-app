# Organization and project implementation design

The two added briefs are retained beside this document. Existing employee fields and records remain intact. No project is an organization-tree node.

Organization structure uses full version snapshots with normalized level types, node versions, positions, dated position assignments and separate dated reporting relationships. Drafts can be edited; submission, return, approval and publication are explicit transitions. Publication freezes all rows. Historical queries choose the latest published version effective on the requested date. Reorganization creates a new draft from the prior version. Each mutation and export is audited. Current dated reporting relationships participate in employee visibility; project membership never grants organization-wide employee access.

Projects use independent category/status/role masters, project records, dated assignment revisions and immutable change events. Both employee-side and project-side assignment use one service. Allocations are indicative by default; an optional organization cap is enforced across overlapping assignment dates. Transfers/changes close the preceding interval and create a new revision. Closed projects cannot accept assignments.

The chart uses an accessible SVG/tree view with zoom, pan, collapse, search and explicit move dialogs. CSV/XLSX/PDF/PNG/SVG exports use the same authorized snapshot as the screen. Imported files are validated into drafts only, with preview tokens bound to user and file.

KPA/evidence/monthly/annual modules do not exist yet. Their requested project linkage and hierarchy-driven workflow integration are explicit subsequent dependencies; no fake metrics or orphan foreign keys are introduced. See module-delivery.md for implemented capabilities and remaining requirements.
