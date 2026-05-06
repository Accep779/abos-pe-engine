from database import get_session
from models import DealOpportunity
from sqlalchemy import select
from datetime import datetime
import asyncio


def check_autopilot_deals():
    """
    Periodic task to auto-advance deals with autopilot enabled and confidence >= 90%.
    Should be configured in Celery Beat to run every 5 minutes.
    """
    async def _check():
        async with get_session() as db:
            # Find deals with autopilot enabled, high confidence, and in PENDING_REVIEW
            result = await db.execute(
                select(DealOpportunity).where(
                    DealOpportunity.autopilot_enabled == True,
                    DealOpportunity.match_score >= 90,
                    DealOpportunity.stage == "PENDING_REVIEW"
                )
            )
            deals = result.scalars().all()
            
            if not deals:
                return {"advanced": 0}
            
            from services.deal_flow import get_deal_flow
            flow = get_deal_flow(db)
            
            advanced_count = 0
            for deal in deals:
                try:
                    await flow.transition_deal(
                        deal_id=deal.id,
                        new_stage="APPROVED",
                        rm_id="AI_AUTOPILOT",
                        notes=f"Auto-approved via autopilot (confidence: {float(deal.match_score)}%)",
                        metadata={"autopilot": True, "confidence": float(deal.match_score)}
                    )
                    
                    deal.last_auto_action_at = datetime.utcnow()
                    await db.commit()
                    
                    # Emit Socket.IO event to notify user
                    try:
                        from services.socket_manager import socket_manager
                        if deal.assigned_rm:
                            await socket_manager.emit_to_user(
                                deal.assigned_rm,
                                "deal_updated",
                                {
                                    "deal_id": deal.id,
                                    "stage": "APPROVED",
                                    "auto_advanced": True,
                                    "deal_name": f"{deal.seller_id} x {deal.buyer_id}"
                                }
                            )
                    except Exception as e:
                        print(f"Socket.IO emit failed: {e}")
                    
                    advanced_count += 1
                    
                except Exception as e:
                    print(f"Failed to auto-advance deal {deal.id}: {e}")
                    # Continue with next deal
                    continue
            
            return {"advanced": advanced_count, "total_checked": len(deals)}
    
    # Run async function
    loop = asyncio.get_event_loop()
    result = loop.run_until_complete(_check())
    return result
