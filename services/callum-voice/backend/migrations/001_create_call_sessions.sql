-- Call Sessions Migration
-- Phase 1.2: Call Status Webhooks
-- Creates table for tracking LiveKit room sessions

-- Migration: 001_create_call_sessions.sql
-- Created: 2026-03-28

-- ============================================================================
-- Call Sessions Table
-- ============================================================================

CREATE TABLE IF NOT EXISTS call_sessions (
    -- Primary key
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Foreign key to deal
    deal_id VARCHAR(36) NOT NULL,

    -- LiveKit room identification
    room_name VARCHAR(255) NOT NULL UNIQUE,
    room_sid VARCHAR(255),

    -- Call status
    status VARCHAR(50) DEFAULT 'initiated' NOT NULL,

    -- Participant information
    participant_identity VARCHAR(255),
    participant_sid VARCHAR(255),

    -- SIP information
    sip_uri VARCHAR(255),
    caller_id VARCHAR(50),

    -- Timing
    started_at TIMESTAMP,
    connected_at TIMESTAMP,
    ended_at TIMESTAMP,
    duration_seconds INTEGER,

    -- Failure handling
    failure_reason TEXT,
    disconnect_code VARCHAR(50),

    -- Qualification result (populated by AI agent)
    skill_completed VARCHAR(10) DEFAULT 'false',
    skill_outcome VARCHAR(50),  -- qualified, not_qualified, callback
    qualification_result JSONB,

    -- Metadata
    call_metadata JSONB,

    -- Timestamps
    created_at TIMESTAMP DEFAULT NOW() NOT NULL,
    updated_at TIMESTAMP DEFAULT NOW() NOT NULL,

    -- Foreign key constraint (optional - uncomment if deals table exists)
    -- CONSTRAINT fk_deal FOREIGN KEY (deal_id) REFERENCES deals(id) ON DELETE CASCADE
);

-- ============================================================================
-- Indexes
-- ============================================================================

-- Index on deal_id for fast lookups by deal
CREATE INDEX IF NOT EXISTS idx_call_sessions_deal_id ON call_sessions(deal_id);

-- Index on status for filtering by call state
CREATE INDEX IF NOT EXISTS idx_call_sessions_status ON call_sessions(status);

-- Index on room_name for webhook lookups (already unique)
CREATE INDEX IF NOT EXISTS idx_call_sessions_room_name ON call_sessions(room_name);

-- Index on created_at for time-based queries
CREATE INDEX IF NOT EXISTS idx_call_sessions_created_at ON call_sessions(created_at);

-- Composite index for common query: find active calls by deal
CREATE INDEX IF NOT EXISTS idx_call_sessions_deal_status ON call_sessions(deal_id, status);

-- ============================================================================
-- Trigger for updated_at
-- ============================================================================

CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ language 'plpgsql';

CREATE TRIGGER update_call_sessions_updated_at
    BEFORE UPDATE ON call_sessions
    FOR EACH ROW
    EXECUTE FUNCTION update_updated_at_column();

-- ============================================================================
-- Comments
-- ============================================================================

COMMENT ON TABLE call_sessions IS 'Tracks LiveKit room sessions for PE seller qualification calls';
COMMENT ON COLUMN call_sessions.id IS 'Unique identifier for the call session';
COMMENT ON COLUMN call_sessions.deal_id IS 'Foreign key to the deal being qualified';
COMMENT ON COLUMN call_sessions.room_name IS 'Unique LiveKit room name';
COMMENT ON COLUMN call_sessions.room_sid IS 'LiveKit room SID';
COMMENT ON COLUMN call_sessions.status IS 'Call status: initiated, ringing, connected, completed, failed, no_answer, timeout, disconnected';
COMMENT ON COLUMN call_sessions.participant_identity IS 'Identity of the seller participant';
COMMENT ON COLUMN call_sessions.sip_uri IS 'SIP URI used for the outbound call';
COMMENT ON COLUMN call_sessions.caller_id IS 'Phone number shown to the seller';
COMMENT ON COLUMN call_sessions.started_at IS 'When the call was initiated';
COMMENT ON COLUMN call_sessions.connected_at IS 'When the seller answered';
COMMENT ON COLUMN call_sessions.ended_at IS 'When the call ended';
COMMENT ON COLUMN call_sessions.duration_seconds IS 'Call duration in seconds';
COMMENT ON COLUMN call_sessions.failure_reason IS 'Reason for call failure if status is failed';
COMMENT ON COLUMN call_sessions.skill_completed IS 'Whether the AI skill completed (true/false)';
COMMENT ON COLUMN call_sessions.skill_outcome IS 'Result of the qualification: qualified, not_qualified, callback';
COMMENT ON COLUMN call_sessions.qualification_result IS 'Detailed qualification result from AI agent';

-- ============================================================================
-- Rollback
-- ============================================================================

-- To rollback this migration:
-- DROP TRIGGER IF EXISTS update_call_sessions_updated_at ON call_sessions;
-- DROP FUNCTION IF EXISTS update_updated_at_column();
-- DROP TABLE IF EXISTS call_sessions;