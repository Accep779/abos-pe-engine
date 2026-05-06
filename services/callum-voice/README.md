# 🤖 LiveKit AI Sales Qualification Agent

Real-time voice AI agent that qualifies sales leads via phone calls. Now with production-ready multi-tenant architecture.

## 🎯 What It Does

- **Makes/Receives Phone Calls** via Twilio integration
- **Natural Conversations** using GPT-4 + ElevenLabs voice
- **Qualifies Leads** with configurable conversation scripts
- **Syncs to CRM** (HubSpot/Pipedrive/Salesforce)
- **Live Dashboard** for monitoring calls in real-time
- **Multi-Tenant** - supports multiple organizations
- **Secure** - JWT authentication, rate limiting, audit logs

## 🏗️ Production Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                        Vercel                               │
│                   (Dashboard - Free)                        │
└──────────────────────┬──────────────────────────────────────┘
                       │ HTTPS
┌──────────────────────▼──────────────────────────────────────┐
│                      Railway                                │
│           ┌─────────────────────────────────┐             │
│           │        FastAPI Backend          │             │
│           │    ($20-35/month with DB)      │             │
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
│              LiveKit Agent Workers                        │
│               (global edge - $5-10/month)                 │
└─────────────────────────────────────────────────────────────┘
```

**Total Monthly Cost: ~$25-45** (vs AWS ~$483)

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+ (for dashboard)
- Git

### Local Development

```bash
# Clone the repository
git clone <repo-url>
cd livekit-sales-agent

# Setup backend
cd backend
python -m venv venv
source venv/bin/activate  # or venv\Scripts\activate on Windows
pip install -r requirements.txt

# Setup environment
cp ../.env.example .env
# Edit .env with your API keys

# Initialize database
alembic upgrade head

# Start backend
uvicorn main:app --reload --port 8000

# In another terminal, start agent
cd ../agent
python sales_agent.py

# In another terminal, start dashboard
cd ../dashboard
npm install
npm run dev
```

## 📋 Required API Keys

| Service | Purpose | Get From | Cost |
|---------|---------|----------|------|
| LiveKit | Voice/WebRTC infrastructure | [livekit.io](https://livekit.io) | $0.0045/min |
| Twilio | Phone numbers & calling | [twilio.com](https://twilio.com) | $0.013/min |
| OpenAI | LLM (GPT-4o) | [platform.openai.com](https://platform.openai.com) | ~$0.002/min |
| Deepgram | Speech-to-Text | [deepgram.com](https://deepgram.com) | $0.0045/min |
| ElevenLabs | Text-to-Speech | [elevenlabs.io](https://elevenlabs.io) | $0.03/min |

## 💰 Cost Per Call

| Component | Cost per minute |
|-----------|----------------|
| LiveKit | $0.0045 |
| Deepgram STT | $0.0045 |
| OpenAI GPT-4o | ~$0.002 |
| ElevenLabs | $0.03 |
| Twilio | $0.013 |
| **Total AI/Telecom** | **~$0.05/min** |
| Infrastructure | ~$25-45/month |

**Recommended pricing for customers:** $0.10-0.20/minute or $500-2000/month

## Deployment Methods

### Method 1: Automated CI/CD (Recommended)

The project includes a GitHub Actions workflow (`.github/workflows/ci.yml`) that automatically builds and deploys to Railway on push to `main`.

**Prerequisites**:
1. Connect your GitHub repo to Railway.
2. Add `RAILWAY_TOKEN` to GitHub Secrets.
3. Configure environment variables in Railway Project Settings.

### Method 2: Shell Scripts (Manual)

Useful for initial setup or custom environments.

```bash
# Deploy backend to Railway
./scripts/deploy-railway.sh

# Deploy agent to Fly.io
./scripts/deploy-fly.sh

# Deploy dashboard to Vercel (or Railway)
./scripts/deploy-vercel.sh
# Note: Dashboard can now also be deployed to Railway via the Dockerfile
```

## 📁 Project Structure

```
livekit-sales-agent/
├── backend/                    # FastAPI backend API
│   ├── main.py                 # Application entry point
│   ├── database.py             # PostgreSQL + Redis config
│   ├── auth/                   # JWT authentication
│   ├── models/                 # SQLAlchemy models
│   │   ├── base.py             # Base model with tenant ID
│   │   ├── organization.py     # User + Organization
│   │   ├── lead.py             # Lead/Prospect models
│   │   ├── call.py             # Call + Campaign models
│   │   └── crm_sync.py         # CRM integration models
│   ├── api/                    # API routes
│   │   ├── auth.py             # Login/register endpoints
│   │   ├── leads.py            # Lead CRUD
│   │   ├── calls.py            # Call management
│   │   ├── campaigns.py        # Batch calling
│   │   ├── organizations.py    # Org settings
│   │   └── webhooks.py         # Twilio/CRM webhooks
│   ├── dependencies/           # FastAPI dependencies
│   │   ├── tenant.py           # Tenant extraction
│   │   ├── db.py               # DB session
│   │   └── rate_limit.py       # Rate limiting
│   ├── alembic/                # Database migrations
│   ├── Dockerfile.prod         # Production Docker
│   └── railway.toml            # Railway config
│
├── agent/                      # LiveKit voice agent
│   ├── sales_agent.py          # Main agent worker
│   ├── phone_provision.py      # Twilio phone setup
│   ├── Dockerfile.prod         # Production Docker
│   └── fly.toml                # Fly.io config
│
├── dashboard/                  # Next.js dashboard
│   ├── app/                    # Next.js 14 app router
│   ├── components/             # React components
│   ├── vercel.json             # Vercel config
│   └── Dockerfile
│
├── scripts/                    # Deployment scripts
│   ├── deploy-railway.sh
│   ├── deploy-fly.sh
│   ├── deploy-vercel.sh
│   └── deploy-all.sh
│
└── scripts/                    # Deployment utilities

## 📚 Documentation

- **[ARCHITECTURE.md](ARCHITECTURE.md)**: System design and data flow.
- **[API.md](API.md)**: API reference.
- **[SECURITY.md](SECURITY.md)**: Auth, RLS, and secrets.
- **[DEPLOYMENT.md](DEPLOYMENT.md)**: Detailed deployment guide.
- **[RUNBOOK.md](RUNBOOK.md)**: Operations and troubleshooting.
- **[STARTUP_GUIDE.md](STARTUP_GUIDE.md)**: Local development setup.
```

## 🔧 Configuration

### Environment Variables

See `.env.example` for full list. Key variables:

```bash
# Required
DATABASE_URL=postgresql://...          # Railway provides this
REDIS_URL=redis://...                  # Railway provides this
JWT_SECRET_KEY=your-secret-key         # Generate with: openssl rand -hex 32
LIVEKIT_API_KEY=...                    # From LiveKit Cloud
LIVEKIT_API_SECRET=...                 # From LiveKit Cloud
TWILIO_ACCOUNT_SID=...                 # From Twilio Console
TWILIO_AUTH_TOKEN=...                  # From Twilio Console
TWILIO_FROM_NUMBER=+1...                # Provisioned phone number

# AI Services
OPENAI_API_KEY=sk-...                  # From OpenAI
DEEPGRAM_API_KEY=...                   # From Deepgram
ELEVENLABS_API_KEY=...                 # From ElevenLabs

# Optional
SENTRY_DSN=...                         # Error tracking
HUBSPOT_API_KEY=...                    # CRM integration
```

### Authentication

The system uses JWT tokens with organization scoping:

```bash
# Login
curl -X POST https://api.yourdomain.com/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"user@example.com","password":"password"}'

# Response: { "access_token": "...", "refresh_token": "..." }

# Use token
curl https://api.yourdomain.com/api/leads \
  -H "Authorization: Bearer YOUR_TOKEN"
```

## 🛡️ Security Features

- **JWT Authentication** with organization scoping
- **Argon2 Password Hashing**
- **Rate Limiting** per organization (100 req/min default)
- **Row-Level Security** in PostgreSQL
- **Security Headers** (HSTS, CSP, X-Frame-Options)
- **Input Validation** with Pydantic
- **Webhook Signature Verification**
- **Audit Logging** for all actions

## 📊 Monitoring

### Railway Dashboard
- Built-in metrics and logs
- Auto-scaling
- Database metrics

### Sentry Integration
```bash
export SENTRY_DSN=your-sentry-dsn
# Errors automatically reported
```

### Health Check
```bash
curl https://api.yourdomain.com/health
# Returns: {"status": "healthy", "version": "2.0.0", ...}
```

## 📞 Testing

```bash
# Provision phone number
python agent/phone_provision.py

# Make test call
python -c "
import requests
r = requests.post('http://localhost:8000/api/calls/start', json={
    'lead_id': 'your-lead-id'
}, headers={'Authorization': 'Bearer YOUR_TOKEN'})
print(r.json())
"

# Check call status
curl http://localhost:8000/api/calls
```

## 🔄 Database Migrations

```bash
cd backend

# Create migration
alembic revision --autogenerate -m "Add new table"

# Run migrations
alembic upgrade head

# Rollback
alembic downgrade -1
```

## 📝 API Documentation

Once running, visit:
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

### Key Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/auth/login` | POST | Login and get tokens |
| `/api/auth/register` | POST | Register new organization |
| `/api/leads` | GET, POST | List/create leads |
| `/api/leads/{id}` | GET, PATCH, DELETE | Lead operations |
| `/api/calls` | GET | List calls |
| `/api/calls/start` | POST | Start a call |
| `/api/campaigns` | GET, POST | Campaign management |
| `/api/organizations/me` | GET | Get org details |
| `/api/organizations/me/stats` | GET | Usage statistics |

## 🤝 Contributing

1. Fork the repository
2. Create a feature branch
3. Make changes
4. Submit a pull request

## 📄 License

MIT License - see LICENSE file for details

## 🔗 Links

- [LiveKit Documentation](https://docs.livekit.io)
- [FastAPI Documentation](https://fastapi.tiangolo.com)
- [Railway Documentation](https://docs.railway.app)
- [Fly.io Documentation](https://fly.io/docs)

## 🆘 Support

- GitHub Issues: Report bugs and feature requests
- Documentation: See DEPLOYMENT.md for detailed setup

---

Built with ❤️ for B2B sales teams

# callum-livekit
