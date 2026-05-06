"""
ThresholdLearner: Dynamic Per-RM Matching Thresholds

Learns optimal match score thresholds from historical accept/reject patterns.
Replaces hardcoded 70% threshold with personalized thresholds that adapt
to each RM's decision-making style.
"""
import logging
from typing import Optional, Dict, Any
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from models import DealOpportunity, AIPreference

logger = logging.getLogger(__name__)


class ThresholdLearner:
    """
    Analyzes historical accept/reject data to determine optimal thresholds.
    
    The key insight: different RMs have different risk tolerances.
    An RM who frequently approves 65% matches should have a lower threshold.
    An RM who only approves 90%+ matches should have a higher threshold.
    
    We find the threshold that maximizes:
    - Approved deals ABOVE threshold (true positives)
    - Rejected deals BELOW threshold (true negatives)
    """
    
    # Minimum samples required for confident threshold
    MIN_SAMPLES = 5
    
    # Default threshold when insufficient data
    DEFAULT_THRESHOLD = 70.0
    
    # Bounds for learned thresholds
    MIN_THRESHOLD = 50.0
    MAX_THRESHOLD = 95.0
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def calculate_optimal_threshold(self, rm_id: str) -> Dict[str, Any]:
        """
        Calculate the optimal match score threshold for an RM.
        
        Algorithm:
        1. Query all deals where RM made a decision (approved or rejected)
        2. For each candidate threshold (50-95), count:
           - approved above threshold (good)
           - rejected below threshold (good)
           - approved below threshold (missed opportunity)
           - rejected above threshold (wasted effort)
        3. Return threshold that maximizes accuracy
        
        Returns:
            Dict with threshold value, confidence, and sample counts
        """
        
        # 1. Load historical decisions
        approved_scores = await self._get_decision_scores(rm_id, "APPROVED")
        rejected_scores = await self._get_decision_scores(rm_id, "REJECTED")
        
        total_samples = len(approved_scores) + len(rejected_scores)
        
        if total_samples < self.MIN_SAMPLES:
            logger.info(f"RM {rm_id} has {total_samples} samples, using default threshold")
            return {
                "threshold": self.DEFAULT_THRESHOLD,
                "confidence": 0.0,
                "reason": "insufficient_data",
                "sample_count": total_samples
            }
        
        # 2. Find optimal threshold
        best_threshold = self.DEFAULT_THRESHOLD
        best_accuracy = 0.0
        
        # Test thresholds from 50 to 95 in increments of 5
        for threshold in range(int(self.MIN_THRESHOLD), int(self.MAX_THRESHOLD) + 1, 5):
            accuracy = self._calculate_accuracy(
                threshold=float(threshold),
                approved_scores=approved_scores,
                rejected_scores=rejected_scores
            )
            
            if accuracy > best_accuracy:
                best_accuracy = accuracy
                best_threshold = float(threshold)
        
        # 3. Calculate confidence based on sample size and accuracy
        confidence = min(1.0, (total_samples / 20) * best_accuracy)
        
        logger.info(
            f"RM {rm_id}: optimal threshold={best_threshold}, "
            f"accuracy={best_accuracy:.2%}, confidence={confidence:.2f}"
        )
        
        return {
            "threshold": best_threshold,
            "accuracy": best_accuracy,
            "confidence": confidence,
            "sample_count": total_samples,
            "approved_count": len(approved_scores),
            "rejected_count": len(rejected_scores)
        }
    
    async def get_or_learn_threshold(self, rm_id: str) -> float:
        """
        Get cached threshold or calculate new one.
        
        This is the main entry point for DealMatcher to get per-RM threshold.
        Caches result in AIPreference for performance.
        """
        
        # 1. Check for cached threshold
        cached = await self._get_cached_threshold(rm_id)
        if cached is not None:
            return cached
        
        # 2. Calculate and cache new threshold
        result = await self.calculate_optimal_threshold(rm_id)
        
        if result["confidence"] > 0:
            await self._cache_threshold(
                rm_id=rm_id,
                threshold=result["threshold"],
                metadata=result
            )
        
        return result["threshold"]
    
    def _calculate_accuracy(
        self,
        threshold: float,
        approved_scores: list,
        rejected_scores: list
    ) -> float:
        """
        Calculate classification accuracy for a given threshold.
        
        True positives: approved deals above threshold
        True negatives: rejected deals below threshold
        """
        
        true_positives = sum(1 for s in approved_scores if s >= threshold)
        true_negatives = sum(1 for s in rejected_scores if s < threshold)
        
        total = len(approved_scores) + len(rejected_scores)
        if total == 0:
            return 0.0
        
        return (true_positives + true_negatives) / total
    
    async def _get_decision_scores(self, rm_id: str, stage: str) -> list:
        """Get match scores for deals with given decision stage."""
        
        stmt = select(DealOpportunity.match_score).filter(
            and_(
                DealOpportunity.rm_id == rm_id,
                DealOpportunity.stage == stage,
                DealOpportunity.match_score.isnot(None)
            )
        )
        
        result = await self.db.execute(stmt)
        return [float(row[0]) for row in result.fetchall()]
    
    async def _get_cached_threshold(self, rm_id: str) -> Optional[float]:
        """Check for cached threshold in AIPreference."""
        
        stmt = select(AIPreference).filter(
            and_(
                AIPreference.rm_id == rm_id,
                AIPreference.preference_key == "optimal_threshold",
                AIPreference.active == True
            )
        )
        
        result = await self.db.execute(stmt)
        pref = result.scalar_one_or_none()
        
        if pref and pref.preference_value:
            val = pref.preference_value
            if isinstance(val, dict) and "threshold" in val:
                return val["threshold"]
        
        return None
    
    async def _cache_threshold(
        self,
        rm_id: str,
        threshold: float,
        metadata: Dict[str, Any]
    ) -> None:
        """Cache computed threshold in AIPreference."""
        
        # Upsert logic
        stmt = select(AIPreference).filter(
            and_(
                AIPreference.rm_id == rm_id,
                AIPreference.preference_key == "optimal_threshold"
            )
        )
        
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()
        
        pref_value = {
            "threshold": threshold,
            "accuracy": metadata.get("accuracy", 0),
            "sample_count": metadata.get("sample_count", 0)
        }
        
        if existing:
            existing.preference_value = pref_value
            existing.confidence = metadata.get("confidence", 0.5)
        else:
            new_pref = AIPreference(
                rm_id=rm_id,
                preference_type="threshold_learning",
                preference_key="optimal_threshold",
                preference_value=pref_value,
                confidence=metadata.get("confidence", 0.5)
            )
            self.db.add(new_pref)
        
        await self.db.commit()
        logger.info(f"Cached threshold {threshold} for RM {rm_id}")
    
    async def invalidate_cache(self, rm_id: str) -> None:
        """
        Invalidate cached threshold after new decisions.
        Should be called when RM approves/rejects a deal.
        """
        
        stmt = select(AIPreference).filter(
            and_(
                AIPreference.rm_id == rm_id,
                AIPreference.preference_key == "optimal_threshold"
            )
        )
        
        result = await self.db.execute(stmt)
        pref = result.scalar_one_or_none()
        
        if pref:
            pref.active = False
            await self.db.commit()
            logger.info(f"Invalidated threshold cache for RM {rm_id}")


# Factory function
def get_threshold_learner(db: AsyncSession) -> ThresholdLearner:
    """Get configured ThresholdLearner instance."""
    return ThresholdLearner(db=db)
