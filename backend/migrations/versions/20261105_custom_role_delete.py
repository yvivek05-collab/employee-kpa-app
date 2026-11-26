"""Allow restricted runtime to delete only an organization's custom role."""
from alembic import op
import sqlalchemy as sa

revision = '20261105_custom_role_delete'
down_revision = '20261018_role_names'
branch_labels = None
depends_on = None


# Also executed by tests/conftest.py, which builds PostgreSQL test schemas without Alembic.
FUNCTION_SQL = """
        CREATE FUNCTION delete_custom_role(p_role_id varchar, p_organization_id varchar)
        RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
        DECLARE removed integer;
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM roles
                WHERE id = p_role_id AND organization_id = p_organization_id
            ) THEN
                RAISE EXCEPTION 'Custom role not found in organization';
            END IF;
            DELETE FROM user_roles WHERE role_id = p_role_id;
            GET DIAGNOSTICS removed = ROW_COUNT;
            DELETE FROM role_permissions WHERE role_id = p_role_id;
            DELETE FROM roles WHERE id = p_role_id AND organization_id = p_organization_id;
            RETURN removed;
        END $$
"""


def upgrade():
    if op.get_bind().dialect.name != 'postgresql':
        return
    op.execute(FUNCTION_SQL)
    op.execute('REVOKE ALL ON FUNCTION delete_custom_role(varchar, varchar) FROM PUBLIC')
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'kpa_app') THEN
                GRANT EXECUTE ON FUNCTION delete_custom_role(varchar, varchar) TO kpa_app;
            END IF;
        END $$
    """)


def downgrade():
    if op.get_bind().dialect.name == 'postgresql':
        op.execute('DROP FUNCTION delete_custom_role(varchar, varchar)')
