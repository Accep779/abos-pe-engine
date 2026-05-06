"""Alembic migration: Add autopilot timestamp to DealOpportunity

Revision ID: add_autopilot
Revises: initial_schema
Create Date: 2026-02-07

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers
revision = 'add_autopilot'
down_revision = 'initial_schema'
branch_labels = None
depends_on = None


def upgrade():
    # Add last_auto_action_at column (autopilot_enabled already in initial schema)
    op.add_column('deal_opportunities', 
        sa.Column('last_auto_action_at', sa.DateTime(), nullable=True))


def downgrade():
    # Remove last_auto_action_at column
    op.drop_column('deal_opportunities', 'last_auto_action_at')

