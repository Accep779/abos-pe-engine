-- Migration 008: Enhanced Instrumentation
-- Extends deal_stage_history with outcome classification and recovery tracking

ALTER TABLE deal_stage_history 
ADD COLUMN IF NOT EXISTS outcome_category VARCHAR(30),
ADD COLUMN IF NOT EXISTS rejection_reason TEXT,
ADD COLUMN IF NOT EXISTS rejection_category VARCHAR(50),
ADD COLUMN IF NOT EXISTS recovery_action_taken VARCHAR(50),
ADD COLUMN IF NOT EXISTS recovery_success BOOLEAN;

-- Comments for documentation
COMMENT ON COLUMN deal_stage_history.outcome_category IS 'success, rejection, failure, recovery, abandonment';
COMMENT ON COLUMN deal_stage_history.rejection_category IS 'price, fit, timing, competition, other';

-- Indexes for advanced analytics
CREATE INDEX IF NOT EXISTS idx_stage_outcome ON deal_stage_history(outcome_category, stage);
CREATE INDEX IF NOT EXISTS idx_rejection_learning ON deal_stage_history(deal_id, rejection_category) WHERE stage = 'REJECTED';
