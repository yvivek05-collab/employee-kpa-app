-- Restricted rights for the application's runtime role (kpa_app).
-- The role cannot change the schema, and cannot alter or delete audit/history rows.
-- Run as a PostgreSQL superuser inside the application database, after migrations.
GRANT CONNECT ON DATABASE kpa TO kpa_app;
GRANT USAGE ON SCHEMA public TO kpa_app;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO kpa_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO kpa_app;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO kpa_app;
REVOKE UPDATE ON audit_logs, performance_history, employee_project_assignment_history, organization_change_requests FROM kpa_app;
-- Audit entries cannot be changed; the sealer may only fill in the hash-chain columns.
GRANT UPDATE (chain_seq, chain_hash, sealed_at) ON audit_logs TO kpa_app;
REVOKE INSERT, UPDATE ON alembic_version FROM kpa_app;
GRANT DELETE ON appraisal_periods, login_attempts TO kpa_app;
-- Saving a draft organisation chart replaces its people, responsibilities, position
-- assignments and reporting lines (published versions are locked by the application).
GRANT DELETE ON hierarchy_people, hierarchy_responsibilities, position_assignments, employee_reporting_relationships TO kpa_app;
-- Removing one role from one user (Users & Roles). Audit history keeps the record.
GRANT DELETE ON user_roles TO kpa_app;
-- Project Monitoring: clearing an approval-process value; Roles & Permissions matrix.
-- Stage history is append-only.
GRANT DELETE ON pm_approval_values, role_permissions TO kpa_app;
-- Contracts, Appendix-2 rows and billing milestones are edited as replaceable lists.
GRANT DELETE ON pm_contracts, pm_appendix_activities, pm_billing_milestones TO kpa_app;
-- S-Curve drafts are re-saved as a whole; Admin may delete a plan; DPR entries are re-saved or deleted.
GRANT DELETE ON pm_scurve_plans, pm_plan_activities, pm_dpr_entries, pm_dpr_actuals, pm_dpr_manpower TO kpa_app;
-- CAPEX plan rows are re-saved as a whole; draft plans can be deleted.
GRANT DELETE ON pm_capex_plans, pm_capex_rows TO kpa_app;
-- NoteSheet drafts / closed NoteSheets, restoring from trash, removing contacts. NoteSheet history is append-only.
GRANT DELETE ON pm_notesheets, pm_notesheet_trash, pm_contacts TO kpa_app;
REVOKE UPDATE ON pm_notesheet_actions FROM kpa_app;
-- Project MM A/T Register: records are archived, never deleted; their change history is append-only.
REVOKE DELETE ON mm_at_records, mm_at_history FROM kpa_app;
REVOKE UPDATE ON mm_at_history FROM kpa_app;
REVOKE UPDATE ON pm_history FROM kpa_app;
-- Reporting-structure, role/authority and annual-target change logs are append-only.
REVOKE UPDATE, DELETE ON reporting_change_logs, authority_changes, annual_kpa_target_history FROM kpa_app;
-- Custom Table Builder: tables, versions, rows and files are never deleted (marked deleted/archived);
-- its audit trail is append-only.
REVOKE DELETE ON custom_tables, custom_table_versions, custom_table_rows, custom_table_files FROM kpa_app;
REVOKE UPDATE, DELETE ON custom_table_audit FROM kpa_app;
-- Role-Based Target Management: master lines, versions, revisions, employee targets, exceptions and
-- uploads are never deleted (lines are deactivated); its audit trail and versions are append-only.
REVOKE DELETE ON role_kpa_targets, role_kpa_target_versions, role_target_revisions, employee_role_targets, employee_target_exceptions, role_target_uploads FROM kpa_app;
REVOKE UPDATE, DELETE ON role_target_audit, role_kpa_target_versions FROM kpa_app;
-- Suite changes 2026-11-19: Safety / Project PPM records are archived, never deleted; their history,
-- the S-Curve Expert Opinions and the KPA target-sheet history are append-only.
REVOKE DELETE ON safety_records, ppm_records, kpa_fy_targets, structure_editors FROM kpa_app;
REVOKE UPDATE, DELETE ON safety_record_history, ppm_record_history, pm_expert_opinions, kpa_fy_target_history FROM kpa_app;
-- Project MM leave nominations are withdrawn, never deleted.
REVOKE DELETE ON mm_delegations, page_visibility FROM kpa_app;
-- LOA / contract documents are kept (marked deleted, never removed).
REVOKE DELETE ON pm_project_documents FROM kpa_app;
-- Summary Indent Progress: rows are archived, never deleted; the update history is append-only.
REVOKE DELETE ON mm_indents, mm_indent_history FROM kpa_app;
REVOKE UPDATE ON mm_indent_history FROM kpa_app;
-- Planning access grants are withdrawn, never deleted.
REVOKE DELETE ON pm_planning_access FROM kpa_app;
-- Project MM revised structure (2026-11-28): registrations, GST Master, Vendor Master and estimate revisions are
-- never deleted (vendors / GST rows are deactivated or withdrawn); the per-project audit trail is append-only.
REVOKE DELETE ON mm_projects, mm_gst_rates, mm_vendors, mm_estimate_revisions, mm_chain_history FROM kpa_app;
REVOKE UPDATE ON mm_chain_history FROM kpa_app;
-- KPA Library complete deletion (2026-11-20, user's decision): deleting a KPA removes the KPA and every
-- record linked to it (services/kpa_purge.py). This overrides the "never deleted" rules above for these
-- tables only, and only that delete uses it. The audit log stays undeletable.
GRANT DELETE ON kpa_definitions, role_kpa_mappings, project_kpa_mappings, employee_kpa_plans, monthly_performance,
  performance_evidence, performance_history, kpa_workflow_events, kpa_target_revisions, kpa_project_actuals,
  kpa_fy_targets, kpa_fy_target_history, annual_kpa_targets, annual_kpa_target_history, annual_kpa_target_documents,
  role_kpa_targets, role_kpa_target_versions, role_target_revisions, employee_role_targets, employee_target_exceptions,
  kpa_pm_projects, project_kpa_links, project_kpa_targets, project_kpa_target_history
  TO kpa_app;
-- Upload reconciliation history (2026-11-21) is kept for good. The project KPA target history and
-- project → Project Manager links are never changed or deleted by the application, except by the
-- complete KPA deletion above.
REVOKE DELETE ON upload_batches FROM kpa_app;
-- KPA Library, no trace left (2026-11-28, user's decision): deleting a KPA also removes the audit-log and
-- Role Target audit entries about that KPA and its deleted rows (services/kpa_purge.scrub). The audit chain is
-- re-sealed afterwards (only the sealing columns change). Nothing else deletes from these two tables.
GRANT DELETE ON audit_logs, role_target_audit TO kpa_app;
