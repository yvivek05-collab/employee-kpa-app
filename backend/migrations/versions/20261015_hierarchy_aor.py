"""Versioned employee hierarchy and separately stored AOR bullets."""
from alembic import op
import sqlalchemy as sa

revision = '20261015_hierarchy_aor'
down_revision = 'e4892dff85fa'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('deleted_structure_versions', sa.Column('structure_id', sa.String(36), sa.ForeignKey('organization_structure_versions.id'), primary_key=True), sa.Column('actor_id', sa.String(36), sa.ForeignKey('users.id'), nullable=False), sa.Column('reason', sa.Text(), nullable=False), sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('hierarchy_states', sa.Column('structure_id', sa.String(36), sa.ForeignKey('organization_structure_versions.id'), primary_key=True))
    op.create_table('hierarchy_people',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('structure_id', sa.String(36), sa.ForeignKey('organization_structure_versions.id'), nullable=False),
        sa.Column('employee_id', sa.String(36), sa.ForeignKey('employees.id'), nullable=False),
        sa.Column('manager_id', sa.String(36), sa.ForeignKey('employees.id')),
        sa.Column('node_id', sa.String(36), sa.ForeignKey('organization_node_versions.id')),
        sa.Column('department_id', sa.String(36), sa.ForeignKey('organization_nodes.id')),
        sa.Column('designation_id', sa.String(36), sa.ForeignKey('organization_nodes.id')),
        sa.Column('position', sa.String(160), nullable=False),
        sa.Column('project_ids', sa.JSON(), nullable=False),
        sa.UniqueConstraint('structure_id', 'employee_id'))
    op.create_index('ix_hierarchy_people_structure_id', 'hierarchy_people', ['structure_id'])
    op.create_table('hierarchy_responsibilities',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('person_id', sa.String(36), sa.ForeignKey('hierarchy_people.id'), nullable=False),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('display_order', sa.Integer(), nullable=False),
        sa.Column('kpa_ids', sa.JSON(), nullable=False))
    op.create_index('ix_hierarchy_responsibilities_person_id', 'hierarchy_responsibilities', ['person_id'])


def downgrade():
    op.drop_table('deleted_structure_versions')
    op.drop_table('hierarchy_responsibilities')
    op.drop_table('hierarchy_people')
    op.drop_table('hierarchy_states')
