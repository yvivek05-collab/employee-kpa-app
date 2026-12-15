"""Allow BOO contracts without requiring CAPEX while preserving existing contract types."""
from alembic import op

revision = "20270101_boo_contract_type"
down_revision = "20261231_inauguration_voice"
branch_labels = None
depends_on = None

def upgrade():
    op.drop_constraint("ck_projects_contract_type", "projects", type_="check")
    op.drop_constraint("ck_projects_capex_required", "projects", type_="check")
    op.create_check_constraint("ck_projects_contract_type", "projects", "contract_type IS NULL OR contract_type IN ('EPC','BOM','COM','BOO')")
    op.create_check_constraint("ck_projects_capex_required", "projects", "contract_type IS NULL OR contract_type IN ('COM','BOM','BOO') OR project_value IS NOT NULL")

def downgrade():
    op.drop_constraint("ck_projects_contract_type", "projects", type_="check")
    op.drop_constraint("ck_projects_capex_required", "projects", type_="check")
    op.create_check_constraint("ck_projects_contract_type", "projects", "contract_type IS NULL OR contract_type IN ('EPC','BOM','COM')")
    op.create_check_constraint("ck_projects_capex_required", "projects", "contract_type IS NULL OR contract_type IN ('COM','BOM') OR project_value IS NOT NULL")
