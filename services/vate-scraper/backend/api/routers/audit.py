"""
Audit Router - API endpoints for audit export and learning dashboard
Phase 4: OffDeal Competitive Response
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel
import io

from database import get_db
from services.audit_export import (
    AuditExporter, LearningDashboard,
    get_audit_exporter, get_learning_dashboard
)
from sqlalchemy import text

router = APIRouter(prefix="/audit", tags=["Audit & Compliance"])


# ============================================
# Response Models
# ============================================

class LearningMetrics(BaseModel):
    """Learning loop metrics over time."""
    period_days: int
    threshold_evolution: List[dict]
    approval_evolution: List[dict]
    accuracy_evolution: List[dict]
    summary: dict


class AgentPerformance(BaseModel):
    """Per-agent performance metrics."""
    agent_id: str
    total_thoughts: int
    avg_confidence: float
    deals_processed: int
    last_active: Optional[str]


class FeedbackStats(BaseModel):
    """RM feedback loop statistics."""
    total_feedback: int
    positive_feedback: int
    negative_feedback: int
    active_rms: int
    feedback_rate: float


class AuditExportRequest(BaseModel):
    """Request to generate audit export."""
    deal_id: int
    include_thought_logs: bool = True
    include_data_sources: bool = True
    include_matches: bool = True


# ============================================
# Audit Export Endpoints
# ============================================

@router.post("/export/{deal_id}")
async def export_deal_audit(
    deal_id: int,
    include_thought_logs: bool = Query(True),
    include_data_sources: bool = Query(True),
    include_matches: bool = Query(True),
    db: AsyncSession = Depends(get_db)
):
    """
    Generate SEC-compliant PDF audit report for a deal.
    
    Includes:
    - Complete thought log history
    - Agent reasoning transparency
    - Data source provenance
    - Immutability certificate with SHA-256 hash
    """
    exporter = get_audit_exporter(db)
    
    try:
        pdf_bytes = await exporter.generate_deal_audit(
            deal_id=deal_id,
            include_thought_logs=include_thought_logs,
            include_data_sources=include_data_sources,
            include_matches=include_matches
        )
        
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=audit_deal_{deal_id}_{datetime.utcnow().strftime('%Y%m%d')}.pdf"
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Audit generation failed: {str(e)}")


@router.get("/exports")
async def list_audit_exports(
    deal_id: Optional[int] = None,
    limit: int = Query(50, le=100),
    db: AsyncSession = Depends(get_db)
):
    """List previous audit exports for compliance tracking."""
    query = """
        SELECT id, deal_id, export_type, file_hash, file_size_bytes, 
               exported_at, exported_by, file_path
        FROM audit_exports
    """
    params = {}
    
    if deal_id:
        query += " WHERE deal_id = :deal_id"
        params["deal_id"] = deal_id
    
    query += " ORDER BY exported_at DESC LIMIT :limit"
    params["limit"] = limit
    
    result = await db.execute(text(query), params)
    
    exports = []
    for row in result.fetchall():
        exports.append({
            "id": row[0],
            "deal_id": row[1],
            "export_type": row[2],
            "file_hash": row[3][:16] + "..." if row[3] else None,
            "file_size_bytes": row[4],
            "exported_at": row[5].isoformat() if row[5] else None,
            "exported_by": row[6],
            "has_file": bool(row[7])
        })
    
    return {"exports": exports, "total": len(exports)}


@router.get("/download/{export_id}")
async def download_archived_audit(
    export_id: int,
    db: AsyncSession = Depends(get_db)
):
    """Download an archived audit report with on-the-fly decryption."""
    from fastapi.responses import StreamingResponse
    import io
    import os
    from services.encryption import encryption_service
    
    result = await db.execute(text("""
        SELECT file_path, deal_id, export_type 
        FROM audit_exports
        WHERE id = :id
    """), {"id": export_id})
    
    row = result.fetchone()
    if not row or not row[0]:
        raise HTTPException(status_code=404, detail="Audit export not found or file missing")
    
    filepath = row[0]
    deal_id = row[1]
    ext = row[2]
    
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="File missing from storage")
    
    is_encrypted = filepath.endswith('.enc')
    
    try:
        with open(filepath, 'rb') as f:
            data = f.read()
            
        if is_encrypted:
            data = encryption_service.decrypt_bytes(data)
            
        return StreamingResponse(
            io.BytesIO(data),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f"attachment; filename=audit_deal_{deal_id}_archived.{ext}"
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Download failed: {str(e)}")



@router.get("/retention-policy")
async def get_retention_policy(
    db: AsyncSession = Depends(get_db)
):
    """Get current audit retention policies."""
    result = await db.execute(text("""
        SELECT data_type, retention_years, auto_archive, compliance_standard,
               last_reviewed, next_review
        FROM audit_retention_policy
        ORDER BY retention_years DESC
    """))
    
    policies = []
    for row in result.fetchall():
        policies.append({
            "data_type": row[0],
            "retention_years": row[1],
            "auto_archive": row[2],
            "compliance_standard": row[3],
            "last_reviewed": row[4].isoformat() if row[4] else None,
            "next_review": row[5].isoformat() if row[5] else None
        })
    
    return {
        "policies": policies,
        "default_retention_years": 7,
        "compliance_note": "SEC Rule 17a-4 requires 7-year retention for financial records"
    }


# ============================================
# Learning Dashboard Endpoints
# ============================================

@router.get("/learning/metrics", response_model=LearningMetrics)
async def get_learning_metrics(
    period_days: int = Query(30, ge=7, le=365),
    rm_id: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    Get AI learning loop metrics.
    
    Shows how the system improves over time:
    - Threshold evolution (per-RM learning)
    - Approval rate trends
    - Prediction accuracy
    """
    dashboard = get_learning_dashboard(db)
    return await dashboard.get_learning_metrics(period_days, rm_id)


@router.get("/learning/agents", response_model=List[AgentPerformance])
async def get_agent_performance(
    db: AsyncSession = Depends(get_db)
):
    """Get performance metrics for each AI agent."""
    dashboard = get_learning_dashboard(db)
    return await dashboard.get_agent_performance()


@router.get("/learning/feedback", response_model=FeedbackStats)
async def get_feedback_stats(
    db: AsyncSession = Depends(get_db)
):
    """Get RM feedback loop statistics."""
    dashboard = get_learning_dashboard(db)
    return await dashboard.get_feedback_loop_stats()


@router.get("/learning/summary")
async def get_learning_summary(
    db: AsyncSession = Depends(get_db)
):
    """
    Get complete learning dashboard summary.
    
    Combined view of:
    - Learning metrics
    - Agent performance
    - Feedback stats
    - System health indicators
    """
    dashboard = get_learning_dashboard(db)
    
    metrics = await dashboard.get_learning_metrics(30)
    agents = await dashboard.get_agent_performance()
    feedback = await dashboard.get_feedback_loop_stats()
    
    return {
        "learning_trend": metrics["summary"]["trend"],
        "avg_accuracy": metrics["summary"]["avg_accuracy"],
        "total_threshold_adjustments": metrics["summary"]["total_adjustments"],
        "active_agents": len(agents),
        "total_thoughts_7d": sum(a["total_thoughts"] for a in agents),
        "feedback_rate_per_day": feedback["feedback_rate"],
        "positive_feedback_ratio": (
            feedback["positive_feedback"] / max(feedback["total_feedback"], 1)
        ),
        "vate_vs_offdeal": {
            "transparency": "VATE shows full reasoning chain",
            "learning": "Closed-loop per-RM threshold optimization",
            "auditability": "100% thought log export to PDF"
        }
    }


@router.get("/thought-logs/{deal_id}")
async def get_deal_thought_logs(
    deal_id: int,
    limit: int = Query(100, le=500),
    db: AsyncSession = Depends(get_db)
):
    """
    Get thought logs for a specific deal.
    
    This is the raw audit trail before PDF export.
    """
    result = await db.execute(text("""
        SELECT id, agent_id, thought, confidence, metadata_json, 
               timestamp, stage
        FROM thought_logs
        WHERE deal_id = :deal_id
        ORDER BY timestamp
        LIMIT :limit
    """), {"deal_id": deal_id, "limit": limit})
    
    logs = []
    for row in result.fetchall():
        logs.append({
            "id": row[0],
            "agent_id": row[1],
            "thought": row[2][:500] + "..." if len(row[2] or "") > 500 else row[2],
            "confidence": float(row[3]) if row[3] else None,
            "metadata": row[4],
            "timestamp": row[5].isoformat() if row[5] else None,
            "stage": row[6]
        })
    
    return {
        "deal_id": deal_id,
        "thought_count": len(logs),
        "logs": logs
    }
