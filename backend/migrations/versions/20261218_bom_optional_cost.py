"""Allow BOM projects without a cost."""
from alembic import op

revision = "20261218_bom_optional_cost"
down_revision = "20261217_fractional_months"
branch_labels = None
depends_on = None

def upgrade():
    op.drop_constraint("ck_projects_capex_required", "projects", type_="check")
    op.create_check_constraint("ck_projects_capex_required", "projects", "contract_type IS NULL OR contract_type IN ('COM','BOM') OR project_value IS NOT NULL")

def downgrade():
    op.drop_constraint("ck_projects_capex_required", "projects", type_="check")
    op.create_check_constraint("ck_projects_capex_required", "projects", "contract_type IS NULL OR contract_type = 'COM' OR project_value IS NOT NULL")
