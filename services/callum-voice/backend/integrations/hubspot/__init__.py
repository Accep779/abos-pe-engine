#!/usr/bin/env python3
"""
HubSpot Integration Module

Provides OAuth authentication, bi-directional sync, and webhook handling for HubSpot CRM.

Usage:
    from integrations.hubspot import HubSpotClient, HubSpotSyncService

    # OAuth flow
    oauth = HubSpotOAuth()
    auth_url = oauth.get_authorization_url(state)

    # Sync service
    service = HubSpotSyncService(db, organization_id)
    await service.sync_lead_to_hubspot(lead)

    # Client
    client = HubSpotClient(crm_connection=connection)
    contact = await client.create_contact(lead_data)
"""

from integrations.hubspot.client import HubSpotClient
from integrations.hubspot.sync import HubSpotSyncService
from integrations.hubspot.oauth import HubSpotOAuth, OAuthTokenManager, token_encryption
from integrations.hubspot.webhooks import HubSpotWebhookHandler

__all__ = [
    "HubSpotClient",
    "HubSpotSyncService",
    "HubSpotOAuth",
    "OAuthTokenManager",
    "token_encryption",
    "HubSpotWebhookHandler",
]
