-- Outbox Pattern Tables
-- Phase 6: Distributed Transaction Guarantees
-- Creates tables for reliable event delivery with at-least-once semantics

-- ============================================================================
-- Step 1: Create Outbox Events Table
-- ============================================================================

CREATE TABLE IF NOT EXISTS outbox_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    aggregate_type VARCHAR(50) NOT NULL,
    aggregate_id VARCHAR(100) NOT NULL,
    event_type VARCHAR(100) NOT NULL,
    payload JSONB NOT NULL,
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    correlation_id VARCHAR(100),
    causation_id VARCHAR(100),
    status VARCHAR(20) NOT NULL DEFAULT 'pending',
    retry_count INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 5,
    last_error TEXT,
    last_attempt_at TIMESTAMPTZ,
    delivered_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    destination VARCHAR(255)
);

-- Indexes for outbox_events
CREATE INDEX ix_outbox_events_aggregate ON outbox_events (aggregate_type, aggregate_id);
CREATE INDEX ix_outbox_events_pending ON outbox_events (status, created_at) WHERE status = 'pending';
CREATE INDEX ix_outbox_events_tenant ON outbox_events (tenant_id);
CREATE INDEX ix_outbox_events_correlation ON outbox_events (correlation_id);
CREATE INDEX ix_outbox_events_created ON outbox_events (created_at);

-- ============================================================================
-- Step 2: Create Dead Letter Queue Table
-- ============================================================================

CREATE TABLE IF NOT EXISTS outbox_dead_letters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    original_event_id UUID NOT NULL,
    aggregate_type VARCHAR(50) NOT NULL,
    aggregate_id VARCHAR(100) NOT NULL,
    event_type VARCHAR(100) NOT NULL,
    payload JSONB NOT NULL,
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    correlation_id VARCHAR(100),
    error_message TEXT NOT NULL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    moved_to_dead_letter_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved BOOLEAN NOT NULL DEFAULT FALSE,
    resolved_at TIMESTAMPTZ,
    resolution_note TEXT
);

-- Indexes for dead letter queue
CREATE INDEX ix_outbox_dead_letters_original_event ON outbox_dead_letters (original_event_id);
CREATE INDEX ix_outbox_dead_letters_aggregate ON outbox_dead_letters (aggregate_type, aggregate_id);
CREATE INDEX ix_outbox_dead_letters_unresolved ON outbox_dead_letters (resolved) WHERE resolved = FALSE;
CREATE INDEX ix_outbox_dead_letters_created ON outbox_dead_letters (created_at);

-- ============================================================================
-- Step 3: Create Saga State Table (for workflow recovery)
-- ============================================================================

CREATE TABLE IF NOT EXISTS saga_states (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workflow_id VARCHAR(255) NOT NULL UNIQUE,
    workflow_type VARCHAR(100) NOT NULL,
    tenant_id UUID REFERENCES tenants(id) ON DELETE CASCADE,
    state JSONB NOT NULL,
    current_step INTEGER NOT NULL DEFAULT 0,
    is_compensating BOOLEAN NOT NULL DEFAULT FALSE,
    compensation_started BOOLEAN NOT NULL DEFAULT FALSE,
    compensation_completed BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for saga_states
CREATE INDEX ix_saga_states_workflow ON saga_states (workflow_id);
CREATE INDEX ix_saga_states_tenant ON saga_states (tenant_id);
CREATE INDEX ix_saga_states_compensating ON saga_states (is_compensating) WHERE is_compensating = TRUE;

-- ============================================================================
-- Step 4: Create Idempotency Keys Table (for Redis fallback)
-- ============================================================================

-- Note: This is for PostgreSQL-based idempotency when Redis is unavailable
-- Redis is preferred for performance, but this provides a fallback

CREATE TABLE IF NOT EXISTS idempotency_keys (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    key VARCHAR(255) NOT NULL UNIQUE,
    tenant_id VARCHAR(100),
    endpoint VARCHAR(255) NOT NULL,
    result JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    expires_at TIMESTAMPTZ NOT NULL DEFAULT (NOW() + INTERVAL '24 hours')
);

-- Index for fast key lookups
CREATE INDEX ix_idempotency_keys_key ON idempotency_keys (key);
CREATE INDEX ix_idempotency_keys_expires ON idempotency_keys (expires_at);

-- ============================================================================
-- Step 5: Create Functions for Outbox Processing
-- ============================================================================

-- Function to clean up delivered events
CREATE OR REPLACE FUNCTION cleanup_delivered_outbox_events(hours_old INTEGER DEFAULT 24)
RETURNS INTEGER AS $$
DECLARE
    deleted_count INTEGER;
BEGIN
    DELETE FROM outbox_events
    WHERE status = 'delivered'
    AND delivered_at < NOW() - (hours_old || ' hours')::INTERVAL;

    GET DIAGNOSTICS deleted_count = ROW_COUNT;
    RETURN deleted_count;
END;
$$ LANGUAGE plpgsql;

-- Function to move failed events to dead letter queue
CREATE OR REPLACE FUNCTION move_failed_to_dead_letter(max_retries INTEGER DEFAULT 5)
RETURNS INTEGER AS $$
DECLARE
    moved_count INTEGER;
BEGIN
    INSERT INTO outbox_dead_letters (
        original_event_id, aggregate_type, aggregate_id, event_type,
        payload, tenant_id, correlation_id, error_message, retry_count
    )
    SELECT
        id, aggregate_type, aggregate_id, event_type,
        payload, tenant_id, correlation_id,
        COALESCE(last_error, 'Max retries exceeded'),
        retry_count
    FROM outbox_events
    WHERE status = 'failed'
    AND retry_count >= max_retries;

    GET DIAGNOSTICS moved_count = ROW_COUNT;

    -- Update status to dead_letter
    UPDATE outbox_events
    SET status = 'dead_letter'
    WHERE status = 'failed'
    AND retry_count >= max_retries;

    RETURN moved_count;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- Step 6: Create Views for Monitoring
-- ============================================================================

-- View for pending events
CREATE OR REPLACE VIEW v_pending_events AS
SELECT
    id, aggregate_type, aggregate_id, event_type, tenant_id,
    correlation_id, retry_count, max_retries, created_at,
    NOW() - created_at AS age,
    destination
FROM outbox_events
WHERE status IN ('pending', 'processing')
ORDER BY created_at;

-- View for failed events
CREATE OR REPLACE VIEW v_failed_events AS
SELECT
    id, aggregate_type, aggregate_id, event_type, tenant_id,
    correlation_id, retry_count, max_retries, last_error,
    last_attempt_at, created_at
FROM outbox_events
WHERE status = 'failed'
ORDER BY created_at DESC;

-- View for dead letter queue
CREATE OR REPLACE VIEW v_dead_letters AS
SELECT
    id, original_event_id, aggregate_type, aggregate_id,
    event_type, tenant_id, correlation_id, error_message,
    retry_count, created_at, moved_to_dead_letter_at,
    resolved, resolved_at, resolution_note
FROM outbox_dead_letters
ORDER BY moved_to_dead_letter_at DESC;

-- ============================================================================
-- Step 7: Create Scheduled Job for Outbox Processing
-- ============================================================================

-- Note: In production, this would be called by Celery, APScheduler, or Temporal
-- The following function is called by the background worker

CREATE OR REPLACE FUNCTION process_outbox_batch(batch_size INTEGER DEFAULT 100)
RETURNS TABLE(
    processed INTEGER,
    delivered INTEGER,
    failed INTEGER,
    dead_lettered INTEGER
) AS $$
DECLARE
    v_processed INTEGER := 0;
    v_delivered INTEGER := 0;
    v_failed INTEGER := 0;
    v_dead_lettered INTEGER := 0;
BEGIN
    -- This is a placeholder for the actual processing logic
    -- In practice, the Python background worker handles delivery
    -- This function just updates statistics

    SELECT COUNT(*) INTO v_processed FROM outbox_events WHERE status = 'processing';
    SELECT COUNT(*) INTO v_delivered FROM outbox_events WHERE status = 'delivered';
    SELECT COUNT(*) INTO v_failed FROM outbox_events WHERE status = 'failed';
    SELECT COUNT(*) INTO v_dead_lettered FROM outbox_events WHERE status = 'dead_letter';

    RETURN QUERY SELECT v_processed, v_delivered, v_failed, v_dead_lettered;
END;
$$ LANGUAGE plpgsql;

-- ============================================================================
-- Rollback
-- ============================================================================

-- To rollback this migration:
-- DROP VIEW IF EXISTS v_dead_letters;
-- DROP VIEW IF EXISTS v_failed_events;
-- DROP VIEW IF EXISTS v_pending_events;
-- DROP FUNCTION IF EXISTS process_outbox_batch(INTEGER);
-- DROP FUNCTION IF EXISTS move_failed_to_dead_letter(INTEGER);
-- DROP FUNCTION IF EXISTS cleanup_delivered_outbox_events(INTEGER);
-- DROP TABLE IF EXISTS idempotency_keys;
-- DROP TABLE IF EXISTS saga_states;
-- DROP TABLE IF EXISTS outbox_dead_letters;
-- DROP TABLE IF EXISTS outbox_events;