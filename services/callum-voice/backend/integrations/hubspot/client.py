#!/usr/bin/env python3
"""
HubSpot CRM Integration with OAuth support
Enhanced client for bi-directional sync
"""
import os
import httpx
from datetime import datetime
from typing import Optional, Dict, Any, List
from fastapi import HTTPException, status

from integrations.hubspot.oauth import HubSpotOAuth, OAuthTokenManager, token_encryption

HUBSPOT_API_BASE = "https://api.hubapi.com"


class HubSpotClient:
    """HubSpot API client with OAuth authentication."""

    def __init__(self, crm_connection=None, api_key: Optional[str] = None):
        self.crm_connection = crm_connection
        self.api_key = api_key or os.getenv("HUBSPOT_API_KEY")
        self._client: Optional[httpx.AsyncClient] = None
        self._token_manager: Optional[OAuthTokenManager] = None

        if crm_connection:
            self._token_manager = OAuthTokenManager(crm_connection)

    async def _get_client(self) -> httpx.AsyncClient:
        """Get HTTP client with proper authentication."""
        if self._client is None:
            headers = {}

            if self._token_manager:
                # Use OAuth
                access_token = await self._token_manager.get_valid_access_token()
                headers["Authorization"] = f"Bearer {access_token}"
            elif self.api_key:
                # Fallback to API key
                headers["Authorization"] = f"Bearer {self.api_key}"
            else:
                raise ValueError("No authentication method available")

            self._client = httpx.AsyncClient(
                headers=headers,
                base_url=HUBSPOT_API_BASE,
                timeout=30.0
            )

        return self._client

    async def close(self):
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    # ==================== Contact Operations ====================

    async def create_contact(self, lead_data: Dict[str, Any]) -> Dict:
        """Create a contact in HubSpot from a lead."""
        client = await self._get_client()

        properties = self._map_lead_to_contact_properties(lead_data)

        response = await client.post(
            "/crm/v3/objects/contacts",
            json={"properties": properties}
        )
        response.raise_for_status()
        return response.json()

    async def update_contact(self, contact_id: str, lead_data: Dict[str, Any]) -> Dict:
        """Update a HubSpot contact."""
        client = await self._get_client()

        properties = self._map_lead_to_contact_properties(lead_data)

        response = await client.patch(
            f"/crm/v3/objects/contacts/{contact_id}",
            json={"properties": properties}
        )
        response.raise_for_status()
        return response.json()

    async def get_contact_by_id(self, contact_id: str) -> Optional[Dict]:
        """Get contact by HubSpot ID."""
        client = await self._get_client()

        response = await client.get(
            f"/crm/v3/objects/contacts/{contact_id}",
            params={"properties": "email,firstname,lastname,phone,company,jobtitle,hs_lead_status,lead_source"}
        )

        if response.status_code == 404:
            return None

        response.raise_for_status()
        return response.json()

    async def search_contacts(self, email: Optional[str] = None, phone: Optional[str] = None) -> List[Dict]:
        """Search for contacts by email or phone."""
        client = await self._get_client()

        filters = []
        if email:
            filters.append({
                "propertyName": "email",
                "operator": "EQ",
                "value": email
            })
        if phone:
            filters.append({
                "propertyName": "phone",
                "operator": "EQ",
                "value": phone
            })

        if not filters:
            return []

        response = await client.post(
            "/crm/v3/objects/contacts/search",
            json={
                "filterGroups": [{"filters": filters}],
                "properties": ["email", "firstname", "lastname", "phone", "company", "jobtitle"],
                "limit": 10
            }
        )
        response.raise_for_status()

        results = response.json().get("results", [])
        return results

    # ==================== Deal Operations ====================

    async def create_deal(self, contact_id: str, deal_data: Dict[str, Any]) -> Dict:
        """Create a deal in HubSpot for a hot lead."""
        client = await self._get_client()

        properties = {
            "dealname": deal_data.get("deal_name", f"AI Lead - {deal_data.get('company', 'Unknown')}"),
            "pipeline": deal_data.get("pipeline", "default"),
            "dealstage": deal_data.get("dealstage", "appointmentscheduled"),
        }

        if deal_data.get("estimated_value"):
            properties["amount"] = str(deal_data["estimated_value"])
        if deal_data.get("expected_close_date"):
            properties["closedate"] = deal_data["expected_close_date"]

        response = await client.post(
            "/crm/v3/objects/deals",
            json={"properties": properties}
        )
        response.raise_for_status()
        result = response.json()

        # Associate deal with contact
        if result.get("id"):
            await self._associate_deal_contact(result["id"], contact_id)

        return result

    async def update_deal(self, deal_id: str, deal_data: Dict[str, Any]) -> Dict:
        """Update a HubSpot deal."""
        client = await self._get_client()

        properties = {}
        if "dealstage" in deal_data:
            properties["dealstage"] = deal_data["dealstage"]
        if "amount" in deal_data:
            properties["amount"] = str(deal_data["amount"])
        if "closedate" in deal_data:
            properties["closedate"] = deal_data["closedate"]
        if "dealname" in deal_data:
            properties["dealname"] = deal_data["dealname"]

        response = await client.patch(
            f"/crm/v3/objects/deals/{deal_id}",
            json={"properties": properties}
        )
        response.raise_for_status()
        return response.json()

    async def _associate_deal_contact(self, deal_id: str, contact_id: str):
        """Associate a deal with a contact."""
        client = await self._get_client()

        await client.put(
            f"/crm/v4/objects/deal/{deal_id}/associations/contact/{contact_id}",
            json=[{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 3}]
        )

    # ==================== Engagement (Call) Operations ====================

    async def create_engagement(self, contact_id: str, call_data: Dict[str, Any]) -> Dict:
        """Log a call as an engagement in HubSpot."""
        client = await self._get_client()

        # HubSpot uses new v3 API for calls
        properties = {
            "hs_timestamp": int(datetime.utcnow().timestamp() * 1000),
            "hs_call_body": call_data.get("summary", "AI agent call"),
            "hs_call_duration": call_data.get("duration", 0) * 1000,  # milliseconds
            "hs_call_disposition": self._map_outcome_to_disposition(call_data.get("outcome")),
            "hs_call_status": "COMPLETED",
            "hs_call_title": f"Call with {call_data.get('lead_name', 'Lead')}",
        }

        if call_data.get("recording_url"):
            properties["hs_call_recording_url"] = call_data["recording_url"]

        response = await client.post(
            "/crm/v3/objects/calls",
            json={"properties": properties}
        )
        response.raise_for_status()
        result = response.json()

        # Associate call with contact
        if result.get("id"):
            await self._associate_call_contact(result["id"], contact_id)

        return result

    async def _associate_call_contact(self, call_id: str, contact_id: str):
        """Associate a call with a contact."""
        client = await self._get_client()

        await client.put(
            f"/crm/v4/objects/calls/{call_id}/associations/contact/{contact_id}",
            json=[{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 194}]
        )

    def _map_outcome_to_disposition(self, outcome: Optional[str]) -> str:
        """Map call outcome to HubSpot disposition."""
        mapping = {
            "qualified": "f9e63844-277a-4c04-8307-5e9f70ab970e",  # Connected
            "not_interested": "7d2b7c8e-488a-42db-8f59-3c86ab77c37e",  # Not interested
            "callback": "2c5e2a4e-cd9a-4d4a-8c6e-2f2e8c7d5a1b",  # Callback requested
            "meeting_booked": "a4d66f8c-8e64-4b1e-9c5a-7d9e3b2c1f4a",  # Meeting booked
            "no_answer": "b1c2d3e4-f5g6-7h8i-9j0k-l1m2n3o4p5q6",  # No answer
        }
        return mapping.get(outcome, "")

    # ==================== Property Mapping ====================

    def _map_lead_to_contact_properties(self, lead_data: Dict[str, Any]) -> Dict[str, str]:
        """Map lead data to HubSpot contact properties."""
        properties = {}

        if "email" in lead_data:
            properties["email"] = lead_data["email"]
        if "name" in lead_data:
            name_parts = lead_data["name"].split(maxsplit=1)
            properties["firstname"] = name_parts[0]
            if len(name_parts) > 1:
                properties["lastname"] = name_parts[1]
        if "phone" in lead_data:
            properties["phone"] = lead_data["phone"]
        if "company" in lead_data:
            properties["company"] = lead_data["company"]
        if "title" in lead_data:
            properties["jobtitle"] = lead_data["title"]

        # Status mapping
        status_map = {
            "new": "NEW",
            "contacted": "OPEN",
            "qualified": "OPEN",
            "hot": "OPEN",
            "warm": "OPEN",
            "cold": "NEW",
            "converted": "IN_PROGRESS",
            "lost": "UNQUALIFIED",
        }
        if "status" in lead_data:
            properties["hs_lead_status"] = status_map.get(lead_data["status"], "NEW")

        # Source
        properties["lead_source"] = lead_data.get("source", "AI Agent")

        # Custom field mappings (from CRMConnection field_mappings)
        if self.crm_connection and self.crm_connection.field_mappings:
            for our_field, crm_field in self.crm_connection.field_mappings.items():
                if our_field in lead_data and crm_field.startswith("hs_"):
                    properties[crm_field] = str(lead_data[our_field])

        return properties

    def _map_contact_to_lead(self, contact_data: Dict[str, Any]) -> Dict[str, Any]:
        """Map HubSpot contact to lead data."""
        props = contact_data.get("properties", {})

        lead_data = {
            "hubspot_id": contact_data["id"],
            "email": props.get("email"),
            "phone": props.get("phone"),
            "company": props.get("company"),
            "title": props.get("jobtitle"),
        }

        # Combine first and last name
        firstname = props.get("firstname", "")
        lastname = props.get("lastname", "")
        lead_data["name"] = f"{firstname} {lastname}".strip()

        # Reverse map status
        hs_status = props.get("hs_lead_status")
        if hs_status == "NEW":
            lead_data["status"] = "new"
        elif hs_status == "OPEN":
            lead_data["status"] = "contacted"
        elif hs_status == "IN_PROGRESS":
            lead_data["status"] = "qualified"
        elif hs_status == "UNQUALIFIED":
            lead_data["status"] = "lost"

        # Apply custom field mappings
        if self.crm_connection and self.crm_connection.field_mappings:
            for our_field, crm_field in self.crm_connection.field_mappings.items():
                if crm_field in props:
                    lead_data[our_field] = props[crm_field]

        return lead_data

    # ==================== Webhook Processing ====================

    async def process_webhook_event(self, event_type: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process incoming HubSpot webhook event."""
        event_handlers = {
            "contact.creation": self._handle_contact_creation,
            "contact.propertyChange": self._handle_contact_update,
            "deal.creation": self._handle_deal_creation,
            "deal.propertyChange": self._handle_deal_update,
        }

        handler = event_handlers.get(event_type)
        if handler:
            return await handler(payload)

        return None

    async def _handle_contact_creation(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle contact creation webhook."""
        contact_id = payload.get("objectId")
        if not contact_id:
            return None

        # Fetch full contact details
        contact = await self.get_contact_by_id(contact_id)
        if not contact:
            return None

        return {
            "action": "create_lead",
            "data": self._map_contact_to_lead(contact)
        }

    async def _handle_contact_update(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle contact update webhook."""
        contact_id = payload.get("objectId")
        changed_property = payload.get("propertyName")

        if not contact_id:
            return None

        # Fetch full contact details
        contact = await self.get_contact_by_id(contact_id)
        if not contact:
            return None

        return {
            "action": "update_lead",
            "hubspot_id": contact_id,
            "changed_property": changed_property,
            "data": self._map_contact_to_lead(contact)
        }

    async def _handle_deal_creation(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle deal creation webhook."""
        # Deal webhooks typically need association lookup
        # Implementation depends on specific requirements
        return {"action": "log_activity", "type": "deal_created"}

    async def _handle_deal_update(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle deal update webhook."""
        return {"action": "log_activity", "type": "deal_updated"}

    # ==================== Schema Operations ====================

    async def get_contact_properties(self) -> List[Dict[str, Any]]:
        """Get available contact properties from HubSpot."""
        client = await self._get_client()

        response = await client.get("/crm/v3/properties/contacts")
        response.raise_for_status()

        data = response.json()
        return [
            {
                "name": prop["name"],
                "label": prop.get("label", prop["name"]),
                "type": prop.get("type", "string"),
            }
            for prop in data.get("results", [])
        ]
