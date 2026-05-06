"""Add is_superuser to users table

Revision ID: add_is_superuser
Revises:
Create Date: 2024-02-17

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'add_is_superuser'
down_revision = 'a1b2c3d4e5f6'  # or whatever the latest revision is
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Add column as nullable first (for existing rows)
    op.add_column('users', sa.Column('is_superuser', sa.Boolean(), default=False, nullable=True))
    # Set default value for all existing rows
    op.execute("UPDATE users SET is_superuser = False WHERE is_superuser IS NULL")
    # Alter column to be NOT NULL
    op.alter_column('users', 'is_superuser', nullable=False)


def downgrade() -> None:
    op.drop_column('users', 'is_superuser')
