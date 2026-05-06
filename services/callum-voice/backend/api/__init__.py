#!/usr/bin/env python3
"""
API routes
"""
from fastapi import APIRouter

from api.auth import router as auth_router
from api.leads import router as leads_router
from api.calls import router as calls_router
from api.campaigns import router as campaigns_router
from api.organizations import router as org_router
from api.webhooks import router as webhooks_router
from api.websocket import router as websocket_router
from api.integrations import router as integrations_router
from api.skills import router as skills_router
from api.presence import router as presence_router

from transcript_streamer import router as transcript_router
from api.voice_control import router as voice_control_router
from api.voltagent_bridge import router as voltagent_router

# New API routes
from api.billing import router as billing_router
from api.phone_numbers import router as phone_numbers_router
from api.audit import router as audit_router
from api.notifications import router as notifications_router

# Admin API routes
from api.admin import router as admin_router

# Main API router
api_router = APIRouter()

# Include sub-routers
api_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])
api_router.include_router(leads_router, prefix="/leads", tags=["Leads"])
api_router.include_router(calls_router, prefix="/calls", tags=["Calls"])
api_router.include_router(campaigns_router, prefix="/campaigns", tags=["Campaigns"])
api_router.include_router(org_router, prefix="/organizations", tags=["Organizations"])
api_router.include_router(webhooks_router, prefix="/webhooks", tags=["Webhooks"])
api_router.include_router(websocket_router, prefix="/websocket", tags=["WebSocket"])
api_router.include_router(integrations_router, prefix="/integrations", tags=["Integrations"])
api_router.include_router(skills_router, prefix="/skills", tags=["Skills"])
api_router.include_router(presence_router, prefix="/presence", tags=["Presence"])
api_router.include_router(transcript_router, prefix="/agent", tags=["Agent"])
api_router.include_router(voice_control_router, prefix="/voice", tags=["Voice Control"])
api_router.include_router(voltagent_router)

# New route registrations
api_router.include_router(billing_router, prefix="/billing", tags=["Billing"])
api_router.include_router(phone_numbers_router, prefix="/phone-numbers", tags=["Phone Numbers"])
api_router.include_router(audit_router, prefix="/audit-logs", tags=["Audit Logs"])
api_router.include_router(notifications_router, prefix="/users", tags=["Notifications"])

# Admin routes
api_router.include_router(admin_router, prefix="/admin", tags=["Admin"])


__all__ = ["api_router"]
