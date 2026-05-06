"""
Tests for Distributed Transaction Guarantees
Phase 6: Idempotency, Compensation, and Outbox Pattern

Tests cover:
- Idempotency key generation
- Idempotency tracking
- Compensation activities
- Outbox event creation
- Saga pattern coordinator
"""

import pytest
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from app.activities.idempotency import (
    IdempotencyKey,
    IdempotencyTracker,
    generate_compensation_key,
    generate_outbox_event_id,
)
from app.activities.compensation_activities import (
    COMPENSATION_REGISTRY,
    get_compensation_activity,
)
from app.models.outbox import OutboxEvent, OutboxStatus, DeadLetterEvent
from app.services.outbox import OutboxService, emit_deal_event
from app.workflows.saga import SagaCoordinator, SagaStep, SagaState


# ============================================================================
# Idempotency Key Tests
# ============================================================================

class TestIdempotencyKey:
    """Tests for IdempotencyKey."""

    def test_basic_key_generation(self):
        """Test basic idempotency key generation."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="trigger_seller_call",
            attempt_number=1
        )

        assert str(key) == "deal-123::trigger_seller_call::1"

    def test_key_with_tenant(self):
        """Test idempotency key with tenant ID."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="generate_nda",
            attempt_number=2,
            tenant_id="tenant-abc"
        )

        assert str(key) == "tenant-abc::deal-123::generate_nda::2"

    def test_to_header(self):
        """Test conversion to HTTP headers."""
        key = IdempotencyKey(
            workflow_id="deal-456",
            activity_name="dispatch_docusign",
            attempt_number=3
        )

        headers = key.to_header()

        assert headers["X-Idempotency-Key"] == "deal-456::dispatch_docusign::3"
        assert headers["X-Workflow-Id"] == "deal-456"
        assert headers["X-Activity-Name"] == "dispatch_docusign"
        assert headers["X-Attempt-Number"] == "3"

    def test_from_activity(self):
        """Test creating key from activity context."""
        with patch('app.activities.idempotency.activity') as mock_activity:
            mock_info = MagicMock()
            mock_info.activity_type = "test_activity"
            mock_info.attempt = 1
            mock_activity.info.return_value = mock_info

            key = IdempotencyKey.from_activity(
                workflow_id="workflow-123",
                tenant_id="tenant-456"
            )

            assert key.workflow_id == "workflow-123"
            assert key.activity_name == "test_activity"
            assert key.attempt_number == 1
            assert key.tenant_id == "tenant-456"


class TestIdempotencyTracker:
    """Tests for IdempotencyTracker."""

    def test_build_cache_key(self):
        """Test cache key building."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="test_activity",
            attempt_number=1
        )
        tracker = IdempotencyTracker(redis_client=None)

        cache_key = tracker._build_cache_key(key)

        assert cache_key.startswith("idempotency:activity:")
        assert "deal-123" in cache_key
        assert "test_activity" in cache_key

    @pytest.mark.asyncio
    async def test_execute_idempotent_first_call(self):
        """Test first execution (no cache)."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="test_activity",
            attempt_number=1
        )
        tracker = IdempotencyTracker(redis_client=None)

        call_count = 0

        async def handler():
            nonlocal call_count
            call_count += 1
            return {"result": "success"}

        result = await tracker.execute_idempotent(key, handler)

        assert result["result"] == "success"
        assert call_count == 1

    @pytest.mark.asyncio
    async def test_execute_idempotent_cached_result(self):
        """Test cached result is returned."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="test_activity",
            attempt_number=1
        )
        tracker = IdempotencyTracker(redis_client=None)

        # First call - should execute
        call_count = 0

        async def handler():
            nonlocal call_count
            call_count += 1
            return {"result": f"call_{call_count}"}

        result1 = await tracker.execute_idempotent(key, handler)
        assert result1["result"] == "call_1"

        # Cache the result manually (simulating Redis)
        tracker._local_cache[tracker._build_cache_key(key)] = {"result": "cached"}

        # Second call - should return cached
        result2 = await tracker.execute_idempotent(key, handler)
        assert result2["result"] == "cached"
        assert call_count == 1  # Handler not called again

    @pytest.mark.asyncio
    async def test_execute_idempotent_error_not_cached(self):
        """Test errors are not cached."""
        key = IdempotencyKey(
            workflow_id="deal-123",
            activity_name="test_activity",
            attempt_number=1
        )
        tracker = IdempotencyTracker(redis_client=None)

        call_count = 0

        async def handler():
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ValueError("First call failed")
            return {"result": "success"}

        # First call - fails
        with pytest.raises(ValueError):
            await tracker.execute_idempotent(key, handler)

        # Second call - should execute (not cached)
        result = await tracker.execute_idempotent(key, handler)
        assert result["result"] == "success"
        assert call_count == 2  # Handler called twice


# ============================================================================
# Compensation Registry Tests
# ============================================================================

class TestCompensationRegistry:
    """Tests for compensation activity registry."""

    def test_registry_has_all_activities(self):
        """Test that all activities have compensation defined."""
        expected_activities = [
            "generate_nda",
            "dispatch_docusign_api",
            "trigger_seller_qualification_call",
            "trigger_financial_audit",
            "trigger_legal_audit",
            "sync_deal_state_to_postgres",
            "run_retail_matchmaking",
            "human_review_checkpoint",
        ]

        for activity in expected_activities:
            assert activity in COMPENSATION_REGISTRY, f"Missing compensation for {activity}"

    def test_get_compensation_activity(self):
        """Test getting compensation activity."""
        assert get_compensation_activity("generate_nda") == "compensate_generate_nda"
        assert get_compensation_activity("dispatch_docusign_api") == "compensate_dispatch_docusign"

    def test_get_compensation_activity_not_found(self):
        """Test getting compensation for unknown activity."""
        assert get_compensation_activity("unknown_activity") is None


class TestCompensationKeyGeneration:
    """Tests for compensation key generation."""

    def test_generate_compensation_key(self):
        """Test compensation key generation."""
        key = generate_compensation_key(
            workflow_id="deal-123",
            activity_name="generate_nda"
        )

        assert key == "compensation:deal-123:generate_nda"

    def test_generate_outbox_event_id(self):
        """Test outbox event ID generation."""
        event_id = generate_outbox_event_id(
            workflow_id="deal-123",
            event_type="deal.approved",
            aggregate_id="deal-456"
        )

        assert "deal-123" in event_id
        assert "deal.approved" in event_id
        assert "deal-456" in event_id


# ============================================================================
# Outbox Model Tests
# ============================================================================

class TestOutboxEvent:
    """Tests for OutboxEvent model."""

    def test_create_event(self):
        """Test creating an outbox event."""
        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-123",
            event_type="deal.approved",
            payload={"status": "Approved", "approved_by": "user-1"},
            status=OutboxStatus.PENDING,
        )

        assert event.aggregate_type == "deal"
        assert event.aggregate_id == "deal-123"
        assert event.event_type == "deal.approved"
        assert event.status == OutboxStatus.PENDING
        assert event.retry_count == 0

    def test_event_to_dict(self):
        """Test converting event to dict."""
        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-123",
            event_type="deal.approved",
            payload={"status": "Approved"},
            tenant_id=uuid.uuid4(),
            status=OutboxStatus.PENDING,
        )

        d = event.to_dict()

        assert d["aggregate_type"] == "deal"
        assert d["aggregate_id"] == "deal-123"
        assert d["event_type"] == "deal.approved"
        assert d["status"] == "pending"

    def test_event_with_tenant(self):
        """Test event with tenant ID."""
        tenant_id = uuid.uuid4()
        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-123",
            event_type="deal.approved",
            payload={},
            tenant_id=tenant_id,
            status=OutboxStatus.PENDING,
        )

        assert event.tenant_id == tenant_id


# ============================================================================
# Outbox Service Tests
# ============================================================================

class TestOutboxService:
    """Tests for OutboxService."""

    @pytest.mark.asyncio
    async def test_create_event(self):
        """Test creating an outbox event."""
        mock_session = AsyncMock()

        event = await OutboxService.create_event(
            session=mock_session,
            aggregate_type="deal",
            aggregate_id="deal-123",
            event_type="deal.approved",
            payload={"status": "Approved"},
            tenant_id="tenant-456",
            correlation_id="workflow-789"
        )

        assert event.aggregate_type == "deal"
        assert event.aggregate_id == "deal-123"
        assert event.event_type == "deal.approved"
        assert event.status == OutboxStatus.PENDING
        mock_session.add.assert_called_once()

    @pytest.mark.asyncio
    async def test_get_pending_events(self):
        """Test getting pending events."""
        mock_session = AsyncMock()

        # Mock query result
        mock_result = MagicMock()
        mock_events = [
            OutboxEvent(
                aggregate_type="deal",
                aggregate_id="deal-1",
                event_type="deal.approved",
                payload={},
                status=OutboxStatus.PENDING,
            )
        ]
        mock_result.scalars.return_value.all.return_value = mock_events
        mock_session.execute.return_value = mock_result

        service = OutboxService(mock_session)
        events = await service.get_pending_events(limit=10)

        assert len(events) == 1
        assert events[0].status == OutboxStatus.PENDING

    @pytest.mark.asyncio
    async def test_mark_delivered(self):
        """Test marking event as delivered."""
        mock_session = AsyncMock()
        service = OutboxService(mock_session)

        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-1",
            event_type="deal.approved",
            payload={},
            status=OutboxStatus.PROCESSING,
        )

        await service.mark_delivered(event)

        assert event.status == OutboxStatus.DELIVERED
        assert event.delivered_at is not None

    @pytest.mark.asyncio
    async def test_mark_failed(self):
        """Test marking event as failed."""
        mock_session = AsyncMock()
        service = OutboxService(mock_session)

        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-1",
            event_type="deal.approved",
            payload={},
            status=OutboxStatus.PROCESSING,
            retry_count=0,
            max_retries=5,
        )

        await service.mark_failed(event, "Connection timeout")

        assert event.status == OutboxStatus.FAILED
        assert event.retry_count == 1
        assert event.last_error == "Connection timeout"

    @pytest.mark.asyncio
    async def test_mark_failed_max_retries(self):
        """Test marking event as failed beyond max retries."""
        mock_session = AsyncMock()
        service = OutboxService(mock_session)

        event = OutboxEvent(
            aggregate_type="deal",
            aggregate_id="deal-1",
            event_type="deal.approved",
            payload={},
            status=OutboxStatus.PROCESSING,
            retry_count=4,  # Will be 5 after increment
            max_retries=5,
        )

        await service.mark_failed(event, "Max retries exceeded")

        # Should move to dead letter
        assert event.status == OutboxStatus.DEAD_LETTER
        mock_session.add.assert_called()  # DeadLetterEvent added


# ============================================================================
# Saga Pattern Tests
# ============================================================================

class TestSagaStep:
    """Tests for SagaStep."""

    def test_create_step(self):
        """Test creating a saga step."""
        step = SagaStep(
            step_number=1,
            activity_name="generate_nda",
            compensation_fn="compensate_generate_nda",
        )

        assert step.step_number == 1
        assert step.activity_name == "generate_nda"
        assert step.executed is False
        assert step.compensated is False


class TestSagaState:
    """Tests for SagaState."""

    def test_create_state(self):
        """Test creating saga state."""
        state = SagaState(
            workflow_id="deal-123",
            tenant_id="tenant-456",
        )

        assert state.workflow_id == "deal-123"
        assert state.tenant_id == "tenant-456"
        assert len(state.steps) == 0
        assert state.is_compensating is False


class TestSagaCoordinator:
    """Tests for SagaCoordinator."""

    def test_init(self):
        """Test initializing saga coordinator."""
        saga = SagaCoordinator(workflow_id="deal-123")

        assert saga.state.workflow_id == "deal-123"
        assert len(saga.state.steps) == 0

    def test_init_with_tenant(self):
        """Test initializing with tenant."""
        saga = SagaCoordinator(
            workflow_id="deal-123",
            tenant_id="tenant-456"
        )

        assert saga.state.tenant_id == "tenant-456"

    def test_get_idempotency_key(self):
        """Test idempotency key generation."""
        saga = SagaCoordinator(workflow_id="deal-123")

        key = saga.get_idempotency_key("generate_nda")

        assert "deal-123" in key
        assert "generate_nda" in key

    def test_get_state(self):
        """Test getting saga state."""
        saga = SagaCoordinator(workflow_id="deal-123")
        saga.state.steps.append(SagaStep(
            step_number=1,
            activity_name="test",
            executed=True,
        ))

        state = saga.get_state()

        assert state["workflow_id"] == "deal-123"
        assert len(state["steps"]) == 1
        assert state["steps"][0]["executed"] is True

    def test_restore_state(self):
        """Test restoring saga state."""
        saga = SagaCoordinator(workflow_id="deal-123")

        state = {
            "workflow_id": "deal-456",
            "tenant_id": "tenant-789",
            "current_step": 2,
            "is_compensating": False,
            "steps": [
                {"step_number": 1, "activity_name": "step1", "executed": True},
            ],
        }

        saga.restore_state(state)

        assert saga.state.workflow_id == "deal-456"
        assert saga.state.tenant_id == "tenant-789"
        assert saga.state.current_step == 2
        assert len(saga.state.steps) == 1

    def test_next_step_number(self):
        """Test step number generation."""
        saga = SagaCoordinator(workflow_id="deal-123")

        assert saga._next_step_number() == 1
        assert saga._next_step_number() == 2
        assert saga._next_step_number() == 3


# ============================================================================
# Integration Tests
# ============================================================================

class TestOutboxIntegration:
    """Integration tests for outbox pattern."""

    @pytest.mark.asyncio
    async def test_emit_deal_event(self):
        """Test emitting a deal event."""
        mock_session = AsyncMock()

        event = await emit_deal_event(
            session=mock_session,
            event_type="deal.approved",
            deal_id="deal-123",
            payload={"status": "Approved", "approved_by": "user-1"},
            tenant_id="tenant-456",
            correlation_id="workflow-789",
        )

        assert event.aggregate_type == "deal"
        assert event.aggregate_id == "deal-123"
        assert event.event_type == "deal.approved"
        assert event.destination == "webhooks"

    @pytest.mark.asyncio
    async def test_emit_payment_event(self):
        """Test emitting a payment event."""
        mock_session = AsyncMock()

        from app.services.outbox import emit_payment_event

        event = await emit_payment_event(
            session=mock_session,
            event_type="payment.processed",
            payment_id="payment-123",
            payload={"amount": 10000, "currency": "USD"},
            tenant_id="tenant-456",
        )

        assert event.aggregate_type == "payment"
        assert event.aggregate_id == "payment-123"
        assert event.event_type == "payment.processed"
        assert event.destination == "payments"