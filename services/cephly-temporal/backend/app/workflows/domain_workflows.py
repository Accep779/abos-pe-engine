from temporalio import workflow
from datetime import timedelta
from typing import Dict, Any

with workflow.unsafe.imports_passed_through():
    from app.activities.domain_activities import (
        run_financial_audit_activity,
        run_legal_review_activity
    )

@workflow.defn
class FinancialAuditWorkflow:
    @workflow.run
    async def run(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Independent workflow for the Financial Auditor Worker.
        Can be spawned in parallel by an Orchestrator.
        """
        result = await workflow.execute_activity(
            run_financial_audit_activity,
            context,
            start_to_close_timeout=timedelta(minutes=15)
        )
        return result

@workflow.defn
class LegalReviewWorkflow:
    @workflow.run
    async def run(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """
        Independent workflow for the Legal Counsel Worker.
        Can be spawned in parallel by an Orchestrator.
        """
        result = await workflow.execute_activity(
            run_legal_review_activity,
            context,
            start_to_close_timeout=timedelta(minutes=15)
        )
        return result
