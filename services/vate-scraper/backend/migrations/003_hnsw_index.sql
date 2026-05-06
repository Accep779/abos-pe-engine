-- Enable vector extension if not exists
CREATE EXTENSION IF NOT EXISTS vector;

-- Drop old IVFFlat index if exists
DROP INDEX IF EXISTS companies_embedding_idx;

-- Create HNSW index for Companies embedding
-- m=16: max connections per layer (good trade-off)
-- ef_construction=64: size of dynamic candidate list (higher = better quality, slower build)
CREATE INDEX companies_embedding_hnsw_idx 
ON companies 
USING hnsw (embedding vector_cosine_ops) 
WITH (m = 16, ef_construction = 64);
