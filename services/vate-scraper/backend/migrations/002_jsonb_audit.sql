-- Add JSONB support if not exists (extension)
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Alter Companies table to have JSONB
ALTER TABLE companies 
ALTER COLUMN profile_data TYPE JSONB USING profile_data::text::jsonb;

-- Create AuditLogs table
CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    user_id VARCHAR(100),
    action VARCHAR(100) NOT NULL,
    resource_id VARCHAR(100),
    status VARCHAR(50) NOT NULL,
    ip_address VARCHAR(50),
    metadata_json JSONB,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs (user_id);
