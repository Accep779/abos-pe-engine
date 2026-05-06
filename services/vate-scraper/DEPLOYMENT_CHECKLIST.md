# VATE Deployment Checklist

**Quick reference** for deploying VATE full-stack (backend + frontend) locally or to production.

---

## 🏃 Quick Start (5 minutes)

### Prerequisites Check

```bash
# Check installed versions
python --version          # Should be 3.11+
node --version           # Should be 18+
npm --version            # Should be 9+
docker --version         # Optional but recommended
```

### 1. Start Backend

```bash
cd backend

# Setup environment
python -m venv venv
source venv/bin/activate    # Windows: venv\Scripts\activate
pip install -r requirements.txt

# Configure
cat > .env <<EOF
DATABASE_URL=postgresql://user:password@localhost:5432/vate
REDIS_URL=redis://localhost:6379
ANTHROPIC_API_KEY=your-key-here
EOF

# Run migrations
alembic upgrade head

# Start server
uvicorn api.main:app --reload
```

**✅ Backend ready at**: `http://localhost:8000`  
**✅ API docs at**: `http://localhost:8000/docs`

### 2. Start Frontend

```bash
cd frontend

# Install dependencies
npm install

# Configure
cat > .env.local <<EOF
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_USE_MOCK_API=false
EOF

# Start dev server
npm run dev
```

**✅ Frontend ready at**: `http://localhost:3000`

### 3. Test Integration

Navigate to:
- Analytics: `http://localhost:3000/dashboard/analytics`
- Deal detail: `http://localhost:3000/dashboard/deals/[deal-id]`

---

## 🐳 Docker Compose (Recommended for Production)

```bash
# Start all services
docker-compose up -d

# Watch logs
docker-compose logs -f backend
docker-compose logs -f frontend

# Verify health
curl http://localhost:8000/health      # Backend
curl http://localhost:3000              # Frontend
curl http://localhost:5432              # PostgreSQL (ports may vary)

# Stop services
docker-compose down
```

**Services running:**
- Backend: `http://localhost:8000`
- Frontend: `http://localhost:3000`
- PostgreSQL: `localhost:5432`
- Redis: `localhost:6379`
- Nginx (reverse proxy): `http://localhost`

---

## 📋 Pre-Deployment Checklist

### Backend Readiness

- [ ] Python 3.11+ installed
- [ ] PostgreSQL 15+ running locally or in Docker
- [ ] Redis running locally or in Docker
- [ ] `.env` file created with `DATABASE_URL`, `REDIS_URL`, `ANTHROPIC_API_KEY`
- [ ] Database migrations run: `alembic upgrade head`
- [ ] Backend starts without errors: `uvicorn api.main:app --reload`
- [ ] API docs accessible: `http://localhost:8000/docs`
- [ ] Health check passes: `curl http://localhost:8000/health`

### Frontend Readiness

- [ ] Node.js 18+ installed
- [ ] Dependencies installed: `npm install`
- [ ] `.env.local` created with `NEXT_PUBLIC_API_URL` and `NEXT_PUBLIC_USE_MOCK_API`
- [ ] Frontend starts without errors: `npm run dev`
- [ ] No TypeScript errors: `npm run type-check`
- [ ] Builds successfully: `npm run build`
- [ ] Frontend loads at `http://localhost:3000`

### Integration Readiness

- [ ] Backend responds to API calls:
  ```bash
  curl http://localhost:8000/api/analytics/pipeline-health
  ```
- [ ] Frontend loads real data (not mock):
  ```bash
  # Check Network tab in DevTools
  # Should see calls to http://localhost:8000/api
  ```
- [ ] Components render without errors:
  - [ ] PipelineHealthDashboard on analytics page
  - [ ] MatchQualityScorecard on deal detail page

---

## 🌍 Environment Configuration

### Development (Local)

**`.env` (Backend)**
```env
DATABASE_URL=postgresql://user:password@localhost:5432/vate
REDIS_URL=redis://localhost:6379
ANTHROPIC_API_KEY=sk-...
LOG_LEVEL=DEBUG
ENVIRONMENT=development
```

**`.env.local` (Frontend)**
```env
NEXT_PUBLIC_API_URL=http://localhost:8000/api
NEXT_PUBLIC_USE_MOCK_API=false
```

### Staging

**`.env` (Backend)**
```env
DATABASE_URL=postgresql://user:pw@staging-rds.rds.amazonaws.com:5432/vate
REDIS_URL=redis://staging-cache.elasticache.amazonaws.com:6379
ANTHROPIC_API_KEY=sk-...
LOG_LEVEL=INFO
ENVIRONMENT=staging
```

**`.env.local` (Frontend)**
```env
NEXT_PUBLIC_API_URL=https://staging-api.vate.com/api
NEXT_PUBLIC_USE_MOCK_API=false
```

### Production

**`.env` (Backend)**
```env
DATABASE_URL=postgresql://user:pw@prod-rds.rds.amazonaws.com:5432/vate
REDIS_URL=redis://prod-cache.elasticache.amazonaws.com:6379
ANTHROPIC_API_KEY=sk-...
LOG_LEVEL=WARNING
ENVIRONMENT=production
SECRET_KEY=your-secret-key-min-32-chars
STRIPE_SECRET_KEY=sk_live_...
```

**`.env.local` (Frontend)**
```env
NEXT_PUBLIC_API_URL=https://api.vate.com/api
NEXT_PUBLIC_USE_MOCK_API=false
```

---

## 🧪 Testing Checklist

### Unit Tests

```bash
# Backend
cd backend
pytest                                 # Run all tests
pytest tests/test_pipeline_health.py   # Specific test

# Frontend
cd frontend
npm test                               # Run Jest tests
```

### Integration Tests

```bash
# Backend + Frontend together
# 1. Ensure backend is running on localhost:8000
# 2. Ensure frontend is running on localhost:3000
# 3. Set NEXT_PUBLIC_USE_MOCK_API=false in .env.local
# 4. Navigate to http://localhost:3000/dashboard/analytics
# 5. Verify PipelineHealthDashboard loads data from backend (not mock)

# Check Network tab:
# Should see POST/GET to http://localhost:8000/api/analytics/pipeline-health
```

### API Endpoint Tests

```bash
# Authentication
curl -H "Authorization: Bearer $TOKEN" http://localhost:8000/api/deals

# Pipeline health (no auth required for demo)
curl http://localhost:8000/api/analytics/pipeline-health

# Buyer engagement
curl http://localhost:8000/api/analytics/buyer-engagement

# Valuation
curl http://localhost:8000/api/companies/{client_id}/valuation

# Comps
curl "http://localhost:8000/api/companies/{client_id}/comps?months=12&limit=5"
```

### Performance Tests

```bash
# Backend response times
ab -n 100 -c 10 http://localhost:8000/api/analytics/pipeline-health

# Frontend bundle size
cd frontend
npm run analyze    # Shows code split breakdown

# Lighthouse
npm run build
npm run start
# Then run Chrome DevTools Lighthouse audit
```

---

## 🚀 Deployment Commands

### Build Artifacts

```bash
# Backend (if using Docker)
docker build -f backend/Dockerfile -t vate-backend:latest ./backend

# Frontend (if using Docker)
docker build -f frontend/Dockerfile -t vate-frontend:latest ./frontend

# Or use docker-compose (builds both)
docker-compose build
```

### Deploy to Cloud

**AWS ECS Example:**
```bash
# Backend
aws ecs register-task-definition --cli-input-json file://backend-task.json
aws ecs update-service --cluster vate-prod --service backend --force-new-deployment

# Frontend
aws s3 sync frontend/out s3://vate-static-site/
aws cloudfront create-invalidation --distribution-id E123 --paths "/*"
```

**Heroku Example:**
```bash
# Backend
heroku container:push web -a vate-backend-prod
heroku container:release web -a vate-backend-prod

# Frontend (if deployed to Vercel)
npm run build
vercel deploy --prod
```

---

## 🔍 Troubleshooting

### Backend Issues

| Problem | Solution |
|---------|----------|
| `psycopg2.OperationalError` | Start PostgreSQL: `brew services start postgresql` or `docker run postgres:15` |
| `ConnectionError: Redis` | Start Redis: `redis-server` or `docker run redis` |
| `ModuleNotFoundError: fastapi` | Install deps: `pip install -r requirements.txt` |
| Port 8000 in use | `lsof -i :8000 && kill -9 <PID>` or use `--port 8001` |
| `No module named 'alembic'` | Run migrations: `alembic upgrade head` |

### Frontend Issues

| Problem | Solution |
|---------|----------|
| API calls failing | Check `.env.local` has correct `NEXT_PUBLIC_API_URL` |
| `NEXT_PUBLIC_USE_MOCK_API` ignored | Rebuild: `npm run dev` (env vars only re-read on start) |
| Port 3000 in use | Use different port: `npm run dev -- -p 3001` |
| TypeScript errors | Run type check: `npm run type-check` |
| Stale component state | Clear `.next` folder: `rm -rf .next` && `npm run dev` |

### Integration Issues

| Problem | Solution |
|---------|----------|
| CORS errors | Ensure backend CORS allows `http://localhost:3000` |
| 401 Unauthorized | Check auth token is in `.env` and passed correctly |
| Mock API still showing | Verify `NEXT_PUBLIC_USE_MOCK_API=false` and rebuild frontend |
| Slow API responses | Check backend query performance, enable query logging: `LOG_LEVEL=DEBUG` |

---

## 📊 Monitoring & Logs

### Backend Logs

```bash
# Real-time logs
docker-compose logs -f backend

# With filtering
docker-compose logs backend | grep "ERROR"
docker-compose logs backend | grep "pipeline-health"
```

### Frontend Logs

```bash
# Browser console
# Open DevTools → Console tab

# Build logs
npm run build 2>&1 | tee build.log

# Server logs
npm run dev          # Shows requests in terminal
```

### Database Health

```bash
# Check PostgreSQL connection
psql -U user -h localhost -d vate -c "SELECT 1"

# Check migrations applied
psql -U user -h localhost -d vate -c "SELECT * FROM alembic_version"

# Check Redis connection
redis-cli ping       # Should return PONG
```

---

## 🔐 Security Checklist (Production)

- [ ] `SECRET_KEY` is set and random (min 32 chars)
- [ ] `ANTHROPIC_API_KEY` is not committed to git
- [ ] Database credentials use strong passwords
- [ ] HTTPS enabled on all endpoints
- [ ] CORS configured to specific origins (not `*`)
- [ ] Rate limiting enabled on API routes
- [ ] Authentication middleware active
- [ ] Audit logging enabled
- [ ] Database backups scheduled daily
- [ ] Redis persistence enabled

---

## 🎯 Success Criteria

After deployment, verify:

✅ **Backend**
- Starts without errors
- API docs accessible at `/docs`
- Health check returns 200
- Database connected
- Redis connected

✅ **Frontend**
- Builds successfully
- Starts without errors
- Loads at `http://localhost:3000`
- No console errors
- TypeScript passes

✅ **Integration**
- Analytics page loads data from `/api/analytics/pipeline-health`
- Deal detail page shows `MatchQualityScorecard`
- API calls visible in browser Network tab
- No CORS errors

✅ **Features**
- Pipeline health dashboard displays metrics
- Match quality scorecard renders properly
- Buyer engagement scores load
- Valuation widget loads

---

## 📞 Support

If issues persist:

1. Check [VATE_INTEGRATION_GUIDE.md](./VATE_INTEGRATION_GUIDE.md) for detailed setup
2. Review [backend/README.md](./backend/README.md) for backend-specific issues
3. Review [frontend/README.md](./frontend/README.md) for frontend-specific issues
4. Check [ARCHITECTURE.md](./ARCHITECTURE.md) for system design context
5. Enable debug logging: `LOG_LEVEL=DEBUG` in backend `.env`

---

**Last Updated**: February 2026  
**Version**: 1.0  
**Maintained By**: Engineering Team
