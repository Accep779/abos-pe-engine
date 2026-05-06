#!/usr/bin/env python3
"""
Salesforce CRM Integration with OAuth support
Handles Leads, Contacts, Opportunities, and Tasks
"""
import os
import httpx
from datetime import datetime
from typing import Optional, Dict, Any, List
from fastapi import HTTPException, status

from integrations.salesforce.oauth import SalesforceOAuth, SalesforceTokenManager, token_encryption


class SalesforceClient:
    """Salesforce API client with OAuth authentication."""

    def __init__(self, crm_connection=None, username: Optional[str] = None, password: Optional[str] = None):
        self.crm_connection = crm_connection
        self.username = username or os.getenv("SALESFORCE_USERNAME")
        self.password = password or os.getenv("SALESFORCE_PASSWORD")
        self._client: Optional[httpx.AsyncClient] = None
        self._token_manager: Optional[SalesforceTokenManager] = None
        self._instance_url: Optional[str] = None
        self._api_version = "v59.0"  # Winter '24

        if crm_connection:
            self._token_manager = SalesforceTokenManager(crm_connection)
            # Extract instance URL from connection metadata
            if crm_connection.field_mappings:
                self._instance_url = crm_connection.field_mappings.get("instance_url")

    async def _get_client(self) -> httpx.AsyncClient:
        """Get HTTP client with proper authentication."""
        if self._client is None:
            headers = {}

            if self._token_manager:
                # Use OAuth
                access_token = await self._token_manager.get_valid_access_token()
                headers["Authorization"] = f"Bearer {access_token}"
            else:
                raise ValueError("No authentication method available")

            self._client = httpx.AsyncClient(
                headers=headers,
                timeout=30.0
            )

        return self._client

    def _get_base_url(self) -> str:
        """Get Salesforce API base URL."""
        if self._instance_url:
            return f"{self._instance_url}/services/data/{self._api_version}"
        raise ValueError("No instance URL available. Please reconnect Salesforce.")

    async def close(self):
        """Close HTTP client."""
        if self._client:
            await self._client.aclose()
            self._client = None

    # ==================== Lead Operations ====================

    async def create_lead(self, lead_data: Dict[str, Any]) -> Dict:
        """Create a Lead in Salesforce."""
        client = await self._get_client()
        base_url = self._get_base_url()

        properties = self._map_lead_to_salesforce_properties(lead_data)

        response = await client.post(
            f"{base_url}/sobjects/Lead",
            json=properties
        )
        response.raise_for_status()
        return response.json()

    async def update_lead(self, lead_id: str, lead_data: Dict[str, Any]) -> Dict:
        """Update a Salesforce Lead."""
        client = await self._get_client()
        base_url = self._get_base_url()

        properties = self._map_lead_to_salesforce_properties(lead_data)

        response = await client.patch(
            f"{base_url}/sobjects/Lead/{lead_id}",
            json=properties
        )
        response.raise_for_status()
        return {"id": lead_id, "success": True}

    async def get_lead_by_id(self, lead_id: str) -> Optional[Dict]:
        """Get Lead by Salesforce ID."""
        client = await self._get_client()
        base_url = self._get_base_url()

        response = await client.get(
            f"{base_url}/sobjects/Lead/{lead_id}",
            params={"fields": "Id,FirstName,LastName,Email,Phone,Company,Title,Status,LeadSource,Description"}
        )

        if response.status_code == 404:
            return None

        response.raise_for_status()
        return response.json()

    async def search_leads(self, email: Optional[str] = None, phone: Optional[str] = None) -> List[Dict]:
        """Search for Leads by email or phone using SOQL."""
        client = await self._get_client()
        base_url = self._get_base_url()

        conditions = []
        if email:
            conditions.append(f"Email = '{email}'")
        if phone:
            conditions.append(f"Phone = '{phone}'")

        if not conditions:
            return []

        where_clause = " OR ".join(conditions)
        query = f"SELECT Id, FirstName, LastName, Email, Phone, Company, Title, Status, LeadSource FROM Lead WHERE {where_clause} LIMIT 10"

        response = await client.get(
            f"{base_url}/query",
            params={"q": query}
        )
        response.raise_for_status()

        result = response.json()
        return result.get("records", [])

    # ==================== Contact Operations ====================

    async def create_contact(self, lead_data: Dict[str, Any], account_id: Optional[str] = None) -> Dict:
        """Create a Contact in Salesforce (for converted leads)."""
        client = await self._get_client()
        base_url = self._get_base_url()

        properties = {
            "FirstName": lead_data.get("name", "").split()[0] if lead_data.get("name") else "",
            "LastName": " ".join(lead_data.get("name", "").split()[1:]) if len(lead_data.get("name", "").split()) > 1 else lead_data.get("name", ""),
            "Email": lead_data.get("email"),
            "Phone": lead_data.get("phone"),
            "Title": lead_data.get("title"),
        }

        if account_id:
            properties["AccountId"] = account_id

        response = await client.post(
            f"{base_url}/sobjects/Contact",
            json=properties
        )
        response.raise_for_status()
        return response.json()

    # ==================== Account Operations ====================

    async def create_account(self, name: str, website: Optional[str] = None) -> Dict:
        """Create an Account in Salesforce."""
        client = await self._get_client()
        base_url = self._get_base_url()

        data = {"Name": name}
        if website:
            data["Website"] = website

        response = await client.post(
            f"{base_url}/sobjects/Account",
            json=data
        )
        response.raise_for_status()
        return response.json()

    async def get_or_create_account(self, company_name: str) -> Optional[str]:
        """Get existing account or create new one."""
        client = await self._get_client()
        base_url = self._get_base_url()

        # Search for existing account
        query = f"SELECT Id FROM Account WHERE Name = '{company_name}' LIMIT 1"
        response = await client.get(
            f"{base_url}/query",
            params={"q": query}
        )
        response.raise_for_status()
        result = response.json()

        if result.get("records"):
            return result["records"][0]["Id"]

        # Create new account
        account = await self.create_account(company_name)
        return account.get("id")

    # ==================== Opportunity Operations ====================

    async def create_opportunity(self, contact_id: str, opp_data: Dict[str, Any], account_id: Optional[str] = None) -> Dict:
        """Create an Opportunity in Salesforce."""
        client = await self._get_client()
        base_url = self._get_base_url()

        properties = {
            "Name": opp_data.get("opportunity_name", f"AI Lead Opportunity"),
            "StageName": opp_data.get("stage", "Prospecting"),
            "CloseDate": opp_data.get("expected_close_date", datetime.utcnow().strftime("%Y-%m-%d")),
            "Amount": opp_data.get("estimated_value"),
        }

        if account_id:
            properties["AccountId"] = account_id

        # Map local fields to Salesforce Opportunity fields
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if local_field in opp_data and crm_field.startswith("Opportunity."):
                    field_name = crm_field.replace("Opportunity.", "")
                    properties[field_name] = opp_data[local_field]

        response = await client.post(
            f"{base_url}/sobjects/Opportunity",
            json=properties
        )
        response.raise_for_status()
        result = response.json()

        # Associate with Contact via OpportunityContactRole if needed
        if result.get("id") and contact_id:
            await self._associate_opportunity_contact(result["id"], contact_id)

        return result

    async def _associate_opportunity_contact(self, opportunity_id: str, contact_id: str):
        """Associate an opportunity with a contact."""
        client = await self._get_client()
        base_url = self._get_base_url()

        await client.post(
            f"{base_url}/sobjects/OpportunityContactRole",
            json={
                "OpportunityId": opportunity_id,
                "ContactId": contact_id,
                "Role": "Decision Maker",
                "IsPrimary": True
            }
        )

    async def update_opportunity(self, opportunity_id: str, opp_data: Dict[str, Any]) -> Dict:
        """Update a Salesforce Opportunity."""
        client = await self._get_client()
        base_url = self._get_base_url()

        properties = {}
        if "stage" in opp_data:
            properties["StageName"] = opp_data["stage"]
        if "estimated_value" in opp_data:
            properties["Amount"] = opp_data["estimated_value"]
        if "expected_close_date" in opp_data:
            properties["CloseDate"] = opp_data["expected_close_date"]
        if "opportunity_name" in opp_data:
            properties["Name"] = opp_data["opportunity_name"]

        response = await client.patch(
            f"{base_url}/sobjects/Opportunity/{opportunity_id}",
            json=properties
        )
        response.raise_for_status()
        return {"id": opportunity_id, "success": True}

    # ==================== Task (Call) Operations ====================

    async def create_task(self, who_id: str, task_data: Dict[str, Any], what_id: Optional[str] = None) -> Dict:
        """Log a call as a Task in Salesforce."""
        client = await self._get_client()
        base_url = self._get_base_url()

        # Salesforce Task object for calls
        properties = {
            "Subject": task_data.get("subject", f"Call with {task_data.get('lead_name', 'Lead')}"),
            "Status": "Completed",
            "Priority": "Normal",
            "WhoId": who_id,  # Lead or Contact ID
            "Description": task_data.get("summary", "AI agent call"),
        }

        if what_id:
            properties["WhatId"] = what_id  # Opportunity or Account ID

        # Set task type to Call
        properties["TaskSubtype"] = "Call"
        properties["CallType"] = "Outbound"

        # Map call duration if available (in minutes)
        if task_data.get("duration"):
            properties["CallDurationInSeconds"] = int(task_data["duration"])

        # Map outcome
        outcome = task_data.get("outcome")
        if outcome:
            properties["Description"] += f"\n\nOutcome: {outcome}"

        response = await client.post(
            f"{base_url}/sobjects/Task",
            json=properties
        )
        response.raise_for_status()
        return response.json()

    # ==================== Property Mapping ====================

    def _map_lead_to_salesforce_properties(self, lead_data: Dict[str, Any]) -> Dict[str, Any]:
        """Map lead data to Salesforce Lead properties."""
        properties = {}

        if "name" in lead_data:
            name_parts = lead_data["name"].split(maxsplit=1)
            properties["FirstName"] = name_parts[0]
            if len(name_parts) > 1:
                properties["LastName"] = name_parts[1]
            else:
                properties["LastName"] = "."  # Last name is required

        if "email" in lead_data:
            properties["Email"] = lead_data["email"]
        if "phone" in lead_data:
            properties["Phone"] = lead_data["phone"]
        if "company" in lead_data:
            properties["Company"] = lead_data["company"]
        if "title" in lead_data:
            properties["Title"] = lead_data["title"]

        # Status mapping
        status_map = {
            "new": "Open - Not Contacted",
            "contacted": "Working - Contacted",
            "qualified": "Working - Contacted",
            "hot": "Qualified",
            "warm": "Working - Contacted",
            "cold": "Open - Not Contacted",
            "converted": "Converted",
            "lost": "Unqualified",
        }
        if "status" in lead_data:
            properties["Status"] = status_map.get(lead_data["status"], "Open - Not Contacted")

        properties["LeadSource"] = lead_data.get("source", "AI Agent")

        # Description with qualification data
        description_parts = []
        if lead_data.get("pain_points"):
            description_parts.append(f"Pain Points: {', '.join(lead_data['pain_points'])}")
        if lead_data.get("timeline"):
            description_parts.append(f"Timeline: {lead_data['timeline']}")
        if lead_data.get("budget"):
            description_parts.append(f"Budget: {lead_data['budget']}")
        if lead_data.get("decision_maker"):
            description_parts.append(f"Decision Maker: Yes")

        if description_parts:
            properties["Description"] = "\n".join(description_parts)

        # Custom field mappings
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if local_field in lead_data:
                    properties[crm_field] = lead_data[local_field]

        return properties

    def _map_salesforce_lead_to_lead(self, lead_record: Dict[str, Any]) -> Dict[str, Any]:
        """Map Salesforce Lead to lead data."""
        lead_data = {
            "salesforce_id": lead_record.get("Id"),
            "email": lead_record.get("Email"),
            "phone": lead_record.get("Phone"),
            "company": lead_record.get("Company"),
            "title": lead_record.get("Title"),
        }

        # Combine first and last name
        firstname = lead_record.get("FirstName", "")
        lastname = lead_record.get("LastName", "")
        lead_data["name"] = f"{firstname} {lastname}".strip()

        # Reverse map status
        sf_status = lead_record.get("Status")
        if sf_status == "Open - Not Contacted":
            lead_data["status"] = "new"
        elif sf_status == "Working - Contacted":
            lead_data["status"] = "contacted"
        elif sf_status == "Qualified":
            lead_data["status"] = "qualified"
        elif sf_status == "Converted":
            lead_data["status"] = "converted"
        elif sf_status == "Unqualified":
            lead_data["status"] = "lost"

        # Apply custom field mappings
        if self.crm_connection and self.crm_connection.field_mappings:
            for local_field, crm_field in self.crm_connection.field_mappings.items():
                if crm_field in lead_record:
                    lead_data[local_field] = lead_record[crm_field]

        return lead_data

    # ==================== Webhook Processing (Platform Events) ====================

    async def process_platform_event(self, event_type: str, payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process incoming Salesforce Platform Event."""
        # Salesforce Platform Events structure depends on your event definition
        # This handles standard events

        event_handlers = {
            "LeadCreated": self._handle_lead_created,
            "LeadUpdated": self._handle_lead_updated,
            "OpportunityCreated": self._handle_opportunity_created,
            "OpportunityUpdated": self._handle_opportunity_updated,
        }

        handler = event_handlers.get(event_type)
        if handler:
            return await handler(payload)

        return None

    async def _handle_lead_created(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle Lead created event."""
        lead_data = payload.get("data", {}).get("sobject", {})

        return {
            "action": "create_lead",
            "data": self._map_salesforce_lead_to_lead(lead_data)
        }

    async def _handle_lead_updated(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle Lead updated event."""
        lead_data = payload.get("data", {}).get("sobject", {})

        return {
            "action": "update_lead",
            "salesforce_id": lead_data.get("Id"),
            "data": self._map_salesforce_lead_to_lead(lead_data)
        }

    async def _handle_opportunity_created(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle Opportunity created event."""
        opp_data = payload.get("data", {}).get("sobject", {})

        return {
            "action": "log_activity",
            "type": "opportunity_created",
            "opportunity_id": opp_data.get("Id"),
            "account_id": opp_data.get("AccountId"),
        }

    async def _handle_opportunity_updated(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Handle Opportunity updated event."""
        opp_data = payload.get("data", {}).get("sobject", {})

        return {
            "action": "log_activity",
            "type": "opportunity_updated",
            "opportunity_id": opp_data.get("Id"),
            "stage": opp_data.get("StageName"),
        }

    # ==================== Schema Operations ====================

    async def get_lead_fields(self) -> List[Dict[str, Any]]:
        """Get available Lead fields from Salesforce."""
        client = await self._get_client()
        base_url = self._get_base_url()

        response = await client.get(
            f"{base_url}/sobjects/Lead/describe"
        )
        response.raise_for_status()

        data = response.json()
        return [
            {
                "name": field["name"],
                "label": field.get("label", field["name"]),
                "type": field.get("type", "string"),
                "custom": field.get("custom", False),
            }
            for field in data.get("fields", [])
        ]

    async def get_opportunity_stages(self) -> List[Dict[str, Any]]:
        """Get available Opportunity stages."""
        client = await self._get_client()
        base_url = self._get_base_url()

        response = await client.get(
            f"{base_url}/sobjects/Opportunity/describe"
        )
        response.raise_for_status()

        data = response.json()
        # Find StageName field
        for field in data.get("fields", []):
            if field["name"] == "StageName":
                return [
                    {"value": val["value"], "label": val["label"]}
                    for val in field.get("picklistValues", [])
                ]

        return []
