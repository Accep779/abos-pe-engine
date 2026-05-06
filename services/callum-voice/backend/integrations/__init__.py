#!/usr/bin/env python3
"""
CRM Integrations module
Provides bi-directional sync with HubSpot, Pipedrive, and Salesforce
"""

from integrations.hubspot.client import HubSpotClient
from integrations.hubspot.sync import HubSpotSyncService
from integrations.hubspot.oauth import HubSpotOAuth

from integrations.pipedrive.client import PipedriveClient
from integrations.pipedrive.sync import PipedriveSyncService
from integrations.pipedrive.oauth import PipedriveOAuth

from integrations.salesforce.client import SalesforceClient
from integrations.salesforce.sync import SalesforceSyncService
from integrations.salesforce.oauth import SalesforceOAuth

from integrations.sync_scheduler import SyncScheduler, SyncQueue, BatchSyncManager
from integrations.conflict_resolver import ConflictResolver, ConflictDetector, FieldMappingValidator
from integrations.retry_handler import RetryHandler, SyncRetryManager, DeadLetterQueue

__all__ = [
    "HubSpotClient",
    "HubSpotSyncService",
    "HubSpotOAuth",
    "PipedriveClient",
    "PipedriveSyncService",
    "PipedriveOAuth",
    "SalesforceClient",
    "SalesforceSyncService",
    "SalesforceOAuth",
    "SyncScheduler",
    "SyncQueue",
    "BatchSyncManager",
    "ConflictResolver",
    "ConflictDetector",
    "FieldMappingValidator",
    "RetryHandler",
    "SyncRetryManager",
    "DeadLetterQueue",
]
