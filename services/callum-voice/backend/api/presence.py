#!/usr/bin/env python3
"""
Presence API - Agent Heartbeats and Status Updates
"""
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis
from typing import Optional, Dict, Any

from dependencies.db import get_db, get_redis
from dependencies.tenant import require_tenant
from models.organization import Organization
from services.agent_status_service import get_agent_status_service, AgentStatus

router = APIRouter(prefix="/presence", tags=["Presence"])

class HeartbeatRequest(BaseModel):
    agent_id: str
    status: Optional[str] = None
    current_call_id: Optional[str] = None
    metrics: Optional[Dict[str, Any]] = None

@router.post("/heartbeat")
async def agent_heartbeat(
    request: HeartbeatRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis)
):
    """
    Receive heartbeat from an agent and update its status in Redis.
    """
    service = await get_agent_status_service(db, redis_client)
    
    # Map string status to Enum
    agent_status = None
    if request.status:
        try:
            agent_status = AgentStatus(request.status.lower())
        except ValueError:
            pass

    result = await service.heartbeat(
        agent_id=request.agent_id,
        organization_id=organization.id,
        status=agent_status,
        current_call_id=request.current_call_id,
        metrics=request.metrics
    )
    
    return result

@router.get("/me")
async def get_my_status(
    agent_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis)
):
    """
    Get the current status of the calling agent.
    """
    service = await get_agent_status_service(db, redis_client)
    status_data = await service.get_agent_status(agent_id, organization.id)
    return status_data
