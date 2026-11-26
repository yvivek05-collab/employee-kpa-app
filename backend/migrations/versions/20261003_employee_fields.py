"""Permit employee records without uncollected name and joining date."""

from alembic import op
import sqlalchemy as sa

revision = "20261003_employee_fields"
down_revision = "20261003_integrity"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("employees") as batch:
        batch.add_column(sa.Column("plant_employee_id", sa.String(40), nullable=True))
        batch.create_unique_constraint(
            "uq_employee_local_plant_id", ["organization_id", "plant_employee_id"]
        )
        batch.alter_column("full_name", existing_type=sa.String(160), nullable=True)
        batch.alter_column("date_of_joining", existing_type=sa.Date(), nullable=True)


def downgrade():
    # Refuse lossy rollback rather than invent employee names or joining dates.
    connection = op.get_bind()
    count = connection.execute(
        sa.text(
            "SELECT count(*) FROM employees WHERE full_name IS NULL OR date_of_joining IS NULL"
        )
    ).scalar()
    count += connection.execute(
        sa.text("SELECT count(*) FROM employees WHERE plant_employee_id IS NOT NULL")
    ).scalar()
    if count:
        raise RuntimeError(
            "This downgrade would lose employee details; export and resolve simplified records before rollback"
        )
    with op.batch_alter_table("employees") as batch:
        batch.drop_constraint("uq_employee_local_plant_id", type_="unique")
        batch.drop_column("plant_employee_id")
        batch.alter_column("full_name", existing_type=sa.String(160), nullable=False)
        batch.alter_column("date_of_joining", existing_type=sa.Date(), nullable=False)
