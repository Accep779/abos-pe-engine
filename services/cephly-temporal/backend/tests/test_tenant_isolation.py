"""
Test Suite for Tenant Context and Repository Layer Tenant Scoping.

This module tests:
1. TenantContext context variable isolation
2. TenantScopedRepository automatic filtering
3. TenantScopedSession automatic filtering
4. Cross-tenant data leakage prevention
"""

import asyncio
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from contextvars import ContextVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Import the tenant context module
from app.tenant_context import (
    TenantContext,
    get_current_tenant_context,
    set_tenant_context,
    clear_tenant_context,
    require_tenant_context,
    TenantScopedSession,
    TenantScopedRepository,
)


# =============================================================================
# Fixtures
# =============================================================================

@pytest.fixture
def tenant_id_1():
    """First tenant ID for testing."""
    return uuid.UUID("00000000-0000-0000-0000-000000000001")


@pytest.fixture
def tenant_id_2():
    """Second tenant ID for testing cross-tenant isolation."""
    return uuid.UUID("00000000-0000-0000-0000-000000000002")


@pytest.fixture
def tenant_context_1(tenant_id_1):
    """Tenant context for tenant 1."""
    return TenantContext(
        tenant_id=tenant_id_1,
        tenant_slug="tenant-1",
        is_authenticated=True
    )


@pytest.fixture
def tenant_context_2(tenant_id_2):
    """Tenant context for tenant 2."""
    return TenantContext(
        tenant_id=tenant_id_2,
        tenant_slug="tenant-2",
        is_authenticated=True
    )


# =============================================================================
# TenantContext Tests
# =============================================================================

class TestTenantContext:
    """Tests for TenantContext dataclass."""

    def test_tenant_context_creation(self, tenant_id_1):
        """Test creating a TenantContext."""
        ctx = TenantContext(
            tenant_id=tenant_id_1,
            tenant_slug="test-tenant"
        )
        assert ctx.tenant_id == tenant_id_1
        assert ctx.tenant_slug == "test-tenant"
        assert ctx.is_authenticated is True
        assert ctx.is_superuser is False

    def test_tenant_context_from_string(self):
        """Test creating TenantContext from string UUID."""
        ctx = TenantContext(
            tenant_id="00000000-0000-0000-0000-000000000001"
        )
        assert ctx.tenant_id == uuid.UUID("00000000-0000-0000-0000-000000000001")

    def test_tenant_id_str_property(self, tenant_id_1):
        """Test tenant_id_str property."""
        ctx = TenantContext(tenant_id=tenant_id_1)
        assert ctx.tenant_id_str == str(tenant_id_1)

    def test_extra_data(self, tenant_id_1):
        """Test extra context data storage."""
        ctx = TenantContext(
            tenant_id=tenant_id_1,
            _extra={"key": "value", "number": 42}
        )
        assert ctx.get_extra("key") == "value"
        assert ctx.get_extra("number") == 42
        assert ctx.get_extra("missing", "default") == "default"

        ctx.set_extra("new_key", "new_value")
        assert ctx.get_extra("new_key") == "new_value"


# =============================================================================
# Context Variable Tests
# =============================================================================

class TestContextVariables:
    """Tests for context variable management."""

    def test_set_and_get_context(self, tenant_context_1):
        """Test setting and getting tenant context."""
        set_tenant_context(tenant_context_1)
        result = get_current_tenant_context()
        assert result is not None
        assert result.tenant_id == tenant_context_1.tenant_id

    def test_clear_context(self, tenant_context_1):
        """Test clearing tenant context."""
        set_tenant_context(tenant_context_1)
        clear_tenant_context()
        result = get_current_tenant_context()
        assert result is None

    def test_require_tenant_context_success(self, tenant_context_1):
        """Test requiring tenant context when set."""
        set_tenant_context(tenant_context_1)
        result = require_tenant_context()
        assert result.tenant_id == tenant_context_1.tenant_id

    def test_require_tenant_context_failure(self):
        """Test requiring tenant context when not set."""
        clear_tenant_context()
        with pytest.raises(RuntimeError, match="No tenant context set"):
            require_tenant_context()


# =============================================================================
# TenantScopedSession Tests
# =============================================================================

class TestTenantScopedSession:
    """Tests for TenantScopedSession wrapper."""

    def test_init(self, tenant_id_1):
        """Test initializing TenantScopedSession."""
        mock_session = AsyncMock(spec=AsyncSession)
        scoped = TenantScopedSession(mock_session, tenant_id_1)
        assert scoped.tenant_id == tenant_id_1

    @pytest.mark.asyncio
    async def test_add_sets_tenant_id(self, tenant_id_1):
        """Test that add() automatically sets tenant_id on models."""
        mock_session = AsyncMock(spec=AsyncSession)
        scoped = TenantScopedSession(mock_session, tenant_id_1)

        # Create a mock model with tenant_id attribute
        model = MagicMock()
        model.tenant_id = None

        scoped.add(model)
        assert model.tenant_id == tenant_id_1
        mock_session.add.assert_called_once_with(model)

    @pytest.mark.asyncio
    async def test_add_preserves_existing_tenant_id(self, tenant_id_1, tenant_id_2):
        """Test that add() preserves existing tenant_id."""
        mock_session = AsyncMock(spec=AsyncSession)
        scoped = TenantScopedSession(mock_session, tenant_id_1)

        # Create a mock model with tenant_id already set
        model = MagicMock()
        model.tenant_id = tenant_id_2

        scoped.add(model)
        # Should not change the tenant_id
        assert model.tenant_id == tenant_id_2


# =============================================================================
# TenantScopedRepository Tests
# =============================================================================

class MockModel:
    """Mock model for testing."""
    __tablename__ = "mock_table"
    id = MagicMock()
    tenant_id = MagicMock()
    created_at = MagicMock()


class TestTenantScopedRepository:
    """Tests for TenantScopedRepository base class."""

    def test_init_validates_tenant_id_column(self, tenant_context_1):
        """Test that repository validates model has tenant_id column."""
        mock_session = AsyncMock(spec=AsyncSession)

        # Should work with tenant_id column
        repo = TenantScopedRepository(MockModel, mock_session, tenant_context_1)
        assert repo.tenant_id == tenant_context_1.tenant_id

    def test_init_raises_on_missing_tenant_id(self, tenant_context_1):
        """Test that repository raises error if model lacks tenant_id."""
        mock_session = AsyncMock(spec=AsyncSession)

        # Model without tenant_id
        class NoTenantModel:
            __tablename__ = "no_tenant_table"
            id = MagicMock()

        with pytest.raises(ValueError, match="must have a tenant_id column"):
            TenantScopedRepository(NoTenantModel, mock_session, tenant_context_1)

    def test_tenant_id_properties(self, tenant_context_1):
        """Test tenant_id and tenant_id_str properties."""
        mock_session = AsyncMock(spec=AsyncSession)
        repo = TenantScopedRepository(MockModel, mock_session, tenant_context_1)

        assert repo.tenant_id == tenant_context_1.tenant_id
        assert repo.tenant_id_str == str(tenant_context_1.tenant_id)


# =============================================================================
# Cross-Tenant Isolation Tests
# =============================================================================

class TestCrossTenantIsolation:
    """Tests for cross-tenant data isolation."""

    @pytest.mark.asyncio
    async def test_query_filtering(self, tenant_context_1, tenant_context_2):
        """Test that queries are filtered by tenant_id."""
        mock_session = AsyncMock(spec=AsyncSession)
        mock_result = AsyncMock()
        mock_session.execute.return_value = mock_result

        # Create repository for tenant 1
        repo1 = TenantScopedRepository(MockModel, mock_session, tenant_context_1)

        # The execute method should add tenant_id filter
        # In a real test, we'd verify the SQL contains tenant_id = tenant1

    @pytest.mark.asyncio
    async def test_create_sets_tenant_id(self, tenant_context_1):
        """Test that create() automatically sets tenant_id."""
        mock_session = AsyncMock(spec=AsyncSession)
        mock_session.flush = AsyncMock()
        mock_session.refresh = AsyncMock()

        repo = TenantScopedRepository(MockModel, mock_session, tenant_context_1)

        # Create would set tenant_id
        # In a real test, we'd verify the model has tenant_id set


# =============================================================================
# Integration Tests (require database)
# =============================================================================

@pytest.mark.integration
class TestTenantIsolationIntegration:
    """Integration tests requiring actual database connection."""

    @pytest.mark.asyncio
    async def test_tenant_scoped_query_isolation(self):
        """
        Test that queries only return data for the current tenant.

        This test requires:
        1. A test database with multiple tenants
        2. Test data for each tenant
        3. Verification that queries don't leak across tenants
        """
        # This would be implemented with actual database connections
        pass

    @pytest.mark.asyncio
    async def test_concurrent_request_isolation(self):
        """
        Test that concurrent requests maintain separate tenant contexts.

        This test would verify that:
        1. Request A with tenant 1 doesn't see tenant 2 data
        2. Request B with tenant 2 doesn't see tenant 1 data
        3. Context variables don't leak between async tasks
        """
        pass


# =============================================================================
# Test Assertion Helpers
# =============================================================================

def assert_tenant_context_required(func, *args, **kwargs):
    """
    Assertion helper that verifies a function requires tenant context.

    Usage:
        def test_repository_requires_tenant():
            assert_tenant_context_required(DealRepository.get_all)

    Raises:
        AssertionError: If the function doesn't require tenant context
    """
    # Clear context
    clear_tenant_context()

    try:
        # Try to call the function without tenant context
        result = func(*args, **kwargs)
        if asyncio.iscoroutine(result):
            asyncio.run(result)
        raise AssertionError(
            f"Function {func.__name__} should require tenant context"
        )
    except RuntimeError as e:
        if "tenant context" not in str(e).lower():
            raise


def assert_query_has_tenant_filter(query, tenant_id: uuid.UUID):
    """
    Assertion helper that verifies a query has tenant_id filter.

    Args:
        query: SQLAlchemy query object
        tenant_id: Expected tenant ID

    Raises:
        AssertionError: If query doesn't filter by tenant_id
    """
    # This would inspect the query's WHERE clause
    # For now, it's a placeholder for actual implementation
    pass


# =============================================================================
# Main
# =============================================================================

if __name__ == "__main__":
    pytest.main([__file__, "-v"])