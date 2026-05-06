# Capability Report & Reusability Map

## aBOS PE Engine v2.0 — Autonomous Private Equity Acquisition Platform

---

## SECTION 1 — CORE ARCHITECTURAL PRIMITIVES

---

### PRIMITIVE: Temporal Durable Workflow Engine

**Technical implementation:**
- **Files/Classes:** `services/cephly-temporal/backend/app/workflows/campaign.py` (`CampaignWorkflow`), `services/cephly-temporal/backend/app/activities/acquisition_activities.py` (7 activity definitions)
- **Core interface:** `@workflow.defn` decorated class with `@workflow.run` entry point; activities use `@activity.defn` decorator
- **Wiring:** Temporal server hosts workflows; workers connect via `temporalio` Python SDK; PostgreSQL used for workflow state persistence
- **Dependencies:** Temporal.io server/cluster, PostgreSQL 16, Redis, `temporalio` Python SDK
- **Dependents:** Command Center UI polls workflow status; Callum Voice triggers workflow steps; Vate Scraper seeds deals into workflow

**Pattern it represents:**
- **Named pattern:** Saga Pattern with Durable Execution (event sourcing + replay-based recovery)
- **Why chosen:** PE acquisition workflows span 60+ days with multiple human checkpoints and external dependencies (NDA signatures, due diligence); Temporal provides automatic retry, durable timers, and signal handling for human-in-the-loop steps
- **Fundamental problem solved:** How to execute long-running business processes that survive process restarts, network failures, and human latency while maintaining exactly-once execution guarantees

**Business use cases this primitive enables:**
1. **Healthcare: Clinical Trial Enrollment** — Multi-month patient onboarding with regulatory checkpoints, lab result waits, and patient consent signals
2. **Insurance: Claims Processing** — Weeks-long investigations with third-party adjuster coordination and fraud detection gates
3. **Logistics: International Freight Orchestration** — Cross-border shipments with customs clearance waits, port delays, and documentation handoffs
4. **Legal: Contract Lifecycle Management** — Negotiation rounds, redline reviews, and signature collection across multiple parties
5. **Real Estate: Commercial Lease Negotiation** — Tenant qualification, credit checks, build-out approvals, and landlord/signature workflows

**Extraction effort:**
- **Changes required:** Remove PE-specific activity imports (`financial_agent`, `legal_agent`); replace deal-centric models with generic workflow state
- **Host dependencies:** Assumes SQLAlchemy async sessions, Pydantic models, Redis for caching
- **Estimated effort:** MEDIUM (2–3 days) — Temporal scaffolding is generic but activities are domain-coupled

---

### PRIMITIVE: Adaptive Autonomy Threshold with Human-in-the-Loop Fallback

**Technical implementation:**
- **Files/Classes:** `services/cephly-temporal/backend/app/services/autonomy_threshold.py` (`get_autonomy_threshold`, `_compute_from_history`)
- **Core interface:** `async def get_autonomy_threshold() -> int` — returns risk score threshold for autonomous approval
- **Wiring:** Called by workflow activities before autonomous decisions; stores human decision telemetry in `AgentThought` table; computes median of approved risk scores
- **Dependencies:** PostgreSQL with SQLAlchemy async sessions, `AgentThought` ORM model
- **Dependents:** Financial/legal audit activities, approval gateway in `services/cephly-temporal/backend/app/routers/deals.py`

**Pattern it represents:**
- **Named pattern:** Confidence-Based Delegation with Cold-Start Safeguards (calibrated autonomy)
- **Why chosen:** New PE funds lack historical deal data to calibrate risk tolerance; cold-start threshold (25/100) ensures conservative behavior while learning from human committee decisions
- **Fundamental problem solved:** How to automate high-stakes decisions safely when historical data is sparse, preventing both over-automation (risky) and under-automation (inefficient)

**Business use cases this primitive enables:**
1. **Banking: Loan Underwriting** — Auto-approve low-risk loans below learned threshold; escalate edge cases to human underwriters
2. **Healthcare: Triage Automation** — Autonomous patient routing for clear cases; human nurse review for ambiguous symptoms
3. **Security: SOC Alert Prioritization** — Auto-dismiss known false positives; escalate novel attack patterns
4. **Legal: Document Review** — Auto-approve standard contract clauses; flag unusual terms for attorney review
5. **Manufacturing: Quality Control** — Auto-pass clear quality checks; hold borderline products for human inspection

**Extraction effort:**
- **Changes required:** Generalize `AgentThought` table schema; replace risk_score field with generic confidence metric; decouple from PE deal lifecycle
- **Host dependencies:** Requires SQLAlchemy async pattern, structured telemetry storage
- **Estimated effort:** LOW (< 1 day) — Single service with clean functional interface

---

### PRIMITIVE: Pluggable Skill Registry for Voice Agents

**Technical implementation:**
- **Files/Classes:** `services/callum-voice/agent/skills/skill_engine.py` (`SkillEngine`), `services/callum-voice/agent/skills/base_skill.py` (`BaseSkill`), `services/callum-voice/agent/skills/builtin/pe_seller_qualification.py` (`PESellerQualificationSkill`)
- **Core interface:** `class BaseSkill` with `get_tools()`, `get_prompt()`, `on_call_start()`, `on_call_end()`; `SkillEngine.load_skill()`, `get_openai_tools()`
- **Wiring:** Skills register tools with OpenAI function-calling schema; skill state persisted per-execution; hot-reload watches filesystem for `.skill.md` changes
- **Dependencies:** OpenAI API or compatible function-calling LLM, `httpx` for HTTP signal callbacks
- **Dependents:** Voice agent supervisor, call orchestration layer, Cephly workflow for seller qualification callbacks

**Pattern it represents:**
- **Named pattern:** Plugin Architecture with Declarative Tool Contracts (extension-point pattern)
- **Why chosen:** Voice agent needs domain-specific behaviors (PE qualification vs. B2B sales vs. support) without code changes; skills define their own tools, prompts, and lifecycle hooks
- **Fundamental problem solved:** How to extend AI agent capabilities dynamically without redeployment, while maintaining type safety and validation

**Business use cases this primitive enables:**
1. **Customer Support: Multi-Product Intent Routing** — Different skills for billing, technical support, and sales with distinct tool sets
2. **Healthcare: Triage Protocol Variations** — Protocol-specific skills for pediatrics, geriatrics, emergency with different question flows
3. **Financial Services: Compliance Variants** — Jurisdiction-specific disclosure skills (SEC, FCA, ASIC) with localized tool definitions
4. **Retail: Seasonal Campaign Scripts** — Black Friday vs. holiday vs. clearance sale skills with different qualification logic
5. **Education: Adaptive Tutoring Modules** — Math vs. language vs. science skills with subject-specific hint tools

**Extraction effort:**
- **Changes required:** Remove Callum-specific state management; generalize tool parameter types; decouple from PE seller qualification callback schema
- **Host dependencies:** Assumes FastAPI/Starlette for HTTP endpoints, async state storage
- **Estimated effort:** MEDIUM (2–3 days) — Clean architecture but Callum integration is tightly woven

---

### PRIMITIVE: Cross-Domain Agent Audit with Cross-Examination

**Technical implementation:**
- **Files/Classes:** `services/cephly-temporal/backend/app/agents/financial_agent.py` (`FinancialSpecialistAgent`), `services/cephly-temporal/backend/app/agents/legal_agent.py` (`LegalSpecialistAgent`)
- **Core interface:** `async def _run_reasoning_loop(context: Dict) -> Dict` with episodic memory access
- **Wiring:** Agents inherit from `BaseSpecialistAgent`; financial audit results passed to legal agent for cross-examination; both emit structured findings with risk scores
- **Dependencies:** Anthropic Claude API, OpenAI API, Ollama (local LLM), `MemoryService` for episodic recall
- **Dependents:** Acquisition workflow activities (`trigger_financial_audit`, `trigger_legal_audit`)

**Pattern it represents:**
- **Named pattern:** Multi-Agent Peer Review with Structured Output Verification (adversarial validation)
- **Why chosen:** Single LLM audits are prone to hallucination and overconfidence; cross-examination forces legal agent to challenge financial assumptions, surfacing risks either agent might miss
- **Fundamental problem solved:** How to reduce LLM hallucination and confirmation bias by requiring independent verification with adversarial challenge

**Business use cases this primitive enables:**
1. **Healthcare: Treatment Plan Validation** — Oncology recommendation reviewed by pharmacist for drug interactions
2. **Engineering: Design Safety Review** — Structural engineer plans reviewed by safety engineer for failure modes
3. **Education: Essay Grading** — Content scoring by subject expert, style review by writing specialist
4. **Legal: Contract Risk Assessment** — Corporate lawyer review challenged by compliance specialist
5. **Finance: Trading Strategy Validation** — Quant model reviewed by risk management for tail risk exposure

**Extraction effort:**
- **Changes required:** Generalize `Deal` model references; replace PE-specific prompts with configurable system prompts; remove hardcoded valuation heuristics
- **Host dependencies:** Requires LLM client abstraction, episodic memory service
- **Estimated effort:** MEDIUM (2–3 days) — Agent base class is reusable but prompts are domain-specific

---

### PRIMITIVE: Canonical Shared Model Contracts

**Technical implementation:**
- **Files/Classes:** `packages/shared-python-models/shared_python_models/models/deal.py` (`DealIntakePayload`, `DealAuditResult`, `DealResponse`), `packages/shared-python-models/shared_python_models/models/workflow.py` (`WorkflowSignal`, `HumanApprovalSignal`)
- **Core interface:** Pydantic `BaseModel` with `Field` validation; versioned as Python package (`shared-python-models`)
- **Wiring:** Package installed across all services; models enforce API contracts at service boundaries
- **Dependencies:** Pydantic v2, Python 3.11+
- **Dependents:** Vate Scraper (produces), Cephly Temporal (consumes/produces), Command Center (consumes), OpenClaw Gateway (routes)

**Pattern it represents:**
- **Named pattern:** Schema-First Service Contract (canonical data model / bounded context sharing)
- **Why chosen:** Prevents drift between scraper output and workflow intake; shared Pydantic models provide runtime validation that JSON schemas cannot; centralizes business entity definitions
- **Fundamental problem solved:** How to maintain type safety and contract consistency across polyglot (Python + TypeScript) microservices without code generation complexity

**Business use cases this primitive enables:**
1. **Supply Chain: Purchase Order Flow** — Buyer, supplier, and logistics providers share canonical order schema
2. **Healthcare: Patient Record Exchange** — PCP, specialist, and hospital share encounter models
3. **Insurance: Policy Lifecycle** — Agent, underwriter, claims, and billing share policy event schemas
4. **Real Estate: Transaction Coordination** — Buyer, seller, lender, and title company share milestone schemas
5. **Government: Permit Processing** — Applicant, inspector, and department share inspection result schemas

**Extraction effort:**
- **Changes required:** Rename package; remove PE-specific field names; generalize enums
- **Host dependencies:** Pydantic v2, pip-installable package distribution
- **Estimated effort:** LOW (< 1 day) — Pure schema definitions, no service dependencies

---

## SECTION 2 — CAPABILITY MATRIX

---

### CAPABILITY: Autonomous 60-Day PE Acquisition Pipeline

**What it does technically:**
The `acquisition_activities.py` defines a 7-step Temporal workflow: Activity 0 triggers seller qualification calls via HTTP POST to Callum Voice service with timeout-based fallback; Activity 1 generates NDA PDFs using ReportLab with business metadata from PostgreSQL; Activity 2 dispatches via DocuSign eSignature API with email fallback via aiosmtplib; Activity 3 and 4 run LLM-powered audits using Anthropic Claude or OpenAI GPT-4o with episodic memory retrieval from `MemoryService` — financial audit analyzes EBITDA and valuation multiples while legal audit cross-examines financial findings; Activity 5 implements adaptive autonomy threshold via `get_autonomy_threshold()` which computes median of human-approved risk scores from `AgentThought` table; Activity 6 runs retail matchmaking via `MatchmakerAgent` post-acquisition. The workflow pauses at human checkpoints via Temporal signals received at `services/cephly-temporal/backend/app/routers/deals.py` `/api/deals/signal` endpoint, bridged from Command Center UI.

**What makes this implementation notable:**
The explicit cold-start handling in autonomy threshold (default 25/100, adapting after 10 human decisions, clamped 10–40) demonstrates calibrated automation — neither fully autonomous from day one (risky) nor permanently requiring human review (inefficient). The graceful degradation pattern is pervasive: Callum unreachable → auto-qualify; DocuSign unconfigured → email fallback; email unconfigured → log locally and continue.

**Capability ceiling:**
- Throughput: Bounded by Temporal task queue processing rate (typically 100–1000 activities/second per worker); PostgreSQL connection pool limits concurrent audit activities
- Parallelism: LLM API rate limits (Anthropic: 4,000 requests/minute tier) constrain concurrent financial/legal audits
- Bottleneck: Human approval steps when threshold is exceeded (no parallelism possible by design)

**Capability gaps:**
- Cannot handle concurrent modifications to deal data during active workflow execution — Temporal workflows read deal state at activity boundaries but don't implement optimistic locking; simultaneous dashboard edits could cause inconsistent audit inputs
- No support for workflow branching (parallel negotiations with multiple sellers for same target) — single linear workflow per deal ID

**Industries where this is the primary value driver:**
- Private Equity/Investment (obvious)
- Commercial Real Estate (lease negotiations)
- Corporate M&A (target evaluation)
- Insurance (large claim settlements)
- Government (contract award processes)

---

### CAPABILITY: Voice-Based Seller Qualification with Intent Scoring

**What it does technically:**
The `PESellerQualificationSkill` in Callum Voice implements a structured 4-question exit-intent discovery flow: question progression tracked in `SkillState` with `pe_q_index`, `pe_responses`, and `pe_interest_signals` arrays; interest signals categorized as "positive", "neutral", or "negative" via tool parameter enums; qualification scoring algorithm assigns 25 points per positive signal, 12 per neutral, 0 per negative with final outcome determined by majority signal count. Upon completion, skill POSTs structured result to Cephly's `/api/deals/{deal_id}/seller-result` endpoint with timeout-based failure handling. The skill prompt instructs LLM to avoid "private equity" terminology, using "transition" and "investment partnership" instead, with disqualifier triggers for active broker relationships.

**What makes this implementation notable:**
The interest signal abstraction decouples conversation flow from scoring logic — LLM classifies sentiment but doesn't calculate scores, preventing manipulation via prompt engineering. The graceful fallback when Cephly is unreachable (logs locally, continues) preserves voice agent availability even when downstream workflow is down.

**Capability ceiling:**
- Call volume: Limited by LiveKit/Twilio SIP capacity and OpenAI realtime API concurrent connections
- Accuracy: Dependent on LLM sentiment classification accuracy (not explicitly measured in code)
- Latency: HTTP timeout of 5 seconds to Cephly means high network latency could cause false negatives

**Capability gaps:**
- No A/B testing framework for question variants — questions are hardcoded in `PE_QUALIFICATION_QUESTIONS` list
- Cannot handle multi-party calls (co-owners, spouses) — assumes single decision-maker
- No real-time supervisor escalation during calls — only post-call outcome signaling

**Industries where this is the primary value driver:**
- Private Equity (seller qualification)
- B2B Sales (lead qualification)
- Real Estate (buyer qualification)
- Insurance (claim intake)
- Recruiting (candidate screening)

---

### CAPABILITY: Real-Time Observability via Thought Streaming

**What it does technically:**
Agents emit "thoughts" via HTTP POST to OpenClaw Gateway's `/api/v1/thought` endpoint with payload containing `session_id`, `agent_name`, `type` ("agent_reasoning", "approval_telemetry"), `message`, and `confidence`. `thought_logger.py` implements async fire-and-forget emission with 5-second timeout to prevent blocking agent execution. Command Center UI consumes thoughts via Server-Sent Events (SSE) for real-time cognitive stream display. Thoughts are persisted to PostgreSQL via `AgentThought` ORM model for historical analysis and adaptive threshold computation.

**What makes this implementation notable:**
Dual-use telemetry — same event stream powers both real-time dashboard and historical learning. The explicit timeout prevents cascading failure if observability layer degrades; agents continue operating even if thought ingestion is down.

**Capability ceiling:**
- Throughput: PostgreSQL write throughput limits thought persistence; SSE connection count limited by Gateway server capacity
- Latency: Fire-and-forget pattern means thoughts may arrive out of order or be lost under high load

**Capability gaps:**
- No guaranteed delivery for thoughts — network failures between agent and Gateway result in lost telemetry
- No structured querying interface — thoughts stored as JSONB with text search but no indexed dimensions

**Industries where this is the primary value driver:**
- AI Operations (observability)
- Compliance (audit trails)
- Training (agent behavior analysis)
- Debugging (root cause analysis)

---

## SECTION 3 — REUSABILITY MAP

---

### SUBSYSTEM: Skill Engine (`services/callum-voice/agent/skills/`)

**What it is in this codebase:**
The skill registry and loader that enables voice agent behavior customization for PE seller qualification.

**What it is as a standalone module:**
A plugin system for LLM function-calling agents supporting hot-reload, declarative tool definitions, and multi-source skill loading (file-based + class-based).

**Products that could be built using ONLY this subsystem:**
- **Voiceflow Alternative:** No-code voice assistant builder where users define skills via markdown
- **Customer Support Automation:** Multi-intent routing engine with dynamic skill activation
- **Interactive Voice Survey Platform:** Researchers define question flows as skills, responses feed into analytics
- **Sales Coaching Simulator:** Skills define objection handling patterns with scoring feedback

**What needs to be stripped:**
- Hardcoded references to `CEPHLY_URL` and PE-specific callback endpoints in `pe_seller_qualification.py`
- Callum-specific state management assumptions (`SkillState` coupling to voice call lifecycle)
- OpenClaw thought emission in skill handlers

**What needs to be added:**
- Generic webhook configuration interface (URL, headers, retry policy) to replace hardcoded Cephly callbacks
- Skill versioning and rollback capability
- Skill marketplace/package manager interface
- Multi-tenant isolation for skill state

---

### SUBSYSTEM: Adaptive Threshold Service (`services/cephly-temporal/backend/app/services/autonomy_threshold.py`)

**What it is in this codebase:**
Determines when PE deals can be autonomously approved based on learned human committee behavior.

**What it is as a standalone module:**
A calibrated autonomy decision gate that learns from human overrides to gradually expand automation scope.

**Products that could be built using ONLY this subsystem:**
- **Risk-Based Approvals Platform:** Underwriting automation for loans, insurance, or credit with learned thresholds
- **Content Moderation Escalation:** Auto-approve low-risk posts, escalate edge cases, learn from moderator decisions
- **Medical Triage System:** Autonomous patient routing with confidence calibration from physician overrides
- **Code Review Automation:** Auto-merge low-risk PRs, flag high-risk changes, learn from reviewer patterns

**What needs to be stripped:**
- PE-specific `AgentThought` table schema (replace with generic telemetry table)
- Hardcoded threshold constants (25/10/40) made configurable per-tenant
- Direct SQLAlchemy dependency (add repository abstraction)

**What needs to be added:**
- Multi-dimensional threshold support (risk score + confidence + uncertainty)
- Statistical confidence intervals on threshold estimates
- Threshold drift alerting when human behavior patterns change
- A/B testing framework for threshold strategies

---

### SUBSYSTEM: Shared Model Contracts (`packages/shared-python-models/`)

**What it is in this codebase:**
Canonical Pydantic schemas for deal lifecycle events shared across PE Engine services.

**What it is as a standalone module:**
A schema-first contract library for polyglot microservices with runtime validation and versioned evolution.

**Products that could be built using ONLY this subsystem:**
- **API Contract Registry:** Centralized schema repository with breaking change detection
- **Event Schema Governance:** Validation layer for event-driven architectures
- **Microservice Bootstrapping:** Template contracts for common service interactions
- **Integration Testing Framework:** Contract-based test generation for service boundaries

**What needs to be stripped:**
- PE-specific field names (`seller_motivation`, `valuation`)
- Deal status enum values
- Workflow signal names (too domain-specific)

**What needs to be added:**
- JSON Schema export for TypeScript/JavaScript consumers
- Schema evolution migration helpers
- GraphQL schema generation
- OpenAPI spec generation from Pydantic models

---

## SECTION 4 — DESIGN PRINCIPLES EMBEDDED IN THIS CODEBASE

---

### PRINCIPLE: Graceful Degradation at Every Layer

**Where it appears in the code:**
- `acquisition_activities.py:35-71`: Callum unreachable → `auto_qualify: True`
- `acquisition_activities.py:281-347`: DocuSign fails → email fallback → local file fallback
- `autonomy_threshold.py:56-61`: DB error → return `COLD_START_THRESHOLD`
- `financial_agent.py:60-62`: LLM client fails → deterministic fallback

**What property it gives the system:**
The system continues operating in degraded mode rather than failing hard. A missing phone number doesn't block the workflow; DocuSign credentials not configured doesn't stop NDA generation; LLM API outage results in conservative heuristic scoring rather than system downtime.

**The tradeoff made:**
- **Cannot guarantee** consistent behavior across environments — local dev with email-only NDA dispatch behaves differently from production with DocuSign
- **Silent degradation** risk — operators may not notice that optimal paths (DocuSign, LiveKit) are unavailable

**Which other systems use this principle:**
- Netflix's Chaos Engineering (graceful handling of dependency failures)
- AWS Lambda (async invocation with DLQ rather than blocking on failure)
- Slack's message sending (queue-and-retry with eventual delivery)

**What class of product requires this principle:**
Mission-critical automation where partial functionality is preferable to complete outage — financial processing, healthcare workflows, emergency response systems.

---

### PRINCIPLE: Observable Intelligence via Structured Telemetry

**Where it appears in the code:**
- `thought_logger.py`: Fire-and-forget HTTP emission of agent reasoning
- `financial_agent.py:402-420`: Post-audit thought emission to hub
- `acquisition_activities.py:419-420`: Thought emission on audit completion

**What property it gives the system:**
Every agent decision is externally observable in real-time (SSE to Command Center) and historically analyzable (PostgreSQL persistence). The cognitive process is not a black box but a stream of structured insights.

**The tradeoff made:**
- **Performance overhead** — every agent call includes HTTP POST and DB write
- **Privacy exposure** — agent reasoning may contain sensitive deal information
- **Storage growth** — unbounded thought accumulation requires explicit retention policies

**Which other systems use this principle:**
- LangSmith (LLM observability)
- OpenTelemetry (distributed tracing)
- Weights & Biases (ML experiment tracking)

**What class of product requires this principle:**
High-stakes AI systems requiring auditability, regulatory compliance, or continuous improvement from human feedback — automated trading, medical diagnosis support, legal document review.

---

### PRINCIPLE: Calibrated Automation with Explicit Human Gates

**Where it appears in the code:**
- `autonomy_threshold.py`: Cold start (conservative) → adaptive (learned) → clamped (bounded)
- `acquisition_activities.py:540-585`: `human_review_checkpoint` activity flags deals for UI review
- `services/cephly-temporal/backend/app/routers/deals.py`: Signal endpoint for human approval

**What property it gives the system:**
Autonomous approval is a privilege earned through demonstration, not a default. The system explicitly defines the boundary between machine and human decision authority, and adapts that boundary based on demonstrated alignment.

**The tradeoff made:**
- **Speed vs. safety** — human checkpoints add latency (hours to days for committee review)
- **Consistency** — adaptive thresholds may approve deals that earlier similar deals required human review for

**Which other systems use this principle:**
- Tesla Autopilot (supervised autonomy with disengagement tracking)
- Google Search quality (human rater feedback trains ranking models)
- GitHub Copilot (suggestions, human commits)

**What class of product requires this principle:**
High-consequence decisions where liability, ethics, or regulation demands human accountability — medical devices, autonomous vehicles, financial trading, legal advice.

---

## SECTION 5 — THE PLATFORM POTENTIAL

---

### What is this codebase actually a platform for?

This codebase is fundamentally a platform for **Autonomous Long-Running Business Process Execution with Calibrated Human Oversight**. It is not merely a PE tool — it is infrastructure for any multi-step, multi-actor business process that requires durability across time, graceful handling of human latency, and adaptive automation with safety bounds.

The architecture abstracts three core primitives that generalize across domains:
1. **Durable Workflow Engine** — processes that survive system restarts and human delays
2. **Calibrated Autonomy Layer** — ML/AI decisions gated by learned human trust boundaries
3. **Pluggable Agent Skills** — extensible capability modules with declarative interfaces

---

### What is the minimum extractable core?

Four files form the minimal viable unit:

1. `services/cephly-temporal/backend/app/workflows/campaign.py` — Temporal workflow definition
2. `packages/shared-python-models/shared_python_models/models/workflow.py` — Signal contracts
3. `services/cephly-temporal/backend/app/services/autonomy_threshold.py` — Calibrated approval logic
4. `services/cephly-temporal/backend/app/middleware/idempotency.py` — Exactly-once execution guarantee

With only these four files, you can build: A durable workflow system with human checkpointing and adaptive automation thresholds.

---

### What would it take to turn this into a framework others can build on?

1. **Replace PE-specific activities with Activity Registry** — Instead of hardcoded activity imports, implement dynamic activity discovery and registration allowing users to define activities as plugins

2. **Generalize `Deal` to `Entity` with configurable state schema** — Remove deal-specific fields, allow framework users to define their domain entity schemas while preserving the audit and signal patterns

3. **Extract Threshold Service as Independent Microservice** — Separate the adaptive autonomy logic from Cephly into a standalone approval service with gRPC/HTTP API for any workflow to query

4. **Implement Multi-Tenant Workflow Isolation** — Add tenant ID scoping to workflows, signals, and approval telemetry to support SaaS deployment

5. **Create Declarative Workflow DSL** — Replace Python `@workflow.defn` decorators with YAML/JSON workflow definitions for non-developer configuration

---

### What is the most surprising alternative use case for this architecture?

**Clinical Trial Patient Orchestration**

The PE acquisition workflow maps almost perfectly to clinical trial patient management:
- Radar → Patient screening and eligibility assessment
- Seller call → Informed consent discussion
- NDA → Consent form execution
- Financial audit → Medical history review and risk stratification
- Legal audit → Regulatory compliance verification
- Human approval → Principal Investigator sign-off
- Fund transfer → Study arm assignment and treatment allocation
- Retail matchmaking → Long-term follow-up and outcomes tracking

The Temporal durability handles multi-month trials; the autonomy threshold learns which patient profiles require PI review; the cross-examination audit has medical and regulatory specialists challenge each other's assessments; the skill system enables protocol-specific qualification flows. The architecture is domain-agnostic — it is process-pattern-native.

---

### What does this codebase share DNA with?

1. **Temporal.io + Cadence** — Durable execution and replay-based recovery; aBOS extends with calibrated autonomy
2. **LangChain/LangGraph** — Agent orchestration and tool use; aBOS adds structured long-running workflows and human-in-the-loop
3. **Retool + Zapier** — Workflow automation; aBOS differentiates with AI agent integration and adaptive approval gates

Key divergence: Unlike pure workflow engines (Temporal, Cadence), aBOS embeds AI agent capabilities and learning; unlike agent frameworks (LangChain), aBOS guarantees durability and human oversight; unlike no-code automation (Zapier), aBOS targets complex multi-day processes with compliance requirements.

---

## SECTION 6 — HONEST LIMITATIONS

---

### 1. No Distributed Transaction Guarantees Across Service Boundaries

- **What it cannot do:** Guarantee atomicity when workflow activities span multiple services (e.g., Callum Voice POST to Cephly, DocuSign envelope creation, PostgreSQL update)
- **Why:** Each activity has independent Temporal retry policy; network partition between Callum and Cephly could result in call completed but workflow not notified, or workflow advanced but call not made
- **What would need to change:** Implement saga pattern with explicit compensation activities; add idempotency keys to all cross-service calls
- **Redesign impact:** Additive — compensation activities can be added without restructuring existing code

---

### 2. Single-Tenant PostgreSQL Schema

- **What it cannot do:** Support multiple PE funds or organizations with data isolation in shared infrastructure
- **Why:** `Deal`, `AgentThought`, and related tables lack `tenant_id` foreign keys; row-level security policies not implemented
- **What would need to change:** Add `tenant_id` to all tables; implement query filters in all repository layers; migrate existing data to default tenant
- **Redesign impact:** Restructuring — touches every database query in the system

---

### 3. LLM Provider Lock-in with No Model Abstraction

- **What it cannot do:** Easily switch between Anthropic, OpenAI, and local Ollama without code changes
- **Why:** `financial_agent.py` and `legal_agent.py` have hardcoded provider-specific API calls (`client.messages.create` vs `client.chat.completions.create`) with different parameter structures
- **What would need to change:** Create `LLMClient` interface with provider-agnostic methods; implement adapters for each provider; inject configured client into agents
- **Redesign impact:** Restructuring — requires refactoring all agent classes to use injected client

---

### 4. No Workflow Versioning or Migration Strategy

- **What it cannot do:** Deploy new workflow logic without breaking in-flight workflows started with old code
- **Why:** `CampaignWorkflow` class is versioned by deployment, not by explicit workflow version; Temporal supports versioning but not explicitly used in `@workflow.defn`
- **What would need to change:** Add `version` parameter to workflow definitions; implement versioned activity names; create migration strategy for continuing workflows on old versions
- **Redesign impact:** Restructuring — requires rethinking how workflow code is deployed and managed

---

### 5. Unbounded Thought Storage Growth

- **What it cannot do:** Operate indefinitely without manual data cleanup or storage cost explosion
- **Why:** `AgentThought` table accumulates records with no retention policy, archival strategy, or partitioning; includes full LLM responses as JSONB
- **What would need to change:** Implement time-based partitioning; add retention policy configuration (e.g., retain 90 days hot, archive to S3); add background job for compaction
- **Redesign impact:** Additive — can be added as background process without changing write path

---

### 6. LiveKit Outbound Call Not Implemented

- **What it cannot do:** Actually trigger outbound phone calls in production
- **Why:** `callum-voice/voltagent-service/src/index.ts` has TODO comment where LiveKit API should be invoked; requires `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` plus Twilio SIP integration
- **What would need to change:** Implement LiveKit SIP outbound call API integration; add webhook handlers for call status; test end-to-end with real phone numbers
- **Redesign impact:** Additive — fills stub rather than restructures

---

*Report generated: 2026-03-27*
*Total source files analyzed: ~200 Python/TypeScript files across 3 services, 2 apps, and 2 shared packages*
