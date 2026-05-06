# Module Dependency Graph

## Visual Dependency Map
```
OpenClaw Gateway (Identity + Auth)
 ├─> Cephly Temporal (PE Orchestration)
 ├─> Vate Scraper (Data Sourcing)
 └─> Callum Voice (Sales Discovery)

Cephly Temporal
 ├─> PostgreSQL (Persistence)
 └─> Vate/Callum (via Internal APIs)

Callum Voice
 └─> Shared Skills (Toolsets)
```

## Service Initialization Order
To bring the system up for development/AI assistance:

1. **Infrastructure**: PostgreSQL, Redis, Temporal Server.
2. **Cephly Temporal**: Backend and Workers (needs DB).
3. **Vate Scraper**: API only (triggers crawls).
4. **Callum Voice**: Voice bridge and skills engine.
5. **OpenClaw Gateway**: Reverse proxy and token issuer (needs all above).

## AI Navigation Notes
- **Cognitive Loop**: Start in `ARCHITECTURE.md` to see the flow.
- **Tools/Skills**: Look in `packages/shared-skills` or `services/callum-voice/agent/skills`.
- **Durable Flows**: See `services/cephly-temporal/backend/app/workflows`.
