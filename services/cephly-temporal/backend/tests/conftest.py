"""
Shared fixtures and test configuration for aBOS PE Engine tests.
"""

import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

# Test database URL (in-memory SQLite for unit tests)
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


class TestBase(DeclarativeBase):
    """Base class for test models."""
    pass


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
async def test_session():
    """Create an in-memory SQLite session for testing."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
    )

    async_session = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with async_session() as session:
        yield session


@pytest.fixture
def mock_session_maker():
    """Mock async_session_maker for database operations."""
    mock_session = AsyncMock()
    mock_session_maker = MagicMock()
    mock_session_maker.return_value.__aenter__.return_value = mock_session
    mock_session_maker.return_value.__aexit__.return_value = None
    return mock_session_maker


@pytest.fixture
def mock_logger():
    """Mock logger for activity tests."""
    return MagicMock()


@pytest.fixture
def mock_httpx_client():
    """Mock httpx.AsyncClient for external API calls."""
    mock_client = AsyncMock()
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.raise_for_status = MagicMock()
    mock_client.post.return_value = mock_response
    mock_client.get.return_value = mock_response
    return mock_client


@pytest.fixture
def sample_deal():
    """Sample Deal object for testing."""
    deal = MagicMock()
    deal.id = "test-deal-123"
    deal.name = "Test HVAC Business"
    deal.status = "Radar"
    deal.valuation = "$500,000"
    deal.seller_motivation = "High"
    deal.seller_phone = "+15555551234"
    deal.location = "Austin, TX"
    deal.source_url = "https://example.com/listing/123"
    return deal


@pytest.fixture
def sample_deal_no_phone():
    """Sample Deal without phone number."""
    deal = MagicMock()
    deal.id = "test-deal-456"
    deal.name = "Test Business No Phone"
    deal.status = "Radar"
    deal.valuation = "$250,000"
    deal.seller_motivation = "Medium"
    deal.seller_phone = None
    return deal


@pytest.fixture
def mock_deal_result(sample_deal):
    """Mock SQLAlchemy result for deal queries."""
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = sample_deal
    return mock_result


@pytest.fixture
def sample_agent_thought():
    """Sample AgentThought for autonomy threshold tests."""
    thought = MagicMock()
    thought.id = 1
    thought.merchant_id = "test-merchant"
    thought.agent_type = "Matchmaker"
    thought.thought_type = "approval_telemetry"
    thought.summary = "Deal approved - risk score acceptable"
    thought.reasoning = {"financial_risk_score": 22}
    thought.confidence_score = 0.95
    return thought