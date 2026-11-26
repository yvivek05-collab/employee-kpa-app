"""Allow plain role names scoped to their organisation."""
from alembic import op
import sqlalchemy as sa
revision='20261018_role_names'
down_revision='20261016_designation_timestamp'
branch_labels=None
depends_on=None

def upgrade():
    for item in sa.inspect(op.get_bind()).get_unique_constraints('roles'):
        if item['column_names']==['name']:
            op.drop_constraint(item['name'],'roles',type_='unique')
    op.create_unique_constraint('uq_roles_organization_name','roles',['organization_id','name'])

def downgrade():
    op.drop_constraint('uq_roles_organization_name','roles',type_='unique')
    op.create_unique_constraint('roles_name_key','roles',['name'])
