import logging
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from decimal import Decimal
from sqlalchemy import select, func
from database import async_session_maker
from models import DealOpportunity, Company

logger = logging.getLogger(__name__)

class AttributionService:
    """
    Tracks the 'Value Identified' by the VATE matching engine.
    Attributes strategic opportunities to specific AI profiling runs.
    """
    
    def __init__(self, bank_id: str):
        self.bank_id = bank_id

    async def get_impact_metrics(self) -> dict:
        """Calculates total deal volume and coverage metrics for the bank."""
        async with async_session_maker() as session:
            # 1. Total Volume Identified ($ Value of potential deals)
            volume_result = await session.execute(
                select(func.sum(Company.revenue))
                .join(DealOpportunity, Company.client_id == DealOpportunity.seller_id)
                .where(Company.bank_id == self.bank_id)
            )
            total_volume = volume_result.scalar() or Decimal("0.00")
            
            # 2. Match Coverage (%)
            total_companies = await session.execute(
                select(func.count(Company.id)).where(Company.bank_id == self.bank_id)
            )
            matched_companies = await session.execute(
                select(func.count(func.distinct(DealOpportunity.seller_id)))
                .where(DealOpportunity.bank_id == self.bank_id)
            )
            
            coverage = (matched_companies.scalar() / total_companies.scalar() * 100) if total_companies.scalar() > 0 else 0
            
            return {
                "total_volume_identified": float(total_volume),
                "portfolio_coverage_percent": round(float(coverage), 2),
                "active_opportunities": matched_companies.scalar()
            }
