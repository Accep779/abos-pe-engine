import numpy as np
import json
import logging
from decimal import Decimal
from typing import List, Dict, Optional, Any
import httpx
from sqlalchemy import select, text
from config import settings
from database import engine
from services.subsystem_logger import get_logger
from models import Company, ExternalBuyer, AIPreference
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from services.hybrid_search import HybridSearchManager
from services.external_buyer_service import ExternalBuyerService
from services.threshold_learner import ThresholdLearner
from sqlalchemy.orm import Session

logger = get_logger("intelligence.matcher")

class DealMatcher(BaseVateAgent):
    """
    Tier 4 Deal Matcher.
    Injects learned RM preferences into the scoring engine and provides
    transparent reasoning for every match.
    """
    def __init__(self, db: Session, identity: Optional[AgentIdentity] = None):
        if not identity:
            identity = AgentIdentity(
                agent_id="MATCHER_V1", 
                supervisor_id="SYSTEM", 
                autonomy_level=AutonomyLevel.AUTONOMOUS
            )
        super().__init__(identity, db=db, llm_manager=None)
        
        self.search_manager = HybridSearchManager()
        self.external_buyer_service = ExternalBuyerService()
        self.threshold_learner = ThresholdLearner(db=db)
        self.client = httpx.AsyncClient(timeout=60.0)
    
    async def find_matches(self, seller_id: str, rm_id: str, limit: int = 5) -> List[Dict]:
        """Find matches with learned preferences and reasoning transparency"""
        
        await self.log_thought(
            f"Initiating match search for seller {seller_id}",
            metadata={"rm_id": rm_id},
            stage="PLANNING"
        )
        
        # 1. Load RM Preferences
        prefs = await self._load_preferences(rm_id)
        if prefs:
            await self.log_thought(
                f"Loaded {len(prefs)} active learned preferences for RM {rm_id}",
                metadata={"preference_keys": [p.preference_key for p in prefs]},
                stage="EXECUTION"
            )

        async with engine.connect() as conn:
            # 2. Get seller context
            res = await conn.execute(
                text("SELECT name, profile_data, revenue FROM companies WHERE client_id = :id"),
                {"id": seller_id}
            )
            seller = res.mappings().fetchone()
            if not seller:
                return []
            
            seller_revenue = float(seller["revenue"] or 0)
            profile = json.loads(seller["profile_data"]) if isinstance(seller["profile_data"], str) else seller["profile_data"]
            query_str = f"{seller['name']} {profile.get('narrative', '')} {profile.get('business_context', {}).get('industry', '')}"
            
            # 3. Hybrid Search for Buyers
            raw_matches = await self.search_manager.search_companies(
                query=query_str,
                role="BUYER",
                limit=limit * 2
            )
            
            matches = []
            for m in raw_matches:
                if m["client_id"] == seller_id:
                    continue
                    
                buyer_cash = float(m["cash_available"] or 0)
                if buyer_cash < (seller_revenue * 0.2):
                    continue

                # 4. Dynamic Scoring with Preference Injection
                base_score = self._calculate_base_score(seller_revenue, buyer_cash, float(m["combined_score"] or 0))
                
                # Apply adjustments
                adjusted_score, adjustments = self._apply_preferences(base_score, m, prefs)
                
                match_entry = {
                    'buyer_id': m["client_id"],
                    'buyer_name': m["name"],
                    'match_score': adjusted_score,
                    'is_external': False,
                    'similarity': float(m["vector_score"]),
                    'rationale': await self._generate_rationale(seller_id, m["client_id"], adjustments),
                    'adjustments': adjustments
                }
                
                await self.log_thought(
                    f"Scored {m['name']}: {base_score} -> {adjusted_score}",
                    metadata={"adjustments": adjustments, "buyer_id": m["client_id"]},
                    stage="EXECUTION"
                )
                
                matches.append(match_entry)
            
            # Re-rank after adjustments
            matches = sorted(matches, key=lambda x: x['match_score'], reverse=True)
            
            # 5. External Fallback with DYNAMIC THRESHOLD (Phase 7.2)
            dynamic_threshold = await self._get_dynamic_threshold(rm_id)
            high_quality_count = len([m for m in matches if m['match_score'] >= dynamic_threshold])
            
            if high_quality_count < 3:
                await self.log_thought(
                    f"Only {high_quality_count} matches above threshold {dynamic_threshold}. Triggering external buyer search.", 
                    stage="EXECUTION"
                )
                external_matches = await self._find_external_buyers(query_str, seller_revenue, limit=limit)
                matches.extend(external_matches)
                
            final_matches = sorted(matches, key=lambda x: x['match_score'], reverse=True)[:limit]
            
            await self.log_thought(
                f"Match search complete. Found {len(final_matches)} candidates.",
                metadata={"top_score": final_matches[0]['match_score'] if final_matches else 0},
                stage="EXECUTION",
                confidence=0.85
            )
            
            return final_matches

    async def _load_preferences(self, rm_id: str) -> List[AIPreference]:
        """Fetch active adjustments from the learning loop"""
        stmt = select(AIPreference).filter(
            AIPreference.rm_id == rm_id,
            AIPreference.active == True
        )
        res = await self.db.execute(stmt)
        return res.scalars().all()
    
    async def _get_dynamic_threshold(self, rm_id: str) -> float:
        """Get per-RM dynamic threshold from ThresholdLearner (Phase 7.2)"""
        try:
            threshold = await self.threshold_learner.get_or_learn_threshold(rm_id)
            await self.log_thought(
                f"Using dynamic threshold {threshold} for RM {rm_id}",
                metadata={"rm_id": rm_id, "threshold": threshold},
                stage="EXECUTION"
            )
            return threshold
        except Exception as e:
            logger.warning(f"Failed to get dynamic threshold for {rm_id}: {e}. Using default 70.")
            return 70.0

    def _apply_preferences(self, base_score: float, buyer_row: Any, prefs: List[AIPreference]) -> (float, List[Dict]):
        """Inject learned weights into the final score"""
        adjustments = []
        final_score = base_score
        
        # Get buyer industry context
        buyer_industry = buyer_row.get("industry", "").lower() if isinstance(buyer_row, dict) else ""
        if not buyer_industry and hasattr(buyer_row, "profile_data"):
             buyer_industry = (buyer_row.profile_data or {}).get("industry", "").lower()

        for pref in prefs:
            val = json.loads(pref.preference_value) if isinstance(pref.preference_value, str) else pref.preference_value
            
            # 1. Handle Target Industries (Boost)
            if pref.preference_key == "target_industries":
                target_list = [t.lower().strip() for t in val.get("industries", [])]
                if any(t in buyer_industry for t in target_list):
                    boost = float(val.get("boost", 20.0))
                    final_score += boost
                    adjustments.append({
                        "key": "industry_focus_boost", 
                        "value": boost, 
                        "reason": f"Matches target industry focus: {buyer_industry}"
                    })

            # 2. Handle Learned Penalties (e.g. from previous rejections)
            if pref.preference_key == "cross_industry_penalty":
                adjustment = float(val.get("penalty", -10.0))
                final_score += adjustment
                adjustments.append({"key": pref.preference_key, "value": adjustment, "reason": val.get("reason")})
                
        return round(max(5, min(100, final_score)), 1), adjustments

    def _calculate_base_score(self, seller_rev: float, buyer_cash: float, hybrid_score: float) -> float:
        intel_score = hybrid_score * 60
        financial_score = min(30, (buyer_cash / (seller_rev * 3 + 1)) * 30)
        return 10 + intel_score + financial_score

    async def _generate_rationale(self, seller_id: str, buyer_id: str, adjustments: List[Dict]) -> str:
        """Surfaces reasoning, including learned feedback impact"""
        learned_context = ""
        if adjustments:
            learned_context = f" This match includes adjustments based on your previous feedback: {', '.join([a['reason'] for a in adjustments])}"
            
        prompt = f"Explain the strategic synergy between these two companies. {learned_context}"
        try:
            response = await self.client.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False
                }
            )
            return response.json()['response'].strip()
        except:
            return "Strategic synergy identified based on sector alignment."

    async def _find_external_buyers(self, query: str, target_revenue: float, limit: int) -> List[Dict]:
        """Search external database using ExternalBuyerService"""
        raw_matches = await self.external_buyer_service.find_potential_buyers(
            seller_profile_text=query,
            seller_revenue=target_revenue,
            limit=limit
        )
        
        matches = []
        for m in raw_matches:
            # Normalize to match interface
            matches.append({
                'buyer_id': f"EXT-{m['id']}", # Prefix ID to distinguish
                'buyer_name': m['name'],
                'match_score': float(m['match_score']) * 100, # Convert 0-1 to 0-100
                'is_external': True,
                'similarity': float(m['match_score']),
                'rationale': f"External {m['buyer_type']} match. Investment Thesis: {m['investment_thesis'][:100]}...",
                'adjustments': []
            })
            
        return matches
