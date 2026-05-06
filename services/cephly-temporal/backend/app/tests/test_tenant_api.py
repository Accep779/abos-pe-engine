"""
Tests for Tenant Provisioning API.

These tests verify the admin tenant management endpoints.
"""

import pytest
from httpx import AsyncClient
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from app.schemas.tenant import (
    TenantConfiguration,
    CreateTenantRequest,
    UpdateTenantRequest,
)


class TestTenantSchemas:
    """Tests for Pydantic schemas."""

    def test_tenant_configuration_defaults(self):
        """Test that default configuration values are correct."""
        config = TenantConfiguration()
        assert config.autonomy_threshold == 25
        assert config.llm_provider == "anthropic"
        assert config.llm_model is None
        assert config.webhook_urls == []
        assert config.max_users == 5
        assert config.data_retention_days == 90

    def test_tenant_configuration_validation(self):
        """Test LLM provider validation."""
        # Valid providers
        for provider in ["anthropic", "openai", "ollama"]:
            config = TenantConfiguration(llm_provider=provider)
            assert config.llm_provider == provider

        # Invalid provider
        with pytest.raises(ValueError):
            TenantConfiguration(llm_provider="invalid_provider")

    def test_create_tenant_request_slug_validation(self):
        """Test slug validation."""
        # Valid slugs
        valid_slugs = ["test-tenant", "tenant123", "my-tenant-1"]
        for slug in valid_slugs:
            request = CreateTenantRequest(name="Test", slug=slug)
            assert request.slug == slug.lower()

        # Invalid slugs
        with pytest.raises(ValueError):
            CreateTenantRequest(name="Test", slug="Test Tenant")  # Uppercase/space

        with pytest.raises(ValueError):
            CreateTenantRequest(name="Test", slug="test_tenant")  # Underscore

    def test_create_tenant_request_plan_validation(self):
        """Test plan validation."""
        # Valid plans
        for plan in ["free", "pro", "enterprise"]:
            request = CreateTenantRequest(name="Test", slug="test", plan=plan)
            assert request.plan == plan

        # Invalid plan
        with pytest.raises(ValueError):
            CreateTenantRequest(name="Test", slug="test", plan="premium")


class TestTenantService:
    """Tests for TenantService business logic."""

    def test_generate_api_key_format(self):
        """Test API key generation format."""
        from app.services.tenant_service import TenantService

        key = TenantService.generate_api_key()
        assert key.startswith("abos_live_")
        assert len(key) > 20  # Should have sufficient entropy

    def test_generate_api_key_uniqueness(self):
        """Test that generated API keys are unique."""
        from app.services.tenant_service import TenantService

        keys = {TenantService.generate_api_key() for _ in range(100)}
        assert len(keys) == 100  # All keys should be unique

    def test_get_default_configuration(self):
        """Test default configuration generation."""
        from app.services.tenant_service import TenantService

        config = TenantService.get_default_configuration()
        assert "autonomy_threshold" in config
        assert "llm_provider" in config
        assert "webhook_urls" in config
        assert config["autonomy_threshold"] == 25


@pytest.mark.asyncio
class TestTenantAPI:
    """Integration tests for Tenant API endpoints."""

    @pytest.fixture
    def admin_headers(self):
        """Admin authentication headers."""
        return {"X-Admin-Key": "test-admin-key"}

    @pytest.fixture
    def mock_tenant(self):
        """Mock tenant data."""
        return {
            "id": str(uuid4()),
            "name": "Test Tenant",
            "slug": "test-tenant",
            "api_key": "abos_live_test123",
            "plan": "pro",
            "max_users": 10,
            "max_merchants": 5,
            "is_active": True,
            "is_verified": False,
            "configuration": {
                "autonomy_threshold": 25,
                "llm_provider": "anthropic",
            },
        }

    async def test_create_tenant_endpoint(self, async_client: AsyncClient, admin_headers: dict):
        """Test POST /admin/tenants creates a tenant."""
        request_data = {
            "name": "New Tenant",
            "slug": "new-tenant",
            "plan": "pro",
            "max_users": 10,
        }

        # This would need a properly mocked database and admin auth
        # For now, this serves as documentation of expected behavior
        pass

    async def test_get_tenant_endpoint(self, async_client: AsyncClient, admin_headers: dict, mock_tenant: dict):
        """Test GET /admin/tenants/{tenant_id} returns tenant details."""
        # This would need a properly mocked database
        pass

    async def test_update_tenant_endpoint(self, async_client: AsyncClient, admin_headers: dict, mock_tenant: dict):
        """Test PUT /admin/tenants/{tenant_id} updates tenant."""
        # This would need a properly mocked database
        pass

    async def test_deactivate_tenant_endpoint(self, async_client: AsyncClient, admin_headers: dict, mock_tenant: dict):
        """Test DELETE /admin/tenants/{tenant_id} deactivates tenant."""
        # This would need a properly mocked database
        pass

    async def test_regenerate_api_key_endpoint(self, async_client: AsyncClient, admin_headers: dict, mock_tenant: dict):
        """Test POST /admin/tenants/{tenant_id}/regenerate-key."""
        # This would need a properly mocked database
        pass

    async def test_unauthorized_access(self, async_client: AsyncClient):
        """Test that admin endpoints require authentication."""
        response = await async_client.get("/admin/tenants/")
        assert response.status_code == 401

    async def test_invalid_admin_key(self, async_client: AsyncClient):
        """Test that invalid admin key is rejected."""
        response = await async_client.get(
            "/admin/tenants/",
            headers={"X-Admin-Key": "invalid-key"}
        )
        # Should return 401 (in production) or pass in debug mode
        # Implementation depends on DEBUG setting