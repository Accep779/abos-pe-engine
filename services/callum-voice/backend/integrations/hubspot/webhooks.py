#!/usr/bin/env python3
"""
HubSpot Webhook Handler
Process incoming webhooks from HubSpot for real-time updates
"""
import hmac
import hashlib
from datetime import datetime
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from integrations.hubspot.client import HubSpotClient
from integrations.hubspot.sync import HubSpotSyncService
from models.crm_sync import CRMWebhookLog, CRMConnection
from models.lead import Lead


class HubSpotWebhookHandler:
    """Handle incoming HubSpot webhooks."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def _get_connection_for_signature(self, signature: str) -> Optional[CRMConnection]:
        """Find connection by webhook signature."""
        # HubSpot webhooks can be verified using the signature
        # We need to check all active HubSpot connections
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.crm_type == "hubspot",
                    CRMConnection.is_active == True,
                    CRMConnection.webhook_secret.isnot(None)
                )
            )
        )
        connections = result.scalars().all()

        # For now, return the first active connection
        # In production, you'd validate the signature against each
        return connections[0] if connections else None

    async def verify_signature(
        self,
        payload: str,
        signature: str,
        webhook_secret: str
    ) -> bool:
        """Verify HubSpot webhook signature."""
        # HubSpot v3 webhooks use HMAC-SHA256
        expected_signature = hmac.new(
            webhook_secret.encode(),
            payload.encode(),
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(signature, expected_signature)

    async def process_webhook_batch(
        self,
        events: List[Dict[str, Any]],
        signature: Optional[str] = None,
        raw_payload: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Process a batch of webhook events."""
        results = []

        for event in events:
            # For multiple events in a batch, HubSpot sends them in one request.
            # The signature is for the WHOLE request body.
            # We verify the signature once per request (using the first connection found or all?)
            # Actually, if the batch contains events from DIFFERENT portals, we have a problem.
            # But normally a webhook subscription is per-app per-portal.
            # We will pass the raw_payload to process_single_event, which will find the connection and verify.
            result = await self.process_single_event(event, signature, raw_payload)
            results.append(result)

        return results

    async def process_single_event(
        self,
        event: Dict[str, Any],
        signature: Optional[str] = None,
        raw_payload: Optional[str] = None
    ) -> Dict[str, Any]:
        """Process a single webhook event."""
        # Extract event details
        event_id = event.get("eventId")
        subscription_id = event.get("subscriptionId")
        portal_id = event.get("portalId")
        event_type = event.get("subscriptionType")
        object_id = event.get("objectId")
        change_source = event.get("changeSource")
        occurred_at = event.get("occurredAt")

        # Log the webhook
        webhook_log = CRMWebhookLog(
            organization_id="unknown",  # Will be resolved below
            crm_type="hubspot",
            event_type=event_type,
            webhook_id=event_id,
            payload=event,
            signature=signature,
            processed=False
        )
        self.db.add(webhook_log)
        await self.db.flush()

        # Find organization by portal ID
        connection = await self._find_connection_by_portal(portal_id)
        if not connection:
            webhook_log.error_message = f"No connection found for portal {portal_id}"
            await self.db.commit()
            return {
                "event_id": event_id,
                "success": False,
                "error": "No connection found"
            }

        # Verify signature if secret is present and we have the raw payload
        if connection.webhook_secret and signature and raw_payload:
            is_valid = await self.verify_signature(raw_payload, signature, connection.webhook_secret)
            if not is_valid:
                 webhook_log.error_message = "Invalid HubSpot signature"
                 await self.db.commit()
                 return {
                     "event_id": event_id,
                     "success": False,
                     "error": "Invalid signature"
                 }

        # Update organization_id
        webhook_log.organization_id = connection.organization_id

        # Process based on event type
        try:
            service = HubSpotSyncService(self.db, connection.organization_id)
            client = await service._get_client()

            if not client:
                raise Exception("Failed to initialize HubSpot client")

            # Process the event
            action = await client.process_webhook_event(event_type, event)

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
                    "event_id": event_id,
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
                    "event_id": event_id,
                    "success": True,
                    "note": "No action required"
                }

        except Exception as e:
            webhook_log.error_message = str(e)
            await self.db.commit()

            return {
                "event_id": event_id,
                "success": False,
                "error": str(e)
            }

    async def _find_connection_by_portal(self, portal_id: int) -> Optional[CRMConnection]:
        """Find CRM connection by HubSpot portal ID."""
        # Portal ID is stored in the access token or we can query all connections
        # and find the one that matches
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.crm_type == "hubspot",
                    CRMConnection.is_active == True
                )
            )
        )
        connections = result.scalars().all()

        # In production, you'd store the portal_id when connecting
        # For now, return the first active connection
        return connections[0] if connections else None

    async def _execute_action(
        self,
        action: Dict[str, Any],
        organization_id: str,
        service: HubSpotSyncService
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
            hubspot_id = action.get("hubspot_id")
            lead_data = action.get("data", {})

            # Find lead by HubSpot ID
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == organization_id,
                        Lead.hubspot_id == hubspot_id
                    )
                )
            )
            lead = result.scalar_one_or_none()

            if not lead:
                return {"error": "Lead not found", "hubspot_id": hubspot_id}

            # Update fields
            for key, value in lead_data.items():
                if value and hasattr(lead, key):
                    setattr(lead, key, value)

            await self.db.commit()

            return {"updated": True, "lead_id": lead.id}

        elif action_type == "log_activity":
            # Log activity for future reference
            return {"logged": True, "type": action.get("type")}

        return {"note": "Unknown action type"}


class HubSpotWebhookSubscriptionManager:
    """Manage HubSpot webhook subscriptions."""

    def __init__(self, crm_connection: CRMConnection):
        self.connection = crm_connection
        self.client = HubSpotClient(crm_connection=crm_connection)

    async def create_subscriptions(self) -> List[Dict[str, Any]]:
        """Create webhook subscriptions in HubSpot."""
        # This requires the HubSpot API to create subscriptions
        # Typically done through the HubSpot UI or API
        # https://developers.hubspot.com/docs/api/webhooks

        subscriptions = [
            {
                "eventType": "contact.creation",
                "active": True,
            },
            {
                "eventType": "contact.propertyChange",
                "active": True,
                "property": "email",
            },
            {
                "eventType": "contact.propertyChange",
                "active": True,
                "property": "phone",
            },
            {
                "eventType": "deal.creation",
                "active": True,
            },
            {
                "eventType": "deal.propertyChange",
                "active": True,
                "property": "dealstage",
            },
        ]

        # Note: Actual implementation requires using HubSpot API
        # POST /webhooks/v3/{appId}/subscriptions
        return subscriptions

    async def delete_subscription(self, subscription_id: str) -> bool:
        """Delete a webhook subscription."""
        # DELETE /webhooks/v3/{appId}/subscriptions/{subscriptionId}
        return True
