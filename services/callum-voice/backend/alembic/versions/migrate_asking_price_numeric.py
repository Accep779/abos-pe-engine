"""migrate asking_price to numeric

Revision ID: migrate_asking_price_numeric
Revises: 451aa30c637d
Create Date: 2026-02-19

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'migrate_asking_price_numeric'
down_revision = '451aa30c637d'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Clean data first to allow casting
    # Remove $ and commas
    op.execute("UPDATE leads SET asking_price = REPLACE(asking_price, '$', '')")
    op.execute("UPDATE leads SET asking_price = REPLACE(asking_price, ',', '')")
    
    # Set invalid or empty to 0
    op.execute("UPDATE leads SET asking_price = '0' WHERE asking_price IS NULL OR asking_price = '' OR asking_price = 'Unknown'")
    
    # 2. Use batch mode for SQLite compatibility or direct alter for Postgres
    # batch_alter_table is recommended for SQLite type changes
    with op.batch_alter_table('leads', schema=None) as batch_op:
        batch_op.alter_column('asking_price',
                   existing_type=sa.String(length=50),
                   type_=sa.Numeric(precision=12, scale=2),
                   postgresql_using='asking_price::numeric',
                   existing_nullable=True)


def downgrade():
    with op.batch_alter_table('leads', schema=None) as batch_op:
        batch_op.alter_column('asking_price',
                   existing_type=sa.Numeric(precision=12, scale=2),
                   type_=sa.String(length=50),
                   existing_nullable=True)
