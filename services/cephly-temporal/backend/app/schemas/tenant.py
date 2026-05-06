"""
Pydantic Schemas for Tenant Provisioning API.

These schemas define the request/response models for tenant management operations.
"""

from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, field_validator
import re


class TenantConfiguration(BaseModel):
    """Tenant-specific configuration settings."""

    autonomy_threshold: int = Field(
        default=25,
        ge=1,
        le=100,
        description="Threshold for autonomous agent actions (1-100)"
    )
    llm_provider: str = Field(
        default="anthropic",
        description="Preferred LLM provider (anthropic, openai, ollama)"
    )
    llm_model: Optional[str] = Field(
        default=None,
        description="Preferred LLM model override"
    )
    webhook_urls: List[str] = Field(
        default_factory=list,
        description="Webhook URLs for notifications"
    )
    max_users: int = Field(
        default=5,
        ge=1,
        description="Maximum number of users allowed"
    )
    data_retention_days: int = Field(
        default=90,
        ge=1,
        le=365,
        description="Data retention period in days"
    )

    @field_validator("llm_provider")
    @classmethod
    def validate_llm_provider(cls, v: str) -> str:
        allowed = {"anthropic", "openai", "ollama"}
        if v.lower() not in allowed:
            raise ValueError(f"llm_provider must be one of: {allowed}")
        return v.lower()


class CreateTenantRequest(BaseModel):
    """Request body for creating a new tenant."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=255,
        description="Human-readable tenant name"
    )
    slug: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="URL-friendly identifier"
    )
    plan: str = Field(
        default="free",
        description="Subscription plan (free, pro, enterprise)"
    )
    max_users: int = Field(
        default=5,
        ge=1,
        description="Maximum number of users"
    )
    max_merchants: int = Field(
        default=1,
        ge=1,
        description="Maximum number of merchants"
    )
    configuration: Optional[TenantConfiguration] = Field(
        default=None,
        description="Tenant configuration settings"
    )

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        if not re.match(r"^[a-z0-9-]+$", v):
            raise ValueError("slug must contain only lowercase letters, numbers, and hyphens")
        return v.lower()

    @field_validator("plan")
    @classmethod
    def validate_plan(cls, v: str) -> str:
        allowed = {"free", "pro", "enterprise"}
        if v.lower() not in allowed:
            raise ValueError(f"plan must be one of: {allowed}")
        return v.lower()


class UpdateTenantRequest(BaseModel):
    """Request body for updating tenant configuration."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=255,
        description="Human-readable tenant name"
    )
    plan: Optional[str] = Field(
        default=None,
        description="Subscription plan (free, pro, enterprise)"
    )
    max_users: Optional[int] = Field(
        default=None,
        ge=1,
        description="Maximum number of users"
    )
    max_merchants: Optional[int] = Field(
        default=None,
        ge=1,
        description="Maximum number of merchants"
    )
    configuration: Optional[TenantConfiguration] = Field(
        default=None,
        description="Tenant configuration settings"
    )
    is_active: Optional[bool] = Field(
        default=None,
        description="Whether the tenant is active"
    )
    is_verified: Optional[bool] = Field(
        default=None,
        description="Whether the tenant has been verified"
    )

    @field_validator("plan")
    @classmethod
    def validate_plan(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        allowed = {"free", "pro", "enterprise"}
        if v.lower() not in allowed:
            raise ValueError(f"plan must be one of: {allowed}")
        return v.lower()


class TenantResponse(BaseModel):
    """Response model for tenant operations."""

    id: str
    name: str
    slug: str
    api_key: str
    plan: str
    max_users: int
    max_merchants: int
    is_active: bool
    is_verified: bool
    configuration: dict
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TenantSummaryResponse(BaseModel):
    """Summary response without sensitive data."""

    id: str
    name: str
    slug: str
    plan: str
    is_active: bool
    is_verified: bool
    created_at: datetime

    class Config:
        from_attributes = True


class TenantUsageMetrics(BaseModel):
    """Usage metrics for a tenant."""

    total_users: int = 0
    total_merchants: int = 0
    total_deals: int = 0
    total_llm_calls: int = 0
    total_llm_spend_usd: float = 0.0
    storage_used_mb: float = 0.0


class TenantDetailResponse(BaseModel):
    """Detailed response with usage metrics."""

    tenant: TenantResponse
    usage: TenantUsageMetrics


class TenantListResponse(BaseModel):
    """Paginated list of tenants."""

    tenants: List[TenantSummaryResponse]
    total: int
    offset: int
    limit: int


class APIKeyResponse(BaseModel):
    """Response for API key operations."""

    tenant_id: str
    api_key: str
    message: str = "API key generated successfully"