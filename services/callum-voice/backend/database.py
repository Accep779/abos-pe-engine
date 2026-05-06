#!/usr/bin/env python3
"""
Database configuration with PostgreSQL and async SQLAlchemy
Multi-tenant support with row-level security
"""
import os
from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from sqlalchemy import event
import redis.asyncio as redis

# Database URL from environment
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://user:password@localhost:5432/sales_agent"
)

# Robust URL conversion for asyncpg
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+asyncpg://", 1)
elif DATABASE_URL.startswith("postgresql://") and "asyncpg" not in DATABASE_URL:
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

# Neon and some other providers add ?sslmode=require which asyncpg doesn't like in the string
if "?" in DATABASE_URL:
    base_url, query = DATABASE_URL.split("?", 1)
    # Strip parameters that asyncpg handles via connect_args
    params = query.split("&")
    filtered_params = [p for p in params if not p.startswith(("sslmode=", "channel_binding="))]
    if filtered_params:
        DATABASE_URL = f"{base_url}?{'&'.join(filtered_params)}"
    else:
        DATABASE_URL = base_url

# Engine configuration
connect_args = {}
if "sslmode=require" in os.getenv("DATABASE_URL", "") or ".neon.tech" in DATABASE_URL:
    connect_args["ssl"] = True

# Create async engine with database-specific options
if "sqlite" in DATABASE_URL:
    engine = create_async_engine(
        DATABASE_URL,
        echo=os.getenv("SQL_ECHO", "false").lower() == "true",
        pool_pre_ping=True,
    )
else:
    engine = create_async_engine(
        DATABASE_URL,
        echo=os.getenv("SQL_ECHO", "false").lower() == "true",
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
        connect_args=connect_args
    )

# Async session factory
AsyncSessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)

# Base for models
Base = declarative_base()

# Redis configuration
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
redis_client = redis.from_url(REDIS_URL, decode_responses=True)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for getting async database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Initialize database tables."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def close_db():
    """Close database connections."""
    await engine.dispose()
    await redis_client.close()


# Tenant context is now managed via tenant_context.py module
# Use TenantContext, set_tenant_context, get_tenant_context from tenant_context
# This provides thread-safe, async-compatible context isolation
#
# Legacy function shims for backwards compatibility:
def set_tenant_context_legacy(tenant_id: str):
    """Legacy shim - use tenant_context.set_tenant_context instead."""
    from tenant_context import TenantContext, set_tenant_context as _set_ctx
    import uuid
    _set_ctx(TenantContext(tenant_id=uuid.UUID(tenant_id)))


def get_tenant_context_legacy() -> str | None:
    """Legacy shim - use tenant_context.get_tenant_context instead."""
    from tenant_context import get_current_tenant_context
    ctx = get_current_tenant_context()
    return str(ctx.tenant_id) if ctx else None


def clear_tenant_context_legacy():
    """Legacy shim - use tenant_context.clear_tenant_context instead."""
    from tenant_context import clear_tenant_context
    clear_tenant_context()
