import asyncio
import logging
from temporalio.client import Client
from temporalio.worker import Worker
from app.config import get_settings

# Legacy Celery compatibility mock (Cephly has moved to Temporal)
class MockCelery:
    def task(self, *args, **kwargs):
        def decorator(f):
            # Attach delay/apply_async mocks for runtime resilience
            if not hasattr(f, 'delay'): f.delay = lambda *a, **k: None
            if not hasattr(f, 'apply_async'): f.apply_async = lambda *a, **k: None
            return f
        return decorator

celery_app = MockCelery()

from app.workflows.campaign import CampaignWorkflow
from app.activities.campaign import (
    check_safety_pause, mark_campaign_failed, simulate_execution,
    check_requires_auth, initiate_ciba_auth, claim_proposal_execution,
    create_campaign_record, send_klaviyo_campaign, send_twilio_campaign,
    verify_and_update_status
)
from app.workflows.domain_workflows import FinancialAuditWorkflow, LegalReviewWorkflow
from app.activities.domain_activities import run_financial_audit_activity, run_legal_review_activity

from app.workflows.acquisition_workflow import AcquisitionWorkflow
from app.activities.acquisition_activities import (
    generate_nda,
    dispatch_docusign_api,
    trigger_financial_audit,
    trigger_legal_audit,
    human_review_checkpoint,
    sync_deal_state_to_postgres,
    run_retail_matchmaking
)
from app.activities.crm_activities import sync_deal_to_crm

logging.basicConfig(level=logging.INFO)
settings = get_settings()

async def main():
    # Connect to the Temporal Server (running in Docker)
    # If standard Temporal port is 7233
    client = await Client.connect("localhost:7233", namespace="default")
    print("Connected to Temporal Server")

    # Run the worker
    worker = Worker(
        client,
        task_queue="execution-agent-queue",
        workflows=[
            CampaignWorkflow,
            FinancialAuditWorkflow,
            LegalReviewWorkflow,
            AcquisitionWorkflow
        ],
        activities=[
            check_safety_pause,
            mark_campaign_failed,
            simulate_execution,
            check_requires_auth,
            initiate_ciba_auth,
            claim_proposal_execution,
            create_campaign_record,
            send_klaviyo_campaign,
            send_twilio_campaign,
            verify_and_update_status,
            run_financial_audit_activity,
            run_legal_review_activity,
            generate_nda,
            dispatch_docusign_api,
            trigger_financial_audit,
            trigger_legal_audit,
            human_review_checkpoint,
            sync_deal_state_to_postgres,
            sync_deal_to_crm,
            run_retail_matchmaking
        ],
    )
    print("Worker started. Waiting for tasks...")
    await worker.run()

if __name__ == "__main__":
    asyncio.run(main())
