"""
Deal Flow Service - Orchestrates stage transitions and automated triggers
Phase 6: Integration & Polish (OffDeal Response)

Centralizes:
1. Speed instrumentation (instrument_transition)
2. Automated triggers (CIM generation, Audit archiving)
3. State machine enforcement
"""
import logging
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, text
from typing import Optional, Dict, Any, List
from fastapi import BackgroundTasks

from models import DealOpportunity, DealStageHistory, RMAction
from services.subsystem_logger import get_logger
from services.cim_generator import CIMGenerator
from services.audit_export import AuditExporter

logger = get_logger("services.deal_flow")

class DealFlowService:
    def __init__(self, db: AsyncSession):
        self.db = db
        
    async def transition_deal(
        self, 
        deal_id: int, 
        new_stage: str, 
        rm_id: str, 
        notes: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        background_tasks: Optional[BackgroundTasks] = None,
        outcome_category: str = "success",
        rejection_reason: Optional[str] = None,
        rejection_category: Optional[str] = None
    ) -> DealOpportunity:
        """
        Main entry point for moving a deal through its lifecycle.
        Handles instrumentation and side effects.
        """
        deal = self.db.query(DealOpportunity).filter(DealOpportunity.id == deal_id).first()
        if not deal:
            raise ValueError(f"Deal {deal_id} not found")
            
        old_stage = deal.stage
        if old_stage == new_stage:
            return deal # Return the deal object as per new return type
            
        # 1. Validate State Machine
        try:
            deal.validate_transition(new_stage)
        except ValueError as e:
            logger.warning(f"Invalid transition attempted: {e}")
            raise
            
        # 2. Instrument: Close current stage history
        await self._instrument_exit(deal_id, old_stage)
        
        # 3. Apply Transition
        deal.stage = new_stage
        if new_stage in ['APPROVED', 'REJECTED']:
            deal.reviewed_by = rm_id
            deal.reviewed_at = datetime.utcnow()
            deal.rm_notes = notes
            
        # 4. Instrument Entry
        await self._instrument_entry(
            deal_id, new_stage, rm_id, 
            outcome_category=outcome_category,
            rejection_reason=rejection_reason,
            rejection_category=rejection_category
        )
        
        # 5. Side Effects (Durable Celery Tasks)
        await self._handle_triggers(deal, new_stage, rm_id)
        
        await self.db.commit() # Commit deal state changes and history before logging action
        
        # 6. Audit Log
        action = RMAction(
            rm_id=rm_id,
            action_type='STAGE_TRANSITION',
            deal_id=deal_id,
            metadata_json={
                "old_stage": old_stage,
                "new_stage": new_stage,
                "notes": notes,
                "meta": metadata
            }
        )
        self.db.add(action)
        self.db.commit()
        
        logger.info(f"Deal {deal_id} transitioned: {old_stage} -> {new_stage} by {rm_id}")
        return deal

    async def _instrument_entry(
        self, 
        deal_id: int, 
        stage: str, 
        rm_id: str,
        outcome_category: str = "success",
        rejection_reason: Optional[str] = None,
        rejection_category: Optional[str] = None
    ):
        """Log entry into a new stage with outcome classification."""
        history = DealStageHistory(
            deal_id=deal_id,
            stage=stage,
            rm_id=rm_id,
            outcome_category=outcome_category,
            rejection_reason=rejection_reason,
            rejection_category=rejection_category,
            entered_at=datetime.utcnow()
        )
        self.db.add(history)
        # Flush to get ID if needed, but committing later is fine
        
    async def _instrument_exit(self, deal_id: int, stage: str):
        """Close the most recent stage history record for this stage."""
        now = datetime.utcnow()
        # Find the active record for this deal and stage (the ones without exited_at)
        history = self.db.query(DealStageHistory).filter(
            DealStageHistory.deal_id == deal_id,
            DealStageHistory.stage == stage,
            DealStageHistory.exited_at == None
        ).order_by(DealStageHistory.entered_at.desc()).first()
        
        if history:
            history.exited_at = now
            delta = now - history.entered_at
            history.duration_seconds = int(delta.total_seconds())
            
    async def _handle_triggers(
        self, 
        deal: DealOpportunity, 
        stage: str, 
        rm_id: str,
        background_tasks: Optional[BackgroundTasks] = None # Deprecated in favor of Celery
    ):
        """Trigger durable background tasks via Celery and cross-service APIs."""
        from tasks import generate_cim_task, generate_audit_task
        import httpx
        import os
        
        # 1. Trigger CIM Generation on APPROVAL
        if stage == 'APPROVED':
            logger.info(f"Queuing CIM Generation task for Deal {deal.id}")
            generate_cim_task.delay(deal.id)

            # 2. Trigger Cross-Service Intake to Cephly (The Acquisition Pipeline)
            cephly_url = os.getenv("CEPHLY_INTAKE_URL", "http://cephly-temporal:8000/api/deals/intake")
            try:
                # Fetch seller info for intake
                from models import Company
                seller = self.db.query(Company).filter(Company.client_id == deal.seller_id).first()
                if seller:
                    payload = {
                        "name": seller.name,
                        "valuation": str(deal.match_score), # Using match score as proxy for valuation context
                        "seller_motivation": (seller.profile_data or {}).get("radar_motivation", "Medium"),
                    }
                    async with httpx.AsyncClient(timeout=10.0) as client:
                        response = await client.post(cephly_url, json=payload)
                        if response.status_code == 202:
                            logger.info(f"Successfully intaken Deal {deal.id} into Cephly pipeline")
                        else:
                            logger.error(f"Failed to intake Deal {deal.id} to Cephly: {response.status_code}")
            except Exception as e:
                logger.error(f"Cross-service intake error: {e}")

        # 3. Trigger Audit Archiving on CLOSED
        if stage == 'CLOSED':
            logger.info(f"Queuing Audit Archiving task for Deal {deal.id}")
            generate_audit_task.delay(deal.id)

def get_deal_flow(db: AsyncSession) -> DealFlowService:
    return DealFlowService(db)
