from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from pydantic import BaseModel
from typing import Optional

from app.database import get_db
from app.models import Deal
from app.orchestration import get_temporal_client
from app.auth_middleware import get_master_gateway

# Canonical schemas from shared package
from shared_python_models.models.deal import DealIntakePayload as DealIntakeRaw
from shared_python_models.models.workflow import WorkflowSignal as TemporalSignalRequest

# Import tenant-scoped workflow ID builder
from app.workflows.acquisition_workflow import build_workflow_id, parse_workflow_id

router = APIRouter()

# Service-local schema: carries approval telemetry not in the shared contract
class DealApprovalRequest(BaseModel):
    deal_id: str
    tenant_id: Optional[str] = None  # Phase 2.3: Tenant isolation
    telemetry: Optional[dict] = {}


# ============================================================================
# Deal CRUD Endpoints
# ============================================================================

@router.get("/")
async def list_deals(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
    gateway: dict = Depends(get_master_gateway)
):
    """Returns deals with pagination for the React dashboard Kanban board."""
    # Phase 2.3: Filter by tenant_id from gateway if available
    tenant_id = gateway.get("tenant_id")

    query = select(Deal).order_by(Deal.created_at.desc()).limit(limit).offset(offset)

    # Apply tenant filter for multi-tenancy isolation
    if tenant_id:
        query = query.where(Deal.tenant_id == tenant_id)

    result = await db.execute(query)
    deals = result.scalars().all()
    return [
        {
            "id": d.id,
            "name": d.name,
            "status": d.status,
            "valuation": d.valuation,
            "seller_motivation": d.seller_motivation,
            "seller_phone": d.seller_phone,
            "location": d.location,
            "source_url": d.source_url,
            "financial_audit": d.financial_audit,
            "legal_audit": d.legal_audit,
            "tenant_id": str(d.tenant_id) if d.tenant_id else None,
            "created_at": d.created_at.isoformat() if d.created_at else None,
            "updated_at": d.updated_at.isoformat() if d.updated_at else None,
        }
        for d in deals
    ]


@router.get("/{deal_id}")
async def get_deal(deal_id: str, db: AsyncSession = Depends(get_db)):
    """Returns a single deal by ID."""
    result = await db.execute(select(Deal).where(Deal.id == deal_id))
    deal = result.scalar_one_or_none()
    if not deal:
        raise HTTPException(status_code=404, detail="Deal not found")
    return {
        "id": deal.id,
        "name": deal.name,
        "status": deal.status,
        "valuation": deal.valuation,
        "seller_motivation": deal.seller_motivation,
        "seller_phone": deal.seller_phone,
        "location": deal.location,
        "source_url": deal.source_url,
        "financial_audit": deal.financial_audit,
        "legal_audit": deal.legal_audit,
        "created_at": deal.created_at.isoformat() if deal.created_at else None,
        "updated_at": deal.updated_at.isoformat() if deal.updated_at else None,
    }


@router.post("/intake", status_code=202)
async def intake_deal(
    payload: DealIntakeRaw,
    db: AsyncSession = Depends(get_db),
    gateway: dict = Depends(get_master_gateway)
):
    """
    Receives scraped leads from the Vate Radar execution.
    Writes them to the Postgres DB and immediately boots the Temporal Acquisition sequence.

    Phase 2.3: Includes tenant_id for workflow isolation.
    """
    # Get tenant_id from gateway auth context
    tenant_id = gateway.get("tenant_id") or gateway.get("sub")  # Fallback to sub if tenant_id not set

    new_deal = Deal(
        name=payload.name,
        valuation=payload.valuation,
        seller_motivation=payload.seller_motivation,
        seller_phone=payload.seller_phone,
        location=payload.location,
        source_url=payload.source_url,
        status="Radar",
        tenant_id=tenant_id  # Phase 2.3: Assign tenant
    )
    db.add(new_deal)
    await db.commit()
    await db.refresh(new_deal)

    # Boot the 60-day Temporal PE workflow with tenant-scoped workflow ID
    try:
        client = await get_temporal_client()
        # Phase 2.3: Use tenant-scoped workflow ID pattern: {tenant_id}::Acquire-{deal_id}
        workflow_id = build_workflow_id(tenant_id, str(new_deal.id))

        await client.start_workflow(
            "AcquisitionWorkflow",
            {"tenant_id": tenant_id, "deal_id": str(new_deal.id)},  # Phase 2.3: Pass tenant_id in payload
            id=workflow_id,
            task_queue="default"
        )
    except Exception as e:
        print(f"Workflow Trigger Error: {e}")
        # Even if temporal fails, we keep the lead in 'Radar'

    return {"status": "Accepted", "deal_id": str(new_deal.id), "tenant_id": tenant_id}

# ============================================================================
# Specialized Domain Workflow Triggers (Worker-Orchestrator Pattern)
# ============================================================================

@router.post("/trigger-financial")
async def trigger_financial_audit(
    payload: dict = {},
    gateway: dict = Depends(get_master_gateway)
):
    """
    Triggers the standalone Financial Audit Domain Workflow.
    Called by the VoltAgent Orchestrator.
    """
    deal_id = payload.get("target_id", "temp")
    try:
        client = await get_temporal_client()
        workflow_id = f"FinancialAudit-{deal_id}"
        
        context = {"target_id": deal_id, **payload}
        run = await client.execute_workflow(
            "FinancialAuditWorkflow",
            context,
            id=workflow_id,
            task_queue="execution-agent-queue"
        )
        return {"status": "success", "workflow_id": workflow_id, "result": run}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to trigger financial audit: {str(e)}")

@router.post("/trigger-legal")
async def trigger_legal_review(
    payload: dict = {},
    gateway: dict = Depends(get_master_gateway)
):
    """
    Triggers the standalone Legal Review Domain Workflow.
    Called by the VoltAgent Orchestrator.
    """
    deal_id = payload.get("target_id", "temp")
    try:
        client = await get_temporal_client()
        workflow_id = f"LegalReview-{deal_id}"
        
        context = {"target_id": deal_id, **payload}
        run = await client.execute_workflow(
            "LegalReviewWorkflow",
            context,
            id=workflow_id,
            task_queue="execution-agent-queue"
        )
        return {"status": "success", "workflow_id": workflow_id, "result": run}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to trigger legal review: {str(e)}")


# ============================================================================
# Human-In-The-Loop Approval
# ============================================================================

@router.post("/approve")
async def approve_deal(
    request: DealApprovalRequest,
    db: AsyncSession = Depends(get_db),
    gateway: dict = Depends(get_master_gateway)
):
    """
    Sends a human_approval signal to the running Temporal workflow for this deal.
    Logs telemetry about human scrutiny to close the feedback loop.

    Phase 2.3: Includes tenant_id for signal verification.
    """
    deal_id = request.deal_id
    tenant_id = request.tenant_id or gateway.get("tenant_id")

    # Find the deal to get tenant_id if not provided
    if not tenant_id:
        result = await db.execute(select(Deal).where(Deal.id == deal_id))
        deal = result.scalar_one_or_none()
        if deal:
            tenant_id = str(deal.tenant_id)

    # Phase 2.3: Use tenant-scoped workflow ID
    workflow_id = build_workflow_id(tenant_id, deal_id)

    try:
        # 1. Log Telemetry as a 'Human Thought' to bridge the feedback loop
        from app.models import AgentThought
        telemetry_thought = AgentThought(
            merchant_id="system", # Global system feedback
            agent_type="human",
            thought_type="approval_telemetry",
            summary=f"Human approved deal {deal_id}. Scrutiny: {request.telemetry.get('scrutiny_level', 'unknown')}",
            detailed_reasoning=request.telemetry,
            confidence_score=1.0,
            tenant_id=tenant_id  # Phase 2.3: Include tenant_id
        )
        db.add(telemetry_thought)
        await db.commit()

        # 2. Signal Temporal with tenant verification
        client = await get_temporal_client()
        handle = client.get_workflow_handle(workflow_id)
        # Phase 2.3: Include tenant_id in signal payload for verification
        await handle.signal("submit_human_approval", {"tenant_id": tenant_id})

        return {"status": "approved", "deal_id": deal_id, "workflow_id": workflow_id, "tenant_id": tenant_id, "telemetry_logged": True}
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to process approval: {str(e)}"
        )


# ============================================================================
# Generic Temporal Signal Endpoint
# ============================================================================

@router.post("/temporal/signal")
async def send_temporal_signal(
    request: TemporalSignalRequest,
    gateway: dict = Depends(get_master_gateway)
):
    """
    Generic Temporal signal endpoint used by OpenClaw Gateway and SMS webhooks.
    Forwards any named signal to a running workflow.

    Phase 2.3: Includes tenant_id for signal verification.
    """
    tenant_id = request.tenant_id if hasattr(request, 'tenant_id') else gateway.get("tenant_id")

    try:
        client = await get_temporal_client()
        handle = client.get_workflow_handle(request.workflow_id)
        # Phase 2.3: Include tenant_id in signal payload
        signal_payload = {"tenant_id": tenant_id} if tenant_id else {}
        await handle.signal(request.signal_name, signal_payload)

        return {
            "status": "signal_sent",
            "workflow_id": request.workflow_id,
            "signal_name": request.signal_name,
            "tenant_id": tenant_id
        }
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to send signal: {str(e)}"
        )


# ============================================================================
# Seller Result Callback (Callum Voice → Cephly)
# ============================================================================

class SellerResultPayload(BaseModel):
    outcome: str  # "qualified" or "not_interested"
    score: Optional[int] = None
    owner_name: Optional[str] = None
    signals: Optional[list] = []
    completed_at: Optional[str] = None
    tenant_id: Optional[str] = None  # Phase 2.3: Tenant isolation


@router.post("/{deal_id}/seller-result", status_code=200)
async def receive_seller_result(
    deal_id: str,
    payload: SellerResultPayload,
    db: AsyncSession = Depends(get_db)
):
    """
    Webhook called by Callum after completing a seller qualification call.
    Fires the appropriate Temporal signal to advance or close the deal workflow.

    Phase 2.3: Includes tenant_id for signal verification.
    """
    # Find the deal to get tenant_id and verify ownership
    result = await db.execute(select(Deal).where(Deal.id == deal_id))
    deal = result.scalar_one_or_none()
    if not deal:
        raise HTTPException(status_code=404, detail=f"Deal {deal_id} not found")

    # Phase 2.3: Get tenant_id from deal if not provided in payload
    tenant_id = payload.tenant_id or str(deal.tenant_id)

    # Phase 2.3: Use tenant-scoped workflow ID
    workflow_id = build_workflow_id(tenant_id, deal_id)
    signal_name = "seller_qualified" if payload.outcome == "qualified" else "seller_not_interested"

    try:
        client = await get_temporal_client()
        handle = client.get_workflow_handle(workflow_id)
        # Phase 2.3: Include tenant_id in signal payload for verification
        await handle.signal(signal_name, {"tenant_id": tenant_id})
    except Exception as e:
        # Log but don't hard-fail
        import logging
        logging.getLogger(__name__).warning(
            f"[SellerResult] Could not signal workflow {workflow_id}: {e}"
        )

    # Store qualification outcome on the deal record
    deal.seller_motivation = payload.outcome  # Reuse existing field for now
    await db.commit()

    return {
        "status": "received",
        "deal_id": deal_id,
        "outcome": payload.outcome,
        "signal_sent": signal_name,
        "tenant_id": tenant_id
    }
