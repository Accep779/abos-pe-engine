-- backend/migrations/001_initial_schema.sql

-- Enable pgvector extension
CREATE EXTENSION IF NOT EXISTS vector;

-- Bank storage
CREATE TABLE banks (
    id VARCHAR(50) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Company profiles with vector embeddings
CREATE TABLE companies (
    client_id VARCHAR(100) PRIMARY KEY,
    bank_id VARCHAR(50) REFERENCES banks(id),
    name VARCHAR(255),
    embedding vector(768), -- nomic-embed-text dimension
    profile_data JSONB,
    role VARCHAR(20) DEFAULT 'NEUTRAL', -- BUYER, SELLER, NEUTRAL
    revenue DECIMAL(18, 2),
    cash_available DECIMAL(18, 2),
    indexed_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Raw transaction storage
CREATE TABLE transactions_raw (
    id SERIAL PRIMARY KEY,
    bank_id VARCHAR(50) REFERENCES banks(id),
    client_id VARCHAR(100) REFERENCES companies(client_id),
    date TIMESTAMP NOT NULL,
    amount DECIMAL(18, 2) NOT NULL,
    description TEXT,
    balance DECIMAL(18, 2),
    counterparty VARCHAR(255),
    is_suspicious BOOLEAN DEFAULT FALSE,
    ingested_at TIMESTAMP DEFAULT NOW()
);

-- Indices for performance
CREATE INDEX idx_companies_bank ON companies(bank_id);
CREATE INDEX idx_companies_role ON companies(role);
CREATE INDEX idx_transactions_client ON transactions_raw(client_id, date DESC);
CREATE INDEX idx_companies_embedding ON companies USING ivfflat (embedding vector_cosine_ops);

-- Deal opportunities
CREATE TABLE deal_opportunities (
    id SERIAL PRIMARY KEY,
    seller_id VARCHAR(100) REFERENCES companies(client_id),
    buyer_id VARCHAR(100) REFERENCES companies(client_id),
    match_score DECIMAL(5, 2),
    synergy_type VARCHAR(50),
    rationale TEXT,
    stage VARCHAR(20) DEFAULT 'IDENTIFIED',
    created_at TIMESTAMP DEFAULT NOW(),
    assigned_rm VARCHAR(100),
    notes TEXT
);

CREATE INDEX idx_opportunities_seller ON deal_opportunities(seller_id);
CREATE INDEX idx_opportunities_buyer ON deal_opportunities(buyer_id);
