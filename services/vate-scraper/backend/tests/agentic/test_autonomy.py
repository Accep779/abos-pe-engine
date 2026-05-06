import pytest
import json
from unittest.mock import AsyncMock, patch, MagicMock
from intelligence.base import AgentIdentity
from services.exit_detector import ExitSignalDetector
from intelligence.profiler import CompanyProfiler
from models import Company

@pytest.mark.asyncio
async def test_detector_triggers_inquiry_loop(test_db):
    """Verify that Detector autonomously triggers Profiler on ambiguity"""
    detector = ExitSignalDetector(db=test_db)
    
    # Mock company with ambiguous data
    company = Company(client_id="C_AMBIGUOUS", name="Ambiguous Corp")
    
    # Mock _check_payroll_changes to return low confidence (triggering the loop)
    detector._check_payroll_changes = AsyncMock(return_value={
        "type": "PAYROLL_REDUCTION",
        "score": 25,
        "confidence": 0.4  # Trigger threshold is < 0.7
    })
    
    # Mock profiler and its response
    with patch("services.exit_detector.CompanyProfiler") as MockProfiler:
        instance = MockProfiler.return_value
        instance.generate_profile = AsyncMock(return_value={
            "industry": "Software",
            "reasoning": "Context confirms seasonal staffing",
            "final_score": 10
        })
        
        # Mock LLM for recheck
        detector.client = AsyncMock()
        detector.client.post.return_value = MagicMock(
            json=lambda: {"response": json.dumps({
                "reasoning": "Confirmed seasonal pattern",
                "final_score": 10
            })}
        )
        
        result = await detector.scan_company(company)
        
        # Verify profiler was indeed called
        instance.generate_profile.assert_called_once()
        
        # Verify the signal was updated
        payroll_signals = [s for s in result["signals_detected"] if s["type"] == "PAYROLL_REDUCTION"]
        assert len(payroll_signals) == 1
        assert payroll_signals[0]["confidence"] == 0.9
        assert payroll_signals[0]["score"] == 10

@pytest.mark.asyncio
async def test_no_inquiry_loop_on_high_confidence(test_db):
    """Verify that Detector DOES NOT trigger Profiler when confidence is high"""
    detector = ExitSignalDetector(db=test_db)
    company = Company(client_id="C_STABLE", name="Stable Corp")
    
    detector._check_payroll_changes = AsyncMock(return_value={
        "type": "PAYROLL_REDUCTION",
        "score": 25,
        "confidence": 0.9
    })
    
    with patch("services.exit_detector.CompanyProfiler") as MockProfiler:
        instance = MockProfiler.return_value
        await detector.scan_company(company)
        
        # Profiler should NOT be called
        instance.generate_profile.assert_not_called()
