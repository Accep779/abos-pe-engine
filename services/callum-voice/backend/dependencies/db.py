#!/usr/bin/env python3
"""
Database session dependency
"""
from typing import AsyncGenerator
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession


from database import AsyncSessionLocal, redis_client
import redis.asyncio as redis


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for getting async database sessions."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def get_redis() -> AsyncGenerator[redis.Redis, None]:
    """Dependency for getting async redis client."""
    yield redis_client


# Alias for compatibility
get_db = get_db_session
