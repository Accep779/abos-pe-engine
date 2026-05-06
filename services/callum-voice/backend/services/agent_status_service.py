#!/usr/bin/env python3
"""
Agent Status Service with Real-Time Monitoring

Tracks AI agent worker status and broadcasts updates via WebSocket.
Monitors:
- Agent online/offline/busy status
- Current call handling
- Performance metrics
- Health checks
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from enum import Enum

import redis.asyncio as redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_

from models.call import Call
from models.lead import Lead
from websocket_server import broadcast_agent_status

logger = logging.getLogger(__name__)


class AgentStatus(str, Enum):
    """Agent worker status states."""
    ONLINE = "online"
    OFFLINE = "offline"
    BUSY = "busy"
    IDLE = "idle"
    ERROR = "error"


class AgentStatusService:
    """Service for tracking agent worker status in real-time."""

    def __init__(self, db: AsyncSession, redis_client: redis.Redis):
        self.db = db
        self.redis = redis_client
        self._heartbeat_interval = 30  # seconds
        self._status_timeout = 120  # seconds before marking offline

    async def register_agent(
        self,
        agent_id: str,
        organization_id: str,
        version: str = "1.0.0",
        capabilities: List[str] = None,
        metadata: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """
        Register a new agent worker.

        Args:
            agent_id: Unique agent identifier
            organization_id: Organization the agent belongs to
            version: Agent software version
            capabilities: List of agent capabilities (e.g., ["voice", "qualification"])
            metadata: Additional agent metadata

        Returns:
            Registration result with agent info
        """
        now = datetime.utcnow()

        agent_data = {
            "agent_id": agent_id,
            "organization_id": organization_id,
            "status": AgentStatus.IDLE,
            "version": version,
            "capabilities": capabilities or ["voice", "qualification"],
            "metadata": metadata or {},
            "registered_at": now.isoformat(),
            "last_heartbeat": now.isoformat(),
            "current_call_id": None,
            "current_lead_id": None,
            "calls_handled_today": 0,
            "total_calls_handled": 0,
            "total_duration_seconds": 0,
            "avg_call_duration_seconds": 0,
        }

        # Store in Redis
        await self.redis.hset(
            f"agent:{organization_id}:{agent_id}",
            mapping={k: str(v) if not isinstance(v, (str, int, float, bool)) else v
                     for k, v in agent_data.items()}
        )
        await self.redis.expire(f"agent:{organization_id}:{agent_id}", 86400)

        # Add to organization's agent set
        await self.redis.sadd(f"agents:{organization_id}", agent_id)

        # Broadcast registration
        await broadcast_agent_status(
            organization_id,
            agent_id,
            AgentStatus.IDLE,
            details={
                "version": version,
                "capabilities": capabilities,
                "event": "registered"
            }
        )

        logger.info(
            f"Agent registered",
            extra={
                "agent_id": agent_id,
                "organization_id": organization_id,
                "version": version,
            }
        )

        return {
            "success": True,
            "agent_id": agent_id,
            "status": AgentStatus.IDLE,
            "registered_at": now.isoformat(),
        }

    async def heartbeat(
        self,
        agent_id: str,
        organization_id: str,
        status: Optional[AgentStatus] = None,
        current_call_id: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Update agent heartbeat status.

        Args:
            agent_id: Agent identifier
            organization_id: Organization ID
            status: Current agent status (optional)
            current_call_id: ID of call being handled (if any)
            metrics: Optional performance metrics

        Returns:
            Heartbeat acknowledgment
        """
        now = datetime.utcnow()
        key = f"agent:{organization_id}:{agent_id}"

        # Check if agent exists
        exists = await self.redis.exists(key)
        if not exists:
            # Auto-register if not exists
            return await self.register_agent(agent_id, organization_id)

        # Update heartbeat
        await self.redis.hset(key, "last_heartbeat", now.isoformat())

        if status:
            await self.redis.hset(key, "status", status)

        if current_call_id:
            await self.redis.hset(key, "current_call_id", current_call_id)
            # Also update call with agent assignment
            await self.redis.hset(f"call:{current_call_id}", "agent_id", agent_id)

        if metrics:
            # Update metrics
            for metric_name, value in metrics.items():
                await self.redis.hset(key, f"metric_{metric_name}", str(value))

        # Refresh expiry
        await self.redis.expire(key, 86400)

        # Get updated status
        agent_data = await self.redis.hgetall(key)

        return {
            "success": True,
            "agent_id": agent_id,
            "status": agent_data.get("status", AgentStatus.IDLE),
            "timestamp": now.isoformat(),
        }

    async def update_status(
        self,
        agent_id: str,
        organization_id: str,
        status: AgentStatus,
        details: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """
        Update agent status and broadcast to dashboard.

        Args:
            agent_id: Agent identifier
            organization_id: Organization ID
            status: New status
            details: Additional status details

        Returns:
            Update result
        """
        key = f"agent:{organization_id}:{agent_id}"
        now = datetime.utcnow()

        # Update status in Redis
        await self.redis.hset(key, "status", status)
        await self.redis.hset(key, "last_status_change", now.isoformat())

        # Update details if provided
        if details:
            if "current_call_id" in details:
                await self.redis.hset(key, "current_call_id", details["current_call_id"])
            if "current_lead_id" in details:
                await self.redis.hset(key, "current_lead_id", details["current_lead_id"])

        # Broadcast status change
        await broadcast_agent_status(
            organization_id,
            agent_id,
            status,
            details=details
        )

        logger.debug(
            f"Agent status updated",
            extra={
                "agent_id": agent_id,
                "organization_id": organization_id,
                "status": status,
            }
        )

        return {
            "success": True,
            "agent_id": agent_id,
            "status": status,
            "timestamp": now.isoformat(),
        }

    async def start_call(
        self,
        agent_id: str,
        organization_id: str,
        call_id: str,
        lead_id: str
    ) -> Dict[str, Any]:
        """
        Mark agent as starting a call.

        Args:
            agent_id: Agent identifier
            organization_id: Organization ID
            call_id: Call being started
            lead_id: Lead being called

        Returns:
            Update result
        """
        key = f"agent:{organization_id}:{agent_id}"
        now = datetime.utcnow()

        # Update agent status
        await self.redis.hset(key, mapping={
            "status": AgentStatus.BUSY,
            "current_call_id": call_id,
            "current_lead_id": lead_id,
            "call_started_at": now.isoformat(),
        })

        # Increment calls handled counter
        calls_today = await self.redis.hincrby(key, "calls_handled_today", 1)
        total_calls = await self.redis.hincrby(key, "total_calls_handled", 1)

        # Broadcast busy status
        await broadcast_agent_status(
            organization_id,
            agent_id,
            AgentStatus.BUSY,
            details={
                "current_call_id": call_id,
                "current_lead_id": lead_id,
                "call_started_at": now.isoformat(),
                "calls_handled_today": calls_today,
            }
        )

        return {
            "success": True,
            "agent_id": agent_id,
            "status": AgentStatus.BUSY,
            "call_id": call_id,
        }

    async def end_call(
        self,
        agent_id: str,
        organization_id: str,
        call_id: str,
        duration_seconds: int = 0,
        outcome: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Mark agent as ending a call.

        Args:
            agent_id: Agent identifier
            organization_id: Organization ID
            call_id: Call being ended
            duration_seconds: Call duration
            outcome: Call outcome

        Returns:
            Update result
        """
        key = f"agent:{organization_id}:{agent_id}"

        # Get current stats
        agent_data = await self.redis.hgetall(key)
        total_duration = int(agent_data.get("total_duration_seconds", 0)) + duration_seconds
        total_calls = int(agent_data.get("total_calls_handled", 0))

        # Calculate average duration
        avg_duration = total_duration // max(total_calls, 1)

        # Update agent status
        await self.redis.hset(key, mapping={
            "status": AgentStatus.IDLE,
            "current_call_id": "",
            "current_lead_id": "",
            "call_ended_at": datetime.utcnow().isoformat(),
            "total_duration_seconds": total_duration,
            "avg_call_duration_seconds": avg_duration,
            "last_call_outcome": outcome or "unknown",
        })

        # Broadcast idle status
        await broadcast_agent_status(
            organization_id,
            agent_id,
            AgentStatus.IDLE,
            details={
                "previous_call_id": call_id,
                "previous_call_duration": duration_seconds,
                "previous_call_outcome": outcome,
                "avg_call_duration_seconds": avg_duration,
            }
        )

        return {
            "success": True,
            "agent_id": agent_id,
            "status": AgentStatus.IDLE,
            "total_duration_seconds": total_duration,
            "avg_call_duration_seconds": avg_duration,
        }

    async def get_agent_status(
        self,
        agent_id: str,
        organization_id: str
    ) -> Optional[Dict[str, Any]]:
        """Get current status of a specific agent."""
        key = f"agent:{organization_id}:{agent_id}"
        data = await self.redis.hgetall(key)

        if not data:
            return None

        # Check if agent is stale
        last_heartbeat = data.get("last_heartbeat")
        if last_heartbeat:
            try:
                last = datetime.fromisoformat(last_heartbeat)
                if (datetime.utcnow() - last).total_seconds() > self._status_timeout:
                    data["status"] = AgentStatus.OFFLINE
                    data["stale"] = True
            except:
                pass

        return {
            "agent_id": agent_id,
            "organization_id": organization_id,
            "status": data.get("status", AgentStatus.OFFLINE),
            "version": data.get("version", "unknown"),
            "capabilities": data.get("capabilities", []),
            "current_call_id": data.get("current_call_id") or None,
            "current_lead_id": data.get("current_lead_id") or None,
            "calls_handled_today": int(data.get("calls_handled_today", 0)),
            "total_calls_handled": int(data.get("total_calls_handled", 0)),
            "total_duration_seconds": int(data.get("total_duration_seconds", 0)),
            "avg_call_duration_seconds": int(data.get("avg_call_duration_seconds", 0)),
            "last_heartbeat": data.get("last_heartbeat"),
            "registered_at": data.get("registered_at"),
            "stale": data.get("stale", False),
        }

    async def get_all_agents(
        self,
        organization_id: str,
        include_offline: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Get status of all agents for an organization.

        Args:
            organization_id: Organization ID
            include_offline: Whether to include offline agents

        Returns:
            List of agent status dictionaries
        """
        agent_ids = await self.redis.smembers(f"agents:{organization_id}")

        agents = []
        for agent_id in agent_ids:
            status = await self.get_agent_status(agent_id, organization_id)
            if status:
                if not include_offline and status["status"] == AgentStatus.OFFLINE:
                    continue
                agents.append(status)

        return agents

    async def get_organization_summary(
        self,
        organization_id: str
    ) -> Dict[str, Any]:
        """
        Get summary of all agent activity for an organization.

        Returns:
            Organization agent summary
        """
        agents = await self.get_all_agents(organization_id, include_offline=True)

        status_counts = {}
        total_calls_today = 0
        total_calls_all_time = 0
        total_duration = 0
        busy_agents = []

        for agent in agents:
            status = agent["status"]
            status_counts[status] = status_counts.get(status, 0) + 1

            total_calls_today += agent["calls_handled_today"]
            total_calls_all_time += agent["total_calls_handled"]
            total_duration += agent["total_duration_seconds"]

            if status == AgentStatus.BUSY:
                busy_agents.append({
                    "agent_id": agent["agent_id"],
                    "current_call_id": agent["current_call_id"],
                    "current_lead_id": agent["current_lead_id"],
                })

        return {
            "organization_id": organization_id,
            "total_agents": len(agents),
            "by_status": status_counts,
            "calls_handled_today": total_calls_today,
            "total_calls_handled": total_calls_all_time,
            "total_duration_seconds": total_duration,
            "avg_duration_seconds": total_duration // max(total_calls_all_time, 1),
            "busy_agents": busy_agents,
            "available_agents": status_counts.get(AgentStatus.IDLE, 0) + status_counts.get(AgentStatus.ONLINE, 0),
        }

    async def unregister_agent(
        self,
        agent_id: str,
        organization_id: str
    ) -> Dict[str, Any]:
        """
        Unregister an agent worker.

        Args:
            agent_id: Agent identifier
            organization_id: Organization ID

        Returns:
            Unregistration result
        """
        key = f"agent:{organization_id}:{agent_id}"

        # Get final stats before removal
        final_data = await self.redis.hgetall(key)

        # Remove from Redis
        await self.redis.delete(key)
        await self.redis.srem(f"agents:{organization_id}", agent_id)

        # Broadcast offline status
        await broadcast_agent_status(
            organization_id,
            agent_id,
            AgentStatus.OFFLINE,
            details={
                "event": "unregistered",
                "final_calls_handled": final_data.get("total_calls_handled", 0),
            }
        )

        logger.info(
            f"Agent unregistered",
            extra={
                "agent_id": agent_id,
                "organization_id": organization_id,
            }
        )

        return {
            "success": True,
            "agent_id": agent_id,
            "status": AgentStatus.OFFLINE,
        }

    async def reset_daily_counters(self, organization_id: Optional[str] = None):
        """
        Reset daily call counters for agents.
        Called at midnight to reset daily stats.

        Args:
            organization_id: Optional organization to reset (reset all if None)
        """
        if organization_id:
            agent_ids = await self.redis.smembers(f"agents:{organization_id}")
            for agent_id in agent_ids:
                await self.redis.hset(
                    f"agent:{organization_id}:{agent_id}",
                    "calls_handled_today", 0
                )
        else:
            # Reset all agents across all organizations
            org_keys = await self.redis.keys("agents:*")
            for org_key in org_keys:
                org_id = org_key.decode().split(":")[1]
                await self.reset_daily_counters(org_id)


class AgentHealthChecker:
    """Background task to check agent health and mark stale agents offline."""

    def __init__(self, redis_client: redis.Redis, timeout_seconds: int = 120):
        self.redis = redis_client
        self.timeout = timeout_seconds
        self._running = False

    async def start(self):
        """Start the health checker background task."""
        self._running = True
        while self._running:
            try:
                await self._check_all_agents()
                await asyncio.sleep(30)  # Check every 30 seconds
            except Exception as e:
                logger.error(f"Error in agent health checker: {e}")
                await asyncio.sleep(5)

    async def stop(self):
        """Stop the health checker."""
        self._running = False

    async def _check_all_agents(self):
        """Check all agents and mark stale ones offline."""
        now = datetime.utcnow()

        # Get all agent keys
        agent_keys = await self.redis.keys("agent:*:*")

        for key in agent_keys:
            try:
                data = await self.redis.hgetall(key)
                last_heartbeat = data.get("last_heartbeat")

                if last_heartbeat:
                    last = datetime.fromisoformat(last_heartbeat)
                    if (now - last).total_seconds() > self.timeout:
                        # Mark as offline
                        await self.redis.hset(key, "status", AgentStatus.OFFLINE)

                        # Extract org and agent IDs from key
                        parts = key.decode().split(":")
                        if len(parts) >= 3:
                            org_id = parts[1]
                            agent_id = parts[2]

                            # Broadcast offline status
                            await broadcast_agent_status(
                                org_id,
                                agent_id,
                                AgentStatus.OFFLINE,
                                details={"reason": "heartbeat_timeout"}
                            )
            except Exception as e:
                logger.error(f"Error checking agent health for {key}: {e}")


# Singleton instance
agent_status_service: Optional[AgentStatusService] = None


async def get_agent_status_service(db: AsyncSession, redis_client: redis.Redis) -> AgentStatusService:
    """Get or create the agent status service singleton."""
    global agent_status_service
    if agent_status_service is None:
        agent_status_service = AgentStatusService(db, redis_client)
    return agent_status_service
