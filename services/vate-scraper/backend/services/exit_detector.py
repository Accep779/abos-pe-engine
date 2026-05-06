import logging
import json
from datetime import datetime, timedelta
from decimal import Decimal
from sqlalchemy import func, select, or_
from typing import Dict, Any, List, Optional
from config import settings
import httpx

from models import Company, TransactionRaw
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from intelligence.profiler import CompanyProfiler

logger = logging.getLogger(__name__)

class ExitSignalDetector(BaseVateAgent):
    """
    Tier 4 Exit Signal Detector.
    Analyzes transaction patterns and autonomously triggers Inquiry Loops
    via the CompanyProfiler when signals are ambiguous.
    """
    
    def __init__(self, db, identity: Optional[AgentIdentity] = None):
        if not identity:
            identity = AgentIdentity(
                agent_id="DETECTOR_V1", 
                supervisor_id="SYSTEM", 
                autonomy_level=AutonomyLevel.AUTONOMOUS
            )
        super().__init__(identity, db=db)
        self.client = httpx.AsyncClient(timeout=60.0)
        
    async def scan_company(self, company: Company) -> Dict[str, Any]:
        """Scan with adaptive inquiry when signals are ambiguous"""
        
        await self.log_thought(
            f"Starting exit signal scan for {company.name}",
            metadata={"company_id": str(company.client_id)},
            stage="PLANNING"
        )
        
        signals_detected = []
        
        # 1. Cash Accumulation Check
        cash_signal = await self._check_cash_accumulation(company)
        if cash_signal:
            signals_detected.append(cash_signal)
            
        # 2. Revenue Trend Check
        rev_signal = await self._check_revenue_trend(company)
        if rev_signal:
            signals_detected.append(rev_signal)
            
        # 3. Payroll Reduction Check (Ambiguity Handling)
        payroll_signal = await self._check_payroll_changes(company)
        if payroll_signal:
            signals_detected.append(payroll_signal)

        # 4. Generic Inquiry Loop for ALL Ambiguous Signals
        # Iterate through copy to allow modification
        for i, signal in enumerate(list(signals_detected)):
            if signal.get('confidence', 1.0) < 0.7:
                await self.log_thought(
                    f"Ambiguous signal detected ({signal['type']}). Initiating Inquiry Loop (Autonomous Re-Profiling).",
                    metadata={"signal": signal},
                    stage="EXECUTION"
                )
                
                # Autonomously trigger deeper profiling
                profiler = CompanyProfiler(db=self.db)
                # doc_path is optional on Company model
                doc_path = getattr(company, 'latest_document_path', None)
                enriched_profile = await profiler.generate_profile(company.client_id, doc_path=doc_path)
                
                # Re-evaluate with enriched context
                updated_signal = await self._recheck_signal_with_context(company, enriched_profile, signal)
                
                # Update in place
                signals_detected[i] = updated_signal
                
                await self.log_thought(
                    f"Inquiry Loop resolved for {signal['type']}.",
                    metadata={"resolved_signal": updated_signal},
                    stage="EXECUTION",
                    confidence=updated_signal.get('confidence', 0.9)
                )
            
        # Calculate exit probability
        total_score = sum(s["score"] for s in signals_detected)
        exit_probability = min(total_score / 100, 0.95)
        
        result = {
            "company_id": company.client_id,
            "company_name": company.name,
            "signals_detected": signals_detected,
            "exit_probability": exit_probability,
            "recommended_action": self._determine_action(exit_probability)
        }
        
        await self.log_thought(
            f"Exit scan complete: {exit_probability*100:.0f}% probability.",
            metadata={"result": result},
            stage="EXECUTION",
            confidence=0.85
        )
        
        return result

    async def _check_cash_accumulation(self, company: Company) -> Optional[Dict]:
        """Detects if company is stockpiling cash"""
        six_months_ago = datetime.utcnow() - timedelta(days=180)
        stmt = select(
            func.date_trunc('month', TransactionRaw.date).label('month'),
            func.sum(TransactionRaw.amount).label('total_inflow')
        ).filter(
            TransactionRaw.client_id == company.client_id,
            TransactionRaw.date >= six_months_ago,
            TransactionRaw.amount > 0
        ).group_by('month').order_by('month')
        
        db_res = await self.db.execute(stmt)
        results = db_res.all()
        
        if len(results) < 4: return None
        inflows = [float(r.total_inflow) for r in results]
        avg_early = sum(inflows[:2]) / 2
        avg_recent = sum(inflows[-2:]) / 2
        
        if avg_recent > avg_early * 1.5: 
            return {
                "type": "CASH_ACCUMULATION",
                "score": 35,
                "details": f"Inflow growth: {((avg_recent/avg_early)-1)*100:.0f}%"
            }
        return None

    async def _check_revenue_trend(self, company: Company) -> Optional[Dict]:
        # Placeholder for complex trend analysis
        return None

    async def _check_payroll_changes(self, company: Company) -> Optional[Dict]:
        """Detects drops in payroll expenses using keyword matching"""
        six_months_ago = datetime.utcnow() - timedelta(days=180)
        
        # Standard payroll keywords
        keywords = ['payroll', 'salary', 'gusto', 'adp', 'paychex', 'workday', 'intuit payroll', 'wages']
        pattern = "%" + "%".join(keywords) + "%" # Not optimal for OR, used ilike below
        
        # Build keyword filter
        keyword_filters = [TransactionRaw.description.ilike(f"%{k}%") for k in keywords]
        
        stmt = select(
            func.date_trunc('month', TransactionRaw.date).label('month'),
            func.sum(TransactionRaw.amount).label('total_outflow'),
            func.count(TransactionRaw.id).label('txn_count')
        ).filter(
            TransactionRaw.client_id == company.client_id,
            TransactionRaw.date >= six_months_ago,
            TransactionRaw.amount < 0, # Outflows
            or_(*keyword_filters)
        ).group_by('month').order_by('month')
        
        db_res = await self.db.execute(stmt)
        results = db_res.all()
        
        if not results:
            return None
            
        # Ambiguity detection: Sparse data
        total_payroll_txns = sum(r.txn_count for r in results)
        if total_payroll_txns < 5:
             return {
                "type": "PAYROLL_REDUCTION",
                "score": 0,
                "confidence": 0.3, # Low confidence triggers Inquiry Loop
                "details": "Insufficient payroll data to determine trend."
            }
            
        if len(results) < 3:
            return None # Not enough history
            
        outflows = [abs(float(r.total_outflow)) for r in results]
        
        # Simple Logic: Compare last month to 3-month avg
        recent = outflows[-1]
        historical_avg = sum(outflows[:-1]) / len(outflows[:-1])
        
        if historical_avg > 0 and recent < historical_avg * 0.8: # 20% drop
            drop_pct = (1 - (recent / historical_avg)) * 100
            score = min(25 + int(drop_pct / 2), 50) # Cap at 50
            
            return {
                "type": "PAYROLL_REDUCTION",
                "score": score,
                "confidence": 0.8,
                "details": f"Payroll dropped by {drop_pct:.1f}% vs average."
            }
            
        return None

    async def _recheck_signal_with_context(self, company: Company, profile: Dict, original: Dict) -> Dict:
        """LLM-driven re-evaluation using enriched profile context"""
        prompt = f"Given this new company profile: {json.dumps(profile)}, re-evaluate the '{original['type']}' signal: {json.dumps(original)}."
        try:
            response = await self.client.post(
                f"{settings.OLLAMA_URL}/api/generate",
                json={"model": settings.OLLAMA_MODEL, "prompt": prompt, "stream": False, "format": "json"}
            )
            res_data = json.loads(response.json()['response'])
            return {**original, "details": res_data.get('reasoning'), "confidence": 0.9, "score": res_data.get('final_score', original.get('score'))}
        except:
            return original

    def _determine_action(self, prob: float) -> str:
        if prob >= 0.6: return "CONTACT_IMMEDIATELY"
        if prob >= 0.4: return "MONITOR_CLOSELY"
        return "ROUTINE_CHECK"
