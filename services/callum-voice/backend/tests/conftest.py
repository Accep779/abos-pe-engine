"""
Pytest configuration and test fixtures for backend tests.

Features:
- Tenant isolation fixtures
- Database rollback per test
- JWT token fixtures
- Async database session support
"""
import os
import sys

# Set test environment variables BEFORE any imports
os.environ["ENV"] = "test"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["REDIS_URL"] = "redis://localhost:6379/1"  # Use DB 1 for tests
os.environ["JWT_SECRET"] = "test-secret-key-very-long-for-testing-purposes-only"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
os.environ["REFRESH_TOKEN_EXPIRE_DAYS"] = "7"
os.environ["TOKEN_ENCRYPTION_KEY"] = "fndhZcvPzdHbxhjQbpWZxwAICg9D5PqUJc0mungPvxE="

# Test database engine - use a file-based SQLite for testing to share data across sessions
# Use absolute path to ensure the database is created in the backend directory
# Use unique DB name to avoid file locking issues from previous runs
import uuid
test_db_id = str(uuid.uuid4())[:8]
TEST_DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), f"test_{test_db_id}.db")
TEST_DB_URL = f"sqlite+aiosqlite:///{TEST_DB_PATH}"

# Set DATABASE_URL BEFORE importing database module
os.environ["DATABASE_URL"] = TEST_DB_URL

# Now we can do other imports
import uuid
import pytest
import pytest_asyncio
from datetime import datetime, timedelta
from typing import AsyncGenerator, Generator, Dict, Any
from httpx import AsyncClient

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import select, delete
from fastapi import FastAPI

from database import Base, get_db
from main import app as fastapi_app
from models.organization import Organization, User, OrganizationInvite
from models.lead import Lead, LeadNote, LeadActivity
from models.call import Call, CallTranscript
from models.campaign import Campaign

from auth.password import hash_password
from auth.jwt import create_access_token, create_refresh_token

test_engine = create_async_engine(
    TEST_DB_URL,
    echo=False,
    connect_args={"check_same_thread": False},
)

TestSessionLocal = async_sessionmaker(
    test_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


# ============= Database Fixtures =============

@pytest_asyncio.fixture(scope="session")
async def db_engine():
    """Create test database engine and tables."""
    # Create tables
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield test_engine
    # Cleanup after all tests
    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await test_engine.dispose()
    # Remove test db file (with retry for Windows file locking)
    import time
    for _ in range(5):
        try:
            if os.path.exists(TEST_DB_PATH):
                os.remove(TEST_DB_PATH)
            break
        except PermissionError:
            time.sleep(0.1)


@pytest_asyncio.fixture
async def db_session(db_engine) -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh database session for each test with automatic rollback."""
    async with TestSessionLocal() as session:
        yield session
        # Rollback after test to isolate tests
        await session.rollback()
        await session.close()


# ============= Tenant Fixtures =============

@pytest_asyncio.fixture
async def test_organization(db_session: AsyncSession) -> Organization:
    """Create a test organization."""
    org = Organization(
        id=str(uuid.uuid4()),
        name="Test Organization",
        slug="test-org",
        plan="free",
        timezone="UTC",
        locale="en",
        currency="USD",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(org)
    await db_session.commit()
    await db_session.refresh(org)
    return org


@pytest_asyncio.fixture
async def test_organization_2(db_session: AsyncSession) -> Organization:
    """Create a second test organization for isolation tests."""
    org = Organization(
        id=str(uuid.uuid4()),
        name="Test Organization 2",
        slug="test-org-2",
        plan="free",
        timezone="UTC",
        locale="en",
        currency="USD",
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(org)
    await db_session.commit()
    await db_session.refresh(org)
    return org


# ============= User Fixtures =============

@pytest_asyncio.fixture
async def test_user(
    db_session: AsyncSession,
    test_organization: Organization
) -> User:
    """Create a test user."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        email="test@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Test",
        last_name="User",
        role="member",
        is_active=True,
        is_verified=True,
        failed_login_attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def test_admin_user(
    db_session: AsyncSession,
    test_organization: Organization
) -> User:
    """Create a test admin user."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        email="admin@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Admin",
        last_name="User",
        role="admin",
        is_active=True,
        is_verified=True,
        failed_login_attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def test_owner(
    db_session: AsyncSession,
    test_organization: Organization
) -> User:
    """Create a test organization owner."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        email="owner@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Owner",
        last_name="User",
        role="owner",
        is_active=True,
        is_verified=True,
        failed_login_attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def user_other_org(
    db_session: AsyncSession,
    test_organization_2: Organization
) -> User:
    """Create a user in a different organization for isolation tests."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization_2.id,
        email="other@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Other",
        last_name="User",
        role="member",
        is_active=True,
        is_verified=True,
        failed_login_attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def locked_user(
    db_session: AsyncSession,
    test_organization: Organization
) -> User:
    """Create a locked test user."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        email="locked@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Locked",
        last_name="User",
        role="member",
        is_active=True,
        is_verified=True,
        failed_login_attempts=5,
        locked_until=datetime.utcnow() + timedelta(minutes=30),
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture
async def inactive_user(
    db_session: AsyncSession,
    test_organization: Organization
) -> User:
    """Create an inactive test user."""
    user = User(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        email="inactive@example.com",
        hashed_password=hash_password("TestPassword123!"),
        first_name="Inactive",
        last_name="User",
        role="member",
        is_active=False,
        is_verified=True,
        failed_login_attempts=0,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


# ============= Token Fixtures =============

@pytest_asyncio.fixture
def access_token(test_user: User) -> str:
    """Generate an access token for test user."""
    return create_access_token(
        user_id=test_user.id,
        email=test_user.email,
        organization_id=test_user.organization_id,
        roles=[test_user.role]
    )


@pytest_asyncio.fixture
def admin_access_token(test_admin_user: User) -> str:
    """Generate an access token for admin user."""
    return create_access_token(
        user_id=test_admin_user.id,
        email=test_admin_user.email,
        organization_id=test_admin_user.organization_id,
        roles=[test_admin_user.role]
    )


@pytest_asyncio.fixture
def owner_access_token(test_owner: User) -> str:
    """Generate an access token for owner user."""
    return create_access_token(
        user_id=test_owner.id,
        email=test_owner.email,
        organization_id=test_owner.organization_id,
        roles=[test_owner.role]
    )


@pytest_asyncio.fixture
def other_org_token(user_other_org: User) -> str:
    """Generate an access token for user in other organization."""
    return create_access_token(
        user_id=user_other_org.id,
        email=user_other_org.email,
        organization_id=user_other_org.organization_id,
        roles=[user_other_org.role]
    )


@pytest_asyncio.fixture
def expired_token(test_user: User) -> str:
    """Generate an expired access token."""
    # Create token that expired 1 hour ago
    # Create token that expired 1 hour ago
    from auth.jwt import create_access_token
    return create_access_token(
        user_id=test_user.id,
        email=test_user.email,
        organization_id=test_user.organization_id,
        roles=[test_user.role],
        expires_delta=timedelta(hours=-1)
    )


# ============= Lead Fixtures =============

@pytest_asyncio.fixture
async def test_lead(
    db_session: AsyncSession,
    test_organization: Organization,
    test_user: User
) -> Lead:
    """Create a test lead."""
    lead = Lead(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        name="Test Lead",
        phone="+1234567890",
        email="lead@example.com",
        company="Test Company",
        title="CEO",
        source="outbound",
        status="new",
        score=50,
        temperature="warm",
        assigned_to=test_user.id,
        custom_fields={},
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return lead


@pytest_asyncio.fixture
async def test_lead_other_org(
    db_session: AsyncSession,
    test_organization_2: Organization
) -> Lead:
    """Create a lead in another organization for isolation tests."""
    lead = Lead(
        id=str(uuid.uuid4()),
        organization_id=test_organization_2.id,
        name="Other Org Lead",
        phone="+0987654321",
        email="other-lead@example.com",
        company="Other Company",
        source="outbound",
        status="new",
        score=50,
        temperature="warm",
        custom_fields={},
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db_session.add(lead)
    await db_session.commit()
    await db_session.refresh(lead)
    return lead


@pytest_asyncio.fixture
async def multiple_leads(
    db_session: AsyncSession,
    test_organization: Organization
) -> list[Lead]:
    """Create multiple leads for testing."""
    leads = []
    for i in range(5):
        lead = Lead(
            id=str(uuid.uuid4()),
            organization_id=test_organization.id,
            name=f"Lead {i}",
            phone=f"+123456789{i}",
            email=f"lead{i}@example.com",
            company=f"Company {i}",
            source="outbound" if i % 2 == 0 else "inbound",
            status=["new", "contacted", "qualified", "lost", "won"][i],
            score=i * 20,
            temperature=["cold", "cold", "warm", "warm", "hot"][i],
            custom_fields={},
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db_session.add(lead)
        leads.append(lead)
    await db_session.commit()
    for lead in leads:
        await db_session.refresh(lead)
    return leads


# ============= API Client Fixtures =============

@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Create an async test client."""
    from httpx import ASGITransport

    async def override_get_db():
        yield db_session

    # Override the dependency
    fastapi_app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=fastapi_app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        yield ac

    # Clear overrides after test
    fastapi_app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def authorized_client(
    client: AsyncClient,
    access_token: str
) -> AsyncClient:
    """Create an authorized async test client."""
    client.headers["Authorization"] = f"Bearer {access_token}"
    return client


@pytest_asyncio.fixture
async def admin_client(
    client: AsyncClient,
    admin_access_token: str
) -> AsyncClient:
    """Create an authorized admin async test client."""
    client.headers["Authorization"] = f"Bearer {admin_access_token}"
    return client


@pytest_asyncio.fixture
async def owner_client(
    client: AsyncClient,
    owner_access_token: str
) -> AsyncClient:
    """Create an authorized owner async test client."""
    client.headers["Authorization"] = f"Bearer {owner_access_token}"
    return client


# ============= Utility Fixtures =============

@pytest.fixture
def sample_webhook_payload() -> Dict[str, Any]:
    """Sample Twilio webhook payload."""
    return {
        "CallSid": "CA1234567890abcdef",
        "AccountSid": "AC1234567890abcdef",
        "From": "+1234567890",
        "To": "+0987654321",
        "CallStatus": "completed",
        "CallDuration": "120",
        "RecordingUrl": "https://api.twilio.com/recording.mp3",
        "RecordingSid": "RE1234567890abcdef",
    }


@pytest.fixture
def valid_passwords() -> list[str]:
    """List of valid passwords for testing."""
    return [
        "StrongPass123!",
        "MyP@ssw0rd2024",
        "C0mpl3x!Pass",
        "P@ssw0rd#Secure",
    ]


@pytest.fixture
def invalid_passwords() -> list[str]:
    """List of invalid passwords for testing."""
    return [
        "short",
        "nouppercase123!",
        "NOLOWERCASE123!",
        "NoSpecial123",
        "NoNumbers!@#",
        " ",
        "",
    ]


# ============= Cleanup Fixtures =============

@pytest_asyncio.fixture(autouse=True)
async def cleanup_db(db_session: AsyncSession):
    """Clean up database after each test."""
    yield
    # Clean up tables in reverse order to avoid FK constraints
    await db_session.execute(delete(CallTranscript))
    await db_session.execute(delete(Call))
    await db_session.execute(delete(LeadActivity))
    await db_session.execute(delete(LeadNote))
    await db_session.execute(delete(Lead))
    await db_session.execute(delete(OrganizationInvite))
    await db_session.execute(delete(User))
    await db_session.execute(delete(Organization))
    await db_session.commit()
