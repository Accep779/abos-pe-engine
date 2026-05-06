#!/usr/bin/env python3
"""
Salesforce Integration Module

Provides OAuth authentication, bi-directional sync, and webhook handling for Salesforce CRM.

Usage:
    from integrations.salesforce import SalesforceClient, SalesforceSyncService

    # OAuth flow
    oauth = SalesforceOAuth()
    auth_url = oauth.get_authorization_url(state)

    # Sync service
    service = SalesforceSyncService(db, organization_id)
    await service.sync_lead_to_salesforce(lead)

    # Client
    client = SalesforceClient(crm_connection=connection)
    lead_record = await client.create_lead(lead_data)

Note on Webhooks:
    Salesforce uses Platform Events with CometD/Pub/Sub API instead of traditional
    webhooks. For real-time integration, consider:
    1. Pub/Sub API (gRPC-based, recommended)
    2. Change Data Capture (CDC)
    3. Outbound Messages (workflow-based)
    4. Scheduled polling
"""

from integrations.salesforce.client import SalesforceClient
from integrations.salesforce.sync import SalesforceSyncService
from integrations.salesforce.oauth import SalesforceOAuth, SalesforceTokenManager
from integrations.salesforce.webhooks import SalesforceWebhookHandler

__all__ = [
    "SalesforceClient",
    "SalesforceSyncService",
    "SalesforceOAuth",
    "SalesforceTokenManager",
    "SalesforceWebhookHandler",
]
