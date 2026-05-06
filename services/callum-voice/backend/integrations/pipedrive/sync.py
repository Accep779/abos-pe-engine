#!/usr/bin/env python3
"""
Pipedrive Bi-directional Sync Service
Handles sync of leads and calls between local DB and Pipedrive
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, update
import asyncio

from integrations.pipedrive.client import PipedriveClient
from integrations.pipedrive.oauth import token_encryption
from models.crm_sync import CRMSyncLog, CRMConnection
from models.lead import Lead
from models.call import Call


class PipedriveSyncService:
    """Service for bi-directional sync with Pipedrive."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id
        self._client: Optional[PipedriveClient] = None
        self._connection: Optional[CRMConnection] = None

    async def _get_connection(self) -> Optional[CRMConnection]:
        """Get active Pipedrive connection for organization."""
        if self._connection is None:
            result = await self.db.execute(
                select(CRMConnection).where(
                    and_(
                        CRMConnection.organization_id == self.organization_id,
                        CRMConnection.crm_type == "pipedrive",
                        CRMConnection.is_active == True
                    )
                )
            )
            self._connection = result.scalar_one_or_none()

        return self._connection

    async def _get_client(self) -> Optional[PipedriveClient]:
        """Get Pipedrive client instance."""
        if self._client is None:
            connection = await self._get_connection()
            if connection:
                self._client = PipedriveClient(crm_connection=connection)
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
            crm_type="pipedrive",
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

    async def sync_lead_to_pipedrive(self, lead: Lead) -> bool:
        """Sync a lead to Pipedrive (outbound)."""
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
                "custom_fields": lead.custom_fields,
            }

            org_id = None
            if lead.company:
                try:
                    org_id = await client.get_or_create_organization(lead.company)
                except Exception as e:
                    print(f"Warning: Could not create organization: {e}")

            if lead.pipedrive_id:
                # Update existing person
                person_id = int(lead.pipedrive_id)
                result = await client.update_person(person_id, lead_data)
                operation = "update"
            else:
                # Check if person already exists by email
                if lead.email:
                    existing = await client.get_person_by_email(lead.email)
                    if existing:
                        person_id = existing["id"]
                        result = await client.update_person(person_id, lead_data)
                        lead.pipedrive_id = str(person_id)
                        operation = "update"
                    else:
                        # Create new person
                        result = await client.create_person(lead_data)
                        lead.pipedrive_id = str(result["id"])
                        operation = "create"
                else:
                    # Create new person without checking
                    result = await client.create_person(lead_data)
                    lead.pipedrive_id = str(result["id"])
                    operation = "create"

            # Save sync log
            await self._log_sync(
                entity_type="lead",
                entity_id=lead.id,
                operation=operation,
                status="success",
                crm_entity_id=lead.pipedrive_id,
                request_data=lead_data,
                response_data=result
            )

            await self.db.commit()
            return True

        except Exception as e:
            await self._log_sync(
                entity_type="lead",
                entity_id=lead.id,
                operation="create" if not lead.pipedrive_id else "update",
                status="failed",
                error_message=str(e),
                request_data=lead_data if 'lead_data' in locals() else None
            )
            return False

    async def sync_lead_from_pipedrive(self, pipedrive_id: int) -> Optional[Lead]:
        """Sync a lead from Pipedrive to local DB (inbound)."""
        client = await self._get_client()
        if not client:
            return None

        try:
            person = await client.get_person_by_id(pipedrive_id)
            if not person:
                return None

            lead_data = client._map_person_to_lead(person)

            # Check if lead already exists
            result = await self.db.execute(
                select(Lead).where(
                    and_(
                        Lead.organization_id == self.organization_id,
                        Lead.pipedrive_id == str(pipedrive_id)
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
                        existing_by_email.pipedrive_id = str(pipedrive_id)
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
                crm_entity_id=str(pipedrive_id),
                response_data=person
            )

            return lead

        except Exception as e:
            await self._log_sync(
                entity_type="lead",
                entity_id="unknown",
                operation="create",
                status="failed",
                crm_entity_id=str(pipedrive_id),
                error_message=str(e)
            )
            return None

    async def batch_sync_leads_to_pipedrive(self, lead_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """Batch sync leads to Pipedrive."""
        client = await self._get_client()
        if not client:
            return {"error": "No Pipedrive connection"}

        query = select(Lead).where(
            and_(
                Lead.organization_id == self.organization_id,
                Lead.deleted_at.is_(None)
            )
        )

        if lead_ids:
            query = query.where(Lead.id.in_(lead_ids))
        else:
            query = query.where(Lead.pipedrive_id.is_(None))

        result = await self.db.execute(query)
        leads = result.scalars().all()

        results = {
            "total": len(leads),
            "success": 0,
            "failed": 0,
            "details": []
        }

        for lead in leads:
            success = await self.sync_lead_to_pipedrive(lead)
            if success:
                results["success"] += 1
            else:
                results["failed"] += 1

            results["details"].append({
                "lead_id": lead.id,
                "success": success,
                "pipedrive_id": lead.pipedrive_id
            })

        return results

    # ==================== Call Sync ====================

    async def sync_call_to_pipedrive(self, call: Call, lead: Lead) -> bool:
        """Sync a call to Pipedrive as an activity."""
        client = await self._get_client()
        if not client:
            return False

        if not lead.pipedrive_id:
            success = await self.sync_lead_to_pipedrive(lead)
            if not success:
                return False
            await self.db.refresh(lead)

        try:
            person_id = int(lead.pipedrive_id)

            call_data = {
                "lead_name": lead.name,
                "subject": f"Call with {lead.name}",
                "summary": call.summary or f"Call with {lead.name}",
                "duration": call.duration or 0,
                "outcome": call.outcome,
                "recording_url": call.recording_url,
                "status": call.status,
            }

            # Check if we should associate with a deal
            deal_id = None
            # In a real implementation, you might want to find the active deal
            # for this person and associate the call activity with it

            result = await client.create_call_activity(person_id, call_data, deal_id)

            # Log sync
            await self._log_sync(
                entity_type="call",
                entity_id=call.id,
                operation="create",
                status="success",
                crm_entity_id=str(result.get("id")),
                request_data=call_data,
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
                request_data=call_data if 'call_data' in locals() else None
            )
            return False

    async def batch_sync_calls_to_pipedrive(self, call_ids: Optional[List[str]] = None) -> Dict[str, Any]:
        """Batch sync calls to Pipedrive."""
        client = await self._get_client()
        if not client:
            return {"error": "No Pipedrive connection"}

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

            success = await self.sync_call_to_pipedrive(call, lead)
            if success:
                results["success"] += 1
            else:
                results["failed"] += 1

            results["details"].append({
                "call_id": call.id,
                "success": success
            })

        return results

    # ==================== Deal Creation ====================

    async def create_deal_for_qualified_lead(self, lead: Lead, deal_data: Dict[str, Any]) -> bool:
        """Create a deal in Pipedrive for a qualified lead."""
        client = await self._get_client()
        if not client:
            return False

        if not lead.pipedrive_id:
            success = await self.sync_lead_to_pipedrive(lead)
            if not success:
                return False
            await self.db.refresh(lead)

        try:
            person_id = int(lead.pipedrive_id)

            org_id = None
            if lead.company:
                try:
                    org_id = await client.get_or_create_organization(lead.company)
                except Exception as e:
                    print(f"Warning: Could not get/create organization: {e}")

            deal_info = {
                "deal_name": deal_data.get("deal_name", f"AI Lead - {lead.company or lead.name}"),
                "estimated_value": deal_data.get("estimated_value"),
                "expected_close_date": deal_data.get("expected_close_date"),
                "pipeline_id": deal_data.get("pipeline_id"),
                "stage_id": deal_data.get("stage_id"),
                "currency": deal_data.get("currency", "USD"),
            }

            result = await client.create_deal(person_id, deal_info, org_id)

            await self._log_sync(
                entity_type="deal",
                entity_id=lead.id,
                operation="create",
                status="success",
                crm_entity_id=str(result.get("id")),
                request_data=deal_info,
                response_data=result
            )

            return True

        except Exception as e:
            await self._log_sync(
                entity_type="deal",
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
            results["leads"]["to_pipedrive"] = await self.batch_sync_leads_to_pipedrive()
            results["calls"]["to_pipedrive"] = await self.batch_sync_calls_to_pipedrive()

        if direction in ["from_crm", "bidirectional"]:
            results["leads"]["from_pipedrive"] = {
                "note": "Inbound sync requires explicit person IDs or full export"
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
    service = PipedriveSyncService(db, organization_id)
    connection = await service._get_connection()

    if not connection or not connection.auto_sync:
        return

    if connection.last_sync_at:
        minutes_since_sync = (datetime.utcnow() - connection.last_sync_at).total_seconds() / 60
        if minutes_since_sync < connection.sync_frequency_minutes:
            return

    await service.perform_full_sync(direction="to_crm")
