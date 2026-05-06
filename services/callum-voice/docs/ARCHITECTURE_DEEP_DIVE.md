# Architecture Deep Dive

## Component Architecture

### Backend (FastAPI)

```
backend/
├── main.py                    # Application entry, middleware, lifespan
├── database.py               # PostgreSQL + Redis connection
├── websocket_server.py       # Real-time WebSocket for dashboard
├── twilio_webhook.py         # Twilio voice webhooks
├── api/
│   ├── __init__.py
│   ├── auth.py              # Login, register, JWT tokens
│   ├── leads.py             # Lead CRUD operations
│   ├── calls.py             # Call management
│   ├── campaigns.py         # Batch calling campaigns
│   ├── organizations.py     # Organization settings
│   ├── webhooks.py         # External webhooks
│   └── presence.py          # Agent presence tracking
├── models/
│   ├── base.py             # Base model with tenant ID
│   ├── organization.py     # Organization, User models
│   ├── lead.py            # Lead, Prospect models
│   ├── call.py            # Call, Campaign models
│   └── crm_sync.py        # CRM sync status models
├── services/
│   ├── skill_state_service.py    # Persist skill state
│   ├── transcript_service.py     # Store call transcripts
│   ├── rag_service.py           # Context retrieval
│   └── agent_status_service.py   # Agent health checks
├── core/
│   ├── logging.py          # Structured logging
│   └── metrics.py          # Prometheus metrics
└── auth/
    └── ...                 # JWT authentication
```

### Agent (LiveKit)

```
agent/
├── sales_agent.py          # Main voice agent with skill engine
├── supervisor.py          # LLM-based routing brain
├── phone_provision.py    # Twilio phone number setup
├── integrations/
│   └── personal_number.py  # Personal number bridge
└── skills/
    ├── base_skill.py      # Base skill class
    ├── skill_engine.py    # Skill loading/execution
    ├── skill_loader.py    # Load .skill.md files
    ├── skill_registry.py  # Tool registry
    ├── system_tools.py    # Built-in system tools
    └── builtin/
        ├── greeting.py    # Greeting skill
        ├── qualification.py # Qualification skill
        ├── closing.py     # Closing skill
        ├── setter.py     # Appointment setter
        └── hubspot_sync.py # CRM sync skill
```

### Frontend (Next.js)

```
dashboard/
├── app/
│   ├── layout.tsx         # Root layout with auth
│   ├── (dashboard)/       # Protected dashboard routes
│   │   ├── page.tsx      # Main dashboard
│   │   ├── leads/        # Lead management
│   │   ├── calls/        # Call history
│   │   ├── campaigns/    # Campaign management
│   │   ├── analytics/   # Analytics dashboard
│   │   └── settings/    # Settings pages
│   ├── login/           # Login page
│   └── register/        # Registration page
├── components/
│   ├── layout/          # Header, Sidebar
│   ├── leads/           # Lead components
│   ├── campaigns/       # Campaign components
│   ├── dashboard/       # Dashboard widgets
│   ├── settings/        # Settings modals
│   └── auth/            # Auth components
└── lib/
    ├── auth-context.tsx  # Auth provider
    ├── utils.ts          # Utility functions
    └── api.ts            # API client
```

## API Architecture

### Authentication Flow

```mermaid
sequenceDiagram
    participant User
    participant Dashboard
    participant API
    participant Redis
    participant Database

    User->>Dashboard: Enter credentials
    Dashboard->>API: POST /api/auth/login
    API->>Database: Verify user
    Database-->>API: User data
    API->>Redis: Create session
    API-->>Dashboard: JWT + Refresh token
    Dashboard->>Dashboard: Store tokens
    Dashboard->>API: GET /api/leads (with JWT)
    API->>API: Verify JWT + Extract tenant
    API->>Database: Query tenant data
    Database-->>API: Lead data
    API-->>Dashboard: Leads
```

### Call Flow

```mermaid
sequenceDiagram
    participant User
    participant Dashboard
    participant API
    participant Twilio
    participant Agent
    participant LLM

    User->>Dashboard: Click "Call"
    Dashboard->>API: POST /api/calls/start
    API->>Agent: Start agent worker
    Agent->>Twilio: Initiate call
    Twilio->>Agent: Connect voice
    Agent->>LLM: Process with GPT-4o
    LLM-->>Agent: Response
    Agent->>Twilio: Play audio
    Twilio-->>User: Audio
```

## Integration Architecture

### External Services

| Service | Purpose | Integration Type | Auth Method |
|---------|---------|-----------------|-------------|
| Twilio | Phone calls | REST API + Webhooks | Account SID + Token |
| LiveKit | WebRTC voice | SDK | API Key + Secret |
| Deepgram | Speech-to-Text | WebSocket | API Key |
| ElevenLabs | Text-to-Speech | REST API | API Key |
| OpenAI | LLM | REST API | API Key |
| HubSpot | CRM | REST API | API Key |

## Deployment Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      Vercel                                 │
│                   (Dashboard - Free)                        │
└──────────────────────┬──────────────────────────────────────┘
                       │ HTTPS
┌──────────────────────▼──────────────────────────────────────┐
│                      Railway                                │
│           ┌─────────────────────────────────┐             │
│           │        FastAPI Backend          │             │
│           │    ($20-35/month with DB)       │             │
│           └───────────────┬─────────────────┘             │
│                           │                                 │
│     ┌─────────────────────┴─────────────────────┐         │
│     │                                           │         │
│     ▼                                           ▼         │
│ ┌──────────────┐                       ┌──────────────┐   │
│ │ PostgreSQL   │                       │    Redis     │   │
│ │ ($15/month)  │                       │  (included)  │   │
│ └──────────────┘                       └──────────────┘   │
└─────────────────────────────────────────────────────────────┘
                            │
┌──────────────────────▼──────────────────────────────────────┐
│                      Fly.io                                 │
│              LiveKit Agent Workers                         │
│               (global edge - $5-10/month)                 │
└─────────────────────────────────────────────────────────────┘
```
