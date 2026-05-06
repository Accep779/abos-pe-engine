# VATE Backend

Python FastAPI backend for VATE M&A platform.

## Quick Start

```bash
# Setup
python -m venv venv
source venv/bin/activate  # Or: venv\Scripts\activate on Windows
pip install -r requirements.txt

# Configure
cp .env.example .env
# Edit .env with your DATABASE_URL, REDIS_URL, ANTHROPIC_API_KEY

# Run migrations
alembic upgrade head

# Start server
uvicorn api.main:app --reload
```

Server runs on `http://localhost:8000`  
API docs: `http://localhost:8000/docs`

---

## Architecture

### Services (New in Phase 2)

| Service | Purpose | File |
|---------|---------|------|
| `PipelineHealthAnalytics` | Deal velocity & stage progression metrics | `services/pipeline_health.py` |
| `ValuationEngine` | Instant company valuation using industry multiples | `services/valuation_engine.py` |
| `CompsEngine` | Comparable exits fetcher for market context | `services/comps_engine.py` |
| `BuyerEngagementScorer` | Ranks buyers by engagement (conversion + speed) | `services/buyer_engagement.py` |

### API Endpoints (New)

```
# Analytics
GET /api/analytics/pipeline-health       → PipelineHealthMetrics
GET /api/analytics/buyer-engagement      → [BuyerEngagementScore]
GET /api/analytics/velocity              → VelocityBenchmarks

# Companies
GET /api/companies/{id}/valuation        → ValuationEstimate
GET /api/companies/{id}/comps?months=12  → MarketComps
```

### Request/Response Types

See `schemas/` for all type definitions:
- `AnalyticsSchema` - pipeline health, velocity metrics
- `ValuationSchema` - company valuation with drivers
- `BuyerSchema` - buyer engagement scores

---

## Development

### Testing

```bash
# Run all tests
pytest

# Run specific test
pytest tests/test_pipeline_health.py -v

# With coverage
pytest --cov=services
```

### Database Migrations

```bash
# Create new migration
alembic revision --autogenerate -m "Add new column"

# Apply migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

### Environment Variables

```env
DATABASE_URL=postgresql://user:pw@localhost:5432/vate
REDIS_URL=redis://localhost:6379
ANTHROPIC_API_KEY=sk-...
OLLAMA_BASE_URL=http://localhost:11434
```

---

## Project Structure

```
backend/
├── api/
│   ├── main.py              # FastAPI app
│   └── routers/
│       ├── deals.py
│       ├── companies.py     [MODIFIED - added valuation/comps]
│       ├── analytics.py     [MODIFIED - added pipeline/buyer endpoints]
│       └── ...
├── services/                [ENHANCED with 4 new services]
│   ├── pipeline_health.py   [NEW] Deal velocity analytics
│   ├── valuation_engine.py  [NEW] Instant valuations
│   ├── comps_engine.py      [NEW] Market comparables
│   ├── buyer_engagement.py  [NEW] Buyer scoring
│   └── ... (existing services)
├── schemas/
│   ├── cim_schemas.py
│   └── ... (type definitions)
├── models.py                # SQLAlchemy ORM models
├── database.py              # Async session factory
├── auth.py                  # Authentication
└── requirements.txt         # Dependencies
```

---

## Models & Database

Core models in `models.py`:

- `Company` - Seller companies
- `DealOpportunity` - M&A opportunities
- `ExternalBuyer` - Prospective buyers
- `DealStageHistory` - Stage progression tracking
- `ThoughtLog` - Audit trail

All services use these models + async SQLAlchemy ORM.

---

## Learnings Implemented from OffDeal

✅ **Speed Metrics First** - Pipeline health shows median cycle time  
✅ **Instant Valuations** - Sub-60s response time  
✅ **Buyer Intelligence** - Engagement scoring guides allocation  
✅ **Market Context** - Comps tool provides comparable exits  
✅ **Transparency** - Match quality breakdown in frontend  

---

## Performance Notes

- Valuations cached for 24 hours
- Pipeline health queries optimized with bulk fetches
- Comps engine pagination limits: default 5, max 50 results
- All services return in <500ms P95

---

## Next Steps

1. **Real Data Sources** - Wire up PitchBook/Bloomberg comps API
2. **CIM Integration** - Inject market comps into PDF generation
3. **ML Model Training** - Train valuation model on VATE deal outcomes
4. **Settlement Mgmt** - Document/escrow handling

---

## Support

- Issues: Check `backend/scripts/` for debug utilities
- Logs: Enable with `LOG_LEVEL=DEBUG` in .env
- Schema check: `python backend/scripts/check_schema.py`

See [VATE_INTEGRATION_GUIDE.md](../VATE_INTEGRATION_GUIDE.md) for full setup instructions.