"""Align database schema with SQLAlchemy models

Revision ID: 002_align_with_models
Revises: add_autopilot
Create Date: 2026-02-08

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from pgvector.sqlalchemy import Vector

# revision identifiers
revision = '002_align_with_models'
down_revision = 'add_autopilot'
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Create proper schema matching models.py exactly."""

    # Enable pgvector extension
    op.execute('CREATE EXTENSION IF NOT EXISTS vector')

    # Drop old tables (from initial migration - they have wrong structure)
    op.drop_table('thought_logs', if_exists=True)
    op.drop_table('deal_stage_history', if_exists=True)
    op.drop_table('deal_opportunities', if_exists=True)
    op.drop_table('external_buyers', if_exists=True)
    op.drop_table('companies', if_exists=True)
    op.drop_table('organizations', if_exists=True)

    # Create tables matching models.py exactly

    # 1. organization (was organizations in migration)
    op.create_table(
        'organization',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('plan', sa.String(length=50), server_default='free', nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # 2. users (missing in migration)
    op.create_table(
        'users',
        sa.Column('id', sa.String(length=100), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=True),
        sa.Column('organization_id', sa.Integer(), nullable=True),
        sa.Column('role', sa.String(length=50), server_default='viewer', nullable=False),
        sa.Column('stripe_customer_id', sa.String(length=100), nullable=True),
        sa.Column('stripe_subscription_id', sa.String(length=100), nullable=True),
        sa.Column('companies_remaining', sa.Integer(), server_default='5', nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['organization_id'], ['organization.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('email')
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=False)

    # 3. banks (missing in migration)
    op.create_table(
        'banks',
        sa.Column('id', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # 4. companies - with proper pgvector embedding
    op.create_table(
        'companies',
        sa.Column('client_id', sa.String(length=100), nullable=False),
        sa.Column('bank_id', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=True),
        sa.Column('embedding', Vector(768), nullable=True),  # pgvector!
        sa.Column('profile_data', postgresql.JSONB(), nullable=True),
        sa.Column('role', sa.String(length=20), server_default='NEUTRAL', nullable=False),
        sa.Column('revenue', sa.Numeric(18, 2), nullable=True),
        sa.Column('cash_available', sa.Numeric(18, 2), nullable=True),
        sa.Column('uploaded_by', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=50), server_default='PROCESSING', nullable=False),
        sa.Column('indexed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['bank_id'], ['banks.id'], ),
        sa.PrimaryKeyConstraint('client_id')
    )

    # 5. transactions_raw (missing in migration)
    op.create_table(
        'transactions_raw',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('bank_id', sa.String(length=50), nullable=False),
        sa.Column('client_id', sa.String(length=100), nullable=False),
        sa.Column('date', sa.DateTime(), nullable=False),
        sa.Column('amount', sa.Numeric(18, 2), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('balance', sa.Numeric(18, 2), nullable=True),
        sa.Column('counterparty', sa.String(length=255), nullable=True),
        sa.Column('is_suspicious', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('ingested_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['bank_id'], ['banks.id'], ),
        sa.ForeignKeyConstraint(['client_id'], ['companies.client_id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # 6. external_buyers - with pgvector embedding
    op.create_table(
        'external_buyers',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('buyer_type', sa.String(length=50), nullable=False),
        sa.Column('min_revenue', sa.Numeric(18, 2), nullable=True),
        sa.Column('max_revenue', sa.Numeric(18, 2), nullable=True),
        sa.Column('target_industries', sa.Text(), nullable=True),
        sa.Column('investment_thesis', sa.Text(), nullable=True),
        sa.Column('investment_thesis_embedding', Vector(768), nullable=True),  # pgvector!
        sa.Column('website', sa.String(length=255), nullable=True),
        sa.Column('contact_email', sa.String(length=255), nullable=True),
        sa.Column('enrichment_confidence', sa.Numeric(3, 2), nullable=True),
        sa.Column('implicit_thesis', sa.Text(), nullable=True),
        sa.Column('last_research_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_external_buyers_name', 'external_buyers', ['name'], unique=False)

    # 7. deal_opportunities
    op.create_table(
        'deal_opportunities',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('seller_id', sa.String(length=100), nullable=False),
        sa.Column('buyer_id', sa.String(length=100), nullable=False),
        sa.Column('match_score', sa.Numeric(5, 2), nullable=False),
        sa.Column('synergy_type', sa.String(length=50), nullable=True),
        sa.Column('rationale', sa.Text(), nullable=True),
        sa.Column('stage', sa.String(length=30), server_default='PENDING_REVIEW', nullable=False),
        sa.Column('reviewed_by', sa.String(length=100), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('rm_notes', sa.Text(), nullable=True),
        sa.Column('pitch_deck_path', sa.String(length=512), nullable=True),
        sa.Column('pitch_generated_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('assigned_rm', sa.String(length=100), nullable=True),
        sa.Column('autopilot_enabled', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('last_auto_action_at', sa.DateTime(), nullable=True),
        sa.Column('last_activity_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=True),
        sa.Column('confidence_score', sa.Numeric(5, 2), nullable=True),
        sa.Column('human_approved', sa.Boolean(), nullable=True),
        sa.ForeignKeyConstraint(['seller_id'], ['companies.client_id'], ),
        sa.ForeignKeyConstraint(['buyer_id'], ['companies.client_id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # 8. deal_stage_history
    op.create_table(
        'deal_stage_history',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('deal_id', sa.Integer(), nullable=False),
        sa.Column('stage', sa.String(length=30), nullable=False),
        sa.Column('entered_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('exited_at', sa.DateTime(), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),
        sa.Column('rm_id', sa.String(length=100), nullable=True),
        sa.Column('metadata_json', postgresql.JSONB(), nullable=True),
        sa.Column('blocking_events', postgresql.JSONB(), server_default='[]', nullable=True),
        sa.Column('outcome_category', sa.String(length=30), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('rejection_category', sa.String(length=50), nullable=True),
        sa.Column('recovery_action_taken', sa.String(length=50), nullable=True),
        sa.Column('recovery_success', sa.Boolean(), nullable=True),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_deal_stage_history_deal_id', 'deal_stage_history', ['deal_id'], unique=False)
    op.create_index('ix_deal_stage_history_stage', 'deal_stage_history', ['stage'], unique=False)

    # 9. thought_logs
    op.create_table(
        'thought_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('deal_id', sa.Integer(), nullable=True),
        sa.Column('agent_id', sa.String(length=100), nullable=False),
        sa.Column('session_id', sa.String(length=100), nullable=False),
        sa.Column('timestamp', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('thought', sa.Text(), nullable=False),
        sa.Column('stage', sa.String(length=50), nullable=False),
        sa.Column('confidence', sa.Numeric(3, 2), nullable=True),
        sa.Column('metadata_json', postgresql.JSONB(), nullable=True),
        sa.Column('subsystem', sa.String(length=100), nullable=True),
        sa.Column('is_sealed', sa.Boolean(), server_default='false', nullable=False),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_thought_logs_agent_id', 'thought_logs', ['agent_id'], unique=False)
    op.create_index('ix_thought_logs_deal_id', 'thought_logs', ['deal_id'], unique=False)
    op.create_index('ix_thought_logs_session_id', 'thought_logs', ['session_id'], unique=False)

    # 10. ai_recommendations (CRITICAL for review queue - was missing!)
    op.create_table(
        'ai_recommendations',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('deal_id', sa.Integer(), nullable=False),
        sa.Column('recommended_action', sa.String(length=50), nullable=False),
        sa.Column('reasoning', sa.Text(), nullable=False),
        sa.Column('confidence', sa.Numeric(3, 2), nullable=False),
        sa.Column('analysis_data', postgresql.JSONB(), nullable=True),
        sa.Column('status', sa.String(length=50), server_default='PENDING_REVIEW', nullable=False),
        sa.Column('reviewed_by', sa.String(length=100), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('human_decision', sa.String(length=50), nullable=True),
        sa.Column('human_notes', sa.Text(), nullable=True),
        sa.Column('created_by_agent', sa.String(length=100), nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('implemented_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ai_recommendations_deal_id', 'ai_recommendations', ['deal_id'], unique=False)
    op.create_index('ix_ai_recommendations_status', 'ai_recommendations', ['status'], unique=False)

    # 11. rm_actions (missing in migration)
    op.create_table(
        'rm_actions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('rm_id', sa.String(length=100), nullable=False),
        sa.Column('action_type', sa.String(length=50), nullable=False),
        sa.Column('deal_id', sa.Integer(), nullable=True),
        sa.Column('timestamp', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('metadata_json', postgresql.JSONB(), nullable=True),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_rm_actions_rm_id', 'rm_actions', ['rm_id'], unique=False)

    # 12. ai_preferences (missing in migration)
    op.create_table(
        'ai_preferences',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('rm_id', sa.String(length=100), nullable=False),
        sa.Column('preference_type', sa.String(length=50), nullable=False),
        sa.Column('preference_key', sa.String(length=100), nullable=False),
        sa.Column('preference_value', postgresql.JSONB(), nullable=False),
        sa.Column('learned_from_deal_id', sa.Integer(), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('times_applied', sa.Integer(), server_default='0', nullable=False),
        sa.Column('confidence', sa.Numeric(3, 2), server_default='0.70', nullable=False),
        sa.Column('active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['learned_from_deal_id'], ['deal_opportunities.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_ai_preferences_rm_id', 'ai_preferences', ['rm_id'], unique=False)
    op.create_index('ix_ai_preferences_preference_type', 'ai_preferences', ['preference_type'], unique=False)

    # 13. audit_logs (missing in migration)
    op.create_table(
        'audit_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.String(length=100), nullable=True),
        sa.Column('action', sa.String(length=100), nullable=False),
        sa.Column('resource_id', sa.String(length=100), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False),
        sa.Column('ip_address', sa.String(length=50), nullable=True),
        sa.Column('metadata_json', postgresql.JSONB(), nullable=True),
        sa.Column('timestamp', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_audit_logs_user_id', 'audit_logs', ['user_id'], unique=False)

    # 14. processed_webhook_events (missing in migration)
    op.create_table(
        'processed_webhook_events',
        sa.Column('event_id', sa.String(length=255), nullable=False),
        sa.Column('event_type', sa.String(length=100), nullable=False),
        sa.Column('processed_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('status', sa.String(length=50), server_default='processed', nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('event_id')
    )
    op.create_index('ix_processed_webhook_events_event_type', 'processed_webhook_events', ['event_type'], unique=False)

    # 15. audit_exports (missing in migration)
    op.create_table(
        'audit_exports',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('deal_id', sa.Integer(), nullable=False),
        sa.Column('export_type', sa.String(length=50), nullable=False),
        sa.Column('file_path', sa.String(length=512), nullable=True),
        sa.Column('file_hash', sa.String(length=64), nullable=True),
        sa.Column('file_size_bytes', sa.Integer(), nullable=True),
        sa.Column('exported_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('exported_by', sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(['deal_id'], ['deal_opportunities.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_audit_exports_deal_id', 'audit_exports', ['deal_id'], unique=False)

    # 16. audit_retention_policy (missing in migration)
    op.create_table(
        'audit_retention_policy',
        sa.Column('data_type', sa.String(length=100), nullable=False),
        sa.Column('retention_years', sa.Integer(), server_default='7', nullable=False),
        sa.Column('auto_archive', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('compliance_standard', sa.String(length=100), nullable=False),
        sa.Column('last_reviewed', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('next_review', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('data_type')
    )


def downgrade() -> None:
    """Drop all tables and restore old schema."""

    # Drop new tables in reverse order
    op.drop_table('audit_retention_policy', if_exists=True)
    op.drop_table('audit_exports', if_exists=True)
    op.drop_table('processed_webhook_events', if_exists=True)
    op.drop_table('audit_logs', if_exists=True)
    op.drop_table('ai_preferences', if_exists=True)
    op.drop_table('rm_actions', if_exists=True)
    op.drop_table('ai_recommendations', if_exists=True)
    op.drop_table('thought_logs', if_exists=True)
    op.drop_table('deal_stage_history', if_exists=True)
    op.drop_table('deal_opportunities', if_exists=True)
    op.drop_table('external_buyers', if_exists=True)
    op.drop_table('transactions_raw', if_exists=True)
    op.drop_table('companies', if_exists=True)
    op.drop_table('banks', if_exists=True)
    op.drop_table('users', if_exists=True)
    op.drop_table('organization', if_exists=True)

    # Restore original tables from initial migration
    op.create_table(
        'organizations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    op.create_table(
        'companies',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('client_id', sa.String(length=36), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('role', sa.String(length=50), nullable=False),
        sa.Column('status', sa.String(length=50), server_default='ACTIVE', nullable=False),
        sa.Column('revenue', sa.Float(), nullable=True),
        sa.Column('profile_data', postgresql.JSON(), nullable=True),
        sa.Column('embedding', postgresql.JSON(), nullable=True),
        sa.Column('match_score', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], )
    )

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

    op.create_table(
        'deal_opportunities',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('organization_id', sa.String(length=36), nullable=False),
        sa.Column('seller_id', sa.String(length=36), nullable=True),
        sa.Column('buyer_id', sa.String(length=36), nullable=True),
        sa.Column('match_score', sa.Float(), nullable=False),
        sa.Column('stage', sa.String(length=50), server_default='INITIAL', nullable=False),
        sa.Column('synergy_type', sa.String(length=100), nullable=True),
        sa.Column('autopilot_enabled', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ),
        sa.ForeignKeyConstraint(['seller_id'], ['companies.id'], ),
        sa.ForeignKeyConstraint(['buyer_id'], ['external_buyers.id'], )
    )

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
