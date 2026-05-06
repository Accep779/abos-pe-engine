from temporalio import activity
import os
import httpx

@activity.defn
async def sync_deal_to_crm(payload: dict) -> dict:
    """
    Syncs a Deal to an external CRM (like HubSpot or Salesforce).
    This is typically called when a deal fails the pipeline (e.g. Risk score too high)
    so the human team can follow up manually.

    Phase 2.3: Includes tenant_id for tenant-scoped CRM sync.
    """
    deal_id = payload.get("deal_id")
    deal_name = payload.get("deal_name", "Unknown")
    reason = payload.get("reason", "Unknown failure reason")
    tenant_id = payload.get("tenant_id")  # Phase 2.3: Tenant context

    activity.logger.info(f"Syncing failed deal {deal_name} ({deal_id}) to CRM. Reason: {reason} (tenant: {tenant_id})")

    # Generic webhook/CRM endpoint. Can be swapped with official HubSpot/Salesforce SDK later.
    crm_webhook_url = os.getenv("CRM_WEBHOOK_URL")

    if not crm_webhook_url:
        activity.logger.warning("CRM_WEBHOOK_URL not set. Skipping CRM sync.")
        return {"status": "skipped", "reason": "No CRM URL configured"}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(
                crm_webhook_url,
                json={
                    "event": "deal_failed",
                    "deal_id": deal_id,
                    "deal_name": deal_name,
                    "failure_reason": reason,
                    "tenant_id": tenant_id,  # Phase 2.3: Include tenant for multi-tenant CRM
                    "source": "abos_pe_engine",
                    "action_required": "manual_review"
                },
                timeout=10.0
            )
            response.raise_for_status()

            activity.logger.info(f"Successfully synced deal {deal_id} to CRM.")
            return {"status": "success", "crm_response_code": response.status_code, "tenant_id": tenant_id}

    except Exception as e:
        activity.logger.error(f"Failed to sync deal to CRM: {e}")
        # We return failed but do not raise, so the workflow can complete gracefully
        return {"status": "failed", "error": str(e)}
