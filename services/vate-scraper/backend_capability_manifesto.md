# VATE Backend Capability Manifesto

This document outlines every feature, data model, and API endpoint currently implemented in the VATE backend. It serves as the definitive specification for rebuilding the frontend.

## 1. Core Entities & Data Models (`models.py`)

### Primary Entities
*   **Company**: Represents a bank client (Buyer or Seller).
    *   *Key Fields*: `client_id`, `name`, `revenue`, `role` (BUYER/SELLER/NEUTRAL), `status`, `profile_data` (JSON).
*   **DealOpportunity**: A specific matched opportunity between a Seller and a Buyer.
    *   *Key Fields*: `match_score`, `stage` (PENDING_REVIEW, APPROVED, etc.), `autopilot_enabled`, `synergy_type`, `rationale`.
*   **Organization / User**: Multi-tenant RBAC structure.
    *   *Key Fields*: `role` (admin, rm, viewer), `plan`, `stripe_customer_id`.

### Operational Entities
*   **ThoughtLog**: Persistent audit trail of AI reasoning.
*   **AIPreference**: System learning from RM feedback (accept/reject patterns).
*   **AuditLog**: Security and access logs.
*   **ExternalBuyer**: Non-portfolio buy-side entities (PE firms, competitors).

---

## 2. API Endpoints (FastAPI)

### **Authentication**
*   **Mechanism**: JWT Bearer Token or `auth_token` cookie.
*   **Endpoints**: (Handled via `auth.py` and likely a login router not detailed but standard JWT flow implied).

### **Deals & Pipeline (`/api/deals`)**
*   `GET /pending`: List deals waiting for review (sorted by match score).
*   `POST /review`: Approve or reject a deal (transitions stage).
*   `POST /status`: Move deal through lifecycle (Contacted -> Qualified -> Closed).
*   `POST /{id}/autopilot`: **[AI-Native]** Toggle autopilot mode. Auto-advances if confidence > 90%.
*   `POST /{id}/clarify`: **[AI-Native]** Submit human guidance when AI is unsure.
*   `GET /{id}/stream`: **[Real-time]** SSE stream for live agent thought process.

### **Companies & Enrichment (`/api/companies`)**
*   `GET /`: Cursor-based paginated list of companies.
*   `GET /{id}`: Detailed company profile.
*   `POST /{id}/matches`: Trigger AI matching process manually.
*   `GET /{id}/matches`: Retrieve identified buyers for a company.

### **Onboarding & Ingestion (`/api/onboarding`)**
*   `POST /batch`: Bulk upload companies (requires Admin/Bank Access).
*   `GET /status/{batch_id}`: Poll status of long-running import tasks.

### **CIM Generation (`/api/cim`)**
*   `POST /generate/{deal_id}`: Start generating the Confidential Information Memorandum.
*   `GET /status/{deal_id}`: Check generation progress (sections completed) and get file paths.

### **Audit & Compliance (`/api/audit`)**
*   `POST /export/{deal_id}`: Download SEC-compliant PDF audit report (includes thought logs/provenance).

### **Analytics (`/api/analytics`)**
*   `GET /summary`: Executive dashboard metrics (portfolio value, active deals).
*   `GET /velocity`: Deal velocity benchmarks vs market.
*   `GET /portfolio`: Aggregate portfolio stats.

### **Pitch Deck (`/api/pitch`)**
*   `POST /generate/{deal_id}`: Trigger pitch deck generation task.

---

## 3. Background Tasks (Celery)

These are durable, long-running processes that the frontend must poll or listen for:

| Task Name | Triggered By | Description |
| :--- | :--- | :--- |
| `profile_company_task` | Ingestion | Deep web research & validation of company data. |
| `generate_cim_task` | `/api/cim/generate` | Creates multi-section marketing document. |
| `generate_pitch_deck_task` | `/api/pitch/generate` | Generates PowerPoint deck for the deal. |
| `generate_audit_task` | `/api/audit/export` | Seals logs & generates compliance PDF. |

---

## 4. Real-Time Capabilities

*   **Socket.IO / SSE**:
    *   **Agent Thoughts**: Live streaming of "Reasoning...", "Searching...", "Detected Ambiguity".
    *   **Recovery Events**: When AI gets stuck, it emits a `recovery_needed` event (handled by `ClarificationRequest`).
    *   **Autopilot Actions**: Notifications when checks auto-pass.

---

## 5. Required Frontend Pages (Inferred)

Based on the capabilities, the new frontend needs:

1.  **Dashboard**: High-level metrics (`/analytics/summary`) + Ticker/Feed.
2.  **Pipeline/Deals Kanban**: Manage `DealOpportunity` stages.
3.  **Deal Detail View**:
    *   "AI Thought Log" (Stream).
    *   "Autopilot" toggle.
    *   "Generate CIM/Pitch" buttons.
    *   "Audit Export" button.
4.  **Company Directory**: Paginated list (`/companies`).
5.  **Company Detail**: Profile + "Find Buyers" action.
6.  **Upload/Onboarding**: Batch import UI (`/onboarding`).
7.  **Settings**: User preferences (`AIPreference`).

---

## 6. Implementation Notes for Rebuild

*   **Design System**: "Midnight Terminal" (Dark Mode, `#0B0F19` bg).
*   **State Management**: Needs to handle async task polling (`/status/*` endpoints).
*   **Auth**: Ensure JWT is attached to all requests.
*   **Type Safety**: Use the Pydantic schemas found in `schemas/` (not fully detailed here but exist in backend) as interfaces.
