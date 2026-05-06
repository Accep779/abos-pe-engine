from fastapi import APIRouter, Depends, Header, HTTPException, Request
from services.billing import BillingService
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from database import get_db
from models import User, Organization
from auth import get_current_user

router = APIRouter(prefix="/billing", tags=["Billing"])
billing_service = BillingService()

@router.get("/status")
async def get_billing_status(
    db: AsyncSession = Depends(get_db),
    current_user_sub: str = Depends(get_current_user)
):
    """Real billing status from DB"""
    user = (await db.execute(select(User).where(User.id == current_user_sub))).scalars().first()
    if not user or not user.organization_id:
        return {"status": "inactive", "plan": "none", "days_remaining": 0}
        
    org = (await db.execute(select(Organization).where(Organization.id == user.organization_id))).scalars().first()
    
    return {
        "status": "active" if org.plan in ["pro", "enterprise"] else "free",
        "plan": org.plan,
        "days_remaining": 30 # TODO: Calculate real days from subscription_end_date
    }

@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    stripe_signature: str = Header(None),
    db: AsyncSession = Depends(get_db)
):
    """Handle Stripe Webhooks"""
    if not stripe_signature:
        raise HTTPException(status_code=400, detail="Missing Stripe Signature")
        
    payload = await request.body()
    
    try:
        await billing_service.handle_webhook(payload, stripe_signature, db)
        await db.commit()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
    return {"status": "received"}
