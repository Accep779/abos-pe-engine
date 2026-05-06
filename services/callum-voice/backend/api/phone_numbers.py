#!/usr/bin/env python3
"""
Phone Numbers API routes
"""
from typing import Optional, List
from datetime import datetime
from fastapi import APIRouter, HTTPException, status, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization

router = APIRouter()


# ==================== MODELS ====================

class PhoneNumberResponse(BaseModel):
    id: str
    phone_number: str
    friendly_name: Optional[str] = None
    status: str  # active, pending, released
    monthly_cost: float
    setup_cost: float
    created_at: str
    capabilities: List[str]


class AvailablePhoneNumberResponse(BaseModel):
    phone_number: str
    country: str
    type: str  # local, tollfree
    monthly_cost: float
    setup_cost: float


class PhoneNumberConfigRequest(BaseModel):
    voicemail_enabled: bool = False
    voicemail_greeting: Optional[str] = None
    forward_to: Optional[str] = None
    sms_forwarding: bool = False


class PhoneNumberConfigResponse(BaseModel):
    voicemail_enabled: bool
    voicemail_greeting: Optional[str] = None
    forward_to: Optional[str] = None
    sms_forwarding: bool


# ==================== SAMPLE DATA ====================

# Mock owned phone numbers (in production, this would be in the database)
OWNED_NUMBERS = []


# ==================== AVAILABLE NUMBERS ====================

def get_available_numbers(country: str = "US", type: str = "local") -> List[dict]:
    """Get available phone numbers for purchase."""
    if country == "US":
        if type == "local":
            return [
                {"phone_number": "+12025551001", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+12025551002", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+12025551003", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+13105551001", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+13105551002", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+14155551001", "country": "US", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
            ]
        elif type == "tollfree":
            return [
                {"phone_number": "+18005551001", "country": "US", "type": "tollfree", "monthly_cost": 2.00, "setup_cost": 0},
                {"phone_number": "+18005551002", "country": "US", "type": "tollfree", "monthly_cost": 2.00, "setup_cost": 0},
                {"phone_number": "+18885551001", "country": "US", "type": "tollfree", "monthly_cost": 2.00, "setup_cost": 0},
            ]
    elif country == "CA":
        if type == "local":
            return [
                {"phone_number": "+14165551001", "country": "CA", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
                {"phone_number": "+14165551002", "country": "CA", "type": "local", "monthly_cost": 1.00, "setup_cost": 0},
            ]
    elif country == "GB":
        if type == "local":
            return [
                {"phone_number": "+44203151001", "country": "GB", "type": "local", "monthly_cost": 1.50, "setup_cost": 0},
                {"phone_number": "+44203151002", "country": "GB", "type": "local", "monthly_cost": 1.50, "setup_cost": 0},
            ]
    elif country == "AU":
        if type == "local":
            return [
                {"phone_number": "+6125551001", "country": "AU", "type": "local", "monthly_cost": 1.50, "setup_cost": 0},
                {"phone_number": "+6125551002", "country": "AU", "type": "local", "monthly_cost": 1.50, "setup_cost": 0},
            ]
    return []


# ==================== ROUTES ====================

@router.get("", response_model=List[PhoneNumberResponse])
async def get_phone_numbers(
    organization: Organization = Depends(require_tenant)
):
    """Get organization's owned phone numbers."""
    global OWNED_NUMBERS

    # Filter numbers for this organization
    org_numbers = [n for n in OWNED_NUMBERS if n.get("organization_id") == organization.id]
    return org_numbers


@router.get("/available", response_model=List[AvailablePhoneNumberResponse])
async def get_available_phone_numbers(
    country: str = Query("US"),
    type: str = Query("local")
):
    """Get available phone numbers for purchase."""
    return get_available_numbers(country, type)


@router.post("/buy", response_model=PhoneNumberResponse)
async def buy_phone_number(
    phone_number: str = Query(...),
    config: Optional[PhoneNumberConfigRequest] = None,
    organization: Organization = Depends(require_tenant)
):
    """Purchase a new phone number."""
    global OWNED_NUMBERS

    # Check if number is available
    available = get_available_numbers()
    number_info = next((n for n in available if n["phone_number"] == phone_number), None)

    if not number_info:
        # Check if already owned
        existing = next((n for n in OWNED_NUMBERS if n["phone_number"] == phone_number), None)
        if existing:
            raise HTTPException(status_code=400, detail="Phone number already owned")
        # For demo, allow any number
        number_info = {
            "phone_number": phone_number,
            "country": "US",
            "type": "local",
            "monthly_cost": 1.00,
            "setup_cost": 0
        }

    # Create the phone number record
    new_number = {
        "id": f"pn_{len(OWNED_NUMBERS) + 1:04d}",
        "phone_number": phone_number,
        "friendly_name": None,
        "status": "active",
        "monthly_cost": number_info["monthly_cost"],
        "setup_cost": number_info["setup_cost"],
        "created_at": datetime.utcnow().isoformat(),
        "capabilities": ["voice", "sms"],
        "organization_id": organization.id,
        "config": {
            "voicemail_enabled": config.voicemail_enabled if config else False,
            "voicemail_greeting": config.voicemail_greeting if config else None,
            "forward_to": config.forward_to if config else None,
            "sms_forwarding": config.sms_forwarding if config else False
        } if config else {
            "voicemail_enabled": False,
            "voicemail_greeting": None,
            "forward_to": None,
            "sms_forwarding": False
        }
    }

    OWNED_NUMBERS.append(new_number)

    # Return without internal fields
    return {k: v for k, v in new_number.items() if k != "organization_id"}


@router.delete("/{number_id}")
async def release_phone_number(
    number_id: str,
    organization: Organization = Depends(require_tenant)
):
    """Release a phone number."""
    global OWNED_NUMBERS

    # Find the number
    index = next((i for i, n in enumerate(OWNED_NUMBERS)
                 if n["id"] == number_id and n.get("organization_id") == organization.id), None)

    if index is None:
        raise HTTPException(status_code=404, detail="Phone number not found")

    # Remove the number
    OWNED_NUMBERS.pop(index)

    return {"success": True}


@router.patch("/{number_id}/config", response_model=PhoneNumberResponse)
async def update_phone_number_config(
    number_id: str,
    config: PhoneNumberConfigRequest,
    organization: Organization = Depends(require_tenant)
):
    """Update phone number configuration."""
    global OWNED_NUMBERS

    # Find the number
    index = next((i for i, n in enumerate(OWNED_NUMBERS)
                 if n["id"] == number_id and n.get("organization_id") == organization.id), None)

    if index is None:
        raise HTTPException(status_code=404, detail="Phone number not found")

    # Update config
    OWNED_NUMBERS[index]["config"] = {
        "voicemail_enabled": config.voicemail_enabled,
        "voicemail_greeting": config.voicemail_greeting,
        "forward_to": config.forward_to,
        "sms_forwarding": config.sms_forwarding
    }

    # Return without internal fields
    return {k: v for k, v in OWNED_NUMBERS[index].items() if k != "organization_id"}
