#!/usr/bin/env python3
"""
Billing API routes
"""
from typing import Optional, List
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization, User

router = APIRouter()


# ==================== MODELS ====================

# Plan models
class PlanFeature(BaseModel):
    feature: str


class PlanLimits(BaseModel):
    max_users: int
    max_calls_per_month: int
    max_leads: int
    api_access: bool
    custom_integrations: bool


class PlanResponse(BaseModel):
    id: str
    name: str
    description: str
    price_monthly: float
    price_yearly: float
    features: List[str]
    limits: PlanLimits
    popular: Optional[bool] = False


# Subscription models
class SubscriptionResponse(BaseModel):
    id: str
    plan_id: str
    plan_name: str
    status: str  # active, canceled, past_due, trialing
    current_period_start: str
    current_period_end: str
    cancel_at_period_end: bool


# Invoice models
class InvoiceResponse(BaseModel):
    id: str
    number: str
    amount: float
    currency: str
    status: str  # paid, pending, failed, void
    created_at: str
    paid_at: Optional[str] = None
    download_url: Optional[str] = None


# Usage models
class UsageMetricsResponse(BaseModel):
    calls_used: int
    calls_limit: int
    leads_used: int
    leads_limit: int
    users_used: int
    users_limit: int
    api_calls_used: int
    api_calls_limit: int


# Payment method models
class PaymentMethodResponse(BaseModel):
    id: str
    type: str  # card, bank_account
    last4: str
    brand: Optional[str] = None
    expiry_month: Optional[int] = None
    expiry_year: Optional[int] = None
    is_default: bool


# ==================== SAMPLE PLANS DATA ====================

SAMPLE_PLANS = [
    {
        "id": "starter",
        "name": "Starter",
        "description": "Perfect for small teams getting started",
        "price_monthly": 29,
        "price_yearly": 290,
        "features": [
            "Up to 500 calls/month",
            "1,000 leads",
            "3 team members",
            "Basic analytics",
            "Email support"
        ],
        "limits": {
            "max_users": 3,
            "max_calls_per_month": 500,
            "max_leads": 1000,
            "api_access": False,
            "custom_integrations": False
        },
        "popular": False
    },
    {
        "id": "professional",
        "name": "Professional",
        "description": "For growing teams that need more power",
        "price_monthly": 99,
        "price_yearly": 990,
        "features": [
            "Up to 2,500 calls/month",
            "10,000 leads",
            "10 team members",
            "Advanced analytics",
            "CRM integrations",
            "Priority support"
        ],
        "limits": {
            "max_users": 10,
            "max_calls_per_month": 2500,
            "max_leads": 10000,
            "api_access": True,
            "custom_integrations": False
        },
        "popular": True
    },
    {
        "id": "enterprise",
        "name": "Enterprise",
        "description": "For large organizations with custom needs",
        "price_monthly": 299,
        "price_yearly": 2990,
        "features": [
            "Unlimited calls",
            "Unlimited leads",
            "Unlimited team members",
            "Advanced analytics",
            "Custom integrations",
            "Dedicated support",
            "SLA guarantee"
        ],
        "limits": {
            "max_users": 999,
            "max_calls_per_month": 999999,
            "max_leads": 999999,
            "api_access": True,
            "custom_integrations": True
        },
        "popular": False
    }
]


# ==================== ROUTES ====================

@router.get("/plans", response_model=List[PlanResponse])
async def get_plans():
    """Get all available subscription plans."""
    return SAMPLE_PLANS


@router.get("/subscription", response_model=SubscriptionResponse)
async def get_subscription(
    organization: Organization = Depends(require_tenant)
):
    """Get current organization's subscription."""
    # Return a mock subscription for now
    return {
        "id": f"sub_{organization.id[:8]}",
        "plan_id": organization.plan or "starter",
        "plan_name": "Professional",  # Default to professional for demo
        "status": "active",
        "current_period_start": datetime.utcnow().replace(day=1).isoformat(),
        "current_period_end": datetime.utcnow().replace(day=28).isoformat(),
        "cancel_at_period_end": False
    }


@router.post("/subscribe")
async def subscribe_to_plan(
    plan_id: str = Query(...),
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Subscribe to a plan."""
    # Verify plan exists
    plan = next((p for p in SAMPLE_PLANS if p["id"] == plan_id), None)
    if not plan:
        raise HTTPException(status_code=404, detail="Plan not found")

    # Update organization with new plan
    organization.plan = plan_id

    # Update limits based on plan
    plan_limits = plan["limits"]
    organization.max_calls_per_month = plan_limits["max_calls_per_month"]

    await db.commit()

    return {
        "success": True,
        "message": f"Successfully subscribed to {plan['name']} plan"
    }


@router.delete("/subscription")
async def cancel_subscription(
    organization: Organization = Depends(require_tenant)
):
    """Cancel current subscription."""
    # In a real implementation, this would cancel the Stripe subscription
    return {
        "success": True,
        "message": "Subscription will be canceled at the end of the billing period"
    }


@router.get("/invoices", response_model=List[InvoiceResponse])
async def get_invoices(
    organization: Organization = Depends(require_tenant)
):
    """Get list of invoices."""
    # Return mock invoices for demo
    now = datetime.utcnow()
    return [
        {
            "id": f"inv_001",
            "number": "INV-2024-001",
            "amount": 99.00,
            "currency": "USD",
            "status": "paid",
            "created_at": (now.replace(day=1)).isoformat(),
            "paid_at": (now.replace(day=2)).isoformat(),
            "download_url": f"/api/billing/invoices/inv_001/download"
        },
        {
            "id": f"inv_002",
            "number": "INV-2024-002",
            "amount": 99.00,
            "currency": "USD",
            "status": "paid",
            "created_at": (now.replace(day=1)).isoformat(),
            "paid_at": (now.replace(day=2)).isoformat(),
            "download_url": f"/api/billing/invoices/inv_002/download"
        }
    ]


@router.get("/usage", response_model=UsageMetricsResponse)
async def get_usage_metrics(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get current usage metrics."""
    from sqlalchemy import func
    from models.lead import Lead
    from models.call import Call

    # Get lead count
    result = await db.execute(
        select(func.count(Lead.id)).where(
            and_(
                Lead.organization_id == organization.id,
                Lead.deleted_at.is_(None)
            )
        )
    )
    leads_used = result.scalar() or 0

    # Get call count this month
    month_start = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(func.count(Call.id)).where(
            and_(
                Call.organization_id == organization.id,
                Call.created_at >= month_start
            )
        )
    )
    calls_used = result.scalar() or 0

    # Get user count
    result = await db.execute(
        select(func.count(User.id)).where(
            and_(
                User.organization_id == organization.id,
                User.deleted_at.is_(None)
            )
        )
    )
    users_used = result.scalar() or 0

    # Determine limits from plan
    plan_id = organization.plan or "starter"
    plan = next((p for p in SAMPLE_PLANS if p["id"] == plan_id), SAMPLE_PLANS[0])
    limits = plan["limits"]

    return {
        "calls_used": calls_used,
        "calls_limit": limits["max_calls_per_month"],
        "leads_used": leads_used,
        "leads_limit": limits["max_leads"],
        "users_used": users_used,
        "users_limit": limits["max_users"],
        "api_calls_used": 0,  # Would track API usage separately
        "api_calls_limit": 10000 if limits["api_access"] else 0
    }


@router.get("/payment-methods", response_model=List[PaymentMethodResponse])
async def get_payment_methods(
    organization: Organization = Depends(require_tenant)
):
    """Get organization's payment methods."""
    # Return mock payment method for demo
    return [
        {
            "id": "pm_001",
            "type": "card",
            "last4": "4242",
            "brand": "visa",
            "expiry_month": 12,
            "expiry_year": 2025,
            "is_default": True
        }
    ]


@router.post("/payment-method")
async def add_payment_method(
    payment_method_id: str = Query(...),
    organization: Organization = Depends(require_tenant)
):
    """Add a payment method."""
    # In a real implementation, this would attach a Stripe payment method
    return {"success": True}


@router.delete("/payment-method/{pm_id}")
async def remove_payment_method(
    pm_id: str,
    organization: Organization = Depends(require_tenant)
):
    """Remove a payment method."""
    return {"success": True}


@router.post("/payment-method/{pm_id}/default")
async def set_default_payment_method(
    pm_id: str,
    organization: Organization = Depends(require_tenant)
):
    """Set a payment method as default."""
    return {"success": True}
