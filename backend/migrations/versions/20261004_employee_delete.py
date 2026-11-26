"""Audited employee deletion and scoped delete permission."""

from alembic import op
import sqlalchemy as sa
import uuid

revision = "20261004_employee_delete"
down_revision = "20261003_employee_fields"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "employees", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("employees", sa.Column("deleted_by", sa.String(36), nullable=True))
    connection = op.get_bind()
    permission_id = str(uuid.uuid4())
    connection.execute(
        sa.text("INSERT INTO permissions (id, code) VALUES (:id, :code)"),
        {"id": permission_id, "code": "employee.delete"},
    )
    # Existing roles authorized to edit employees receive the separate delete capability.
    connection.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_id) SELECT rp.role_id, :id FROM role_permissions rp JOIN permissions p ON p.id = rp.permission_id WHERE p.code = :code"
        ),
        {"id": permission_id, "code": "employee.edit"},
    )


def downgrade():
    connection = op.get_bind()
    if connection.execute(
        sa.text("SELECT count(*) FROM employees WHERE deleted_at IS NOT NULL")
    ).scalar():
        raise RuntimeError("Cannot discard deletion history for deleted employees")
    connection.execute(
        sa.text(
            "DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code='employee.delete')"
        )
    )
    connection.execute(sa.text("DELETE FROM permissions WHERE code='employee.delete'"))
    op.drop_column("employees", "deleted_by")
    op.drop_column("employees", "deleted_at")
