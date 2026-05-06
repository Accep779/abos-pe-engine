#!/usr/bin/env python3
"""
Salesforce Webhook Handler
Process incoming Salesforce Platform Events for real-time updates
"""
import hashlib
import hmac
from datetime import datetime
from typing import Dict, Any, Optional
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from integrations.salesforce.client import SalesforceClient
from integrations.salesforce.sync import SalesforceSyncService
from models.crm_sync import CRMWebhookLog, CRMConnection
from models.lead import Lead


class SalesforceWebhookHandler:
    """Handle incoming Salesforce Platform Events."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def verify_signature(
        self,
        payload: str,
        signature: str,
        secret: str
    ) -> bool:
        """Verify Salesforce webhook signature."""
        # Salesforce can sign outbound messages
        # This is a placeholder for signature verification
        expected = hmac.new(
            secret.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()
        return hmac.compare_digest(signature, expected)

    async def process_platform_event(
        self,
        event: Dict[str, Any],
        signature: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Process a Salesforce Platform Event.

        Salesforce Platform Events structure:
        {
            "data": {
                "schema": "...",
                "payload": {
                    "LeadId__c": "...",
                    "LeadSource__c": "...",
                    ...
                },
                "event": {
                    "replayId": 123
                }
            },
            "channel": "/event/Lead_Created__e"
        }
        """
        # Extract event details
        channel = event.get("channel", "")
        event_type = channel.split("/")[-1] if channel else "unknown"
        data = event.get("data", {})
        payload = data.get("payload", {})
        replay_id = data.get("event", {}).get("replayId")

        # Log the webhook
        webhook_log = CRMWebhookLog(
            organization_id="unknown",  # Will resolve below
            crm_type="salesforce",
            event_type=event_type,
            webhook_id=str(replay_id),
            payload=event,
            signature=signature,
            processed=False
        )
        self.db.add(webhook_log)
        await self.db.flush()

        # Find organization by Salesforce instance
        # In production, include organization ID in event payload or map by instance URL
        connection = await self._find_connection_by_event(event)
        if not connection:
            webhook_log.error_message = "No Salesforce connection found for this event"
            await self.db.commit()
            return {
                "event_type": event_type,
                "success": False,
                "error": "No connection found"
            }

        webhook_log.organization_id = connection.organization_id

        # Process based on event type
        try:
            service = SalesforceSyncService(self.db, connection.organization_id)
            client = await service._get_client()

            if not client:
                raise Exception("Failed to initialize Salesforce client")

            # Determine event action from channel name or payload
            action = await self._determine_action(event_type, payload, client)

            if action:
                result = await self._execute_action(
                    action,
                    connection.organization_id,
                    service
                )

                webhook_log.processed = True
                webhook_log.processed_at = datetime.utcnow()
                webhook_log.processing_result = result
                await self.db.commit()

                return {
                    "event_type": event_type,
                    "success": True,
                    "action": action["action"],
                    "result": result
                }
            else:
                webhook_log.processed = True
                webhook_log.processed_at = datetime.utcnow()
                webhook_log.processing_result = {"note": "No action required"}
                await self.db.commit()

                return {
                    "event_type": event_type,
                    "success": True,
                    "note": "No action required"
                }

        except Exception as e:
            webhook_log.error_message = str(e)
            await self.db.commit()

            return {
                "event_type": event_type,
                "success": False,
                "error": str(e)
            }

    async def _find_connection_by_event(self, event: Dict[str, Any]) -> Optional[CRMConnection]:
        """Find CRM connection by Salesforce event data."""
        # In production, you would:
        # 1. Include organization_id in the Platform Event payload
        # 2. Or map by Salesforce instance URL

        # For now, return first active Salesforce connection
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.crm_type == "salesforce",
                    CRMConnection.is_active == True
                )
            )
        )
        return result.scalar_one_or_none()

    async def _determine_action(
        self,
        event_type: str,
        payload: Dict[str, Any],
        client: SalesforceClient
    ) -> Optional[Dict[str, Any]]:
        """Determine action from Platform Event."""
        # Map custom event types to actions
        if "Lead_Created" in event_type or event_type.endswith(".Lead"):
            # Fetch full lead details from Salesforce
            lead_id = payload.get("LeadId__c") or payload.get("Id")
            if lead_id:
                lead_data = await client.get_lead_by_id(lead_id)
                if lead_data:
                    return {
                        "action": "create_lead",
                        "data": client._map_salesforce_lead_to_lead(lead_data)
                    }

        elif "Lead_Updated" in event_type:
            lead_id = payload.get("LeadId__c") or payload.get("Id")
            if lead_id:
                lead_data = await client.get_lead_by_id(lead_id)
                if lead_data:
                    return {
                        "action": "update_lead",
                        "salesforce_id": lead_id,
                        "data": client._map_salesforce_lead_to_lead(lead_data)
                    }

        elif "Opportunity" in event_type:
            return {
                "action": "log_activity",
                "type": "opportunity_event",
                "event_type": event_type
            }

        # Try generic platform event processing
        return await client.process_platform_event(event_type, {"data": {"sobject": payload}})

    async def _execute_action(
        self,
        action: Dict[str, Any],
        organization_id: str,
        service: SalesforceSyncService
    ) -> Dict[str, Any]:
        """Execute the action determined from webhook."""
        action_type = action.get("action")

        if action_type == "create_lead":
            lead_data = action.get("data", {})

            # Check if lead exists
            if lead_data.get("email"):
                result = await self.db.execute(
                    select(Lead).where(
                        and_(
                            Lead.organization_id == organization_id,
                            Lead.email == lead_data["email"]
                        )
                    )
                )
                existing = result.scalar_one_or_none()

                if existing:
                    return {"note": "Lead already exists", "lead_id": existing.id}

            # Create new lead
            lead = Lead(
                organization_id=organization_id,
                **lead_data
            )
            self.db.add(lead)
            await self.db.commit()
            await self.db.refresh(lead)

            return {"created": True, "lead_id": lead.id}

        elif action_type == "update_lead":
            salesforce_id = action.get("salesforce_id")
            lead_data = action.get("data", {})

            # Find lead by Salesforce ID
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == organization_id,
                        Lead.salesforce_id == salesforce_id
                    )
                )
            )
            lead = result.scalar_one_or_none()

            if not lead:
                return {"error": "Lead not found", "salesforce_id": salesforce_id}

            # Update fields
            for key, value in lead_data.items():
                if value and hasattr(lead, key):
                    setattr(lead, key, value)

            await self.db.commit()

            return {"updated": True, "lead_id": lead.id}

        elif action_type == "log_activity":
            return {"logged": True, "type": action.get("type")}

        return {"note": "Unknown action type"}


class SalesforceEventSubscriptionManager:
    """Manage Salesforce Platform Event subscriptions."""

    def __init__(self, crm_connection: CRMConnection):
        self.connection = crm_connection

    async def setup_cometd_subscription(self, callback_url: str) -> Dict[str, Any]:
        """
        Setup CometD subscription for Platform Events.

        Note: Salesforce Platform Events use CometD (Bayeux protocol) for streaming.
        This requires a separate streaming client (e.g., jsforce, simple-salesforce)
        or Salesforce's Pub/Sub API (gRPC-based).
        """
        # For webhook-style integration, you would:
        # 1. Use Salesforce's Pub/Sub API (newer gRPC-based approach)
        # 2. Or use Change Data Capture (CDC) with custom endpoint
        # 3. Or use Outbound Messages (workflow rule-based)

        # This method documents the recommended approach
        return {
            "note": "Salesforce Platform Events use CometD/Pub/Sub API",
            "options": [
                {
                    "name": "Pub/Sub API",
                    "description": "gRPC-based streaming API (recommended)",
                    "documentation": "https://developer.salesforce.com/docs/platform/pub-sub-api/overview"
                },
                {
                    "name": "Change Data Capture",
                    "description": "Subscribe to record changes",
                    "setup": "Enable CDC for Lead, Contact, Opportunity objects"
                },
                {
                    "name": "Outbound Messages",
                    "description": "Workflow-based HTTP callbacks",
                    "setup": "Configure workflow rules with outbound messages"
                },
                {
                    "name": "Polling",
                    "description": "Regular API polling",
                    "frequency": "Every 15 minutes via scheduled job"
                }
            ],
            "recommended": "Use Pub/Sub API with gRPC client for real-time updates"
        }

    async def create_platform_event_definition(self, event_name: str, fields: list) -> Dict[str, Any]:
        """
        Create a custom Platform Event definition in Salesforce.
        This would typically be done via Salesforce Metadata API.
        """
        # Example: Lead_Created__e, Lead_Updated__e
        # This requires Salesforce Metadata API access
        return {
            "event_name": event_name,
            "fields": fields,
            "note": "Platform Event definitions created via Metadata API"
        }
