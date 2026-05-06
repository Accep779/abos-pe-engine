import pytest
import json
import uuid
from datetime import datetime
from unittest.mock import AsyncMock, patch, MagicMock
from services.evaluation_service import EvaluationService
from models.call import Call
from models.voltagent import VoltagentEvaluation
from sqlalchemy import select

@pytest.fixture
async def test_call(db_session, test_organization, test_lead):
    """Create a test call."""
    call = Call(
        id=str(uuid.uuid4()),
        organization_id=test_organization.id,
        lead_id=test_lead.id,
        status="completed",
        direction="outbound",
        start_time=datetime.utcnow(),
        end_time=datetime.utcnow(),
        duration=60
    )
    db_session.add(call)
    await db_session.commit()
    await db_session.refresh(call)
    return call

class TestEvaluationService:
    """Test Evaluation Service."""

    @pytest.mark.asyncio
    async def test_evaluate_call_success(self, db_session, test_organization, test_call):
        """Test successful call evaluation."""
        
        mock_response_content = {
            "overall_score": 85.5,
            "criteria_scores": {
                "Greeting": {"score": 10, "reasoning": "Perfect"},
                "Closing": {"score": 7, "reasoning": "Good"}
            },
            "feedback_text": "Great call overall.",
            "strengths": ["Polite", "Clear"],
            "improvements": ["Ask for sale earlier"]
        }

        # Mock OpenAI
        with patch("services.evaluation_service.AsyncOpenAI") as MockClient:
            mock_instance = MockClient.return_value
            mock_instance.chat.completions.create = AsyncMock()
            
            mock_response = MagicMock()
            mock_response.choices = [
                MagicMock(message=MagicMock(content=json.dumps(mock_response_content)))
            ]
            mock_instance.chat.completions.create.return_value = mock_response

            service = EvaluationService(db_session)
            
            transcript = "Agent: Hello. Lead: Hi. Agent: Bye."
            eval_record = await service.evaluate_call(test_call.id, transcript, test_organization.id)
            
            assert eval_record is not None
            assert eval_record.overall_score == 85.5
            assert eval_record.call_id == test_call.id
            assert len(eval_record.strengths) == 2

            # Verify persistence
            result = await db_session.execute(select(VoltagentEvaluation).where(VoltagentEvaluation.id == eval_record.id))
            stored = result.scalar_one()
            assert stored.feedback_text == "Great call overall."

    @pytest.mark.asyncio
    async def test_evaluate_call_short_transcript(self, db_session, test_organization, test_call):
        """Test that short transcripts are skipped."""
        service = EvaluationService(db_session)
        transcript = "Hi" # Too short
        
        eval_record = await service.evaluate_call(test_call.id, transcript, test_organization.id)
        
        assert eval_record is None
