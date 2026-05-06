#!/usr/bin/env python3
"""
Async Circuit Breaker for External Service Calls

Implements the circuit breaker pattern with three states:
- CLOSED (normal): Requests pass through to the external service
- OPEN (tripped): Requests fail fast without calling the external service
- HALF_OPEN (recovery): A limited number of test requests pass through

Usage:
    from core.circuit_breaker import CircuitBreaker, CircuitOpenError

    twilio_breaker = CircuitBreaker("twilio", failure_threshold=5, recovery_timeout=60)

    async def make_call():
        async with twilio_breaker:
            return await twilio_client.calls.create(...)  # external call

    # Or use the decorator
    @twilio_breaker.protect
    async def make_call():
        return await twilio_client.calls.create(...)
"""

import asyncio
import enum
import logging
import time
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)


class CircuitState(enum.Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitOpenError(Exception):
    """Raised when the circuit breaker is open and requests are being rejected."""

    def __init__(self, service_name: str, remaining_seconds: float):
        self.service_name = service_name
        self.remaining_seconds = remaining_seconds
        super().__init__(
            f"Circuit breaker OPEN for '{service_name}'. "
            f"Retry in {remaining_seconds:.0f}s."
        )


@dataclass
class CircuitStats:
    """Tracks circuit breaker statistics."""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    rejected_requests: int = 0
    consecutive_failures: int = 0
    last_failure_time: float = 0.0
    last_success_time: float = 0.0
    times_tripped: int = 0

    def record_success(self):
        self.total_requests += 1
        self.successful_requests += 1
        self.consecutive_failures = 0
        self.last_success_time = time.monotonic()

    def record_failure(self):
        self.total_requests += 1
        self.failed_requests += 1
        self.consecutive_failures += 1
        self.last_failure_time = time.monotonic()

    def record_rejection(self):
        self.total_requests += 1
        self.rejected_requests += 1

    def to_dict(self) -> dict:
        return {
            "total_requests": self.total_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "rejected_requests": self.rejected_requests,
            "consecutive_failures": self.consecutive_failures,
            "times_tripped": self.times_tripped,
        }


class CircuitBreaker:
    """
    Async circuit breaker for external service calls.

    Args:
        service_name: Human-readable name for the service (used in logs/errors)
        failure_threshold: Number of consecutive failures before the circuit opens
        recovery_timeout: Seconds to wait before transitioning from OPEN to HALF_OPEN
        half_open_max_calls: Number of test calls allowed in HALF_OPEN state
        excluded_exceptions: Exception types that should NOT count as failures
    """

    def __init__(
        self,
        service_name: str,
        failure_threshold: int = 5,
        recovery_timeout: float = 60.0,
        half_open_max_calls: int = 1,
        excluded_exceptions: tuple = (),
    ):
        self.service_name = service_name
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.half_open_max_calls = half_open_max_calls
        self.excluded_exceptions = excluded_exceptions

        self._state = CircuitState.CLOSED
        self._stats = CircuitStats()
        self._lock = asyncio.Lock()
        self._half_open_calls = 0
        self._opened_at: float = 0.0

    @property
    def state(self) -> CircuitState:
        """Current circuit state, with automatic OPEN -> HALF_OPEN transition."""
        if self._state == CircuitState.OPEN:
            elapsed = time.monotonic() - self._opened_at
            if elapsed >= self.recovery_timeout:
                return CircuitState.HALF_OPEN
        return self._state

    @property
    def stats(self) -> CircuitStats:
        return self._stats

    def _trip(self):
        """Transition to OPEN state."""
        self._state = CircuitState.OPEN
        self._opened_at = time.monotonic()
        self._half_open_calls = 0
        self._stats.times_tripped += 1
        logger.warning(
            f"Circuit breaker TRIPPED for '{self.service_name}' "
            f"after {self._stats.consecutive_failures} consecutive failures. "
            f"Recovery in {self.recovery_timeout}s."
        )

    def _reset(self):
        """Transition back to CLOSED state."""
        prev = self._state
        self._state = CircuitState.CLOSED
        self._half_open_calls = 0
        self._stats.consecutive_failures = 0
        if prev != CircuitState.CLOSED:
            logger.info(
                f"Circuit breaker RECOVERED for '{self.service_name}'. "
                f"State: {prev.value} -> closed."
            )

    async def _before_call(self):
        """Gate check before executing the protected call."""
        async with self._lock:
            current_state = self.state

            if current_state == CircuitState.OPEN:
                remaining = self.recovery_timeout - (time.monotonic() - self._opened_at)
                self._stats.record_rejection()
                raise CircuitOpenError(self.service_name, max(0, remaining))

            if current_state == CircuitState.HALF_OPEN:
                if self._half_open_calls >= self.half_open_max_calls:
                    self._stats.record_rejection()
                    raise CircuitOpenError(self.service_name, 5.0)
                self._half_open_calls += 1

    async def _on_success(self):
        """Handle a successful call."""
        async with self._lock:
            self._stats.record_success()
            if self.state == CircuitState.HALF_OPEN:
                self._reset()

    async def _on_failure(self, exc: Exception):
        """Handle a failed call."""
        # Skip excluded exceptions
        if isinstance(exc, self.excluded_exceptions):
            return

        async with self._lock:
            self._stats.record_failure()
            if self._stats.consecutive_failures >= self.failure_threshold:
                self._trip()

    async def execute(self, func: Callable, *args, **kwargs) -> Any:
        """Execute a function within the circuit breaker."""
        await self._before_call()
        try:
            result = await func(*args, **kwargs)
            await self._on_success()
            return result
        except Exception as exc:
            await self._on_failure(exc)
            raise

    def protect(self, func: Callable) -> Callable:
        """Decorator to wrap an async function with circuit breaker protection."""
        @wraps(func)
        async def wrapper(*args, **kwargs):
            return await self.execute(func, *args, **kwargs)
        return wrapper

    async def __aenter__(self):
        """Context manager entry - performs the gate check."""
        await self._before_call()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit - records success or failure."""
        if exc_val is None:
            await self._on_success()
        elif exc_type and not issubclass(exc_type, self.excluded_exceptions):
            await self._on_failure(exc_val)
        return False  # Don't suppress exceptions

    def __repr__(self) -> str:
        return (
            f"CircuitBreaker('{self.service_name}', "
            f"state={self.state.value}, "
            f"failures={self._stats.consecutive_failures}/{self.failure_threshold})"
        )


# --- Pre-configured breakers for common services ---

twilio_breaker = CircuitBreaker(
    "twilio",
    failure_threshold=5,
    recovery_timeout=60,
    half_open_max_calls=1,
)

hubspot_breaker = CircuitBreaker(
    "hubspot",
    failure_threshold=3,
    recovery_timeout=30,
    half_open_max_calls=2,
)

pipedrive_breaker = CircuitBreaker(
    "pipedrive",
    failure_threshold=3,
    recovery_timeout=30,
    half_open_max_calls=2,
)
