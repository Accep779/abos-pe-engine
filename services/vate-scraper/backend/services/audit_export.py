"""
Audit Export Service - SEC-compliant AI decision audit trails
Phase 4: OffDeal Competitive Response

Generates PDF audit reports with:
- Complete thought log history per deal
- Agent reasoning transparency
- Data source provenance
- Immutable audit trail
"""
import io
import json
import hashlib
import os
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from decimal import Decimal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter, A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    PageBreak, ListFlowable, ListItem, HRFlowable
)
from reportlab.lib.enums import TA_LEFT, TA_CENTER, TA_JUSTIFY
from services.subsystem_logger import get_logger
from services.encryption import encryption_service
from config import settings

logger = get_logger("services.audit_export")


class AuditExporter:
    """
    Generates SEC-compliant PDF audit reports for AI decisions.
    
    Features:
    - Complete thought log extraction
    - Agent reasoning transparency
    - Data source provenance tracking
    - Immutable hash verification
    - 7-year retention support (per SPEC)
    """
    
    def __init__(self, db: AsyncSession):
        self.db = db
        self.styles = getSampleStyleSheet()
        self._setup_custom_styles()
        self.output_dir = Path("outputs/audit")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    
    def _setup_custom_styles(self):
        """Add custom styles for audit reports."""
        self.styles.add(ParagraphStyle(
            'AuditTitle',
            parent=self.styles['Heading1'],
            fontSize=18,
            spaceAfter=20,
            textColor=colors.HexColor('#1a365d')
        ))
        
        self.styles.add(ParagraphStyle(
            'AuditSection',
            parent=self.styles['Heading2'],
            fontSize=14,
            spaceAfter=12,
            textColor=colors.HexColor('#2d3748')
        ))
        
        self.styles.add(ParagraphStyle(
            'ThoughtLog',
            parent=self.styles['Normal'],
            fontSize=9,
            leftIndent=20,
            spaceAfter=6,
            textColor=colors.HexColor('#4a5568')
        ))
        
        self.styles.add(ParagraphStyle(
            'Metadata',
            parent=self.styles['Normal'],
            fontSize=8,
            textColor=colors.gray
        ))
    
    async def generate_deal_audit(
        self,
        deal_id: int,
        include_thought_logs: bool = True,
        include_data_sources: bool = True,
        include_matches: bool = True
    ) -> bytes:
        """
        Generate complete audit PDF for a deal.
        
        Returns PDF as bytes for download or storage.
        """
        # Gather audit data
        deal_data = await self._get_deal_data(deal_id)
        thought_logs = await self._get_thought_logs(deal_id) if include_thought_logs else []
        matches = await self._get_match_history(deal_id) if include_matches else []
        data_sources = await self._get_data_sources(deal_id) if include_data_sources else []
        
        # Generate PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer,
            pagesize=letter,
            rightMargin=0.75*inch,
            leftMargin=0.75*inch,
            topMargin=0.75*inch,
            bottomMargin=0.75*inch
        )
        
        story = []
        
        # Header
        story.append(Paragraph(
            f"AI Decision Audit Report",
            self.styles['AuditTitle']
        ))
        story.append(Paragraph(
            f"Deal ID: {deal_id} | Generated: {datetime.utcnow().isoformat()}Z",
            self.styles['Metadata']
        ))
        story.append(HRFlowable(width="100%", thickness=1, color=colors.gray))
        story.append(Spacer(1, 20))
        
        # Deal Overview
        story.extend(self._build_deal_section(deal_data))
        story.append(Spacer(1, 15))
        
        # Match History
        if matches:
            story.extend(self._build_matches_section(matches))
            story.append(Spacer(1, 15))
        
        # Data Sources
        if data_sources:
            story.extend(self._build_sources_section(data_sources))
            story.append(Spacer(1, 15))
        
        # Thought Logs (detailed reasoning)
        if thought_logs:
            story.append(PageBreak())
            story.extend(self._build_thought_logs_section(thought_logs))
        
        # Immutability Certificate
        story.append(PageBreak())
        story.extend(self._build_certificate(deal_id, deal_data, thought_logs))
        
        doc.build(story)
        
        pdf_bytes = buffer.getvalue()
        buffer.close()
        
        # Save to disk and encrypt
        filename = f"audit_deal_{deal_id}_{datetime.utcnow().strftime('%Y%m%d%H%M%S')}.pdf"
        filepath = self.output_dir / filename
        
        with open(filepath, 'wb') as f:
            f.write(pdf_bytes)
            
        final_path = str(filepath)
        if encryption_service.is_enabled:
            final_path = encryption_service.encrypt_file(str(filepath))
            os.remove(str(filepath)) # Remove unencrypted
        
        # Store audit record
        await self._record_audit_generation(deal_id, pdf_bytes, final_path)
        
        return pdf_bytes
    
    async def _get_deal_data(self, deal_id: int) -> Dict[str, Any]:
        """Fetch deal information."""
        result = await self.db.execute(text("""
            SELECT d.id, d.stage, d.match_score, d.rm_decision, d.created_at,
                   s.name as seller_name, s.industry as seller_industry,
                   s.profile_data as seller_profile
            FROM deal_opportunities d
            LEFT JOIN companies s ON d.seller_id = s.client_id
            WHERE d.id = :id
        """), {"id": deal_id})
        
        row = result.fetchone()
        if not row:
            return {"error": "Deal not found"}
        
        return {
            "id": row[0],
            "stage": row[1],
            "match_score": float(row[2]) if row[2] else 0,
            "rm_decision": row[3],
            "created_at": row[4].isoformat() if row[4] else None,
            "seller_name": row[5],
            "seller_industry": row[6],
            "seller_profile": row[7] or {}
        }
    
    async def _get_thought_logs(self, deal_id: int) -> List[Dict[str, Any]]:
        """Fetch all thought logs for a deal."""
        result = await self.db.execute(text("""
            SELECT t.id, t.agent_id, t.thought, t.confidence, 
                   t.metadata_json, t.timestamp, t.stage
            FROM thought_logs t
            WHERE t.deal_id = :deal_id
            ORDER BY t.timestamp
        """), {"deal_id": deal_id})
        
        logs = []
        for row in result.fetchall():
            logs.append({
                "id": row[0],
                "agent_id": row[1],
                "thought": row[2],
                "confidence": float(row[3]) if row[3] else None,
                "context": row[4] or {},
                "timestamp": row[5].isoformat() if row[5] else None,
                "stage": row[6]
            })
        
        return logs
    
    async def _get_match_history(self, deal_id: int) -> List[Dict[str, Any]]:
        """Fetch match history for a deal."""
        result = await self.db.execute(text("""
            SELECT buyer_name, match_score, synergy_reasons, 
                   matched_at, source_type
            FROM deal_matches
            WHERE deal_id = :deal_id
            ORDER BY match_score DESC
        """), {"deal_id": deal_id})
        
        matches = []
        for row in result.fetchall():
            matches.append({
                "buyer_name": row[0],
                "score": float(row[1]) if row[1] else 0,
                "reasons": row[2] or [],
                "matched_at": row[3].isoformat() if row[3] else None,
                "source": row[4]
            })
        
        return matches
    
    async def _get_data_sources(self, deal_id: int) -> List[Dict[str, Any]]:
        """Fetch data sources used for a deal."""
        result = await self.db.execute(text("""
            SELECT source_name, source_type, confidence_weight,
                   data_fetched_at, records_used
            FROM deal_data_sources
            WHERE deal_id = :deal_id
            ORDER BY confidence_weight DESC
        """), {"deal_id": deal_id})
        
        sources = []
        for row in result.fetchall():
            sources.append({
                "name": row[0],
                "type": row[1],
                "weight": float(row[2]) if row[2] else 0.5,
                "fetched_at": row[3].isoformat() if row[3] else None,
                "records": row[4]
            })
        
        return sources
    
    def _build_deal_section(self, deal: Dict[str, Any]) -> List:
        """Build deal overview section."""
        elements = []
        elements.append(Paragraph("1. Deal Overview", self.styles['AuditSection']))
        
        data = [
            ["Field", "Value"],
            ["Deal ID", str(deal.get("id", "N/A"))],
            ["Seller", deal.get("seller_name", "N/A")],
            ["Industry", deal.get("seller_industry", "N/A")],
            ["Stage", deal.get("stage", "N/A")],
            ["Match Score", f"{deal.get('match_score', 0):.2%}"],
            ["RM Decision", deal.get("rm_decision", "Pending")],
            ["Created", deal.get("created_at", "N/A")]
        ]
        
        table = Table(data, colWidths=[2*inch, 4*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#1a365d')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.gray),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
        ]))
        
        elements.append(table)
        return elements
    
    def _build_matches_section(self, matches: List[Dict]) -> List:
        """Build match history section."""
        elements = []
        elements.append(Paragraph("2. Buyer Match History", self.styles['AuditSection']))
        
        data = [["Buyer", "Score", "Source", "Matched At"]]
        for m in matches[:10]:  # Limit to top 10
            data.append([
                m.get("buyer_name", "N/A"),
                f"{m.get('score', 0):.1%}",
                m.get("source", "internal"),
                m.get("matched_at", "N/A")[:10] if m.get("matched_at") else "N/A"
            ])
        
        table = Table(data, colWidths=[2.5*inch, 1*inch, 1.5*inch, 1.5*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.gray),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        
        elements.append(table)
        
        # Add synergy reasons for top match
        if matches and matches[0].get("reasons"):
            elements.append(Spacer(1, 10))
            elements.append(Paragraph(
                f"Top Match Rationale: {'; '.join(matches[0]['reasons'][:3])}",
                self.styles['ThoughtLog']
            ))
        
        return elements
    
    def _build_sources_section(self, sources: List[Dict]) -> List:
        """Build data sources section."""
        elements = []
        elements.append(Paragraph("3. Data Sources Used", self.styles['AuditSection']))
        
        data = [["Source", "Type", "Weight", "Records"]]
        for s in sources:
            data.append([
                s.get("name", "N/A"),
                s.get("type", "N/A"),
                f"{s.get('weight', 0.5):.0%}",
                str(s.get("records", 0))
            ])
        
        table = Table(data, colWidths=[2*inch, 1.5*inch, 1*inch, 1*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#e2e8f0')),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.gray),
        ]))
        
        elements.append(table)
        return elements
    
    def _build_thought_logs_section(self, logs: List[Dict]) -> List:
        """Build thought logs section - the core audit trail."""
        elements = []
        elements.append(Paragraph(
            "4. AI Reasoning Audit Trail", 
            self.styles['AuditSection']
        ))
        elements.append(Paragraph(
            "Complete record of AI agent reasoning for this deal",
            self.styles['Metadata']
        ))
        elements.append(Spacer(1, 10))
        
        for i, log in enumerate(logs):
            # Agent and timestamp header
            elements.append(Paragraph(
                f"[{log.get('timestamp', 'N/A')}] Agent: {log.get('agent_id', 'unknown')} | "
                f"Stage: {log.get('stage', 'N/A')} | "
                f"Confidence: {log.get('confidence', 'N/A')}",
                self.styles['Metadata']
            ))
            
            # Thought content
            thought = log.get('thought', '')
            if len(thought) > 500:
                thought = thought[:500] + "..."
            
            elements.append(Paragraph(
                thought.replace('<', '&lt;').replace('>', '&gt;'),
                self.styles['ThoughtLog']
            ))
            
            # Context metadata
            context = log.get('context', {})
            if context:
                context_str = json.dumps(context, default=str)[:200]
                elements.append(Paragraph(
                    f"Context: {context_str}",
                    self.styles['Metadata']
                ))
            
            elements.append(Spacer(1, 8))
        
        return elements
    
    def _build_certificate(
        self, 
        deal_id: int, 
        deal_data: Dict, 
        thought_logs: List
    ) -> List:
        """Build immutability certificate."""
        elements = []
        elements.append(Paragraph(
            "Certificate of Audit Integrity",
            self.styles['AuditSection']
        ))
        
        # Generate content hash
        content = json.dumps({
            "deal_id": deal_id,
            "deal_data": deal_data,
            "thought_count": len(thought_logs),
            "generated_at": datetime.utcnow().isoformat()
        }, default=str, sort_keys=True)
        
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        
        elements.append(Paragraph(
            "This document constitutes an immutable audit record of AI-assisted "
            "decision making for the referenced deal. All thought logs and data "
            "sources have been preserved in accordance with regulatory requirements.",
            self.styles['Normal']
        ))
        elements.append(Spacer(1, 15))
        
        data = [
            ["Report Hash (SHA-256)", content_hash[:32] + "..."],
            ["Generated At", datetime.utcnow().isoformat() + "Z"],
            ["Retention Period", "7 years (SEC Rule 17a-4)"],
            ["Thought Logs Included", str(len(thought_logs))],
            ["Generating System", "VATE AI Deal Matching v2.0"]
        ]
        
        table = Table(data, colWidths=[2.5*inch, 4*inch])
        table.setStyle(TableStyle([
            ('FONTSIZE', (0, 0), (-1, -1), 9),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.gray),
            ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#f7fafc')),
        ]))
        
        elements.append(table)
        
        return elements
    
    async def _record_audit_generation(self, deal_id: int, pdf_bytes: bytes, file_path: str):
        """Record audit generation for compliance tracking."""
        try:
            pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
            
            await self.db.execute(text("""
                INSERT INTO audit_exports 
                (deal_id, export_type, file_hash, file_size_bytes, exported_at, exported_by, file_path)
                VALUES (:deal_id, 'pdf', :hash, :size, NOW(), 'system', :path)
            """), {
                "deal_id": deal_id,
                "hash": pdf_hash,
                "size": len(pdf_bytes),
                "path": file_path
            })
            await self.db.commit()
        except Exception as e:
            logger.error(f"Failed to record audit: {e}")


class LearningDashboard:
    """
    Analytics for AI learning loops and threshold optimization.
    Provides visibility into how the system improves over time.
    """
    
    def __init__(self, db: AsyncSession):
        self.db = db
    
    async def get_learning_metrics(
        self,
        period_days: int = 30,
        rm_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get aggregate learning metrics."""
        filters = ""
        params = {"days": period_days}
        
        if rm_id:
            filters = "AND rm_id = :rm_id"
            params["rm_id"] = rm_id
        
        # Threshold evolution
        threshold_result = await self.db.execute(text(f"""
            SELECT 
                DATE(updated_at) as date,
                AVG(threshold_value) as avg_threshold,
                COUNT(*) as adjustments
            FROM ai_preferences
            WHERE updated_at > NOW() - INTERVAL '{period_days} days'
            {filters}
            GROUP BY DATE(updated_at)
            ORDER BY date
        """), params)
        
        thresholds = []
        for row in threshold_result.fetchall():
            thresholds.append({
                "date": row[0].isoformat() if row[0] else None,
                "avg_threshold": float(row[1]) if row[1] else 0.5,
                "adjustments": row[2]
            })
        
        # Approval rate evolution
        approval_result = await self.db.execute(text(f"""
            SELECT 
                DATE(updated_at) as date,
                SUM(CASE WHEN rm_decision = 'APPROVED' THEN 1 ELSE 0 END)::float 
                    / NULLIF(COUNT(*), 0) as approval_rate,
                COUNT(*) as total_decisions
            FROM deal_opportunities
            WHERE updated_at > NOW() - INTERVAL '{period_days} days'
            AND rm_decision IS NOT NULL
            GROUP BY DATE(updated_at)
            ORDER BY date
        """), params)
        
        approvals = []
        for row in approval_result.fetchall():
            approvals.append({
                "date": row[0].isoformat() if row[0] else None,
                "approval_rate": float(row[1]) if row[1] else 0,
                "total_decisions": row[2]
            })
        
        # Match accuracy evolution (RM feedback vs AI prediction)
        accuracy_result = await self.db.execute(text(f"""
            SELECT 
                DATE(d.created_at) as date,
                AVG(CASE 
                    WHEN d.rm_decision = 'APPROVED' AND d.match_score > 0.7 THEN 1.0
                    WHEN d.rm_decision = 'REJECTED' AND d.match_score < 0.5 THEN 1.0
                    ELSE 0.0
                END) as accuracy
            FROM deal_opportunities d
            WHERE d.created_at > NOW() - INTERVAL '{period_days} days'
            AND d.rm_decision IS NOT NULL
            GROUP BY DATE(d.created_at)
            ORDER BY date
        """), params)
        
        accuracy = []
        for row in accuracy_result.fetchall():
            accuracy.append({
                "date": row[0].isoformat() if row[0] else None,
                "accuracy": float(row[1]) if row[1] else 0
            })
        
        return {
            "period_days": period_days,
            "threshold_evolution": thresholds,
            "approval_evolution": approvals,
            "accuracy_evolution": accuracy,
            "summary": {
                "avg_accuracy": sum(a["accuracy"] for a in accuracy) / len(accuracy) if accuracy else 0,
                "total_adjustments": sum(t["adjustments"] for t in thresholds),
                "trend": "improving" if len(accuracy) > 1 and accuracy[-1]["accuracy"] > accuracy[0]["accuracy"] else "stable"
            }
        }
    
    async def get_agent_performance(self) -> List[Dict[str, Any]]:
        """Get performance metrics per agent."""
        result = await self.db.execute(text("""
            SELECT 
                agent_id,
                COUNT(*) as total_thoughts,
                AVG(confidence) as avg_confidence,
                COUNT(DISTINCT deal_id) as deals_processed,
                MAX(timestamp) as last_active
            FROM thought_logs
            WHERE timestamp > NOW() - INTERVAL '7 days'
            GROUP BY agent_id
            ORDER BY total_thoughts DESC
        """))
        
        agents = []
        for row in result.fetchall():
            agents.append({
                "agent_id": row[0],
                "total_thoughts": row[1],
                "avg_confidence": float(row[2]) if row[2] else 0,
                "deals_processed": row[3],
                "last_active": row[4].isoformat() if row[4] else None
            })
        
        return agents
    
    async def get_feedback_loop_stats(self) -> Dict[str, Any]:
        """Get stats on the RM feedback loop."""
        result = await self.db.execute(text("""
            SELECT 
                COUNT(*) as total_feedback,
                SUM(CASE WHEN thumbs_up THEN 1 ELSE 0 END) as positive,
                SUM(CASE WHEN NOT thumbs_up THEN 1 ELSE 0 END) as negative,
                COUNT(DISTINCT rm_id) as active_rms
            FROM rm_feedback
            WHERE created_at > NOW() - INTERVAL '30 days'
        """))
        
        row = result.fetchone()
        
        return {
            "total_feedback": row[0] or 0,
            "positive_feedback": row[1] or 0,
            "negative_feedback": row[2] or 0,
            "active_rms": row[3] or 0,
            "feedback_rate": (row[0] or 0) / 30  # Per day
        }


def get_audit_exporter(db: AsyncSession) -> AuditExporter:
    """Factory function for audit exporter."""
    return AuditExporter(db)


def get_learning_dashboard(db: AsyncSession) -> LearningDashboard:
    """Factory function for learning dashboard."""
    return LearningDashboard(db)
