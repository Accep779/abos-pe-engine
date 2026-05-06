from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import AsyncSession
from config import settings
from api.routers import deals, pitch, onboarding, analytics, preferences, companies, billing, cim, speed, enrichment, audit, health, stream, review_queue, radar
from middleware.compliance import setup_compliance_middleware
from services.observability import setup_observability
from services.socket_manager import socket_manager
import socketio
from starlette.middleware.base import BaseHTTPMiddleware
from shared_python_models.middleware.agentic_auth import agentic_auth_middleware

from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import logging

logger = logging.getLogger(__name__)

# 1. Create FastAPI App
fastapi_app = FastAPI(
    title=settings.PROJECT_NAME
)

# Rate Limiter Setup (Attach to FastAPI app)
limiter = Limiter(key_func=get_remote_address)
fastapi_app.state.limiter = limiter
fastapi_app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

setup_observability(fastapi_app)
setup_compliance_middleware(fastapi_app)

# Enable Agentic RBAC
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

async def local_auth_bypass(request: Request, call_next):
    path = request.url.path
    # Allow health, docs, and radar without JWT
    
    if path in ["", "/", "/health", "/docs", "/openapi.json"] or path.endswith("/radar"):
        return await call_next(request)
    return await agentic_auth_middleware(request, call_next)

fastapi_app.add_middleware(BaseHTTPMiddleware, dispatch=local_auth_bypass)

@fastapi_app.get("/health")
async def health_check():
    return {"status": "healthy", "project": settings.PROJECT_NAME}

@fastapi_app.get("/")
async def root():
    return {
        "name": settings.PROJECT_NAME,
        "status": "operational",
        "endpoints": ["/health", "/docs", "/api/v1/intent"]
    }

@fastapi_app.post("/api/autopilot/trigger", status_code=202)
async def trigger_autopilot_endpoint(background_tasks: BackgroundTasks):
    from tasks.autopilot import check_autopilot_deals
    background_tasks.add_task(check_autopilot_deals)
    return {"status": "accepted", "message": "Autopilot triggered asynchronously"}

# Routers
fastapi_app.include_router(deals.router, prefix="/api")
fastapi_app.include_router(pitch.router, prefix="/api")
fastapi_app.include_router(onboarding.router, prefix="/api")
fastapi_app.include_router(analytics.router, prefix="/api")
fastapi_app.include_router(preferences.router, prefix="/api")
fastapi_app.include_router(companies.router, prefix="/api")
fastapi_app.include_router(billing.router, prefix="/api")
fastapi_app.include_router(cim.router, prefix="/api")
fastapi_app.include_router(speed.router, prefix="/api")
fastapi_app.include_router(enrichment.router, prefix="/api")
fastapi_app.include_router(audit.router, prefix="/api")
fastapi_app.include_router(health.router, prefix="/api")
fastapi_app.include_router(stream.router, prefix="/api")
fastapi_app.include_router(review_queue.router, prefix="/api")
fastapi_app.include_router(radar.router, prefix="/api")

# 2. Wrap with Socket.IO (This becomes the ASGI entrypoint)
app = socketio.ASGIApp(
    socket_manager.sio,
    other_asgi_app=fastapi_app,
    socketio_path='socket.io'
)
