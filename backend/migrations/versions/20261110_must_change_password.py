"""Force a password change at first sign-in for accounts created with the default password."""
from alembic import op
import sqlalchemy as sa

revision = '20261110_must_change_password'
down_revision = '20261108_user_page_visibility'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('users', sa.Column('must_change_password', sa.Boolean(), server_default=sa.false(), nullable=False))

def downgrade():
    op.drop_column('users', 'must_change_password')
