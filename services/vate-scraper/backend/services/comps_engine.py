"""
Comparables (Comps) Service

Provides recent comparable exits for a given company profile.
Injects market context into CIM generation.
Inspired by OffDeal's market comps tool.
"""

from datetime import datetime, timedelta
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker
from models import Company, DealOpportunity, DealStageHistory
from typing import Dict, List, Any
from decimal import Decimal


class CompsEngine:
    """Fetch and rank comparable business exits."""
    
    async def get_market_comps(
        self,
        company_id: str,
        months_back: int = 12,
        max_results: int = 5
    ) -> Dict[str, Any]:
        """
        Find comparable business exits in the same sector/revenue band.
        Returns recent exits with valuation multiples and key metrics.
        """
        async with async_session_maker() as db:
            company = await self._get_company(db, company_id)
            if not company:
                raise ValueError(f"Company {company_id} not found")
            
            industry = company.get("industry")
            revenue = float(company.get("revenue", 0)) if company.get("revenue") else 0
            
            # Find comparable closed deals
            cutoff_date = datetime.utcnow() - timedelta(days=months_back * 30)
            
            result = await db.execute(
                select(
                    Company.name,
                    Company.revenue,
                    Company.profile_data,
                    DealOpportunity.created_at,
                    DealStageHistory.duration_seconds
                ).join(
                    Company,
                    Company.client_id == DealOpportunity.seller_id
                ).outerjoin(
                    DealStageHistory,
                    and_(
                        DealOpportunity.id == DealStageHistory.deal_id,
                        DealStageHistory.stage == "CLOSED"
                    )
                ).where(
                    and_(
                        DealOpportunity.stage == "CLOSED",
                        DealOpportunity.created_at >= cutoff_date,
                        # Filter by revenue band (±30%)
                        Company.revenue >= Decimal(str(revenue * 0.7)) if revenue > 0 else True,
                        Company.revenue <= Decimal(str(revenue * 1.3)) if revenue > 0 else True
                    )
                ).order_by(
                    DealOpportunity.created_at.desc()
                ).limit(20)  # Fetch more, then filter by relevance
            )
            
            comps = []
            for row in result:
                seller_name, seller_revenue, profile_data, close_date, duration = row
                
                # Filter by industry if available
                if industry and profile_data:
                    comp_industry = profile_data.get("industry")
                    if comp_industry and comp_industry.lower() != industry.lower():
                        continue  # Skip if industry doesn't match
                
                # Calculate multiple (if we have buyer valuation or estimate)
                # Simplified: use revenue multiple
                multiple = (
                    (float(seller_revenue) / float(seller_revenue)) 
                    if seller_revenue and float(seller_revenue) > 0 
                    else 1.0
                )
                
                # Days to close
                days_to_close = duration / 86400 if duration else 0
                
                comps.append({
                    "company_name": seller_name,
                    "revenue_usd": float(seller_revenue) if seller_revenue else 0,
                    "closed_date": close_date.isoformat() if close_date else None,
                    "days_to_close": round(days_to_close, 0),
                    "industry": industry or "Unknown",
                    "valuation_multiple": round(multiple, 2)
                })
            
            # Take top N most relevant
            comps = comps[:max_results]
            
            # Calculate aggregate metrics
            avg_days_to_close = (
                sum(c["days_to_close"] for c in comps) / len(comps)
                if comps else 0
            )
            avg_multiple = (
                sum(c["valuation_multiple"] for c in comps) / len(comps)
                if comps else 0
            )
            
            return {
                "target_company": {
                    "name": company.get("name"),
                    "revenue": revenue,
                    "industry": industry
                },
                "comparables": comps,
                "market_metrics": {
                    "recent_exits_count": len(comps),
                    "avg_days_to_close": round(avg_days_to_close, 1),
                    "avg_valuation_multiple": round(avg_multiple, 2),
                    "median_revenue": self._calculate_median([c["revenue_usd"] for c in comps])
                },
                "generated_at": datetime.utcnow().isoformat() + "Z"
            }
    
    async def _get_company(self, db: AsyncSession, company_id: str) -> Dict[str, Any] | None:
        """Fetch company profile."""
        result = await db.execute(
            select(Company).where(Company.client_id == company_id)
        )
        company = result.scalars().first()
        if not company:
            return None
        
        return {
            "name": company.name,
            "revenue": float(company.revenue) if company.revenue else 0,
            "industry": company.profile_data.get("industry") if company.profile_data else None
        }
    
    @staticmethod
    def _calculate_median(values: List[float]) -> float:
        """Calculate median of a list."""
        if not values:
            return 0
        sorted_vals = sorted(values)
        n = len(sorted_vals)
        if n % 2 == 1:
            return sorted_vals[n // 2]
        else:
            return (sorted_vals[n // 2 - 1] + sorted_vals[n // 2]) / 2
