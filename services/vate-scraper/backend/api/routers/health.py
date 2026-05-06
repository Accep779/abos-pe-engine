"""
Health Router - Detailed system health monitoring
Production Readiness: Observability & Monitoring

Provides:
- /health/live - Liveness probe (is the app running?)
- /health/ready - Readiness probe (can we handle traffic?)
- /health/detailed - Deep health check with all dependencies
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import redis.asyncio as redis
from config import settings
from database import get_db, async_session_maker
from gateways.llm_manager import LLMManager
from typing import Dict, Any
from datetime import datetime
import time

router = APIRouter(prefix="/health", tags=["System Health"])
llm_manager = LLMManager()

# Track app start time for uptime metrics
APP_START_TIME = time.time()


async def check_database(db: AsyncSession = None) -> Dict[str, Any]:
    """Check database connectivity and latency."""
    start = time.time()
    try:
        if db:
            await db.execute(text("SELECT 1"))
        else:
            async with async_session_maker() as session:
                await session.execute(text("SELECT 1"))

        latency = (time.time() - start) * 1000
        return {"status": "healthy", "latency_ms": round(latency, 2)}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


async def check_redis() -> Dict[str, Any]:
    """Check Redis connectivity."""
    start = time.time()
    try:
        r = redis.from_url(settings.REDIS_URL)
        await r.ping()
        await r.close()
        latency = (time.time() - start) * 1000
        return {"status": "healthy", "latency_ms": round(latency, 2)}
    except Exception as e:
        return {"status": "unhealthy", "error": str(e)}


async def check_thought_logger() -> Dict[str, Any]:
    """Check thought logger queue status and circuit breaker state."""
    try:
        from services.thought_logger import get_thought_logger_health
        health = await get_thought_logger_health()
        return health.get("thought_logger", {"status": "unknown"})
    except Exception as e:
        return {
            "status": "unhealthy",
            "error": str(e),
        }


async def check_database_connectivity() -> Dict[str, Any]:
    """
    Dedicated database connectivity check for thought logger.
    Returns detailed connection status.
    """
    try:
        from services.thought_logger import check_database_connectivity
        return await check_database_connectivity()
    except Exception as e:
        return {
            "database": {
                "status": "unhealthy",
                "error": str(e),
            }
        }


@router.get("/live")
async def liveness_probe():
    """
    Kubernetes liveness probe.

    Returns 200 if the application is running (even if dependencies are down).
    Used by Kubernetes to determine if the container should be restarted.
    """
    return {
        "status": "alive",
        "timestamp": datetime.utcnow().isoformat(),
    }


@router.get("/ready")
async def readiness_probe(db: AsyncSession = Depends(get_db)):
    """
    Kubernetes readiness probe.

    Returns 200 only if critical dependencies are healthy.
    Used by Kubernetes to determine if the pod should receive traffic.
    """
    db_health = await check_database(db)
    redis_health = await check_redis()

    # Database is critical - must be healthy
    if db_health["status"] != "healthy":
        return {"status": "not_ready", "checks": {"database": False}}, 503

    return {
        "status": "ready",
        "checks": {
            "database": True,
            "redis": redis_health["status"] == "healthy",
        }
    }


@router.get("/detailed")
async def get_detailed_health(db: AsyncSession = Depends(get_db)):
    """
    Detailed health check for load balancers and monitoring.
    Checks all critical system dependencies.
    """
    db_health = await check_database(db)
    redis_health = await check_redis()
    llm_health = await llm_manager.check_health()
    thought_logger_health = await check_thought_logger()
    db_connectivity = await check_database_connectivity()

    # Overall status is healthy only if DB and Redis are healthy
    is_healthy = (
        db_health["status"] == "healthy"
        and redis_health["status"] == "healthy"
    )

    from services.encryption import encryption_service
    encryption_status = "enabled" if encryption_service.is_enabled else "disabled"

    # Calculate uptime
    uptime_seconds = time.time() - APP_START_TIME

    return {
        "status": "healthy" if is_healthy else "degraded",
        "timestamp": datetime.utcnow().isoformat(),
        "uptime_seconds": round(uptime_seconds, 2),
        "dependencies": {
            "database": db_health,
            "redis": redis_health,
            "llm_gateway": llm_health,
            "thought_logger": thought_logger_health,
            "encryption": {"status": encryption_status}
        },
        "metrics": {
            "uptime_seconds": round(uptime_seconds, 2),
            "thought_logger_queue_size": thought_logger_health.get("queue_size", 0),
            "thought_logger_circuit_breaker": thought_logger_health.get("circuit_breaker_state", "unknown"),
        }
    }
