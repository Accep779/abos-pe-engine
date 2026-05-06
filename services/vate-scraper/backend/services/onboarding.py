from datetime import datetime
from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from models import Company
from tasks import profile_company_task
from services.audit_logger import AuditLogger
from services.subsystem_logger import get_logger

logger = get_logger("services.onboarding")

class OnboardingOrchestrator:
    """
    Orchestrates the bulk ingestion and profiling of new client portfolios.
    Fires background tasks and ensures auditability.
    """
    
    def __init__(self, db: AsyncSession):
        self.db = db

    async def onboard_portfolio(self, bank_id: str, companies: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Process a list of companies for a specific bank.
        """
        batch_id = f"ONBOARD_{bank_id}_{int(datetime.utcnow().timestamp())}"
        count = len(companies)
        
        await AuditLogger.log_system_event(
            "PORTFOLIO_ONBOARDING_STARTED",
            metadata={"bank_id": bank_id, "batch_id": batch_id, "company_count": count}
        )
        
        logger.info(f"Starting bulk onboarding for Bank[{bank_id}]: {count} companies.")
        
        task_ids = []
        for company_data in companies:
            # 1. Create initial company record if it doesn't exist
            # (Assuming company_data contains client_id, name, etc.)
            # For the pilot, we trigger the profiling task which handles upsert/init logic
            
            # 2. Trigger async profiling
            # We pass the metadata to the Celery task
            task = profile_company_task.delay(company_data['client_id'], bank_id)
            task_ids.append(task.id)
            
        await AuditLogger.log_system_event(
            "PORTFOLIO_ONBOARDING_QUEUED",
            metadata={"batch_id": batch_id, "task_count": len(task_ids)}
        )
        
        return {
            "batch_id": batch_id,
            "status": "QUEUED",
            "count": count,
            "tasks": task_ids
        }
