from typing import List, Dict, Any, Optional
from sqlalchemy import select, text
from database import engine
from models import ExternalBuyer
from services.embeddings import get_embedding_provider, EmbeddingProvider
import logging

logger = logging.getLogger(__name__)

class ExternalBuyerService:
    """
    Manages External Buyer (PE/Strategic) search and matching.
    """
    def __init__(self, provider: Optional[EmbeddingProvider] = None):
        self.provider = provider or get_embedding_provider()

    async def find_potential_buyers(
        self, 
        seller_profile_text: str, 
        seller_revenue: float, 
        limit: int = 3
    ) -> List[Dict[str, Any]]:
        """
        Finds external buyers matching the seller's profile and financials.
        
        Args:
            seller_profile_text: Combined strings of seller's industry, narrative, etc. for vector matching.
            seller_revenue: The seller's revenue to check against buyer's min/max criteria.
            limit: Max results to return.
            
        Returns:
            List of matching ExternalBuyer dicts with scores.
        """
        # 1. Generate embedding for the seller
        query_vector = await self.provider.embed_query(seller_profile_text)
        
        # 2. Execute Search
        # Filters:
        # - Revenue fits within buyer's range (or is null, implying no restriction)
        # - Score based on cosine distance (l2 distance for nomic usually, assuming pgvector <=> operator)
        
        stmt = text("""
            SELECT 
                id,
                name,
                buyer_type,
                website,
                contact_email,
                investment_thesis,
                1 - (investment_thesis_embedding <=> :vector) as match_score,
                enrichment_confidence
            FROM external_buyers
            WHERE 
                (min_revenue IS NULL OR min_revenue <= :revenue)
                AND (max_revenue IS NULL OR max_revenue >= :revenue)
            ORDER BY match_score DESC
            LIMIT :limit
        """)
        
        async with engine.connect() as conn:
            result = await conn.execute(stmt, {
                "vector": str(query_vector),
                "revenue": seller_revenue,
                "limit": limit
            })
            
            matches = []
            for row in result.mappings():
                matches.append(dict(row))
                
            return matches
