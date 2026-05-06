#!/usr/bin/env python3
"""
Pipedrive CRM Integration with OAuth support
Handles Persons, Organizations, Deals, and Activities
"""
import os
import httpx
from datetime import datetime
from typing import Optional, Dict, Any, List
from fastapi import HTTPException, status

from integrations.pipedrive.oauth import PipedriveOAuth, PipedriveTokenManager, token_encryption

PIPEDRIVE_API_BASE = "https://api.pipedrive.com/v1"


class PipedriveClient:
    """Pipedrive API client with OAuth authentication."""

    def __init__(self, crm_connection=None, api_token: Optional[str] = None):
        self.crm_connection = crm_connection
        self.api_token = api_token or os.getenv("PIPEDRIVE_API_TOKEN")
        self._client: Optional[httpx.AsyncClient] = None
        self._token_manager: Optional[PipedriveTokenManager] = None
        self._company_domain: Optional[str] = None

        if crm_connection:
            self._token_manager = PipedriveTokenManager(crm_connection)
            # Extract company domain from connection metadata if available
            if crm_connection.field_mappings:
                self._company_domain = crm_connection.field_mappings.get("company_domain")

    async def _get_client(self) -> httpx.AsyncClient:
        """Get HTTP client with proper authentication."""
        if self._client is None:
            headers = {}
            base_url = PIPEDRIVE_API_BASE

            if self._token_manager:
                # Use OAuth
                access_token = await self._token_manager.get_valid_access_token()
                headers["Authorization"] = f"Bearer {access_token}"
            elif self.api_token:
                # Fallback to API token (legacy)
                headers["Authorization"] = f"Bearer {api_token}"
            else:
                raise ValueError("No authentication method available")

            self._client = httpx.AsyncClient(
                headers=headers,
                base_url=base_url,
                timeout=30.0
            )

        return self._client

    async def close(self):
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    # ==================== Person Operations ====================

    async def create_person(self, lead_data: Dict[str, Any]) -> Dict:
        """Create a person in Pipedrive from a lead."""
        client = await self._get_client()

        properties = self._map_lead_to_person_properties(lead_data)

        response = await client.post("/persons", json=properties)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    async def update_person(self, person_id: int, lead_data: Dict[str, Any]) -> Dict:
        """Update a Pipedrive person."""
        client = await self._get_client()

        properties = self._map_lead_to_person_properties(lead_data)

        response = await client.put(f"/persons/{person_id}", json=properties)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    async def get_person_by_id(self, person_id: int) -> Optional[Dict]:
        """Get person by Pipedrive ID."""
        client = await self._get_client()

        response = await client.get(f"/persons/{person_id}")

        if response.status_code == 404:
            return None

        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            return None

        return result.get("data")

    async def search_persons(self, term: str) -> List[Dict]:
        """Search for persons by name, email, or phone."""
        client = await self._get_client()

        response = await client.get(
            "/persons/find",
            params={
                "term": term,
                "fields": "name,email,phone",
                "limit": 10,
            }
        )
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            return []

        return result.get("data", [])

    async def get_person_by_email(self, email: str) -> Optional[Dict]:
        """Find person by email."""
        persons = await self.search_persons(email)
        for person in persons:
            emails = person.get("email", [])
            for e in emails:
                if e.get("value", "").lower() == email.lower():
                    return person
        return None

    # ==================== Organization Operations ====================

    async def create_organization(self, name: str, address: Optional[str] = None) -> Dict:
        """Create an organization in Pipedrive."""
        client = await self._get_client()

        data = {"name": name}
        if address:
            data["address"] = address

        response = await client.post("/organizations", json=data)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    async def get_or_create_organization(self, company_name: str) -> Optional[int]:
        """Get existing organization or create new one."""
        client = await self._get_client()

        # Search for existing organization
        response = await client.get(
            "/organizations/find",
            params={"term": company_name, "limit": 5}
        )
        response.raise_for_status()
        result = response.json()

        if result.get("success") and result.get("data"):
            return result["data"][0].get("id")

        # Create new organization
        org = await self.create_organization(company_name)
        return org.get("id")

    # ==================== Deal Operations ====================

    async def create_deal(self, person_id: int, deal_data: Dict[str, Any], org_id: Optional[int] = None) -> Dict:
        """Create a deal in Pipedrive."""
        client = await self._get_client()

        properties = {
            "title": deal_data.get("deal_name", f"AI Lead Deal"),
            "person_id": person_id,
            "stage_id": deal_data.get("stage_id"),
            "pipeline_id": deal_data.get("pipeline_id"),
            "value": deal_data.get("estimated_value", 0),
            "currency": deal_data.get("currency", "USD"),
        }

        if org_id:
            properties["org_id"] = org_id

        if deal_data.get("expected_close_date"):
            properties["expected_close_date"] = deal_data["expected_close_date"]

        # Add custom fields if mapping exists
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if local_field in deal_data and crm_field.startswith("cf_"):
                    properties[crm_field] = deal_data[local_field]

        response = await client.post("/deals", json=properties)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    async def update_deal(self, deal_id: int, deal_data: Dict[str, Any]) -> Dict:
        """Update a Pipedrive deal."""
        client = await self._get_client()

        properties = {}
        if "stage_id" in deal_data:
            properties["stage_id"] = deal_data["stage_id"]
        if "value" in deal_data:
            properties["value"] = deal_data["value"]
        if "expected_close_date" in deal_data:
            properties["expected_close_date"] = deal_data["expected_close_date"]
        if "status" in deal_data:
            properties["status"] = deal_data["status"]

        response = await client.put(f"/deals/{deal_id}", json=properties)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    async def get_pipeline_stages(self) -> List[Dict]:
        """Get available pipeline stages."""
        client = await self._get_client()

        response = await client.get("/stages")
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            return []

        return result.get("data", [])

    # ==================== Activity (Call) Operations ====================

    async def create_call_activity(self, person_id: int, call_data: Dict[str, Any], deal_id: Optional[int] = None) -> Dict:
        """Log a call as an activity in Pipedrive."""
        client = await self._get_client()

        activity_data = {
            "subject": call_data.get("subject", f"Call with {call_data.get('lead_name', 'Lead')}"),
            "type": "call",
            "person_id": person_id,
            "done": True,
            "note": call_data.get("summary", "AI agent call"),
            "duration": call_data.get("duration", 0) / 60,  # Convert to minutes
        }

        if deal_id:
            activity_data["deal_id"] = deal_id

        # Map outcome to activity status
        outcome = call_data.get("outcome")
        if outcome == "qualified":
            activity_data["status"] = "done"
        elif outcome == "callback":
            activity_data["status"] = "planned"
            activity_data["done"] = False

        response = await client.post("/activities", json=activity_data)
        response.raise_for_status()
        result = response.json()

        if not result.get("success"):
            raise Exception(f"Pipedrive error: {result.get('error', 'Unknown error')}")

        return result.get("data", {})

    # ==================== Property Mapping ====================

    def _map_lead_to_person_properties(self, lead_data: Dict[str, Any]) -> Dict[str, Any]:
        """Map lead data to Pipedrive person properties."""
        properties = {
            "name": lead_data.get("name"),
        }

        if "email" in lead_data:
            properties["email"] = [{"value": lead_data["email"], "primary": True, "label": "work"}]
        if "phone" in lead_data:
            properties["phone"] = [{"value": lead_data["phone"], "primary": True, "label": "work"}]

        # Add organization if company exists
        if lead_data.get("company"):
            # Organization will be handled separately
            pass

        # Custom fields
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if local_field in lead_data and crm_field.startswith("cf_"):
                    # Custom field - needs to be configured in Pipedrive first
                    properties[crm_field] = lead_data[local_field]

        return properties

    def _map_person_to_lead(self, person_data: Dict[str, Any]) -> Dict[str, Any]:
        """Map Pipedrive person to lead data."""
        lead_data = {
            "pipedrive_id": str(person_data.get("id")),
            "name": person_data.get("name"),
        }

        # Extract email
        emails = person_data.get("email", [])
        if emails:
            lead_data["email"] = emails[0].get("value")

        # Extract phone
        phones = person_data.get("phone", [])
        if phones:
            lead_data["phone"] = phones[0].get("value")

        # Get organization
        org = person_data.get("org_id")
        if org and isinstance(org, dict):
            lead_data["company"] = org.get("name")
        elif org:
            lead_data["company"] = str(org)

        # Apply custom field mappings
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if crm_field in person_data:
                    lead_data[local_field] = person_data[crm_field]

        return lead_data

    # ==================== Webhook Processing ====================

    async def process_webhook_event(self, event_type: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process incoming Pipedrive webhook event."""
        event_handlers = {
            "added.person": self._handle_person_added,
            "updated.person": self._handle_person_updated,
            "added.deal": self._handle_deal_added,
            "updated.deal": self._handle_deal_updated,
            "added.activity": self._handle_activity_added,
        }

        handler = event_handlers.get(event_type)
        if handler:
            return await handler(payload)

        return None

    async def _handle_person_added(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle person added webhook."""
        person_data = payload.get("current", {})
        if not person_data:
            return None

        return {
            "action": "create_lead",
            "data": self._map_person_to_lead(person_data)
        }

    async def _handle_person_updated(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle person updated webhook."""
        person_data = payload.get("current", {})
        previous_data = payload.get("previous", {})

        if not person_data:
            return None

        return {
            "action": "update_lead",
            "pipedrive_id": str(person_data.get("id")),
            "changed_fields": list(previous_data.keys()) if previous_data else [],
            "data": self._map_person_to_lead(person_data)
        }

    async def _handle_deal_added(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle deal added webhook."""
        deal_data = payload.get("current", {})

        return {
            "action": "log_activity",
            "type": "deal_created",
            "deal_id": deal_data.get("id"),
            "person_id": deal_data.get("person_id"),
        }

    async def _handle_deal_updated(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle deal updated webhook."""
        deal_data = payload.get("current", {})
        previous = payload.get("previous", {})

        # Check for stage change
        if "stage_id" in previous:
            return {
                "action": "log_activity",
                "type": "deal_stage_changed",
                "deal_id": deal_data.get("id"),
                "old_stage": previous.get("stage_id"),
                "new_stage": deal_data.get("stage_id"),
            }

        return {
            "action": "log_activity",
            "type": "deal_updated",
            "deal_id": deal_data.get("id"),
        }

    async def _handle_activity_added(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle activity added webhook."""
        activity_data = payload.get("current", {})

        return {
            "action": "log_activity",
            "type": "activity_added",
            "activity_type": activity_data.get("type"),
            "person_id": activity_data.get("person_id"),
            "deal_id": activity_data.get("deal_id"),
        }

    # ==================== Schema Operations ====================

    async def get_person_fields(self) -> List[Dict[str, Any]]:
        """Get available person fields from Pipedrive."""
        client = await self._get_client()

        response = await client.get("/personFields")
        response.raise_for_status()

        result = response.json()
        if not result.get("success"):
            return []

        return [
            {
                "name": field.get("key"),
                "label": field.get("name"),
                "type": field.get("field_type", "string"),
                "is_custom": field.get("is_custom", False),
            }
            for field in result.get("data", [])
        ]
