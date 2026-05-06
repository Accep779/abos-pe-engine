"""
EmbeddingRefiner: Contrastive Learning for AI-Native Matching

Applies contrastive adjustments to buyer embeddings based on rejection feedback.
When an RM rejects a match, the buyer's thesis embedding is "pushed away" from
the rejected seller's profile embedding, improving future match quality.

This is the core learning loop that makes VATE truly AI-native.
"""
import logging
import numpy as np
from typing import List, Optional, Dict, Any
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.embeddings import get_embedding_provider, EmbeddingProvider
from models import ExternalBuyer, Company, DealOpportunity, AIPreference

logger = logging.getLogger(__name__)


class EmbeddingRefiner:
    """
    Closes the feedback loop by applying contrastive learning to embeddings.
    
    When RM rejects buyer-seller match:
    1. Load buyer's current thesis embedding
    2. Load seller's profile embedding (or generate from profile)
    3. Apply contrastive adjustment: nudge buyer embedding away from seller
    4. Persist refined embedding
    
    This causes future matches involving this buyer to naturally avoid
    similar sellers that don't fit the RM's preferences.
    """
    
    # Learning rate for contrastive adjustment (0.05 - 0.2 recommended)
    LEARNING_RATE = 0.1
    
    # Minimum magnitude for adjustment to prevent over-correction
    MIN_ADJUSTMENT_MAGNITUDE = 0.01
    
    # Maximum drift allowed (prevents embedding from moving too far from origin)
    MAX_CUMULATIVE_DRIFT = 0.5
    
    def __init__(
        self,
        db: AsyncSession,
        provider: Optional[EmbeddingProvider] = None
    ):
        self.db = db
        self.provider = provider or get_embedding_provider()
    
    async def refine_from_rejection(
        self,
        deal: DealOpportunity,
        rejection_reason: str,
        rm_id: str
    ) -> Dict[str, Any]:
        """
        Apply contrastive learning based on rejection.
        
        The key insight: if RM rejected this buyer-seller pair, we want
        future vector similarity searches to return this buyer LESS often
        for similar sellers. We achieve this by nudging the buyer's thesis
        embedding in the opposite direction of the seller's profile embedding.
        
        Returns:
            Dict with refinement metadata (drift amount, old/new magnitudes)
        """
        
        logger.info(f"Processing embedding refinement for deal {deal.id}, buyer {deal.buyer_id}")
        
        try:
            # 1. Load buyer's current thesis embedding
            buyer = await self._load_buyer(deal.buyer_id)
            if not buyer or not buyer.investment_thesis_embedding:
                logger.warning(f"Buyer {deal.buyer_id} has no thesis embedding, skipping refinement")
                return {"status": "skipped", "reason": "No buyer embedding"}
            
            buyer_embedding = np.array(buyer.investment_thesis_embedding)
            
            # 2. Generate seller's profile embedding
            seller = await self._load_seller(deal.seller_id)
            if not seller:
                logger.warning(f"Seller {deal.seller_id} not found, skipping refinement")
                return {"status": "skipped", "reason": "Seller not found"}
            
            seller_embedding = await self._get_seller_embedding(seller)
            
            # 3. Calculate contrastive adjustment
            adjustment = self._calculate_contrastive_adjustment(
                buyer_embedding=buyer_embedding,
                seller_embedding=seller_embedding,
                rejection_reason=rejection_reason
            )
            
            if adjustment["magnitude"] < self.MIN_ADJUSTMENT_MAGNITUDE:
                logger.info(f"Adjustment magnitude {adjustment['magnitude']:.4f} below threshold, skipping")
                return {"status": "skipped", "reason": "Adjustment too small"}
            
            # 4. Apply adjustment with drift protection
            refined_embedding = self._apply_with_drift_protection(
                original=buyer_embedding,
                adjustment=adjustment["vector"]
            )
            
            # 5. Persist refined embedding
            await self._persist_refined_embedding(buyer.id, refined_embedding)
            
            # 6. Record refinement in AIPreference for transparency
            await self._record_refinement_history(
                rm_id=rm_id,
                buyer_id=deal.buyer_id,
                deal_id=deal.id,
                drift_magnitude=adjustment["magnitude"]
            )
            
            logger.info(
                f"Embedding refined for buyer {deal.buyer_id}: "
                f"drift={adjustment['magnitude']:.4f}, direction={adjustment['direction']}"
            )
            
            return {
                "status": "refined",
                "buyer_id": deal.buyer_id,
                "drift_magnitude": adjustment["magnitude"],
                "drift_direction": adjustment["direction"],
                "old_magnitude": float(np.linalg.norm(buyer_embedding)),
                "new_magnitude": float(np.linalg.norm(refined_embedding))
            }
            
        except Exception as e:
            logger.error(f"Embedding refinement failed for deal {deal.id}: {e}")
            return {"status": "error", "reason": str(e)}
    
    def _calculate_contrastive_adjustment(
        self,
        buyer_embedding: np.ndarray,
        seller_embedding: np.ndarray,
        rejection_reason: str
    ) -> Dict[str, Any]:
        """
        Calculate the contrastive adjustment vector.
        
        The adjustment pushes the buyer embedding AWAY from the seller embedding.
        Magnitude is scaled by:
        - Base learning rate
        - Similarity (higher similarity = stronger push, more learning needed)
        - Rejection severity (extracted from reason text)
        """
        
        # Normalize embeddings for cosine similarity
        buyer_norm = buyer_embedding / np.linalg.norm(buyer_embedding)
        seller_norm = seller_embedding / np.linalg.norm(seller_embedding)
        
        # Current similarity (what we want to reduce)
        current_similarity = float(np.dot(buyer_norm, seller_norm))
        
        # Adjustment direction: push away from seller
        # This is simply the negative of the seller direction component in buyer space
        direction_vector = seller_norm - (np.dot(seller_norm, buyer_norm) * buyer_norm)
        
        # If direction is zero (parallel vectors), use random orthogonal
        dir_magnitude = np.linalg.norm(direction_vector)
        if dir_magnitude < 1e-8:
            # Vectors are parallel, create perpendicular direction
            direction_vector = np.random.randn(len(buyer_embedding))
            direction_vector = direction_vector - np.dot(direction_vector, buyer_norm) * buyer_norm
            dir_magnitude = np.linalg.norm(direction_vector)
        
        direction_unit = direction_vector / dir_magnitude
        
        # Scale magnitude by similarity and severity
        severity_multiplier = self._extract_severity(rejection_reason)
        magnitude = self.LEARNING_RATE * current_similarity * severity_multiplier
        
        adjustment_vector = -direction_unit * magnitude  # Negative to push away
        
        return {
            "vector": adjustment_vector,
            "magnitude": magnitude,
            "direction": "away_from_seller",
            "similarity_before": current_similarity,
            "severity_factor": severity_multiplier
        }
    
    def _extract_severity(self, rejection_reason: str) -> float:
        """
        Extract rejection severity from reason text.
        Returns multiplier between 0.5 (mild) and 2.0 (severe).
        """
        reason_lower = rejection_reason.lower()
        
        # Strong negative indicators = higher severity
        strong_terms = ["never", "wrong", "terrible", "completely", "fundamentally"]
        medium_terms = ["mismatch", "not fit", "incorrect", "poor"]
        mild_terms = ["prefer", "slight", "minor", "could be"]
        
        if any(term in reason_lower for term in strong_terms):
            return 2.0
        elif any(term in reason_lower for term in medium_terms):
            return 1.5
        elif any(term in reason_lower for term in mild_terms):
            return 0.5
        else:
            return 1.0  # Default severity
    
    def _apply_with_drift_protection(
        self,
        original: np.ndarray,
        adjustment: np.ndarray
    ) -> np.ndarray:
        """
        Apply adjustment with cumulative drift protection.
        
        Prevents embedding from drifting too far from its original
        semantic meaning through repeated corrections.
        """
        refined = original + adjustment
        
        # Normalize to maintain unit magnitude (for cosine similarity)
        original_magnitude = np.linalg.norm(original)
        refined_magnitude = np.linalg.norm(refined)
        
        # If refined magnitude deviates too much, scale back
        max_magnitude = original_magnitude * (1 + self.MAX_CUMULATIVE_DRIFT)
        min_magnitude = original_magnitude * (1 - self.MAX_CUMULATIVE_DRIFT)
        
        if refined_magnitude > max_magnitude:
            refined = refined * (max_magnitude / refined_magnitude)
        elif refined_magnitude < min_magnitude:
            refined = refined * (min_magnitude / refined_magnitude)
        
        return refined.tolist()
    
    async def _load_buyer(self, buyer_id: str) -> Optional[ExternalBuyer]:
        """Load buyer record with embedding."""
        # Handle EXT- prefix if present
        actual_id = buyer_id
        if isinstance(buyer_id, str) and buyer_id.startswith("EXT-"):
            actual_id = int(buyer_id.replace("EXT-", ""))
            stmt = select(ExternalBuyer).filter(ExternalBuyer.id == actual_id)
        else:
            # If not external, it's a Company actings as buyer
            # But ExternalBuyer has the thesis embedding we refine
            # For now, we only refine ExternalBuyers as per this service's logic
            try:
                stmt = select(ExternalBuyer).filter(ExternalBuyer.id == int(actual_id))
            except:
                return None
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _load_seller(self, seller_id: str) -> Optional[Company]:
        """Load seller/company record."""
        stmt = select(Company).filter(Company.client_id == seller_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()
    
    async def _get_seller_embedding(self, seller: Company) -> np.ndarray:
        """
        Get or generate seller profile embedding.
        Uses cached embedding if available, otherwise generates from profile.
        """
        # Check if seller has cached embedding
        if hasattr(seller, 'profile_embedding') and seller.profile_embedding:
            return np.array(seller.profile_embedding)
        
        # Generate from profile data
        profile_text = self._serialize_profile(seller)
        embedding = await self.provider.embed_query(profile_text)
        return np.array(embedding)
    
    def _serialize_profile(self, seller: Company) -> str:
        """Convert seller profile to text for embedding."""
        profile = seller.profile_data or {}
        parts = [
            seller.name or "",
            profile.get("narrative", ""),
            profile.get("business_context", {}).get("industry", ""),
            profile.get("business_context", {}).get("specialization", ""),
            f"Revenue: {seller.revenue}" if seller.revenue else ""
        ]
        return " ".join(filter(None, parts))
    
    async def _persist_refined_embedding(self, buyer_id: int, embedding: List[float]) -> None:
        """Update buyer's thesis embedding in database."""
        stmt = (
            update(ExternalBuyer)
            .where(ExternalBuyer.id == buyer_id)
            .values(investment_thesis_embedding=embedding)
        )
        await self.db.execute(stmt)
        await self.db.commit()
        logger.info(f"Persisted refined embedding for buyer id={buyer_id}")
    
    async def _record_refinement_history(
        self,
        rm_id: str,
        buyer_id: str,
        deal_id: int,
        drift_magnitude: float
    ) -> None:
        """Record refinement in AIPreference for audit trail."""
        pref = AIPreference(
            rm_id=rm_id,
            preference_type="embedding_refinement",
            preference_key=f"buyer_drift_{buyer_id}",
            preference_value={
                "drift_magnitude": drift_magnitude,
                "deal_id": deal_id,
                "action": "contrastive_adjustment"
            },
            learned_from_deal_id=deal_id
        )
        self.db.add(pref)
        await self.db.commit()


# Factory function for easy instantiation
def get_embedding_refiner(db: AsyncSession) -> EmbeddingRefiner:
    """Get configured EmbeddingRefiner instance."""
    return EmbeddingRefiner(db=db)
