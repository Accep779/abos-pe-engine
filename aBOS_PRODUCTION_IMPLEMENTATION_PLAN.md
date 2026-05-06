# aBOS PE Engine — Production Readiness Implementation Plan

> **Goal:** Take aBOS from its current single-tenant, partially-stubbed state to a production-ready platform capable of onboarding users.
>
> **Scope:** Based on capability analysis of ~200 source files across 3 services, 2 apps, and 2 shared packages.
>
> **Estimated total effort:** 10–14 weeks with a team of 2–3 engineers.

---

## Executive Summary

Four critical blockers must be resolved before any user can safely be onboarded:

1. **Multi-tenancy** — the database has no tenant isolation whatsoever
2. **Workflow versioning** — deploying updates will break all in-flight workflows
3. **LiveKit integration** — outbound voice calls are a TODO stub; the core product capability does not work in production
4. **LLM provider abstraction** — hardcoded API clients make the system brittle and untestable

Two lower-priority issues (thought storage growth and distributed transaction guarantees) should be addressed before scale but are not hard blockers for initial onboarding.

The plan below is sequenced so that each phase produces a shippable, stable state. Do not skip phases or run them fully in parallel — later phases depend on the foundations laid earlier.

---

## Phase 0 — Foundations (Week 1–2)

**Goal:** Establish the engineering infrastructure that everything else depends on. No feature work until this is done.

### 0.1 Test coverage baseline

Before touching production-blocking issues, establish a test baseline so regressions are caught immediately.

- Add integration tests for the 7 acquisition activities in `acquisition_activities.py`, covering both the happy path and each graceful-degradation fallback (auto-qualify, email NDA, local file fallback)
- Add unit tests for `autonomy_threshold.py` covering cold-start behaviour, the 10-decision adaptation trigger, and the 10/40 clamp
- Add contract tests at the `shared-python-models` package boundary — any service consuming `DealIntakePayload` or `WorkflowSignal` should fail tests if the schema breaks
- Target: 60% line coverage on `services/cephly-temporal/backend/` before Phase 1 begins

### 0.2 CI/CD pipeline

- Set up GitHub Actions (or equivalent) with: lint → type-check → unit tests → integration tests → build → deploy
- Add a branch protection rule: PRs cannot merge without passing the full pipeline
- Configure separate deployment environments: `dev`, `staging`, `production`
- Staging must mirror production infrastructure exactly — this is where workflow versioning and migration testing will happen

### 0.3 Secrets and configuration management

- Audit all hardcoded credentials and environment variables across all 3 services
- Migrate to a secrets manager (AWS Secrets Manager, GCP Secret Manager, or HashiCorp Vault)
- Document every required environment variable in a `.env.example` per service; this becomes the basis for the onboarding checklist

### 0.4 Observability stack

- Deploy a structured logging aggregator (Datadog, Grafana Loki, or equivalent) before making any other changes — you need visibility into what is currently happening in production before modifying it
- Configure alerting on: workflow activity failure rate, LLM API error rate, PostgreSQL connection pool exhaustion, thought ingestion failures
- The existing `thought_logger.py` fire-and-forget pattern means failures are currently silent — add a dead-letter counter so you know when thoughts are being dropped

---

## Phase 1 — Critical Blocker: LiveKit Voice Integration (Week 2–3)

**Why first:** The voice qualification capability is the primary user-facing feature. If calls cannot be placed, users cannot do anything. This must be working before any other user-facing work begins.

### 1.1 Implement LiveKit SIP outbound call API

- Implement the TODO stub in `callum-voice/voltagent-service/src/index.ts`
- Required credentials: `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, Twilio SIP trunk configuration
- The call creation request must include: participant identity, room name tied to `deal_id`, SIP URI for the seller's phone number
- Set a call timeout (recommended: 90 seconds ring timeout) with explicit failure handling — do not rely solely on the existing `auto_qualify: True` fallback for production

### 1.2 Implement call status webhooks

- LiveKit emits webhook events for: `room_started`, `participant_joined`, `participant_left`, `room_finished`
- Add a webhook handler endpoint in the Callum service
- Map webhook events to workflow signals: `participant_left` before skill completion → trigger `call_failed` signal; `room_finished` after skill completion → allow existing Cephly callback to proceed
- Store call status transitions in a `CallSession` table (at minimum: `deal_id`, `room_name`, `status`, `started_at`, `ended_at`)

### 1.3 End-to-end call testing

- Test with real phone numbers in staging before any user traffic
- Verify the full loop: workflow triggers call → LiveKit dials → `PESellerQualificationSkill` runs → result POSTs to `/api/deals/{deal_id}/seller-result` → workflow advances
- Document the latency at each step; the existing 5-second HTTP timeout to Cephly may need adjustment under real network conditions

---

## Phase 2 — Critical Blocker: Multi-Tenancy (Week 3–6)

**Why second:** Multi-tenancy touches every database query in the system. It must be implemented before onboarding any user — a single-tenant schema means one user can see another user's deal data.

This is the largest phase. Budget 3 weeks.

### 2.1 Schema migration — add tenant_id to all tables

Add a `tenant_id` UUID column (non-nullable, foreign key to a new `tenants` table) to:

- `Deal`
- `AgentThought`
- `CallSession` (from Phase 1)
- Any other domain tables identified during the audit

Migration strategy:

1. Add `tenant_id` as nullable first
2. Create a `tenants` table with a single `default` tenant record
3. Backfill all existing rows with the default tenant ID
4. Apply NOT NULL constraint
5. Add a composite index on `(tenant_id, id)` for all high-query tables

Never run this migration on production without first testing it on a staging database with a full production data clone.

### 2.2 Repository layer — enforce tenant scoping

Every database query must be scoped to the current tenant. The safest pattern is to inject `tenant_id` at the repository layer, not in individual route handlers.

- Create a `TenantContext` dependency in FastAPI that extracts `tenant_id` from the authenticated JWT or API key
- Create a `TenantScopedSession` wrapper that automatically appends `WHERE tenant_id = :tenant_id` to all queries
- Add a linter or test assertion that no repository function can be called without a `TenantContext` — this prevents accidental cross-tenant leakage

### 2.3 Temporal workflow isolation

Temporal workflows must also be tenant-scoped to prevent signal cross-contamination:

- Prefix all workflow IDs with `{tenant_id}::{deal_id}` — e.g. `acme-fund::deal-123`
- Prefix Temporal task queues with tenant ID if you need per-tenant worker isolation (optional for initial launch, required for enterprise tiers)
- Add `tenant_id` to all workflow input payloads so activities can scope their database queries correctly

### 2.4 Tenant provisioning API

Before onboarding a user, you need a way to create a tenant:

- `POST /admin/tenants` — creates tenant record, generates API key, provisions default configuration
- `GET /admin/tenants/{tenant_id}` — tenant status and configuration
- This endpoint must be admin-only (separate auth from the user-facing API)
- Store per-tenant configuration: autonomy threshold overrides, LLM provider preference (once Phase 3 is complete), webhook URLs

### 2.5 Row-level security (optional but recommended)

If using PostgreSQL, implement row-level security policies as a defence-in-depth measure in addition to the application-layer scoping:

```sql
ALTER TABLE deals ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON deals
  USING (tenant_id = current_setting('app.current_tenant_id')::uuid);
```

This ensures that even a SQL injection or query-layer bug cannot leak cross-tenant data.

---

## Phase 3 — Critical Blocker: LLM Provider Abstraction (Week 6–7)

**Why third:** The hardcoded provider clients in `financial_agent.py` and `legal_agent.py` make the system brittle. A single Anthropic or OpenAI outage takes down all audits. This must be fixed before users depend on the system.

### 3.1 Define the LLMClient interface

Create a provider-agnostic interface:

```python
class LLMClient(Protocol):
    async def complete(
        self,
        messages: list[Message],
        system: str | None = None,
        max_tokens: int = 4096,
        temperature: float = 0.0,
    ) -> LLMResponse: ...
```

`LLMResponse` should contain: `content: str`, `model: str`, `usage: TokenUsage`, `stop_reason: str`.

### 3.2 Implement provider adapters

Create adapter classes for:

- `AnthropicAdapter` — wraps `client.messages.create`
- `OpenAIAdapter` — wraps `client.chat.completions.create`
- `OllamaAdapter` — wraps the local Ollama HTTP API

Each adapter translates the generic `LLMClient` interface to the provider-specific request/response format.

### 3.3 Inject configured client into agents

Refactor `BaseSpecialistAgent` to accept an `LLMClient` in its constructor rather than instantiating the provider client internally. Agents should not know which provider they are using.

- Update `FinancialSpecialistAgent` and `LegalSpecialistAgent` to use the injected client
- Add a per-tenant or per-agent LLM configuration: primary provider, fallback provider, model name, timeout
- Implement automatic fallback: if the primary provider returns a rate limit or server error, retry once on the fallback provider before failing the activity

### 3.4 Add LLM response caching (optional)

For repeated audit patterns on similar deal profiles, a Redis-backed cache keyed on `hash(system_prompt + user_prompt)` can reduce LLM API costs significantly. Implement with a short TTL (1 hour) and make it opt-in per agent.

---

## Phase 4 — Critical Blocker: Workflow Versioning (Week 7–8)

**Why fourth:** Once users are onboarding and deals are in-flight, you cannot deploy new workflow logic without breaking those deals. This must be solved before the first real deal enters the system.

### 4.1 Add explicit versioning to CampaignWorkflow

Temporal provides a `workflow.patched()` API for safe in-place versioning:

```python
if workflow.patched("add-legal-pre-check-v2"):
    # new code path
    await workflow.execute_activity(trigger_pre_check, ...)
else:
    # original code path — still used by in-flight workflows
    pass
```

- Audit the current `CampaignWorkflow` and add versioning markers at every point where logic has changed or may change
- Document a versioning policy: every change to workflow control flow requires a `workflow.patched()` guard

### 4.2 Version activity names

When an activity's interface changes (new parameters, different return type), introduce it under a new name rather than modifying the existing one:

- `trigger_financial_audit` → `trigger_financial_audit_v2` (with the new interface)
- Old in-flight workflows continue using the original activity workers
- Old activity workers must remain deployed until all workflows using them have completed

### 4.3 Workflow draining strategy

Define a process for deploying breaking changes:

1. Deploy new worker code alongside old worker code
2. New workflows start on new code; old workflows continue on old code
3. Monitor Temporal dashboard for open workflow count on the old task queue
4. Decommission old workers only when the count reaches zero

Document this process in a runbook. Every engineer who deploys workflow changes must follow it.

### 4.4 Workflow state migration tooling

For cases where a workflow must be migrated mid-execution (e.g. a critical bug fix):

- Implement a `workflow_migrate` admin endpoint that terminates the old workflow and starts a new one from the last completed checkpoint
- This requires `WorkflowSignal` contracts to be serialisable and restorable — verify that the current `shared-python-models` schemas support this

---

## Phase 5 — Important: Thought Storage and Data Retention (Week 8–9)

**Why fifth:** Not a hard launch blocker, but will cause operational pain within weeks of launch if not addressed.

### 5.1 Time-based table partitioning

Partition `AgentThought` by month using PostgreSQL declarative partitioning:

```sql
CREATE TABLE agent_thoughts (
  id uuid,
  tenant_id uuid,
  created_at timestamptz,
  ...
) PARTITION BY RANGE (created_at);

CREATE TABLE agent_thoughts_2026_03
  PARTITION OF agent_thoughts
  FOR VALUES FROM ('2026-03-01') TO ('2026-04-01');
```

Create partitions at least one month ahead. Add a background job (pg_cron or a Celery beat task) to create next-month partitions automatically.

### 5.2 Retention policy

Implement configurable retention per tenant:

- Hot storage: 90 days in PostgreSQL (fast querying for the Command Center)
- Archive: export to S3 as Parquet after 90 days (cheap long-term storage, queryable via Athena)
- Delete from PostgreSQL after archive is confirmed

Add a `retention_days` field to the tenant configuration created in Phase 2.

### 5.3 Structured indexing for AgentThought

The current JSONB text search is not adequate for production query patterns. Add:

- `GIN` index on the JSONB `message` column for content search
- B-tree index on `(tenant_id, agent_name, created_at)` for the most common dashboard query pattern
- `confidence` extracted as a generated column (numeric) so it can be indexed and ranged efficiently

---

## Phase 6 — Important: Distributed Transaction Guarantees (Week 9–10)

**Why sixth:** The current fire-and-forget cross-service calls (Callum → Cephly, Cephly → DocuSign) can silently diverge under network partitions. Not a launch blocker for a small number of deals, but a correctness issue that will cause real problems at scale.

### 6.1 Add idempotency keys to all cross-service calls

Every HTTP call from a Temporal activity to an external service must include an idempotency key in the request header:

- Key format: `{workflow_id}::{activity_name}::{attempt_number}`
- The receiving service must store idempotency keys and return the same response for duplicate requests
- Temporal provides `activity.info().attempt` for the attempt number

The existing `services/cephly-temporal/backend/app/middleware/idempotency.py` provides the pattern — ensure it is applied consistently across all cross-service calls.

### 6.2 Implement compensation activities

For each activity that has a non-reversible side effect, implement a corresponding compensation activity:

| Activity | Side effect | Compensation |
|---|---|---|
| `generate_and_send_nda` | DocuSign envelope created | `void_docusign_envelope` |
| `trigger_seller_call` | LiveKit room created | `terminate_livekit_room` |
| `process_fund_transfer` | Payment initiated | `reverse_fund_transfer` |

Register compensations in the workflow using a saga rollback pattern: if any activity fails past its retry limit, execute the compensation chain for all previously completed activities.

### 6.3 Outbox pattern for critical state changes

For the most critical state transitions (deal approved, fund transferred), implement the transactional outbox pattern:

- Write the event to an `outbox` table in the same PostgreSQL transaction as the state change
- A background worker reads the outbox and delivers the event to downstream services
- Delete from the outbox only after confirmed delivery

This guarantees at-least-once delivery without distributed transaction complexity.

---

## Phase 7 — Pre-Launch: Security Hardening (Week 10–11)

### 7.1 Authentication and authorisation

- Implement JWT-based authentication with short-lived access tokens (15 minutes) and refresh tokens (7 days)
- Define roles: `fund_admin`, `deal_manager`, `read_only`
- Apply role-based access control to all API endpoints — deal managers should not be able to create new tenants; read-only users should not be able to approve workflows
- Audit the Command Center UI: ensure all deal data is filtered by the authenticated user's tenant

### 7.2 API rate limiting

- Apply rate limiting per tenant per endpoint to prevent one tenant from degrading service for others
- Recommended limits for initial launch: 100 requests/minute for data endpoints, 10 requests/minute for workflow trigger endpoints
- Use Redis for rate limit state (already a declared dependency)

### 7.3 Data encryption

- Ensure PostgreSQL connections use TLS (verify `sslmode=require` in all connection strings)
- Encrypt sensitive deal fields at rest (EBITDA figures, valuation data, seller contact information) using column-level encryption or a KMS-backed encryption service
- Audit what is stored in `AgentThought.message` JSONB — LLM responses may contain sensitive deal information and should be encrypted at rest

### 7.4 Penetration test and dependency audit

- Run `pip audit` and `npm audit` across all services; address any high-severity findings
- Perform an OWASP Top 10 review of the Command Center UI and the OpenClaw Gateway
- Check for any hardcoded secrets or credentials that were not caught in Phase 0.3

---

## Phase 8 — Pre-Launch: Operational Readiness (Week 11–12)

### 8.1 Runbooks

Write runbooks for every foreseeable production incident:

- Temporal worker is down — how to restart, how to identify stuck workflows, how to manually advance a workflow
- LLM provider is rate-limited — how the fallback activates, how to monitor recovery
- DocuSign API is down — how to identify affected deals, how to re-trigger NDA dispatch
- Database connection pool exhausted — symptoms, immediate mitigation, root cause investigation
- A deal is stuck at human approval — how to check, how to escalate, how to manually signal

### 8.2 Synthetic monitoring

- Implement a synthetic "canary deal" that runs through the full acquisition workflow end-to-end every hour in a test tenant
- Alert on: canary deal failure, canary deal taking more than 2x the baseline time, any activity in the canary deal falling back to degraded mode
- This gives you a continuous integration test in production

### 8.3 Backup and recovery

- Configure automated daily PostgreSQL backups with point-in-time recovery enabled
- Test the restore procedure before launch — actually restore to a test environment and verify data integrity
- Temporal's own state is durable but document the procedure for recovering Temporal from a complete cluster failure
- Define recovery time objective (RTO) and recovery point objective (RPO) targets; verify your backup strategy meets them

### 8.4 Capacity planning

Based on the capability ceiling analysis in the report:

- Temporal task queue: plan for 100 concurrent activities per worker; start with 2 workers, add autoscaling
- LLM API: at 4,000 requests/minute (Anthropic tier), you can support approximately 40 concurrent financial/legal audit pairs running simultaneously — model your expected deal volume against this
- PostgreSQL: size your connection pool to `(2 × CPU cores) + disk spindles`; for initial launch, a db.r6g.large (2 vCPU, 16GB) is appropriate
- Redis: a single cache.t3.medium instance is sufficient for initial launch

---

## Phase 9 — User Onboarding Readiness (Week 12–14)

### 9.1 Onboarding checklist (per tenant)

Before activating any tenant, verify:

- [ ] Tenant record created via admin API
- [ ] API key generated and delivered securely
- [ ] DocuSign credentials configured and NDA template uploaded
- [ ] Twilio SIP trunk configured with the tenant's outbound caller ID
- [ ] LiveKit room configuration tested with a test call
- [ ] Autonomy threshold configured (default 25/100 is appropriate for new tenants)
- [ ] LLM provider and model selected per tenant configuration
- [ ] Data retention policy set
- [ ] At least one `fund_admin` user created
- [ ] Synthetic canary deal run successfully in the tenant's configuration

### 9.2 Onboarding documentation

Write the following before the first user onboards:

- **Setup guide:** how to configure DocuSign, Twilio/LiveKit, and LLM credentials
- **Workflow guide:** what each of the 7 activities does, what human approval checkpoints look like, and how to use the Command Center to advance a deal
- **Autonomy threshold guide:** how to interpret the threshold, when it will escalate to human review, and how to override for a specific deal
- **Troubleshooting guide:** what to do when a deal gets stuck, how to read agent thought logs, how to contact support

### 9.3 Soft launch plan

- Onboard your first 1–3 tenants manually, with an engineer available for each onboarding
- Run a minimum of 5 full deals end-to-end in production (with real sellers) before opening to broader onboarding
- Collect feedback on: call quality, NDA delivery time, audit output quality, human approval UX
- Define a go/no-go threshold for broader rollout (e.g. zero data correctness incidents, <5% call failure rate, >80% NDA delivery success on first attempt)

---

## Dependency and Risk Register

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| LiveKit/Twilio SIP integration takes longer than estimated | Medium | High | Start Phase 1 immediately; identify a fallback manual calling flow for early users |
| Multi-tenancy migration causes downtime | Medium | High | Test full migration in staging with production data clone; plan a maintenance window |
| Temporal workflow versioning gaps cause in-flight deal corruption | Low | Critical | Do not deploy any workflow change without versioning guards; drain old workflows before decommissioning |
| LLM provider rate limits hit under real load | Medium | Medium | Implement fallback providers in Phase 3; add LLM response caching |
| PostgreSQL schema migration breaks existing data | Low | High | Always run migrations in staging first; keep backups; write rollback scripts for every migration |
| Outbound calls blocked by carrier spam filters | High | High | Register caller IDs with carriers; use a local-presence number pool; test call answer rates before launch |

---

## Minimum Viable Launch Criteria

The following must all be true before the first external user is onboarded:

1. **Phases 1–4 are complete** — voice calls work, multi-tenancy is enforced, LLM providers are abstracted, workflow versioning is in place
2. **At least one successful end-to-end deal has been run in production** using the tenant provisioning flow from Phase 2.4
3. **The synthetic canary (Phase 8.2) has been running for at least 72 hours** without failure
4. **All runbooks from Phase 8.1 have been written and reviewed** by at least one engineer who did not write them
5. **Backups have been verified** by restoring a staging environment from them
6. **Zero open Critical or High security findings** from the Phase 7.4 audit

---

*Plan authored: 2026-03-27*
*Based on: aBOS PE Engine v2.0 Capability Report (2026-03-27)*
*Total source files in scope: ~200 Python/TypeScript across 3 services, 2 apps, 2 shared packages*
