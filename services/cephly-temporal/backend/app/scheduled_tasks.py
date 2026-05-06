"""
Scheduled Tasks for Retention and Maintenance
Phase 5: Thought Storage and Retention

This module provides scheduled tasks for:
- Monthly partition creation
- Daily thought archival based on retention policies
- Cleanup of old archives

These tasks can be scheduled via:
- Celery Beat
- Temporal scheduled workflows
- APScheduler
- Cron jobs

Usage with Celery:
    from app.scheduled_tasks import setup_celery_beat

Usage with Temporal:
    from app.scheduled_tasks import scheduled_partition_creation, scheduled_archive_old_thoughts
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional

from app.database import async_session_maker
from app.services.retention import RetentionService

logger = logging.getLogger(__name__)


# ============================================================================
# Scheduled Task Functions
# ============================================================================

async def create_monthly_partition() -> str:
    """
    Scheduled task to create next month's partition.

    Should be run monthly (recommended: on the 25th of each month)
    to ensure partitions are ready before the month starts.

    Returns:
        Name of the created partition

    Example:
        # Celery Beat schedule
        @celery.task
        def create_partition_task():
            return asyncio.run(create_monthly_partition())

        # Schedule for 25th of each month at 2 AM
        celery.conf.beat_schedule = {
            'create-monthly-partition': {
                'task': 'app.scheduled_tasks.create_partition_task',
                'schedule': crontab(day_of_month=25, hour=2, minute=0),
            },
        }
    """
    async with async_session_maker() as session:
        service = RetentionService(session)
        partition_name = await service.create_next_month_partition()
        logger.info(f"Scheduled task created partition: {partition_name}")
        return partition_name


async def archive_thoughts_daily() -> dict:
    """
    Scheduled task to archive thoughts based on retention policies.

    Should be run daily (recommended: at 2 AM) to process
    thoughts that have exceeded their hot storage period.

    Returns:
        Summary of archival results

    Example:
        # Celery Beat schedule
        @celery.task
        def archive_thoughts_task():
            return asyncio.run(archive_thoughts_daily())

        # Schedule for daily at 2 AM
        celery.conf.beat_schedule = {
            'archive-old-thoughts': {
                'task': 'app.scheduled_tasks.archive_thoughts_task',
                'schedule': crontab(hour=2, minute=0),
            },
        }
    """
    from sqlalchemy import text

    async with async_session_maker() as session:
        # Get all tenants with archive enabled
        result = await session.execute(
            text("""
                SELECT tenant_id FROM retention_policies WHERE archive_enabled = true
            """)
        )
        tenant_ids = [str(row.tenant_id) for row in result.fetchall()]

        if not tenant_ids:
            logger.info("No tenants with archive enabled")
            return {"tenants_processed": 0, "total_archived": 0}

        total_archived = 0
        errors = []

        for tenant_id in tenant_ids:
            try:
                service = RetentionService(session)
                policy = await service.get_retention_policy(tenant_id)

                # Calculate cutoff date
                cutoff_date = datetime.utcnow() - timedelta(days=policy.hot_storage_days)

                # Archive
                archive_result = await service.archive_old_thoughts(
                    tenant_id=tenant_id,
                    before_date=cutoff_date,
                    export_to_s3=policy.archive_to_s3
                )

                archived_count = archive_result.get("archived", 0)
                total_archived += archived_count
                logger.info(f"Archived {archived_count} thoughts for tenant {tenant_id}")

            except Exception as e:
                logger.error(f"Error archiving thoughts for tenant {tenant_id}: {e}")
                errors.append({"tenant_id": tenant_id, "error": str(e)})

        return {
            "tenants_processed": len(tenant_ids),
            "total_archived": total_archived,
            "errors": errors,
        }


async def get_retention_stats() -> dict:
    """
    Get retention statistics for all tenants.

    Useful for monitoring and alerting.

    Returns:
        Dict with retention statistics
    """
    from sqlalchemy import text

    async with async_session_maker() as session:
        # Get all tenants
        result = await session.execute(
            text("SELECT id FROM tenants")
        )
        tenant_ids = [str(row.id) for row in result.fetchall()]

        stats = {
            "total_tenants": len(tenant_ids),
            "tenants_with_archive_enabled": 0,
            "tenants_with_s3_export": 0,
            "total_thoughts_archived": 0,
            "storage_by_tenant": [],
        }

        for tenant_id in tenant_ids:
            service = RetentionService(session)
            policy = await service.get_retention_policy(tenant_id)
            storage_stats = await service.get_storage_stats(tenant_id)
            archive_status = await service.get_archive_status(tenant_id)

            if policy.archive_enabled:
                stats["tenants_with_archive_enabled"] += 1
            if policy.archive_to_s3:
                stats["tenants_with_s3_export"] += 1

            archived_count = sum(a["row_count"] for a in archive_status)
            stats["total_thoughts_archived"] += archived_count

            stats["storage_by_tenant"].append({
                "tenant_id": tenant_id,
                "total_thoughts": storage_stats["total_thoughts"],
                "archived_count": archived_count,
                "hot_storage_days": policy.hot_storage_days,
            })

        return stats


# ============================================================================
# Celery Beat Setup (Optional)
# ============================================================================

def setup_celery_beat(celery_app):
    """
    Setup Celery Beat schedule for retention tasks.

    Args:
        celery_app: Celery application instance

    Usage:
        from celery import Celery
        from app.scheduled_tasks import setup_celery_beat

        app = Celery('cephly')
        setup_celery_beat(app)
    """
    from celery.schedules import crontab

    celery_app.conf.beat_schedule = {
        # Create next month's partition on the 25th at 2 AM
        'create-monthly-partition': {
            'task': 'app.scheduled_tasks.create_monthly_partition',
            'schedule': crontab(day_of_month=25, hour=2, minute=0),
        },
        # Archive old thoughts daily at 2 AM
        'archive-old-thoughts': {
            'task': 'app.scheduled_tasks.archive_thoughts_daily',
            'schedule': crontab(hour=2, minute=0),
        },
        # Retention stats hourly for monitoring
        'retention-stats': {
            'task': 'app.scheduled_tasks.get_retention_stats',
            'schedule': crontab(minute=0),  # Every hour
        },
    }


# ============================================================================
# APScheduler Setup (Alternative)
# ============================================================================

def setup_apscheduler(scheduler):
    """
    Setup APScheduler for retention tasks.

    Args:
        scheduler: APScheduler AsyncScheduler instance

    Usage:
        from apscheduler.schedulers.asyncio import AsyncIOScheduler
        from app.scheduled_tasks import setup_apscheduler

        scheduler = AsyncIOScheduler()
        setup_apscheduler(scheduler)
        scheduler.start()
    """
    from apscheduler.triggers.cron import CronTrigger

    # Create next month's partition on the 25th at 2 AM
    scheduler.add_job(
        create_monthly_partition,
        CronTrigger(day=25, hour=2, minute=0),
        id='create_monthly_partition',
        name='Create next month partition',
        replace_existing=True,
    )

    # Archive old thoughts daily at 2 AM
    scheduler.add_job(
        archive_thoughts_daily,
        CronTrigger(hour=2, minute=0),
        id='archive_old_thoughts',
        name='Archive old thoughts',
        replace_existing=True,
    )

    # Retention stats hourly for monitoring
    scheduler.add_job(
        get_retention_stats,
        CronTrigger(minute=0),
        id='retention_stats',
        name='Get retention stats',
        replace_existing=True,
    )


# ============================================================================
# Health Check
# ============================================================================

async def check_retention_health() -> dict:
    """
    Check health of retention system.

    Returns:
        Dict with health status
    """
    from sqlalchemy import text

    health = {
        "status": "healthy",
        "partition_status": "unknown",
        "recent_archives": [],
        "errors": [],
    }

    try:
        async with async_session_maker() as session:
            # Check if current month's partition exists
            current_month = datetime.utcnow().strftime('%Y_%m')
            partition_name = f"agent_thoughts_{current_month}"

            result = await session.execute(
                text("""
                    SELECT 1 FROM pg_class WHERE relname = :partition_name
                """),
                {"partition_name": partition_name}
            )

            if result.fetchone():
                health["partition_status"] = "current_partition_exists"
            else:
                health["partition_status"] = "current_partition_missing"
                health["status"] = "degraded"
                health["errors"].append(f"Missing partition: {partition_name}")

            # Check for recent archives
            result = await session.execute(
                text("""
                    SELECT tenant_id, partition_name, archived_at, row_count
                    FROM thought_archives
                    WHERE archived_at > NOW() - INTERVAL '7 days'
                    ORDER BY archived_at DESC
                    LIMIT 10
                """)
            )

            for row in result.fetchall():
                health["recent_archives"].append({
                    "tenant_id": str(row.tenant_id),
                    "partition_name": row.partition_name,
                    "archived_at": row.archived_at.isoformat(),
                    "row_count": row.row_count,
                })

    except Exception as e:
        health["status"] = "unhealthy"
        health["errors"].append(str(e))

    return health