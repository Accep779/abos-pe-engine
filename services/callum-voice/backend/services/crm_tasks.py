from database import AsyncSessionLocal
from models.lead import Lead
from models.call import Call
from sqlalchemy import select
from integrations.hubspot.sync import HubSpotSyncService
from integrations.pipedrive.sync import PipedriveSyncService
from integrations.salesforce.sync import SalesforceSyncService

async def sync_lead_to_crm(organization_id: str, lead_id: str):
    """
    Background task to sync a lead to CRM (HubSpot, Pipedrive, Salesforce).
    Used for manual creations/updates.
    """
    async with AsyncSessionLocal() as db:
        try:
            # Fetch Lead
            result = await db.execute(select(Lead).where(Lead.id == lead_id))
            lead = result.scalar_one_or_none()
            
            if not lead:
                print(f"⚠️ Sync skipped: Lead {lead_id} not found")
                return

            # HubSpot Sync
            hs_service = HubSpotSyncService(db, organization_id)
            hs_success = await hs_service.sync_lead_to_hubspot(lead)
            if hs_success:
                print(f"✅ HubSpot Sync Success: Lead {lead.id}")
                
            # Pipedrive Sync
            pd_service = PipedriveSyncService(db, organization_id)
            pd_success = await pd_service.sync_lead_to_pipedrive(lead)
            if pd_success:
                print(f"✅ Pipedrive Sync Success: Lead {lead.id}")

            # Salesforce Sync
            sf_service = SalesforceSyncService(db, organization_id)
            sf_success = await sf_service.sync_lead_to_salesforce(lead)
            if sf_success:
                print(f"✅ Salesforce Sync Success: Lead {lead.id}")

            await db.commit()
            
        except Exception as e:
            print(f"❌ Background Lead Sync Error: {e}")

async def process_qualified_lead(organization_id: str, call_id: str, qualification_data: dict):
    """
    Background task to process a qualified lead (Sync + Create Deal).
    """
    async with AsyncSessionLocal() as db:
        try:
            # Find the lead associated with the call
            call_result = await db.execute(select(Call).where(Call.id == call_id))
            call = call_result.scalar_one_or_none()
            
            if not call or not call.lead_id:
                print(f"⚠️ Deal creation skipped: Call {call_id} not found or no lead attached")
                return

            # Get the lead directly
            lead_result = await db.execute(select(Lead).where(Lead.id == call.lead_id))
            lead = lead_result.scalar_one_or_none()
            
            if not lead:
                 print(f"⚠️ Deal creation skipped: Lead {call.lead_id} not found")
                 return

            # Prepare Deal Data
            deal_data = {
                "deal_name": f"AI Lead - {lead.company or lead.name}",
                "estimated_value": qualification_data.get("estimated_value", 0),
                "dealstage": "appointmentscheduled", # Default stage
                "pipeline": "default",
                # Salesforce specific
                "opportunity_name": f"AI Lead - {lead.company or lead.name}",
                "stage": "Prospecting"
            }
            
            # HubSpot Deal
            hs_service = HubSpotSyncService(db, organization_id)
            hs_success = await hs_service.create_deal_for_qualified_lead(lead, deal_data)
            if hs_success:
                print(f"✅ HubSpot Deal Created: Lead {lead.id}")
                
            # Pipedrive Deal
            pd_service = PipedriveSyncService(db, organization_id)
            pd_success = await pd_service.create_deal_for_qualified_lead(lead, deal_data)
            if pd_success:
                print(f"✅ Pipedrive Deal Created: Lead {lead.id}")

            # Salesforce Opportunity
            sf_service = SalesforceSyncService(db, organization_id)
            sf_success = await sf_service.create_opportunity_for_qualified_lead(lead, deal_data)
            if sf_success:
                print(f"✅ Salesforce Opportunity Created: Lead {lead.id}")

            await db.commit()
            
        except Exception as e:
            print(f"❌ Background Deal Creation Error: {e}")

async def sync_call_log(organization_id: str, call_id: str):
    """
    Background task to sync a call log to CRM.
    """
    async with AsyncSessionLocal() as db:
        try:
             # Fetch Call
             call_result = await db.execute(select(Call).where(Call.id == call_id))
             call = call_result.scalar_one_or_none()
             
             if not call or not call.lead_id:
                 return

             # Fetch Lead
             lead_result = await db.execute(select(Lead).where(Lead.id == call.lead_id))
             lead = lead_result.scalar_one_or_none()
             
             if not lead:
                 return
                 
             # HubSpot Sync
             hs_service = HubSpotSyncService(db, organization_id)
             await hs_service.sync_call_to_hubspot(call, lead)

             # Pipedrive Sync
             pd_service = PipedriveSyncService(db, organization_id)
             await pd_service.sync_call_to_pipedrive(call, lead)

             # Salesforce Sync
             sf_service = SalesforceSyncService(db, organization_id)
             await sf_service.sync_call_to_salesforce(call, lead)
        
        except Exception as e:
            print(f"❌ Background Call Log Error: {e}")
