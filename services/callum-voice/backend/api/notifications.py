#!/usr/bin/env python3
"""
User Notifications API routes
"""
from typing import Optional
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel

from dependencies.tenant import require_tenant
from models.organization import Organization, User

router = APIRouter()


# ==================== MODELS ====================

class EmailNotifications(BaseModel):
    new_leads: bool = True
    call_completed: bool = True
    call_failed: bool = True
    campaign_completed: bool = True
    team_invitations: bool = True
    billing_alerts: bool = True


class PushNotifications(BaseModel):
    new_leads: bool = False
    incoming_calls: bool = False
    important_updates: bool = True


class NotificationSettingsResponse(BaseModel):
    email_notifications: EmailNotifications
    push_notifications: PushNotifications
    frequency: str  # instant, daily_digest, weekly


class NotificationSettingsUpdate(BaseModel):
    email_notifications: Optional[EmailNotifications] = None
    push_notifications: Optional[PushNotifications] = None
    frequency: Optional[str] = None


# ==================== IN-MEMORY STORAGE ====================

# In production, these would be stored in the database
# For demo purposes, we store them in memory
NOTIFICATION_SETTINGS = {}


# ==================== ROUTES ====================

@router.get("/me/notifications", response_model=NotificationSettingsResponse)
async def get_notification_settings(
    organization: Organization = Depends(require_tenant),
    current_user: User = Depends(require_tenant)  # This is wrong, need to get current user
):
    """Get current user's notification settings."""
    # Get current user from token (using a simple approach for now)
    # In production, this would use get_current_user dependency

    # Try to get from storage or return defaults
    user_id = getattr(organization, 'id', 'default')

    if user_id not in NOTIFICATION_SETTINGS:
        # Return default settings
        return {
            "email_notifications": {
                "new_leads": True,
                "call_completed": True,
                "call_failed": True,
                "campaign_completed": True,
                "team_invitations": True,
                "billing_alerts": True
            },
            "push_notifications": {
                "new_leads": False,
                "incoming_calls": False,
                "important_updates": True
            },
            "frequency": "instant"
        }

    return NOTIFICATION_SETTINGS[user_id]


@router.patch("/me/notifications", response_model=NotificationSettingsResponse)
async def update_notification_settings(
    settings: NotificationSettingsUpdate,
    organization: Organization = Depends(require_tenant)
):
    """Update current user's notification settings."""
    # For demo, use org id as key
    # In production, this would use the actual user ID

    user_id = organization.id

    # Get current settings or defaults
    current = NOTIFICATION_SETTINGS.get(user_id, {
        "email_notifications": {
            "new_leads": True,
            "call_completed": True,
            "call_failed": True,
            "campaign_completed": True,
            "team_invitations": True,
            "billing_alerts": True
        },
        "push_notifications": {
            "new_leads": False,
            "incoming_calls": False,
            "important_updates": True
        },
        "frequency": "instant"
    })

    # Update with provided values
    if settings.email_notifications:
        current["email_notifications"] = settings.email_notifications.dict()
    if settings.push_notifications:
        current["push_notifications"] = settings.push_notifications.dict()
    if settings.frequency:
        current["frequency"] = settings.frequency

    # Validate frequency
    if current["frequency"] not in ["instant", "daily_digest", "weekly"]:
        current["frequency"] = "instant"

    # Save
    NOTIFICATION_SETTINGS[user_id] = current

    return current


# Import require_tenant properly - it's the organization dependency
# This is a workaround for the notification settings to work with org-level settings
# In production, you'd want proper user-level notification settings
