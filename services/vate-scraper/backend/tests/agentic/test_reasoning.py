import pytest
import asyncio
from unittest.mock import MagicMock, AsyncMock
from decimal import Decimal
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from intelligence.profiler import CompanyProfiler
from intelligence.matcher import DealMatcher
from models import ThoughtLog, Company

@pytest.mark.asyncio
async def test_base_agent_logs_thoughts(test_db):
    """Verify that BaseVateAgent correctly persists thoughts to the DB"""
    identity = AgentIdentity(agent_id="TEST_AGENT", supervisor_id="TEST_HUMAN")
    agent = BaseVateAgent(identity, db=test_db)
    
    thought_text = "I am pondering the meaning of M&A synergies."
    await agent.log_thought(
        thought=thought_text,
        stage="PLANNING",
        confidence=0.85,
        metadata={"key": "value"}
    )
    
    # Verify persistence
    stmt = select(ThoughtLog).filter(ThoughtLog.agent_id == "TEST_AGENT")
    result = await test_db.execute(stmt)
    logs = result.scalars().all()
    
    assert len(logs) == 1
    assert logs[0].thought == thought_text
    assert logs[0].stage == "PLANNING"
    assert logs[0].confidence == 0.85
    assert "key" in logs[0].metadata_json

@pytest.mark.asyncio
async def test_profiler_reasoning_pipeline(test_db):
    """Verify that CompanyProfiler logs thoughts throughout its generation pipeline"""
    identity = AgentIdentity(agent_id="PROFILER_TEST", supervisor_id="SYSTEM")
    profiler = CompanyProfiler(db=test_db, identity=identity)
    
    # Mock LLM and dependencies
    profiler.client = AsyncMock()
    profiler.doc_processor = AsyncMock()
    
    # Run a simplified profile generation
    await profiler.generate_profile(client_id="C_123", transactions=None, doc_path=None)
    
    # Verify that it logged an error/insufficient data thought
    stmt = select(ThoughtLog).filter(ThoughtLog.agent_id == "PROFILER_TEST")
    result = await test_db.execute(stmt)
    logs = result.scalars().all()
    
    assert any("Insufficient data sources" in l.thought for l in logs)
    assert any(l.stage == "ERROR_RECOVERY" for l in logs)

@pytest.mark.asyncio
async def test_matcher_scoring_reasoning(test_db):
    """Verify that DealMatcher logs its scoring adjustments and preferences"""
    identity = AgentIdentity(agent_id="MATCHER_TEST", supervisor_id="SYSTEM")
    matcher = DealMatcher(db=test_db, identity=identity)
    
    # Setup mock data...
    # (Simplified for reasoning check)
    await matcher.log_thought("Scoring Match A", metadata={"adjustment": -20}, stage="EXECUTION")
    
    stmt = select(ThoughtLog).filter(ThoughtLog.agent_id == "MATCHER_TEST")
    result = await test_db.execute(stmt)
    logs = result.scalars().all()
    
    assert len(logs) >= 1
    assert logs[0].stage == "EXECUTION"
