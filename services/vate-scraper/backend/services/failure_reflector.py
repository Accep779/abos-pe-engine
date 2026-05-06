import logging
import json
from datetime import datetime
from typing import Dict, Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, update
from config import settings
import httpx
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from models import AIPreference, DealOpportunity
from services.embedding_refiner import EmbeddingRefiner

logger = logging.getLogger(__name__)

class FailureReflector(BaseVateAgent):
    """
    Tier 4 Failure Reflector.
    Closes the feedback loop by analyzing rejected deals and persisting
    learned preferences that the Matcher uses to refine future results.
    
    Now also triggers contrastive embedding refinement for AI-native learning.
    """
    
    def __init__(self, db: Session, identity: Optional[AgentIdentity] = None):
        if not identity:
            identity = AgentIdentity(
                agent_id="REFLECTOR_V1", 
                supervisor_id="SYSTEM", 
                autonomy_level=AutonomyLevel.AUTONOMOUS
            )
        super().__init__(identity, db=db, llm_manager=None)
        self.client = httpx.AsyncClient(timeout=30.0)
        self.embedding_refiner = EmbeddingRefiner(db=db)
    
    async def learn_from_rejection(
        self,
        deal: DealOpportunity,
        reason: str,
        rm_id: str
    ):
        """Convert a rejection into persistent system learning"""
        
        await self.log_thought(
            f"Analyzing rejection for deal {deal.id} from RM {rm_id}",
            metadata={"rejection_reason": reason, "seller_id": deal.seller_id, "buyer_id": deal.buyer_id},
            stage="PLANNING"
        )
        
        # 1. Logic to categorize and extract learnable weights
        prompt = f"""Analyze this M&A match rejection reason and output a learning adjustment.
        REASON: "{reason}"
        SELLER INDUSTRY: {getattr(deal, 'seller_industry', 'Unknown')}
        BUYER INDUSTRY: {getattr(deal, 'buyer_industry', 'Unknown')}
        
        INSTRUCTIONS:
        - Determine if this is a systematic issue (e.g., industry mismatch).
        - Provide a penalty weight (-5 to -50) and a reason for the adjustment.
        
        Response JSON Schema:
        {{
            "category": "INDUSTRY_MISMATCH|SIZE_MISMATCH|QUALITY|OTHER",
            "penalty": -20,
            "pref_key": "cross_industry_penalty",
            "reasoning": "string"
        }}
        """
        
        learning_data = None
        
        try:
            response = await self.client.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "format": "json"
                }
            )
            learning_data = json.loads(response.json()['response'])
            
            await self.log_thought(
                f"Extracted learning pattern: {learning_data['reasoning']}",
                metadata={"learning": learning_data},
                stage="EXECUTION",
                confidence=0.8
            )

            # 2. Persist Preference (Upsert Logic)
            stmt = select(AIPreference).filter(
                AIPreference.rm_id == rm_id,
                AIPreference.preference_key == learning_data["pref_key"]
            )
            result = await self.db.execute(stmt)
            existing_pref = result.scalar_one_or_none()

            if existing_pref:
                val = json.loads(existing_pref.preference_value) if isinstance(existing_pref.preference_value, str) else existing_pref.preference_value
                # Strengthen penalty for repeated rejections
                new_penalty = max(-50, val.get("penalty", 0) + learning_data["penalty"])
                existing_pref.preference_value = json.dumps({"penalty": new_penalty, "reason": learning_data["reasoning"]})
                existing_pref.times_applied += 1
                await self.log_thought(f"Strengthened existing preference '{learning_data['pref_key']}' to {new_penalty}.", stage="EXECUTION")
            else:
                new_pref = AIPreference(
                    rm_id=rm_id,
                    preference_type="match_scoring",
                    preference_key=learning_data["pref_key"],
                    preference_value=json.dumps({"penalty": learning_data["penalty"], "reason": learning_data["reasoning"]}),
                    learned_from_deal_id=deal.id,
                    rejection_reason=reason
                )
                self.db.add(new_pref)
                await self.log_thought(f"Created new RM preference: {learning_data['pref_key']}", stage="EXECUTION")

            await self.db.commit()

        except Exception as e:
            logger.error(f"Reflector preference learning failed: {e}")
            await self.log_thought(f"Failed to extract preference: {str(e)}", stage="ERROR_RECOVERY")
        
        # 3. PHASE 7.1: Trigger Contrastive Embedding Refinement
        # This is the AI-native learning loop that adjusts buyer embeddings
        try:
            await self.log_thought(
                "Initiating contrastive embedding refinement",
                metadata={"buyer_id": deal.buyer_id},
                stage="EXECUTION"
            )
            
            refinement_result = await self.embedding_refiner.refine_from_rejection(
                deal=deal,
                rejection_reason=reason,
                rm_id=rm_id
            )
            
            if refinement_result.get("status") == "refined":
                await self.log_thought(
                    f"Embedding refined: drift={refinement_result.get('drift_magnitude', 0):.4f}",
                    metadata=refinement_result,
                    stage="EXECUTION",
                    confidence=0.9
                )
            else:
                await self.log_thought(
                    f"Embedding refinement skipped: {refinement_result.get('reason', 'unknown')}",
                    stage="EXECUTION"
                )
                
        except Exception as e:
            logger.error(f"Embedding refinement failed: {e}")
            await self.log_thought(f"Embedding refinement error: {str(e)}", stage="ERROR_RECOVERY")
        
        return learning_data

