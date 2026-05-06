# Integration Guide

## External Service: Twilio

**Purpose:** Phone calls (outbound and inbound)

**Integration Type:** REST API + Webhooks

**Configuration:**
```bash
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=your_auth_token
TWILIO_FROM_NUMBER=+1234567890
TWILIO_WEBHOOK_URL=https://your-api.com/webhooks/twilio
```

**Data Flow:**
1. Outbound: API → Twilio API → Initiate call → Connect to LiveKit
2. Inbound: Twilio → Webhook → Route to agent → Connect to LiveKit

**Error Handling:**
- Retry strategy: 3 retries with exponential backoff
- Fallback: Log error, update call status to failed

---

## External Service: LiveKit

**Purpose:** WebRTC voice infrastructure

**Integration Type:** SDK + WebSocket

**Configuration:**
```bash
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your_api_key
LIVEKIT_API_SECRET=your_api_secret
```

**Data Flow:**
- Agent connects to LiveKit room
- Audio streams between Twilio and LiveKit
- Deepgram processes audio for transcription

---

## External Service: Deepgram

**Purpose:** Speech-to-Text

**Integration Type:** WebSocket

**Configuration:**
```bash
DEEPGRAM_API_KEY=your_deepgram_api_key
```

**Data Flow:**
- Audio from LiveKit → Deepgram WebSocket → Text transcription → GPT-4o

---

## External Service: ElevenLabs

**Purpose:** Text-to-Speech

**Integration Type:** REST API

**Configuration:**
```bash
ELEVENLABS_API_KEY=your_elevenlabs_api_key
ELEVENLABS_VOICE_ID=21m00Tcm4TlvDq8ikWAM
```

**Data Flow:**
- GPT-4o response → ElevenLabs API → Audio → LiveKit → Twilio → User

---

## External Service: OpenAI

**Purpose:** LLM for conversation processing

**Integration Type:** REST API (OpenAI-compatible)

**Configuration:**
```bash
OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
LLM_PROVIDER=openai  # or "ollama"
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=minimax-m2.5:cloud
```

---

## External Service: HubSpot

**Purpose:** CRM integration for contacts and deals

**Integration Type:** REST API (OAuth2)

**Configuration:**
```bash
HUBSPOT_API_KEY=your_hubspot_api_key  # Legacy
# OAuth requires:
HUBSPOT_CLIENT_ID=your_client_id
HUBSPOT_CLIENT_SECRET=your_client_secret
```

**Data Flow:**
1. Lead qualified → Extract contact data
2. Create/update contact in HubSpot
3. Create deal with qualification data
4. Map temperature to deal stage

**Rate Limits:** 100 requests per 10 seconds (free tier)

---

## External Service: Ollama (Optional)

**Purpose:** Local LLM alternative to OpenAI

**Integration Type:** OpenAI-compatible REST API

**Configuration:**
```bash
LLM_PROVIDER=ollama
OLLAMA_HOST=http://localhost:11434
OLLAMA_MODEL=minimax-m2.5:cloud
```

**Note:** Requires local Ollama installation. When using Ollama, function calling support depends on the model used.

---

## External Service: Redis

**Purpose:** Session storage, rate limiting, caching

**Integration Type:** Redis client

**Configuration:**
```bash
REDIS_URL=redis://localhost:6379
```

**Uses:**
- JWT refresh token storage
- Rate limiting counters
- Agent presence tracking
- WebSocket room state

---

## External Service: PostgreSQL

**Purpose:** Primary data store

**Integration Type:** SQLAlchemy ORM

**Configuration:**
```bash
DATABASE_URL=postgresql://user:pass@host:5432/dbname
```

**Tables:** organizations, users, leads, calls, campaigns, skills, etc.
