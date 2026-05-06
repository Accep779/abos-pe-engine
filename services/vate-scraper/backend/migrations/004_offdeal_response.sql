-- Migration 004: OffDeal Competitive Response - Speed Tracking + CIM Support
-- Created: 2026-02-06
-- Purpose: Add deal stage history for speed instrumentation, audit retention policy, 
--          and CIM generation metadata tables

-- ============================================
-- PHASE 2: Speed Instrumentation Tables
-- ============================================

-- Track time spent in each deal stage for bottleneck detection
CREATE TABLE IF NOT EXISTS deal_stage_history (
    id SERIAL PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deal_opportunities(id) ON DELETE CASCADE,
    stage VARCHAR(50) NOT NULL,
    entered_at TIMESTAMP NOT NULL DEFAULT NOW(),
    exited_at TIMESTAMP,
    duration_hours DECIMAL(10,2),
    triggered_by VARCHAR(100),  -- Agent name or RM ID
    blocking_events JSONB DEFAULT '[]',
    metadata_json JSONB DEFAULT '{}',
    
    CONSTRAINT positive_duration CHECK (duration_hours IS NULL OR duration_hours >= 0)
);

CREATE INDEX idx_deal_stage_history_deal ON deal_stage_history(deal_id, entered_at);
CREATE INDEX idx_deal_stage_history_slow ON deal_stage_history(duration_hours) 
    WHERE duration_hours > 48;
CREATE INDEX idx_deal_stage_history_stage ON deal_stage_history(stage);

-- Speed alerting rules configuration
CREATE TABLE IF NOT EXISTS speed_alert_rules (
    id SERIAL PRIMARY KEY,
    bank_id VARCHAR(50) REFERENCES banks(id),
    rule_type VARCHAR(50) NOT NULL,  -- 'bottleneck_detected', 'time_to_offer_at_risk'
    threshold_hours INTEGER NOT NULL,
    notify_roles JSONB NOT NULL,  -- [{"role": "rm", "channel": "in_app", "delay_hours": 0}]
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT NOW()
);

-- ============================================
-- PHASE 1: CIM Generation Tables
-- ============================================

-- Track CIM generation history
CREATE TABLE IF NOT EXISTS cim_generations (
    id SERIAL PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deal_opportunities(id),
    generated_at TIMESTAMP DEFAULT NOW(),
    total_sections INTEGER NOT NULL,
    total_pages INTEGER,
    generation_time_seconds INTEGER,
    avg_confidence DECIMAL(3,2),
    pptx_path TEXT,
    docx_path TEXT,
    xlsx_path TEXT,
    status VARCHAR(50) DEFAULT 'pending',  -- pending, generating, completed, failed
    error_message TEXT,
    generated_by VARCHAR(100),  -- User or system trigger
    review_status VARCHAR(50) DEFAULT 'pending'  -- pending, approved, needs_revision
);

CREATE INDEX idx_cim_generations_deal ON cim_generations(deal_id);

-- Individual CIM sections for tracking and regeneration
CREATE TABLE IF NOT EXISTS cim_sections (
    id SERIAL PRIMARY KEY,
    cim_id INTEGER NOT NULL REFERENCES cim_generations(id) ON DELETE CASCADE,
    section_number VARCHAR(10) NOT NULL,  -- "1.0", "1.1", etc.
    title VARCHAR(255) NOT NULL,
    content_markdown TEXT,
    data_sources JSONB DEFAULT '[]',  -- Which agents/documents fed this
    confidence_score DECIMAL(3,2),
    generated_by VARCHAR(100),  -- Agent name
    review_status VARCHAR(50) DEFAULT 'pending',  -- pending, approved, needs_revision
    dependencies JSONB DEFAULT '[]',  -- Other section numbers this depends on
    generation_time_ms INTEGER,
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP
);

CREATE INDEX idx_cim_sections_cim ON cim_sections(cim_id);
CREATE INDEX idx_cim_sections_status ON cim_sections(review_status);

-- ============================================
-- PHASE 4: Audit Trail Enhancement
-- ============================================

-- Add sealing to thought logs for immutability
ALTER TABLE thought_logs 
    ADD COLUMN IF NOT EXISTS is_sealed BOOLEAN DEFAULT false,
    ADD COLUMN IF NOT EXISTS sealed_at TIMESTAMP;

-- Audit retention policy per bank
CREATE TABLE IF NOT EXISTS audit_retention_policy (
    id SERIAL PRIMARY KEY,
    bank_id VARCHAR(50) REFERENCES banks(id),
    retention_years INTEGER DEFAULT 7,  -- SEC standard
    auto_archive_after_days INTEGER DEFAULT 365,
    glacier_storage BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Audit export history
CREATE TABLE IF NOT EXISTS audit_exports (
    id SERIAL PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deal_opportunities(id),
    exported_by VARCHAR(100) NOT NULL,  -- User ID
    export_format VARCHAR(20) NOT NULL,  -- pdf, json, csv
    file_path TEXT,
    thought_log_count INTEGER,
    exported_at TIMESTAMP DEFAULT NOW()
);

CREATE INDEX idx_audit_exports_deal ON audit_exports(deal_id);

-- ============================================
-- PHASE 3: External Data Enhancement
-- ============================================

-- External data source configuration
CREATE TABLE IF NOT EXISTS external_buyer_sources (
    id SERIAL PRIMARY KEY,
    source_name VARCHAR(50) NOT NULL UNIQUE,
    source_type VARCHAR(20) NOT NULL,  -- 'api', 'scraper', 'partner'
    config JSONB NOT NULL,
    rate_limit_per_minute INTEGER DEFAULT 60,
    confidence_weight DECIMAL(3,2) DEFAULT 0.70,  -- Weight for match scoring
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Cache for external company data
CREATE TABLE IF NOT EXISTS external_company_cache (
    id SERIAL PRIMARY KEY,
    source_id INTEGER REFERENCES external_buyer_sources(id),
    external_id VARCHAR(255) NOT NULL,
    company_name VARCHAR(255) NOT NULL,
    industry VARCHAR(100),
    data JSONB NOT NULL,
    confidence_score DECIMAL(3,2),
    last_updated TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP NOT NULL,
    
    CONSTRAINT unique_source_external_id UNIQUE(source_id, external_id)
);

CREATE INDEX idx_external_cache_expires ON external_company_cache(expires_at) 
    WHERE expires_at > NOW();
CREATE INDEX idx_external_cache_search ON external_company_cache 
    USING GIN (data);

-- Add external enrichment tracking to deals
ALTER TABLE deal_opportunities 
    ADD COLUMN IF NOT EXISTS external_enrichment_id INTEGER,
    ADD COLUMN IF NOT EXISTS external_buyer_count INTEGER DEFAULT 0,
    ADD COLUMN IF NOT EXISTS enrichment_confidence_avg DECIMAL(3,2);

-- Seed default external sources
INSERT INTO external_buyer_sources (source_name, source_type, config, confidence_weight) 
VALUES 
    ('news_signals', 'scraper', '{"endpoint": "newsapi", "keywords": ["acquisition", "merger", "pe"]}', 0.40),
    ('state_filings', 'api', '{"endpoint": "opencorporates", "regions": ["US"]}', 0.50),
    ('crunchbase', 'api', '{"endpoint": "api.crunchbase.com", "tier": "free"}', 0.70)
ON CONFLICT (source_name) DO NOTHING;
