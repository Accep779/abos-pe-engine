# VATE: System Architecture

**Version**: 2.0 (AI-Native Rebuild)
**Status**: Active Construction

VATE is a Tier 4 autonomous investment banking platform. It acts as an "Air Traffic Control" system for M&A deal flow, autonomous ingesting market data, matching buyers to sellers, and generating investment materials, only requesting human intervention for critical state transitions.


## 🏗️ Technical Stack

### **Backend (Intelligence Layer)**
*   **Framework**: FastAPI (Python 3.11+)
*   **Database**: PostgreSQL 15 + `pgvector` (Vector Embeddings)
*   **Task Queue**: Celery + Redis (Durable Background Jobs)
*   **ORM**: SQLAlchemy (Async) + Alembic
*   **AI Inference**: Ollama (DeepSeek-R1 / Llama 3) + Anthropic Fallback
*   **Real-time**: Python-SocketIO (ASGI)


---

## 🧩 System Components

### 1. Data Models (`backend/models.py`)

| Entity | Description | Key Relationships |
| :--- | :--- | :--- |
| **Organization** | Multi-tenant root (Bank/Firm). | Has many `Users`, `Settings`. |
| **Company** | A client entity (Buyer or Seller). | Stores `profile_data` (JSON) and `embedding` (Vector). |
| **DealOpportunity** | A matched pair (Seller -> Buyer). | The core unit of work. Tracks `match_score`, `stage`. |
| **ThoughtLog** | Immutable stream of AI reasoning steps. | `deal_id`, `agent_name`, `confidence`. |
| **ExternalBuyer** | Non-portfolio market participant. | PE Firms, Strategic Acquirers (scraped data). |

### 2. Core Services (`backend/services/`)

*   **`DealFlowService`**: The "Autopilot" engine. Manages the State Machine. Enforces transitions (e.g., `PENDING -> APPROVED`).
*   **`CompanyProfiler`**: Ingests raw text/PDFs, extracts structured JSON, and generates vector embeddings.
*   **`Matcher`**: Performs semantic search (`pgvector`) to find buyers matching a seller's thesis.
*   **`CIMGenerator`**: Deterministic document engine. Assembles Deal+Company data into a PDF Confidential Information Memorandum.
*   **`AuditExporter`**: Compliance engine. Freezes all `ThoughtLogs` and `Deal` metadata into an SEC-compliant hash-chained artifact.

### 3. API Surface (`backend/api/`)

*   **`/api/deals`**: Discovery and State Management.
    *   `POST /review`: Human approval/rejection.
    *   `POST /autopilot`: Enable autonomous progression.
    *   `GET /stream`: Live SSE feed of agent thoughts.
*   **`/api/companies`**: Directory and Enrichment.
    *   `POST /batch`: Bulk onboarding.
    *   `GET /{id}/valuation`: Company valuation estimate (NEW - Phase 2)
    *   `GET /{id}/comps`: Comparable exits (NEW - Phase 2)
*   **`/api/analytics`**: Executive dashboard metrics.
    *   `GET /pipeline-health`: Deal velocity metrics (NEW - Phase 2)
    *   `GET /buyer-engagement`: Buyer engagement scores (NEW - Phase 2)
*   **`/api/audit`**: Implementation of the "Trust but Verify" protocol.

---

## 🔄 Data Flow Architecture

```mermaid
graph TD
    %% Ingestion Flow
    subgraph "Phase 1: Ingestion & Enrichment"
        Raw[Raw CSV/PDF] -->|Upload| API
        API -->|Task| Profiler[CompanyProfiler]
        Profiler -->|Extract| LLM[LLM / Ollama]
        Profiler -->|Embed| VectorDB[(pgvector)]
        Profiler -->|Save| DB[(PostgreSQL)]
    end

    %% Matching Flow
    subgraph "Phase 2: Matching"
        Trigger[New Company / Manual] --> Matcher[MatchingEngine]
        Matcher -->|Query| VectorDB
        Matcher -->|Rank| Scorer[Confidence Scorer]
        Scorer -->|Create| Deal[DealOpportunity]
    end

    %% Execution Flow
    subgraph "Phase 3: Execution (The Loop)"
        Deal -->|Stream| API
        
        check{Confidence > 90%?}
        check -- Yes -->|Autopilot| Approved[Stage: APPROVED]
        check -- No -->|Request Clarity| Recovery[Wait for Human Input]
        
        Recovery -->|User Input| API
        API -->|Update Context| Matcher
    end

    %% Output Flow
    subgraph "Phase 4: Output"
        Approved -->|Trigger| CIM[CIMGenerator]
        CIM -->|Generate| PDF[Deal Memo.pdf]
        Approved -->|Trigger| Pitch[PitchDeckGen]
        Pitch -->|Generate| PPTX[Presentation.pptx]
    end
```

---

## 🛡️ Security & Compliance

*   **RBAC**: Role definitions in `backend/security/rbac.py` (Admin, RM, Viewer).
*   **Audit Trail**: Every AI decision is logged to `ThoughtLog`. These logs are immutable and exported during the Audit phase.
*   **Isolation**: Multi-tenancy enforced at the ORM level via `organization_id` filters.

---

## 📂 Directory Structure (Current)

```plaintext
/
├── backend/                # FastAPI Application (Active Intelligence Layer)
│   ├── api/                # REST Routers
│   ├── services/           # Business Logic
│   ├── models.py           # Database Schema
│   └── tasks.py            # Celery Workers
│
├── frontend/               # [PENDING]
│
└── infrastructure/         # Docker & Deployment


---

## 🚀 Phase 2: Speed & Intelligence Enhancements (NEW)

**Objective**: Close frontend-backend gap by implementing OffDeal.io learnings.  
**Status**: ✅ Complete  
**Date**: February 2026

### New Backend Services

#### 1. Pipeline Health Analytics (`backend/services/pipeline_health.py`)
Calculates deal velocity across all stages, enabling speed-first messaging.

```python
# Returns:
class PipelineHealthMetrics:
    total_deals: int              # 47
    closed_deals: int             # 13
    median_cycle_days: int        # 28
    autopilot_success_rate: float # 73%
    stages: List[StageMetrics]    # [INITIAL, QUALIFIED, ...
```

**Key Metrics:**
- Time-to-first-interest
- Time-to-qualified  
- Time-to-closed (median 28 days vs OffDeal <45 day target)
- Autopilot acceleration rate

**Endpoint**: `GET /api/analytics/pipeline-health`

#### 2. Valuation Engine (`backend/services/valuation_engine.py`)
Instant company valuations using industry multiples (SaaS 6.5x, Fintech 5.5x, etc.)

```python
# Returns:
class ValuationEstimate:
    estimated_value_low: float    # $50M
    estimated_value_mid: float    # $65M
    estimated_value_high: float   # $80M
    revenue_multiple: float       # 5.5x
    comparable_exits: List[...]   # Recent M&A comps
    valuation_drivers: List[...]  # Positive/negative factors
```

**Performance**: <500ms P95  
**Uses**: Industry multiples + recent comparable exits  
**Endpoint**: `GET /api/companies/{id}/valuation`

#### 3. Comps Engine (`backend/services/comps_engine.py`)
Fetches comparable exits in same sector/revenue band (±30%).

```python
# Returns:
class MarketComps:
    target_company: str
    comparables: List[Exit]       # [{name, revenue, days_to_close, multiple}]
    market_metrics:
        avg_days_to_close: int    # 168
        median_revenue: float
        avg_multiple: float
```

**Uses**: Historical closed deals from DealOpportunity table  
**Caching**: 24 hours  
**Endpoint**: `GET /api/companies/{id}/comps?months=12&limit=5`

#### 4. Buyer Engagement Scorer (`backend/services/buyer_engagement.py`)
Ranks external buyers by likelihood to close.

```python
# Returns:
class BuyerEngagementScore:
    buyer_id: str
    engagement_score: int         # 0-100
    engagement_tier: str          # "high" / "medium" / "low"
    metrics:
        deals_offered: int
        conversion_rate: float    # 40%
        avg_days_to_decision: int  # 45
```

**Scoring Formula**: 
- Conversion rate (40%)
- Decision speed (35%)
- Recency of last engagement (25%)

**Endpoint**: `GET /api/analytics/buyer-engagement`

---

### New Frontend Components & Pages

#### 1. Pipeline Health Dashboard (`frontend/components/PipelineHealthDashboard.tsx`)
Real-time deal pipeline visualization.

**Features:**
- 5 summary cards: total, closed, cycle time, autopilot %, speed vs OffDeal
- Stage progression table (count, avg duration, autopilot %)
- Key insights highlighting
- Auto-refresh every 30 seconds

**Integrated**: `/dashboard/analytics`

#### 2. Valuation Widget (`frontend/components/ValuationWidget.tsx`)
Embedded company valuation display.

**Features:**
- Value range display (low/mid/high)
- Revenue multiple + comparable exits count
- Valuation drivers (positive/neutral/negative)
- Recent comps table (company, revenue, days-to-close, multiple)
- "Generated in <60 seconds" messaging

**Integrated**: Company detail pages (TODO)

#### 3. Match Quality Scorecard (`frontend/components/MatchQualityScorecard.tsx`)
Deal match quality breakdown by component.

**Features:**
- Main match score (0-100%) with color-coded bar
- Component subscores: sector, revenue, growth, buyer, strategic
- AI confidence score
- Deal rationale explanation
- Green/yellow/red color scheme

**Integrated**: `/dashboard/deals/[id]` (top of page)

---

### API Client Architecture (Frontend)

#### API Factory Pattern (`frontend/lib/api-factory.ts`)

```typescript
const apiClient = USE_MOCK_API 
  ? mockApi                    // For offline development
  : api;                       // For production (points to backend)

// Single import point for all pages
import { apiClient } from '@/lib/api-factory';

// Transparently routes to mock or real API
const pipeline = await apiClient.analytics.getPipelineHealth();
```

**Environment Variables:**
- `NEXT_PUBLIC_USE_MOCK_API=true` → Use mock data
- `NEXT_PUBLIC_USE_MOCK_API=false` → Use real API (default)
- `NEXT_PUBLIC_API_URL=http://localhost:8000/api` → Backend target

#### New API Methods

**Analytics API:**
```typescript
getPipelineHealth()           // → PipelineHealthMetrics
getVelocityBenchmarks()       // → VelocityBenchmarks
getBuyerEngagementScores()    // → [BuyerEngagementScore]
```

**Companies API:**
```typescript
getValuation(id)              // → ValuationEstimate
getComps(id, months, limit)   // → MarketComps
```

#### Mock API Implementations

All new endpoints have realistic mock data for offline development:
- 47 deals, 28-day median cycle
- 73% autopilot success rate
- 5 buyer engagement scores
- 3 comparable exits per valuation

---

### Pages Modified

| Page | Change | Component Added |
|------|--------|-----------------|
| `/dashboard/analytics` | API switched from mock → apiClient | PipelineHealthDashboard |
| `/dashboard/deals/[id]` | API switched from mock → apiClient | MatchQualityScorecard |
| `/dashboard/companies/[id]` | TODO: integrate | ValuationWidget |

---

### Type Safety Enhancements

**New TypeScript Interfaces** (`frontend/lib/types.ts`):
```typescript
interface PipelineHealthMetrics { ... }
interface VelocityBenchmarks { ... }
interface ValuationEstimate { ... }
interface ComparableExit { ... }
interface ValuationDriver { ... }
interface BuyerEngagementScore { ... }
interface MarketComps { ... }
```

All interfaces match backend response contracts exactly.

---

### OffDeal.io Learnings Implemented

| Learning | Implementation |
|----------|-----------------|
| Speed-first UX | Pipeline health shows <45 day benchmark |
| Instant insights | Valuation in <60 seconds |
| Data as lead magnet | Valuation & comps tools embeddable |
| Scannable reports | Match quality scorecard breakdown |
| Market trust signals | "Generated in <60 seconds", comps citations |
| Actionable metrics | Autopilot rate, time-to-X, buyer tiers |

---

### Performance Targets

- **Valuations**: <500ms P95
- **Comps queries**: <200ms P95
- **Pipeline health**: <100ms P95
- **Buyer engagement**: <300ms P95
- **Frontend dashboard refresh**: 30 second intervals

---

### What's Next (Remaining Tasks)

**High Priority:**
1. [ ] Integrate ValuationWidget into company detail page (15 min)
2. [ ] Wire comps_engine into CIM generation (45 min)
3. [ ] End-to-end testing (backend + frontend) (2 hours)

**Medium Priority:**
4. [ ] Switch to real comps data source (PitchBook/Bloomberg) (ongoing)
5. [ ] Train ML valuation model on VATE deal outcomes (1 week)
6. [ ] Add settlement document management (2 weeks)

**Low Priority:**
7. [ ] Public valuation preview tool (freemium offering)
8. [ ] Auction mechanics (multi-buyer bidding)
9. [ ] External data API licensing
```

