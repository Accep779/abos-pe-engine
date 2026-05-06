"""
Compensation Activities for Saga Pattern.
Phase 6: Distributed Transaction Guarantees

Provides compensation activities for non-reversible side effects.
When an activity fails past its retry limit, the workflow executes
the compensation chain for all previously completed activities.

Compensation Activities:
- void_docusign_envelope: Compensate for generate_and_send_nda
- terminate_livekit_room: Compensate for trigger_seller_call
- reverse_fund_transfer: Compensate for process_fund_transfer
- rollback_deal_status: Compensate for sync_deal_state_to_postgres

Saga Pattern:
1. Execute activity A, B, C in sequence
2. If C fails, execute compensation for B, A (reverse order)
3. Mark saga as compensated
"""

import os
import logging
from datetime import datetime
from typing import Optional, Dict, Any

from temporalio import activity

logger = logging.getLogger(__name__)


# ============================================================================
# Compensation Activity Registry
# ============================================================================

# Maps activity names to their compensation activities
COMPENSATION_REGISTRY = {
    "generate_nda": "compensate_generate_nda",
    "dispatch_docusign_api": "compensate_dispatch_docusign",
    "trigger_seller_qualification_call": "compensate_seller_call",
    "trigger_financial_audit": "compensate_financial_audit",
    "trigger_legal_audit": "compensate_legal_audit",
    "sync_deal_state_to_postgres": "compensate_sync_deal_state",
    "run_retail_matchmaking": "compensate_matchmaking",
    "human_review_checkpoint": "compensate_human_review",
}


def get_compensation_activity(activity_name: str) -> Optional[str]:
    """
    Get the compensation activity name for a given activity.

    Args:
        activity_name: The original activity name

    Returns:
        Compensation activity name or None if no compensation needed
    """
    return COMPENSATION_REGISTRY.get(activity_name)


# ============================================================================
# Compensation Activity: DocuSign Envelope
# ============================================================================

@activity.defn
async def compensate_dispatch_docusign(payload: dict) -> dict:
    """
    Compensate for dispatch_docusign_api by voiding the DocuSign envelope.

    This activity:
    1. Retrieves the envelope_id from the original activity result
    2. Calls DocuSign API to void the envelope
    3. Records the compensation in the database

    Args:
        payload: Contains envelope_id, deal_id, tenant_id, workflow_id

    Returns:
        Dict with compensation status
    """
    envelope_id = payload.get("envelope_id")
    deal_id = payload.get("deal_id")
    tenant_id = payload.get("tenant_id")
    workflow_id = payload.get("workflow_id")

    activity.logger.info(
        f"[Compensation] Voiding DocuSign envelope {envelope_id} "
        f"for deal {deal_id} (tenant: {tenant_id}, workflow: {workflow_id})"
    )

    if not envelope_id:
        # No envelope was created, nothing to compensate
        activity.logger.info("[Compensation] No envelope_id found, skipping DocuSign void")
        return {
            "status": "skipped",
            "reason": "no_envelope_id",
            "deal_id": deal_id,
        }

    docusign_api_key = os.getenv("DOCUSIGN_API_KEY")
    account_id = os.getenv("DOCUSIGN_ACCOUNT_ID")
    base_path = os.getenv("DOCUSIGN_BASE_PATH", "https://demo.docusign.net/restapi")

    if not docusign_api_key:
        activity.logger.warning(
            "[Compensation] DocuSign API key not configured, "
            "cannot void envelope. Manual intervention required."
        )
        return {
            "status": "manual_intervention_required",
            "reason": "docusign_not_configured",
            "envelope_id": envelope_id,
            "deal_id": deal_id,
        }

    try:
        from docusign_esign import ApiClient, EnvelopesApi

        api_client = ApiClient()
        api_client.host = base_path
        api_client.set_default_header("Authorization", f"Bearer {docusign_api_key}")

        envelopes_api = EnvelopesApi(api_client)

        # Void the envelope with a reason
        envelopes_api.update(
            account_id=account_id,
            envelope_id=envelope_id,
            envelope={
                "status": "voided",
                "voidedReason": "Workflow compensation - deal cancelled or rolled back"
            }
        )

        activity.logger.info(
            f"[Compensation] Successfully voided DocuSign envelope {envelope_id}"
        )

        return {
            "status": "compensated",
            "envelope_id": envelope_id,
            "deal_id": deal_id,
            "compensated_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        activity.logger.error(
            f"[Compensation] Failed to void DocuSign envelope {envelope_id}: {e}"
        )
        # Compensation failure - requires manual intervention
        return {
            "status": "compensation_failed",
            "error": str(e),
            "envelope_id": envelope_id,
            "deal_id": deal_id,
            "manual_intervention_required": True,
        }


@activity.defn
async def compensate_generate_nda(payload: dict) -> dict:
    """
    Compensate for generate_nda by deleting the generated PDF file.

    This is a cleanup activity that removes the generated NDA file.

    Args:
        payload: Contains file_path, deal_id, tenant_id

    Returns:
        Dict with compensation status
    """
    file_path = payload.get("file_path")
    deal_id = payload.get("deal_id")

    activity.logger.info(
        f"[Compensation] Cleaning up NDA file for deal {deal_id}"
    )

    if not file_path:
        activity.logger.info("[Compensation] No file_path found, skipping cleanup")
        return {
            "status": "skipped",
            "reason": "no_file_path",
            "deal_id": deal_id,
        }

    try:
        if os.path.exists(file_path):
            os.remove(file_path)
            activity.logger.info(f"[Compensation] Deleted NDA file: {file_path}")
            return {
                "status": "compensated",
                "file_path": file_path,
                "deal_id": deal_id,
            }
        else:
            activity.logger.info(f"[Compensation] File already deleted: {file_path}")
            return {
                "status": "already_compensated",
                "file_path": file_path,
                "deal_id": deal_id,
            }
    except Exception as e:
        activity.logger.error(f"[Compensation] Failed to delete NDA file: {e}")
        return {
            "status": "compensation_failed",
            "error": str(e),
            "file_path": file_path,
            "deal_id": deal_id,
        }


# ============================================================================
# Compensation Activity: LiveKit Room
# ============================================================================

@activity.defn
async def compensate_seller_call(payload: dict) -> dict:
    """
    Compensate for trigger_seller_qualification_call by terminating LiveKit room.

    This activity:
    1. Checks if a LiveKit room was created
    2. Terminates the room if it exists
    3. Records the compensation

    Args:
        payload: Contains room_name, deal_id, tenant_id, workflow_id

    Returns:
        Dict with compensation status
    """
    room_name = payload.get("room_name")
    call_sid = payload.get("call_sid")
    deal_id = payload.get("deal_id")
    tenant_id = payload.get("tenant_id")

    activity.logger.info(
        f"[Compensation] Terminating LiveKit room for deal {deal_id} "
        f"(room: {room_name}, tenant: {tenant_id})"
    )

    # Check if a call was actually triggered
    status = payload.get("status")
    if status in ("skipped", "fallback"):
        activity.logger.info(
            f"[Compensation] Call was not triggered (status: {status}), skipping"
        )
        return {
            "status": "skipped",
            "reason": f"call_status_{status}",
            "deal_id": deal_id,
        }

    livekit_api_key = os.getenv("LIVEKIT_API_KEY")
    livekit_api_secret = os.getenv("LIVEKIT_API_SECRET")
    livekit_url = os.getenv("LIVEKIT_URL")

    if not all([livekit_api_key, livekit_api_secret, livekit_url]):
        activity.logger.warning(
            "[Compensation] LiveKit credentials not configured, "
            "cannot terminate room. Manual intervention may be required."
        )
        return {
            "status": "manual_intervention_required",
            "reason": "livekit_not_configured",
            "deal_id": deal_id,
        }

    try:
        from livekit.api import LiveKitAPI, DeleteRoomRequest

        async with LiveKitAPI(livekit_url, livekit_api_key, livekit_api_secret) as client:
            if room_name:
                await client.room.delete_room(DeleteRoomRequest(room=room_name))
                activity.logger.info(
                    f"[Compensation] Deleted LiveKit room: {room_name}"
                )

        return {
            "status": "compensated",
            "room_name": room_name,
            "call_sid": call_sid,
            "deal_id": deal_id,
            "compensated_at": datetime.utcnow().isoformat(),
        }

    except Exception as e:
        # Room may not exist, which is fine
        if "not found" in str(e).lower():
            activity.logger.info(
                f"[Compensation] LiveKit room not found (already terminated): {room_name}"
            )
            return {
                "status": "already_compensated",
                "room_name": room_name,
                "deal_id": deal_id,
            }

        activity.logger.error(
            f"[Compensation] Failed to terminate LiveKit room: {e}"
        )
        return {
            "status": "compensation_failed",
            "error": str(e),
            "room_name": room_name,
            "deal_id": deal_id,
            "manual_intervention_required": True,
        }


# ============================================================================
# Compensation Activity: Deal State
# ============================================================================

@activity.defn
async def compensate_sync_deal_state(payload: dict) -> dict:
    """
    Compensate for sync_deal_state_to_postgres by reverting deal status.

    This activity:
    1. Sets the deal status back to its previous value
    2. Records the compensation in the saga log

    Args:
        payload: Contains deal_id, previous_status, new_status, tenant_id

    Returns:
        Dict with compensation status
    """
    deal_id = payload.get("deal_id")
    previous_status = payload.get("previous_status")
    tenant_id = payload.get("tenant_id")

    activity.logger.info(
        f"[Compensation] Reverting deal {deal_id} status "
        f"from {payload.get('new_status')} to {previous_status}"
    )

    if not previous_status:
        activity.logger.info(
            "[Compensation] No previous_status recorded, skipping rollback"
        )
        return {
            "status": "skipped",
            "reason": "no_previous_status",
            "deal_id": deal_id,
        }

    from app.database import async_session_maker
    from sqlalchemy import update
    from app.models import Deal

    try:
        async with async_session_maker() as session:
            # Revert to previous status with tenant validation
            query = update(Deal).where(Deal.id == deal_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            result = await session.execute(
                query.values(status=previous_status)
            )
            await session.commit()

            if result.rowcount == 0:
                activity.logger.warning(
                    f"[Compensation] Deal {deal_id} not found for status rollback"
                )
                return {
                    "status": "not_found",
                    "deal_id": deal_id,
                }

            activity.logger.info(
                f"[Compensation] Reverted deal {deal_id} to status: {previous_status}"
            )

            return {
                "status": "compensated",
                "deal_id": deal_id,
                "reverted_to": previous_status,
                "compensated_at": datetime.utcnow().isoformat(),
            }

    except Exception as e:
        activity.logger.error(
            f"[Compensation] Failed to revert deal status: {e}"
        )
        return {
            "status": "compensation_failed",
            "error": str(e),
            "deal_id": deal_id,
            "manual_intervention_required": True,
        }


# ============================================================================
# Compensation Activity: Audit Results
# ============================================================================

@activity.defn
async def compensate_financial_audit(payload: dict) -> dict:
    """
    Compensate for trigger_financial_audit by clearing audit results.

    Args:
        payload: Contains deal_id, tenant_id

    Returns:
        Dict with compensation status
    """
    deal_id = payload.get("deal_id")
    tenant_id = payload.get("tenant_id")

    activity.logger.info(
        f"[Compensation] Clearing financial audit results for deal {deal_id}"
    )

    from app.database import async_session_maker
    from sqlalchemy import update
    from app.models import Deal

    try:
        async with async_session_maker() as session:
            query = update(Deal).where(Deal.id == deal_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            result = await session.execute(
                query.values(financial_audit=None)
            )
            await session.commit()

            activity.logger.info(
                f"[Compensation] Cleared financial audit for deal {deal_id}"
            )

            return {
                "status": "compensated",
                "deal_id": deal_id,
                "compensated_at": datetime.utcnow().isoformat(),
            }

    except Exception as e:
        activity.logger.error(
            f"[Compensation] Failed to clear financial audit: {e}"
        )
        return {
            "status": "compensation_failed",
            "error": str(e),
            "deal_id": deal_id,
        }


@activity.defn
async def compensate_legal_audit(payload: dict) -> dict:
    """
    Compensate for trigger_legal_audit by clearing audit results.

    Args:
        payload: Contains deal_id, tenant_id

    Returns:
        Dict with compensation status
    """
    deal_id = payload.get("deal_id")
    tenant_id = payload.get("tenant_id")

    activity.logger.info(
        f"[Compensation] Clearing legal audit results for deal {deal_id}"
    )

    from app.database import async_session_maker
    from sqlalchemy import update
    from app.models import Deal

    try:
        async with async_session_maker() as session:
            query = update(Deal).where(Deal.id == deal_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            result = await session.execute(
                query.values(legal_audit=None)
            )
            await session.commit()

            activity.logger.info(
                f"[Compensation] Cleared legal audit for deal {deal_id}"
            )

            return {
                "status": "compensated",
                "deal_id": deal_id,
                "compensated_at": datetime.utcnow().isoformat(),
            }

    except Exception as e:
        activity.logger.error(
            f"[Compensation] Failed to clear legal audit: {e}"
        )
        return {
            "status": "compensation_failed",
            "error": str(e),
            "deal_id": deal_id,
        }


# ============================================================================
# Compensation Activity: Matchmaking
# ============================================================================

@activity.defn
async def compensate_matchmaking(payload: dict) -> dict:
    """
    Compensate for run_retail_matchmaking.

    Since matchmaking analysis doesn't create persistent state,
    this is primarily a logging activity.

    Args:
        payload: Contains deal_id, tenant_id

    Returns:
        Dict with compensation status
    """
    deal_id = payload.get("deal_id")

    activity.logger.info(
        f"[Compensation] Matchmaking compensation for deal {deal_id} - no action needed"
    )

    # Matchmaking creates analysis but doesn't persist state
    # In a real system, you might want to clear cached analysis
    return {
        "status": "compensated",
        "deal_id": deal_id,
        "note": "Matchmaking analysis is stateless, no compensation needed",
    }


# ============================================================================
# Compensation Activity: Human Review
# ============================================================================

@activity.defn
async def compensate_human_review(payload: dict) -> dict:
    """
    Compensate for human_review_checkpoint.

    Removes the review flag from the deal.

    Args:
        payload: Contains deal_id, tenant_id

    Returns:
        Dict with compensation status
    """
    deal_id = payload.get("deal_id")
    tenant_id = payload.get("tenant_id")

    activity.logger.info(
        f"[Compensation] Removing human review flag for deal {deal_id}"
    )

    from app.database import async_session_maker
    from sqlalchemy import update, select
    from app.models import Deal

    try:
        async with async_session_maker() as session:
            # Get current status to see if we're in review
            query = select(Deal).where(Deal.id == deal_id)
            if tenant_id:
                query = query.where(Deal.tenant_id == tenant_id)

            result = await session.execute(query)
            deal = result.scalar_one_or_none()

            if not deal:
                return {
                    "status": "not_found",
                    "deal_id": deal_id,
                }

            # If deal is in Due Diligence (review pending), revert to previous status
            # In practice, we'd need to track the previous status
            # For now, we'll set it back to "LOI Sent" if in review
            if deal.status == "Due Diligence":
                query = update(Deal).where(Deal.id == deal_id)
                if tenant_id:
                    query = query.where(Deal.tenant_id == tenant_id)

                await session.execute(
                    query.values(status="LOI Sent")
                )
                await session.commit()

                activity.logger.info(
                    f"[Compensation] Reverted deal {deal_id} from Due Diligence to LOI Sent"
                )

                return {
                    "status": "compensated",
                    "deal_id": deal_id,
                    "previous_status": "LOI Sent",
                }

            return {
                "status": "no_action_needed",
                "deal_id": deal_id,
                "current_status": deal.status,
            }

    except Exception as e:
        activity.logger.error(
            f"[Compensation] Failed to compensate human review: {e}"
        )
        return {
            "status": "compensation_failed",
            "error": str(e),
            "deal_id": deal_id,
        }