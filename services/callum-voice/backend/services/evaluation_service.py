import json
import os
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from openai import AsyncOpenAI
from models.voltagent import VoltagentEvaluation
from models.call import Call

logger = logging.getLogger(__name__)

class EvaluationService:
    """
    VoltOps Evaluation Service.
    Uses LLM-as-a-Judge to score calls against defined criteria.
    """
    def __init__(self, db_session: AsyncSession):
        self.db = db_session
        self.client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.model = "gpt-4o"

    async def evaluate_call(self, call_id: str, transcript: str, org_id: str) -> Optional[VoltagentEvaluation]:
        """
        Analyze a call transcript and generate an evaluation report.
        """
        logger.info(f"Starting evaluation for call {call_id}")
        
        if not transcript or len(transcript.strip()) < 50:
            logger.warning(f"Transcript too short for evaluation: {call_id}")
            return None

        # internal criteria configuration
        criteria = [
            {"name": "Greeting", "description": "Did the agent introduce themselves and the company clearly?", "weight": 0.1},
            {"name": "Qualification", "description": "Did the agent ask relevant questions to understand lead needs?", "weight": 0.3},
            {"name": "Objection Handling", "description": "Did the agent address concerns effectively and politely?", "weight": 0.3},
            {"name": "Closing/Next Steps", "description": "Did the agent propose a clear next step (booking/demo)?", "weight": 0.3},
        ]

        system_prompt = f"""You are a QA Specialist for a Sales Call center.
Your job is to evaluate the following call transcript based on specific criteria.

CRITERIA:
{json.dumps(criteria, indent=2)}

INSTRUCTIONS:
1. Read the transcript carefully.
2. For each criterion, assign a score (0-10) and provide a brief reasoning.
3. Calculate an overall weighted score (0-100).
4. Identify top 3 strengths and top 3 areas for improvement.

OUTPUT FORMAT:
Return a JSON object with the following structure:
{{
  "overall_score": float,
  "criteria_scores": {{ "Greeting": {{ "score": int, "reasoning": str }}, ... }},
  "feedback_text": "General summary of the call performance.",
  "strengths": ["strength 1", ...],
  "improvements": ["improvement 1", ...]
}}
"""

        try:
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": f"TRANSCRIPT:\n{transcript}"}
                ],
                response_format={"type": "json_object"},
                temperature=0.0
            )

            result_json = json.loads(response.choices[0].message.content)
            
            # Create Evaluation Record
            eval_record = VoltagentEvaluation(
                call_id=call_id,
                org_id=org_id,
                overall_score=result_json.get("overall_score", 0.0),
                criteria_scores=result_json.get("criteria_scores", {}),
                feedback_text=result_json.get("feedback_text", ""),
                strengths=result_json.get("strengths", []),
                improvements=result_json.get("improvements", [])
            )
            
            self.db.add(eval_record)
            await self.db.commit()
            
            logger.info(f"Evaluation complete for {call_id}. Score: {eval_record.overall_score}")
            return eval_record

        except Exception as e:
            logger.error(f"Error evaluating call {call_id}: {e}")
            return None

    async def get_evaluation(self, call_id: str) -> Optional[VoltagentEvaluation]:
        """Retrieve evaluation for a specific call."""
        result = await self.db.execute(
            select(VoltagentEvaluation).where(VoltagentEvaluation.call_id == call_id)
        )
        return result.scalars().first()
