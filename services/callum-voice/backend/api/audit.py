#!/usr/bin/env python3
"""
Audit Logs API routes
"""
from typing import Optional, List
from datetime import datetime, timedelta
from fastapi import APIRouter, HTTPException, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from dependencies.db import get_db
from dependencies.tenant import require_tenant
from models.organization import Organization

router = APIRouter()


# ==================== MODELS ====================

class AuditLogResponse(BaseModel):
    id: str
    organization_id: str
    user_id: str
    user_name: str
    user_email: str
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    details: Optional[dict] = None
    ip_address: Optional[str] = None
    user_agent: Optional[str] = None
    created_at: str


class AuditLogStatsResponse(BaseModel):
    total_events: int
    unique_users: int
    action_counts: dict
    daily_counts: List[dict]


# ==================== SAMPLE DATA ====================

# Generate sample audit logs
def generate_sample_logs(org_id: str) -> List[dict]:
    """Generate sample audit logs for demo."""
    actions = [
        {"action": "login", "resource_type": "auth"},
        {"action": "logout", "resource_type": "auth"},
        {"action": "create", "resource_type": "lead"},
        {"action": "update", "resource_type": "lead"},
        {"action": "delete", "resource_type": "lead"},
        {"action": "create", "resource_type": "call"},
        {"action": "update", "resource_type": "campaign"},
        {"action": "invite", "resource_type": "team"},
        {"action": "update", "resource_type": "settings"},
        {"action": "export", "resource_type": "leads"},
    ]

    users = [
        {"user_id": "u1", "name": "John Doe", "email": "john@example.com"},
        {"user_id": "u2", "name": "Jane Smith", "email": "jane@example.com"},
        {"user_id": "u3", "name": "Bob Wilson", "email": "bob@example.com"},
    ]

    logs = []
    for i in range(25):
        user = users[i % len(users)]
        action_info = actions[i % len(actions)]
        days_ago = i // 3

        logs.append({
            "id": f"log_{i+1:03d}",
            "organization_id": org_id,
            "user_id": user["user_id"],
            "user_name": user["name"],
            "user_email": user["email"],
            "action": action_info["action"],
            "resource_type": action_info["resource_type"],
            "resource_id": f"res_{i+1}" if i % 3 == 0 else None,
            "details": {"field": "test"} if i % 4 == 0 else None,
            "ip_address": f"192.168.1.{100 + (i % 50)}",
            "user_agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
            "created_at": (datetime.utcnow() - timedelta(days=days_ago, hours=i)).isoformat()
        })

    return logs


# ==================== ROUTES ====================

@router.get("", response_model=List[AuditLogResponse])
async def get_audit_logs(
    organization: Organization = Depends(require_tenant),
    user_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(50, le=100),
    offset: int = Query(0)
):
    """Get audit logs for organization."""
    # Generate sample logs for demo
    logs = generate_sample_logs(organization.id)

    # Apply filters
    if user_id:
        logs = [l for l in logs if l["user_id"] == user_id]
    if action:
        logs = [l for l in logs if l["action"] == action]
    if resource_type:
        logs = [l for l in logs if l["resource_type"] == resource_type]
    if date_from:
        logs = [l for l in logs if l["created_at"] >= date_from]
    if date_to:
        logs = [l for l in logs if l["created_at"] <= date_to]

    # Apply pagination
    return logs[offset:offset + limit]


@router.get("/stats", response_model=AuditLogStatsResponse)
async def get_audit_log_stats(
    organization: Organization = Depends(require_tenant),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None)
):
    """Get audit log statistics."""
    logs = generate_sample_logs(organization.id)

    # Apply date filters
    if date_from:
        logs = [l for l in logs if l["created_at"] >= date_from]
    if date_to:
        logs = [l for l in logs if l["created_at"] <= date_to]

    # Calculate stats
    total_events = len(logs)
    unique_users = len(set(l["user_id"] for l in logs))

    # Action counts
    action_counts = {}
    for log in logs:
        action = log["action"]
        action_counts[action] = action_counts.get(action, 0) + 1

    # Daily counts (last 7 days)
    daily_counts = []
    for i in range(7):
        date = (datetime.utcnow() - timedelta(days=i)).strftime("%Y-%m-%d")
        count = len([l for l in logs if l["created_at"].startswith(date)])
        daily_counts.append({"date": date, "count": count})

    daily_counts.reverse()

    return {
        "total_events": total_events,
        "unique_users": unique_users,
        "action_counts": action_counts,
        "daily_counts": daily_counts
    }


@router.get("/export")
async def export_audit_logs(
    organization: Organization = Depends(require_tenant),
    user_id: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    resource_type: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None)
):
    """Export audit logs as CSV."""
    logs = generate_sample_logs(organization.id)

    # Apply filters
    if user_id:
        logs = [l for l in logs if l["user_id"] == user_id]
    if action:
        logs = [l for l in logs if l["action"] == action]
    if resource_type:
        logs = [l for l in logs if l["resource_type"] == resource_type]
    if date_from:
        logs = [l for l in logs if l["created_at"] >= date_from]
    if date_to:
        logs = [l for l in logs if l["created_at"] <= date_to]

    # Generate CSV content
    csv_lines = ["ID,User,Action,Resource Type,Resource ID,Created At"]

    for log in logs:
        csv_lines.append(
            f"{log['id']},{log['user_email']},{log['action']},"
            f"{log['resource_type']},{log.get('resource_id', '')},{log['created_at']}"
        )

    csv_content = "\n".join(csv_lines)

    # Return as plain text (in production, would return actual file)
    return {"content": csv_content, "filename": f"audit_logs_{datetime.utcnow().strftime('%Y%m%d')}.csv"}
