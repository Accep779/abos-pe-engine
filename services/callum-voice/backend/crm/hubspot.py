#!/usr/bin/env python3
"""
HubSpot CRM Integration
"""
import os
import httpx
from typing import Optional, Dict, Any
from datetime import datetime

HUBSPOT_API_BASE = "https://api.hubapi.com"

class HubSpotClient:
    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("HUBSPOT_API_KEY")
        if not self.api_key:
            raise ValueError("HubSpot API key required")
        self.client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {self.api_key}"}
        )
    
    async def create_contact(self, lead_data: Dict[str, Any]) -> Dict:
        """Create a contact in HubSpot from a lead"""
        url = f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts"
        
        properties = {
            "email": lead_data.get("email"),
            "firstname": lead_data.get("name", "").split()[0],
            "lastname": " ".join(lead_data.get("name", "").split()[1:]) if len(lead_data.get("name", "").split()) > 1 else "",
            "phone": lead_data.get("phone"),
            "company": lead_data.get("company"),
            "hs_lead_status": "NEW",
            "lead_source": lead_data.get("source", "AI Agent"),
        }
        
        response = await self.client.post(url, json={"properties": properties})
        response.raise_for_status()
        return response.json()
    
    async def update_contact(self, contact_id: str, data: Dict) -> Dict:
        """Update a HubSpot contact"""
        url = f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts/{contact_id}"
        
        response = await self.client.patch(url, json={"properties": data})
        response.raise_for_status()
        return response.json()
    
    async def create_engagement(self, contact_id: str, call_data: Dict) -> Dict:
        """Log a call as an engagement in HubSpot"""
        url = f"{HUBSPOT_API_BASE}/engagements/v1/engagements"
        
        engagement = {
            "engagement": {
                "type": "CALL",
                "timestamp": int(datetime.utcnow().timestamp() * 1000),
            },
            "associations": {
                "contactIds": [contact_id],
            },
            "metadata": {
                "body": call_data.get("summary", "AI agent call"),
                "durationMilliseconds": call_data.get("duration", 0) * 1000,
                "disposition": call_data.get("outcome", "completed"),
                "status": call_data.get("status", "COMPLETED"),
            }
        }
        
        response = await self.client.post(url, json=engagement)
        response.raise_for_status()
        return response.json()
    
    async def update_lead_score(self, contact_id: str, score: int):
        """Update HubSpot lead score (requires custom property)"""
        url = f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts/{contact_id}"
        
        data = {"properties": {"ai_lead_score": str(score)}}
        response = await self.client.patch(url, json=data)
        response.raise_for_status()
        return response.json()
    
    async def create_deal(self, contact_id: str, deal_data: Dict) -> Dict:
        """Create a deal in HubSpot for a hot lead"""
        url = f"{HUBSPOT_API_BASE}/crm/v3/objects/deals"
        
        properties = {
            "dealname": deal_data.get("deal_name", f"AI Lead - {deal_data.get('company', 'Unknown')}"),
            "pipeline": "default",
            "dealstage": "appointmentscheduled",
            "amount": deal_data.get("estimated_value"),
            "closedate": deal_data.get("expected_close_date"),
        }
        
        response = await self.client.post(url, json={"properties": properties})
        result = response.json()
        
        # Associate deal with contact
        if result.get("id"):
            await self._associate_deal_contact(result["id"], contact_id)
        
        return result
    
    async def _associate_deal_contact(self, deal_id: str, contact_id: str):
        """Associate a deal with a contact"""
        url = f"{HUBSPOT_API_BASE}/crm/v4/objects/deal/{deal_id}/associations/contact/{contact_id}"
        
        await self.client.put(url, json=[{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 3}])
    
    async def close(self):
        await self.client.aclose()

# FastAPI webhook handler for HubSpot
async def handle_hubspot_webhook(payload: Dict) -> bool:
    """Process incoming HubSpot webhook"""
    # Handle HubSpot webhook events
    # Example: contact creation, deal updates
    return True
