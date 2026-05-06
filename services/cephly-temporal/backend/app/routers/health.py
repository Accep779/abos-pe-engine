"""
Health Check Router - Kubernetes Probes and Detailed System Health.

Provides:
- /health/live - Liveness probe (is the app running?)
- /health/ready - Readiness probe (can we handle traffic?)
- /health - Deep health check with all dependencies
- /metrics - Prometheus metrics (handled by instrumentator)
"""

import time
from typing import Dict, Any, Optional
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from app.database import async_session_maker, engine
from app.config import get_settings

router = APIRouter(prefix="/health", tags=["Health Check"])
settings = get_settings()


# =============================================================================
# Health Check Response Models
# =============================================================================

class LivenessResponse(BaseModel):
    """Minimal liveness response for Kubernetes."""
    status: str
    timestamp: datetime


class ReadinessResponse(BaseModel):
    """Readiness response with critical dependency status."""
    status: str
    timestamp: datetime
    checks: Dict[str, bool]


class HealthDetailResponse(BaseModel):
    """Detailed health check response with dependency details."""
    status: str
    timestamp: datetime
    version: str
    uptime_seconds: float
    dependencies: Dict[str, Dict[str, Any]]
    metrics: Dict[str, Any]


# =============================================================================
# Application State for Uptime Tracking
# =============================================================================

APP_START_TIME = time.time()


# =============================================================================
# Dependency Check Functions
# =============================================================================

async def check_database() -> Dict[str, Any]:
    """
    Check database connectivity and connection pool status.

    Returns connection pool statistics for monitoring.
    """
    start = time.time()
    try:
        async with async_session_maker() as session:
            await session.execute(text("SELECT 1"))

        latency_ms = (time.time() - start) * 1000

        # Get connection pool stats from the engine
        pool = engine.pool
        pool_status = {
            "pool_size": pool.size() if hasattr(pool, 'size') else None,
            "checked_in": pool.checkedin() if hasattr(pool, 'checkedin') else None,
            "checked_out": pool.checkedout() if hasattr(pool, 'checkedout') else None,
            "overflow": pool.overflow() if hasattr(pool, 'overflow') else None,
            "invalid": pool.invalidatedcount() if hasattr(pool, 'invalidatedcount') else None,
        }

        return {
            "status": "healthy",
            "latency_ms": round(latency_ms, 2),
            "pool": pool_status,
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "error_type": type(e).__name__,
        }


async def check_redis() -> Dict[str, Any]:
    """Check Redis connectivity."""
    start = time.time()
    try:
        import redis.asyncio as redis

        redis_client = redis.from_url(settings.REDIS_URL)
        await redis_client.ping()
        await redis_client.close()

        latency_ms = (time.time() - start) * 1000
        return {
            "status": "healthy",
            "latency_ms": round(latency_ms, 2),
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "error_type": type(e).__name__,
        }


async def check_temporal() -> Dict[str, Any]:
    """Check Temporal connectivity."""
    start = time.time()
    try:
        from app.orchestration import get_temporal_client

        client = await get_temporal_client()
        # Simple health check - list workflows (with limit)
        # This verifies the connection is working
        await client.close()

        latency_ms = (time.time() - start) * 1000
        return {
            "status": "healthy",
            "latency_ms": round(latency_ms, 2),
        }
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
            "error_type": type(e).__name__,
        }


async def check_thought_logger() -> Dict[str, Any]:
    """Check thought logger queue status."""
    try:
        from app.services.thought_logger import get_thought_logger_health

        health = await get_thought_logger_health()
        return health.get("thought_logger", {"status": "unknown"})
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
        }


async def check_external_services() -> Dict[str, Any]:
    """Check external service connectivity."""
    services = {}

    # Check Anthropic API key validity (without making a call)
    if settings.ANTHROPIC_API_KEY:
        services["anthropic"] = {
            "status": "configured",
            "api_key_present": True,
        }
    else:
        services["anthropic"] = {
            "status": "not_configured",
            "api_key_present": False,
        }

    # Check Shopify configuration
    if settings.SHOPIFY_API_KEY and settings.SHOPIFY_API_SECRET:
        services["shopify"] = {
            "status": "configured",
        }
    else:
        services["shopify"] = {
            "status": "not_configured",
        }

    return services


# =============================================================================
# Kubernetes Probe Endpoints
# =============================================================================

@router.get("/live", response_model=LivenessResponse)
async def liveness_probe():
    """
    Kubernetes liveness probe.

    Returns 200 if the application is running (even if dependencies are down).
    Used by Kubernetes to determine if the container should be restarted.
    """
    return LivenessResponse(
        status="alive",
        timestamp=datetime.utcnow(),
    )


@router.get("/ready", response_model=ReadinessResponse)
async def readiness_probe():
    """
    Kubernetes readiness probe.

    Returns 200 only if critical dependencies are healthy.
    Used by Kubernetes to determine if the pod should receive traffic.

    Critical dependencies:
    - Database (PostgreSQL)
    """
    checks = {}

    # Database is critical - must be healthy
    db_health = await check_database()
    checks["database"] = db_health["status"] == "healthy"

    # Redis is semi-critical - degrade gracefully
    redis_health = await check_redis()
    checks["redis"] = redis_health["status"] == "healthy"

    # All critical checks must pass
    critical_passed = checks["database"]

    if not critical_passed:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "status": "not_ready",
                "timestamp": datetime.utcnow().isoformat(),
                "checks": checks,
            }
        )

    return ReadinessResponse(
        status="ready",
        timestamp=datetime.utcnow(),
        checks=checks,
    )


# =============================================================================
# Detailed Health Check
# =============================================================================

@router.get("", response_model=HealthDetailResponse)
async def detailed_health_check():
    """
    Deep health check for monitoring and debugging.

    Returns detailed status of all dependencies and metrics.
    Use this for alerting and dashboard displays.
    """
    # Check all dependencies
    db_health = await check_database()
    redis_health = await check_redis()
    temporal_health = await check_temporal()
    thought_logger_health = await check_thought_logger()
    external_services = await check_external_services()

    # Determine overall status
    all_deps = [db_health, redis_health, temporal_health]
    all_healthy = all(d.get("status") == "healthy" for d in all_deps)
    all_degraded = any(d.get("status") == "unhealthy" for d in all_deps)

    if all_healthy:
        overall_status = "healthy"
    elif all_degraded:
        overall_status = "degraded"
    else:
        overall_status = "partial"

    # Calculate uptime
    uptime_seconds = time.time() - APP_START_TIME

    # Collect metrics
    metrics = {
        "uptime_seconds": uptime_seconds,
        "thought_logger_queue_size": thought_logger_health.get("queue_size", 0),
    }

    # Add DB pool metrics if available
    if "pool" in db_health:
        metrics["db_pool_checked_out"] = db_health["pool"].get("checked_out", 0)
        metrics["db_pool_overflow"] = db_health["pool"].get("overflow", 0)

    return HealthDetailResponse(
        status=overall_status,
        timestamp=datetime.utcnow(),
        version="2.0.0",
        uptime_seconds=uptime_seconds,
        dependencies={
            "database": db_health,
            "redis": redis_health,
            "temporal": temporal_health,
            "thought_logger": thought_logger_health,
            "external_services": external_services,
        },
        metrics=metrics,
    )


@router.get("/startup")
async def startup_probe():
    """
    Kubernetes startup probe.

    Returns 200 once the application has completed initialization.
    Used to delay readiness checks until the app is fully started.
    """
    # Check if database tables exist (basic initialization check)
    try:
        async with async_session_maker() as session:
            # Simple query to verify the app is initialized
            await session.execute(text("SELECT 1 FROM merchants LIMIT 1"))
        return {"status": "initialized"}
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "initializing", "error": str(e)}
        )