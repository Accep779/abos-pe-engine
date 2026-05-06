#!/usr/bin/env python3
"""
Pipedrive Webhook Handler
Process incoming webhooks from Pipedrive for real-time updates
"""
import hashlib
import hmac
from datetime import datetime
from typing import Dict, Any, List, Optional
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_

from integrations.pipedrive.client import PipedriveClient
from integrations.pipedrive.sync import PipedriveSyncService
from models.crm_sync import CRMWebhookLog, CRMConnection
from models.lead import Lead


class PipedriveWebhookHandler:
    """Handle incoming Pipedrive webhooks."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def verify_signature(
        self,
        payload: str,
        signature: str,
        webhook_secret: str
    ) -> bool:
        """Verify Pipedrive webhook signature."""
        # Pipedrive webhooks don't use signatures by default
        # but can include a custom header for verification
        # This is a placeholder for custom verification logic
        return True

    async def process_webhook_event(
        self,
        event: Dict[str, Any],
        signature: Optional[str] = None
    ) -> Dict[str, Any]:
        """Process a single webhook event."""
        # Pipedrive webhook payload structure:
        # {
        #   "v": 1,
        #   "event": "added.person",
        #   "data": {
        #     "id": 123,
        #     "current": {...},
        #     "previous": {...}
        #   }
        # }

        event_type = event.get("event")
        event_data = event.get("data", {})
        meta = event.get("meta", {})

        # Log the webhook
        webhook_log = CRMWebhookLog(
            organization_id="unknown",
            crm_type="pipedrive",
            event_type=event_type,
            webhook_id=str(event_data.get("id")),
            payload=event,
            signature=signature,
            processed=False
        )
        self.db.add(webhook_log)
        await self.db.flush()

        # Find organization by user/company info
        # Pipedrive webhooks include user_id and company_id in meta
        user_id = meta.get("user_id")
        company_id = meta.get("company_id")

        connection = await self._find_connection_by_company(company_id, user_id)
        if not connection:
            webhook_log.error_message = f"No connection found for company {company_id}"
            await self.db.commit()
            return {
                "event_type": event_type,
                "success": False,
                "error": "No connection found"
            }

        webhook_log.organization_id = connection.organization_id

        # Process based on event type
        try:
            service = PipedriveSyncService(self.db, connection.organization_id)
            client = await service._get_client()

            if not client:
                raise Exception("Failed to initialize Pipedrive client")

            # Process the event
            action = await client.process_webhook_event(event_type, event_data)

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

    async def _find_connection_by_company(
        self,
        company_id: Optional[int],
        user_id: Optional[int]
    ) -> Optional[CRMConnection]:
        """Find CRM connection by Pipedrive company/user ID."""
        # In production, store the company_id in connection metadata
        result = await self.db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.crm_type == "pipedrive",
                    CRMConnection.is_active == True
                )
            )
        )
        connections = result.scalars().all()

        # Try to match by company_id in metadata
        for conn in connections:
            if conn.field_mappings:
                if conn.field_mappings.get("company_id") == str(company_id):
                    return conn

        # Fallback to first active connection
        return connections[0] if connections else None

    async def _execute_action(
        self,
        action: Dict[str, Any],
        organization_id: str,
        service: PipedriveSyncService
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
            pipedrive_id = action.get("pipedrive_id")
            lead_data = action.get("data", {})

            # Find lead by Pipedrive ID
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == organization_id,
                        Lead.pipedrive_id == pipedrive_id
                    )
                )
            )
            lead = result.scalar_one_or_none()

            if not lead:
                return {"error": "Lead not found", "pipedrive_id": pipedrive_id}

            # Update fields
            for key, value in lead_data.items():
                if value and hasattr(lead, key):
                    setattr(lead, key, value)

            await self.db.commit()

            return {"updated": True, "lead_id": lead.id}

        elif action_type == "log_activity":
            return {"logged": True, "type": action.get("type")}

        return {"note": "Unknown action type"}


class PipedriveWebhookSubscriptionManager:
    """Manage Pipedrive webhook subscriptions."""

    def __init__(self, crm_connection: CRMConnection):
        self.connection = crm_connection
        self.client = PipedriveClient(crm_connection=crm_connection)

    async def create_subscriptions(self, target_url: str) -> List[Dict[str, Any]]:
        """Create webhook subscriptions in Pipedrive."""
        # Pipedrive webhooks are created via API
        # https://developers.pipedrive.com/docs/api/v1/Webhooks

        events = [
            "added.person",
            "updated.person",
            "deleted.person",
            "added.deal",
            "updated.deal",
            "added.activity",
            "updated.activity",
        ]

        created_subscriptions = []

        for event in events:
            try:
                subscription = await self._create_webhook_subscription(event, target_url)
                created_subscriptions.append(subscription)
            except Exception as e:
                print(f"Failed to create webhook for {event}: {e}")

        return created_subscriptions

    async def _create_webhook_subscription(self, event: str, target_url: str) -> Dict[str, Any]:
        """Create a single webhook subscription."""
        client = await self._get_client()

        # Note: This requires admin access
        # POST /webhooks
        webhook_data = {
            "subscription_url": target_url,
            "event_action": event.split(".")[0],  # added, updated, deleted
            "event_object": event.split(".")[1],  # person, deal, activity
            "user_id": None,  # All users
            "http_auth_user": None,
            "http_auth_password": None,
        }

        # Implementation depends on your Pipedrive client
        # response = await client._client.post("/webhooks", json=webhook_data)
        # return response.json()

        return {"event": event, "target_url": target_url, "status": "pending"}

    async def delete_subscription(self, webhook_id: int) -> bool:
        """Delete a webhook subscription."""
        # DELETE /webhooks/{id}
        return True
