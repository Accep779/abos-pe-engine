# LiveKit AI Sales Agent - Complete Implementation Overview

**Last Updated:** 2026-02-17
**Codebase Location:** C:\Users\Sagtiyini Gray\Desktop\livekit-sales-agent
**Analysis Version:** Git main branch

## Executive Summary

This is a production-ready AI-powered sales qualification system that uses voice AI to qualify leads through phone calls. The system integrates with Twilio for telephony, LiveKit for WebRTC voice infrastructure, and supports multiple CRM platforms (HubSpot, Pipedrive, Salesforce). The architecture follows a multi-tenant SaaS pattern with JWT authentication, rate limiting, and row-level security.

## Technology Stack

| Component | Technology | Version |
|-----------|------------|---------|
| **Backend** | FastAPI | 0.109+ |
| **Database** | PostgreSQL (Railway) | - |
| **Cache/Session** | Redis | - |
| **Voice AI** | LiveKit Agents | Latest |
| **STT** | Deepgram | - |
| **TTS** | ElevenLabs | - |
| **LLM** | OpenAI GPT-4o / Ollama | - |
| **Telephony** | Twilio | - |
| **Frontend** | Next.js | 14+ |
| **Deployment** | Railway, Fly.io, Vercel | - |

## Architecture Overview

```mermaid
graph TB
    subgraph "Frontend (Vercel)"
        Dashboard[Next.js Dashboard]
    end

    subgraph "Backend (Railway)"
        API[FastAPI API]
        WS[WebSocket Server]
        Redis[(Redis)]
        PG[(PostgreSQL)]
    end

    subgraph "Agent (Fly.io)"
        Agent[LiveKit Agent Worker]
        Skills[Skill Engine]
    end

    subgraph "External Services"
        Twilio[Twilio Phone Network]
        OpenAI[OpenAI GPT-4o]
        Deepgram[Deepgram STT]
        ElevenLabs[ElevenLabs TTS]
        HubSpot[HubSpot CRM]
    end

    Dashboard -->|HTTPS| API
    Dashboard -->|WebSocket| WS
    API --> PG
    API --> Redis
    API --> Twilio
    Agent --> LiveKit
    Agent --> OpenAI
    Agent --> Deepgram
    Agent --> ElevenLabs
    API --> HubSpot
    Twilio -->|Voice| Agent
```

## Component Inventory

| Component | Purpose | Files | Dependencies |
|-----------|---------|-------|--------------|
| **backend/main.py** | FastAPI application entry point | 1 | FastAPI, database, API routes |
| **backend/api/** | REST API endpoints | ~15 files | Auth, Leads, Calls, Campaigns |
| **backend/models/** | SQLAlchemy database models | ~10 files | Organization, Lead, Call, Campaign |
| **backend/services/** | Business logic services | ~10 files | Skill state, transcript, RAG |
| **agent/sales_agent.py** | LiveKit voice agent | 1 | LiveKit, OpenAI, skills |
| **agent/supervisor.py** | Routing brain for skill selection | 1 | OpenAI LLM |
| **agent/skills/** | Dynamic skill system | ~10 files | Base skill, skill engine |
| **dashboard/** | Next.js web application | ~30 components | React, Tailwind, shadcn/ui |

## Key Metrics

- **Total Source Files (Python):** ~60 (excluding venv)
- **Total Source Files (TypeScript/TSX):** ~50 (excluding node_modules)
- **API Endpoints:** ~40+
- **Database Tables:** ~10 (organizations, users, leads, calls, campaigns, etc.)
- **External Integrations:** 5+ (Twilio, LiveKit, Deepgram, ElevenLabs, HubSpot)

## Data Flow

1. **Lead Import:** Dashboard → API → PostgreSQL
2. **Call Initiation:** Dashboard → API → Twilio → LiveKit Agent
3. **Voice Conversation:** Twilio → LiveKit → Deepgram (STT) → GPT-4o (LLM) → ElevenLabs (TTS)
4. **Skill Execution:** LLM → Tool Calls → Skill Registry → Services
5. **CRM Sync:** Qualified Lead → HubSpot API → CRM Contact/Deal
6. **Real-time Updates:** WebSocket Server → Dashboard Client
