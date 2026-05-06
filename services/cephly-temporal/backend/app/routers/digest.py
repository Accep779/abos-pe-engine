"""
Digest Router — API for managing notification digests.
"""

from fastapi import APIRouter, HTTPException, Depends
from typing import List, Dict, Any
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import PendingNotification
from app.services.digest import DigestService

router = APIRouter(
    prefix="/digest",
    tags=["Anti-Fatigue Layer"]
)


class QueueItem(BaseModel):
    id: str
    priority: str
    channel: str
    topic: str
    content: str
    created_at: str


@router.get("/queue", response_model=Dict[str, Any])
async def view_queue(db: AsyncSession = Depends(get_db)):
    """
    Preview the 'Pending Notifications' queue.
    Used by the Dashboard to show what messages are being intercepted.
    """
    result = await db.execute(
        select(PendingNotification).order_by(PendingNotification.created_at.desc()).limit(50)
    )
    items = result.scalars().all()

    serialized = []
    for item in items:
        serialized.append({
            "id": item.id,
            "priority": item.priority,
            "channel": item.channel,
            "topic": item.topic,
            "content": item.content,
            "created_at": item.created_at.isoformat() if item.created_at else None
        })

    return {
        "queue_size": len(serialized),
        "items": serialized
    }


@router.post("/flush")
async def flush_digest(merchant_id: str, db: AsyncSession = Depends(get_db)):
    """
    Force-send the digest immediately for a merchant.
    """
    service = DigestService(db=db)
    count = await service.flush_digest(
        merchant_id=merchant_id,
        channel="terminal:dashboard_admin"
    )

    return {"status": "success", "flushed_count": count}


@router.post("/queue")
async def queue_notification(
    merchant_id: str,
    channel: str,
    topic: str,
    content: str,
    priority: str = "normal",
    db: AsyncSession = Depends(get_db)
):
    """
    Manually queue a notification.
    """
    service = DigestService(db=db)
    notif_id = await service.queue_notification(
        merchant_id=merchant_id,
        channel=channel,
        topic=topic,
        content=content,
        priority=priority
    )

    return {"status": "success", "notification_id": notif_id}


@router.get("/stats")
async def get_digest_stats(db: AsyncSession = Depends(get_db)):
    """
    Get digest queue statistics.
    """
    from sqlalchemy import func

    # Count by status
    status_counts = await db.execute(
        select(
            PendingNotification.status,
            func.count(PendingNotification.id)
        ).group_by(PendingNotification.status)
    )

    # Count by channel
    channel_counts = await db.execute(
        select(
            PendingNotification.channel,
            func.count(PendingNotification.id)
        ).group_by(PendingNotification.channel)
    )

    return {
        "by_status": {status: count for status, count in status_counts.all()},
        "by_channel": {channel: count for channel, count in channel_counts.all()}
    }
