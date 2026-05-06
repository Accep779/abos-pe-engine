"""
AI Matching Service

Uses vector similarity (pgvector) to find semantically matching buyers for sellers.
Generates match scores and rationale based on profile alignment.
"""

from typing import List, Dict, Any, Optional
from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker, engine
from models import Company, DealOpportunity, ExternalBuyer
from services.embeddings import get_embedding_provider, EmbeddingProvider
from decimal import Decimal
import json
import logging

logger = logging.getLogger(__name__)


class AIBuyerMatcher:
    """
    AI-powered buyer matching using vector similarity.
    Matches sellers to buyers based on semantic profile alignment.
    """

    def __init__(self, provider: Optional[EmbeddingProvider] = None):
        self.provider = provider or get_embedding_provider()

    async def find_matching_buyers(
        self,
        seller_id: str,
        limit: int = 10,
        min_score: float = 0.6
    ) -> List[Dict[str, Any]]:
        """
        Find semantically matching buyers for a seller using vector similarity.

        Args:
            seller_id: The client_id of the seller company
            limit: Maximum number of matches to return
            min_score: Minimum similarity threshold (0-1)

        Returns:
            List of matching buyers with scores and rationale
        """
        async with async_session_maker() as db:
            # 1. Get seller profile and embedding
            seller = await self._get_seller(db, seller_id)
            if not seller:
                raise ValueError(f"Seller {seller_id} not found")

            if not seller.get("embedding"):
                # Generate embedding from seller profile
                seller_text = self._company_to_text(seller)
                seller_embedding = await self.provider.embed_query(seller_text)
            else:
                seller_embedding = seller["embedding"]

            # 2. Find matching buyers using vector similarity
            portfolio_matches = await self._vector_search_buyers(
                db, seller_embedding, seller.get("industry"), limit, min_score
            )

            # 3. Also search external buyers if available
            external_matches = await self._search_external_buyers(
                db, seller_embedding, limit // 2, min_score
            )

            # 4. Combine and rank
            all_matches = portfolio_matches + external_matches
            all_matches.sort(key=lambda x: x["match_score"], reverse=True)

            # 5. Generate rationale for top matches
            top_matches = all_matches[:limit]
            for match in top_matches:
                match["rationale"] = self._generate_rationale(seller, match)

            return top_matches

    async def _get_seller(self, db: AsyncSession, seller_id: str) -> Optional[Dict]:
        """Fetch seller company with profile data."""
        result = await db.execute(
            select(Company).where(Company.client_id == seller_id)
        )
        company = result.scalars().first()

        if not company:
            return None

        return {
            "client_id": company.client_id,
            "name": company.name,
            "industry": company.profile_data.get("industry") if company.profile_data else None,
            "revenue": float(company.revenue) if company.revenue else 0,
            "profile_data": company.profile_data or {},
            "embedding": company.embedding.tolist() if company.embedding else None
        }

    async def _vector_search_buyers(
        self,
        db: AsyncSession,
        query_embedding: List[float],
        industry: Optional[str],
        limit: int,
        min_score: float
    ) -> List[Dict[str, Any]]:
        """Search portfolio companies with BUYER role using vector similarity."""

        # Use pgvector cosine similarity (<=> operator returns distance, so 1 - distance = similarity)
        sql = text("""
            SELECT
                c.client_id,
                c.name,
                c.profile_data,
                c.revenue,
                c.cash_available,
                1 - (c.embedding <=> :embedding) as similarity_score
            FROM companies c
            WHERE c.role = 'BUYER'
            AND c.embedding IS NOT NULL
            ORDER BY c.embedding <=> :embedding
            LIMIT :limit
        """)

        result = await db.execute(sql, {
            "embedding": str(query_embedding),
            "limit": limit * 2  # Fetch more for filtering
        })

        matches = []
        for row in result:
            similarity = float(row.similarity_score)
            if similarity >= min_score:
                profile_data = row.profile_data or {}
                matches.append({
                    "buyer_id": row.client_id,
                    "buyer_name": row.name,
                    "buyer_type": "Portfolio Buyer",
                    "match_score": round(similarity * 100, 1),
                    "revenue": float(row.revenue) if row.revenue else 0,
                    "cash_available": float(row.cash_available) if row.cash_available else 0,
                    "industry": profile_data.get("industry", "Unknown"),
                    "profile_data": profile_data,
                    "source": "portfolio"
                })

        return matches[:limit]

    async def _search_external_buyers(
        self,
        db: AsyncSession,
        query_embedding: List[float],
        limit: int,
        min_score: float
    ) -> List[Dict[str, Any]]:
        """Search external buyers (PE firms, strategics) using vector similarity."""

        # Check if external_buyers table has embeddings
        sql = text("""
            SELECT
                eb.id,
                eb.name,
                eb.buyer_type,
                eb.investment_thesis,
                eb.target_industries,
                eb.min_revenue,
                eb.max_revenue,
                1 - (eb.investment_thesis_embedding <=> :embedding) as similarity_score
            FROM external_buyers eb
            WHERE eb.investment_thesis_embedding IS NOT NULL
            ORDER BY eb.investment_thesis_embedding <=> :embedding
            LIMIT :limit
        """)

        try:
            result = await db.execute(sql, {
                "embedding": str(query_embedding),
                "limit": limit
            })

            matches = []
            for row in result:
                similarity = float(row.similarity_score)
                if similarity >= min_score:
                    matches.append({
                        "buyer_id": f"external_{row.id}",
                        "buyer_name": row.name,
                        "buyer_type": row.buyer_type or "External Buyer",
                        "match_score": round(similarity * 100, 1),
                        "investment_thesis": row.investment_thesis,
                        "target_industries": row.target_industries,
                        "revenue_range": {
                            "min": float(row.min_revenue) if row.min_revenue else 0,
                            "max": float(row.max_revenue) if row.max_revenue else float('inf')
                        },
                        "source": "external"
                    })

            return matches
        except Exception as e:
            logger.warning(f"External buyer search failed (table may not exist): {e}")
            return []

    def _company_to_text(self, company: Dict) -> str:
        """Convert company profile to text for embedding generation."""
        profile = company.get("profile_data", {})

        parts = [
            f"Company: {company.get('name', '')}",
            f"Industry: {profile.get('industry', '')}",
            f"Sub-industry: {profile.get('sub_industry', '')}",
            f"Description: {profile.get('description', '')}",
            f"Investment Thesis: {profile.get('investment_thesis', '')}",
            f"Target Industries: {', '.join(profile.get('target_industries', []))}",
            f"Geography: {profile.get('location', '')}",
        ]

        return " ".join(filter(None, parts))

    def _generate_rationale(self, seller: Dict, buyer: Dict) -> str:
        """Generate match rationale based on profile alignment."""
        seller_profile = seller.get("profile_data", {})
        buyer_profile = buyer.get("profile_data", {})

        alignment_points = []

        # Industry alignment
        seller_industry = seller_profile.get("industry")
        buyer_industry = buyer_profile.get("industry")
        if seller_industry and buyer_industry:
            if seller_industry.lower() == buyer_industry.lower():
                alignment_points.append(f"Direct industry match in {seller_industry}")
            else:
                alignment_points.append(f"Cross-sector opportunity: {seller_industry} + {buyer_industry}")

        # Revenue fit
        seller_revenue = seller.get("revenue", 0)
        buyer_cash = buyer.get("cash_available", 0)
        if seller_revenue > 0 and buyer_cash > 0:
            if buyer_cash >= seller_revenue * 0.5:
                alignment_points.append("Buyer has sufficient capital for acquisition")

        # Strategic rationale from match score
        score = buyer.get("match_score", 0)
        if score >= 85:
            alignment_points.append("Strong strategic fit with high semantic alignment")
        elif score >= 70:
            alignment_points.append("Good strategic fit with complementary positioning")

        if not alignment_points:
            return "Potential match based on profile similarity"

        return "; ".join(alignment_points[:3])

    async def create_deal_opportunities(
        self,
        seller_id: str,
        matches: List[Dict[str, Any]],
        autopilot: bool = False
    ) -> List[int]:
        """
        Create DealOpportunity and AIRecommendation records for top matches.

        Returns:
            List of created deal IDs
        """
        from models import AIRecommendation

        async with async_session_maker() as db:
            deal_ids = []

            for match in matches[:5]:  # Only create deals for top 5
                buyer_id = match.get("buyer_id")

                # Check if deal already exists
                existing = await db.execute(
                    select(DealOpportunity).where(
                        DealOpportunity.seller_id == seller_id,
                        DealOpportunity.buyer_id == buyer_id
                    )
                )
                if existing.scalar_one_or_none():
                    continue

                # Create new deal
                deal = DealOpportunity(
                    seller_id=seller_id,
                    buyer_id=buyer_id,
                    match_score=Decimal(str(match.get("match_score", 0) / 100)),
                    stage="PENDING_REVIEW",
                    autopilot_enabled=autopilot,
                    synergy_type="STRATEGIC",
                    rationale=match.get("rationale", ""),
                    confidence_score=Decimal(str(match.get("match_score", 0) / 100))
                )

                db.add(deal)
                await db.flush()  # Get the deal ID
                deal_ids.append(deal.id)

                # Create AI Recommendation for review queue
                match_score = match.get("match_score", 0)
                ai_rec = AIRecommendation(
                    deal_id=deal.id,
                    recommended_action="APPROVE" if match_score >= 70 else "REJECT",
                    reasoning=match.get("rationale", f"Match score: {match_score}%"),
                    confidence=Decimal(str(min(match_score / 100, 0.99))),
                    analysis_data={
                        "match_score": match_score,
                        "seller_id": seller_id,
                        "buyer_id": buyer_id,
                        "buyer_name": match.get("buyer_name"),
                        "buyer_type": match.get("buyer_type"),
                        "match_source": match.get("source", "portfolio"),
                    },
                    status="PENDING_REVIEW",
                    created_by_agent="AIBuyerMatcher",
                )
                db.add(ai_rec)

                # Log the match creation
                logger.info(
                    f"Created deal {deal.id} and AI recommendation for match: "
                    f"{seller_id} -> {buyer_id} (score: {match_score}%)"
                )

            await db.commit()
            return deal_ids


# Singleton instance
_matcher_instance: Optional[AIBuyerMatcher] = None


def get_matcher() -> AIBuyerMatcher:
    """Get or create singleton matcher instance."""
    global _matcher_instance
    if _matcher_instance is None:
        _matcher_instance = AIBuyerMatcher()
    return _matcher_instance
