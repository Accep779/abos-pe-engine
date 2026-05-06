# aBOS Production Implementation Plan - Detailed Task Breakdown

> **Generated:** 2026-03-27
> **Total Phases:** 10 (Phases 0-9)
> **Estimated Total Effort:** 10-14 weeks with 2-3 engineers

---

## Phase 0: Foundations

**Phase Goal:** Establish the engineering infrastructure that everything else depends on. No feature work until this is done.
**Timeline:** Week 1-2

---

### Task 0.1: Test Coverage Baseline
- **ID**: phase0-1
- **Description**: Before touching production-blocking issues, establish a test baseline so regressions are caught immediately. Add comprehensive tests for acquisition activities, autonomy thresholds, and contract tests at shared package boundaries.
- **Dependencies**: None
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Integration tests for 7 acquisition activities in `acquisition_activities.py`
  - Unit tests for `autonomy_threshold.py` covering cold-start, adaptation triggers, and clamping
  - Contract tests at `shared-python-models` package boundary
  - Coverage report showing 60%+ line coverage on `services/cephly-temporal/backend/`
- **Acceptance Criteria**:
  - [ ] All 7 acquisition activities have integration tests covering happy path and graceful degradation fallbacks (auto-qualify, email NDA, local file fallback)
  - [ ] `autonomy_threshold.py` has unit tests covering cold-start behavior, 10-decision adaptation trigger, and 10/40 clamp
  - [ ] Contract tests exist for `DealIntakePayload` and `WorkflowSignal` schemas
  - [ ] CI pipeline includes coverage reporting
  - [ ] 60% line coverage minimum achieved on cephly-temporal backend

---

### Task 0.2: CI/CD Pipeline Setup
- **ID**: phase0-2
- **Description**: Set up GitHub Actions (or equivalent) with full pipeline: lint → type-check → unit tests → integration tests → build → deploy. Configure branch protection and separate deployment environments.
- **Dependencies**: phase0-1
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - GitHub Actions workflow files for all services
  - Branch protection rules configured
  - Separate deployment environments: dev, staging, production
  - Staging environment mirrors production infrastructure
- **Acceptance Criteria**:
  - [ ] GitHub Actions workflow exists with stages: lint, type-check, unit tests, integration tests, build, deploy
  - [ ] Branch protection rule prevents PR merges without passing full pipeline
  - [ ] Dev environment configured and accessible
  - [ ] Staging environment configured and accessible with production-like infrastructure
  - [ ] Production environment configured with manual approval gate
  - [ ] Pipeline notifications configured for failures

---

### Task 0.3: Secrets and Configuration Management
- **ID**: phase0-3
- **Description**: Audit all hardcoded credentials and environment variables across all services. Migrate to a secrets manager and document every required environment variable.
- **Dependencies**: None
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Audit report of all hardcoded credentials and environment variables
  - Migration to secrets manager (AWS Secrets Manager, GCP Secret Manager, or HashiCorp Vault)
  - `.env.example` files per service documenting all required variables
  - Onboarding checklist template based on environment variables
- **Acceptance Criteria**:
  - [ ] All hardcoded credentials identified and catalogued
  - [ ] No hardcoded secrets remain in codebase
  - [ ] Secrets manager integration complete for all services
  - [ ] `.env.example` exists for each service with all required variables documented
  - [ ] Documentation includes description, type, and example for each variable
  - [ ] Onboarding checklist template created

---

### Task 0.4: Observability Stack
- **ID**: phase0-4
- **Description**: Deploy structured logging aggregator before making other changes. Configure alerting on critical metrics and add dead-letter counter for thought ingestion failures.
- **Dependencies**: None
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Structured logging aggregator deployed (Datadog, Grafana Loki, or equivalent)
  - Alerting rules configured for critical metrics
  - Dead-letter counter for `thought_logger.py` failures
  - Observability dashboard for key metrics
- **Acceptance Criteria**:
  - [ ] Logging aggregator receiving logs from all services
  - [ ] Alert configured for workflow activity failure rate threshold
  - [ ] Alert configured for LLM API error rate threshold
  - [ ] Alert configured for PostgreSQL connection pool exhaustion
  - [ ] Alert configured for thought ingestion failures
  - [ ] Dead-letter counter implemented for thought_logger.py fire-and-forget pattern
  - [ ] Dashboard exists showing key operational metrics

---

## Phase 1: LiveKit Voice Integration

**Phase Goal:** Implement the critical voice qualification capability - the primary user-facing feature.
**Timeline:** Week 2-3
**Why First:** If calls cannot be placed, users cannot do anything. This must work before any other user-facing work begins.

---

### Task 1.1: Implement LiveKit SIP Outbound Call API
- **ID**: phase1-1
- **Description**: Implement the TODO stub in `callum-voice/voltagent-service/src/index.ts` for outbound voice calls. Include proper credential management, call creation request formatting, and timeout handling.
- **Dependencies**: phase0-3, phase0-4
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - LiveKit SIP outbound call implementation
  - Credential configuration for `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`
  - Twilio SIP trunk configuration
  - Call timeout handling (90 seconds ring timeout)
- **Acceptance Criteria**:
  - [ ] TODO stub in `callum-voice/voltagent-service/src/index.ts` is implemented
  - [ ] Credentials stored in secrets manager and accessible to service
  - [ ] Call creation includes participant identity, room name (tied to deal_id), and SIP URI
  - [ ] 90-second ring timeout configured with explicit failure handling
  - [ ] Integration tests verify call creation flow
  - [ ] Error handling for LiveKit API failures implemented

---

### Task 1.2: Implement Call Status Webhooks
- **ID**: phase1-2
- **Description**: Add webhook handler endpoint in Callum service for LiveKit events. Map webhook events to workflow signals and store call status transitions.
- **Dependencies**: phase1-1
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Webhook handler endpoint in Callum service
  - Webhook event mapping to workflow signals
  - `CallSession` table schema and implementation
  - Call status transition tracking
- **Acceptance Criteria**:
  - [ ] Webhook handler endpoint exists at `/webhooks/livekit`
  - [ ] Handler processes: room_started, participant_joined, participant_left, room_finished
  - [ ] `participant_left` before skill completion triggers `call_failed` signal
  - [ ] `room_finished` after skill completion allows Cephly callback to proceed
  - [ ] `CallSession` table exists with fields: deal_id, room_name, status, started_at, ended_at
  - [ ] Call status transitions are logged and queryable

---

### Task 1.3: End-to-End Call Testing
- **ID**: phase1-3
- **Description**: Test with real phone numbers in staging before any user traffic. Verify the full loop and document latency at each step.
- **Dependencies**: phase1-2, phase0-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - End-to-end test results with real phone numbers
  - Latency documentation for each step
  - Timeout adjustment recommendations
  - Production readiness checklist for voice calls
- **Acceptance Criteria**:
  - [ ] Full loop tested: workflow triggers call → LiveKit dials → `PESellerQualificationSkill` runs → result POSTs to `/api/deals/{deal_id}/seller-result` → workflow advances
  - [ ] Test completed with real phone numbers in staging
  - [ ] Latency documented at each step: workflow trigger, call dial, skill execution, callback
  - [ ] HTTP timeout to Cephly evaluated and adjusted if needed
  - [ ] Call success rate >95% in staging
  - [ ] Documentation exists for troubleshooting call failures

---

## Phase 2: Multi-Tenancy

**Phase Goal:** Implement tenant isolation throughout the system.
**Timeline:** Week 3-6
**Why Second:** Multi-tenancy touches every database query. Must be implemented before onboarding any user - a single-tenant schema means one user can see another user's deal data.

---

### Task 2.1: Schema Migration - Add tenant_id to All Tables
- **ID**: phase2-1
- **Description**: Add `tenant_id` UUID column to all domain tables. Follow safe migration strategy: nullable first, backfill with default tenant, then NOT NULL constraint.
- **Dependencies**: phase1-3, phase0-4
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - Migration scripts for adding `tenant_id` to Deal table
  - Migration scripts for adding `tenant_id` to AgentThought table
  - Migration scripts for adding `tenant_id` to CallSession table
  - Migration scripts for adding `tenant_id` to other domain tables
  - `tenants` table creation script
  - Composite indexes on `(tenant_id, id)`
- **Acceptance Criteria**:
  - [ ] `tenant_id` column added to `Deal` table (non-nullable, foreign key to `tenants`)
  - [ ] `tenant_id` column added to `AgentThought` table
  - [ ] `tenant_id` column added to `CallSession` table
  - [ ] All other domain tables have `tenant_id` column
  - [ ] `tenants` table exists with UUID primary key and default tenant record
  - [ ] Existing rows backfilled with default tenant ID
  - [ ] Composite indexes created on `(tenant_id, id)` for high-query tables
  - [ ] Migration tested on staging database with production data clone
  - [ ] Rollback script written and tested

---

### Task 2.2: Repository Layer - Enforce Tenant Scoping
- **ID**: phase2-2
- **Description**: Inject `tenant_id` at repository layer. Create TenantContext dependency and TenantScopedSession wrapper. Add linter/test assertion to prevent cross-tenant queries.
- **Dependencies**: phase2-1
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - `TenantContext` FastAPI dependency
  - `TenantScopedSession` wrapper for automatic WHERE clause injection
  - Repository layer refactoring for all domain repositories
  - Linter/test assertion preventing unscoped queries
- **Acceptance Criteria**:
  - [ ] `TenantContext` dependency extracts `tenant_id` from JWT or API key
  - [ ] `TenantScopedSession` automatically appends `WHERE tenant_id = :tenant_id` to queries
  - [ ] All repositories updated to require `TenantContext`
  - [ ] No repository function can be called without tenant context (enforced by linter/tests)
  - [ ] Unit tests verify tenant isolation at repository layer
  - [ ] Cross-tenant data access is rejected

---

### Task 2.3: Temporal Workflow Isolation
- **ID**: phase2-3
- **Description**: Ensure Temporal workflows are tenant-scoped to prevent signal cross-contamination. Prefix workflow IDs and task queues with tenant identifiers.
- **Dependencies**: phase2-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Workflow ID prefixing with `{tenant_id}::{deal_id}`
  - Task queue prefixing for optional per-tenant worker isolation
  - `tenant_id` added to all workflow input payloads
  - Activity updates for tenant-scoped database queries
- **Acceptance Criteria**:
  - [ ] All workflow IDs prefixed with `{tenant_id}::{deal_id}` format
  - [ ] Task queues can be prefixed with tenant ID for isolation
  - [ ] `tenant_id` included in all workflow input payloads
  - [ ] Activities updated to use `tenant_id` from payload for database queries
  - [ ] Cross-tenant workflow signal contamination prevented
  - [ ] Existing workflows migrated to new ID format

---

### Task 2.4: Tenant Provisioning API
- **ID**: phase2-4
- **Description**: Create admin-only API endpoints for tenant provisioning. Include tenant record creation, API key generation, and default configuration.
- **Dependencies**: phase2-3
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - `POST /admin/tenants` endpoint for tenant creation
  - `GET /admin/tenants/{tenant_id}` endpoint for tenant status
  - API key generation and secure delivery mechanism
  - Per-tenant configuration storage (autonomy threshold, LLM provider, webhook URLs)
- **Acceptance Criteria**:
  - [ ] `POST /admin/tenants` creates tenant record, generates API key, provisions default config
  - [ ] `GET /admin/tenants/{tenant_id}` returns tenant status and configuration
  - [ ] Admin-only authentication separate from user-facing API
  - [ ] API keys generated securely and delivered to tenant admin
  - [ ] Per-tenant configuration includes: autonomy threshold overrides, LLM provider preference, webhook URLs
  - [ ] Configuration is editable via admin API

---

### Task 2.5: Row-Level Security (Optional but Recommended)
- **ID**: phase2-5
- **Description**: Implement PostgreSQL row-level security policies as defense-in-depth in addition to application-layer scoping.
- **Dependencies**: phase2-4
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - RLS policies enabled on all tenant-scoped tables
  - Policy configuration for tenant isolation
  - Application integration for setting tenant context
  - Performance impact assessment
- **Acceptance Criteria**:
  - [ ] RLS enabled on `deals` table with `tenant_isolation` policy
  - [ ] RLS enabled on `agent_thoughts` table
  - [ ] RLS enabled on `call_sessions` table
  - [ ] Application sets `app.current_tenant_id` before queries
  - [ ] Even SQL injection or query-layer bug cannot leak cross-tenant data
  - [ ] Performance impact measured and acceptable

---

## Phase 3: LLM Provider Abstraction

**Phase Goal:** Replace hardcoded provider clients with a provider-agnostic interface.
**Timeline:** Week 6-7
**Why Third:** Hardcoded clients in `financial_agent.py` and `legal_agent.py` make the system brittle. A single provider outage takes down all audits.

---

### Task 3.1: Define the LLMClient Interface
- **ID**: phase3-1
- **Description**: Create a provider-agnostic interface that all LLM adapters will implement. Define the protocol and response structures.
- **Dependencies**: phase2-5 (or phase2-4)
- **Estimated Effort**: 1-2 days
- **Deliverables**:
  - `LLMClient` Protocol class definition
  - `LLMResponse` dataclass with content, model, usage, stop_reason
  - `Message` and `TokenUsage` type definitions
  - Interface documentation
- **Acceptance Criteria**:
  - [ ] `LLMClient` Protocol defined with `complete()` method
  - [ ] Method signature includes: messages, system, max_tokens, temperature parameters
  - [ ] `LLMResponse` contains: content (str), model (str), usage (TokenUsage), stop_reason (str)
  - [ ] `Message` type supports role/content structure
  - [ ] `TokenUsage` tracks input/output tokens
  - [ ] Interface is async-compatible

---

### Task 3.2: Implement Provider Adapters
- **ID**: phase3-2
- **Description**: Create adapter classes for Anthropic, OpenAI, and Ollama that translate the generic interface to provider-specific requests.
- **Dependencies**: phase3-1
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - `AnthropicAdapter` implementation
  - `OpenAIAdapter` implementation
  - `OllamaAdapter` implementation
  - Adapter factory for provider selection
  - Error handling and retry logic per adapter
- **Acceptance Criteria**:
  - [ ] `AnthropicAdapter` wraps `client.messages.create` with proper request/response translation
  - [ ] `OpenAIAdapter` wraps `client.chat.completions.create` with proper translation
  - [ ] `OllamaAdapter` wraps local Ollama HTTP API
  - [ ] Each adapter handles provider-specific errors and exceptions
  - [ ] Adapter factory selects correct adapter based on configuration
  - [ ] Unit tests for each adapter with mocked provider responses

---

### Task 3.3: Inject Configured Client into Agents
- **ID**: phase3-3
- **Description**: Refactor `BaseSpecialistAgent` to accept injected `LLMClient`. Update all agent implementations and add per-tenant LLM configuration with automatic fallback.
- **Dependencies**: phase3-2
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - Refactored `BaseSpecialistAgent` with injected client
  - Updated `FinancialSpecialistAgent` and `LegalSpecialistAgent`
  - Per-tenant LLM configuration (primary provider, fallback provider, model, timeout)
  - Automatic fallback implementation
- **Acceptance Criteria**:
  - [ ] `BaseSpecialistAgent` constructor accepts `LLMClient` parameter
  - [ ] Agents do not instantiate provider clients internally
  - [ ] `FinancialSpecialistAgent` uses injected client
  - [ ] `LegalSpecialistAgent` uses injected client
  - [ ] Per-tenant LLM configuration stored and retrievable
  - [ ] Automatic fallback triggers on rate limit or server error
  - [ ] Fallback retry succeeds before failing activity
  - [ ] Configuration supports: primary provider, fallback provider, model name, timeout

---

### Task 3.4: Add LLM Response Caching (Optional)
- **ID**: phase3-4
- **Description**: Implement Redis-backed cache for LLM responses to reduce API costs. Cache keyed on prompt hash with short TTL.
- **Dependencies**: phase3-3
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Redis-backed cache implementation for LLM responses
  - Cache key generation based on prompt hash
  - TTL configuration (1 hour default)
  - Per-agent opt-in configuration
  - Cache hit/miss metrics
- **Acceptance Criteria**:
  - [ ] Cache implementation using existing Redis dependency
  - [ ] Cache key based on hash of system_prompt + user_prompt
  - [ ] TTL set to 1 hour by default
  - [ ] Caching is opt-in per agent
  - [ ] Cache hit/miss metrics collected and visible
  - [ ] Cache does not affect response content
  - [ ] Cache invalidation on configuration changes

---

## Phase 4: Workflow Versioning

**Phase Goal:** Enable safe deployment of workflow updates without breaking in-flight deals.
**Timeline:** Week 7-8
**Why Fourth:** Once users are onboarding and deals are in-flight, you cannot deploy new workflow logic without breaking those deals.

---

### Task 4.1: Add Explicit Versioning to CampaignWorkflow
- **ID**: phase4-1
- **Description**: Audit CampaignWorkflow and add versioning markers using Temporal's `workflow.patched()` API. Document versioning policy.
- **Dependencies**: phase3-4 (or phase3-3)
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Audit of all change points in CampaignWorkflow
  - `workflow.patched()` markers at each change point
  - Versioning policy document
  - Migration guide for workflow changes
- **Acceptance Criteria**:
  - [ ] CampaignWorkflow audited for all logic change points
  - [ ] `workflow.patched()` guards added at each change point
  - [ ] Each guard has unique, descriptive name
  - [ ] New code paths properly isolated from old code paths
  - [ ] Versioning policy documented: every control flow change requires `workflow.patched()` guard
  - [ ] Migration guide exists for applying versioning to future changes

---

### Task 4.2: Version Activity Names
- **ID**: phase4-2
- **Description**: When activity interfaces change, introduce under new name rather than modifying existing. Support both old and new activity workers during transition.
- **Dependencies**: phase4-1
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Activity naming convention documented
  - Activity versioning strategy implemented
  - Support for running old and new activity workers simultaneously
  - Worker configuration for versioned activities
- **Acceptance Criteria**:
  - [ ] Activity naming convention established: `trigger_financial_audit` → `trigger_financial_audit_v2`
  - [ ] New activities use new names when interface changes
  - [ ] Old activity workers remain deployable alongside new workers
  - [ ] In-flight workflows continue using original activity versions
  - [ ] Worker configuration supports versioned task queues
  - [ ] Documentation exists for activity versioning lifecycle

---

### Task 4.3: Workflow Draining Strategy
- **ID**: phase4-3
- **Description**: Define and document process for deploying breaking changes. Include monitoring dashboards and decommission criteria.
- **Dependencies**: phase4-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Workflow draining runbook
  - Deployment process for breaking changes
  - Temporal dashboard configuration for monitoring
  - Decommission criteria and procedures
- **Acceptance Criteria**:
  - [ ] Runbook documents: deploy new alongside old, new workflows on new code, old continue on old
  - [ ] Temporal dashboard shows open workflow count on old task queue
  - [ ] Monitoring alerts when old workflow count drops to zero
  - [ ] Decommission procedure for old workers documented
  - [ ] All engineers reviewed and acknowledged runbook
  - [ ] Test deployment executed following runbook in staging

---

### Task 4.4: Workflow State Migration Tooling
- **ID**: phase4-4
- **Description**: Implement admin endpoint for migrating workflows mid-execution. Verify WorkflowSignal contracts support serialization and restoration.
- **Dependencies**: phase4-3
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - `workflow_migrate` admin endpoint
  - Workflow termination and restart logic
  - State serialization/restoration verification
  - `WorkflowSignal` contract validation
- **Acceptance Criteria**:
  - [ ] `POST /admin/workflows/{workflow_id}/migrate` endpoint exists
  - [ ] Endpoint terminates old workflow safely
  - [ ] Endpoint starts new workflow from last completed checkpoint
  - [ ] `WorkflowSignal` schemas support serialization/restoration
  - [ ] Migration preserves deal state and context
  - [ ] Admin-only authentication enforced
  - [ ] Audit logging for all migrations

---

## Phase 5: Thought Storage and Data Retention

**Phase Goal:** Address operational pain from thought storage growth before it becomes critical.
**Timeline:** Week 8-9
**Why Fifth:** Not a hard launch blocker, but will cause operational pain within weeks if not addressed.

---

### Task 5.1: Time-Based Table Partitioning
- **ID**: phase5-1
- **Description**: Partition `AgentThought` table by month using PostgreSQL declarative partitioning. Create automation for future partition creation.
- **Dependencies**: phase2-1
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Partitioned `agent_thoughts` table schema
  - Monthly partition creation scripts
  - Automated partition creation job (pg_cron or Celery beat)
  - Partition management utilities
- **Acceptance Criteria**:
  - [ ] `agent_thoughts` table partitioned by RANGE on `created_at`
  - [ ] Monthly partitions created for next 3 months
  - [ ] Automated job creates next-month partition automatically
  - [ ] Existing data migrated to appropriate partitions
  - [ ] Query performance maintained or improved
  - [ ] Partition pruning verified in query plans

---

### Task 5.2: Retention Policy Implementation
- **ID**: phase5-2
- **Description**: Implement configurable retention per tenant: hot storage (90 days), archive to S3 as Parquet, delete after confirmation.
- **Dependencies**: phase5-1, phase2-4
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - Hot storage configuration (90 days in PostgreSQL)
  - S3 archive export to Parquet format
  - Archive confirmation and deletion logic
  - `retention_days` field in tenant configuration
  - Retention policy execution job
- **Acceptance Criteria**:
  - [ ] Data older than 90 days identified for archival
  - [ ] Export to S3 as Parquet format implemented
  - [ ] Athena-queryable schema for archived data
  - [ ] Archive confirmation received before deletion
  - [ ] Data deleted from PostgreSQL after confirmed archive
  - [ ] `retention_days` configurable per tenant
  - [ ] Retention job runs daily and logs results

---

### Task 5.3: Structured Indexing for AgentThought
- **ID**: phase5-3
- **Description**: Add proper indexes for production query patterns. Include GIN index on JSONB, B-tree on common filters, and generated column for confidence.
- **Dependencies**: phase5-1
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - GIN index on JSONB `message` column
  - B-tree index on `(tenant_id, agent_name, created_at)`
  - `confidence` generated column as numeric
  - Index on confidence for range queries
  - Query performance benchmarks
- **Acceptance Criteria**:
  - [ ] GIN index created on JSONB `message` column for content search
  - [ ] B-tree index created on `(tenant_id, agent_name, created_at)`
  - [ ] `confidence` extracted as generated column (numeric type)
  - [ ] Index on confidence column for efficient range queries
  - [ ] Query performance improved for common dashboard patterns
  - [ ] Index maintenance overhead acceptable

---

## Phase 6: Distributed Transaction Guarantees

**Phase Goal:** Ensure correctness of cross-service calls under network partitions.
**Timeline:** Week 9-10
**Why Sixth:** Fire-and-forget cross-service calls can silently diverge. Not a launch blocker for small deal volume, but correctness issue at scale.

---

### Task 6.1: Add Idempotency Keys to All Cross-Service Calls
- **ID**: phase6-1
- **Description**: Every HTTP call from Temporal activity to external service must include idempotency key. Receiving service must store keys and return same response for duplicates.
- **Dependencies**: phase4-4
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Idempotency key generation in all activities
  - Key format: `{workflow_id}::{activity_name}::{attempt_number}`
  - Receiving service idempotency handling
  - Consistent application across all cross-service calls
- **Acceptance Criteria**:
  - [ ] All activities making HTTP calls generate idempotency keys
  - [ ] Key format follows `{workflow_id}::{activity_name}::{attempt_number}`
  - [ ] `activity.info().attempt` used for attempt number
  - [ ] Receiving services store idempotency keys
  - [ ] Duplicate requests return same response as original
  - [ ] Pattern from `services/cephly-temporal/backend/app/middleware/idempotency.py` applied consistently

---

### Task 6.2: Implement Compensation Activities
- **ID**: phase6-2
- **Description**: For each activity with non-reversible side effects, implement compensation activity. Register compensations using saga rollback pattern.
- **Dependencies**: phase6-1
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - Compensation activities for: `generate_and_send_nda`, `trigger_seller_call`, `process_fund_transfer`
  - Saga rollback pattern implementation
  - Compensation chain execution on failure
  - Compensation audit logging
- **Acceptance Criteria**:
  - [ ] `void_docusign_envelope` compensation for `generate_and_send_nda`
  - [ ] `terminate_livekit_room` compensation for `trigger_seller_call`
  - [ ] `reverse_fund_transfer` compensation for `process_fund_transfer`
  - [ ] Saga rollback pattern registers compensations
  - [ ] On activity failure past retry limit, compensation chain executes
  - [ ] Compensations run in reverse order of activities
  - [ ] Compensation results logged for audit

---

### Task 6.3: Outbox Pattern for Critical State Changes
- **ID**: phase6-3
- **Description**: Implement transactional outbox pattern for critical state transitions (deal approved, fund transferred) to guarantee at-least-once delivery.
- **Dependencies**: phase6-2
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - `outbox` table schema
  - Outbox write logic in same transaction as state change
  - Background worker for outbox processing
  - Delivery confirmation and deletion logic
- **Acceptance Criteria**:
  - [ ] `outbox` table exists with event type, payload, destination, created_at
  - [ ] Events written to outbox in same PostgreSQL transaction as state change
  - [ ] Background worker polls outbox and delivers events
  - [ ] Events deleted from outbox only after confirmed delivery
  - [ ] At-least-once delivery guaranteed
  - [ ] Dead letter queue for failed deliveries
  - [ ] Monitoring for outbox queue depth

---

## Phase 7: Security Hardening

**Phase Goal:** Ensure production security posture before launch.
**Timeline:** Week 10-11

---

### Task 7.1: Authentication and Authorization
- **ID**: phase7-1
- **Description**: Implement JWT-based authentication with short-lived tokens and refresh tokens. Define roles and apply RBAC to all API endpoints.
- **Dependencies**: phase2-4
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - JWT-based authentication implementation
  - Access token configuration (15 minutes)
  - Refresh token configuration (7 days)
  - Role definitions: fund_admin, deal_manager, read_only
  - RBAC enforcement on all API endpoints
  - Command Center UI tenant filtering
- **Acceptance Criteria**:
  - [ ] JWT authentication implemented for all API endpoints
  - [ ] Access tokens expire after 15 minutes
  - [ ] Refresh tokens expire after 7 days
  - [ ] Roles defined: `fund_admin`, `deal_manager`, `read_only`
  - [ ] RBAC prevents deal managers from creating tenants
  - [ ] RBAC prevents read-only users from approving workflows
  - [ ] Command Center UI filters all data by authenticated user's tenant
  - [ ] Authentication failure handling implemented

---

### Task 7.2: API Rate Limiting
- **ID**: phase7-2
- **Description**: Apply per-tenant per-endpoint rate limiting to prevent resource exhaustion. Use Redis for rate limit state.
- **Dependencies**: phase7-1
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Per-tenant rate limiting implementation
  - Endpoint-specific rate limits
  - Redis-backed rate limit storage
  - Rate limit response headers
- **Acceptance Criteria**:
  - [ ] Rate limiting applied per tenant per endpoint
  - [ ] Data endpoints limited to 100 requests/minute per tenant
  - [ ] Workflow trigger endpoints limited to 10 requests/minute per tenant
  - [ ] Redis used for rate limit state (existing dependency)
  - [ ] Rate limit headers returned: X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Reset
  - [ ] Exceeded limits return 429 Too Many Requests
  - [ ] Rate limit alerts configured

---

### Task 7.3: Data Encryption
- **ID**: phase7-3
- **Description**: Ensure TLS for PostgreSQL connections, encrypt sensitive deal fields at rest, and audit AgentThought storage for sensitive data.
- **Dependencies**: phase7-2
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - TLS enforcement on PostgreSQL connections
  - Column-level encryption for sensitive fields
  - KMS-backed encryption service integration
  - AgentThought content audit and encryption assessment
- **Acceptance Criteria**:
  - [ ] `sslmode=require` on all PostgreSQL connection strings
  - [ ] TLS certificates verified for PostgreSQL connections
  - [ ] Sensitive deal fields encrypted at rest (EBITDA, valuation, seller contact info)
  - [ ] KMS-backed encryption service integrated
  - [ ] `AgentThought.message` JSONB audited for sensitive data
  - [ ] LLM responses with sensitive data encrypted at rest
  - [ ] Encryption key rotation procedure documented

---

### Task 7.4: Penetration Test and Dependency Audit
- **ID**: phase7-4
- **Description**: Run security audits across all services. Address high-severity findings and perform OWASP Top 10 review.
- **Dependencies**: phase7-3
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - `pip audit` results for all Python services
  - `npm audit` results for all Node.js services
  - OWASP Top 10 review of Command Center UI
  - OWASP Top 10 review of OpenClaw Gateway
  - Hardcoded secrets scan
  - Security findings report with remediation plan
- **Acceptance Criteria**:
  - [ ] `pip audit` run on all Python services
  - [ ] `npm audit` run on all Node.js services
  - [ ] All high-severity findings addressed or accepted with mitigation
  - [ ] OWASP Top 10 review completed for Command Center UI
  - [ ] OWASP Top 10 review completed for OpenClaw Gateway
  - [ ] Hardcoded secrets scan completed
  - [ ] Zero Critical security findings
  - [ ] Zero High security findings (or documented exceptions)

---

## Phase 8: Operational Readiness

**Phase Goal:** Prepare for production operations and incident response.
**Timeline:** Week 11-12

---

### Task 8.1: Runbooks
- **ID**: phase8-1
- **Description**: Write runbooks for every foreseeable production incident. Include symptoms, immediate mitigation, and resolution steps.
- **Dependencies**: phase7-4
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Temporal worker down runbook
  - LLM provider rate-limited runbook
  - DocuSign API down runbook
  - Database connection pool exhausted runbook
  - Deal stuck at human approval runbook
  - Incident response procedures
- **Acceptance Criteria**:
  - [ ] Runbook exists for Temporal worker down with: restart steps, stuck workflow identification, manual advancement
  - [ ] Runbook exists for LLM provider rate-limit with: fallback activation, recovery monitoring
  - [ ] Runbook exists for DocuSign API down with: affected deal identification, NDA re-trigger
  - [ ] Runbook exists for database connection pool exhausted with: symptoms, mitigation, investigation
  - [ ] Runbook exists for deal stuck at human approval with: check steps, escalation, manual signal
  - [ ] Each runbook reviewed by engineer who did not write it
  - [ ] Runbooks stored in accessible location

---

### Task 8.2: Synthetic Monitoring
- **ID**: phase8-2
- **Description**: Implement synthetic canary deal that runs through full acquisition workflow hourly. Alert on failure or degraded performance.
- **Dependencies**: phase8-1, phase2-4
- **Estimated Effort**: 3-4 days
- **Deliverables**:
  - Synthetic canary deal implementation
  - Hourly execution scheduler
  - Canary deal monitoring and alerting
  - Baseline time tracking and deviation alerts
  - Degraded mode detection
- **Acceptance Criteria**:
  - [ ] Synthetic canary deal runs through full acquisition workflow
  - [ ] Canary runs hourly in isolated test tenant
  - [ ] Alert triggers on canary deal failure
  - [ ] Alert triggers when canary takes >2x baseline time
  - [ ] Alert triggers when any canary activity falls back to degraded mode
  - [ ] Canary results logged for trend analysis
  - [ ] Dashboard shows canary health status

---

### Task 8.3: Backup and Recovery
- **ID**: phase8-3
- **Description**: Configure automated backups, test restore procedures, document recovery processes. Define RTO and RPO targets.
- **Dependencies**: phase8-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Automated daily PostgreSQL backups
  - Point-in-time recovery configuration
  - Restore procedure tested and documented
  - Temporal cluster recovery documentation
  - RTO and RPO targets defined and verified
- **Acceptance Criteria**:
  - [ ] Automated daily PostgreSQL backups configured
  - [ ] Point-in-time recovery enabled
  - [ ] Restore procedure tested on test environment
  - [ ] Data integrity verified after restore
  - [ ] Temporal recovery procedure documented
  - [ ] RTO target defined and meets business requirements
  - [ ] RPO target defined and meets business requirements

---

### Task 8.4: Capacity Planning
- **ID**: phase8-4
- **Description**: Plan capacity for Temporal, LLM API, PostgreSQL, and Redis based on expected deal volume. Include autoscaling configuration.
- **Dependencies**: phase8-3
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Temporal task queue capacity plan
  - LLM API capacity analysis and limits
  - PostgreSQL sizing and connection pool configuration
  - Redis sizing configuration
  - Autoscaling rules for workers
- **Acceptance Criteria**:
  - [ ] Temporal capacity planned: 100 concurrent activities per worker, 2 workers initially with autoscaling
  - [ ] LLM API capacity analyzed: 4,000 req/min supports ~40 concurrent audit pairs
  - [ ] PostgreSQL sized: db.r6g.large (2 vCPU, 16GB) for initial launch
  - [ ] Connection pool sized: (2 × CPU cores) + disk spindles
  - [ ] Redis sized: cache.t3.medium for initial launch
  - [ ] Deal volume modeled against capacity limits
  - [ ] Autoscaling rules configured for workers

---

## Phase 9: User Onboarding Readiness

**Phase Goal:** Prepare for first external user onboarding.
**Timeline:** Week 12-14

---

### Task 9.1: Onboarding Checklist (Per Tenant)
- **ID**: phase9-1
- **Description**: Create comprehensive checklist for tenant activation. Ensure all prerequisites verified before go-live.
- **Dependencies**: phase8-4, phase2-4, phase1-3, phase3-3, phase5-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Tenant onboarding checklist template
  - Automated validation scripts for checklist items
  - Onboarding workflow documentation
  - Checklist tracking system
- **Acceptance Criteria**:
  - [ ] Checklist item: Tenant record created via admin API
  - [ ] Checklist item: API key generated and delivered securely
  - [ ] Checklist item: DocuSign credentials configured and NDA template uploaded
  - [ ] Checklist item: Twilio SIP trunk configured with outbound caller ID
  - [ ] Checklist item: LiveKit room configuration tested with test call
  - [ ] Checklist item: Autonomy threshold configured (default 25/100)
  - [ ] Checklist item: LLM provider and model selected
  - [ ] Checklist item: Data retention policy set
  - [ ] Checklist item: At least one fund_admin user created
  - [ ] Checklist item: Synthetic canary deal run successfully

---

### Task 9.2: Onboarding Documentation
- **ID**: phase9-2
- **Description**: Write comprehensive user-facing documentation covering setup, workflows, autonomy threshold, and troubleshooting.
- **Dependencies**: phase9-1
- **Estimated Effort**: 4-5 days
- **Deliverables**:
  - Setup guide for DocuSign, Twilio/LiveKit, and LLM credentials
  - Workflow guide explaining 7 activities and human approval checkpoints
  - Autonomy threshold guide with interpretation and override instructions
  - Troubleshooting guide for stuck deals and log analysis
- **Acceptance Criteria**:
  - [ ] Setup guide covers: DocuSign configuration, Twilio/LiveKit setup, LLM credential configuration
  - [ ] Workflow guide explains: all 7 activities, human approval checkpoints, Command Center usage
  - [ ] Autonomy threshold guide explains: interpretation, escalation triggers, deal-level override
  - [ ] Troubleshooting guide covers: stuck deals, agent thought log reading, support contact
  - [ ] Documentation reviewed by non-technical stakeholder
  - [ ] Documentation published in user-accessible format

---

### Task 9.3: Soft Launch Plan
- **ID**: phase9-3
- **Description**: Define controlled onboarding process for first 1-3 tenants. Include success criteria and go/no-go decision framework.
- **Dependencies**: phase9-2, phase8-2
- **Estimated Effort**: 2-3 days
- **Deliverables**:
  - Soft launch plan document
  - Manual onboarding process with engineer support
  - Minimum 5 end-to-end deal requirement
  - Feedback collection framework
  - Go/no-go criteria definition
- **Acceptance Criteria**:
  - [ ] First 1-3 tenants onboarded manually with engineer support
  - [ ] Minimum 5 full deals run end-to-end in production with real sellers
  - [ ] Feedback collected on: call quality, NDA delivery time, audit output quality, human approval UX
  - [ ] Go/no-go criteria defined: zero data correctness incidents, <5% call failure rate, >80% NDA delivery success
  - [ ] Decision made to proceed or delay broader rollout
  - [ ] Lessons learned documented from soft launch

---

## Summary

| Phase | Name | Tasks | Est. Effort |
|-------|------|-------|-------------|
| 0 | Foundations | 4 | 2 weeks |
| 1 | LiveKit Voice Integration | 3 | 1 week |
| 2 | Multi-Tenancy | 5 | 3 weeks |
| 3 | LLM Provider Abstraction | 4 | 1 week |
| 4 | Workflow Versioning | 4 | 1 week |
| 5 | Thought Storage and Data Retention | 3 | 1 week |
| 6 | Distributed Transaction Guarantees | 3 | 1 week |
| 7 | Security Hardening | 4 | 1 week |
| 8 | Operational Readiness | 4 | 1 week |
| 9 | User Onboarding Readiness | 3 | 2 weeks |
| **Total** | | **37** | **10-14 weeks** |

---

## Minimum Viable Launch Criteria

Before first external user onboarding, the following must be true:

1. **Phases 1-4 complete** — voice calls work, multi-tenancy enforced, LLM providers abstracted, workflow versioning in place
2. **At least one successful end-to-end deal in production** using tenant provisioning flow from Phase 2.4
3. **Synthetic canary running for 72+ hours** without failure
4. **All runbooks written and reviewed** by at least one engineer who did not write them
5. **Backups verified** by restoring staging environment
6. **Zero Critical or High security findings** from Phase 7.4 audit

---

*Document generated: 2026-03-27*
*Based on: aBOS PE Engine Production Readiness Implementation Plan*
