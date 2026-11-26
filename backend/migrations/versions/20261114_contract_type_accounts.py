"""Project contract type (EPC / BOM / COM) and a login for every employee.

* projects.contract_type is added empty: existing projects and their CAPEX values are
  unchanged; the type is chosen the next time a project is edited.
* Every employee without an account gets one. Login ID and first password are the SAIL
  Personal Number, to be changed at first sign-in. Existing accounts are not touched.
"""
from alembic import op
import sqlalchemy as sa

revision = '20261114_contract_type_accounts'
down_revision = '20261113c_software_owner'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('projects', sa.Column('contract_type', sa.String(3), nullable=True))
    op.create_check_constraint(
        'ck_projects_contract_type', 'projects',
        "contract_type IS NULL OR contract_type IN ('EPC','BOM','COM')")
    op.create_check_constraint(
        'ck_projects_capex_required', 'projects',
        "contract_type IS NULL OR contract_type = 'COM' OR project_value IS NOT NULL")
    from app.services.accounts import create_missing_accounts

    create_missing_accounts(op.get_bind())


def downgrade():
    # Accounts created here are kept (they may already have their own passwords).
    op.drop_constraint('ck_projects_capex_required', 'projects', type_='check')
    op.drop_constraint('ck_projects_contract_type', 'projects', type_='check')
    op.drop_column('projects', 'contract_type')
