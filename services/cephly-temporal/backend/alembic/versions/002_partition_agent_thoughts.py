-- Partition AgentThoughts by Month
-- Phase 5: Thought Storage and Retention
-- Creates time-based partitions for agent_thoughts table

-- ============================================================================
-- Step 1: Create Partitioned Table
-- ============================================================================

-- First, rename the existing table
ALTER TABLE agent_thoughts RENAME TO agent_thoughts_old;

-- Create the new partitioned table
CREATE TABLE agent_thoughts (
    id BIGSERIAL,
    tenant_id UUID NOT NULL,
    merchant_id VARCHAR(100),
    agent_type VARCHAR(50) NOT NULL,
    thought_type VARCHAR(50) NOT NULL,
    summary VARCHAR(512) NOT NULL,
    detailed_reasoning JSONB,
    confidence_score FLOAT DEFAULT 1.0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    PRIMARY KEY (id, created_at)
) PARTITION BY RANGE (created_at);

-- ============================================================================
-- Step 2: Create Indexes on Partitioned Table
-- ============================================================================

-- Composite index for tenant-scoped queries (most common pattern)
CREATE INDEX idx_agent_thoughts_tenant_created
    ON agent_thoughts (tenant_id, created_at DESC);

-- Index for agent type queries
CREATE INDEX idx_agent_thoughts_agent_type
    ON agent_thoughts (tenant_id, agent_type, created_at DESC);

-- GIN index for JSONB content search
CREATE INDEX idx_agent_thoughts_reasoning_gin
    ON agent_thoughts USING GIN (detailed_reasoning);

-- Index for thought type filtering
CREATE INDEX idx_agent_thoughts_type
    ON agent_thoughts (tenant_id, thought_type, created_at DESC);

-- Generated column for confidence score range queries
-- Note: Postgres 12+ supports generated columns
ALTER TABLE agent_thoughts
    ADD COLUMN confidence_tier VARCHAR(10)
    GENERATED ALWAYS AS (
        CASE
            WHEN confidence_score >= 0.8 THEN 'high'
            WHEN confidence_score >= 0.5 THEN 'medium'
            ELSE 'low'
        END
    ) STORED;

CREATE INDEX idx_agent_thoughts_confidence_tier
    ON agent_thoughts (tenant_id, confidence_tier, created_at DESC);

-- ============================================================================
-- Step 3: Create Initial Partitions (Current and Next 3 Months)
-- ============================================================================

-- Current month partition
CREATE TABLE agent_thoughts_2026_03
    PARTITION OF agent_thoughts
    FOR VALUES FROM ('2026-03-01') TO ('2026-04-01');

-- Next 3 months (for production readiness)
CREATE TABLE agent_thoughts_2026_04
    PARTITION OF agent_thoughts
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');

CREATE TABLE agent_thoughts_2026_05
    PARTITION OF agent_thoughts
    FOR VALUES FROM ('2026-05-01') TO ('2026-06-01');

CREATE TABLE agent_thoughts_2026_06
    PARTITION OF agent_thoughts
    FOR VALUES FROM ('2026-06-01') TO ('2026-07-01');

-- ============================================================================
-- Step 4: Migrate Existing Data
-- ============================================================================

-- Insert data from old table into new partitioned table
INSERT INTO agent_thoughts
SELECT
    id, tenant_id, merchant_id, agent_type, thought_type,
    summary, detailed_reasoning, confidence_score, created_at
FROM agent_thoughts_old;

-- Verify data migration
-- SELECT COUNT(*) FROM agent_thoughts;
-- SELECT COUNT(*) FROM agent_thoughts_old;

-- Drop old table after verification
-- DROP TABLE agent_thoughts_old;

-- ============================================================================
-- Step 5: Create Archive Table (for S3 Parquet export)
-- ============================================================================

-- This table stores metadata about archived thoughts
CREATE TABLE IF NOT EXISTS thought_archives (
    id SERIAL PRIMARY KEY,
    tenant_id UUID NOT NULL,
    partition_name VARCHAR(50) NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    archive_path VARCHAR(500) NOT NULL,  -- S3 path
    archive_format VARCHAR(20) DEFAULT 'parquet',
    row_count BIGINT NOT NULL,
    archived_at TIMESTAMPTZ DEFAULT NOW(),
    restored_at TIMESTAMPTZ,

    FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

CREATE INDEX idx_thought_archives_tenant
    ON thought_archives (tenant_id, start_date);

-- ============================================================================
-- Step 6: Create Retention Policy Table
-- ============================================================================

-- Per-tenant retention configuration
CREATE TABLE IF NOT EXISTS retention_policies (
    id SERIAL PRIMARY KEY,
    tenant_id UUID NOT NULL UNIQUE,
    hot_storage_days INTEGER DEFAULT 90,
    archive_enabled BOOLEAN DEFAULT TRUE,
    archive_to_s3 BOOLEAN DEFAULT TRUE,
    s3_bucket VARCHAR(255),
    s3_prefix VARCHAR(255) DEFAULT 'agent-thoughts/',
    delete_after_archive BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT NOW(),
    updated_at TIMESTAMPTZ DEFAULT NOW(),

    FOREIGN KEY (tenant_id) REFERENCES tenants(id) ON DELETE CASCADE
);

-- Insert default retention policy for existing tenants
INSERT INTO retention_policies (tenant_id)
SELECT id FROM tenants;

-- ============================================================================
-- Step 7: Create Partition Management Function
-- ============================================================================

-- Function to create next month's partition
CREATE OR REPLACE FUNCTION create_next_month_partition()
RETURNS VOID AS $$
DECLARE
    partition_date DATE;
    partition_name TEXT;
    start_date TEXT;
    end_date TEXT;
BEGIN
    -- Calculate next month's partition
    partition_date := DATE_TRUNC('month', CURRENT_DATE + INTERVAL '1 month');
    partition_name := 'agent_thoughts_' || TO_CHAR(partition_date, 'YYYY_MM');
    start_date := TO_CHAR(partition_date, 'YYYY-MM-DD');
    end_date := TO_CHAR(partition_date + INTERVAL '1 month', 'YYYY-MM-DD');

    -- Check if partition already exists
    IF NOT EXISTS (
        SELECT 1 FROM pg_class WHERE relname = partition_name
    ) THEN
        EXECUTE format(
            'CREATE TABLE %I PARTITION OF agent_thoughts FOR VALUES FROM (%L) TO (%L)',
            partition_name, start_date, end_date
        );
        RAISE NOTICE 'Created partition: %', partition_name;
    ELSE
        RAISE NOTICE 'Partition already exists: %', partition_name;
    END IF;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- Step 8: Create Archive Function
-- ============================================================================

-- Function to archive old thoughts to S3 (via Parquet)
CREATE OR REPLACE FUNCTION archive_old_thoughts(
    p_tenant_id UUID,
    p_before_date DATE
)
RETURNS BIGINT AS $$
DECLARE
    row_count BIGINT;
    partition_name TEXT;
    archive_path TEXT;
BEGIN
    -- Count rows to archive
    SELECT COUNT(*) INTO row_count
    FROM agent_thoughts
    WHERE tenant_id = p_tenant_id
    AND created_at < p_before_date;

    IF row_count = 0 THEN
        RETURN 0;
    END IF;

    -- Generate archive path
    archive_path := format('s3://archive-bucket/agent-thoughts/%s/%s.parquet',
        p_tenant_id, TO_CHAR(p_before_date, 'YYYY-MM'));

    -- Note: Actual S3 export would be done by application code
    -- This function just records the metadata

    INSERT INTO thought_archives (
        tenant_id, partition_name, start_date, end_date,
        archive_path, row_count
    ) VALUES (
        p_tenant_id,
        'agent_thoughts_' || TO_CHAR(p_before_date, 'YYYY_MM'),
        DATE_TRUNC('month', p_before_date),
        DATE_TRUNC('month', p_before_date) + INTERVAL '1 month',
        archive_path,
        row_count
    );

    RETURN row_count;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- Step 9: Schedule pg_cron Jobs (if pg_cron is installed)
-- ============================================================================

-- Create next month's partition on the 25th of each month
-- SELECT cron.schedule(
--     'create_monthly_partition',
--     '0 0 25 * *',
--     'SELECT create_next_month_partition()'
-- );

-- Archive thoughts older than retention policy (daily at 2 AM)
-- SELECT cron.schedule(
--     'archive_old_thoughts',
--     '0 2 * * *',
--     'SELECT archive_old_thoughts_for_all_tenants()'
-- );

-- ============================================================================
-- Rollback
-- ============================================================================

-- To rollback this migration:
-- DROP TABLE IF EXISTS agent_thoughts CASCADE;
-- DROP TABLE IF EXISTS thought_archives;
-- DROP TABLE IF EXISTS retention_policies;
-- DROP FUNCTION IF EXISTS create_next_month_partition();
-- DROP FUNCTION IF EXISTS archive_old_thoughts(UUID, DATE);
-- RENAME TABLE agent_thoughts_old TO agent_thoughts;