#!/usr/bin/env python3
"""
CRM Integrations API Routes
OAuth flows, sync controls, and field mapping
"""
from datetime import datetime
from typing import Optional, List, Dict, Any
from fastapi import APIRouter, HTTPException, status, Depends, Request, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, and_, desc

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization
from models.crm_sync import CRMConnection, CRMSyncLog
from integrations.hubspot.oauth import HubSpotOAuth, token_encryption
from integrations.hubspot.sync import HubSpotSyncService
from integrations.hubspot.client import HubSpotClient

router = APIRouter()


# ==================== Request/Response Models ====================

class ConnectHubSpotRequest(BaseModel):
    """Initiate HubSpot OAuth flow."""
    redirect_uri: Optional[str] = None


class HubSpotCallbackRequest(BaseModel):
    """HubSpot OAuth callback."""
    code: str
    state: str


class FieldMapping(BaseModel):
    """Field mapping between local and CRM."""
    local_field: str
    crm_field: str


class SyncSettingsRequest(BaseModel):
    """Update sync settings."""
    sync_leads: Optional[bool] = None
    sync_calls: Optional[bool] = None
    sync_meetings: Optional[bool] = None
    auto_sync: Optional[bool] = None
    sync_frequency_minutes: Optional[int] = Field(None, ge=5, le=1440)
    field_mappings: Optional[List[FieldMapping]] = None


class SyncRequest(BaseModel):
    """Trigger manual sync."""
    direction: str = Field("bidirectional", pattern="^(to_crm|from_crm|bidirectional)$")
    entity_types: List[str] = Field(["leads", "calls"])


class CRMConnectionResponse(BaseModel):
    """CRM connection response."""
    id: str
    crm_type: str
    is_active: bool
    sync_leads: bool
    sync_calls: bool
    sync_meetings: bool
    auto_sync: bool
    sync_frequency_minutes: int
    field_mappings: Dict[str, Any]
    last_sync_at: Optional[str]
    last_sync_status: Optional[str]
    created_at: str


# ==================== OAuth Routes ====================

@router.get("/hubspot/connect")
async def connect_hubspot(
    request: Request,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Initiate HubSpot OAuth connection.
    Returns authorization URL for the user to visit.
    """
    try:
        oauth = HubSpotOAuth()

        # Generate state with organization ID
        state = oauth.generate_state()

        # Store state in Redis/cache with organization ID for validation
        # (Implementation depends on your cache setup)

        auth_url = oauth.get_authorization_url(state)

        return {
            "authorization_url": auth_url,
            "state": state,
            "instructions": "Visit the authorization URL and authorize the app. Then use the code with /callback endpoint."
        }

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/hubspot/callback", response_model=CRMConnectionResponse)
async def hubspot_callback(
    request: HubSpotCallbackRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Handle HubSpot OAuth callback.
    Exchange authorization code for tokens and store connection.
    """
    try:
        oauth = HubSpotOAuth()

        # Exchange code for tokens
        token_data = await oauth.exchange_code_for_tokens(request.code)

        # Validate token and get portal info
        token_info = await oauth.validate_token(token_data["access_token"])
        hub_id = token_info.get("hub_id")
        user = token_info.get("user", "")

        # Encrypt tokens for storage
        encrypted_access = token_encryption.encrypt(token_data["access_token"])
        encrypted_refresh = token_encryption.encrypt(token_data["refresh_token"])

        # Calculate expiry
        expires_at = await oauth.get_token_expiry(token_data["expires_in"])

        # Check for existing connection
        result = await db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.organization_id == organization.id,
                    CRMConnection.crm_type == "hubspot"
                )
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing connection
            existing.is_active = True
            existing.access_token = encrypted_access
            existing.refresh_token = encrypted_refresh
            existing.token_expires_at = expires_at
            connection = existing
        else:
            # Create new connection
            connection = CRMConnection(
                organization_id=organization.id,
                crm_type="hubspot",
                is_active=True,
                access_token=encrypted_access,
                refresh_token=encrypted_refresh,
                token_expires_at=expires_at,
                sync_leads=True,
                sync_calls=True,
                sync_meetings=True,
                auto_sync=True,
                sync_frequency_minutes=15,
                field_mappings={}
            )
            db.add(connection)

        await db.commit()
        await db.refresh(connection)

        return _connection_to_dict(connection)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to connect HubSpot: {str(e)}"
        )


@router.post("/hubspot/disconnect")
async def disconnect_hubspot(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Disconnect HubSpot integration.
    """
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No HubSpot connection found"
        )

    connection.is_active = False
    await db.commit()

    return {"status": "success", "message": "HubSpot disconnected"}


# ==================== Connection Management ====================

@router.get("/hubspot/status", response_model=CRMConnectionResponse)
async def get_hubspot_status(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get HubSpot connection status and settings.
    """
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No HubSpot connection found"
        )

    return _connection_to_dict(connection)


@router.patch("/hubspot/settings", response_model=CRMConnectionResponse)
async def update_hubspot_settings(
    request: SyncSettingsRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Update HubSpot sync settings and field mappings.
    """
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No HubSpot connection found"
        )

    # Update fields
    if request.sync_leads is not None:
        connection.sync_leads = request.sync_leads
    if request.sync_calls is not None:
        connection.sync_calls = request.sync_calls
    if request.sync_meetings is not None:
        connection.sync_meetings = request.sync_meetings
    if request.auto_sync is not None:
        connection.auto_sync = request.auto_sync
    if request.sync_frequency_minutes is not None:
        connection.sync_frequency_minutes = request.sync_frequency_minutes
    if request.field_mappings is not None:
        connection.field_mappings = {
            m.local_field: m.crm_field
            for m in request.field_mappings
        }

    await db.commit()
    await db.refresh(connection)

    return _connection_to_dict(connection)


# ==================== Sync Operations ====================

@router.post("/hubspot/sync")
async def trigger_hubspot_sync(
    request: SyncRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Trigger manual sync with HubSpot.
    """
    # Verify connection exists
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active HubSpot connection"
        )

    # Run sync in background
    service = HubSpotSyncService(db, organization.id)

    if "leads" in request.entity_types:
        lead_result = await service.batch_sync_leads_to_hubspot()
    else:
        lead_result = {"skipped": True}

    if "calls" in request.entity_types:
        call_result = await service.batch_sync_calls_to_hubspot()
    else:
        call_result = {"skipped": True}

    return {
        "status": "success",
        "direction": request.direction,
        "results": {
            "leads": lead_result,
            "calls": call_result
        }
    }


@router.get("/hubspot/sync-logs")
async def get_sync_logs(
    limit: int = 50,
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get recent sync logs for HubSpot.
    """
    query = select(CRMSyncLog).where(
        and_(
            CRMSyncLog.organization_id == organization.id,
            CRMSyncLog.crm_type == "hubspot"
        )
    )

    if entity_type:
        query = query.where(CRMSyncLog.entity_type == entity_type)
    if status:
        query = query.where(CRMSyncLog.status == status)

    query = query.order_by(desc(CRMSyncLog.created_at)).limit(limit)

    result = await db.execute(query)
    logs = result.scalars().all()

    return [log.to_dict() for log in logs]


# ==================== Field Mapping ====================

@router.get("/hubspot/fields")
async def get_hubspot_fields(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get available HubSpot contact properties for field mapping.
    """
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active HubSpot connection"
        )

    try:
        client = HubSpotClient(crm_connection=connection)
        fields = await client.get_contact_properties()
        await client.close()

        return {
            "hubspot_fields": fields,
            "local_fields": [
                {"name": "name", "type": "string"},
                {"name": "email", "type": "string"},
                {"name": "phone", "type": "string"},
                {"name": "company", "type": "string"},
                {"name": "title", "type": "string"},
                {"name": "status", "type": "string"},
                {"name": "score", "type": "number"},
                {"name": "timeline", "type": "string"},
                {"name": "budget", "type": "string"},
                {"name": "decision_maker", "type": "boolean"},
                {"name": "pain_points", "type": "array"},
                {"name": "competitors", "type": "array"},
            ]
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch HubSpot fields: {str(e)}"
        )


# ==================== Deal Operations ====================

@router.post("/hubspot/deals/{lead_id}")
async def create_hubspot_deal(
    lead_id: str,
    deal_data: Dict[str, Any],
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Create a deal in HubSpot for a qualified lead.
    """
    from models.lead import Lead

    # Verify connection
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "hubspot",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active HubSpot connection"
        )

    # Get lead
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Create deal
    service = HubSpotSyncService(db, organization.id)
    success = await service.create_deal_for_qualified_lead(lead, deal_data)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create deal in HubSpot"
        )

    return {"status": "success", "message": "Deal created in HubSpot"}


# ==================== Pipedrive OAuth Routes ====================

@router.get("/pipedrive/connect")
async def connect_pipedrive(
    request: Request,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Initiate Pipedrive OAuth connection.
    Returns authorization URL for the user to visit.
    """
    try:
        from integrations.pipedrive.oauth import PipedriveOAuth

        oauth = PipedriveOAuth()
        state = oauth.generate_state()

        auth_url = oauth.get_authorization_url(state)

        return {
            "authorization_url": auth_url,
            "state": state,
            "instructions": "Visit the authorization URL and authorize the app. Then use the code with /callback endpoint."
        }

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/pipedrive/callback", response_model=CRMConnectionResponse)
async def pipedrive_callback(
    request: HubSpotCallbackRequest,  # Same structure: code + state
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Handle Pipedrive OAuth callback.
    Exchange authorization code for tokens and store connection.
    """
    try:
        from integrations.pipedrive.oauth import PipedriveOAuth
        from integrations.pipedrive.client import PipedriveClient

        oauth = PipedriveOAuth()

        # Exchange code for tokens
        token_data = await oauth.exchange_code_for_tokens(request.code)

        # Get company domain for API calls
        access_token = token_data["access_token"]
        company_domain = await oauth.get_company_domain(access_token)

        # Encrypt tokens for storage
        encrypted_access = token_encryption.encrypt(token_data["access_token"])
        encrypted_refresh = token_encryption.encrypt(token_data["refresh_token"])

        # Calculate expiry
        expires_at = await oauth.get_token_expiry(token_data["expires_in"])

        # Check for existing connection
        result = await db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.organization_id == organization.id,
                    CRMConnection.crm_type == "pipedrive"
                )
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing connection
            existing.is_active = True
            existing.access_token = encrypted_access
            existing.refresh_token = encrypted_refresh
            existing.token_expires_at = expires_at
            existing.field_mappings = existing.field_mappings or {}
            existing.field_mappings["company_domain"] = company_domain
            connection = existing
        else:
            # Create new connection
            connection = CRMConnection(
                organization_id=organization.id,
                crm_type="pipedrive",
                is_active=True,
                access_token=encrypted_access,
                refresh_token=encrypted_refresh,
                token_expires_at=expires_at,
                sync_leads=True,
                sync_calls=True,
                sync_meetings=True,
                auto_sync=True,
                sync_frequency_minutes=15,
                field_mappings={"company_domain": company_domain}
            )
            db.add(connection)

        await db.commit()
        await db.refresh(connection)

        return _connection_to_dict(connection)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to connect Pipedrive: {str(e)}"
        )


@router.post("/pipedrive/disconnect")
async def disconnect_pipedrive(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Disconnect Pipedrive integration."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Pipedrive connection found"
        )

    connection.is_active = False
    await db.commit()

    return {"status": "success", "message": "Pipedrive disconnected"}


@router.get("/pipedrive/status", response_model=CRMConnectionResponse)
async def get_pipedrive_status(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get Pipedrive connection status and settings."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Pipedrive connection found"
        )

    return _connection_to_dict(connection)


@router.patch("/pipedrive/settings", response_model=CRMConnectionResponse)
async def update_pipedrive_settings(
    request: SyncSettingsRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update Pipedrive sync settings and field mappings."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Pipedrive connection found"
        )

    # Update fields
    if request.sync_leads is not None:
        connection.sync_leads = request.sync_leads
    if request.sync_calls is not None:
        connection.sync_calls = request.sync_calls
    if request.sync_meetings is not None:
        connection.sync_meetings = request.sync_meetings
    if request.auto_sync is not None:
        connection.auto_sync = request.auto_sync
    if request.sync_frequency_minutes is not None:
        connection.sync_frequency_minutes = request.sync_frequency_minutes
    if request.field_mappings is not None:
        current_mappings = connection.field_mappings or {}
        current_mappings.update({
            m.local_field: m.crm_field
            for m in request.field_mappings
        })
        connection.field_mappings = current_mappings

    await db.commit()
    await db.refresh(connection)

    return _connection_to_dict(connection)


@router.post("/pipedrive/sync")
async def trigger_pipedrive_sync(
    request: SyncRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Trigger manual sync with Pipedrive."""
    from integrations.pipedrive.sync import PipedriveSyncService

    # Verify connection exists
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Pipedrive connection"
        )

    # Run sync
    service = PipedriveSyncService(db, organization.id)

    if "leads" in request.entity_types:
        lead_result = await service.batch_sync_leads_to_pipedrive()
    else:
        lead_result = {"skipped": True}

    if "calls" in request.entity_types:
        call_result = await service.batch_sync_calls_to_pipedrive()
    else:
        call_result = {"skipped": True}

    return {
        "status": "success",
        "direction": request.direction,
        "results": {
            "leads": lead_result,
            "calls": call_result
        }
    }


@router.get("/pipedrive/sync-logs")
async def get_pipedrive_sync_logs(
    limit: int = 50,
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get recent sync logs for Pipedrive."""
    query = select(CRMSyncLog).where(
        and_(
            CRMSyncLog.organization_id == organization.id,
            CRMSyncLog.crm_type == "pipedrive"
        )
    )

    if entity_type:
        query = query.where(CRMSyncLog.entity_type == entity_type)
    if status:
        query = query.where(CRMSyncLog.status == status)

    query = query.order_by(desc(CRMSyncLog.created_at)).limit(limit)

    result = await db.execute(query)
    logs = result.scalars().all()

    return [log.to_dict() for log in logs]


@router.get("/pipedrive/fields")
async def get_pipedrive_fields(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get available Pipedrive person fields for field mapping."""
    from integrations.pipedrive.client import PipedriveClient

    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Pipedrive connection"
        )

    try:
        client = PipedriveClient(crm_connection=connection)
        fields = await client.get_person_fields()
        await client.close()

        return {
            "pipedrive_fields": fields,
            "local_fields": [
                {"name": "name", "type": "string"},
                {"name": "email", "type": "string"},
                {"name": "phone", "type": "string"},
                {"name": "company", "type": "string"},
                {"name": "title", "type": "string"},
                {"name": "status", "type": "string"},
                {"name": "score", "type": "number"},
                {"name": "timeline", "type": "string"},
                {"name": "budget", "type": "string"},
                {"name": "decision_maker", "type": "boolean"},
                {"name": "pain_points", "type": "array"},
                {"name": "competitors", "type": "array"},
            ]
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch Pipedrive fields: {str(e)}"
        )


@router.post("/pipedrive/deals/{lead_id}")
async def create_pipedrive_deal(
    lead_id: str,
    deal_data: Dict[str, Any],
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Create a deal in Pipedrive for a qualified lead."""
    from integrations.pipedrive.sync import PipedriveSyncService
    from models.lead import Lead

    # Verify connection
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Pipedrive connection"
        )

    # Get lead
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Create deal
    service = PipedriveSyncService(db, organization.id)
    success = await service.create_deal_for_qualified_lead(lead, deal_data)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create deal in Pipedrive"
        )

    return {"status": "success", "message": "Deal created in Pipedrive"}


@router.get("/pipedrive/pipelines")
async def get_pipedrive_pipelines(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get available Pipedrive pipeline stages."""
    from integrations.pipedrive.client import PipedriveClient

    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "pipedrive",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Pipedrive connection"
        )

    try:
        client = PipedriveClient(crm_connection=connection)
        stages = await client.get_pipeline_stages()
        await client.close()

        return {"stages": stages}

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch pipelines: {str(e)}"
        )


# ==================== Salesforce OAuth Routes ====================

@router.get("/salesforce/connect")
async def connect_salesforce(
    request: Request,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Initiate Salesforce OAuth connection.
    Returns authorization URL for the user to visit.
    """
    try:
        from integrations.salesforce.oauth import SalesforceOAuth

        oauth = SalesforceOAuth()
        state = oauth.generate_state()

        auth_url = oauth.get_authorization_url(state)

        return {
            "authorization_url": auth_url,
            "state": state,
            "instructions": "Visit the authorization URL and authorize the app. Then use the code with /callback endpoint."
        }

    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )


@router.post("/salesforce/callback", response_model=CRMConnectionResponse)
async def salesforce_callback(
    request: HubSpotCallbackRequest,  # Same structure: code + state
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Handle Salesforce OAuth callback.
    Exchange authorization code for tokens and store connection.
    """
    try:
        from integrations.salesforce.oauth import SalesforceOAuth
        from integrations.salesforce.client import SalesforceClient

        oauth = SalesforceOAuth()

        # Exchange code for tokens
        token_data = await oauth.exchange_code_for_tokens(request.code)

        # Extract instance URL
        instance_url = token_data.get("instance_url", "")

        # Encrypt tokens for storage
        encrypted_access = token_encryption.encrypt(token_data["access_token"])
        encrypted_refresh = token_encryption.encrypt(token_data["refresh_token"])

        # Calculate expiry (Salesforce tokens are typically short-lived)
        expires_in = token_data.get("expires_in", 7200)  # Default 2 hours
        expires_at = await oauth.get_token_expiry(expires_in)

        # Check for existing connection
        result = await db.execute(
            select(CRMConnection).where(
                and_(
                    CRMConnection.organization_id == organization.id,
                    CRMConnection.crm_type == "salesforce"
                )
            )
        )
        existing = result.scalar_one_or_none()

        if existing:
            # Update existing connection
            existing.is_active = True
            existing.access_token = encrypted_access
            existing.refresh_token = encrypted_refresh
            existing.token_expires_at = expires_at
            existing.field_mappings = existing.field_mappings or {}
            existing.field_mappings["instance_url"] = instance_url
            connection = existing
        else:
            # Create new connection
            connection = CRMConnection(
                organization_id=organization.id,
                crm_type="salesforce",
                is_active=True,
                access_token=encrypted_access,
                refresh_token=encrypted_refresh,
                token_expires_at=expires_at,
                sync_leads=True,
                sync_calls=True,
                sync_meetings=True,
                auto_sync=True,
                sync_frequency_minutes=15,
                field_mappings={"instance_url": instance_url}
            )
            db.add(connection)

        await db.commit()
        await db.refresh(connection)

        return _connection_to_dict(connection)

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to connect Salesforce: {str(e)}"
        )


@router.post("/salesforce/disconnect")
async def disconnect_salesforce(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Disconnect Salesforce integration."""
    from integrations.salesforce.oauth import SalesforceOAuth

    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Salesforce connection found"
        )

    # Revoke tokens in Salesforce if possible
    try:
        oauth = SalesforceOAuth()
        if connection.refresh_token:
            decrypted_refresh = token_encryption.decrypt(connection.refresh_token)
            await oauth.revoke_token(decrypted_refresh)
    except Exception:
        pass  # Continue even if revoke fails

    connection.is_active = False
    await db.commit()

    return {"status": "success", "message": "Salesforce disconnected"}


@router.get("/salesforce/status", response_model=CRMConnectionResponse)
async def get_salesforce_status(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get Salesforce connection status and settings."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Salesforce connection found"
        )

    return _connection_to_dict(connection)


@router.patch("/salesforce/settings", response_model=CRMConnectionResponse)
async def update_salesforce_settings(
    request: SyncSettingsRequest,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update Salesforce sync settings and field mappings."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce"
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Salesforce connection found"
        )

    # Update fields
    if request.sync_leads is not None:
        connection.sync_leads = request.sync_leads
    if request.sync_calls is not None:
        connection.sync_calls = request.sync_calls
    if request.sync_meetings is not None:
        connection.sync_meetings = request.sync_meetings
    if request.auto_sync is not None:
        connection.auto_sync = request.auto_sync
    if request.sync_frequency_minutes is not None:
        connection.sync_frequency_minutes = request.sync_frequency_minutes
    if request.field_mappings is not None:
        current_mappings = connection.field_mappings or {}
        current_mappings.update({
            m.local_field: m.crm_field
            for m in request.field_mappings
        })
        connection.field_mappings = current_mappings

    await db.commit()
    await db.refresh(connection)

    return _connection_to_dict(connection)


@router.post("/salesforce/sync")
async def trigger_salesforce_sync(
    request: SyncRequest,
    background_tasks: BackgroundTasks,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Trigger manual sync with Salesforce."""
    from integrations.salesforce.sync import SalesforceSyncService

    # Verify connection exists
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Salesforce connection"
        )

    # Run sync
    service = SalesforceSyncService(db, organization.id)

    if "leads" in request.entity_types:
        lead_result = await service.batch_sync_leads_to_salesforce()
    else:
        lead_result = {"skipped": True}

    if "calls" in request.entity_types:
        call_result = await service.batch_sync_calls_to_salesforce()
    else:
        call_result = {"skipped": True}

    return {
        "status": "success",
        "direction": request.direction,
        "results": {
            "leads": lead_result,
            "calls": call_result
        }
    }


@router.get("/salesforce/sync-logs")
async def get_salesforce_sync_logs(
    limit: int = 50,
    entity_type: Optional[str] = None,
    status: Optional[str] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get recent sync logs for Salesforce."""
    query = select(CRMSyncLog).where(
        and_(
            CRMSyncLog.organization_id == organization.id,
            CRMSyncLog.crm_type == "salesforce"
        )
    )

    if entity_type:
        query = query.where(CRMSyncLog.entity_type == entity_type)
    if status:
        query = query.where(CRMSyncLog.status == status)

    query = query.order_by(desc(CRMSyncLog.created_at)).limit(limit)

    result = await db.execute(query)
    logs = result.scalars().all()

    return [log.to_dict() for log in logs]


@router.get("/salesforce/fields")
async def get_salesforce_fields(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get available Salesforce Lead fields for field mapping."""
    from integrations.salesforce.client import SalesforceClient

    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Salesforce connection"
        )

    try:
        client = SalesforceClient(crm_connection=connection)
        fields = await client.get_lead_fields()
        await client.close()

        return {
            "salesforce_fields": fields,
            "local_fields": [
                {"name": "name", "type": "string"},
                {"name": "email", "type": "string"},
                {"name": "phone", "type": "string"},
                {"name": "company", "type": "string"},
                {"name": "title", "type": "string"},
                {"name": "status", "type": "string"},
                {"name": "score", "type": "number"},
                {"name": "timeline", "type": "string"},
                {"name": "budget", "type": "string"},
                {"name": "decision_maker", "type": "boolean"},
                {"name": "pain_points", "type": "array"},
                {"name": "competitors", "type": "array"},
            ]
        }

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch Salesforce fields: {str(e)}"
        )


@router.get("/salesforce/stages")
async def get_salesforce_stages(
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get available Salesforce Opportunity stages."""
    from integrations.salesforce.client import SalesforceClient

    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Salesforce connection"
        )

    try:
        client = SalesforceClient(crm_connection=connection)
        stages = await client.get_opportunity_stages()
        await client.close()

        return {"stages": stages}

    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to fetch opportunity stages: {str(e)}"
        )


@router.post("/salesforce/opportunities/{lead_id}")
async def create_salesforce_opportunity(
    lead_id: str,
    opp_data: Dict[str, Any],
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Create an Opportunity in Salesforce for a qualified lead."""
    from integrations.salesforce.sync import SalesforceSyncService
    from models.lead import Lead

    # Verify connection
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == "salesforce",
                CRMConnection.is_active == True
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active Salesforce connection"
        )

    # Get lead
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Create opportunity
    service = SalesforceSyncService(db, organization.id)
    success = await service.create_opportunity_for_qualified_lead(lead, opp_data)

    if not success:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create Opportunity in Salesforce"
        )

    return {"status": "success", "message": "Opportunity created in Salesforce"}


# ==================== Sync Dashboard & Management ====================

@router.get("/dashboard/summary")
async def get_sync_dashboard_summary(
    crm_type: Optional[str] = None,
    days: int = 7,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """
    Get comprehensive sync dashboard summary.
    Includes sync statistics, recent errors, and connection health.
    """
    from integrations.sync_scheduler import BatchSyncManager
    from integrations.retry_handler import SyncRetryManager

    manager = BatchSyncManager(db)
    retry_manager = SyncRetryManager(db)

    # Get sync summary
    summary = await manager.get_sync_summary(organization.id, crm_type, days)

    # Get retry stats
    retry_stats = await retry_manager.get_retry_stats(organization.id, crm_type, days)

    # Get connection health
    connections_result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.is_active == True
            )
        )
    )
    connections = connections_result.scalars().all()

    connection_health = []
    for conn in connections:
        # Check token expiry
        is_token_valid = not conn.is_token_expired() if conn.token_expires_at else False

        # Get last sync status
        last_sync_age = None
        if conn.last_sync_at:
            last_sync_age = (datetime.utcnow() - conn.last_sync_at).total_seconds() / 60  # minutes

        connection_health.append({
            "crm_type": conn.crm_type,
            "is_active": conn.is_active,
            "is_token_valid": is_token_valid,
            "token_expires_at": conn.token_expires_at.isoformat() if conn.token_expires_at else None,
            "last_sync_at": conn.last_sync_at.isoformat() if conn.last_sync_at else None,
            "last_sync_age_minutes": round(last_sync_age, 2) if last_sync_age else None,
            "last_sync_status": conn.last_sync_status,
            "sync_frequency_minutes": conn.sync_frequency_minutes,
            "auto_sync": conn.auto_sync,
            "health_status": "healthy" if is_token_valid and conn.last_sync_status != "failed" else "warning"
        })

    return {
        "period_days": days,
        "summary": summary,
        "retry_stats": retry_stats,
        "connection_health": connection_health,
        "timestamp": datetime.utcnow().isoformat()
    }


@router.get("/dashboard/pending-syncs")
async def get_pending_syncs(
    crm_type: str,
    entity_type: str = "lead",
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get entities that are pending sync (updated since last sync)."""
    from integrations.sync_scheduler import BatchSyncManager

    manager = BatchSyncManager(db)
    pending = await manager.get_entities_pending_sync(
        organization.id, crm_type, entity_type
    )

    return {
        "crm_type": crm_type,
        "entity_type": entity_type,
        "pending_count": len(pending),
        "pending_entities": pending
    }


@router.post("/dashboard/trigger-all")
async def trigger_all_syncs(
    direction: str = "to_crm",
    entity_types: List[str] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Trigger sync for all connected CRMs."""
    from integrations.sync_scheduler import SyncScheduler

    entity_types = entity_types or ["leads", "calls"]
    scheduler = SyncScheduler(db)

    # Get all active connections
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.is_active == True
            )
        )
    )
    connections = result.scalars().all()

    results = {}
    for conn in connections:
        result = await scheduler.schedule_immediate_sync(
            organization.id, conn.crm_type, direction, entity_types
        )
        results[conn.crm_type] = result

    return {
        "status": "success",
        "direction": direction,
        "results": results
    }


# ==================== Conflict Resolution ====================

@router.get("/conflicts/pending")
async def get_pending_conflicts(
    crm_type: Optional[str] = None,
    limit: int = 50,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get conflicts pending manual review."""
    from integrations.conflict_resolver import ConflictResolver

    resolver = ConflictResolver(db)
    conflicts = await resolver.get_pending_conflicts(organization.id, crm_type, limit)

    return {
        "total": len(conflicts),
        "conflicts": conflicts
    }


@router.post("/conflicts/{conflict_id}/resolve")
async def resolve_conflict(
    conflict_id: str,
    resolution: str,  # "local", "crm", or "merge"
    merged_values: Optional[Dict[str, Any]] = None,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Resolve a conflict manually."""
    from integrations.conflict_resolver import ConflictResolver

    resolver = ConflictResolver(db)
    result = await resolver.resolve_manual_conflict(conflict_id, resolution, merged_values)

    if "error" in result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["error"]
        )

    return result


@router.post("/conflicts/detect")
async def detect_conflict(
    lead_id: str,
    crm_type: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Detect conflicts between local and CRM data for a specific lead."""
    from integrations.conflict_resolver import ConflictDetector
    from integrations.hubspot.client import HubSpotClient
    from integrations.pipedrive.client import PipedriveClient
    from integrations.salesforce.client import SalesforceClient
    from models.lead import Lead

    # Get the lead
    result = await db.execute(
        select(Lead).where(
            and_(
                Lead.id == lead_id,
                Lead.organization_id == organization.id
            )
        )
    )
    lead = result.scalar_one_or_none()

    if not lead:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lead not found"
        )

    # Get CRM connection
    conn_result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == crm_type,
                CRMConnection.is_active == True
            )
        )
    )
    connection = conn_result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"No active {crm_type} connection"
        )

    # Get CRM data
    crm_id = getattr(lead, f"{crm_type}_id")
    if not crm_id:
        return {"error": f"Lead not synced to {crm_type} yet"}

    crm_data = None
    crm_last_modified = None

    if crm_type == "hubspot":
        client = HubSpotClient(crm_connection=connection)
        contact = await client.get_contact_by_id(crm_id)
        if contact:
            crm_data = client._map_contact_to_lead(contact)
            crm_last_modified = datetime.utcnow()  # HubSpot doesn't return modified time easily
        await client.close()
    elif crm_type == "pipedrive":
        client = PipedriveClient(crm_connection=connection)
        person = await client.get_person_by_id(int(crm_id))
        if person:
            crm_data = client._map_person_to_lead(person)
            crm_last_modified = datetime.utcnow()
        await client.close()
    elif crm_type == "salesforce":
        client = SalesforceClient(crm_connection=connection)
        lead_record = await client.get_lead_by_id(crm_id)
        if lead_record:
            crm_data = client._map_salesforce_lead_to_lead(lead_record)
            crm_last_modified = datetime.utcnow()
        await client.close()

    if not crm_data:
        return {"error": f"Could not fetch data from {crm_type}"}

    # Local data
    local_data = {
        "id": lead.id,
        "name": lead.name,
        "email": lead.email,
        "phone": lead.phone,
        "company": lead.company,
        "title": lead.title,
        "status": lead.status,
        "updated_at": lead.updated_at.isoformat() if lead.updated_at else None
    }

    # Detect conflicts
    detector = ConflictDetector(db)
    conflict = await detector.detect_conflict(
        organization.id, crm_type, "lead", lead_id,
        local_data, crm_data, crm_last_modified
    )

    if conflict:
        return {
            "conflict_detected": True,
            "conflict": conflict
        }

    return {"conflict_detected": False, "message": "No conflicts detected"}


# ==================== Field Mapping ====================

@router.post("/field-mappings/validate")
async def validate_field_mappings(
    crm_type: str,
    field_mappings: Dict[str, str],
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Validate field mappings for a CRM."""
    from integrations.conflict_resolver import FieldMappingValidator

    validator = FieldMappingValidator(db)
    result = await validator.validate_mapping(
        organization.id, crm_type, field_mappings
    )

    return result


@router.get("/field-mappings/suggested/{crm_type}")
async def get_suggested_field_mappings(
    crm_type: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get suggested default field mappings for a CRM."""
    from integrations.conflict_resolver import FieldMappingValidator

    validator = FieldMappingValidator(db)
    suggestions = validator._suggest_mappings(crm_type)

    return {
        "crm_type": crm_type,
        "suggested_mappings": suggestions
    }


@router.post("/field-mappings/{crm_type}")
async def update_field_mappings(
    crm_type: str,
    field_mappings: Dict[str, str],
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Update field mappings for a CRM connection."""
    result = await db.execute(
        select(CRMConnection).where(
            and_(
                CRMConnection.organization_id == organization.id,
                CRMConnection.crm_type == crm_type
            )
        )
    )
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No {crm_type} connection found"
        )

    # Validate mappings first
    from integrations.conflict_resolver import FieldMappingValidator
    validator = FieldMappingValidator(db)
    validation = await validator.validate_mapping(
        organization.id, crm_type, field_mappings
    )

    if not validation["valid"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "error": "Invalid field mappings",
                "validation": validation
            }
        )

    # Update mappings
    connection.field_mappings = field_mappings
    await db.commit()
    await db.refresh(connection)

    return {
        "status": "success",
        "crm_type": crm_type,
        "field_mappings": connection.field_mappings,
        "validation": validation
    }


# ==================== Retry Management ====================

@router.get("/retry/stats")
async def get_retry_statistics(
    crm_type: Optional[str] = None,
    days: int = 7,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get retry statistics for sync operations."""
    from integrations.retry_handler import SyncRetryManager

    retry_manager = SyncRetryManager(db)
    stats = await retry_manager.get_retry_stats(organization.id, crm_type, days)

    return stats


@router.get("/retry/dead-letters")
async def get_dead_letters(
    crm_type: Optional[str] = None,
    limit: int = 50,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Get permanently failed syncs (dead letters)."""
    from integrations.retry_handler import DeadLetterQueue

    dlq = DeadLetterQueue(db)
    dead_letters = await dlq.get_dead_letters(organization.id, crm_type, limit)

    return {
        "total": len(dead_letters),
        "dead_letters": dead_letters
    }


@router.post("/retry/{sync_log_id}")
async def retry_sync(
    sync_log_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Manually retry a failed sync."""
    from integrations.retry_handler import SyncRetryManager, RetryHandler

    retry_handler = RetryHandler()
    retry_manager = SyncRetryManager(db, retry_handler)

    result = await retry_manager.queue_for_retry(sync_log_id)

    if "error" in result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["error"]
        )

    return result


@router.post("/retry/dead-letters/{sync_log_id}/reprocess")
async def reprocess_dead_letter(
    sync_log_id: str,
    organization: Organization = Depends(require_tenant),
    db: AsyncSession = Depends(get_db)
):
    """Reprocess a dead letter with fresh retry count."""
    from integrations.retry_handler import DeadLetterQueue, SyncRetryManager, RetryHandler

    dlq = DeadLetterQueue(db)
    retry_handler = RetryHandler()
    retry_manager = SyncRetryManager(db, retry_handler)

    result = await dlq.reprocess_dead_letter(sync_log_id, retry_manager)

    if "error" in result:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result["error"]
        )

    return result


# ==================== Helpers ====================

def _connection_to_dict(connection: CRMConnection) -> Dict[str, Any]:
    """Convert connection to response dict."""
    return {
        "id": connection.id,
        "crm_type": connection.crm_type,
        "is_active": connection.is_active,
        "sync_leads": connection.sync_leads,
        "sync_calls": connection.sync_calls,
        "sync_meetings": connection.sync_meetings,
        "auto_sync": connection.auto_sync,
        "sync_frequency_minutes": connection.sync_frequency_minutes,
        "field_mappings": connection.field_mappings or {},
        "last_sync_at": connection.last_sync_at.isoformat() if connection.last_sync_at else None,
        "last_sync_status": connection.last_sync_status,
        "created_at": connection.created_at.isoformat() if connection.created_at else None,
    }
