# VATE Feature Vault

## Overview

This vault contains advanced autonomous AI capabilities that have been archived while the product focuses on the core MVP:
**"Upload portfolio → AI matches → Human reviews → One-click approve/reject"**

These features represent 6+ months of development and can be reactivated for:
- Enterprise customers demanding full autonomy
- A separate "VATE Enterprise" tier
- Future product evolution when market demands it

---

## What's In The Vault

### Backend Agents: `backend/vault/advanced_agents/`

| File | Description | Complexity |
|------|-------------|------------|
| `deal_manager.py` | Autonomous deal monitoring, auto-advance, stuck deal detection | Tier 4 autonomous agent |
| `orchestrator.py` | Multi-agent goal decomposition and coordination | Multi-agent system |
| `recovery.py` | Self-healing when AI encounters failures | Recovery agent |
| `predictive_scoring.py` | ML-based deal outcome predictions | Predictive analytics |
| `pipeline_health.py` | Deal velocity metrics and health scoring | Analytics engine |
| `buyer_engagement.py` | Buyer engagement scoring and ranking | Engagement scoring |

### Backend API Routes: `backend/vault/api_routers/`

| File | Description | Related To |
|------|-------------|------------|
| `orchestrator.py` | API for submitting multi-agent goals, checking status | Multi-agent orchestrator |
| `predictions.py` | API for ML predictions, at-risk deals, portfolio health | Predictive scoring |

### Frontend Components: `frontend/vault/advanced_components/`

| File | Description | Purpose |
|------|-------------|---------|
| `OrchestratorPanel.tsx` | Submit multi-agent goals, watch execution | Multi-agent UI |
| `PredictionsPanel.tsx` | ML predictions, at-risk deals, health scores | Predictive UI |
| `AutonomyDashboard.tsx` | 90/10 ratio, agent activity, clarifications | Autonomy metrics |
| `AgentActivityFeed.tsx` | Real-time agent action stream | Live monitoring |
| `page_autonomy/` | Full autonomy dashboard page | Route: /dashboard/autonomy |
| `page_predictions/` | Predictions & analytics page | Route: /dashboard/predictions |
| `page_orchestrator/` | Multi-agent orchestrator page | Route: /dashboard/orchestrator |

---

## Feature Comparison: MVP vs. Vault

### MVP (Current - Simple)
```
Bank uploads CSV → AI matches → Human sees matches → Clicks approve/reject
```

### Vault (Advanced - Can Restore)
```
Bank uploads CSV → AI investigates → AI creates proposal → AI coordinates multi-agent analysis →
AI predicts outcomes → AI requests clarification if confused → AI auto-advances high confidence →
Human only sees exceptions → Full autonomy dashboard
```

---

## Reactivation Guide

### To restore a feature:

1. **Copy files back**:
   ```bash
   # Agents
   cp backend/vault/advanced_agents/deal_manager.py backend/intelligence/
   cp backend/vault/advanced_agents/orchestrator.py backend/intelligence/

   # API Routers (add to main.py imports)
   cp backend/vault/api_routers/orchestrator.py backend/api/routers/
   cp backend/vault/api_routers/predictions.py backend/api/routers/

   # Frontend Components
   cp frontend/vault/advanced_components/AutonomyDashboard.tsx frontend/components/
   cp frontend/vault/advanced_components/PredictionsPanel.tsx frontend/app/dashboard/predictions/
   ```

2. **Re-add API routes** (see `backend/vault/api_routes_backup.md`):
   - Orchestrator routes
   - Predictions routes
   - Advanced analytics routes

3. **Re-add frontend navigation**:
   - Add Autonomy, Predictions, Orchestrator to sidebar

4. **Update database** (see `backend/vault/migrations_backup/`):
   - AIRecommendation table
   - Additional tracking columns

---

## When To Use Vault Features

### Restore if:
- Enterprise bank demands full autonomy
- You launch "VATE Enterprise" tier at $200K/year
- Market shifts to expect autonomous AI (3-5 years?)
- You need differentiation against competitors

### Keep vaulted if:
- Selling to mid-market ($50K/year price point)
- Banks want AI-assisted, not AI-autonomous
- Compliance teams push back on auto-advance
- Simple matching is solving the pain point

---

## The Autonomy Spectrum

```
Level 1: AI suggests, human decides (MVP - CURRENT)
Level 2: AI investigates, presents findings, human approves (Review Queue)
Level 3: AI auto-executes high confidence, human reviews exceptions (VAULTED)
Level 4: AI autonomous with human oversight of system (VAULTED)
```

We're shipping Level 1. Vault contains Level 3-4.

---

## Business Notes

### Why we vaulted:
- Banks are conservative - they want control
- $50K/year customers want tools, not autonomy
- Compliance requirements demand human approval
- Over-automation creates liability concerns

### Value of vault:
- **6 months of dev preserved** - Don't lose the work
- **Future enterprise tier** - Can sell for 4x price
- **Technical moat** - Competitors can't easily replicate
- **Optionality** - Market might shift to wanting autonomy

---

## Code Preservation Status

| Feature | Status | Location | Ready to Restore? |
|---------|--------|----------|-------------------|
| Auto-advance deals | Vaulted | `deal_manager.py` | ✅ Yes |
| Multi-agent orchestration | Vaulted | `orchestrator.py` | ✅ Yes |
| Self-healing recovery | Vaulted | `recovery.py` | ✅ Yes |
| Predictive scoring | Vaulted | `predictive_scoring.py` | ✅ Yes |
| Pipeline health | Vaulted | `pipeline_health.py` | ✅ Yes |
| Buyer engagement | Vaulted | `buyer_engagement.py` | ✅ Yes |
| Autonomy dashboard | Vaulted | `AutonomyDashboard.tsx` | ✅ Yes |
| Predictions UI | Vaulted | `PredictionsPanel.tsx` | ✅ Yes |
| Agent activity feed | Vaulted | `AgentActivityFeed.tsx` | ✅ Yes |
| Orchestrator UI | Vaulted | `OrchestratorPanel.tsx` | ✅ Yes |
| Orchestrator API | Vaulted | `api_routers/orchestrator.py` | ✅ Yes |
| Predictions API | Vaulted | `api_routers/predictions.py` | ✅ Yes |
| Autonomy Page | Vaulted | `page_autonomy/` | ✅ Yes |
| Predictions Page | Vaulted | `page_predictions/` | ✅ Yes |
| Orchestrator Page | Vaulted | `page_orchestrator/` | ✅ Yes |

---

## Simplified Architecture (MVP)

```
┌─────────────────┐
│   Bank Upload   │
│   (CSV/API)     │
└────────┬────────┘
         ▼
┌─────────────────┐
│  AI Matching    │
│  (Vector Sim)   │
└────────┬────────┘
         ▼
┌─────────────────┐
│  Human Review   │
│  (Approve/Rej)  │
└────────┬────────┘
         ▼
┌─────────────────┐
│   Deal Flow     │
│   (Simple SM)   │
└─────────────────┘
```

---

## Original Architecture (Vaulted)

```
┌─────────────────┐
│   Bank Upload   │
└────────┬────────┘
         ▼
┌─────────────────┐     ┌─────────────────┐
│  DealManagerAgent│────▶│  RecoveryAgent  │
│  (Auto-advance) │     │  (Self-heal)    │
└────────┬────────┘     └─────────────────┘
         ▼
┌─────────────────┐
│ Multi-Agent     │
│ Orchestrator    │
└────────┬────────┘
         ▼
┌─────────────────┐     ┌─────────────────┐
│  Predictive     │     │  Engagement     │
│  Scoring        │     │  Scoring        │
└────────┬────────┘     └─────────────────┘
         ▼
┌─────────────────┐
│  Autonomy       │
│  Dashboard      │
└─────────────────┘
```

---

## Contact

If you need to restore any of these features, consult:
- This README
- The backup files in vault/
- The original git history (pre-simplification)

**Preserved by:** Product simplification decision
**Date:** 2026-02-08
**Version:** v1.0 → v0.1 (MVP)
