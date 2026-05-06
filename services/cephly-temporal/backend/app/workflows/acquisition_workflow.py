from temporalio import workflow
from datetime import timedelta

with workflow.unsafe.imports_passed_through():
    from app.activities.acquisition_activities import (
        trigger_seller_qualification_call,
        generate_nda,
        dispatch_docusign_api,
        trigger_financial_audit,
        trigger_legal_audit,
        human_review_checkpoint,
        sync_deal_state_to_postgres,
        run_retail_matchmaking,
        emit_workflow_heartbeat
    )
    from app.activities.crm_activities import sync_deal_to_crm
    from app.services.autonomy_threshold import get_autonomy_threshold
    import asyncio


def build_workflow_id(tenant_id: str, deal_id: str) -> str:
    """
    Build a tenant-scoped workflow ID.
    Pattern: {tenant_id}::Acquire-{deal_id}
    Example: acme-fund::Acquire-deal-123

    This ensures Temporal workflow IDs are isolated per tenant,
    preventing cross-tenant signal contamination.
    """
    return f"{tenant_id}::Acquire-{deal_id}"


def parse_workflow_id(workflow_id: str) -> tuple[str, str]:
    """
    Parse a tenant-scoped workflow ID into (tenant_id, deal_id).
    Returns (tenant_id, deal_id) tuple.
    """
    parts = workflow_id.split("::")
    if len(parts) == 2:
        tenant_id = parts[0]
        deal_part = parts[1].replace("Acquire-", "")
        return tenant_id, deal_part
    # Legacy format fallback (no tenant prefix)
    deal_id = workflow_id.replace("Acquire-", "")
    return None, deal_id


class TenantMismatchError(Exception):
    """Raised when a signal's tenant_id doesn't match the workflow's tenant."""
    pass


@workflow.defn
class AcquisitionWorkflow:
    def __init__(self) -> None:
        # Phase 2.3: Tenant isolation - store tenant_id in workflow state
        self.tenant_id: str = ""
        self.deal_id: str = ""
        self.nda_signed = False
        self.human_approved = False
        self.funds_transferred = False
        # Phase 9: Seller qualification state
        self._seller_interested = False
        self._seller_responded = False
        # Phase 1: Call failure tracking
        self._call_failed = False
        self._call_failure_reason = None

    def _verify_tenant(self, payload: dict) -> None:
        """
        Verify that the signal payload's tenant_id matches this workflow's tenant.
        Raises TenantMismatchError if tenants don't match.
        """
        signal_tenant = payload.get("tenant_id")
        if signal_tenant and signal_tenant != self.tenant_id:
            workflow.logger.error(
                f"[Security] Tenant mismatch: signal tenant={signal_tenant}, "
                f"workflow tenant={self.tenant_id}. Signal rejected."
            )
            raise TenantMismatchError(
                f"Signal tenant '{signal_tenant}' does not match workflow tenant '{self.tenant_id}'"
            )

    @workflow.signal
    def submit_nda_signature(self, payload: dict = None) -> None:
        """Signal that NDA has been signed. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
        self.nda_signed = True

    @workflow.signal
    def submit_human_approval(self, payload: dict = None) -> None:
        """Signal that human approval has been granted. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
        self.human_approved = True

    @workflow.signal
    def confirm_fund_transfer(self, payload: dict = None) -> None:
        """Signal that funds have been transferred. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
        self.funds_transferred = True

    @workflow.signal
    def seller_qualified(self, payload: dict = None) -> None:
        """Fired by Callum when the owner shows exit interest. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
        self._seller_interested = True
        self._seller_responded = True

    @workflow.signal
    def seller_not_interested(self, payload: dict = None) -> None:
        """Fired by Callum when the owner declines further conversation. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
        self._seller_interested = False
        self._seller_responded = True

    @workflow.signal
    def call_failed(self, payload: dict = None) -> None:
        """Fired by Callum webhook when call ends before skill completion. Requires tenant verification."""
        if payload:
            self._verify_tenant(payload)
            reason = payload.get("reason")
        else:
            reason = None
        self._seller_responded = True
        self._seller_interested = False
        self._call_failed = True
        self._call_failure_reason = reason
        workflow.logger.warning(
            f"[Seller] Call failed: {reason}. Proceeding with NDA flow."
        )

    @workflow.run
    async def run(self, payload: dict) -> dict:
        """
        Main workflow entry point.

        Args:
            payload: Must contain:
                - tenant_id: UUID string of the tenant owning this deal
                - deal_id: ID of the target business/deal

        The workflow is scoped to the tenant, ensuring all signals and activities
        operate within the tenant's context for security isolation.
        """
        # Phase 2.3: Extract and store tenant_id for workflow lifetime
        self.tenant_id = payload.get("tenant_id", "")
        self.deal_id = payload.get("deal_id", payload.get("target_business_id", ""))

        if not self.tenant_id:
            workflow.logger.warning(
                f"[Security] Workflow started without tenant_id. "
                f"Deal {self.deal_id} may have cross-tenant signal exposure."
            )

        target_business_id = self.deal_id  # Alias for compatibility

        # ── Step 0: Seller Qualification Call (Callum) ─────────────────────────
        # Fetch deal details to pass to Callum (name + phone if available)
        deal_info = await workflow.execute_activity(
            sync_deal_state_to_postgres,
            args=[target_business_id, "Radar", self.tenant_id],  # Keep status, but fetch deal info
            start_to_close_timeout=timedelta(minutes=1)
        )

        call_result = await workflow.execute_activity(
            trigger_seller_qualification_call,
            args=[{
                "tenant_id": self.tenant_id,
                "deal_id": target_business_id,
                "deal_name": deal_info.get("deal_name", target_business_id),
                "seller_phone": deal_info.get("seller_phone"),  # May be None
            }],
            start_to_close_timeout=timedelta(minutes=2)
        )

        # If Callum triggered successfully, wait up to 3 days for seller response
        if call_result.get("status") == "triggered":
            try:
                await workflow.wait_condition(
                    lambda: self._seller_responded,
                    timeout=timedelta(days=3)
                )
            except asyncio.TimeoutError:
                # No response after 3 days — treat as not interested
                workflow.logger.warning(
                    f"[Seller] No response from owner of {target_business_id} after 3 days."
                )
                await workflow.execute_activity(
                    sync_deal_state_to_postgres,
                    args=[target_business_id, "Passed (No Seller Response)", self.tenant_id],
                    start_to_close_timeout=timedelta(minutes=1)
                )
                return {"status": "Passed", "reason": "Seller did not respond within 3 days"}

            if not self._seller_interested:
                await workflow.execute_activity(
                    sync_deal_state_to_postgres,
                    args=[target_business_id, "Passed (Seller Not Interested)", self.tenant_id],
                    start_to_close_timeout=timedelta(minutes=1)
                )
                return {"status": "Passed", "reason": "Seller not interested in exit"}
        else:
            # Callum skipped (no phone) or unreachable — workflow continues normally
            workflow.logger.info(
                f"[Seller] Call skipped for {target_business_id} ({call_result.get('reason', 'unknown')}). "
                f"Advancing to NDA."
            )

        # ── Step 1: Generate Legal NDA ──────────────────────────────────────────
        nda_result = await workflow.execute_activity(
            generate_nda,
            args=[target_business_id, self.tenant_id],
            start_to_close_timeout=timedelta(minutes=5)
        )

        # Step 2: Dispatch via DocuSign
        await workflow.execute_activity(
            dispatch_docusign_api,
            args=[{**nda_result, "tenant_id": self.tenant_id, "deal_id": target_business_id}],
            start_to_close_timeout=timedelta(minutes=5)
        )

        # Step 2.5: Sync state to DB
        await workflow.execute_activity(
            sync_deal_state_to_postgres,
            args=[target_business_id, "LOI Sent", self.tenant_id],
            start_to_close_timeout=timedelta(minutes=1)
        )

        # Step 3: Wait for Seller Signature (Infinite pause until webhook triggers Signal)
        try:
            await workflow.wait_condition(
                lambda: self.nda_signed,
                timeout=timedelta(days=14)
            )
        except asyncio.TimeoutError:
            await workflow.execute_activity(
                sync_deal_to_crm,
                args=[{"deal_id": target_business_id, "deal_name": target_business_id, "reason": "Seller failed to sign NDA within 14 days.", "tenant_id": self.tenant_id}],
                start_to_close_timeout=timedelta(minutes=1)
            )
            await workflow.execute_activity(
                sync_deal_state_to_postgres,
                args=[target_business_id, "Failed (NDA Timeout)", self.tenant_id],
                start_to_close_timeout=timedelta(minutes=1)
            )
            return {"status": "Failed", "reason": "Seller failed to sign NDA within 14 days."}

        # Step 3.5: NDA Signed -> Due Diligence
        await workflow.execute_activity(
            sync_deal_state_to_postgres,
            args=[target_business_id, "Due Diligence", self.tenant_id],
            start_to_close_timeout=timedelta(minutes=1)
        )

        # Step 4: Strict Mathematical Financial Audit
        audit_result = await workflow.execute_activity(
            trigger_financial_audit,
            args=[target_business_id, self.tenant_id],
            start_to_close_timeout=timedelta(minutes=15)
        )

        # If the LLM determines the deal is a write-off, fail early and sync to CRM
        if audit_result.get("recommendation") == "REJECT":
            await workflow.execute_activity(
                sync_deal_to_crm,
                args=[{"deal_id": target_business_id, "deal_name": target_business_id, "reason": "Failed LLM Financial Audit", "tenant_id": self.tenant_id}],
                start_to_close_timeout=timedelta(minutes=1)
            )
            await workflow.execute_activity(
                sync_deal_state_to_postgres,
                args=[target_business_id, "Failed (Financial Risk)", self.tenant_id],
                start_to_close_timeout=timedelta(minutes=1)
            )
            return {"status": "Failed", "reason": "Financial Audit Rejected", "risk_score": audit_result.get("risk_score")}
        
        await workflow.execute_activity(
            emit_workflow_heartbeat,
            args=[{
                "tenant_id": self.tenant_id,
                "prompt": f"Financial Audit Completed for deal {self.deal_id}. Score: {audit_result.get('risk_score')}",
                "metadata": {"deal_id": self.deal_id, "phase": "financial_audit", "result": audit_result}
            }],
            start_to_close_timeout=timedelta(minutes=1)
        )

        # Step 4.5: Automated Legal Audit (Cross-Examination Mode)
        legal_result = await workflow.execute_activity(
            trigger_legal_audit,
            args=[target_business_id, audit_result, self.tenant_id],
            start_to_close_timeout=timedelta(minutes=10)
        )

        if legal_result.get("recommendation") == "REJECT":
            await workflow.execute_activity(
                sync_deal_to_crm,
                args=[{"deal_id": target_business_id, "deal_name": target_business_id, "reason": "Failed LLM Legal Audit", "tenant_id": self.tenant_id}],
                start_to_close_timeout=timedelta(minutes=1)
            )
            await workflow.execute_activity(
                sync_deal_state_to_postgres,
                args=[target_business_id, "Failed (Legal Risk)", self.tenant_id],
                start_to_close_timeout=timedelta(minutes=1)
            )
            return {"status": "Failed", "reason": "Legal Audit Rejected", "risk_score": legal_result.get("risk_score")}

        await workflow.execute_activity(
            emit_workflow_heartbeat,
            args=[{
                "tenant_id": self.tenant_id,
                "prompt": f"Legal Audit Completed for deal {self.deal_id}. Score: {legal_result.get('risk_score')}",
                "metadata": {"deal_id": self.deal_id, "phase": "legal_audit", "result": legal_result}
            }],
            start_to_close_timeout=timedelta(minutes=1)
        )

        # Step 5: Flag for Human Review Checkpoint (Alert UI)
        # Determine if autonomous approval is safe — use adaptive threshold (Phase 9)
        threshold = await get_autonomy_threshold()
        low_risk = (
            audit_result.get("risk_score", 100) < threshold and
            legal_result.get("risk_score", 100) < threshold
        )

        # In a real system, we'd also check agent confidence scores here
        if low_risk:
            workflow.logger.info(f"⚡ [AUTONOMOUS APPROVAL] Target {target_business_id} passed dual-audit with high confidence.")
            self.human_approved = True
            # Log as a system thought so the user knows why it happened
            await workflow.execute_activity(
                sync_deal_state_to_postgres,
                args=[target_business_id, "Approved (Autonomous)", self.tenant_id],
                start_to_close_timeout=timedelta(minutes=1)
            )
        else:
            await workflow.execute_activity(
                human_review_checkpoint,
                args=[target_business_id, self.tenant_id],
                start_to_close_timeout=timedelta(minutes=5)
            )

        # Step 6: Wait for human to click [Approve] (or autonomous bypass)
        await workflow.wait_condition(
            lambda: self.human_approved
        )

        # Step 7: Wait for Fund Transfer confirmation (Signal from SMS/Gateway)
        try:
            await workflow.wait_condition(
                lambda: self.funds_transferred,
                timeout=timedelta(days=7)
            )
        except asyncio.TimeoutError:
            # We don't fail the whole acquisition, but we log it and return pending
            return {"status": "Pending Funds", "reason": "Authorized but fund transfer not confirmed within 7 days."}

        # Final Step: Sync Acquired
        await workflow.execute_activity(
            sync_deal_state_to_postgres,
            args=[target_business_id, "Acquired", self.tenant_id],
            start_to_close_timeout=timedelta(minutes=1)
        )

        # FINAL STEP 2: Trigger Retail Strategic Matchmaking for Growth
        # This is where we analyze the newly acquired entity for upsell/growth
        try:
            await workflow.execute_activity(
                run_retail_matchmaking,
                args=[target_business_id, self.tenant_id],
                start_to_close_timeout=timedelta(minutes=10)
            )
        except Exception as e:
            workflow.logger.error(f"Post-acquisition matchmaking failed: {e}")
            # We don't fail the acquisition if matchmaking fails

        return {
            "status": "Acquisition Completed",
            "tenant_id": self.tenant_id,
            "deal_id": self.deal_id,
            "final_valuation": audit_result.get("valuation"),
            "risk_score": audit_result.get("risk_score")
        }
