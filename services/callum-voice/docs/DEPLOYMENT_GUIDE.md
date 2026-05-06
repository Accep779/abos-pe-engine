# Deployment Guide

## Prerequisites

### Software/Tools Needed
- Python 3.11+
- Node.js 18+
- Git
- Docker (for local development)

### Access/Credentials Needed
- Twilio account (phone number, SID, auth token)
- LiveKit account (API key, secret)
- OpenAI account (API key)
- Deepgram account (API key)
- ElevenLabs account (API key)
- HubSpot account (for CRM sync)
- Railway account (for backend hosting)
- Fly.io account (for agent hosting)
- Vercel account (for dashboard hosting)

---

## Local Development Setup

### 1. Clone Repository
```bash
git clone <repo-url>
cd livekit-sales-agent
```

### 2. Backend Setup
```bash
cd backend

# Create virtual environment
python -m venv venv
source venv/bin/activate  # Linux/Mac
# or: venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp ../.env.example .env

# Edit .env with your API keys
```

### 3. Database Setup
```bash
# Ensure DATABASE_URL is set in .env

# Run migrations
alembic upgrade head
```

### 4. Start Backend
```bash
uvicorn main:app --reload --port 8000
```

### 5. Agent Setup
```bash
cd ../agent

# Create virtual environment
python -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Copy environment file
cp ../.env.example .env

# Edit .env with your API keys
```

### 6. Start Agent
```bash
python sales_agent.py
```

### 7. Dashboard Setup
```bash
cd ../dashboard

# Install dependencies
npm install

# Copy environment file
cp .env.example .env.local

# Start development server
npm run dev
```

---

## Environment Variables

### Backend (.env)
| Variable | Purpose | Example |
|----------|---------|---------|
| DATABASE_URL | PostgreSQL connection | postgresql://... |
| REDIS_URL | Redis connection | redis://... |
| JWT_SECRET_KEY | JWT signing key | (generate with openssl rand -hex 32) |
| LIVEKIT_URL | LiveKit server | wss://... |
| LIVEKIT_API_KEY | LiveKit API key | ... |
| LIVEKIT_API_SECRET | LiveKit secret | ... |
| TWILIO_ACCOUNT_SID | Twilio SID | AC... |
| TWILIO_AUTH_TOKEN | Twilio token | ... |
| TWILIO_FROM_NUMBER | Phone number | +1234567890 |
| OPENAI_API_KEY | OpenAI key | sk-... |
| DEEPGRAM_API_KEY | Deepgram key | ... |
| ELEVENLABS_API_KEY | ElevenLabs key | ... |
| HUBSPOT_API_KEY | HubSpot key | ... |
| SENTRY_DSN | Error tracking | https://... |
| ENV | Environment | development/production |

### Agent (.env)
| Variable | Purpose | Example |
|----------|---------|---------|
| LIVEKIT_URL | LiveKit server | wss://... |
| LIVEKIT_API_KEY | LiveKit API key | ... |
| LIVEKIT_API_SECRET | LiveKit secret | ... |
| OPENAI_API_KEY | OpenAI key | sk-... |
| DEEPGRAM_API_KEY | Deepgram key | ... |
| ELEVENLABS_API_KEY | ElevenLabs key | ... |
| API_URL | Backend URL | http://localhost:8000 |

---

## Production Deployment

### Method 1: Railway (Backend)

1. Connect GitHub repo to Railway
2. Set environment variables in Railway dashboard
3. Deploy from Railway UI or push to main branch

```bash
# Or use CLI
railway login
railway init
railway deploy
```

### Method 2: Fly.io (Agent)

```bash
# Install flyctl
flyctl auth login

# Deploy agent
cd agent
flyctl deploy
```

### Method 3: Vercel (Dashboard)

```bash
cd dashboard
vercel deploy --prod
```

---

## Docker Deployment

### Backend
```bash
cd backend
docker build -f Dockerfile.prod -t sales-agent-backend .
docker run -p 8000:8000 --env-file .env sales-agent-backend
```

### Agent
```bash
cd agent
docker build -f Dockerfile.prod -t sales-agent .
docker run --env-file .env sales-agent
```

### Dashboard
```bash
cd dashboard
docker build -t sales-agent-dashboard .
docker run -p 3000:3000 sales-agent-dashboard
```

---

## Monitoring

### Health Checks
```bash
curl https://your-api.com/health
```

### Logs
- Railway: Dashboard → Deployments → View logs
- Fly.io: `flyctl logs`

### Metrics
```bash
curl https://your-api.com/metrics
```

### Error Tracking
- Set SENTRY_DSN environment variable
- Errors automatically reported to Sentry

---

## Troubleshooting

### Common Issues

**Agent not connecting to calls:**
- Check LiveKit credentials
- Verify Twilio webhooks are configured

**CRM sync failing:**
- Verify HubSpot API key
- Check token expiration

**Database connection errors:**
- Verify DATABASE_URL format
- Check network/firewall rules

**WebSocket connection issues:**
- Check Redis connection
- Verify CORS settings

---

## Security Checklist

- [ ] JWT_SECRET_KEY is strong and unique
- [ ] Environment variables are not committed to git
- [ ] Database uses SSL
- [ ] CORS restricted to known origins
- [ ] Rate limiting enabled
- [ ] Security headers configured
- [ ] API keys rotated periodically
