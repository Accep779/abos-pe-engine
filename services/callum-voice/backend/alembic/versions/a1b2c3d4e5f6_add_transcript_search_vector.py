"""add_transcript_search_vector

Revision ID: a1b2c3d4e5f6
Revises: None
Create Date: 2026-02-14 18:03:00

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import TSVECTOR

# revision identifiers, used by Alembic.
revision = 'a1b2c3d4e5f6'
down_revision = '0c04987444e6'
branch_labels = None
depends_on = None


def upgrade():
    # The search_vector column and index are already in the initial schema (0c04987444e6)
    # This migration now focuses on adding the automatic refresh trigger.
    
    # 3. Create a trigger function to automatically update the search_vector
    # This identifies the 'industry standard' way to keep the vector sync'd
    op.execute("""
        CREATE OR REPLACE FUNCTION call_transcripts_search_vector_update() RETURNS trigger AS $$
        BEGIN
          new.search_vector := to_tsvector('english', coalesce(new.text, ''));
          RETURN new;
        END
        $$ LANGUAGE plpgsql;
    """)
    
    # 4. Attach the trigger to the table
    op.execute("""
        CREATE TRIGGER tsvectorupdate BEFORE INSERT OR UPDATE
        ON call_transcripts FOR EACH ROW EXECUTE FUNCTION call_transcripts_search_vector_update();
    """)
    
    # 5. Populate existing records (if any)
    op.execute("UPDATE call_transcripts SET search_vector = to_tsvector('english', coalesce(text, ''))")


def downgrade():
    # 1. Remove the trigger
    op.execute("DROP TRIGGER IF EXISTS tsvectorupdate ON call_transcripts")
    
    # 2. Remove the trigger function
    op.execute("DROP FUNCTION IF EXISTS call_transcripts_search_vector_update()")
