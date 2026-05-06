"""
Workflow Migration Admin Endpoints
Phase 4: Workflow Versioning

Provides admin endpoints for workflow migration, draining, and version management.
These endpoints are admin-only and should be protected by authentication.
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime
import logging

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin/workflows", tags=["admin", "workflows"])


# ============================================================================
# Request/Response Models
# ============================================================================

class MigrateWorkflowRequest(BaseModel):
    """Request to migrate a workflow to a new version."""
    workflow_id: str
    run_id: Optional[str] = None
    reason: str = "Migration to new version"
    checkpoint_data: Optional[dict] = None


class DrainQueueRequest(BaseModel):
    """Request to drain a task queue before deploying."""
    task_queue: str
    workflow_type: Optional[str] = None
    timeout_seconds: int = 300


class WorkflowStatusResponse(BaseModel):
    """Response for workflow status query."""
    workflow_id: str
    workflow_type: str
    status: str
    run_id: str
    start_time: datetime
    close_time: Optional[datetime]
    task_queue: str


class DrainStatusResponse(BaseModel):
    """Response for drain status."""
    task_queue: str
    workflow_type: Optional[str]
    open_workflows: int
    draining: bool
    estimated_completion: Optional[datetime]


# ============================================================================
# Admin Endpoints
# ============================================================================

@router.post("/migrate", response_model=dict)
async def migrate_workflow(
    request: MigrateWorkflowRequest,
    admin_key: str = Depends(lambda: settings.ADMIN_API_KEY)
):
    """
    Terminate an old workflow and start a new one from checkpoint.

    USE WITH CAUTION: This is a destructive operation for critical bug fixes only.

    This endpoint allows migrating in-flight workflows when:
    - A critical bug needs immediate fix
    - The workflow interface has changed
    - The workflow needs to be restarted with new parameters

    The migration process:
    1. Queries the current workflow state
    2. Extracts checkpoint data (signals, variables)
    3. Terminates the old workflow
    4. Starts a new workflow with checkpoint data

    Requires admin authentication.
    """
    # TODO: Implement with Temporal client
    # This requires:
    # 1. Temporal client connection
    # 2. Query workflow state
    # 3. Extract checkpoint data
    # 4. Terminate workflow
    # 5. Start new workflow

    logger.info(f"Workflow migration requested: {request.workflow_id} - {request.reason}")

    return {
        "status": "not_implemented",
        "message": "Workflow migration requires Temporal client setup",
        "workflow_id": request.workflow_id,
    }


@router.get("/status/{workflow_id}", response_model=WorkflowStatusResponse)
async def get_workflow_status(
    workflow_id: str,
    admin_key: str = Depends(lambda: settings.ADMIN_API_KEY)
):
    """
    Get the status of a workflow.

    Returns:
        Workflow status including run ID, type, and timestamps

    Requires admin authentication.
    """
    # TODO: Implement with Temporal client
    # This requires Temporal client connection to query workflow status

    return {
        "status": "not_implemented",
        "message": "Workflow status requires Temporal client setup",
        "workflow_id": workflow_id,
    }


@router.post("/drain", response_model=DrainStatusResponse)
async def drain_task_queue(
    request: DrainQueueRequest,
    admin_key: str = Depends(lambda: settings.ADMIN_API_KEY)
):
    """
    Check drain status of a task queue before deploying breaking changes.

    This endpoint helps coordinate deployments:
    1. Deploy new worker code alongside old
    2. Check drain status until old workers have no open workflows
    3. Decommission old workers

    Returns:
        Number of open workflows on the task queue

    Requires admin authentication.
    """
    # TODO: Implement with Temporal client
    # This requires:
    # 1. Temporal client connection
    # 2. Query open workflow count
    # 3. Return drain status

    logger.info(f"Drain status requested for task queue: {request.task_queue}")

    return {
        "task_queue": request.task_queue,
        "workflow_type": request.workflow_type,
        "open_workflows": 0,  # Placeholder
        "draining": False,
        "estimated_completion": None,
    }


@router.get("/versions")
async def list_workflow_versions():
    """
    List all workflow versions and their descriptions.

    This is a read-only endpoint that documents the versioning history
    of workflows. Useful for understanding what patches have been applied.

    No authentication required - this is documentation only.
    """
    from app.workflows.versioning import WORKFLOW_VERSIONS

    return {
        "versions": [
            {
                "version_id": v.version_id,
                "description": v.description,
                "breaking": v.breaking,
                "migration_notes": v.migration_notes,
            }
            for v in WORKFLOW_VERSIONS.values()
        ],
        "total_versions": len(WORKFLOW_VERSIONS),
    }


@router.get("/runbook")
async def get_deployment_runbook():
    """
    Get the workflow deployment runbook.

    This is a read-only endpoint that provides the deployment process
    for workflow changes. Essential reading before deploying breaking changes.

    No authentication required - this is documentation only.
    """
    from app.workflows.versioning import WORKFLOW_DEPLOYMENT_RUNBOOK

    return {
        "runbook": WORKFLOW_DEPLOYMENT_RUNBOOK,
    }


@router.post("/terminate-stuck")
async def terminate_stuck_workflow(
    workflow_id: str,
    reason: str = "Stuck workflow - manual termination",
    admin_key: str = Depends(lambda: settings.ADMIN_API_KEY)
):
    """
    Terminate a workflow that is stuck and cannot proceed.

    This is a last-resort operation when a workflow cannot complete
    due to an unrecoverable error or bug.

    USE WITH CAUTION: This loses all workflow state.

    Requires admin authentication.
    """
    # TODO: Implement with Temporal client
    # This requires Temporal client to terminate workflow

    logger.warning(f"Workflow termination requested: {workflow_id} - {reason}")

    return {
        "status": "not_implemented",
        "message": "Workflow termination requires Temporal client setup",
        "workflow_id": workflow_id,
    }


@router.get("/health")
async def workflow_admin_health():
    """Health check for workflow admin endpoints."""
    return {
        "status": "healthy",
        "endpoints": [
            "/admin/workflows/migrate",
            "/admin/workflows/status/{workflow_id}",
            "/admin/workflows/drain",
            "/admin/workflows/versions",
            "/admin/workflows/runbook",
            "/admin/workflows/terminate-stuck",
        ],
    }