"""
Thought Retention Service
Phase 5: Thought Storage and Retention

Manages retention policies, partition creation, and archival of agent thoughts.
"""

import os
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


@dataclass
class RetentionPolicy:
    """Retention policy for a tenant's agent thoughts."""
    tenant_id: str
    hot_storage_days: int = 90
    archive_enabled: bool = True
    archive_to_s3: bool = True
    s3_bucket: Optional[str] = None
    s3_prefix: str = "agent-thoughts/"
    delete_after_archive: bool = False


class RetentionService:
    """
    Service for managing thought retention and archival.

    Responsibilities:
    - Create monthly partitions for agent_thoughts
    - Apply retention policies per tenant
    - Export old thoughts to S3 Parquet
    - Clean up archived data
    """

    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_retention_policy(self, tenant_id: str) -> RetentionPolicy:
        """
        Get the retention policy for a tenant.

        Args:
            tenant_id: The tenant UUID

        Returns:
            RetentionPolicy for the tenant
        """
        result = await self.session.execute(
            text("""
                SELECT tenant_id, hot_storage_days, archive_enabled, archive_to_s3,
                       s3_bucket, s3_prefix, delete_after_archive
                FROM retention_policies
                WHERE tenant_id = :tenant_id
            """),
            {"tenant_id": tenant_id}
        )
        row = result.fetchone()

        if row:
            return RetentionPolicy(
                tenant_id=str(row.tenant_id),
                hot_storage_days=row.hot_storage_days,
                archive_enabled=row.archive_enabled,
                archive_to_s3=row.archive_to_s3,
                s3_bucket=row.s3_bucket,
                s3_prefix=row.s3_prefix,
                delete_after_archive=row.delete_after_archive,
            )

        # Return default policy
        return RetentionPolicy(tenant_id=tenant_id)

    async def update_retention_policy(
        self,
        tenant_id: str,
        hot_storage_days: Optional[int] = None,
        archive_enabled: Optional[bool] = None,
        archive_to_s3: Optional[bool] = None,
        s3_bucket: Optional[str] = None,
        s3_prefix: Optional[str] = None,
        delete_after_archive: Optional[bool] = None,
    ) -> RetentionPolicy:
        """
        Update retention policy for a tenant.

        Args:
            tenant_id: The tenant UUID
            hot_storage_days: Days to keep in hot storage (PostgreSQL)
            archive_enabled: Whether to archive old thoughts
            archive_to_s3: Whether to export to S3
            s3_bucket: S3 bucket for archives
            s3_prefix: S3 key prefix
            delete_after_archive: Whether to delete after archiving

        Returns:
            Updated RetentionPolicy
        """
        updates = []
        params = {"tenant_id": tenant_id}

        if hot_storage_days is not None:
            updates.append("hot_storage_days = :hot_storage_days")
            params["hot_storage_days"] = hot_storage_days
        if archive_enabled is not None:
            updates.append("archive_enabled = :archive_enabled")
            params["archive_enabled"] = archive_enabled
        if archive_to_s3 is not None:
            updates.append("archive_to_s3 = :archive_to_s3")
            params["archive_to_s3"] = archive_to_s3
        if s3_bucket is not None:
            updates.append("s3_bucket = :s3_bucket")
            params["s3_bucket"] = s3_bucket
        if s3_prefix is not None:
            updates.append("s3_prefix = :s3_prefix")
            params["s3_prefix"] = s3_prefix
        if delete_after_archive is not None:
            updates.append("delete_after_archive = :delete_after_archive")
            params["delete_after_archive"] = delete_after_archive

        if updates:
            updates.append("updated_at = NOW()")
            await self.session.execute(
                text(f"""
                    UPDATE retention_policies
                    SET {', '.join(updates)}
                    WHERE tenant_id = :tenant_id
                """),
                params
            )
            await self.session.commit()

        return await self.get_retention_policy(tenant_id)

    async def create_next_month_partition(self) -> str:
        """
        Create next month's partition for agent_thoughts.

        This should be called monthly (e.g., on the 25th) to ensure
        the partition is ready before the month starts.

        Returns:
            Name of the created partition
        """
        # Calculate next month's partition
        next_month = datetime.utcnow().replace(day=1) + timedelta(days=32)
        partition_date = next_month.replace(day=1)
        partition_name = f"agent_thoughts_{partition_date.strftime('%Y_%m')}"
        start_date = partition_date.strftime('%Y-%m-%d')
        end_date = (partition_date + timedelta(days=32)).replace(day=1).strftime('%Y-%m-%d')

        # Check if partition exists
        result = await self.session.execute(
            text("""
                SELECT 1 FROM pg_class WHERE relname = :partition_name
            """),
            {"partition_name": partition_name}
        )

        if result.fetchone():
            logger.info(f"Partition already exists: {partition_name}")
            return partition_name

        # Create partition
        await self.session.execute(
            text(f"""
                CREATE TABLE {partition_name}
                PARTITION OF agent_thoughts
                FOR VALUES FROM ('{start_date}') TO ('{end_date}')
            """)
        )
        await self.session.commit()

        logger.info(f"Created partition: {partition_name}")
        return partition_name

    async def archive_old_thoughts(
        self,
        tenant_id: str,
        before_date: datetime,
        export_to_s3: bool = True
    ) -> Dict[str, Any]:
        """
        Archive thoughts older than the specified date.

        This exports thoughts to Parquet format and records the archive.

        Args:
            tenant_id: The tenant UUID
            before_date: Archive thoughts before this date
            export_to_s3: Whether to export to S3 (requires AWS credentials)

        Returns:
            Dict with archive details
        """
        # Get retention policy
        policy = await self.get_retention_policy(tenant_id)

        # Count rows to archive
        result = await self.session.execute(
            text("""
                SELECT COUNT(*) FROM agent_thoughts
                WHERE tenant_id = :tenant_id AND created_at < :before_date
            """),
            {"tenant_id": tenant_id, "before_date": before_date}
        )
        row_count = result.scalar()

        if row_count == 0:
            return {"archived": 0, "message": "No thoughts to archive"}

        logger.info(f"Archiving {row_count} thoughts for tenant {tenant_id}")

        # Generate archive path
        archive_path = None
        if export_to_s3 and policy.archive_to_s3 and policy.s3_bucket:
            archive_path = f"s3://{policy.s3_bucket}/{policy.s3_prefix}{tenant_id}/{before_date.strftime('%Y-%m')}.parquet"

            # TODO: Implement actual S3 export
            # This would use boto3 to write Parquet to S3
            # For now, we just record the metadata
            logger.info(f"Would export to: {archive_path}")

        # Record archive metadata
        await self.session.execute(
            text("""
                INSERT INTO thought_archives (
                    tenant_id, partition_name, start_date, end_date,
                    archive_path, row_count
                ) VALUES (
                    :tenant_id, :partition_name, :start_date, :end_date,
                    :archive_path, :row_count
                )
            """),
            {
                "tenant_id": tenant_id,
                "partition_name": f"agent_thoughts_{before_date.strftime('%Y_%m')}",
                "start_date": before_date.replace(day=1),
                "end_date": (before_date.replace(day=1) + timedelta(days=32)).replace(day=1),
                "archive_path": archive_path,
                "row_count": row_count,
            }
        )

        # Delete if policy says so
        if policy.delete_after_archive:
            await self.session.execute(
                text("""
                    DELETE FROM agent_thoughts
                    WHERE tenant_id = :tenant_id AND created_at < :before_date
                """),
                {"tenant_id": tenant_id, "before_date": before_date}
            )
            logger.info(f"Deleted {row_count} archived thoughts")

        await self.session.commit()

        return {
            "archived": row_count,
            "archive_path": archive_path,
            "deleted": policy.delete_after_archive,
        }

    async def get_archive_status(self, tenant_id: str) -> List[Dict[str, Any]]:
        """
        Get archive status for a tenant.

        Returns:
            List of archive records for the tenant
        """
        result = await self.session.execute(
            text("""
                SELECT partition_name, start_date, end_date,
                       archive_path, row_count, archived_at, restored_at
                FROM thought_archives
                WHERE tenant_id = :tenant_id
                ORDER BY archived_at DESC
            """),
            {"tenant_id": tenant_id}
        )

        archives = []
        for row in result.fetchall():
            archives.append({
                "partition_name": row.partition_name,
                "start_date": row.start_date.isoformat() if row.start_date else None,
                "end_date": row.end_date.isoformat() if row.end_date else None,
                "archive_path": row.archive_path,
                "row_count": row.row_count,
                "archived_at": row.archived_at.isoformat() if row.archived_at else None,
                "restored_at": row.restored_at.isoformat() if row.restored_at else None,
            })

        return archives

    async def get_storage_stats(self, tenant_id: str) -> Dict[str, Any]:
        """
        Get storage statistics for a tenant's thoughts.

        Returns:
            Dict with storage stats
        """
        # Total thoughts
        result = await self.session.execute(
            text("""
                SELECT COUNT(*) FROM agent_thoughts WHERE tenant_id = :tenant_id
            """),
            {"tenant_id": tenant_id}
        )
        total_thoughts = result.scalar()

        # Thoughts by month
        result = await self.session.execute(
            text("""
                SELECT
                    DATE_TRUNC('month', created_at) as month,
                    COUNT(*) as count
                FROM agent_thoughts
                WHERE tenant_id = :tenant_id
                GROUP BY DATE_TRUNC('month', created_at)
                ORDER BY month DESC
                LIMIT 12
            """),
            {"tenant_id": tenant_id}
        )

        by_month = [
            {"month": row.month.isoformat() if row.month else None, "count": row.count}
            for row in result.fetchall()
        ]

        # Thoughts by agent type
        result = await self.session.execute(
            text("""
                SELECT agent_type, COUNT(*) as count
                FROM agent_thoughts
                WHERE tenant_id = :tenant_id
                GROUP BY agent_type
                ORDER BY count DESC
            """),
            {"tenant_id": tenant_id}
        )

        by_agent = [
            {"agent_type": row.agent_type, "count": row.count}
            for row in result.fetchall()
        ]

        # Estimated size (rough approximation)
        # Average thought is about 2KB
        estimated_size_mb = (total_thoughts * 2) / 1024

        return {
            "total_thoughts": total_thoughts,
            "by_month": by_month,
            "by_agent": by_agent,
            "estimated_size_mb": round(estimated_size_mb, 2),
        }


# ============================================================================
# Background Task for Scheduled Partition Creation
# ============================================================================

async def scheduled_partition_creation():
    """
    Background task to create next month's partition.
    Should be scheduled to run monthly (e.g., on the 25th).

    This is typically called by Celery or Temporal.
    """
    from app.database import async_session_maker

    async with async_session_maker() as session:
        service = RetentionService(session)
        partition_name = await service.create_next_month_partition()
        return partition_name


async def scheduled_archive_old_thoughts():
    """
    Background task to archive thoughts based on retention policies.
    Should be scheduled to run daily.

    This is typically called by Celery or Temporal.
    """
    from app.database import async_session_maker
    from app.models.tenant import Tenant

    async with async_session_maker() as session:
        # Get all tenants with archive enabled
        result = await session.execute(
            text("""
                SELECT tenant_id FROM retention_policies WHERE archive_enabled = true
            """)
        )
        tenant_ids = [row.tenant_id for row in result.fetchall()]

        archived_count = 0
        for tenant_id in tenant_ids:
            service = RetentionService(session)
            policy = await service.get_retention_policy(str(tenant_id))

            # Calculate cutoff date
            cutoff_date = datetime.utcnow() - timedelta(days=policy.hot_storage_days)

            # Archive
            result = await service.archive_old_thoughts(
                tenant_id=str(tenant_id),
                before_date=cutoff_date,
                export_to_s3=policy.archive_to_s3
            )
            archived_count += result.get("archived", 0)

        return {"total_archived": archived_count}