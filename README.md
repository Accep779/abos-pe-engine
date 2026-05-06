# aBOS PE Engine v2.0

An autonomous Private Equity (PE) acquisition engine powered by agentic AI and durable workflows.

## 🚀 Overview
The aBOS PE Engine automates the entire 60-day PE acquisition lifecycle—from sourcing and scraping off-market deals to automated NDA generation, financial risk assessment (LLM-powered), and human-in-the-loop investment committee approval.

## 🛠️ Tech Stack
- **Gateway**: Node.js, Express, RS256 JWT
- **Workflows**: Temporal.io (Python SDK)
- **AI Services**: Python (FastAPI), Anthropic Claude, OpenAI, LiveKit
- **Database**: PostgreSQL 16
- **Scraper**: Playwright (Python)
- **Local Intelligence**: Ollama (Port 11435 recommended)

## 🧠 Local Intelligence (Ollama)
For high-performance, low-cost reasoning, this system uses Ollama. Due to potential network conflicts on the default port, we strongly recommend using **Port 11435**:

1. **Start Ollama**:
   ```powershell
   $env:OLLAMA_HOST="127.0.0.1:11435"; ollama serve
   ```
2. **Environment Configuration**:
   Ensure your `.env` files set `OLLAMA_URL=http://localhost:11435`.

- `/apps/openclaw-gateway`: Central entry point and identity provider.
- `/services/cephly-temporal`: Core PE logic and durable state management.
- `/services/vate-scraper`: Automated deal sourcing from listing portals.
- `/services/callum-voice`: Sales agent for discovery and outbound calls.
- `/packages/shared-skills`: Standardized tools (skills) used across agents.

## 📦 Quick Start
1. **Environment**: Copy `.env.example` in services to `.env`.
2. **Infrastructure**: `docker-compose up -d` (Postgres, Temporal, Redis).
3. **Gateway**: `cd apps/openclaw-gateway && npm install && npm run dev`.
4. **Backend**: `cd services/cephly-temporal/backend && pip install -r requirements.txt && python app/main.py`.

## 📜 Documentation
- [ARCHITECTURE.md](file:///c:/Users/Sagtiyini%20Gray/Desktop/Nodevs/abos-pe-engine/ARCHITECTURE.md) - System design and logic flow.
- [API.md](file:///c:/Users/Sagtiyini%20Gray/Desktop/Nodevs/abos-pe-engine/API.md) - Inter-service API contracts.
- [Walkthrough](file:///C:/Users/Sagtiyini%20Gray/.gemini/antigravity/brain/3570679c-1f04-4379-917d-92f1940a5430/walkthrough.md) - Latest implementation details.
