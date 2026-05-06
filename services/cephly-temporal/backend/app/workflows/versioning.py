"""
Workflow Versioning Utilities
Phase 4: Workflow Versioning

Provides utilities for safe in-place workflow versioning using Temporal's
`workflow.patched()` API. This allows deploying new workflow logic without
breaking in-flight workflows.

Key Concepts:
- workflow.patched() - Mark code that should only run for new workflows
- Activity versioning - New activity names for interface changes
- Draining strategy - Process for deploying breaking changes
"""

from temporalio import workflow
from typing import Any, Callable, TypeVar, Optional
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

T = TypeVar('T')


@dataclass
class WorkflowVersion:
    """
    Represents a workflow version change.

    Attributes:
        version_id: Unique identifier for this version change (e.g., "add-legal-pre-check-v2")
        description: Human-readable description of the change
        breaking: Whether this is a breaking change (requires activity worker coordination)
        migration_notes: Notes for migrating in-flight workflows
    """
    version_id: str
    description: str
    breaking: bool = False
    migration_notes: Optional[str] = None


# ============================================================================
# Version Constants
# ============================================================================

# Version history for AcquisitionWorkflow
# Add new versions here as workflow logic changes
WORKFLOW_VERSIONS = {
    "add-seller-qualification-v1": WorkflowVersion(
        version_id="add-seller-qualification-v1",
        description="Added seller qualification call before NDA flow",
        breaking=False,
        migration_notes="In-flight workflows will skip seller qualification and proceed directly to NDA"
    ),
    "add-tenant-isolation-v1": WorkflowVersion(
        version_id="add-tenant-isolation-v1",
        description="Added tenant_id to workflow input and all signals",
        breaking=False,
        migration_notes="In-flight workflows will have empty tenant_id (backward compatible)"
    ),
    "add-call-failed-signal-v1": WorkflowVersion(
        version_id="add-call-failed-signal-v1",
        description="Added call_failed signal for graceful call failure handling",
        breaking=False,
        migration_notes="In-flight workflows will handle missing signal gracefully"
    ),
}


# ============================================================================
# Patch Helpers
# ============================================================================

def is_patched(version_id: str) -> bool:
    """
    Check if this workflow instance has the given patch applied.

    Use this to conditionally execute new code paths:

    ```python
    if is_patched("add-seller-qualification-v1"):
        # New code - only runs for workflows started after this patch
        await execute_seller_qualification()
    else:
        # Old code - runs for in-flight workflows
        pass
    ```

    Args:
        version_id: The version identifier (must match a key in WORKFLOW_VERSIONS)

    Returns:
        True if the patch is applied (workflow started after this change)
    """
    return workflow.patched(version_id)


def patched_activity(
    activity_func: Callable[..., T],
    version_id: str,
    args: list,
    **kwargs
) -> T:
    """
    Execute an activity with version-aware interface.

    When an activity's interface changes (new parameters, different return type),
    use this helper to call the correct version based on workflow state.

    Args:
        activity_func: The activity function to call
        version_id: Version identifier
        args: Arguments to pass to the activity
        **kwargs: Additional keyword arguments for workflow.execute_activity

    Returns:
        Activity result
    """
    # For now, this just wraps the activity call
    # In a real implementation, this would handle version-specific activity names
    return workflow.execute_activity(activity_func, args=args, **kwargs)


# ============================================================================
# Workflow Draining
# ============================================================================

@dataclass
class DrainingStatus:
    """Status of a workflow draining operation."""
    workflow_type: str
    task_queue: str
    open_workflows: int
    old_worker_running: bool
    new_worker_running: bool


async def get_draining_status(workflow_type: str, task_queue: str) -> DrainingStatus:
    """
    Get the status of workflow draining for deployment.

    This should be called before deploying breaking changes to check
    if all in-flight workflows have completed.

    Args:
        workflow_type: The workflow type name
        task_queue: The task queue name

    Returns:
        DrainingStatus with counts and worker status
    """
    # This would query Temporal's API for open workflow count
    # Implementation requires Temporal client connection
    raise NotImplementedError("Requires Temporal client connection")


# ============================================================================
# Migration Utilities
# ============================================================================

async def terminate_and_restart_workflow(
    workflow_id: str,
    run_id: Optional[str] = None,
    reason: str = "Migration to new version"
) -> str:
    """
    Terminate an old workflow and start a new one from the last checkpoint.

    USE WITH CAUTION: This is a destructive operation for critical bug fixes only.

    Args:
        workflow_id: The workflow ID to terminate
        run_id: Optional specific run ID
        reason: Reason for termination (logged)

    Returns:
        The new workflow run ID

    Raises:
        WorkflowNotFoundError: If the workflow doesn't exist
        MigrationError: If the workflow cannot be migrated
    """
    # This would use Temporal client to:
    # 1. Query workflow state
    # 2. Extract last checkpoint
    # 3. Terminate old workflow
    # 4. Start new workflow with checkpoint data
    raise NotImplementedError("Requires Temporal client connection")


def extract_workflow_state(workflow_id: str) -> dict:
    """
    Extract the current state of a workflow for migration.

    This allows migrating workflow state between versions when
    the workflow interface has changed.

    Args:
        workflow_id: The workflow ID

    Returns:
        Dictionary of workflow state variables
    """
    # Would query workflow state from Temporal
    raise NotImplementedError("Requires Temporal client connection")


# ============================================================================
# Versioned Activity Names
# ============================================================================

def versioned_activity_name(base_name: str, version: int) -> str:
    """
    Generate a versioned activity name.

    When an activity's interface changes (new parameters, different return type),
    introduce it under a new name rather than modifying the existing one.

    Example:
        trigger_financial_audit → trigger_financial_audit_v2

    Args:
        base_name: Original activity name
        version: Version number (increment for each interface change)

    Returns:
        Versioned activity name
    """
    return f"{base_name}_v{version}"


# Activity version constants
# Increment these when the activity interface changes
FINANCIAL_AUDIT_VERSION = 1
LEGAL_AUDIT_VERSION = 1
NDA_GENERATION_VERSION = 1
DOCUSIGN_DISPATCH_VERSION = 1
SELLER_QUALIFICATION_VERSION = 1


# ============================================================================
# Workflow Runbook
# ============================================================================

WORKFLOW_DEPLOYMENT_RUNBOOK = """
# Workflow Deployment Runbook

## Safe Deployment Process (Non-Breaking Changes)

1. **Deploy new worker code** alongside old worker code
2. **New workflows start on new code** - old workflows continue on old code
3. **Monitor Temporal dashboard** for open workflow count on old task queue
4. **Decommission old workers only when count reaches zero**

## Breaking Changes Process (Activity Interface Changes)

1. **Create new activity** with `_v2` suffix (e.g., `trigger_financial_audit_v2`)
2. **Update workflow** to use `workflow.patched()` to call new activity for new workflows
3. **Keep old activity** deployed until all in-flight workflows complete
4. **Document migration** in WORKFLOW_VERSIONS above

## Critical Bug Fix Process

1. **Identify affected workflows** using Temporal dashboard
2. **Assess impact** - how many workflows are affected
3. **If critical:**
   - Use `terminate_and_restart_workflow()` to migrate affected workflows
   - Monitor for completion
4. **If non-critical:**
   - Let workflows complete on old code
   - Deploy fix for new workflows only

## Version Markers Required

Every change to workflow control flow requires a `workflow.patched()` guard:

```python
if workflow.patched("add-new-feature-v1"):
    # New code path
    await new_feature()
else:
    # Original code path (for in-flight workflows)
    pass
```

## Activity Versioning

When changing activity interface:

| Change Type | Action |
|-------------|--------|
| New optional parameter | Add parameter with default, no version bump |
| Remove parameter | Create `_v2` activity |
| Change return type | Create `_v2` activity |
| Change parameter type | Create `_v2` activity |

## Checklist Before Deploying

- [ ] All workflow changes have `workflow.patched()` markers
- [ ] New activities have version suffix if interface changed
- [ ] Version documented in WORKFLOW_VERSIONS
- [ ] Old workers remain running until drained
- [ ] Rollback plan documented
"""