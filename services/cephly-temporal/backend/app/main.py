"""
aBOS PE Engine — FastAPI Application Entry Point.

This is the Cephly-Temporal backbone for the autonomous PE M&A engine.
It orchestrates 60-day acquisition workflows via Temporal, manages deal
state in PostgreSQL, and exposes REST APIs for the Command Center UI.
"""

import sentry_sdk
from sentry_sdk.integrations.fastapi import FastApiIntegration
from sentry_sdk.integrations.starlette import StarletteIntegration

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import time

from prometheus_fastapi_instrumentator import Instrumentator

from app.config import get_settings
from app.database import engine, Base


settings = get_settings()

# [MONITORING] Initialize Sentry for Error Tracking and Performance Monitoring
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT,
        release=settings.SENTRY_RELEASE,
        # Performance monitoring
        traces_sample_rate=1.0 if settings.DEBUG else 0.1,  # 100% in dev, 10% in prod
        integrations=[
            StarletteIntegration(),
            FastApiIntegration(),
        ],
        attach_stacktrace=True,
        send_default_pii=True,
    )
    print(f"Sentry initialized for environment: {settings.SENTRY_ENVIRONMENT}")
else:
    print("SENTRY_DSN not configured - error tracking disabled")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler for startup/shutdown events."""
    # Startup: Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    print("Database tables created")
    
    yield
    
    # Shutdown: Cleanup
    await engine.dispose()
    print("Database connection closed")


app = FastAPI(
    title=settings.APP_NAME,
    description="Autonomous PE M&A Engine — Temporal-Orchestrated Acquisition Pipeline",
    version="2.0.0",
    lifespan=lifespan,
)

# [SECURITY] Rate Limiting - Protect against abuse
# from slowapi import _rate_limit_exceeded_handler
# from slowapi.errors import RateLimitExceeded
from app.limiter import limiter

app.state.limiter = limiter
# app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# CORS Middleware (for Next.js frontend)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
        settings.FRONTEND_URL,  # Use configured frontend URL
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# [SECURITY FIX] Security Headers Middleware
from starlette.middleware.base import BaseHTTPMiddleware
import os

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to all responses."""
    
    async def dispatch(self, request, call_next):
        response = await call_next(request)
        
        # Prevent MIME type sniffing
        response.headers["X-Content-Type-Options"] = "nosniff"
        
        # Prevent clickjacking
        response.headers["X-Frame-Options"] = "DENY"
        
        # Legacy XSS filter
        response.headers["X-XSS-Protection"] = "1; mode=block"
        
        # Referrer policy
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        
        # Force HTTPS in production
        if not settings.DEBUG:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        
        return response

app.add_middleware(SecurityHeadersMiddleware)

# [SECURITY] Local Auth Bypass for E2E Testing (Stub Mode)
class LocalAuthBypassMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Allow bypass only in DEBUG mode and for localhost/127.0.0.1
        is_local = request.client and request.client.host in ["127.0.0.1", "localhost"]
        
        if settings.DEBUG and is_local:
            # We skip the auth middleware by identifying common internal path patterns
            # but usually router dependencies still run. 
            # Better approach: modify the dependencies themselves or the request state.
            request.state.is_local_bypass = True
            
        return await call_next(request)

app.add_middleware(LocalAuthBypassMiddleware)

# [MONITORING] Prometheus Metrics Instrumentation
# Exposes /metrics endpoint for Prometheus scraping
instrumentator = Instrumentator(
    should_group_status_codes=False,
    should_ignore_untemplated=True,
    should_respect_env_var=True,
    should_instrument_requests_inprogress=True,
    excluded_handlers=["/health", "/metrics"],
    env_var_name="ENABLE_METRICS",
    inprogress_name="inprogress",
    inprogress_labels=True,
)
instrumentator.instrument(app).expose(app, include_in_schema=False, tags=["Monitoring"])
print("Prometheus metrics instrumentation enabled (/metrics)")

# ============================================================================
# PE Engine Routers (Active)
# ============================================================================
from app.routers import deals, internal_api, webhooks, health, admin, workflow_admin, retention
app.include_router(deals.router, prefix="/api/deals", tags=["Autonomous Deals"])
app.include_router(internal_api.router)
app.include_router(webhooks.router, prefix="/api/webhooks", tags=["Webhooks"])
app.include_router(health.router, tags=["Health Check"])
app.include_router(admin.router)  # Admin endpoints for tenant provisioning
app.include_router(workflow_admin.router)  # Workflow versioning and migration endpoints
app.include_router(retention.router)  # Retention policy and archival endpoints

# --- Multi-Agent Orchestration Endpoints (Phase 19) ---
from app.agents.financial_agent import FinancialSpecialistAgent
from app.agents.legal_agent import LegalSpecialistAgent

@app.post("/api/vate/execute-financial-audit")
async def execute_financial_audit(brief: dict):
    agent = FinancialSpecialistAgent()
    return await agent.execute_brief(brief)

@app.post("/api/vate/execute-legal-audit")
async def execute_legal_audit(brief: dict):
    agent = LegalSpecialistAgent()
    return await agent.execute_brief(brief)

# Legacy routers removed in P4 cleanup:
# auth, webhooks, inbox, products, merchants, strategy, thoughts,
# campaigns, dna, scan, safety, gateway, skills, digest, seasonal,
# analytics, crm, webhooks_analytics

from fastapi import Depends, HTTPException
from sqlalchemy import text
from app.database import get_db

from app.orchestration import get_temporal_client
import uuid
from fastapi import BackgroundTasks

@app.post("/api/temporal/trigger/{workflow_name}", status_code=202)
async def trigger_temporal_workflow(workflow_name: str, payload: dict = {}):
    client = await get_temporal_client()
    workflow_id = f"{workflow_name}-{uuid.uuid4()}"
    
    # Async Temporal trigger returning 202 Accepted
    handle = await client.start_workflow(
        workflow_name,
        payload,
        id=workflow_id,
        task_queue="default"
    )
    return {"status": "accepted", "workflow_id": handle.id}

@app.get("/api/temporal/status/{workflow_id}")
async def get_temporal_workflow_status(workflow_id: str):
    client = await get_temporal_client()
    try:
        handle = client.get_workflow_handle(workflow_id)
        desc = await handle.describe()
        
        status_str = desc.status.name if hasattr(desc.status, "name") else str(desc.status)
        result = None
        
        if status_str == "COMPLETED":
            result = await handle.result()
            
        return {
            "workflow_id": workflow_id,
            "status": status_str,
            "result": result
        }
    except Exception as e:
        raise HTTPException(status_code=404, detail=f"Workflow not found or error: {str(e)}")


@app.get("/")
async def root():
    """Root endpoint with system info."""
    return {
        "name": settings.APP_NAME,
        "version": "2.0.0",
        "status": "operational",
        "engine": "Autonomous PE M&A",
        "services": {
            "temporal": "active",
            "vate_radar": "active",
            "callum_voice": "standby",
            "nda_generator": "active",
            "financial_audit": "active",
        },
    }
