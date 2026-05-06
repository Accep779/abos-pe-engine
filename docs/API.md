# API Reference

## 🔐 Authentication
All internal requests require a signed JWT in the `Authorization` header:
`Authorization: Bearer <RS256_JWT>`

## 🏛️ OpenClaw Gateway
- `POST /api/sms/webhook`: Inbound signal processing (NDA signatures, approvals).
- `GET /api/deals`: Proxies capital-deployed metrics and kanban state.

## 🐟 Cephly Temporal
- `POST /api/deals/temporal/signal`: Signal an active workflow.
- `GET /api/internal/health`: Readiness check for the PE engine components.

## 🎙️ Callum Voice / VoltAgent
- `POST /api/voltagent/orchestrate`: Run a supervisor turn for a voice call.
- `POST /api/voltagent/execute-skill`: Execute a specific registered skill tool.

## 🕷️ Vate Scraper
- `POST /api/scraper/trigger`: Force a crawl of specified M&A portals.
