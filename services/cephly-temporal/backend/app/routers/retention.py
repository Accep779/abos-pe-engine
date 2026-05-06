"""
Retention Policy API Endpoints
Phase 5: Thought Storage and Retention

Provides API endpoints for managing retention policies and triggering archival.
"""

from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
import logging

from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.retention import RetentionService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/retention", tags=["Retention"])


# ============================================================================
# Request/Response Models
# ============================================================================

class RetentionPolicyRequest(BaseModel):
    """Request to update retention policy."""
    hot_storage_days: Optional[int] = Field(None, ge=7, le=365, description="Days to keep in hot storage")
    archive_enabled: Optional[bool] = Field(None, description="Whether to archive old thoughts")
    archive_to_s3: Optional[bool] = Field(None, description="Whether to export to S3")
    s3_bucket: Optional[str] = Field(None, max_length=255, description="S3 bucket for archives")
    s3_prefix: Optional[str] = Field(None, max_length=255, description="S3 key prefix")
    delete_after_archive: Optional[bool] = Field(None, description="Whether to delete after archiving")


class RetentionPolicyResponse(BaseModel):
    """Response with retention policy details."""
    tenant_id: str
    hot_storage_days: int
    archive_enabled: bool
    archive_to_s3: bool
    s3_bucket: Optional[str]
    s3_prefix: str
    delete_after_archive: bool


class ArchiveRequest(BaseModel):
    """Request to archive thoughts."""
    before_date: datetime = Field(..., description="Archive thoughts before this date")
    export_to_s3: bool = Field(True, description="Whether to export to S3")


class ArchiveResponse(BaseModel):
    """Response for archive operation."""
    archived: int
    archive_path: Optional[str]
    deleted: bool
    message: Optional[str] = None


class ArchiveStatusResponse(BaseModel):
    """Response for archive status."""
    partition_name: str
    start_date: Optional[str]
    end_date: Optional[str]
    archive_path: Optional[str]
    row_count: int
    archived_at: Optional[str]
    restored_at: Optional[str]


class StorageStatsResponse(BaseModel):
    """Response for storage statistics."""
    total_thoughts: int
    by_month: List[dict]
    by_agent: List[dict]
    estimated_size_mb: float


class PartitionResponse(BaseModel):
    """Response for partition creation."""
    partition_name: str
    message: str


# ============================================================================
# Dependency
# ============================================================================

def get_tenant_id(tenant_id: str) -> str:
    """Validate and return tenant ID."""
    if not tenant_id:
        raise HTTPException(status_code=400, detail="tenant_id is required")
    return tenant_id


# ============================================================================
# Endpoints
# ============================================================================

@router.get("/policy/{tenant_id}", response_model=RetentionPolicyResponse)
async def get_retention_policy(
    tenant_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Get the retention policy for a tenant.

    Returns the current retention configuration including:
    - Hot storage duration
    - Archive settings
    - S3 configuration
    """
    service = RetentionService(db)
    policy = await service.get_retention_policy(tenant_id)

    return RetentionPolicyResponse(
        tenant_id=policy.tenant_id,
        hot_storage_days=policy.hot_storage_days,
        archive_enabled=policy.archive_enabled,
        archive_to_s3=policy.archive_to_s3,
        s3_bucket=policy.s3_bucket,
        s3_prefix=policy.s3_prefix,
        delete_after_archive=policy.delete_after_archive,
    )


@router.put("/policy/{tenant_id}", response_model=RetentionPolicyResponse)
async def update_retention_policy(
    tenant_id: str,
    request: RetentionPolicyRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Update retention policy for a tenant.

    Allows configuring:
    - How long to keep thoughts in hot storage (PostgreSQL)
    - Whether to archive old thoughts to S3
    - S3 bucket and prefix for archives
    - Whether to delete after archiving
    """
    service = RetentionService(db)
    policy = await service.update_retention_policy(
        tenant_id=tenant_id,
        hot_storage_days=request.hot_storage_days,
        archive_enabled=request.archive_enabled,
        archive_to_s3=request.archive_to_s3,
        s3_bucket=request.s3_bucket,
        s3_prefix=request.s3_prefix,
        delete_after_archive=request.delete_after_archive,
    )

    logger.info(f"Updated retention policy for tenant {tenant_id}")

    return RetentionPolicyResponse(
        tenant_id=policy.tenant_id,
        hot_storage_days=policy.hot_storage_days,
        archive_enabled=policy.archive_enabled,
        archive_to_s3=policy.archive_to_s3,
        s3_bucket=policy.s3_bucket,
        s3_prefix=policy.s3_prefix,
        delete_after_archive=policy.delete_after_archive,
    )


@router.post("/archive/{tenant_id}", response_model=ArchiveResponse)
async def archive_thoughts(
    tenant_id: str,
    request: ArchiveRequest,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Archive thoughts older than the specified date.

    This endpoint triggers an archive operation that:
    1. Exports thoughts to Parquet format
    2. Uploads to S3 (if configured)
    3. Records archive metadata
    4. Optionally deletes from hot storage

    For large archives, this operation runs in the background.
    """
    service = RetentionService(db)

    # For small archives, run synchronously
    # For large archives, run in background
    result = await service.archive_old_thoughts(
        tenant_id=tenant_id,
        before_date=request.before_date,
        export_to_s3=request.export_to_s3,
    )

    logger.info(f"Archived {result['archived']} thoughts for tenant {tenant_id}")

    return ArchiveResponse(
        archived=result["archived"],
        archive_path=result.get("archive_path"),
        deleted=result["deleted"],
        message=result.get("message"),
    )


@router.get("/archive/status/{tenant_id}", response_model=List[ArchiveStatusResponse])
async def get_archive_status(
    tenant_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Get archive status for a tenant.

    Returns a list of all archive records for the tenant,
    including S3 paths and row counts.
    """
    service = RetentionService(db)
    archives = await service.get_archive_status(tenant_id)

    return [
        ArchiveStatusResponse(
            partition_name=a["partition_name"],
            start_date=a["start_date"],
            end_date=a["end_date"],
            archive_path=a["archive_path"],
            row_count=a["row_count"],
            archived_at=a["archived_at"],
            restored_at=a["restored_at"],
        )
        for a in archives
    ]


@router.get("/stats/{tenant_id}", response_model=StorageStatsResponse)
async def get_storage_stats(
    tenant_id: str,
    db: AsyncSession = Depends(get_db)
):
    """
    Get storage statistics for a tenant's thoughts.

    Returns:
    - Total thought count
    - Thoughts by month (last 12 months)
    - Thoughts by agent type
    - Estimated storage size
    """
    service = RetentionService(db)
    stats = await service.get_storage_stats(tenant_id)

    return StorageStatsResponse(
        total_thoughts=stats["total_thoughts"],
        by_month=stats["by_month"],
        by_agent=stats["by_agent"],
        estimated_size_mb=stats["estimated_size_mb"],
    )


@router.post("/partition/create", response_model=PartitionResponse)
async def create_partition(
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db)
):
    """
    Create next month's partition for agent_thoughts.

    This endpoint should be called monthly (e.g., on the 25th)
    to ensure partitions are ready before the month starts.

    The partition is created for the next month based on current date.
    """
    service = RetentionService(db)
    partition_name = await service.create_next_month_partition()

    logger.info(f"Created partition: {partition_name}")

    return PartitionResponse(
        partition_name=partition_name,
        message=f"Successfully created partition for next month",
    )


@router.get("/health")
async def retention_health():
    """Health check for retention endpoints."""
    return {
        "status": "healthy",
        "endpoints": [
            "/api/retention/policy/{tenant_id}",
            "/api/retention/archive/{tenant_id}",
            "/api/retention/archive/status/{tenant_id}",
            "/api/retention/stats/{tenant_id}",
            "/api/retention/partition/create",
        ],
    }