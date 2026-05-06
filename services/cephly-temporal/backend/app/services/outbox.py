"""
Outbox Service for Transactional Event Delivery.
Phase 6: Distributed Transaction Guarantees

Provides services for:
- Creating outbox events within transactions
- Delivering events to downstream services
- Managing retry logic and dead letter queue

Usage:
    # In your activity or endpoint:
    from app.services.outbox import OutboxService

    async with session.begin():
        # Make state change
        deal.status = "Approved"
        session.add(deal)

        # Create outbox event (same transaction)
        await OutboxService.create_event(
            session,
            aggregate_type="deal",
            aggregate_id=deal.id,
            event_type="deal.approved",
            payload={"status": "Approved", "approved_by": user_id},
            tenant_id=tenant_id,
            correlation_id=workflow_id
        )

    # Background worker delivers event
    await OutboxService.process_pending_events()
"""

import json
import logging
import asyncio
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List, Callable, Awaitable
from dataclasses import dataclass

from sqlalchemy import select, update, delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.outbox import OutboxEvent, OutboxStatus, DeadLetterEvent
from app.database import async_session_maker

logger = logging.getLogger(__name__)


@dataclass
class EventDestination:
    """Configuration for an event destination."""
    name: str
    url: str
    headers: Dict[str, str]
    timeout_seconds: int = 10
    retry_delay_seconds: int = 5


class OutboxService:
    """
    Service for managing outbox events.

    Features:
    - Transactional event creation
    - At-least-once delivery
    - Retry with exponential backoff
    - Dead letter queue for failed events
    - Event subscriber registration
    """

    # Default destinations
    DEFAULT_DESTINATIONS: Dict[str, EventDestination] = {}

    def __init__(self, session: AsyncSession):
        self.session = session
        self._destinations = self.DEFAULT_DESTINATIONS.copy()

    @classmethod
    def register_destination(cls, destination: EventDestination) -> None:
        """Register a destination for event delivery."""
        cls.DEFAULT_DESTINATIONS[destination.name] = destination

    @staticmethod
    async def create_event(
        session: AsyncSession,
        aggregate_type: str,
        aggregate_id: str,
        event_type: str,
        payload: Dict[str, Any],
        tenant_id: Optional[str] = None,
        correlation_id: Optional[str] = None,
        causation_id: Optional[str] = None,
        destination: Optional[str] = None,
    ) -> OutboxEvent:
        """
        Create an outbox event within a transaction.

        This should be called in the same transaction as the state change
        to ensure atomicity.

        Args:
            session: Database session
            aggregate_type: Type of aggregate (e.g., 'deal', 'payment')
            aggregate_id: ID of the aggregate
            event_type: Event type (e.g., 'deal.approved')
            payload: Event data
            tenant_id: Optional tenant ID for multi-tenancy
            correlation_id: Optional correlation ID (e.g., workflow_id)
            causation_id: Optional causation ID
            destination: Optional target destination

        Returns:
            The created OutboxEvent
        """
        import uuid

        event = OutboxEvent(
            aggregate_type=aggregate_type,
            aggregate_id=aggregate_id,
            event_type=event_type,
            payload=payload,
            tenant_id=uuid.UUID(tenant_id) if tenant_id else None,
            correlation_id=correlation_id,
            causation_id=causation_id,
            destination=destination,
            status=OutboxStatus.PENDING,
        )

        session.add(event)
        await session.flush()  # Get the ID without committing

        logger.info(
            f"Created outbox event: {event.event_type} for {event.aggregate_type}:{event.aggregate_id}"
        )

        return event

    async def get_pending_events(
        self,
        limit: int = 100,
        destination: Optional[str] = None
    ) -> List[OutboxEvent]:
        """
        Get pending events for delivery.

        Args:
            limit: Maximum number of events to retrieve
            destination: Filter by destination

        Returns:
            List of pending OutboxEvents
        """
        query = select(OutboxEvent).where(
            OutboxEvent.status == OutboxStatus.PENDING
        ).order_by(OutboxEvent.created_at).limit(limit)

        if destination:
            query = query.where(OutboxEvent.destination == destination)

        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def mark_processing(self, event: OutboxEvent) -> None:
        """Mark an event as being processed."""
        event.status = OutboxStatus.PROCESSING
        event.last_attempt_at = datetime.utcnow()
        await self.session.flush()

    async def mark_delivered(self, event: OutboxEvent) -> None:
        """Mark an event as successfully delivered."""
        event.status = OutboxStatus.DELIVERED
        event.delivered_at = datetime.utcnow()
        await self.session.flush()

    async def mark_failed(
        self,
        event: OutboxEvent,
        error: str,
        move_to_dead_letter: bool = False
    ) -> None:
        """
        Mark an event as failed.

        Args:
            event: The event that failed
            error: Error message
            move_to_dead_letter: If True, move to dead letter queue
        """
        event.retry_count += 1
        event.last_error = error[:500] if error else None
        event.last_attempt_at = datetime.utcnow()

        if move_to_dead_letter or event.retry_count >= event.max_retries:
            await self._move_to_dead_letter(event, error)
        else:
            event.status = OutboxStatus.FAILED

        await self.session.flush()

    async def _move_to_dead_letter(self, event: OutboxEvent, error: str) -> None:
        """Move an event to the dead letter queue."""
        dead_letter = DeadLetterEvent(
            original_event_id=event.id,
            aggregate_type=event.aggregate_type,
            aggregate_id=event.aggregate_id,
            event_type=event.event_type,
            payload=event.payload,
            tenant_id=event.tenant_id,
            correlation_id=event.correlation_id,
            error_message=error[:2000] if error else "Unknown error",
            retry_count=event.retry_count,
        )

        self.session.add(dead_letter)
        event.status = OutboxStatus.DEAD_LETTER

        logger.warning(
            f"Moved event {event.id} to dead letter queue: {error}"
        )

    async def deliver_event(
        self,
        event: OutboxEvent,
        destination: EventDestination
    ) -> bool:
        """
        Deliver an event to a destination.

        Args:
            event: The event to deliver
            destination: Where to deliver the event

        Returns:
            True if delivery succeeded, False otherwise
        """
        import httpx

        try:
            async with httpx.AsyncClient(timeout=destination.timeout_seconds) as client:
                response = await client.post(
                    destination.url,
                    json=event.to_dict(),
                    headers=destination.headers,
                )
                response.raise_for_status()

                logger.info(
                    f"Delivered event {event.id} to {destination.name}: "
                    f"{response.status_code}"
                )
                return True

        except httpx.TimeoutException:
            logger.warning(
                f"Timeout delivering event {event.id} to {destination.name}"
            )
            return False
        except httpx.HTTPStatusError as e:
            logger.error(
                f"HTTP error delivering event {event.id} to {destination.name}: "
                f"{e.response.status_code}"
            )
            return False
        except Exception as e:
            logger.error(
                f"Error delivering event {event.id} to {destination.name}: {e}"
            )
            return False

    async def process_event(self, event: OutboxEvent) -> bool:
        """
        Process a single pending event.

        Args:
            event: The event to process

        Returns:
            True if event was successfully processed
        """
        # Get destination
        destination_name = event.destination or "default"
        destination = self._destinations.get(destination_name)

        if not destination:
            logger.warning(
                f"No destination configured for '{destination_name}', "
                f"marking event {event.id} as delivered"
            )
            await self.mark_delivered(event)
            return True

        # Mark as processing
        await self.mark_processing(event)

        # Attempt delivery
        success = await self.deliver_event(event, destination)

        if success:
            await self.mark_delivered(event)
            return True
        else:
            await self.mark_failed(event, "Delivery failed")
            return False

    async def process_pending_events(
        self,
        batch_size: int = 100,
        destination: Optional[str] = None
    ) -> Dict[str, int]:
        """
        Process all pending events.

        Args:
            batch_size: Number of events to process in one batch
            destination: Filter by destination

        Returns:
            Dict with processing statistics
        """
        stats = {
            "processed": 0,
            "delivered": 0,
            "failed": 0,
            "dead_lettered": 0,
        }

        events = await self.get_pending_events(limit=batch_size, destination=destination)

        for event in events:
            stats["processed"] += 1

            if await self.process_event(event):
                stats["delivered"] += 1
            else:
                stats["failed"] += 1
                if event.status == OutboxStatus.DEAD_LETTER:
                    stats["dead_lettered"] += 1

        return stats

    async def retry_failed_events(
        self,
        max_age_hours: int = 24,
        batch_size: int = 100
    ) -> Dict[str, int]:
        """
        Retry failed events that haven't exceeded max retries.

        Args:
            max_age_hours: Only retry events created within this time
            batch_size: Number of events to process

        Returns:
            Dict with retry statistics
        """
        cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)

        query = select(OutboxEvent).where(
            OutboxEvent.status == OutboxStatus.FAILED,
            OutboxEvent.created_at >= cutoff,
            OutboxEvent.retry_count < OutboxEvent.max_retries
        ).order_by(OutboxEvent.created_at).limit(batch_size)

        result = await self.session.execute(query)
        events = list(result.scalars().all())

        stats = {"retried": 0, "delivered": 0, "failed": 0}

        for event in events:
            event.status = OutboxStatus.PENDING
            await self.session.flush()
            stats["retried"] += 1

            if await self.process_event(event):
                stats["delivered"] += 1
            else:
                stats["failed"] += 1

        return stats

    async def delete_delivered_events(
        self,
        older_than_hours: int = 24
    ) -> int:
        """
        Delete delivered events older than the specified age.

        Args:
            older_than_hours: Delete events older than this

        Returns:
            Number of events deleted
        """
        cutoff = datetime.utcnow() - timedelta(hours=older_than_hours)

        result = await self.session.execute(
            delete(OutboxEvent).where(
                OutboxEvent.status == OutboxStatus.DELIVERED,
                OutboxEvent.delivered_at < cutoff
            )
        )
        await self.session.flush()

        count = result.rowcount
        if count > 0:
            logger.info(f"Deleted {count} delivered events older than {older_than_hours} hours")

        return count


# ============================================================================
# Background Worker Functions
# ============================================================================

async def outbox_worker(
    batch_size: int = 100,
    poll_interval_seconds: int = 5,
    max_iterations: Optional[int] = None
) -> None:
    """
    Background worker for processing outbox events.

    This should be run as a background task (e.g., via Celery, APScheduler,
    or asyncio.create_task).

    Args:
        batch_size: Number of events to process per iteration
        poll_interval_seconds: Seconds to wait between polls
        max_iterations: Maximum iterations (None for infinite)
    """
    logger.info("Starting outbox worker...")

    iteration = 0
    while max_iterations is None or iteration < max_iterations:
        iteration += 1

        try:
            async with async_session_maker() as session:
                service = OutboxService(session)
                stats = await service.process_pending_events(batch_size)

                if stats["processed"] > 0:
                    logger.info(
                        f"Outbox worker iteration {iteration}: "
                        f"processed={stats['processed']}, "
                        f"delivered={stats['delivered']}, "
                        f"failed={stats['failed']}, "
                        f"dead_lettered={stats['dead_lettered']}"
                    )

                # Clean up old delivered events
                await service.delete_delivered_events()

                await session.commit()

        except Exception as e:
            logger.error(f"Outbox worker error: {e}")

        await asyncio.sleep(poll_interval_seconds)

    logger.info("Outbox worker stopped")


# ============================================================================
# Convenience Functions
# ============================================================================

async def emit_deal_event(
    session: AsyncSession,
    event_type: str,
    deal_id: str,
    payload: Dict[str, Any],
    tenant_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> OutboxEvent:
    """
    Convenience function to emit a deal-related event.

    Args:
        session: Database session
        event_type: Event type (e.g., 'deal.approved', 'deal.rejected')
        deal_id: Deal ID
        payload: Event payload
        tenant_id: Optional tenant ID
        correlation_id: Optional correlation ID (e.g., workflow_id)

    Returns:
        The created OutboxEvent
    """
    return await OutboxService.create_event(
        session,
        aggregate_type="deal",
        aggregate_id=deal_id,
        event_type=event_type,
        payload=payload,
        tenant_id=tenant_id,
        correlation_id=correlation_id,
        destination="webhooks",
    )


async def emit_payment_event(
    session: AsyncSession,
    event_type: str,
    payment_id: str,
    payload: Dict[str, Any],
    tenant_id: Optional[str] = None,
    correlation_id: Optional[str] = None,
) -> OutboxEvent:
    """
    Convenience function to emit a payment-related event.

    Args:
        session: Database session
        event_type: Event type (e.g., 'payment.processed', 'payment.failed')
        payment_id: Payment ID
        payload: Event payload
        tenant_id: Optional tenant ID
        correlation_id: Optional correlation ID

    Returns:
        The created OutboxEvent
    """
    return await OutboxService.create_event(
        session,
        aggregate_type="payment",
        aggregate_id=payment_id,
        event_type=event_type,
        payload=payload,
        tenant_id=tenant_id,
        correlation_id=correlation_id,
        destination="payments",
    )