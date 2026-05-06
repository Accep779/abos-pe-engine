"""
Webhooks Router for the aBOS PE Engine.
Primary focus: DocuSign Connect for NDA signatures.
"""

from fastapi import APIRouter, Request, HTTPException
from app.orchestration import get_temporal_client
from app.workflows.acquisition_workflow import build_workflow_id
import json

router = APIRouter()

# ============================================================================
# DOCUSIGN WEBHOOKS (PE ENGINE)
# ============================================================================

@router.post("/docusign")
async def docusign_connect_webhook(request: Request):
    """
    Listens for DocuSign Connect (Webhook) events.
    When a document is marked as 'completed' (signed by all parties),
    we extract the Deal ID and send a `submit_nda_signature` signal
    to the corresponding Temporal workflow to unblock the pipeline.

    Phase 2.3: Includes tenant_id for signal verification.
    """
    try:
        # DocuSign payload
        payload = await request.json()

        event_type = payload.get("event")
        data = payload.get("data", {})
        envelope = data.get("envelopeSummary", {})

        # We only care when the envelope is fully completed
        if event_type != "envelope-completed":
            return {"status": "ignored", "reason": f"Event {event_type} not actionable"}

        # 1. Extract the Custom Fields we injected during creation (deal ID and tenant ID)
        deal_id = None
        tenant_id = None
        custom_fields = envelope.get("customFields", {}).get("textCustomFields", [])
        for field in custom_fields:
            if field.get("name") == "target_business_id":
                deal_id = field.get("value")
            elif field.get("name") == "tenant_id":
                tenant_id = field.get("value")

        if not deal_id:
            print("DocuSign webhook received but no target_business_id custom field found.")
            return {"status": "ignored", "reason": "No Target Business ID"}

        # Phase 2.3: Use tenant-scoped workflow ID
        # If tenant_id wasn't in the envelope, fall back to finding it from deal ID
        if not tenant_id:
            # Try to find tenant_id from the deal in the database
            from app.database import async_session_maker
            from sqlalchemy import select
            from app.models import Deal
            async with async_session_maker() as session:
                result = await session.execute(select(Deal).where(Deal.id == deal_id))
                deal = result.scalar_one_or_none()
                if deal and deal.tenant_id:
                    tenant_id = str(deal.tenant_id)

        workflow_id = build_workflow_id(tenant_id, deal_id)

        print(f"DocuSign signature completed for Deal {deal_id} (tenant: {tenant_id}). Sending Temporal Signal.")

        # 2. Wake up the Temporal Workflow
        try:
            client = await get_temporal_client()
            handle = client.get_workflow_handle(workflow_id)
            # Phase 2.3: Include tenant_id in signal payload for verification
            await handle.signal("submit_nda_signature", {"tenant_id": tenant_id})

            print(f"Successfully signaled workflow {workflow_id}")
            return {"status": "success", "signaled_workflow": workflow_id, "tenant_id": tenant_id}

        except Exception as e:
            print(f"Failed to signal Temporal workflow: {e}")
            raise HTTPException(status_code=500, detail="Failed to route Temporal signal")

    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")
    except Exception as e:
        print(f"DocuSign webhook logic error: {e}")
        raise HTTPException(status_code=500, detail="Internal Server Error")
