-- Migration 006: Audit Expansion
-- Adds file storage and retention support to Audit system

-- 1. Create or Update audit_exports
CREATE TABLE IF NOT EXISTS audit_exports (
    id SERIAL PRIMARY KEY,
    deal_id INTEGER NOT NULL REFERENCES deal_opportunities(id),
    export_type VARCHAR(50) NOT NULL,
    file_path VARCHAR(512),
    file_hash VARCHAR(64),
    file_size_bytes BIGINT,
    exported_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    exported_by VARCHAR(100) NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_exports_deal ON audit_exports(deal_id);

-- 2. Create audit_retention_policy
CREATE TABLE IF NOT EXISTS audit_retention_policy (
    data_type VARCHAR(100) PRIMARY KEY,
    retention_years INTEGER DEFAULT 7,
    auto_archive BOOLEAN DEFAULT TRUE,
    compliance_standard VARCHAR(100),
    last_reviewed TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    next_review TIMESTAMP WITH TIME ZONE
);

-- Seed basic policies
INSERT INTO audit_retention_policy (data_type, retention_years, compliance_standard, next_review)
VALUES 
('audit_reports', 7, 'SEC Rule 17a-4', NOW() + INTERVAL '1 year'),
('thought_logs', 3, 'Internal Policy', NOW() + INTERVAL '1 year'),
('transaction_raw', 5, 'Anti-Money Laundering', NOW() + INTERVAL '1 year')
ON CONFLICT (data_type) DO NOTHING;

COMMENT ON TABLE audit_exports IS 'Archives of generated audit reports with encryption-at-rest support';
COMMENT ON TABLE audit_retention_policy IS 'Regulatory and company data retention settings';
