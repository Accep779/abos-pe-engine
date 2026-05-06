#!/usr/bin/env python3
"""
LiveKit Sales Agent - Production Backend API
FastAPI server with multi-tenancy, JWT authentication, and async PostgreSQL
"""
import asyncio
import os
import sys
from dotenv import load_dotenv

load_dotenv()

import uuid
from datetime import datetime
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, Response

# Import from new structure
from database import init_db, close_db, redis_client
from api import api_router
from api.webhooks import router as webhooks_router

# Import WebSocket server
from websocket_server import start_websocket_server

# Import observability modules
from core.logging import configure_logging, get_logger, get_correlation_id, set_correlation_id, set_tenant_id, set_user_id, clear_context
from core.metrics import (
    MetricsMiddleware, set_app_info, get_metrics_response,
    update_memory_metrics, memory_usage_bytes, registry
)
from services.agent_status_service import AgentHealthChecker

# Configure structured logging
configure_logging()
logger = get_logger(__name__)

# Optional: Sentry integration
try:
    import sentry_sdk
    from sentry_sdk.integrations.fastapi import FastApiIntegration
    from sentry_sdk.integrations.sqlalchemy import SqlalchemyIntegration
    from sentry_sdk.integrations.redis import RedisIntegration

    SENTRY_DSN = os.getenv("SENTRY_DSN")
    ENVIRONMENT = os.getenv("ENV", "production")
    RELEASE = os.getenv("GIT_COMMIT_SHA", "unknown")

    if SENTRY_DSN:
        sentry_sdk.init(
            dsn=SENTRY_DSN,
            environment=ENVIRONMENT,
            release=RELEASE,
            traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")),
            profiles_sample_rate=float(os.getenv("SENTRY_PROFILES_SAMPLE_RATE", "0.1")),
            integrations=[
                FastApiIntegration(),
                SqlalchemyIntegration(),
                RedisIntegration(),
            ],
            before_send=lambda event, hint: event,  # Can filter PII here
            before_breadcrumb=lambda breadcrumb, hint: breadcrumb,  # Can filter breadcrumbs here
        )
        logger.info("Sentry integration initialized")
except ImportError:
    logger.warning("Sentry SDK not installed, error tracking disabled")
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    # Startup
    logger.info("🚀 Starting up...")
    await init_db()
    logger.info("✅ Database initialized")

    # Set app info metrics
    set_app_info(
        version="2.0.0",
        environment=os.getenv("ENV", "production"),
    )

    # Start WebSocket server
    ws_server = None
    try:
        ws_server = await start_websocket_server(
            host=os.getenv("WS_HOST", "0.0.0.0"),
            port=int(os.getenv("WS_PORT", "8765"))
        )
        logger.info("✅ WebSocket server started")
    except Exception as e:
        logger.error("❌ Failed to start WebSocket server", error=str(e))

    # Start Agent Health Checker
    health_checker = AgentHealthChecker(redis_client)
    asyncio.create_task(health_checker.start())
    logger.info("✅ Agent health checker started")

    yield

    # Shutdown
    logger.info("🛑 Shutting down...")

    # Close WebSocket server
    if ws_server:
        ws_server.close()
        await ws_server.wait_closed()
        logger.info("✅ WebSocket server stopped")

    await close_db()
    logger.info("✅ Database connections closed")


# Create FastAPI app
app = FastAPI(
    title="AI Sales Agent API",
    description="Multi-tenant AI Sales Agent with LiveKit voice integration",
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs" if os.getenv("ENV", "production") != "production" else None,
    redoc_url="/redoc" if os.getenv("ENV", "production") != "production" else None,
)

# Agentic RBAC Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from shared_python_models.middleware.agentic_auth import agentic_auth_middleware
app.add_middleware(BaseHTTPMiddleware, dispatch=agentic_auth_middleware)

# Security headers middleware
@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Add security headers to all responses."""
    response = await call_next(request)

    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(self), camera=()"

    # CSP header (Relaxed for development to allow fonts, external APIs and websockets)
    response.headers["Content-Security-Policy"] = "default-src 'self' http://localhost:* ws://localhost:* https://*.perplexity.ai https://fonts.gstatic.com; font-src 'self' https://fonts.gstatic.com https://r2cdn.perplexity.ai; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline';"

    return response


# Request ID middleware with structured logging
@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    """Add request ID for tracing with structured logging."""
    request_id = str(uuid.uuid4())
    request.state.request_id = request_id
    set_correlation_id(request_id)

    # Extract tenant ID from request if available
    tenant_id = getattr(request.state, "tenant_id", None)
    if tenant_id:
        set_tenant_id(str(tenant_id.id) if hasattr(tenant_id, "id") else str(tenant_id))

    # Log request
    logger.info(
        "Request started",
        method=request.method,
        path=request.url.path,
        client_ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )

    start_time = datetime.utcnow()
    try:
        response = await call_next(request)

        # Calculate duration
        duration = (datetime.utcnow() - start_time).total_seconds()

        # Log response
        logger.info(
            "Request completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_seconds=duration,
        )

        response.headers["X-Request-ID"] = request_id
        return response
    except Exception as e:
        # Log error
        logger.error(
            "Request failed",
            method=request.method,
            path=request.url.path,
            error_type=type(e).__name__,
            error_message=str(e),
        )
        raise
    finally:
        clear_context()


# CORS configuration
frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
allowed_origins = [
    frontend_url,
    "http://localhost:3000",
    "https://localhost:3000",
    "http://127.0.0.1:3000",
    "https://127.0.0.1:3000",
    "http://localhost:3001",
    "https://localhost:3001",
    "http://127.0.0.1:3001",
]

# Add Vercel preview deployments
if os.getenv("VERCEL_URL"):
    allowed_origins.append(f"https://{os.getenv('VERCEL_URL')}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

# Trusted host middleware
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=[
        "localhost",
        "127.0.0.1",
        "*.up.railway.app",
        "*.vercel.app",
        "*.fly.dev",
    ]
)

# Add metrics middleware (before other middleware for accurate timing)
app.add_middleware(MetricsMiddleware)


# Include routers
app.include_router(api_router, prefix="/api")
app.include_router(webhooks_router, prefix="/webhooks")


# Health check endpoint
@app.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint."""
    health_status = {
        "status": "healthy",
        "version": "2.0.0",
        "timestamp": datetime.utcnow().isoformat(),
        "checks": {}
    }

    # Check Redis
    try:
        await redis_client.ping()
        health_status["checks"]["redis"] = {"status": "healthy"}
    except Exception as e:
        health_status["checks"]["redis"] = {"status": "unhealthy", "error": str(e)}
        health_status["status"] = "degraded"
        logger.warning("Redis health check failed", error=str(e))

    # Check memory usage
    try:
        update_memory_metrics()
        health_status["checks"]["memory"] = {"status": "healthy"}
    except Exception as e:
        health_status["checks"]["memory"] = {"status": "unknown", "error": str(e)}

    # Log health status
    if health_status["status"] == "healthy":
        logger.info("Health check passed")
    else:
        logger.warning("Health check degraded", checks=health_status["checks"])

    return health_status


# Prometheus metrics endpoint
@app.get("/metrics", tags=["Monitoring"])
async def metrics_endpoint():
    """Prometheus metrics endpoint."""
    data, content_type = get_metrics_response()
    return Response(content=data, media_type=content_type)


# Root endpoint
@app.get("/", tags=["Root"])
async def root():
    """Root endpoint."""
    return {
        "name": "AI Sales Agent API",
        "version": "2.0.0",
        "docs": "/docs" if os.getenv("ENV") != "production" else None,
        "health": "/health",
    }


# Error handlers
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    """Global exception handler with structured logging."""
    import traceback

    error_id = get_correlation_id()

    # Log with structured logging
    logger.error(
        "Unhandled exception",
        error_id=error_id,
        error_type=type(exc).__name__,
        error_message=str(exc),
        path=request.url.path,
        method=request.method,
        traceback=traceback.format_exc(),
    )

    # Track in metrics
    from core.metrics import api_errors_total
    api_errors_total.labels(
        endpoint=request.url.path,
        error_type=type(exc).__name__,
        tenant_id=str(getattr(request.state, "tenant_id", "unknown")),
    ).inc()

    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error",
            "error_id": error_id,
            "request_id": getattr(request.state, "request_id", "unknown")
        }
    )


# Legacy API compatibility layer (for migration)
@app.get("/api/stats", tags=["Legacy"])
async def legacy_stats():
    """Legacy stats endpoint - redirects to new endpoint."""
    from fastapi import HTTPException
    raise HTTPException(
        status_code=410,
        detail="This endpoint is deprecated. Use /api/organizations/me/stats instead"
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=port,
        reload=os.getenv("ENV", "production") == "development",
        workers=1 if os.getenv("ENV") == "development" else 4,
    )
