#!/usr/bin/env python3
"""
Retry Handler Service
Manages retry logic with exponential backoff for failed sync operations
"""
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from enum import Enum
import random
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, desc, update

from models.crm_sync import CRMSyncLog, CRMConnection


class RetryPolicy(Enum):
    """Retry policies for failed operations."""
    FIXED = "fixed"  # Fixed interval between retries
    LINEAR = "linear"  # Linear backoff
    EXPONENTIAL = "exponential"  # Exponential backoff


class RetryableError(Exception):
    """Exception that indicates an operation should be retried."""
    pass


class NonRetryableError(Exception):
    """Exception that indicates an operation should not be retried."""
    pass


class RetryHandler:
    """Handles retry logic for failed sync operations."""

    def __init__(
        self,
        max_retries: int = 3,
        base_delay_seconds: float = 60,
        max_delay_seconds: float = 3600,
        policy: RetryPolicy = RetryPolicy.EXPONENTIAL,
        jitter: bool = True
    ):
        self.max_retries = max_retries
        self.base_delay = base_delay_seconds
        self.max_delay = max_delay_seconds
        self.policy = policy
        self.jitter = jitter

    def calculate_delay(self, retry_count: int) -> float:
        """Calculate delay before next retry attempt."""
        if self.policy == RetryPolicy.FIXED:
            delay = self.base_delay
        elif self.policy == RetryPolicy.LINEAR:
            delay = self.base_delay * (retry_count + 1)
        elif self.policy == RetryPolicy.EXPONENTIAL:
            delay = self.base_delay * (2 ** retry_count)
        else:
            delay = self.base_delay

        # Cap at max delay
        delay = min(delay, self.max_delay)

        # Add jitter (randomization) to prevent thundering herd
        if self.jitter:
            delay = delay * (0.5 + random.random())

        return delay

    def should_retry(self, error: Exception, retry_count: int) -> bool:
        """
        Determine if an operation should be retried based on error type and count.
        
        Args:
            error: The exception that occurred.
            retry_count: Current number of retry attempts.
            
        Returns:
            bool: True if retryable, False otherwise.
        """
        if retry_count >= self.max_retries:
            return False

        # Check if error is non-retryable
        if isinstance(error, NonRetryableError):
            return False

        # Check if error is explicitly retryable
        if isinstance(error, RetryableError):
            return True

        # Handle httpx and other common error types
        error_str = str(error).lower()
        
        # Check for non-retryable status codes first
        # 400 (Bad Request), 401 (Unauthorized), 403 (Forbidden), 404 (Not Found)
        # These are usually permanent failures in CRM land.
        if any(code in error_str for code in ["400", "401", "403", "404"]):
            return False

        # Retry on common transient errors
        retryable_indicators = [
            "429", "500", "502", "503", "504",
            "timeout", "connection", "temporary", "unavailable",
            "read error", "write error", "reset by peer"
        ]

        if any(indicator in error_str for indicator in retryable_indicators):
            return True

        # Default: retry on unknown errors unless they look like client errors (4xx)
        if "4" == error_str[0] and len(error_str) >= 3 and error_str[1:3].isdigit():
             return False

        return True


class SyncRetryManager:
    """Manages retry queue and execution for failed syncs."""

    def __init__(self, db: AsyncSession, retry_handler: Optional[RetryHandler] = None):
        self.db = db
        self.retry_handler = retry_handler or RetryHandler()
        self._running = False

    async def start_retry_processor(self):
        """Start the background retry processor."""
        self._running = True
        asyncio.create_task(self._retry_loop())
        print("✅ Retry processor started")

    async def stop_retry_processor(self):
        """Stop the background retry processor."""
        self._running = False
        print("🛑 Retry processor stopped")

    async def _retry_loop(self):
        """Main loop that processes retries."""
        while self._running:
            try:
                await self._process_pending_retries()
                await asyncio.sleep(30)  # Check every 30 seconds
            except Exception as e:
                print(f"❌ Retry loop error: {e}")
                await asyncio.sleep(60)

    async def _process_pending_retries(self):
        """Process all syncs that are due for retry."""
        now = datetime.utcnow()

        # Find syncs ready for retry (limit search to entries updated more than 30s ago to avoid collisions)
        # Note: We query all 'retrying' logs and filter by delay in Python to respect the dynamic policy
        result = await self.db.execute(
            select(CRMSyncLog).where(
                and_(
                    CRMSyncLog.status == "retrying",
                    CRMSyncLog.retry_count < self.retry_handler.max_retries
                )
            ).order_by(CRMSyncLog.created_at).limit(50)
        )
        pending_syncs = result.scalars().all()

        for sync_log in pending_syncs:
            await self._execute_retry(sync_log)

    async def _execute_retry(self, sync_log: CRMSyncLog):
        """Execute a retry for a failed sync."""
        # Calculate if enough time has passed
        if sync_log.last_retry_at:
            delay = self.retry_handler.calculate_delay(sync_log.retry_count)
            time_since_retry = (datetime.utcnow() - sync_log.last_retry_at).total_seconds()

            if time_since_retry < delay:
                return  # Not ready yet

        # Update retry count
        sync_log.retry_count += 1
        sync_log.last_retry_at = datetime.utcnow()
        await self.db.commit()

        # Execute the retry based on entity type and CRM
        try:
            success = await self._perform_sync_retry(sync_log)

            if success:
                sync_log.status = "success"
                sync_log.error_message = None
                await self.db.commit()
                print(f"✅ Retry succeeded for {sync_log.entity_type} {sync_log.entity_id}")
            else:
                if sync_log.retry_count >= self.retry_handler.max_retries:
                    sync_log.status = "failed"
                    await self.db.commit()
                    print(f"❌ Retry failed permanently for {sync_log.entity_type} {sync_log.entity_id}")

        except Exception as e:
            if not self.retry_handler.should_retry(e, sync_log.retry_count):
                sync_log.status = "failed"
                sync_log.error_message = f"Non-retryable error: {str(e)}"
                await self.db.commit()
            else:
                print(f"⚠️ Retry attempt {sync_log.retry_count} failed: {e}")

    async def _perform_sync_retry(self, sync_log: CRMSyncLog) -> bool:
        """Perform the actual sync retry operation."""
        from integrations.hubspot.sync import HubSpotSyncService
        from integrations.pipedrive.sync import PipedriveSyncService
        from integrations.salesforce.sync import SalesforceSyncService
        from models.lead import Lead
        from models.call import Call

        # Get the entity
        if sync_log.entity_type == "lead":
            result = await self.db.execute(
                select(Lead).where(Lead.id == sync_log.entity_id)
            )
            entity = result.scalar_one_or_none()

            if not entity:
                sync_log.error_message = "Entity not found"
                return False

            # Retry based on CRM type
            if sync_log.crm_type == "hubspot":
                service = HubSpotSyncService(self.db, sync_log.organization_id)
                return await service.sync_lead_to_hubspot(entity)
            elif sync_log.crm_type == "pipedrive":
                service = PipedriveSyncService(self.db, sync_log.organization_id)
                return await service.sync_lead_to_pipedrive(entity)
            elif sync_log.crm_type == "salesforce":
                service = SalesforceSyncService(self.db, sync_log.organization_id)
                return await service.sync_lead_to_salesforce(entity)

        elif sync_log.entity_type == "call":
            result = await self.db.execute(
                select(Call).where(Call.id == sync_log.entity_id)
            )
            call = result.scalar_one_or_none()

            if not call:
                sync_log.error_message = "Call not found"
                return False

            # Get lead for the call
            result = await self.db.execute(
                select(Lead).where(Lead.id == call.lead_id)
            )
            lead = result.scalar_one_or_none()

            if not lead:
                sync_log.error_message = "Lead not found for call"
                return False

            # Retry based on CRM type
            if sync_log.crm_type == "hubspot":
                service = HubSpotSyncService(self.db, sync_log.organization_id)
                return await service.sync_call_to_hubspot(call, lead)
            elif sync_log.crm_type == "pipedrive":
                service = PipedriveSyncService(self.db, sync_log.organization_id)
                return await service.sync_call_to_pipedrive(call, lead)
            elif sync_log.crm_type == "salesforce":
                service = SalesforceSyncService(self.db, sync_log.organization_id)
                return await service.sync_call_to_salesforce(call, lead)

        return False

    async def queue_for_retry(self, sync_log_id: str) -> Dict[str, Any]:
        """Manually queue a failed sync for retry."""
        result = await self.db.execute(
            select(CRMSyncLog).where(CRMSyncLog.id == sync_log_id)
        )
        sync_log = result.scalar_one_or_none()

        if not sync_log:
            return {"error": "Sync log not found"}

        if sync_log.status == "success":
            return {"error": "Cannot retry a successful sync"}

        if sync_log.retry_count >= self.retry_handler.max_retries:
            # Reset retry count for manual retry
            sync_log.retry_count = 0

        sync_log.status = "retrying"
        sync_log.last_retry_at = None
        await self.db.commit()

        return {
            "status": "queued",
            "sync_log_id": sync_log_id,
            "retry_count": sync_log.retry_count,
            "max_retries": self.retry_handler.max_retries
        }

    async def get_retry_stats(
        self,
        organization_id: str,
        crm_type: Optional[str] = None,
        days: int = 7
    ) -> Dict[str, Any]:
        """Get retry statistics."""
        since = datetime.utcnow() - timedelta(days=days)

        query = select(CRMSyncLog).where(
            and_(
                CRMSyncLog.organization_id == organization_id,
                CRMSyncLog.created_at >= since,
                CRMSyncLog.retry_count > 0
            )
        )

        if crm_type:
            query = query.where(CRMSyncLog.crm_type == crm_type)

        result = await self.db.execute(query)
        logs = result.scalars().all()

        total_retries = sum(log.retry_count for log in logs)
        successful_after_retry = len([l for l in logs if l.status == "success" and l.retry_count > 0])
        failed_after_retry = len([l for l in logs if l.status == "failed" and l.retry_count >= 3])

        retry_distribution = {}
        for log in logs:
            count = min(log.retry_count, 3)
            retry_distribution[count] = retry_distribution.get(count, 0) + 1

        return {
            "period_days": days,
            "total_syncs_with_retries": len(logs),
            "total_retry_attempts": total_retries,
            "successful_after_retry": successful_after_retry,
            "failed_after_max_retries": failed_after_retry,
            "retry_success_rate": round(
                (successful_after_retry / len(logs) * 100), 2
            ) if logs else 0,
            "retry_distribution": retry_distribution,
            "average_retries_per_sync": round(
                total_retries / len(logs), 2
            ) if logs else 0
        }


class DeadLetterQueue:
    """Manages permanently failed syncs for analysis."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_dead_letters(
        self,
        organization_id: str,
        crm_type: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """Get syncs that failed permanently (max retries exceeded)."""
        query = select(CRMSyncLog).where(
            and_(
                CRMSyncLog.organization_id == organization_id,
                CRMSyncLog.status == "failed",
                CRMSyncLog.retry_count >= 3
            )
        )

        if crm_type:
            query = query.where(CRMSyncLog.crm_type == crm_type)

        query = query.order_by(desc(CRMSyncLog.created_at)).limit(limit)

        result = await self.db.execute(query)
        logs = result.scalars().all()

        return [
            {
                "id": log.id,
                "entity_type": log.entity_type,
                "entity_id": log.entity_id,
                "crm_type": log.crm_type,
                "operation": log.operation,
                "error_message": log.error_message,
                "retry_count": log.retry_count,
                "created_at": log.created_at.isoformat() if log.created_at else None,
                "request_data": log.request_data,
                "response_data": log.response_data
            }
            for log in logs
        ]

    async def reprocess_dead_letter(
        self,
        sync_log_id: str,
        retry_manager: SyncRetryManager
    ) -> Dict[str, Any]:
        """Attempt to reprocess a dead letter (manual intervention)."""
        result = await self.db.execute(
            select(CRMSyncLog).where(CRMSyncLog.id == sync_log_id)
        )
        sync_log = result.scalar_one_or_none()

        if not sync_log:
            return {"error": "Sync log not found"}

        if sync_log.status != "failed":
            return {"error": "Only failed syncs can be reprocessed"}

        # Reset and queue for retry
        sync_log.status = "retrying"
        sync_log.retry_count = 0
        sync_log.last_retry_at = None
        sync_log.error_message = f"Manually reprocessed at {datetime.utcnow().isoformat()}"
        await self.db.commit()

        return {
            "status": "requeued",
            "sync_log_id": sync_log_id,
            "message": "Sync requeued for retry with fresh retry count"
        }
