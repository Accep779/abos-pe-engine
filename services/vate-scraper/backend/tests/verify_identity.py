import asyncio
from unittest.mock import MagicMock
import sys
import os

# Add backend to path
sys.path.insert(0, os.path.join(os.getcwd(), 'backend'))

# Mock dependencies
sys.modules["services.subsystem_logger"] = MagicMock()
sys.modules["database"] = MagicMock(engine=MagicMock())
sys.modules["services.embeddings"] = MagicMock()
sys.modules["services.document_processor"] = MagicMock()

from intelligence.base import AgentIdentity, AutonomyLevel
from intelligence.matcher import DealMatcher
from intelligence.profiler import CompanyProfiler
from services.exit_detector import ExitSignalDetector

def verify_agent_identities():
    print("--- Starting Agent Identity Verification ---")
    
    # 1. Test AgentIdentity Object
    print("\n[1] Testing AgentIdentity creation:")
    identity = AgentIdentity(
        agent_id="TEST_AGENT",
        supervisor_id="RM_BOND",
        autonomy_level=AutonomyLevel.SEMI_AUTONOMOUS
    )
    meta = identity.to_metadata()
    print(f"    Metadata: {meta}")
    assert meta["agent_id"] == "TEST_AGENT"
    assert meta["supervisor_id"] == "RM_BOND"
    print("    ✅ AgentIdentity correctly structured.")

    # 2. Test DealMatcher Inheritance
    print("\n[2] Testing DealMatcher Identity:")
    matcher = DealMatcher(identity=identity)
    print(f"    Matcher Agent ID: {matcher.identity.agent_id}")
    assert matcher.identity.agent_id == "TEST_AGENT"
    print("    ✅ DealMatcher supports traceable identity.")

    # 3. Test CompanyProfiler Inheritance
    print("\n[3] Testing CompanyProfiler Identity:")
    profiler = CompanyProfiler(identity=identity)
    print(f"    Profiler Agent ID: {profiler.identity.agent_id}")
    assert profiler.identity.agent_id == "TEST_AGENT"
    print("    ✅ CompanyProfiler supports traceable identity.")

    # 4. Test ExitSignalDetector Inheritance
    print("\n[4] Testing ExitSignalDetector Identity:")
    detector = ExitSignalDetector(db=MagicMock(), identity=identity)
    print(f"    Detector Agent ID: {detector.identity.agent_id}")
    assert detector.identity.agent_id == "TEST_AGENT"
    print("    ✅ ExitSignalDetector supports traceable identity.")

    print("\n--- Agent Identity Integration VERIFIED ---")

if __name__ == "__main__":
    verify_agent_identities()
