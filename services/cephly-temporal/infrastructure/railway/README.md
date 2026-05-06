# Railway MVP Production Deployment Guide

## Overview
Deploy Cephly Multi-Agents to Railway for MVP Production ($300-400/month).

## Architecture
```
┌─────────────────────────────────────────────────────────────┐
│                        Railway Platform                      │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────┐  │
│  │   Backend    │  │   Frontend   │  │  Celery Worker   │  │
│  │   (FastAPI)  │  │   (Next.js)  │  │   (Background)   │  │
│  └──────────────┘  └──────────────┘  └──────────────────┘  │
│           │                                            │    │
│           └──────────────┬─────────────────────────────┘    │
│                          │                                  │
│              ┌───────────┴───────────┐                      │
│              │                       │                      │
│         ┌────▼────┐           ┌──────▼──────┐              │
│         │  Neon   │           │   Upstash   │              │
│         │ Postgres│           │    Redis    │              │
│         └─────────┘           └─────────────┘              │
└─────────────────────────────────────────────────────────────┘
```

## Prerequisites

1. Railway account (railway.app)
2. Neon account (neon.tech) - PostgreSQL
3. Upstash account (upstash.com) - Redis
4. Sentry account (sentry.io) - Error tracking

## Deployment Steps

### Step 1: Create Project
```bash
# Install Railway CLI
npm install -g @railway/cli

# Login
railway login

# Create project
railway init --name cephly-production
```

### Step 2: Add Services

#### Backend API
```bash
railway add --service backend
railway up --service backend
```

#### Frontend
Create separate service for frontend or deploy to Vercel (recommended).

```bash
# Option A: Railway (simpler)
railway add --service frontend

# Option B: Vercel (better for Next.js)
# Deploy frontend to Vercel separately
```

#### Celery Worker
```bash
railway add --service worker
railway variables --service worker --set "SERVICE_TYPE=worker"
```

### Step 3: Configure Environment Variables

Set these in Railway Dashboard for each service:

#### Required Variables
```bash
# Application
DEBUG=false
APP_NAME="Cephly Multi-Agents"
SECRET_KEY=<generate-strong-secret>

# Database (Neon)
DATABASE_URL="postgresql+asyncpg://..."

# Redis (Upstash)
REDIS_URL="rediss://..."

# AI/LLM
ANTHROPIC_API_KEY=sk-ant-...

# Shopify
SHOPIFY_API_KEY=...
SHOPIFY_API_SECRET=...
SHOPIFY_SCOPES="read_products,read_orders,read_customers,write_products"

# Monitoring
SENTRY_DSN=https://...@sentry.io/...
SENTRY_ENVIRONMENT=production
SENTRY_RELEASE=$(git describe --tags --always)

# Slack Alerts (optional)
SLACK_WEBHOOK_URL=https://hooks.slack.com/...

# Token Vault
TOKEN_ENCRYPTION_KEY=<32-byte-base64-key>
USE_TOKEN_VAULT=true
```

Generate encryption key:
```python
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

### Step 4: Database Setup

1. Create Neon PostgreSQL database
2. Run migrations:
```bash
railway run --service backend -- alembic upgrade head
```

### Step 5: Health Checks

Verify deployment:
```bash
curl https://your-app.up.railway.app/health
```

Expected response:
```json
{
  "status": "healthy",
  "database": "connected"
}
```

## Cost Breakdown (MVP)

| Service | Provider | Estimated Monthly |
|---------|----------|-------------------|
| Backend API | Railway | $20-40 |
| Frontend | Vercel (Hobby) or Railway | $0-20 |
| Celery Worker | Railway | $10-20 |
| PostgreSQL | Neon (Free tier initially) | $0-19 |
| Redis | Upstash (Free tier initially) | $0-10 |
| Error Tracking | Sentry (Developer plan) | $0 |
| **Total** | | **$30-109/month** |

Note: Start with free tiers, scale up as needed.

## Scaling Strategy

### When to Scale
- CPU usage > 70% consistently
- Memory usage > 80% consistently
- Response times > 500ms p95
- Queue backlog growing

### Scaling Options
1. **Vertical**: Increase service resources in Railway dashboard
2. **Horizontal**: Increase replica count
3. **Database**: Upgrade Neon plan
4. **Cache**: Upgrade Upstash plan

## Monitoring

### Railway Dashboard
- CPU/Memory usage
- Request logs
- Deployment history

### Sentry
- Error tracking
- Performance monitoring
- Release tracking

### Uptime Monitoring (add free service)
- UptimeRobot (free tier)
- Pingdom (free tier)

## Backup Strategy

### Database (Neon)
- Automatic daily backups included
- Point-in-time recovery available

### Manual Backup
```bash
# Create backup script
pg_dump $DATABASE_URL > backup_$(date +%Y%m%d).sql
```

## Troubleshooting

### Common Issues

1. **Database Connection Failed**
   - Verify DATABASE_URL format
   - Check Neon connection limit
   - Ensure SSL mode is enabled

2. **Redis Connection Failed**
   - Verify REDIS_URL uses `rediss://` for SSL
   - Check Upstash connection limits

3. **Out of Memory**
   - Reduce worker concurrency
   - Increase Railway service memory
   - Optimize large queries

4. **Build Failures**
   - Check `.railwayignore` exclusions
   - Verify Dockerfile syntax
   - Check build logs in Railway dashboard

## Security Checklist

- [ ] DEBUG=false in production
- [ ] Strong SECRET_KEY generated
- [ ] TOKEN_ENCRYPTION_KEY set
- [ ] HTTPS enforced (Railway provides this)
- [ ] Database credentials rotated
- [ ] Sentry DSN configured
- [ ] Slack webhook for critical alerts

## Next Steps

1. Set up custom domain
2. Configure CDN for static assets
3. Add load testing
4. Create runbooks for incidents
5. Set up staging environment
