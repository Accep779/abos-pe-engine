from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from config import settings

# Async Engine (Main App)
# Production Pooling
engine = create_async_engine(
    settings.DATABASE_URL, 
    echo=False,
    pool_size=20,
    max_overflow=10,
    pool_pre_ping=True
)
async_session_maker = async_sessionmaker(engine, expire_on_commit=False)

# Sync Engine (Celery / Legacy Tasks)
# Remove +asyncpg from URL for sync driver (e.g. psycopg2)
# Handle sync driver compatibility (asyncpg uses ssl=, psycopg2 uses sslmode=)
SYNC_DATABASE_URL = settings.DATABASE_URL.replace("+asyncpg", "").replace("?ssl=", "?sslmode=").replace("&ssl=", "&sslmode=")
sync_engine = create_engine(SYNC_DATABASE_URL, echo=False)
sync_session_maker = sessionmaker(autocommit=False, autoflush=False, bind=sync_engine)

# Aliases for compatibility
SessionLocal = sync_session_maker
async_session = async_session_maker

class Base(DeclarativeBase):
    pass

async def get_db():
    async with async_session_maker() as session:
        try:
            yield session
        finally:
            await session.close()

# Alias for compatibility with some routers
get_async_db = get_db
