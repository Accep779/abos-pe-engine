-- Migration 005: Production Readiness
-- Webhook Idempotency + HNSW Indexes

-- 1. Create Webhook Idempotency Table
CREATE TABLE IF NOT EXISTS processed_webhook_events (
    event_id VARCHAR(255) PRIMARY KEY,
    event_type VARCHAR(100) NOT NULL,
    processed_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    status VARCHAR(50) DEFAULT 'processed',
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_webhook_events_type ON processed_webhook_events(event_type);

-- 2. Upgrade to HNSW Indexes (requires pgvector 0.5.0+)
-- Note: Dropping IVFFlat indexes if they exist (common default)
-- Assuming the table is 'companies' and column is 'embedding' (vector 768)

-- Drop existing IVFFlat index if present
DROP INDEX IF EXISTS companies_embedding_idx;

-- Create HNSW index for companies
CREATE INDEX IF NOT EXISTS companies_embedding_hnsw_idx 
ON companies 
USING hnsw (embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

-- Create HNSW index for external_buyers
DROP INDEX IF EXISTS external_buyers_thesis_idx;

CREATE INDEX IF NOT EXISTS external_buyers_thesis_hnsw_idx 
ON external_buyers 
USING hnsw (investment_thesis_embedding vector_cosine_ops)
WITH (m = 16, ef_construction = 64);

COMMENT ON TABLE processed_webhook_events IS 'Track Stripe events to prevent duplicate billing processing';
COMMENT ON INDEX companies_embedding_hnsw_idx IS 'Production-grade HNSW index for high-performance vector search';
