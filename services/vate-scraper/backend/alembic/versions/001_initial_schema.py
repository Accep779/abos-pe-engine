"""Initial schema creation from models.

Revision ID: initial_schema
Revises: None
Create Date: 2026-02-08

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'initial_schema'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create initial tables from models."""
    # Create organizations table
    op.create_table(
        'organizations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # Create companies table
    op.create_table(
        'companies',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('client_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='ACTIVE'),
        sa.Column('revenue', sa.Float(), nullable=True),
        sa.Column('profile_data', postgresql.JSON(), nullable=True),
        sa.Column('embedding', postgresql.JSON(), nullable=True),
        sa.Column('match_score', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], )
    )

    # Create external_buyers table
    op.create_table(
        'external_buyers',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('company_id', sa.String(length=36), nullable=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('buyer_type', sa.String(length=50), nullable=True),
        sa.Column('sector_focus', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.ForeignKeyConstraint(['company_id'], ['companies.id'], )
    )

    # Create deal_opportunities table
    op.create_table(
        'deal_opportunities',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('seller_id', sa.String(length=36), nullable=True),
        sa.Column('buyer_id', sa.String(length=36), nullable=True),
        sa.Column('match_score', sa.Float(), nullable=False),
        sa.Column('stage', sa.String(length=50), nullable=False, server_default='INITIAL'),
        sa.Column('synergy_type', sa.String(length=100), nullable=True),
        sa.Column('autopilot_enabled', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.ForeignKeyConstraint(['seller_id'], ['companies.id'], ),
        sa.ForeignKeyConstraint(['buyer_id'], ['external_buyers.id'], )
    )

    # Create deal_stage_history table
    op.create_table(
        'deal_stage_history',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('deal_id', sa.String(length=36), nullable=False),
        sa.Column('stage', sa.String(length=50), nullable=False),
        sa.Column('entered_at', sa.DateTime(), nullable=False),
        sa.Column('exited_at', sa.DateTime(), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], )
    )

    # Create thought_logs table
    op.create_table(
        'thought_logs',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('deal_id', sa.String(length=36), nullable=True),
        sa.Column('agent_name', sa.String(length=255), nullable=True),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('metadata_json', postgresql.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], )
    )


def downgrade() -> None:
    """Drop all tables."""
    op.drop_table('thought_logs')
    op.drop_table('deal_stage_history')
    op.drop_table('deal_opportunities')
    op.drop_table('external_buyers')
    op.drop_table('companies')
    op.drop_table('organizations')
