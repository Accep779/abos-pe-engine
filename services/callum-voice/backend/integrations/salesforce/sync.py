#!/usr/bin/env python3
"""
Salesforce Bi-directional Sync Service
Handles sync of leads and calls between local DB and Salesforce
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, update
import asyncio

from integrations.salesforce.client import SalesforceClient
from integrations.salesforce.oauth import token_encryption
from models.crm_sync import CRMSyncLog, CRMConnection
from models.lead import Lead
from models.call import Call


class SalesforceSyncService:
    """Service for bi-directional sync with Salesforce."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id
        self._client: Optional[SalesforceClient] = None
        self._connection: Optional[CRMConnection] = None

    async def _get_connection(self) -> Optional[CRMConnection]:
        """Get active Salesforce connection for organization."""
        if self._connection is None:
            result = await self.db.execute(
                select(CRMConnection).where(
                    and_(
                        CRMConnection.organization_id == self.organization_id,
                        CRMConnection.crm_type == "salesforce",
                        CRMConnection.is_active == True
                    )
                )
            )
            self._connection = result.scalar_one_or_none()

        return self._connection

    async def _get_client(self) -> Optional[SalesforceClient]:
        """Get Salesforce client instance."""
        if self._client is None:
            connection = await self._get_connection()
            if connection:
                self._client = SalesforceClient(crm_connection=connection)
        return self._client

    async def _log_sync(
        self,
        entity_type: str,
        entity_id: str,
        operation: str,
        status: str,
        crm_entity_id: Optional[str] = None,
        error_message: Optional[str] = None,
        request_data: Optional[Dict] = None,
        response_data: Optional[Dict] = None,
        http_status: Optional[int] = None
    ):
        """Log a sync operation."""
        log = CRMSyncLog(
            organization_id=self.organization_id,
            entity_type=entity_type,
            entity_id=entity_id,
            crm_type="salesforce",
            operation=operation,
            crm_entity_id=crm_entity_id,
            status=status,
            error_message=error_message,
            request_data=request_data,
            response_data=response_data,
            http_status_code=http_status
        )
        self.db.add(log)
        await self.db.commit()

    # ==================== Lead Sync ====================

    async def sync_lead_to_salesforce(self, lead: Lead) -> bool:
        """Sync a lead to Salesforce (outbound)."""
        client = await self._get_client()
        if not client:
            return False

        try:
            lead_data = {
                "id": lead.id,
                "name": lead.name,
                "email": lead.email,
                "phone": lead.phone,
                "company": lead.company,
                "title": lead.title,
                "status": lead.status,
                "source": lead.source,
                "pain_points": lead.pain_points,
                "timeline": lead.timeline,
                "budget": lead.budget,
                "decision_maker": lead.decision_maker,
                "custom_fields": lead.custom_fields,
            }

            if lead.salesforce_id:
                # Update existing Lead
                result = await client.update_lead(lead.salesforce_id, lead_data)
                operation = "update"
            else:
                # Check if lead already exists by email
                if lead.email:
                    existing = await client.search_leads(email=lead.email)
                    if existing:
                        lead_id = existing[0]["Id"]
                        result = await client.update_lead(lead_id, lead_data)
                        lead.salesforce_id = lead_id
                        operation = "update"
                    else:
                        # Create new Lead
                        result = await client.create_lead(lead_data)
                        lead.salesforce_id = result["id"]
                        operation = "create"
                else:
                    # Create new Lead without checking
                    result = await client.create_lead(lead_data)
                    lead.salesforce_id = result["id"]
                    operation = "create"

            # Save sync log
            await self._log_sync(
                entity_type="lead",
                entity_id=lead.id,
                operation=operation,
                status="success",
                crm_entity_id=lead.salesforce_id,
                request_data=lead_data,
                response_data=result
            )

            await self.db.commit()
            return True

        except Exception as e:
            await self._log_sync(
                entity_type="lead",
                entity_id=lead.id,
                operation="create" if not lead.salesforce_id else "update",
                status="failed",
                error_message=str(e),
                request_data=lead_data if 'lead_data' in locals() else None
            )
            return False

    async def sync_lead_from_salesforce(self, salesforce_id: str) -> Optional[Lead]:
        """Sync a lead from Salesforce to local DB (inbound)."""
        client = await self._get_client()
        if not client:
            return None

        try:
            lead_record = await client.get_lead_by_id(salesforce_id)
            if not lead_record:
                return None

            lead_data = client._map_salesforce_lead_to_lead(lead_record)

            # Check if lead already exists
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == self.organization_id,
                        Lead.salesforce_id == salesforce_id
                    )
                )
            )
            existing_lead = result.scalar_one_or_none()

            if existing_lead:
                # Update existing lead
                for key, value in lead_data.items():
                    if value and hasattr(existing_lead, key):
                        setattr(existing_lead, key, value)
                lead = existing_lead
                operation = "update"
            else:
                # Check by email
                if lead_data.get("email"):
                    result = await self.db.execute(
                        select(Lead).where(
                            and_(
                                Lead.organization_id == self.organization_id,
                                Lead.email == lead_data["email"]
                            )
                        )
                    )
                    existing_by_email = result.scalar_one_or_none()
                    if existing_by_email:
                        existing_by_email.salesforce_id = salesforce_id
                        for key, value in lead_data.items():
                            if value and hasattr(existing_by_email, key):
                                setattr(existing_by_email, key, value)
                        lead = existing_by_email
                        operation = "update"
                    else:
                        # Create new lead
                        lead = Lead(
                            organization_id=self.organization_id,
                            **lead_data
                        )
                        self.db.add(lead)
                        operation = "create"

            await self.db.commit()
            await self.db.refresh(lead)

            # Log sync
            await self._log_sync(
                entity_type="lead",
                entity_id=lead.id,
                operation=operation,
                status="success",
                crm_entity_id=salesforce_id,
                response_data=lead_record
            )

            return lead

        except Exception as e:
            await self._log_sync(
                entity_type="lead",
                entity_id="unknown",
                operation="create",
                status="failed",
                crm_entity_id=salesforce_id,
                error_message=str(e)
            )
            return None

    async def batch_sync_leads_to_salesforce(self, lead_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """Batch sync leads to Salesforce."""
        client = await self._get_client()
        if not client:
            return {"error": "No Salesforce connection"}

        query = select(Lead).where(
            and_(
                Lead.organization_id == self.organization_id,
                Lead.deleted_at.is_(None)
            )
        )

        if lead_ids:
            query = query.where(Lead.id.in_(lead_ids))
        else:
            query = query.where(Lead.salesforce_id.is_(None))

        result = await self.db.execute(query)
        leads = result.scalars().all()

        results = {
            "total": len(leads),
            "success": 0,
            "failed": 0,
            "details": []
        }

        for lead in leads:
            success = await self.sync_lead_to_salesforce(lead)
            if success:
                results["success"] += 1
            else:
                results["failed"] += 1

            results["details"].append({
                "lead_id": lead.id,
                "success": success,
                "salesforce_id": lead.salesforce_id
            })

        return results

    # ==================== Call Sync ====================

    async def sync_call_to_salesforce(self, call: Call, lead: Lead) -> bool:
        """Sync a call to Salesforce as a Task."""
        client = await self._get_client()
        if not client:
            return False

        if not lead.salesforce_id:
            success = await self.sync_lead_to_salesforce(lead)
            if not success:
                return False
            await self.db.refresh(lead)

        try:
            task_data = {
                "lead_name": lead.name,
                "subject": f"Call with {lead.name}",
                "summary": call.summary or f"Call with {lead.name}",
                "duration": call.duration or 0,
                "outcome": call.outcome,
                "recording_url": call.recording_url,
                "status": call.status,
            }

            result = await client.create_task(lead.salesforce_id, task_data)

            # Log sync
            await self._log_sync(
                entity_type="call",
                entity_id=call.id,
                operation="create",
                status="success",
                crm_entity_id=result.get("id"),
                request_data=task_data,
                response_data=result
            )

            return True

        except Exception as e:
            await self._log_sync(
                entity_type="call",
                entity_id=call.id,
                operation="create",
                status="failed",
                error_message=str(e),
                request_data=task_data if 'task_data' in locals() else None
            )
            return False

    async def batch_sync_calls_to_salesforce(self, call_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """Batch sync calls to Salesforce."""
        client = await self._get_client()
        if not client:
            return {"error": "No Salesforce connection"}

        query = select(Call).where(
            and_(
                Call.organization_id == self.organization_id,
                Call.status == "completed",
                Call.ended_at.isnot(None)
            )
        )

        if call_ids:
            query = query.where(Call.id.in_(call_ids))

        result = await self.db.execute(query)
        calls = result.scalars().all()

        results = {
            "total": len(calls),
            "success": 0,
            "failed": 0,
            "details": []
        }

        for call in calls:
            lead_result = await self.db.execute(
                select(Lead).where(Lead.id == call.lead_id)
            )
            lead = lead_result.scalar_one_or_none()

            if not lead:
                results["failed"] += 1
                results["details"].append({
                    "call_id": call.id,
                    "success": False,
                    "error": "Lead not found"
                })
                continue

            success = await self.sync_call_to_salesforce(call, lead)
            if success:
                results["success"] += 1
            else:
                results["failed"] += 1

            results["details"].append({
                "call_id": call.id,
                "success": success
            })

        return results

    # ==================== Opportunity Creation ====================

    async def create_opportunity_for_qualified_lead(self, lead: Lead, opp_data: Dict[str, Any]) -> bool:
        """Create an Opportunity in Salesforce for a qualified lead."""
        client = await self._get_client()
        if not client:
            return False

        # Note: In Salesforce, you typically convert a Lead to Contact+Opportunity
        # This creates a new Opportunity and optionally converts the Lead

        try:
            # Create Account first if company exists
            account_id = None
            if lead.company:
                account_id = await client.get_or_create_account(lead.company)

            # Create Contact (or use existing)
            if not lead.salesforce_id:
                # Create lead first in Salesforce
                success = await self.sync_lead_to_salesforce(lead)
                if not success:
                    return False
                await self.db.refresh(lead)

            # Create Opportunity
            opp_info = {
                "opportunity_name": opp_data.get("opportunity_name", f"AI Lead - {lead.company or lead.name}"),
                "estimated_value": opp_data.get("estimated_value"),
                "expected_close_date": opp_data.get("expected_close_date"),
                "stage": opp_data.get("stage", "Prospecting"),
            }

            # Note: Opportunity is typically linked to Account, not directly to Lead
            # You may need to convert the Lead to a Contact first
            result = await client.create_opportunity(
                lead.salesforce_id,  # This would be Contact ID after conversion
                opp_info,
                account_id
            )

            await self._log_sync(
                entity_type="opportunity",
                entity_id=lead.id,
                operation="create",
                status="success",
                crm_entity_id=result.get("id"),
                request_data=opp_info,
                response_data=result
            )

            return True

        except Exception as e:
            await self._log_sync(
                entity_type="opportunity",
                entity_id=lead.id,
                operation="create",
                status="failed",
                error_message=str(e)
            )
            return False

    # ==================== Full Sync ====================

    async def perform_full_sync(self, direction: str = "bidirectional") -> Dict[str, Any]:
        """Perform full sync based on direction."""
        results = {
            "started_at": datetime.utcnow().isoformat(),
            "direction": direction,
            "leads": {},
            "calls": {},
        }

        if direction in ["to_crm", "bidirectional"]:
            results["leads"]["to_salesforce"] = await self.batch_sync_leads_to_salesforce()
            results["calls"]["to_salesforce"] = await self.batch_sync_calls_to_salesforce()

        if direction in ["from_crm", "bidirectional"]:
            results["leads"]["from_salesforce"] = {
                "note": "Inbound sync requires explicit Lead IDs or full export"
            }

        connection = await self._get_connection()
        if connection:
            connection.last_sync_at = datetime.utcnow()
            connection.last_sync_status = "success"
            await self.db.commit()

        results["completed_at"] = datetime.utcnow().isoformat()
        return results


# Background task for scheduled sync
async def run_scheduled_sync(db: AsyncSession, organization_id: str):
    """Run scheduled sync for an organization."""
    service = SalesforceSyncService(db, organization_id)
    connection = await service._get_connection()

    if not connection or not connection.auto_sync:
        return

    if connection.last_sync_at:
        minutes_since_sync = (datetime.utcnow() - connection.last_sync_at).total_seconds() / 60
        if minutes_since_sync < connection.sync_frequency_minutes:
            return

    await service.perform_full_sync(direction="to_crm")
