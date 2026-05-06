"""
[INTENDED FEATURE]: Classified as "Disconnected" in Dead Code Triage. NOT currently integrated.
Built-in HubSpot sync skill for the sales agent.

Synchronizes lead and call data with HubSpot CRM.
Triggered by lead.qualified and call.completed events.
"""
import logging
import httpx
import os
from typing import List, Optional, Dict, Any
from datetime import datetime

from ..base_skill import BaseSkill, Tool, ToolParameter, SkillState, ToolType

logger = logging.getLogger(__name__)


class HubSpotSyncSkill(BaseSkill):
    """Syncs lead data with HubSpot CRM using functional API calls.

    Requires HUBSPOT_ACCESS_TOKEN in the environment.
    """

    def __init__(self, config=None):
        super().__init__("hubspot_sync", "1.1.0", config)
        self.access_token = os.getenv("HUBSPOT_ACCESS_TOKEN")
        self.base_url = "https://api.hubapi.com"
        
        self.sync_enabled = True
        self.create_deals = True
        
        if not self.access_token:
            logger.warning("HUBSPOT_ACCESS_TOKEN not found. HubSpot sync will be disabled.")
            self.sync_enabled = False

    def _get_headers(self):
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }

    def get_tools(self) -> List[Tool]:
        """Get HubSpot sync tools."""
        return [
            Tool(
                name="sync_lead_to_hubspot",
                description="Full sync: Find/create contact, create deal if qualified, log activity",
                parameters=[
                    ToolParameter(name="lead_id", type="string", description="Internal lead ID", required=True),
                    ToolParameter(name="name", type="string", description="Lead name", required=True),
                    ToolParameter(name="email", type="string", description="Lead email", required=False),
                    ToolParameter(name="phone", type="string", description="Lead phone", required=False),
                    ToolParameter(name="company", type="string", description="Company name", required=False),
                    ToolParameter(name="status", type="string", description="Lead status (hot, warm, cold)", required=True),
                    ToolParameter(name="qualification_data", type="object", description="BANT data", required=False)
                ],
                tool_type=ToolType.FUNCTION,
                handler=self._sync_lead_to_hubspot
            )
        ]

    async def _api_call(self, method: str, path: str, json_data: Dict = None) -> Dict:
        """Helper for making authenticated HubSpot API calls."""
        if not self.sync_enabled:
            return {"error": "HubSpot sync disabled"}

        async with httpx.AsyncClient() as client:
            response = await client.request(
                method,
                f"{self.base_url}{path}",
                headers=self._get_headers(),
                json=json_data,
                timeout=10.0
            )
            response.raise_for_status()
            return response.json()

    async def _find_contact(self, email: str = None, phone: str = None) -> Optional[str]:
        """Search for a contact in HubSpot."""
        if not email and not phone:
            return None

        filters = []
        if email:
            filters.append({"propertyName": "email", "operator": "EQ", "value": email})
        if phone:
            filters.append({"propertyName": "phone", "operator": "EQ", "value": phone})

        payload = {
            "filterGroups": [{"filters": filters}],
            "properties": ["email", "firstname", "lastname"]
        }
        
        try:
            results = await self._api_call("POST", "/crm/v3/objects/contacts/search", payload)
            if results.get("total", 0) > 0:
                return results["results"][0]["id"]
        except Exception as e:
            logger.error(f"HubSpot search failed: {e}")
        return None

    def _parse_name(self, name: str):
        parts = name.split(maxsplit=1)
        return (parts[0], parts[1]) if len(parts) > 1 else (parts[0], "")

    async def _sync_lead_to_hubspot(
        self,
        lead_id: str,
        name: str,
        email: str = None,
        phone: str = None,
        company: str = None,
        status: str = "cold",
        qualification_data: Dict[str, Any] = None,
        state: SkillState = None
    ) -> Dict[str, Any]:
        """Orchestrate the full HubSpot sync flow."""
        logger.info(f"Syncing lead {name} to HubSpot")
        
        try:
            # 1. Find or Create Contact
            contact_id = await self._find_contact(email, phone)
            is_new = False
            
            first, last = self._parse_name(name)
            properties = {
                "firstname": first,
                "lastname": last,
                "email": email,
                "phone": phone,
                "company": company,
                "lead_source": "ABOS AI Agent"
            }
            
            if contact_id:
                await self._api_call("PATCH", f"/crm/v3/objects/contacts/{contact_id}", {"properties": properties})
            else:
                res = await self._api_call("POST", "/crm/v3/objects/contacts", {"properties": properties})
                contact_id = res["id"]
                is_new = True

            # 2. Create Deal if Hot
            deal_id = None
            if status in ["hot", "qualified"]:
                deal_props = {
                    "dealname": f"AI Qualified: {name} - {company or 'Retail'}",
                    "pipeline": "default",
                    "dealstage": "appointmentscheduled",
                    "amount": "0" # Placeholder
                }
                deal_res = await self._api_call("POST", "/crm/v3/objects/deals", {"properties": deal_props})
                deal_id = deal_res["id"]
                
                # Associate deal with contact
                await self._api_call("PUT", f"/crm/v3/objects/deals/{deal_id}/associations/contact/{contact_id}/3")

            # 3. Log Engagement (Call Summary)
            engagement_note = f"AI Qualification Call Completed.\nStatus: {status}\nDate: {datetime.now().isoformat()}"
            if qualification_data:
                bant = qualification_data.get("bant_criteria", {})
                engagement_note += f"\nBANT:\n- Budget: {bant.get('budget')}\n- Authority: {bant.get('authority')}\n- Need: {bant.get('need')}\n- Timeline: {bant.get('timeline')}"
            
            await self._api_call("POST", "/crm/v3/objects/notes", {
                "properties": {"hs_note_body": engagement_note, "hs_timestamp": datetime.now().isoformat()},
                "associations": [{"to": {"id": contact_id}, "types": [{"associationCategory": "HUBSPOT_DEFINED", "associationTypeId": 202}]}]
            })

            return {
                "success": True,
                "contact_id": contact_id,
                "deal_id": deal_id,
                "is_new_contact": is_new,
                "message": f"Successfully synced {name} to HubSpot."
            }

        except Exception as e:
            logger.error(f"HubSpot sync error: {e}")
            return {"success": False, "error": str(e)}
