-- Migration 007: Deal Stage History
-- Tracks duration of each stage to measure peak velocity and bottlenecks

CREATE TABLE IF NOT EXISTS deal_stage_history (
    id SERIAL PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deal_opportunities(id) ON DELETE CASCADE,
    stage VARCHAR(30) NOT NULL,
    entered_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    exited_at TIMESTAMP WITH TIME ZONE,
    duration_seconds INTEGER,
    rm_id VARCHAR(100) -- Internal user who triggered the transition
);

CREATE INDEX IF NOT EXISTS idx_deal_stage_history_deal ON deal_stage_history(deal_id);
CREATE INDEX IF NOT EXISTS idx_deal_stage_history_stage ON deal_stage_history(stage);

COMMENT ON TABLE deal_stage_history IS 'Audit trail of deal stage durations for speed analytics';
