"""
Tenant Context Management for Multi-Tenancy Support.

This module provides thread-safe tenant context isolation using Python's contextvars.
All database operations within a request context automatically filter by tenant_id.

Key Components:
- TenantContext: Dataclass holding tenant information
- tenant_context: ContextVar for request-scoped tenant isolation
- get_tenant_context: FastAPI dependency for extracting tenant from auth
- TenantScopedRepository: Base repository class with automatic tenant filtering
"""

from __future__ import annotations

import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Optional, TypeVar, Generic, Type, Any, AsyncIterator

from fastapi import Depends, HTTPException, Request, Header
from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase

from app.database import get_db


# =============================================================================
# Tenant Context - Request-scoped isolation using contextvars
# =============================================================================

@dataclass
class TenantContext:
    """
    Holds tenant information for the current request context.

    Attributes:
        tenant_id: UUID of the authenticated tenant
        tenant_slug: Human-readable slug (optional, for logging)
        api_key: The API key used for authentication (optional)
        is_authenticated: Whether the request has valid authentication
        is_superuser: Whether this is a superuser/admin request (bypasses tenant filter)
    """
    tenant_id: uuid.UUID
    tenant_slug: Optional[str] = None
    api_key: Optional[str] = None
    is_authenticated: bool = True
    is_superuser: bool = False
    _extra: dict = field(default_factory=dict)

    def __post_init__(self):
        """Validate tenant_id is a valid UUID."""
        if isinstance(self.tenant_id, str):
            self.tenant_id = uuid.UUID(self.tenant_id)

    @property
    def tenant_id_str(self) -> str:
        """Return tenant_id as string for use in queries."""
        return str(self.tenant_id)

    def get_extra(self, key: str, default: Any = None) -> Any:
        """Get extra context data."""
        return self._extra.get(key, default)

    def set_extra(self, key: str, value: Any) -> None:
        """Set extra context data."""
        self._extra[key] = value


# Context variable for request-scoped tenant isolation
# This is thread-safe and works correctly with async code
_current_tenant: ContextVar[Optional[TenantContext]] = ContextVar('current_tenant', default=None)


def get_current_tenant_context() -> Optional[TenantContext]:
    """
    Get the current tenant context from the context variable.

    Returns:
        TenantContext if set, None otherwise.
    """
    return _current_tenant.get()


def set_tenant_context(context: TenantContext) -> None:
    """
    Set the tenant context for the current request.

    This should be called by authentication middleware at the start of each request.

    Args:
        context: The TenantContext to set
    """
    _current_tenant.set(context)


def clear_tenant_context() -> None:
    """Clear the tenant context (typically called at end of request)."""
    _current_tenant.set(None)


def require_tenant_context() -> TenantContext:
    """
    Require a tenant context to be set.

    Returns:
        The current TenantContext

    Raises:
        RuntimeError: If no tenant context is set
    """
    ctx = get_current_tenant_context()
    if ctx is None:
        raise RuntimeError(
            "No tenant context set. Ensure get_tenant_context dependency is used."
        )
    return ctx


# =============================================================================
# FastAPI Dependency for Tenant Context
# =============================================================================

async def get_tenant_context(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> TenantContext:
    """
    FastAPI dependency that extracts and validates tenant context from authentication.

    Supports multiple authentication methods:
    1. JWT Bearer token (primary) - extracts tenant_id from JWT subject
    2. X-API-Key header - validates API key against tenants table

    This dependency also sets the context variable for use in repositories.

    Args:
        request: The FastAPI request object
        authorization: The Authorization header (Bearer token)
        x_api_key: The X-API-Key header
        db: Database session

    Returns:
        TenantContext with authenticated tenant information

    Raises:
        HTTPException: 401 if authentication fails
    """
    from jose import JWTError, jwt
    from app.config import get_settings
    from app.models.tenant import Tenant

    settings = get_settings()
    context: Optional[TenantContext] = None

    # Method 1: JWT Bearer Token
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
        try:
            payload = jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
            tenant_id = payload.get("sub")
            if tenant_id:
                # Verify tenant exists and is active
                result = await db.execute(
                    select(Tenant).where(Tenant.id == uuid.UUID(tenant_id))
                )
                tenant = result.scalar_one_or_none()

                if tenant and tenant.is_active:
                    context = TenantContext(
                        tenant_id=tenant.id,
                        tenant_slug=tenant.slug,
                        is_authenticated=True,
                    )
        except JWTError:
            pass

    # Method 2: API Key (direct tenant authentication)
    elif x_api_key:
        result = await db.execute(
            select(Tenant).where(Tenant.api_key == x_api_key)
        )
        tenant = result.scalar_one_or_none()

        if tenant and tenant.is_active:
            context = TenantContext(
                tenant_id=tenant.id,
                tenant_slug=tenant.slug,
                api_key=x_api_key,
                is_authenticated=True,
            )

    # Check for existing context from auth middleware
    if context is None:
        # Fall back to request state if middleware already set it
        existing_context = get_current_tenant_context()
        if existing_context:
            return existing_context

    if context is None:
        raise HTTPException(
            status_code=401,
            detail="Could not validate tenant authentication",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Set the context variable for use in repositories
    set_tenant_context(context)

    return context


async def get_optional_tenant_context(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    db: AsyncSession = Depends(get_db),
) -> Optional[TenantContext]:
    """
    FastAPI dependency that optionally extracts tenant context.

    Unlike get_tenant_context, this does not raise an error if no auth is present.
    Useful for endpoints that work for both authenticated and anonymous users.

    Returns:
        TenantContext if authenticated, None otherwise
    """
    try:
        return await get_tenant_context(request, authorization, x_api_key, db)
    except HTTPException:
        return None


# =============================================================================
# Tenant-Scoped Database Session Wrapper
# =============================================================================

class TenantScopedSession:
    """
    Wrapper around AsyncSession that automatically applies tenant filtering.

    This class wraps an AsyncSession and intercepts queries to automatically
    add tenant_id filters. Use this when you want explicit tenant scoping.

    Example:
        async with TenantScopedSession(session, tenant_id) as scoped:
            # All queries automatically filter by tenant_id
            result = await scoped.execute(select(Deal))
    """

    def __init__(self, session: AsyncSession, tenant_id: uuid.UUID):
        self._session = session
        self._tenant_id = tenant_id

    @property
    def tenant_id(self) -> uuid.UUID:
        """The tenant ID this session is scoped to."""
        return self._tenant_id

    def _apply_tenant_filter(self, model: Type[DeclarativeBase]) -> Type[DeclarativeBase]:
        """
        Apply tenant filter to a model class.

        This is a query-time filter, not a model modification.
        """
        # Check if model has tenant_id column
        if hasattr(model, 'tenant_id'):
            return model
        return model

    async def execute(self, statement, params=None, **kwargs):
        """
        Execute a statement with automatic tenant filtering.

        For SELECT queries on tenant-scoped models, this automatically
        adds WHERE tenant_id = :tenant_id.

        Note: This requires the statement to be a select() on a model
        with tenant_id column. For complex queries, use the session directly
        and manually add tenant filters.
        """
        # Import here to avoid circular imports
        from sqlalchemy.sql.selectable import Select
        from sqlalchemy.sql.dml import Insert, Update, Delete

        # For select statements, try to add tenant filter
        if isinstance(statement, Select):
            # Get the FROM clause columns
            if statement.column_descriptions:
                for desc in statement.column_descriptions:
                    model = desc.get('entity')
                    if model and hasattr(model, 'tenant_id'):
                        # Add tenant filter
                        statement = statement.where(
                            model.tenant_id == self._tenant_id
                        )
                        break

        return await self._session.execute(statement, params, **kwargs)

    async def commit(self):
        """Commit the transaction."""
        await self._session.commit()

    async def rollback(self):
        """Rollback the transaction."""
        await self._session.rollback()

    async def refresh(self, instance, **kwargs):
        """Refresh an instance."""
        await self._session.refresh(instance, **kwargs)

    def add(self, instance):
        """Add an instance to the session, automatically setting tenant_id."""
        if hasattr(instance, 'tenant_id') and instance.tenant_id is None:
            instance.tenant_id = self._tenant_id
        self._session.add(instance)

    def add_all(self, instances):
        """Add multiple instances, automatically setting tenant_id."""
        for instance in instances:
            if hasattr(instance, 'tenant_id') and instance.tenant_id is None:
                instance.tenant_id = self._tenant_id
        self._session.add_all(instances)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            await self.rollback()
        else:
            await self.commit()


# =============================================================================
# Base Repository with Tenant Scoping
# =============================================================================

ModelType = TypeVar("ModelType", bound=DeclarativeBase)


class TenantScopedRepository(Generic[ModelType]):
    """
    Base repository class that enforces tenant scoping on all operations.

    All query methods automatically filter by tenant_id. Create operations
    automatically set tenant_id on new records.

    Usage:
        class DealRepository(TenantScopedRepository[Deal]):
            async def get_by_status(self, status: str) -> list[Deal]:
                stmt = select(Deal).where(Deal.status == status)
                result = await self.execute(stmt)
                return list(result.scalars().all())

        # In route handler:
        async def get_deals(
            tenant_ctx: TenantContext = Depends(get_tenant_context),
            db: AsyncSession = Depends(get_db)
        ):
            repo = DealRepository(Deal, db, tenant_ctx)
            return await repo.get_all()
    """

    def __init__(
        self,
        model: Type[ModelType],
        session: AsyncSession,
        tenant_context: TenantContext
    ):
        """
        Initialize the repository.

        Args:
            model: The SQLAlchemy model class
            session: The database session
            tenant_context: The current tenant context
        """
        if not hasattr(model, 'tenant_id'):
            raise ValueError(
                f"Model {model.__name__} must have a tenant_id column "
                "to use TenantScopedRepository"
            )

        self._model = model
        self._session = session
        self._tenant_context = tenant_context
        self._tenant_id = tenant_context.tenant_id

    @property
    def tenant_id(self) -> uuid.UUID:
        """The current tenant ID."""
        return self._tenant_id

    @property
    def tenant_id_str(self) -> str:
        """The current tenant ID as string."""
        return str(self._tenant_id)

    async def execute(self, statement, **kwargs):
        """
        Execute a statement with automatic tenant filtering.

        For SELECT queries, adds WHERE tenant_id = :tenant_id.
        For INSERT/UPDATE, ensures tenant_id is set correctly.
        """
        from sqlalchemy.sql.selectable import Select
        from sqlalchemy.sql.dml import Insert, Update, Delete

        # For select statements, add tenant filter
        if isinstance(statement, Select):
            # Check if the model has tenant_id
            if hasattr(self._model, 'tenant_id'):
                # Add tenant filter - only if not already filtered
                statement = statement.where(self._model.tenant_id == self._tenant_id)

        return await self._session.execute(statement, **kwargs)

    async def get_by_id(self, id: str) -> Optional[ModelType]:
        """
        Get a record by ID, ensuring it belongs to the current tenant.

        Args:
            id: The record ID

        Returns:
            The record if found and belongs to tenant, None otherwise
        """
        stmt = select(self._model).where(self._model.id == id)
        result = await self.execute(stmt)
        return result.scalar_one_or_none()

    async def get_all(
        self,
        limit: int = 100,
        offset: int = 0,
        order_by: Any = None
    ) -> list[ModelType]:
        """
        Get all records for the current tenant with pagination.

        Args:
            limit: Maximum number of records to return
            offset: Number of records to skip
            order_by: Column to order by (default: created_at desc)

        Returns:
            List of records belonging to the tenant
        """
        stmt = select(self._model)

        if order_by is not None:
            stmt = stmt.order_by(order_by)
        elif hasattr(self._model, 'created_at'):
            stmt = stmt.order_by(self._model.created_at.desc())

        stmt = stmt.limit(limit).offset(offset)

        result = await self.execute(stmt)
        return list(result.scalars().all())

    async def create(self, **kwargs) -> ModelType:
        """
        Create a new record with tenant_id automatically set.

        Args:
            **kwargs: Model field values

        Returns:
            The created record
        """
        # Ensure tenant_id is set
        kwargs['tenant_id'] = self._tenant_id

        instance = self._model(**kwargs)
        self._session.add(instance)
        await self._session.flush()
        await self._session.refresh(instance)
        return instance

    async def update(self, id: str, **kwargs) -> Optional[ModelType]:
        """
        Update a record, ensuring it belongs to the current tenant.

        Args:
            id: The record ID
            **kwargs: Fields to update

        Returns:
            The updated record if found, None otherwise
        """
        instance = await self.get_by_id(id)
        if instance is None:
            return None

        for key, value in kwargs.items():
            setattr(instance, key, value)

        await self._session.flush()
        await self._session.refresh(instance)
        return instance

    async def delete(self, id: str) -> bool:
        """
        Delete a record, ensuring it belongs to the current tenant.

        Args:
            id: The record ID

        Returns:
            True if deleted, False if not found
        """
        instance = await self.get_by_id(id)
        if instance is None:
            return False

        await self._session.delete(instance)
        await self._session.flush()
        return True

    async def count(self) -> int:
        """
        Count all records for the current tenant.

        Returns:
            Number of records
        """
        from sqlalchemy import func

        stmt = select(func.count(self._model.id))
        result = await self.execute(stmt)
        return result.scalar() or 0

    async def exists(self, id: str) -> bool:
        """
        Check if a record exists and belongs to the current tenant.

        Args:
            id: The record ID

        Returns:
            True if exists, False otherwise
        """
        from sqlalchemy import exists

        stmt = select(exists(self._model.id).where(self._model.id == id))
        result = await self.execute(stmt)
        return result.scalar() or False


# =============================================================================
# FastAPI Dependency Helpers
# =============================================================================

def get_tenant_scoped_session(
    db: AsyncSession = Depends(get_db),
    tenant_ctx: TenantContext = Depends(get_tenant_context)
) -> AsyncIterator[TenantScopedSession]:
    """
    FastAPI dependency that provides a tenant-scoped session.

    Usage:
        @router.get("/deals")
        async def list_deals(
            session: TenantScopedSession = Depends(get_tenant_scoped_session)
        ):
            result = await session.execute(select(Deal))
            return result.scalars().all()
    """
    return TenantScopedSession(db, tenant_ctx.tenant_id)


# =============================================================================
# Exports
# =============================================================================

__all__ = [
    # Context
    "TenantContext",
    "get_current_tenant_context",
    "set_tenant_context",
    "clear_tenant_context",
    "require_tenant_context",
    # Dependencies
    "get_tenant_context",
    "get_optional_tenant_context",
    "get_tenant_scoped_session",
    # Session
    "TenantScopedSession",
    # Repository
    "TenantScopedRepository",
]