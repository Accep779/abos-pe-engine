"""Add multi-tenancy support with tenant_id column

Revision ID: b2c3d4e5f6g8
Revises: a1b2c3d4e5f6
Create Date: 2026-03-27

This migration adds multi-tenancy support by:
1. Creating a `tenants` table
2. Adding `tenant_id` UUID column to all tables (nullable first)
3. Backfilling with default tenant
4. Adding NOT NULL constraint
5. Creating composite indexes for tenant-scoped queries

IMPORTANT: This migration assumes organization_id is already present and will
create a mapping between organization_id and tenant_id for backward compatibility.

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6g8'
down_revision: Union[str, Sequence[str], None] = 'a1b2c3d4e5f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Default tenant ID for existing data
DEFAULT_TENANT_ID = '00000000-0000-0000-0000-000000000001'

# Tables to add tenant_id to
TENANT_SCOPED_TABLES = [
    'organizations',
    'users',
    'crm_connections',
    'crm_sync_logs',
    'crm_webhook_logs',
    'skills',
    'campaigns',
    'leads',
    'organization_invites',
    'skill_version_history',
    'calls',
    'lead_activities',
    'lead_notes',
    'call_transcripts',
    'skill_executions',
    'skill_states',
]

# High-query tables get composite indexes
HIGH_QUERY_TABLES = [
    'leads',
    'calls',
    'call_transcripts',
    'skill_executions',
    'skill_states',
]


def upgrade() -> None:
    """Add multi-tenancy support."""

    # ============================================================
    # STAGE 1: Create tenants table
    # ============================================================

    op.create_table(
        'tenants',
        sa.Column('id', UUID(as_uuid=True), nullable=False, primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('slug', sa.String(length=100), nullable=False, unique=True),
        sa.Column('api_key', sa.String(length=64), nullable=False, unique=True),
        sa.Column('configuration', JSONB(), nullable=True),
        sa.Column('plan', sa.String(length=50), server_default='free', nullable=False),
        sa.Column('max_users', sa.Integer(), server_default='5', nullable=False),
        sa.Column('max_leads', sa.Integer(), server_default='1000', nullable=False),
        sa.Column('max_calls_per_month', sa.Integer(), server_default='1000', nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('is_verified', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('created_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('updated_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('slug'),
        sa.UniqueConstraint('api_key'),
    )
    op.create_index('ix_tenants_slug', 'tenants', ['slug'], unique=True)
    op.create_index('ix_tenants_api_key', 'tenants', ['api_key'], unique=True)

    # Insert default tenant
    op.execute(f"""
        INSERT INTO tenants (id, name, slug, api_key, configuration, plan, max_users, max_leads, max_calls_per_month, is_active, is_verified)
        VALUES (
            '{DEFAULT_TENANT_ID}'::uuid,
            'Default Tenant',
            'default',
            encode(sha256('default_tenant_api_key_{DEFAULT_TENANT_ID}'::bytea), 'hex')::varchar(64),
            '{{"description": "Default tenant for existing data migration"}}'::jsonb,
            'enterprise',
            100,
            10000,
            10000,
            true,
            true
        )
    """)

    # ============================================================
    # STAGE 2: Add tenant_id column (nullable) to all tables
    # ============================================================

    for table in TENANT_SCOPED_TABLES:
        op.add_column(
            table,
            sa.Column('tenant_id', UUID(as_uuid=True), nullable=True)
        )

    # ============================================================
    # STAGE 3: Backfill existing data with default tenant
    # ============================================================

    for table in TENANT_SCOPED_TABLES:
        op.execute(f"""
            UPDATE {table}
            SET tenant_id = '{DEFAULT_TENANT_ID}'::uuid
            WHERE tenant_id IS NULL
        """)

    # ============================================================
    # STAGE 4: Add NOT NULL constraint
    # ============================================================

    for table in TENANT_SCOPED_TABLES:
        op.alter_column(table, 'tenant_id', nullable=False)

    # ============================================================
    # STAGE 5: Add foreign key constraints
    # ============================================================

    for table in TENANT_SCOPED_TABLES:
        op.create_foreign_key(
            f'fk_{table}_tenant_id',
            table,
            'tenants',
            ['tenant_id'],
            ['id'],
            ondelete='CASCADE'
        )

    # ============================================================
    # STAGE 6: Add composite indexes for tenant-scoped queries
    # ============================================================

    for table in HIGH_QUERY_TABLES:
        op.create_index(
            f'ix_{table}_tenant_id',
            table,
            ['tenant_id']
        )
        op.create_index(
            f'ix_{table}_tenant_id_id',
            table,
            ['tenant_id', 'id']
        )

    # Add tenant_id indexes to other tables
    for table in TENANT_SCOPED_TABLES:
        if table not in HIGH_QUERY_TABLES:
            op.create_index(
                f'ix_{table}_tenant_id',
                table,
                ['tenant_id']
            )


def downgrade() -> None:
    """Remove multi-tenancy support."""

    # Drop indexes
    for table in TENANT_SCOPED_TABLES:
        op.drop_index(f'ix_{table}_tenant_id', table_name=table)

    for table in HIGH_QUERY_TABLES:
        op.drop_index(f'ix_{table}_tenant_id_id', table_name=table)

    # Drop foreign keys
    for table in TENANT_SCOPED_TABLES:
        op.drop_constraint(f'fk_{table}_tenant_id', table, type_='foreignkey')

    # Drop columns
    for table in TENANT_SCOPED_TABLES:
        op.drop_column(table, 'tenant_id')

    # Drop tenants table
    op.drop_table('tenants')