"""PostgreSQL audit immutability and current assignment uniqueness."""

from alembic import op
import sqlalchemy as sa

revision = "20261003_integrity"
down_revision = "fe42d60c787c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_current_employee_assignment",
        "employee_assignment_history",
        ["employee_id"],
        unique=True,
        postgresql_where=sa.text("effective_to IS NULL"),
        sqlite_where=sa.text("effective_to IS NULL"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("""CREATE FUNCTION reject_audit_mutation() RETURNS trigger AS $$
            BEGIN RAISE EXCEPTION 'Audit records are immutable'; END;
            $$ LANGUAGE plpgsql""")
        op.execute(
            "CREATE TRIGGER audit_immutable BEFORE UPDATE OR DELETE ON audit_logs FOR EACH ROW EXECUTE FUNCTION reject_audit_mutation()"
        )


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER audit_immutable ON audit_logs")
        op.execute("DROP FUNCTION reject_audit_mutation()")
    op.drop_index(
        "uq_current_employee_assignment", table_name="employee_assignment_history"
    )
