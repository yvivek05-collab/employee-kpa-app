-- Factory reset: empties business data and keeps only what a new installation has:
-- the administrator login(s) not linked to an employee, their organisation, built-in roles
-- and permissions, the standard units of measurement and the standard project lists.
-- Run as the database owner AFTER taking a backup with scripts/backup_db.ps1:
--   psql -v ON_ERROR_STOP=1 -d kpa -f scripts/factory_reset.sql
BEGIN;
-- Skip foreign-key and audit-immutability triggers for this transaction only.
SET LOCAL session_replication_role = replica;

CREATE TEMP TABLE keep_org ON COMMIT DROP AS
  SELECT DISTINCT organization_id AS id FROM users WHERE employee_id IS NULL AND is_active;
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM keep_org) THEN
    RAISE EXCEPTION 'No active administrator account without an employee link; nothing was changed';
  END IF;
END $$;

DO $$
DECLARE t text;
BEGIN
  FOR t IN
    SELECT table_name FROM information_schema.tables
    WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
      AND table_name NOT IN ('alembic_version', 'organizations', 'permissions', 'roles', 'role_permissions',
                             'users', 'user_roles', 'measurement_units',
                             'project_statuses', 'project_roles', 'project_categories')
  LOOP
    EXECUTE format('DELETE FROM %I', t);
  END LOOP;
END $$;

DELETE FROM user_roles WHERE user_id IN (SELECT id FROM users WHERE employee_id IS NOT NULL OR organization_id NOT IN (SELECT id FROM keep_org));
DELETE FROM users WHERE employee_id IS NOT NULL OR organization_id NOT IN (SELECT id FROM keep_org);
DELETE FROM user_roles WHERE role_id IN (SELECT id FROM roles WHERE organization_id IS NOT NULL);
DELETE FROM role_permissions WHERE role_id IN (SELECT id FROM roles WHERE organization_id IS NOT NULL);
DELETE FROM roles WHERE organization_id IS NOT NULL;
DELETE FROM measurement_units
  WHERE organization_id NOT IN (SELECT id FROM keep_org)
     OR code NOT IN ('NOS', 'PERCENT', 'TEXT', 'DATE', 'DAYS', 'HOURS', 'INR', 'INR_CRORE', 'YES_NO', 'RATING');
DELETE FROM project_statuses WHERE organization_id NOT IN (SELECT id FROM keep_org) OR code NOT IN ('PLANNED', 'ACTIVE', 'COMPLETED', 'CLOSED');
DELETE FROM project_roles WHERE organization_id NOT IN (SELECT id FROM keep_org) OR code NOT IN ('MEMBER', 'MANAGER', 'LEAD');
DELETE FROM project_categories WHERE organization_id NOT IN (SELECT id FROM keep_org) OR code NOT IN ('GENERAL', 'CAPITAL', 'OPERATIONS');
DELETE FROM organizations WHERE id NOT IN (SELECT id FROM keep_org);
UPDATE users SET show_dashboard = true, show_reports = true;
COMMIT;
