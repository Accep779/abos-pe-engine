from datetime import datetime, timedelta
from database import async_session_maker
from models import Company, DealOpportunity
from sqlalchemy import select, func

class MVPMetrics:
    """Key metrics for product-market fit - MVP version using available tables."""
    
    async def get_daily_metrics(self) -> dict:
        async with async_session_maker() as db:
            return {
                # Acquisition (companies)
                'signups_today': await self._count_companies(db, days=1),
                'signups_7d': await self._count_companies(db, days=7),
                'signups_30d': await self._count_companies(db, days=30),
                
                # Activation (deals)
                'companies_uploaded_today': await self._count_uploads(db, days=1),
                'activation_rate': 0.0,  # Simplified MVP
                
                # Engagement
                'matches_generated_today': await self._count_matches(db, days=1),
                
                # Quality
                'match_approval_rate': await self._calculate_approval_rate(db),
                
                # Metadata
                'generated_at': datetime.utcnow().isoformat()
            }
    
    async def _count_companies(self, db, days: int) -> int:
        """Count companies in the last N days."""
        start_date = datetime.utcnow() - timedelta(days=days)
        result = await db.execute(
            select(func.count(Company.client_id)).where(Company.created_at >= start_date)
        )
        return result.scalar() or 0

    async def _count_uploads(self, db, days: int) -> int:
        """Count companies in the last N days."""
        start_date = datetime.utcnow() - timedelta(days=days)
        result = await db.execute(
            select(func.count(Company.client_id)).where(Company.created_at >= start_date)
        )
        return result.scalar() or 0

    async def _count_matches(self, db, days: int) -> int:
        """Count deal opportunities in the last N days."""
        start_date = datetime.utcnow() - timedelta(days=days)
        result = await db.execute(
            select(func.count(DealOpportunity.id)).where(DealOpportunity.created_at >= start_date)
        )
        return result.scalar() or 0
    
    async def _calculate_approval_rate(self, db) -> float:
        """% of deals that are APPROVED."""
        total_res = await db.execute(select(func.count(DealOpportunity.id)))
        total = total_res.scalar() or 0
        if total == 0: 
            return 0.0
        
        approved_res = await db.execute(
            select(func.count(DealOpportunity.id)).where(DealOpportunity.stage == 'APPROVED')
        )
        approved = approved_res.scalar() or 0
        
        return round((approved / total) * 100, 2)
