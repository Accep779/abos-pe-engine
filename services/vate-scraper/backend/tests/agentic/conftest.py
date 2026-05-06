import sys
from unittest.mock import MagicMock, AsyncMock

# Mock rich library before other imports
import logging
mock_rich = MagicMock()
mock_console = MagicMock()
mock_rich.console.Console.return_value = mock_console

# Specialized mock for RichHandler to avoid logging level comparison errors
class MockRichHandler(logging.Handler):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self.level = logging.NOTSET
    def emit(self, record):
        pass

mock_rich.logging.RichHandler = MockRichHandler

sys.modules["rich"] = mock_rich
sys.modules["rich.console"] = mock_rich.console
sys.modules["rich.logging"] = mock_rich.logging



import pytest
import asyncio
from unittest.mock import AsyncMock, MagicMock
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from database import Base
from intelligence.base import AgentIdentity, AutonomyLevel

# Use an in-memory SQLite for testing if possible, 
# or mock the session entirely for unit-level agent tests.
# For these agent tests, we mostly mock the DB session's return values 
# to prove the code logic flow (Purity).

@pytest.fixture
def agent_identity():
    return AgentIdentity(
        agent_id="SUITE_TEST_AGENT", 
        supervisor_id="SYSTEM_AUDITOR", 
        autonomy_level=AutonomyLevel.AUTONOMOUS
    )

class MockSession:
    """A stateful mock session that tracks added objects for logic verification."""
    def __init__(self):
        self.added_objects = []
        self.committed = False

    def add(self, obj):
        self.added_objects.append(obj)

    async def commit(self):
        self.committed = True

    async def execute(self, stmt):
        from sqlalchemy import select
        results = []
        target_class_name = None

        if hasattr(stmt, "column_descriptions"):
            for desc in stmt.column_descriptions:
                t = desc.get("type")
                # Handle Mapper objects
                if hasattr(t, "class_"):
                    target_class_name = t.class_.__name__
                elif hasattr(t, "__name__"):
                    target_class_name = t.__name__
                
                if target_class_name: break

        if not target_class_name:
            # Fallback for complex queries or raw SQL
            s = str(stmt).lower()
            table_map = {
                "thought_logs": "ThoughtLog",
                "ai_preferences": "AIPreference",
                "deal_opportunities": "DealOpportunity",
                "companies": "Company",
                "transactions_raw": "TransactionRaw"
            }
            for table, class_name in table_map.items():
                if table in s:
                    target_class_name = class_name
                    break

        if target_class_name:
            results = [o for o in self.added_objects if type(o).__name__ == target_class_name]

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = results
        mock_result.scalar_one_or_none.return_value = results[0] if results else None
        mock_result.all.return_value = results
        mock_result.mappings.return_value.fetchone.return_value = None 
        
        return mock_result

# Mock database engine to prevent real connections
import database
database.engine = MagicMock()
mock_conn = AsyncMock()
database.engine.connect.return_value.__aenter__.return_value = mock_conn

@pytest.fixture
def test_db():
    return MockSession()

@pytest.fixture
def mock_llm():
    client = AsyncMock()
    # Default behavior: return some mock JSON
    client.generate = AsyncMock(return_value='{"status": "ok"}')
    return client
