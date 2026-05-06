#!/usr/bin/env python3
"""
Sync Scheduler Service
Manages automated and scheduled sync operations across all CRMs
"""
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, or_, desc
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine
import os

from models.crm_sync import CRMConnection, CRMSyncLog
from integrations.hubspot.sync import HubSpotSyncService, run_scheduled_sync as run_hubspot_sync
from integrations.pipedrive.sync import PipedriveSyncService, run_scheduled_sync as run_pipedrive_sync
from integrations.salesforce.sync import SalesforceSyncService, run_scheduled_sync as run_salesforce_sync


class SyncFrequency(Enum):
    """Sync frequency options."""
    REALTIME = "realtime"  # Webhook-based
    EVERY_5_MIN = "5m"
    EVERY_15_MIN = "15m"
    EVERY_30_MIN = "30m"
    HOURLY = "1h"
    EVERY_6_HOURS = "6h"
    DAILY = "24h"


class SyncScheduler:
    """Scheduler for automated CRM sync operations."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self._running = False
        self._tasks = []

    async def start(self):
        """Start the sync scheduler."""
        self._running = True
        # Start the main scheduler loop
        asyncio.create_task(self._scheduler_loop())
        print("✅ Sync scheduler started")

    async def stop(self):
        """Stop the sync scheduler."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        print("🛑 Sync scheduler stopped")

    async def _scheduler_loop(self):
        """Main scheduler loop - checks for syncs every minute."""
        while self._running:
            try:
                await self._process_scheduled_syncs()
                await asyncio.sleep(60)  # Check every minute
            except Exception as e:
                print(f"❌ Scheduler error: {e}")
                await asyncio.sleep(60)

    async def _process_scheduled_syncs(self):
        """Process all scheduled syncs that are due."""
        # Get all active CRM connections with auto_sync enabled
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.is_active == True,
                    CRMConnection.auto_sync == True
                )
            )
        )
        connections = result.scalars().all()

        for connection in connections:
            if self._is_sync_due(connection):
                # Trigger sync based on CRM type
                if connection.crm_type == "hubspot":
                    await run_hubspot_sync(self.db, connection.organization_id)
                elif connection.crm_type == "pipedrive":
                    await run_pipedrive_sync(self.db, connection.organization_id)
                elif connection.crm_type == "salesforce":
                    await run_salesforce_sync(self.db, connection.organization_id)

    def _is_sync_due(self, connection: CRMConnection) -> bool:
        """Check if a sync is due for this connection."""
        if not connection.last_sync_at:
            return True

        frequency_minutes = connection.sync_frequency_minutes or 15
        minutes_since_sync = (datetime.utcnow() - connection.last_sync_at).total_seconds() / 60

        return minutes_since_sync >= frequency_minutes

    async def schedule_immediate_sync(
        self,
        organization_id: str,
        crm_type: str,
        direction: str = "bidirectional",
        entity_types: List[str] = None
    ) -> Dict[str, Any]:
        """Schedule an immediate one-time sync."""
        entity_types = entity_types or ["leads", "calls"]

        # Get connection
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.organization_id == organization_id,
                    CRMConnection.crm_type == crm_type,
                    CRMConnection.is_active == True
                )
            )
        )
        connection = result.scalar_one_or_none()

        if not connection:
            return {"error": f"No active {crm_type} connection"}

        # Execute sync based on CRM type
        if crm_type == "hubspot":
            service = HubSpotSyncService(self.db, organization_id)
            return await service.perform_full_sync(direction)
        elif crm_type == "pipedrive":
            service = PipedriveSyncService(self.db, organization_id)
            return await service.perform_full_sync(direction)
        elif crm_type == "salesforce":
            service = SalesforceSyncService(self.db, organization_id)
            return await service.perform_full_sync(direction)

        return {"error": f"Unknown CRM type: {crm_type}"}


class SyncQueue:
    """Queue for managing sync operations with priority and retry logic."""

    def __init__(self):
        self._queue = asyncio.PriorityQueue()
        self._in_progress = {}
        self._completed = []
        self._max_history = 1000

    async def add_sync_job(
        self,
        organization_id: str,
        crm_type: str,
        entity_type: str,
        entity_id: str,
        operation: str,
        priority: int = 5,  # 1 = highest, 10 = lowest
        retry_count: int = 0
    ):
        """Add a sync job to the queue."""
        job = {
            "id": f"{organization_id}:{crm_type}:{entity_type}:{entity_id}:{datetime.utcnow().timestamp()}",
            "organization_id": organization_id,
            "crm_type": crm_type,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "operation": operation,
            "priority": priority,
            "retry_count": retry_count,
            "created_at": datetime.utcnow(),
            "status": "queued"
        }

        await self._queue.put((priority, job["id"], job))
        return job["id"]

    async def get_next_job(self) -> Optional[Dict[str, Any]]:
        """Get the next job from the queue."""
        try:
            priority, job_id, job = await asyncio.wait_for(
                self._queue.get(), timeout=1.0
            )
            job["status"] = "in_progress"
            job["started_at"] = datetime.utcnow()
            self._in_progress[job_id] = job
            return job
        except asyncio.TimeoutError:
            return None

    def complete_job(self, job_id: str, success: bool, result: Dict = None):
        """Mark a job as completed."""
        if job_id in self._in_progress:
            job = self._in_progress.pop(job_id)
            job["status"] = "completed" if success else "failed"
            job["completed_at"] = datetime.utcnow()
            job["result"] = result
            self._completed.append(job)

            # Trim history
            if len(self._completed) > self._max_history:
                self._completed = self._completed[-self._max_history:]

    def get_queue_status(self) -> Dict[str, Any]:
        """Get current queue status."""
        return {
            "queued": self._queue.qsize(),
            "in_progress": len(self._in_progress),
            "completed_recently": len(self._completed),
            "current_jobs": list(self._in_progress.values())
        }


# Global sync queue instance
sync_queue = SyncQueue()


class BatchSyncManager:
    """Manager for bulk/batch sync operations."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_sync_summary(
        self,
        organization_id: str,
        crm_type: Optional[str] = None,
        days: int = 7
    ) -> Dict[str, Any]:
        """Get summary of sync operations for an organization."""
        since = datetime.utcnow() - timedelta(days=days)

        query = select(CRMSyncLog).where(
            and_(
                CRMSyncLog.organization_id == organization_id,
                CRMSyncLog.created_at >= since
            )
        )

        if crm_type:
            query = query.where(CRMSyncLog.crm_type == crm_type)

        query = query.order_by(desc(CRMSyncLog.created_at))

        result = await self.db.execute(query)
        logs = result.scalars().all()

        # Calculate statistics
        total = len(logs)
        successful = len([l for l in logs if l.status == "success"])
        failed = len([l for l in logs if l.status == "failed"])
        retrying = len([l for l in logs if l.status == "retrying"])

        by_entity_type = {}
        by_operation = {}
        by_crm = {}

        for log in logs:
            by_entity_type[log.entity_type] = by_entity_type.get(log.entity_type, 0) + 1
            by_operation[log.operation] = by_operation.get(log.operation, 0) + 1
            by_crm[log.crm_type] = by_crm.get(log.crm_type, 0) + 1

        return {
            "period_days": days,
            "total_syncs": total,
            "successful": successful,
            "failed": failed,
            "retrying": retrying,
            "success_rate": round((successful / total * 100), 2) if total > 0 else 0,
            "by_entity_type": by_entity_type,
            "by_operation": by_operation,
            "by_crm": by_crm,
            "recent_errors": [
                {
                    "id": log.id,
                    "entity_type": log.entity_type,
                    "operation": log.operation,
                    "error": log.error_message,
                    "created_at": log.created_at.isoformat() if log.created_at else None
                }
                for log in logs[:10] if log.status == "failed"
            ]
        }

    async def get_entities_pending_sync(
        self,
        organization_id: str,
        crm_type: str,
        entity_type: str = "lead"
    ) -> List[Dict[str, Any]]:
        """Get entities that need to be synced (haven't been synced recently)."""
        from models.lead import Lead
        from models.call import Call

        # Get last sync time for this CRM
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.organization_id == organization_id,
                    CRMConnection.crm_type == crm_type,
                    CRMConnection.is_active == True
                )
            )
        )
        connection = result.scalar_one_or_none()

        if not connection:
            return []

        last_sync = connection.last_sync_at or datetime.utcnow() - timedelta(days=30)

        # Find entities updated since last sync
        if entity_type == "lead":
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == organization_id,
                        Lead.updated_at > last_sync,
                        Lead.deleted_at.is_(None)
                    )
                )
            )
            entities = result.scalars().all()
            return [
                {
                    "id": e.id,
                    "name": e.name,
                    "updated_at": e.updated_at.isoformat() if e.updated_at else None,
                    "crm_id_field": f"{crm_type}_id",
                    "crm_id": getattr(e, f"{crm_type}_id", None)
                }
                for e in entities
            ]

        return []


async def run_sync_scheduler():
    """Entry point to run the sync scheduler as a background task."""
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        scheduler = SyncScheduler(db)
        await scheduler.start()

        # Keep running
        while True:
            await asyncio.sleep(3600)  # Keep alive
