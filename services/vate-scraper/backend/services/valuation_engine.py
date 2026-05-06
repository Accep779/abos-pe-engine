"""
Business Valuation Service

Estimates company valuation based on industry multiples and comparable exits.
Inspired by OffDeal's instant valuation tool (sub-60 second turnaround).
"""

from datetime import datetime, timedelta
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from database import async_session_maker
from models import Company, DealOpportunity
from decimal import Decimal
from typing import Dict, List, Any, Optional


# Industry valuation multiples (based on median M&A data)
# Real implementation would fetch from external DB or derive from historical closes
INDUSTRY_MULTIPLES = {
    "SaaS": {"revenue": 6.5, "ebitda": 12.0},
    "Fintech": {"revenue": 5.5, "ebitda": 11.0},
    "Healthcare": {"revenue": 4.5, "ebitda": 9.5},
    "E-commerce": {"revenue": 2.5, "ebitda": 8.0},
    "Industrial": {"revenue": 3.0, "ebitda": 7.5},
    "Staffing": {"revenue": 2.0, "ebitda": 6.0},
    "Default": {"revenue": 3.5, "ebitda": 8.0}
}


class ValuationEngine:
    """Estimate company valuation using multiple approaches."""
    
    async def estimate_valuation(self, company_id: str) -> Dict[str, Any]:
        """
        Estimate company valuation within 500ms.
        Returns value range, multiples, comparable exits, and valuation drivers.
        """
        async with async_session_maker() as db:
            company = await self._get_company(db, company_id)
            if not company:
                raise ValueError(f"Company {company_id} not found")
            
            # Extract key financials
            revenue = float(company.get("revenue", 0)) if company.get("revenue") else 0
            industry = company.get("industry", "Default")
            growth_profile = company.get("growth_profile", "normal")
            
            if revenue == 0:
                return {
                    "status": "insufficient_data",
                    "message": "Company revenue not available",
                    "generated_at": datetime.utcnow().isoformat() + "Z"
                }
            
            # Get industry multiples
            multiples = INDUSTRY_MULTIPLES.get(industry, INDUSTRY_MULTIPLES["Default"])
            
            # Calculate valuation range
            value_low = revenue * multiples["revenue"] * 0.85  # -15% discount
            value_high = revenue * multiples["revenue"] * 1.15  # +15% premium
            value_mid = (value_low + value_high) / 2
            
            # Apply growth profile adjustment
            if growth_profile == "high_growth":
                value_low *= 1.2
                value_high *= 1.2
            elif growth_profile == "declining":
                value_low *= 0.8
                value_high *= 0.8
            
            # Fetch comparable exits
            comps = await self._get_comparable_exits(db, industry, revenue)
            
            # Calculate valuation drivers (simplified)
            drivers = await self._extract_valuation_drivers(db, company)
            
            return {
                "company_id": company_id,
                "estimated_value": {
                    "low": round(value_low, 2),
                    "mid": round(value_mid, 2),
                    "high": round(value_high, 2),
                    "currency": "USD"
                },
                "multiples": {
                    "revenue": multiples["revenue"],
                    "ebitda": multiples["ebitda"]
                },
                "market_position": {
                    "revenue": revenue,
                    "industry": industry,
                    "growth_profile": growth_profile,
                    "comparable_exits_count": len(comps)
                },
                "comparable_exits": comps[:5],  # Top 5 similar exits
                "valuation_drivers": drivers,
                "generated_at": datetime.utcnow().isoformat() + "Z"
            }
    
    async def _get_company(self, db: AsyncSession, company_id: str) -> Optional[Dict[str, Any]]:
        """Fetch company profile data."""
        result = await db.execute(
            select(Company).where(Company.client_id == company_id)
        )
        company = result.scalars().first()
        if not company:
            return None
        
        return {
            "name": company.name,
            "revenue": company.revenue,
            "industry": company.profile_data.get("industry") if company.profile_data else None,
            "growth_profile": company.profile_data.get("growth_profile") if company.profile_data else "normal"
        }
    
    async def _get_comparable_exits(
        self,
        db: AsyncSession,
        industry: str,
        target_revenue: float
    ) -> List[Dict[str, Any]]:
        """
        Fetch comparable business exits in same industry and revenue band.
        Real implementation would query historical deal data.
        """
        # Simplified: use closed deals as comps
        revenue_low = target_revenue * 0.7
        revenue_high = target_revenue * 1.3
        
        result = await db.execute(
            select(
                Company.name,
                Company.revenue,
                DealOpportunity.match_score
            ).join(
                Company,
                Company.client_id == DealOpportunity.seller_id
            ).where(
                and_(
                    DealOpportunity.stage == "CLOSED",
                    Company.profile_data["industry"].astext == industry,
                    Company.revenue >= Decimal(str(revenue_low)),
                    Company.revenue <= Decimal(str(revenue_high))
                )
            ).order_by(DealOpportunity.created_at.desc()).limit(10)
        )
        
        comps = []
        for row in result:
            seller_name, seller_revenue, match_score = row
            if seller_revenue:
                multiple = float(match_score) / float(seller_revenue)  # Simplified: use match score as proxy for valuation
                comps.append({
                    "company": seller_name,
                    "revenue": float(seller_revenue),
                    "multiple": round(multiple, 2),
                    "closed_date": datetime.utcnow().isoformat()  # Would be actual close date
                })
        
        return comps
    
    async def _extract_valuation_drivers(
        self,
        db: AsyncSession,
        company: Dict[str, Any]
    ) -> List[Dict[str, str]]:
        """
        Extract factors that positively/negatively impact valuation.
        Simplified version; real system would analyze full company profile.
        """
        drivers = []
        
        # Revenue growth
        if company.get("growth_profile") == "high_growth":
            drivers.append({
                "factor": "High Revenue Growth",
                "impact": "positive",
                "description": "YoY growth >30% increases valuation multiple"
            })
        
        # Industry sector
        industry = company.get("industry", "Unknown")
        if industry in ["SaaS", "Fintech"]:
            drivers.append({
                "factor": f"{industry} Sector",
                "impact": "positive",
                "description": f"{industry} companies command premium multiples (5-7x revenue)"
            })
        
        # Market position
        drivers.append({
            "factor": "Market Position",
            "impact": "neutral",
            "description": "SMB positioning may reduce valuation but improves acquirer pool"
        })
        
        return drivers
