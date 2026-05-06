#!/usr/bin/env python3
"""
Pipedrive Integration Module

Provides OAuth authentication, bi-directional sync, and webhook handling for Pipedrive CRM.

Usage:
    from integrations.pipedrive import PipedriveClient, PipedriveSyncService

    # OAuth flow
    oauth = PipedriveOAuth()
    auth_url = oauth.get_authorization_url(state)

    # Sync service
    service = PipedriveSyncService(db, organization_id)
    await service.sync_lead_to_pipedrive(lead)

    # Client
    client = PipedriveClient(crm_connection=connection)
    person = await client.create_person(lead_data)
"""

from integrations.pipedrive.client import PipedriveClient
from integrations.pipedrive.sync import PipedriveSyncService
from integrations.pipedrive.oauth import PipedriveOAuth, PipedriveTokenManager
from integrations.pipedrive.webhooks import PipedriveWebhookHandler

__all__ = [
    "PipedriveClient",
    "PipedriveSyncService",
    "PipedriveOAuth",
    "PipedriveTokenManager",
    "PipedriveWebhookHandler",
]
