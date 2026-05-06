# PRD: Cephly Multi-Agents Production Deployment

## Overview
Deploy the cephly_multiagnets AI-powered inventory clearance system to production with full monitoring, CI/CD, and operational readiness.

## Current State
- **Repository**: cephly_multiagnets
- **Completion**: 85%
- **Production Viability**: 7.5/10
- **Status**: Core application ready, infrastructure gaps remain

## Target State
- Production-ready deployment on Kubernetes
- Full observability (metrics, logging, tracing, alerting)
- Automated CI/CD pipeline
- Merged features from sibling repositories
- 9.5/10 production viability score

---

## Requirements

### 1. Monitoring & Observability Stack

#### 1.1 Application Performance Monitoring (Sentry)
**Priority**: Critical
**Acceptance Criteria**:
- [ ] Sentry SDK integrated in backend (FastAPI)
- [ ] Sentry SDK integrated in frontend (Next.js)
- [ ] Error tracking for all uncaught exceptions
- [ ] Performance monitoring for API endpoints
- [ ] Release tracking integrated with CI/CD
- [ ] Alert rules configured for critical errors
- [ ] Environment-specific DSN configuration

**Files to Modify**:
- `backend/app/main.py` - Add Sentry middleware
- `backend/app/config.py` - Add SENTRY_DSN setting
- `frontend/next.config.js` - Add Sentry configuration
- `frontend/pages/_app.tsx` - Initialize Sentry

**Estimated Effort**: 4 hours

#### 1.2 Metrics Collection (Prometheus)
**Priority**: Critical
**Acceptance Criteria**:
- [ ] prometheus-fastapi-instrumentator integrated
- [ ] Custom business metrics defined:
  - Campaign execution count
  - Agent execution duration
  - LLM API costs per merchant
  - Inventory scan frequency
  - Revenue recovered
- [ ] /metrics endpoint exposed
- [ ] Database connection pool metrics
- [ ] Redis metrics
- [ ] Celery task metrics

**Files to Create**:
- `backend/app/services/metrics.py` - Custom metrics definitions

**Files to Modify**:
- `backend/app/main.py` - Instrument FastAPI app
- `backend/app/config.py` - Add metrics configuration

**Estimated Effort**: 6 hours

#### 1.3 Visualization & Alerting (Grafana)
**Priority**: Critical
**Acceptance Criteria**:
- [ ] Grafana dashboards created:
  - System health (CPU, memory, disk)
  - Application performance (latency, throughput, errors)
  - Business metrics (revenue, campaigns, inventory)
  - Agent performance (execution times, success rates)
  - LLM usage (costs, tokens, provider breakdown)
- [ ] Dashboard JSON exported and stored in repo
- [ ] Alert rules configured for:
  - High error rate (>5% in 5 min)
  - High latency (p95 > 2s for 5 min)
  - Low disk space (<20%)
  - Database connection issues
  - Redis connection failures

**Files to Create**:
- `infrastructure/grafana/dashboards/system-health.json`
- `infrastructure/grafana/dashboards/app-performance.json`
- `infrastructure/grafana/dashboards/business-metrics.json`
- `infrastructure/grafana/alerts/rules.yml`
- `infrastructure/grafana/datasources.yml`

**Estimated Effort**: 8 hours

#### 1.4 Log Aggregation (Loki/ELK)
**Priority**: High
**Acceptance Criteria**:
- [ ] Structured logging configured in backend (JSON format)
- [ ] Log levels: DEBUG, INFO, WARN, ERROR
- [ ] Correlation IDs for request tracing
- [ ] Loki or ELK stack configured
- [ ] Log retention policy (30 days)
- [ ] Searchable logs by: merchant_id, agent_type, request_id

**Files to Create**:
- `backend/app/services/logger.py` - Structured logger

**Files to Modify**:
- `backend/app/main.py` - Configure logging middleware
- `backend/app/middleware/correlation.py` - Add correlation ID

**Estimated Effort**: 6 hours

#### 1.5 Distributed Tracing (Jaeger/Tempo)
**Priority**: Medium
**Acceptance Criteria**:
- [ ] OpenTelemetry integrated
- [ ] Traces across: API → Service → DB/Redis/External API
- [ ] Agent workflow tracing (Temporal activities)
- [ ] Frontend to backend trace propagation
- [ ] Trace sampling configured (10% for production)

**Files to Create**:
- `backend/app/services/tracing.py` - Tracing configuration

**Files to Modify**:
- `backend/app/main.py` - Add tracing middleware
- `backend/requirements.txt` - Add otel dependencies

**Estimated Effort**: 8 hours

---

### 2. CI/CD Pipeline

#### 2.1 GitHub Actions Workflow
**Priority**: Critical
**Acceptance Criteria**:
- [ ] `.github/workflows/ci.yml` - Pull request checks:
  - Run pytest (backend)
  - Run jest (frontend)
  - Lint checks (flake8, eslint)
  - Type checks (mypy, tsc)
  - Security scan (bandit, npm audit)
  - Docker build test
- [ ] `.github/workflows/cd-staging.yml` - Staging deployment:
  - Build and push Docker images
  - Run database migrations
  - Deploy to staging Kubernetes
  - Smoke tests
- [ ] `.github/workflows/cd-production.yml` - Production deployment:
  - Manual approval gate
  - Blue-green deployment
  - Database migration with rollback plan
  - Post-deploy health checks
  - Sentry release creation

**Files to Create**:
- `.github/workflows/ci.yml`
- `.github/workflows/cd-staging.yml`
- `.github/workflows/cd-production.yml`
- `.github/workflows/scripts/smoke-test.sh`

**Estimated Effort**: 12 hours

#### 2.2 Container Registry Integration
**Priority**: Critical
**Acceptance Criteria**:
- [ ] GitHub Container Registry (ghcr.io) configured
- [ ] Multi-stage Docker builds optimized
- [ ] Image tagging strategy: sha, branch, semantic version
- [ ] Vulnerability scanning (Trivy/Snyk)
- [ ] Image signing (Cosign)

**Files to Modify**:
- `backend/Dockerfile` - Optimize multi-stage build
- `frontend/Dockerfile` - Create optimized build

**Estimated Effort**: 4 hours

#### 2.3 Database Migration Automation
**Priority**: High
**Acceptance Criteria**:
- [ ] Alembic migrations run automatically in CI/CD
- [ ] Migration dry-run in CI
- [ ] Rollback strategy documented
- [ ] Database backup before migration
- [ ] Migration status check in health endpoint

**Files to Create**:
- `.github/workflows/scripts/migrate-db.sh`
- `backend/app/routers/health.py` - Add migration status

**Estimated Effort**: 4 hours

---

### 3. Kubernetes Deployment

#### 3.1 Kubernetes Manifests
**Priority**: Critical
**Acceptance Criteria**:
- [ ] Namespace configuration
- [ ] Backend deployment:
  - 3 replicas minimum
  - Resource limits (CPU: 500m-1000m, Memory: 512Mi-1Gi)
  - Liveness probe (/health/live)
  - Readiness probe (/health/ready)
  - Startup probe for slow starts
  - Horizontal Pod Autoscaler (HPA)
- [ ] Frontend deployment:
  - 2 replicas minimum
  - Resource limits (CPU: 100m-250m, Memory: 128Mi-256Mi)
  - Nginx configuration for static files
- [ ] PostgreSQL StatefulSet:
  - Persistent Volume Claim (100Gi)
  - Backup sidecar container
  - Read replica configuration
- [ ] Redis StatefulSet:
  - Persistent storage for queues
  - Memory limits
- [ ] Temporal Server deployment:
  - Server + UI + Elasticsearch
  - Persistence configuration
- [ ] Celery workers Deployment:
  - Worker pods for background tasks
  - Beat scheduler pod
  - Resource limits

**Files to Create**:
- `infrastructure/k8s/namespace.yml`
- `infrastructure/k8s/backend/deployment.yml`
- `infrastructure/k8s/backend/service.yml`
- `infrastructure/k8s/backend/hpa.yml`
- `infrastructure/k8s/frontend/deployment.yml`
- `infrastructure/k8s/frontend/service.yml`
- `infrastructure/k8s/postgres/statefulset.yml`
- `infrastructure/k8s/postgres/service.yml`
- `infrastructure/k8s/redis/statefulset.yml`
- `infrastructure/k8s/temporal/server.yml`
- `infrastructure/k8s/celery/worker.yml`
- `infrastructure/k8s/celery/beat.yml`

**Estimated Effort**: 16 hours

#### 3.2 Helm Charts (Optional but Recommended)
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Helm chart for application
- [ ] Values files for: dev, staging, production
- [ ] Template for secrets (external)
- [ ] Chart dependencies (PostgreSQL, Redis)

**Files to Create**:
- `infrastructure/helm/cephly/Chart.yaml`
- `infrastructure/helm/cephly/values.yaml`
- `infrastructure/helm/cephly/values-production.yaml`
- `infrastructure/helm/cephly/templates/*.yaml`

**Estimated Effort**: 8 hours

#### 3.3 Secrets Management
**Priority**: Critical
**Acceptance Criteria**:
- [ ] External Secrets Operator or Sealed Secrets
- [ ] Secrets stored in: AWS Secrets Manager / GCP Secret Manager / Azure Key Vault
- [ ] No secrets in Git
- [ ] Secret rotation process documented
- [ ] Database credentials separated per environment

**Files to Create**:
- `infrastructure/k8s/secrets/external-secrets.yml`
- `docs/SECRET_MANAGEMENT.md`

**Estimated Effort**: 4 hours

#### 3.4 Ingress & SSL
**Priority**: Critical
**Acceptance Criteria**:
- [ ] NGINX Ingress Controller configured
- [ ] TLS certificates (cert-manager + Let's Encrypt)
- [ ] Domain configuration: api.cephly.com, app.cephly.com
- [ ] Rate limiting at ingress level
- [ ] CORS configuration
- [ ] WAF rules (if using cloud provider)

**Files to Create**:
- `infrastructure/k8s/ingress/nginx-ingress.yml`
- `infrastructure/k8s/ingress/certificate.yml`
- `infrastructure/k8s/ingress/rate-limit.yml`

**Estimated Effort**: 4 hours

---

### 4. Feature Merging from Sibling Repositories

#### 4.1 External Sales Channels (from cephly_ecom)
**Priority**: High
**Acceptance Criteria**:
- [ ] Port `channels/` module
- [ ] eBay Trading API adapter
- [ ] Amazon SP-API adapter
- [ ] Channel router logic for inventory distribution
- [ ] Multi-channel listing synchronization
- [ ] Fee optimization by channel

**Files to Port**:
- `channels/amazon.py`
- `channels/ebay.py`
- `channels/email.py`
- `channels/router.py`
- `channels/base.py`

**Estimated Effort**: 8 hours

#### 4.2 Platform Adapters (from cephly_ecom)
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Complete WooCommerce adapter (REST API wrapper)
- [ ] Complete BigCommerce adapter (OAuth + webhooks)
- [ ] Platform-agnostic data model improvements
- [ ] Adapter factory pattern

**Files to Port**:
- `adapters/woocommerce.py`
- `adapters/bigcommerce.py`
- `adapters/factory.py`

**Estimated Effort**: 6 hours

#### 4.3 Advanced Reactivation (from inventory-clarence-)
**Priority**: High
**Acceptance Criteria**:
- [ ] Multi-touch journey orchestration (5+ stages)
- [ ] Progressive offer escalation (15% → 50%)
- [ ] Cross-channel coordination (Email + SMS sync)
- [ ] Engagement-based timing optimization
- [ ] Merchant Journey tracking (long-term goals)
- [ ] Journey types: reactivation, abandoned_cart, post_purchase

**Files to Port**:
- `agents/reactivation.py` (advanced version)
- `models/merchant_journey.py`
- `services/journey_service.py`

**Estimated Effort**: 8 hours

#### 4.4 Store DNA Analysis (from inventory-clarence-)
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Brand tone analysis via LLM
- [ ] Industry classification (Fashion, Electronics, etc.)
- [ ] AOV P50/P90 calculation
- [ ] URL scraping for brand signals
- [ ] Brand guide parsing (markdown support)
- [ ] Identity description storage

**Files to Port**:
- `services/dna_service.py`
- `models/store_dna.py` (enhanced)
- `routers/dna.py`

**Estimated Effort**: 6 hours

#### 4.5 Documentation (from cephly_ecom)
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Copy SYSTEM_BLUEPRINT.md
- [ ] Copy PRODUCTION_CHECKLIST.md
- [ ] Copy Skills System documentation
- [ ] Copy External Channels Implementation Plan
- [ ] Copy Migration Guide

**Estimated Effort**: 2 hours

---

### 5. Operational Readiness

#### 5.1 Runbooks
**Priority**: High
**Acceptance Criteria**:
- [ ] Incident response runbook
- [ ] Database backup/restore procedures
- [ ] Rollback procedures
- [ ] Scaling procedures
- [ ] Agent debugging guide

**Files to Create**:
- `docs/runbooks/INCIDENT_RESPONSE.md`
- `docs/runbooks/DATABASE_OPERATIONS.md`
- `docs/runbooks/DEPLOYMENT_ROLLBACK.md`
- `docs/runbooks/SCALING.md`
- `docs/runbooks/AGENT_DEBUGGING.md`

**Estimated Effort**: 6 hours

#### 5.2 Disaster Recovery
**Priority**: High
**Acceptance Criteria**:
- [ ] RPO (Recovery Point Objective): < 1 hour
- [ ] RTO (Recovery Time Objective): < 4 hours
- [ ] Automated database backups (hourly)
- [ ] Cross-region backup replication
- [ ] Documented restore procedures
- [ ] Regular DR drills scheduled

**Files to Create**:
- `docs/DISASTER_RECOVERY.md`
- `infrastructure/k8s/postgres/backup-cronjob.yml`

**Estimated Effort**: 6 hours

#### 5.3 Security Hardening
**Priority**: Critical
**Acceptance Criteria**:
- [ ] Network policies configured
- [ ] Pod security policies
- [ ] RBAC configuration
- [ ] Container scanning in CI/CD
- [ ] Dependency vulnerability scanning
- [ ] Penetration testing completed
- [ ] Security headers verified
- [ ] Rate limiting verified

**Files to Create**:
- `infrastructure/k8s/security/network-policies.yml`
- `infrastructure/k8s/security/rbac.yml`

**Estimated Effort**: 8 hours

---

### 6. Performance Optimization

#### 6.1 Database Optimization
**Priority**: High
**Acceptance Criteria**:
- [ ] Query performance analysis completed
- [ ] Missing indexes added
- [ ] N+1 queries eliminated
- [ ] Connection pooling optimized (asyncpg)
- [ ] Read replica configuration
- [ ] Query caching strategy (Redis)

**Files to Modify**:
- `backend/app/models.py` - Add indexes
- `backend/app/database.py` - Optimize pooling

**Estimated Effort**: 8 hours

#### 6.2 Caching Strategy
**Priority**: High
**Acceptance Criteria**:
- [ ] Redis caching layer for product data
- [ ] Cache invalidation strategy
- [ ] Store DNA caching
- [ ] Campaign data caching
- [ ] Cache hit/miss metrics

**Files to Create**:
- `backend/app/services/cache.py`

**Estimated Effort**: 6 hours

#### 6.3 Frontend Optimization
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Bundle size analysis
- [ ] Code splitting implemented
- [ ] Image optimization
- [ ] CDN configuration
- [ ] Core Web Vitals: LCP < 2.5s, FID < 100ms, CLS < 0.1

**Files to Modify**:
- `frontend/next.config.js` - Enable optimization
- `frontend/package.json` - Add analyze script

**Estimated Effort**: 6 hours

---

### 7. Documentation

#### 7.1 API Documentation
**Priority**: High
**Acceptance Criteria**:
- [ ] OpenAPI/Swagger documentation complete
- [ ] All endpoints documented with examples
- [ ] Authentication documented
- [ ] Error responses documented
- [ ] Webhook documentation
- [ ] Postman collection exported

**Files to Create**:
- `docs/API.md`
- `docs/WEBHOOKS.md`
- `docs/postman-collection.json`

**Estimated Effort**: 8 hours

#### 7.2 Architecture Diagrams
**Priority**: Medium
**Acceptance Criteria**:
- [ ] System architecture diagram
- [ ] Data flow diagrams
- [ ] Agent interaction diagrams
- [ ] Deployment architecture diagram
- [ ] Network topology diagram

**Files to Create**:
- `docs/diagrams/system-architecture.mmd`
- `docs/diagrams/data-flow.mmd`
- `docs/diagrams/agent-interactions.mmd`
- `docs/diagrams/deployment.mmd`

**Estimated Effort**: 6 hours

#### 7.3 Onboarding Guide
**Priority**: Medium
**Acceptance Criteria**:
- [ ] Developer setup instructions
- [ ] Local development guide
- [ ] Testing guide
- [ ] Contribution guidelines
- [ ] Code review checklist

**Files to Create**:
- `docs/DEVELOPMENT.md`
- `docs/TESTING.md`
- `CONTRIBUTING.md`

**Estimated Effort**: 4 hours

---

## Success Criteria

- [ ] All Critical priority items complete
- [ ] All High priority items complete (or documented why deferred)
- [ ] Production deployment successful
- [ ] Monitoring dashboards active
- [ ] CI/CD pipeline passing
- [ ] Security audit passed
- [ ] Load testing passed (1000 concurrent users)
- [ ] Documentation complete
- [ ] Runbooks tested
- [ ] Team trained on operations

---

## Timeline

**Total Estimated Effort**: 160 hours (4 weeks with 1 engineer)

**Phase 1: Foundation (Week 1)**
- CI/CD pipeline
- Container optimization
- Basic Kubernetes manifests

**Phase 2: Observability (Week 2)**
- Sentry integration
- Prometheus/Grafana
- Logging aggregation

**Phase 3: Production Hardening (Week 3)**
- Security hardening
- Performance optimization
- Feature merging

**Phase 4: Documentation & Launch (Week 4)**
- Runbooks
- API documentation
- Disaster recovery
- Production deployment

---

## Risks & Mitigations

| Risk | Impact | Mitigation |
|------|--------|------------|
| Database migration failure | High | Test in staging, backup before migration, rollback plan |
| Kubernetes complexity | Medium | Start with simple manifests, add Helm later |
| Monitoring overhead | Low | Start with basic metrics, expand gradually |
| Feature merge conflicts | Medium | Merge incrementally, test after each |
| Cost overrun | Medium | Resource limits, HPA for scaling, monitoring alerts |

---

## Appendix

### Environment Variables Required

```bash
# Application
APP_ENV=production
DEBUG=false
SECRET_KEY=<generate-strong-key>

# Database
DATABASE_URL=postgresql+asyncpg://user:pass@postgres:5432/cephly
DATABASE_POOL_SIZE=20

# Redis
REDIS_URL=redis://redis:6379/0

# Temporal
TEMPORAL_HOST=temporal:7233
TEMPORAL_NAMESPACE=cephly

# AI/LLM
ANTHROPIC_API_KEY=<key>
OPENAI_API_KEY=<key>
GOOGLE_API_KEY=<key>
LLM_BUDGET_PER_MERCHANT=100.0

# Monitoring
SENTRY_DSN=<sentry-dsn>
PROMETHEUS_PORT=9090

# Integrations
SHOPIFY_API_KEY=<key>
SHOPIFY_API_SECRET=<secret>
KLAVIYO_API_KEY=<key>
TWILIO_ACCOUNT_SID=<sid>
TWILIO_AUTH_TOKEN=<token>
```

### Resource Requirements

| Component | CPU Request | CPU Limit | Memory Request | Memory Limit | Replicas |
|-----------|-------------|-----------|----------------|--------------|----------|
| Backend | 500m | 1000m | 512Mi | 1Gi | 3 |
| Frontend | 100m | 250m | 128Mi | 256Mi | 2 |
| PostgreSQL | 500m | 1000m | 1Gi | 2Gi | 1 (+ 1 replica) |
| Redis | 100m | 250m | 256Mi | 512Mi | 1 |
| Temporal | 500m | 1000m | 1Gi | 2Gi | 1 |
| Celery Worker | 250m | 500m | 512Mi | 1Gi | 2 |
| Celery Beat | 100m | 200m | 256Mi | 512Mi | 1 |

---

**PRD Version**: 1.0
**Last Updated**: 2026-02-11
**Author**: AI Engineering Team
