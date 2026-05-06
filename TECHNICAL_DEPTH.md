# aBOS PE Engine — Technical Depth

> **What's built, what's stubbed, and what's left to go live.**

---

## System Overview

A fully autonomous private equity acquisition engine. It scrapes acquisition targets, runs AI financial/legal due diligence, calls business owners to qualify them, and manages the deal lifecycle through to acquisition — with a human-in-the-loop checkpoint only when the AI isn't confident enough.

---

## ✅ Built & Verified

### Deal Pipeline (Cephly Temporal)
- **Acquisition Workflow**: Full 7-step pipeline — Seller Call → NDA → DocuSign → Due Diligence → Financial Audit → Legal Audit → Human Approval → Fund Transfer → Acquired
- **Financial Audit**: LLM-powered (Anthropic) with structured risk scoring
- **Legal Audit**: Cross-examination mode using audit results to challenge the deal legally
- **Autonomous Approval**: Adaptive threshold service (cold start: 25, adapts after 10 decisions, clamped 10–40)
- **Human-in-the-Loop**: Command Center approval bridge via Temporal signals
- **Retail Matchmaking**: Post-acquisition growth analysis on acquired entities
- **Shared Models**: Canonical Pydantic schemas (`DealIntakePayload`, `WorkflowSignal`, `HumanApprovalTelemetry`) shared across services

### Seller Qualification (Callum Voice)
- **PE Seller Qualification Skill**: 4 exit-intent questions, signals result back to Cephly
- **Gateway Trigger**: `POST /api/deals/:id/trigger-seller-call` initiates outbound call
- **Workflow Step 0**: Deal workflow pauses up to 3 days for seller response before NDA
- **Fallback**: No phone / Callum offline → deal auto-advances, never blocks
- **Call Summarization**: LLM-powered (AsyncOpenAI) call wrap-up and insights generation
- **Deal Metadata**: `sync_deal_state_to_postgres` activity returns full metadata (phone, name, valuation) to Step 0

### Radar & Scraping (Vate Scraper)
- Scrapes acquisition targets (HVAC, SMB sectors)
- **Phone Extraction**: Best-effort regex extraction for seller contact info
- Feeds deals into Cephly via `/api/deals/intake`

### Observability (VoltAgent Gateway)
- Real-time SSE stream of all agent thoughts to Command Center
- Approval bridge (frontend → Temporal)
- Call evaluation scoring stored in Postgres

### Architecture
- Shared Python models package (`shared-python-models` v0.2.0)
- Centralized env config templates in `/config`
- Dependency versions standardized across all services

---

## 🔶 Stubbed / Partially Wired

| What | Status | Gap |
|---|---|---|
| LiveKit Outbound Call | Gateway logs intent but **doesn't invoke LiveKit API** | Needs LiveKit + Twilio SIP credentials configured |
| HubSpot Sync | Built but marked disconnected (no `HUBSPOT_ACCESS_TOKEN`) | Credential + enable when CRM is set up |
| HubSpot Sync | Built but marked disconnected (no `HUBSPOT_ACCESS_TOKEN`) | Credential + enable when CRM is set up |
| DocuSign | Falls back to email if `DOCUSIGN_API_KEY` not set | Works in dev; needs DocuSign account for production |
| Fund Transfer Signal | Waits 7 days for `confirm_fund_transfer` signal | Manual for now — needs wire confirmation webhook |

---

### 1. LiveKit Outbound Call Integration
**File**: `callum-voice/voltagent-service/src/index.ts`  
The gateway has a `TODO` comment where the LiveKit outbound call API should be invoked. Requires:
- `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` configured
- Twilio SIP connector or LiveKit SIP integration for real phone calls

### 4. Production Infrastructure (Path A)
- **Cloud Postgres** (RDS or Supabase) — replace local Docker Postgres
- **Cloud Redis** (ElastiCache or Upstash)
- **Temporal Cloud** account or self-hosted Temporal cluster
- **CALLUM_URL** set in Cephly's `.env` pointing to deployed Callum service

### 5. Environment Secrets
All `.env.example` templates are in `/config`. The following must be filled for production:
```
ANTHROPIC_API_KEY        → AI audit engine
DOCUSIGN_API_KEY         → NDA dispatch
DEAL_NOTIFICATION_EMAIL  → Fallback NDA email
TOKEN_ENCRYPTION_KEY     → Auth security (required)
LIVEKIT_URL              → Callum outbound calls
LIVEKIT_API_KEY
LIVEKIT_API_SECRET
CALLUM_URL               → Cephly → Callum trigger URL
DATABASE_URL             → Production Postgres
REDIS_URL                → Production Redis
TEMPORAL_ADDRESS         → Production Temporal cluster
```

### 6. CI/CD (Continuous Deployment)
Automated pipeline to test + deploy on every code push. Suggested: GitHub Actions.
- Build Docker images on push to `main`
- Run import + syntax tests
- Deploy to cloud provider (Fly.io, AWS ECS, or Railway)

### 7. End-to-End Smoke Test
One full deal run from Radar → Seller Call → NDA → Audit → Approval → Acquired using real (or staging) credentials.

---

## Deployment Order (When Ready)

```
1. Postgres  →  2. Redis  →  3. Temporal  →  4. Vate Scraper
→  5. Cephly Temporal  →  6. Callum Voice  →  7. VoltAgent Gateway
→  8. Command Center (frontend)
```

Each service has a `Dockerfile` and `Dockerfile.prod`. `docker-compose.yml` in the root ties them all together for local orchestration.
