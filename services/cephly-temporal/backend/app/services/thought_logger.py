"""
Async Thought Logger with Background Queue Pattern.

This module provides non-blocking thought logging for autonomous agents:
- Background task queue for async writes
- Batch writes with periodic flush
- Circuit breaker for DB failures
- Retry with exponential backoff
- Prometheus metrics for dropped thoughts
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Optional, Any, Dict, List, Callable
from contextlib import asynccontextmanager
from enum import Enum

from prometheus_client import Counter, Gauge, Histogram

from app.database import async_session_maker
from app.models import AgentThought

logger = logging.getLogger(__name__)

# =============================================================================
# Prometheus Metrics for Thought Ingestion
# =============================================================================

THOUGHT_INGESTION_TOTAL = Counter(
    "cephly_thought_ingestion_total",
    "Total thoughts queued for ingestion",
    ["agent_type", "merchant_id"]
)

THOUGHT_INGESTION_SUCCESS = Counter(
    "cephly_thought_ingestion_success_total",
    "Thoughts successfully written to database",
    ["agent_type"]
)

THOUGHT_INGESTION_FAILURES = Counter(
    "cephly_thought_ingestion_failures_total",
    "Thoughts that failed to be written",
    ["agent_type", "failure_reason"]
)

THOUGHT_INGESTION_DROPPED = Counter(
    "cephly_thought_ingestion_dropped_total",
    "Thoughts dropped due to queue overflow or circuit breaker",
    ["agent_type"]
)

THOUGHT_INGESTION_QUEUE_SIZE = Gauge(
    "cephly_thought_ingestion_queue_size",
    "Current size of the thought ingestion queue"
)

THOUGHT_INGESTION_LATENCY = Histogram(
    "cephly_thought_ingestion_latency_seconds",
    "Time from thought creation to successful DB write",
    ["agent_type"],
    buckets=[0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0]
)

THOUGHT_BATCH_SIZE = Histogram(
    "cephly_thought_batch_size",
    "Number of thoughts written in a single batch",
    buckets=[1, 5, 10, 25, 50, 100, 250, 500]
)

CIRCUIT_BREAKER_STATE = Gauge(
    "cephly_thought_circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=open, 2=half-open)",
    ["breaker_name"]
)


# =============================================================================
# Circuit Breaker Implementation
# =============================================================================

class CircuitState(Enum):
    CLOSED = 0  # Normal operation - requests pass through
    OPEN = 1    # Failing - requests are blocked
    HALF_OPEN = 2  # Testing - limited requests allowed


@dataclass
class CircuitBreaker:
    """
    Circuit breaker for database resilience.

    Prevents cascading failures by blocking requests when the database
    is unhealthy, allowing time for recovery.
    """
    name: str
    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_max_calls: int = 3

    _state: CircuitState = field(default=CircuitState.CLOSED, repr=False)
    _failure_count: int = field(default=0, repr=False)
    _last_failure_time: Optional[float] = field(default=None, repr=False)
    _half_open_calls: int = field(default=0, repr=False)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    @property
    def state(self) -> CircuitState:
        return self._state

    async def can_execute(self) -> bool:
        """Check if a request can proceed through the circuit breaker."""
        async with self._lock:
            if self._state == CircuitState.CLOSED:
                return True

            if self._state == CircuitState.OPEN:
                # Check if recovery timeout has passed
                if self._last_failure_time is None:
                    self._state = CircuitState.HALF_OPEN
                    return True

                elapsed = time.time() - self._last_failure_time
                if elapsed >= self.recovery_timeout_seconds:
                    self._state = CircuitState.HALF_OPEN
                    self._half_open_calls = 0
                    return True
                return False

            # HALF_OPEN - allow limited calls
            if self._half_open_calls < self.half_open_max_calls:
                self._half_open_calls += 1
                return True
            return False

    async def record_success(self) -> None:
        """Record a successful request."""
        async with self._lock:
            if self._state == CircuitState.HALF_OPEN:
                # Successful call in half-open state - close the circuit
                self._state = CircuitState.CLOSED
                self._failure_count = 0
                self._last_failure_time = None
                self._half_open_calls = 0
            elif self._state == CircuitState.CLOSED:
                # Reset failure count on success
                self._failure_count = 0

            self._update_gauge()

    async def record_failure(self) -> None:
        """Record a failed request."""
        async with self._lock:
            self._failure_count += 1
            self._last_failure_time = time.time()

            if self._state == CircuitState.HALF_OPEN:
                # Failure in half-open state - open the circuit
                self._state = CircuitState.OPEN
            elif self._state == CircuitState.CLOSED:
                if self._failure_count >= self.failure_threshold:
                    self._state = CircuitState.OPEN

            self._update_gauge()

    def _update_gauge(self) -> None:
        """Update Prometheus gauge for circuit breaker state."""
        CIRCUIT_BREAKER_STATE.labels(breaker_name=self.name).set(self._state.value)


# =============================================================================
# Thought Entry and Queue Management
# =============================================================================

@dataclass
class ThoughtEntry:
    """A thought entry in the queue waiting to be persisted."""
    tenant_id: str  # Required for multi-tenancy
    merchant_id: Optional[str] = None
    agent_type: str = ""
    thought_type: str = ""
    summary: str = ""
    detailed_reasoning: Optional[Dict[str, Any]] = None
    confidence_score: float = 1.0
    created_at: datetime = field(default_factory=datetime.utcnow)
    retry_count: int = field(default=0)
    created_time: float = field(default_factory=time.time)


class ThoughtLogger:
    """
    Non-blocking thought logger with background queue processing.

    Features:
    - Fire-and-forget API for agent code
    - Background queue with configurable size
    - Batch writes for efficiency
    - Circuit breaker for DB resilience
    - Retry with exponential backoff
    - Prometheus metrics for observability

    Usage:
        logger = ThoughtLogger.get_instance()
        await logger.log_thought(...)  # Non-blocking

        # On shutdown:
        await logger.shutdown()
    """

    _instance: Optional["ThoughtLogger"] = None
    _lock: asyncio.Lock = asyncio.Lock()

    def __init__(
        self,
        queue_size: int = 10000,
        batch_size: int = 50,
        flush_interval_seconds: float = 1.0,
        max_retries: int = 3,
        retry_base_delay_seconds: float = 0.1,
        circuit_breaker: Optional[CircuitBreaker] = None,
    ):
        """
        Initialize the thought logger.

        Args:
            queue_size: Maximum queue size before dropping thoughts
            batch_size: Number of thoughts to write in a single batch
            flush_interval_seconds: How often to flush the queue
            max_retries: Maximum retry attempts for failed writes
            retry_base_delay_seconds: Base delay for exponential backoff
            circuit_breaker: Optional circuit breaker for DB resilience
        """
        self._queue: asyncio.Queue[ThoughtEntry] = asyncio.Queue(maxsize=queue_size)
        self._batch_size = batch_size
        self._flush_interval = flush_interval_seconds
        self._max_retries = max_retries
        self._retry_base_delay = retry_base_delay_seconds
        self._circuit_breaker = circuit_breaker or CircuitBreaker(
            name="thought_db",
            failure_threshold=5,
            recovery_timeout_seconds=30.0,
        )
        self._running = False
        self._worker_task: Optional[asyncio.Task] = None
        self._shutdown_event = asyncio.Event()

    @classmethod
    async def get_instance(cls) -> "ThoughtLogger":
        """Get the singleton instance of the thought logger."""
        async with cls._lock:
            if cls._instance is None:
                cls._instance = cls()
                await cls._instance.start()
            return cls._instance

    @classmethod
    async def shutdown_instance(cls) -> None:
        """Shutdown the singleton instance."""
        async with cls._lock:
            if cls._instance is not None:
                await cls._instance.shutdown()
                cls._instance = None

    async def start(self) -> None:
        """Start the background worker task."""
        if self._running:
            return

        self._running = True
        self._shutdown_event.clear()
        self._worker_task = asyncio.create_task(self._worker_loop())
        logger.info("ThoughtLogger started with background worker")

    async def shutdown(self, timeout_seconds: float = 10.0) -> None:
        """
        Gracefully shutdown the logger.

        Args:
            timeout_seconds: Maximum time to wait for pending writes
        """
        if not self._running:
            return

        self._running = False
        self._shutdown_event.set()

        if self._worker_task:
            try:
                await asyncio.wait_for(self._worker_task, timeout=timeout_seconds)
            except asyncio.TimeoutError:
                self._worker_task.cancel()
                logger.warning("ThoughtLogger worker task cancelled after timeout")

        # Flush remaining items
        await self._flush_queue()

        logger.info("ThoughtLogger shutdown complete")

    async def log_thought(
        self,
        tenant_id: str,
        agent_type: str,
        thought_type: str,
        summary: str,
        merchant_id: Optional[str] = None,
        detailed_reasoning: Optional[Dict[str, Any]] = None,
        confidence_score: float = 1.0,
        **kwargs
    ) -> bool:
        """
        Queue a thought for async database persistence.

        This is a non-blocking fire-and-forget operation. The thought
        will be persisted in the background.

        Args:
            tenant_id: The tenant ID (required for multi-tenancy)
            agent_type: Type of agent (e.g., 'financial', 'legal', 'matchmaker')
            thought_type: Type of thought (e.g., 'decision', 'analysis', 'action')
            summary: Brief summary of the thought
            merchant_id: Optional merchant ID for context
            detailed_reasoning: Detailed reasoning and evidence
            confidence_score: Confidence score (0.0 to 1.0)
            **kwargs: Additional metadata stored in detailed_reasoning

        Returns:
            True if the thought was queued, False if the queue is full
        """
        # Merge kwargs into detailed_reasoning
        detailed_reasoning = detailed_reasoning or {}
        if kwargs:
            detailed_reasoning = {**detailed_reasoning, **kwargs}

        entry = ThoughtEntry(
            tenant_id=tenant_id,
            merchant_id=merchant_id,
            agent_type=agent_type,
            thought_type=thought_type,
            summary=summary,
            detailed_reasoning=detailed_reasoning,
            confidence_score=confidence_score,
        )

        # Track metrics
        THOUGHT_INGESTION_TOTAL.labels(
            agent_type=agent_type,
            merchant_id=merchant_id or "unknown",
        ).inc()
        THOUGHT_INGESTION_QUEUE_SIZE.set(self._queue.qsize())

        try:
            # Non-blocking put with immediate return if queue is full
            self._queue.put_nowait(entry)
            logger.debug(f"Thought queued for {agent_type}: {summary[:50]}...")
            return True
        except asyncio.QueueFull:
            # Queue is full - drop the thought and track metric
            THOUGHT_INGESTION_DROPPED.labels(agent_type=agent_type).inc()
            THOUGHT_INGESTION_FAILURES.labels(
                agent_type=agent_type,
                failure_reason="queue_full"
            ).inc()
            logger.warning(
                f"Thought queue full, dropping thought for {agent_type}: {summary[:50]}..."
            )
            return False

    async def log_thought_sync(
        self,
        tenant_id: str,
        agent_type: str,
        thought_type: str,
        summary: str,
        merchant_id: Optional[str] = None,
        detailed_reasoning: Optional[Dict[str, Any]] = None,
        confidence_score: float = 1.0,
        **kwargs
    ) -> Optional[AgentThought]:
        """
        Synchronously write a thought to the database.

        Use this for critical thoughts that must be persisted immediately.
        Note: This is a blocking operation.

        Args:
            tenant_id: The tenant ID (required for multi-tenancy)
            agent_type: Type of agent (e.g., 'financial', 'legal', 'matchmaker')
            thought_type: Type of thought (e.g., 'decision', 'analysis', 'action')
            summary: Brief summary of the thought
            merchant_id: Optional merchant ID for context
            detailed_reasoning: Detailed reasoning and evidence
            confidence_score: Confidence score (0.0 to 1.0)
            **kwargs: Additional metadata stored in detailed_reasoning

        Returns:
            The persisted AgentThought or None if failed
        """
        detailed_reasoning = detailed_reasoning or {}
        if kwargs:
            detailed_reasoning = {**detailed_reasoning, **kwargs}

        # Check circuit breaker
        if not await self._circuit_breaker.can_execute():
            THOUGHT_INGESTION_DROPPED.labels(agent_type=agent_type).inc()
            THOUGHT_INGESTION_FAILURES.labels(
                agent_type=agent_type,
                failure_reason="circuit_breaker_open"
            ).inc()
            logger.warning(
                f"Circuit breaker open, dropping sync thought for {agent_type}"
            )
            return None

        try:
            thought = await self._write_single_thought(
                tenant_id=tenant_id,
                merchant_id=merchant_id,
                agent_type=agent_type,
                thought_type=thought_type,
                summary=summary,
                detailed_reasoning=detailed_reasoning,
                confidence_score=confidence_score,
            )
            await self._circuit_breaker.record_success()
            return thought
        except Exception as e:
            await self._circuit_breaker.record_failure()
            THOUGHT_INGESTION_FAILURES.labels(
                agent_type=agent_type,
                failure_reason=type(e).__name__
            ).inc()
            logger.error(f"Failed to write sync thought: {e}")
            return None

    @staticmethod
    async def recall_thoughts(
        tenant_id: str,
        merchant_id: Optional[str] = None,
        agent_type: Optional[str] = None,
        limit: int = 10
    ) -> List[AgentThought]:
        """
        Retrieves past thoughts for context injection.

        This is the READ side of memory, enabling agents to recall
        their previous reasoning about specific situations.

        Args:
            tenant_id: The tenant ID (required for multi-tenancy).
            merchant_id: Optional filter by merchant.
            agent_type: Optional filter by agent (observer, strategy, etc.)
            limit: Maximum number of thoughts to retrieve.

        Returns:
            List of AgentThought objects, ordered by most recent first.
        """
        from sqlalchemy import select, desc

        async with async_session_maker() as session:
            query = (
                select(AgentThought)
                .where(AgentThought.tenant_id == tenant_id)
                .order_by(desc(AgentThought.created_at))
                .limit(limit)
            )

            if merchant_id:
                query = query.where(AgentThought.merchant_id == merchant_id)

            if agent_type:
                query = query.where(AgentThought.agent_type == agent_type)

            result = await session.execute(query)
            thoughts = result.scalars().all()

            logger.info(f"ThoughtLogger: Recalled {len(thoughts)} thoughts for tenant {tenant_id}")
            return thoughts

    # =========================================================================
    # Private Methods
    # =========================================================================

    async def _worker_loop(self) -> None:
        """Background worker that processes the queue."""
        while self._running:
            try:
                # Wait for items or flush interval
                await asyncio.wait_for(
                    self._shutdown_event.wait(),
                    timeout=self._flush_interval
                )
                # Shutdown event was set
                break
            except asyncio.TimeoutError:
                # Flush interval elapsed - process the queue
                await self._flush_queue()

        # Final flush on shutdown
        await self._flush_queue()

    async def _flush_queue(self) -> None:
        """Flush all pending thoughts to the database."""
        if self._queue.empty():
            return

        batch: List[ThoughtEntry] = []

        # Collect batch
        while len(batch) < self._batch_size and not self._queue.empty():
            try:
                entry = self._queue.get_nowait()
                batch.append(entry)
            except asyncio.QueueEmpty:
                break

        if not batch:
            return

        THOUGHT_INGESTION_QUEUE_SIZE.set(self._queue.qsize())
        THOUGHT_BATCH_SIZE.observe(len(batch))

        # Check circuit breaker
        if not await self._circuit_breaker.can_execute():
            # Circuit is open - requeue and retry later
            THOUGHT_INGESTION_DROPPED.labels(agent_type="batch").inc(len(batch))
            THOUGHT_INGESTION_FAILURES.labels(
                agent_type="batch",
                failure_reason="circuit_breaker_open"
            ).inc(len(batch))
            logger.warning(f"Circuit breaker open, dropping {len(batch)} thoughts")
            return

        # Write batch with retry
        success = await self._write_batch_with_retry(batch)

        if success:
            await self._circuit_breaker.record_success()
        else:
            await self._circuit_breaker.record_failure()

    async def _write_batch_with_retry(self, batch: List[ThoughtEntry]) -> bool:
        """Write a batch of thoughts with exponential backoff retry."""
        for attempt in range(self._max_retries):
            try:
                await self._write_batch(batch)
                return True
            except Exception as e:
                delay = self._retry_base_delay * (2 ** attempt)
                logger.warning(
                    f"Batch write failed (attempt {attempt + 1}/{self._max_retries}): {e}. "
                    f"Retrying in {delay}s..."
                )

                # Track retry
                for entry in batch:
                    THOUGHT_INGESTION_FAILURES.labels(
                        agent_type=entry.agent_type,
                        failure_reason=f"retry_{attempt + 1}"
                    ).inc()

                if attempt < self._max_retries - 1:
                    await asyncio.sleep(delay)

        # All retries failed - drop the batch
        THOUGHT_INGESTION_DROPPED.labels(agent_type="batch").inc(len(batch))
        THOUGHT_INGESTION_FAILURES.labels(
            agent_type="batch",
            failure_reason="max_retries_exceeded"
        ).inc(len(batch))
        logger.error(f"Failed to write batch after {self._max_retries} attempts, dropping {len(batch)} thoughts")
        return False

    async def _write_batch(self, batch: List[ThoughtEntry]) -> None:
        """Write a batch of thoughts to the database."""
        import uuid
        async with async_session_maker() as session:
            for entry in batch:
                thought = AgentThought(
                    tenant_id=uuid.UUID(entry.tenant_id),
                    merchant_id=entry.merchant_id,
                    agent_type=entry.agent_type,
                    thought_type=entry.thought_type,
                    summary=entry.summary,
                    detailed_reasoning=entry.detailed_reasoning,
                    confidence_score=entry.confidence_score,
                    created_at=entry.created_at,
                )
                session.add(thought)

                # Track latency
                latency = time.time() - entry.created_time
                THOUGHT_INGESTION_LATENCY.labels(agent_type=entry.agent_type).observe(latency)
                THOUGHT_INGESTION_SUCCESS.labels(agent_type=entry.agent_type).inc()

            await session.commit()

        logger.info(f"Wrote batch of {len(batch)} thoughts to database")

    async def _write_single_thought(
        self,
        tenant_id: str,
        agent_type: str,
        thought_type: str,
        summary: str,
        merchant_id: Optional[str],
        detailed_reasoning: Dict[str, Any],
        confidence_score: float,
    ) -> AgentThought:
        """Write a single thought directly to the database."""
        import uuid
        async with async_session_maker() as session:
            thought = AgentThought(
                tenant_id=uuid.UUID(tenant_id),
                merchant_id=merchant_id,
                agent_type=agent_type,
                thought_type=thought_type,
                summary=summary,
                detailed_reasoning=detailed_reasoning,
                confidence_score=confidence_score,
                created_at=datetime.utcnow(),
            )
            session.add(thought)
            await session.commit()
            await session.refresh(thought)

            THOUGHT_INGESTION_SUCCESS.labels(agent_type=agent_type).inc()
            logger.info(f"AgentThought [{agent_type}] logged for tenant {tenant_id}: {summary}")

            return thought


# =============================================================================
# Health Check Integration
# =============================================================================

async def get_thought_logger_health() -> Dict[str, Any]:
    """
    Get health status of the thought logger for health check endpoint.

    Returns:
        Dict with health status including queue size and circuit breaker state
    """
    try:
        instance = await ThoughtLogger.get_instance()
        return {
            "thought_logger": {
                "status": "healthy",
                "queue_size": instance._queue.qsize(),
                "queue_max_size": instance._queue.maxsize,
                "circuit_breaker_state": instance._circuit_breaker.state.name,
                "running": instance._running,
            }
        }
    except Exception as e:
        return {
            "thought_logger": {
                "status": "unhealthy",
                "error": str(e),
            }
        }


async def check_database_connectivity() -> Dict[str, Any]:
    """
    Check database connectivity for health check endpoint.

    Returns:
        Dict with database connectivity status
    """
    try:
        async with async_session_maker() as session:
            # Simple query to check connectivity
            await session.execute("SELECT 1")
            return {
                "database": {
                    "status": "healthy",
                    "type": "connected",
                }
            }
    except Exception as e:
        return {
            "database": {
                "status": "unhealthy",
                "error": str(e),
                "type": "disconnected",
            }
        }