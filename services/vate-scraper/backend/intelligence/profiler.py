import json
import pandas as pd
from datetime import datetime
from typing import Dict, List, Optional, Any
import asyncio
from config import settings
from services.embeddings import get_embedding_provider, EmbeddingProvider
from services.subsystem_logger import get_logger
from services.document_processor import DocumentProcessor
from intelligence.base import BaseVateAgent, AgentIdentity, AutonomyLevel
from gateways.llm_manager import LLMManager
from sqlalchemy.orm import Session

logger = get_logger("intelligence.profiler")

class CompanyProfiler(BaseVateAgent):
    """
    Tier 4 Company Profiler.
    Uses conflict resolution reasoning and transparent thought logging to build
    company intelligence profiles from multiple data sources.
    """
    
    def __init__(self, db: Session, identity: Optional[AgentIdentity] = None, provider: Optional[EmbeddingProvider] = None):
        if not identity:
            identity = AgentIdentity(
                agent_id="PROFILER_V1", 
                supervisor_id="SYSTEM", 
                autonomy_level=AutonomyLevel.AUTONOMOUS
            )
        
        # Initialize LLM Manager
        llm_manager = LLMManager()
        
        # We pass the db to BaseVateAgent for thought logging
        super().__init__(identity, db=db, llm_manager=llm_manager)
        
        self.provider = provider or get_embedding_provider()
        self.doc_processor = DocumentProcessor()

    async def generate_profile(
        self, 
        client_id: str, 
        transactions: Optional[pd.DataFrame] = None, 
        doc_path: Optional[str] = None
    ) -> Dict:
        """Build comprehensive company profile with transparent reasoning"""
        
        await self.log_thought(
            f"Initiating profile generation for client {client_id}",
            metadata={"has_transactions": transactions is not None, "has_doc": bool(doc_path)},
            stage="PLANNING"
        )
        
        intelligence_sources = {}
        
        # 1. Process Transactions
        if transactions is not None and len(transactions) >= 10:
            await self.log_thought("Analyzing transaction history for financial metrics and business context.", stage="EXECUTION")
            metrics = self._calculate_metrics(transactions)
            business_context = await self._classify_business(transactions)
            signals = self._detect_signals(transactions, metrics)
            intelligence_sources["txn"] = {
                "metrics": metrics,
                "context": business_context,
                "signals": signals,
                "source": "TRANSACTIONS"
            }
            
        # 2. Process Document
        if doc_path:
            await self.log_thought(f"Processing business document: {doc_path}", stage="EXECUTION")
            doc_data = await self.doc_processor.process_pdf(doc_path)
            intelligence_sources["doc"] = {**doc_data, "source": "DOCUMENT"}

        if not intelligence_sources:
            await self.log_thought("Failed to generate profile: Insufficient data sources.", stage="ERROR_RECOVERY", confidence=0.0)
            return {'error': 'Insufficient intelligence sources'}
            
        # 3. Merge Intelligence with Conflict Resolution
        merged_profile = await self._merge_sources_with_reasoning(intelligence_sources)
        
        await self.log_thought(
            f"Successfully generated profile for {client_id}",
            metadata={"industry": merged_profile.get('business_context', {}).get('industry')},
            stage="EXECUTION",
            confidence=0.9
        )
        
        return {
            'client_id': client_id,
            'generated_at': datetime.now().isoformat(),
            **merged_profile
        }

    async def _merge_sources_with_reasoning(self, sources: Dict[str, Any]) -> Dict[str, Any]:
        """Synthesize multiple sources using AI conflict resolution when necessary"""
        txn = sources.get("txn", {})
        doc = sources.get("doc", {})
        
        # Check for conflicts in industry/context
        txn_context = txn.get("context", {})
        doc_context = doc # doc_data directly contains industry etc
        
        conflicts = []
        if txn_context.get("industry") and doc_context.get("industry"):
            if txn_context["industry"].lower() != doc_context["industry"].lower():
                conflicts.append({
                    "field": "industry",
                    "txn_value": txn_context["industry"],
                    "doc_value": doc_context["industry"]
                })

        if conflicts:
            await self.log_thought(
                "Detected data discrepancies between Transactions and Documents. Initiating conflict resolution reasoning.",
                metadata={"conflicts": conflicts},
                stage="CONFLICT_RESOLUTION"
            )
            context = await self._resolve_context_conflicts(txn_context, doc_context)
        else:
            # Fallback priority: Document often has better qualitative data
            context = doc if doc and "industry" in doc else txn_context

        metrics = txn.get("metrics", doc.get("financial_highlights", {}))
        signals = txn.get("signals", [])
        
        narrative = await self._generate_final_narrative(metrics, context, signals)
        
        return {
            'metrics': metrics,
            'business_context': context,
            'signals': signals,
            'narrative': narrative,
            'role': self._determine_role(signals, metrics)
        }

    async def _resolve_context_conflicts(self, txn_ctx: Dict, doc_ctx: Dict) -> Dict:
        """LLM-driven conflict resolution between sources"""
        prompt = f"""You are an M&A Analyst Agent resolving contradictory information for a company profile.
        
        SOURCE A (Transactions Analysis): {json.dumps(txn_ctx)}
        SOURCE B (Business Documents): {json.dumps(doc_ctx)}
        
        INSTRUCTIONS:
        1. Compare the industry and business model classifications.
        2. Decide which source is more authoritative (usually Documents for identity, Transactions for activity).
        3. Provide a unified object and your reasoning.
        
        Response JSON Schema:
        {{
            "industry": "string",
            "sector": "string",
            "business_model": "string",
            "reasoning": "string",
            "confidence": 0.0-1.0
        }}
        """
        try:
            res_data = await self.llm_manager.generate(
                prompt=prompt,
                schema={
                    "industry": "string",
                    "sector": "string",
                    "business_model": "string",
                    "reasoning": "string",
                    "confidence": "number"
                }
            )
            
            await self.log_thought(
                f"Resolved industry conflict: {res_data.get('reasoning')}",
                metadata={"resolution": res_data},
                stage="CONFLICT_RESOLUTION",
                confidence=res_data.get('confidence', 0.8)
            )
            return res_data
        except Exception as e:
            logger.error(f"Conflict resolution failed: {e}")
            return doc_ctx if doc_ctx else txn_ctx

    async def _generate_final_narrative(self, metrics: Any, context: Any, signals: List[Any]) -> str:
        """AI Narrative synthesis from all sources"""
        prompt = f"""Write a professional 2-sentence investment assessment.
        Industry: {context.get('industry', 'Unknown')}
        Revenue: ${metrics.get('annual_revenue', 0):,.0f}
        Key Signals: {', '.join([s['name'] for s in signals]) if signals else 'Stable operations'}
        Reasoning Context: {context.get('reasoning', 'Standard data merge')}
        """
        try:
            return await self.llm_manager.generate(prompt=prompt)
        except:
            return "Assessment pending further intelligence verification."

    def _calculate_metrics(self, df: pd.DataFrame) -> Dict:
        """Calculate basic financial health metrics"""
        df['date'] = pd.to_datetime(df['date'])
        df['month'] = df['date'].dt.to_period('M')
        
        monthly_inflows = df[df['amount'] > 0].groupby('month')['amount'].sum()
        annual_revenue = monthly_inflows.tail(12).sum() if not monthly_inflows.empty else 0
        avg_balance = df['balance'].tail(90).mean()
        
        yoy_growth = 0
        if len(monthly_inflows) >= 12:
            recent_tot = monthly_inflows.tail(6).sum()
            prior_tot = monthly_inflows.iloc[-12:-6].sum()
            if prior_tot > 0:
                yoy_growth = (recent_tot / prior_tot) - 1
                
        return {
            'annual_revenue': float(annual_revenue),
            'yoy_growth': float(yoy_growth),
            'avg_balance_90d': float(avg_balance),
            'monthly_txn_count': len(df) / (len(df['month'].unique()) or 1)
        }
    
    async def _classify_business(self, df: pd.DataFrame) -> Dict:
        """Use AI to infer business type from transaction descriptions"""
        sample_txns = df.tail(30)['description'].tolist()
        
        prompt = f"""Analyze these business transactions and determine industry, sector, and business model.
        Respond ONLY in JSON.
        Samples: {' | '.join([str(t) for t in sample_txns])}
        """
        try:
            return await self.llm_manager.generate(prompt=prompt, schema={"type": "json"})
        except:
            return {"industry": "Unknown", "sector": "Unknown", "business_model": "Unknown"}

    def _detect_signals(self, df: pd.DataFrame, metrics: Dict) -> List[Dict]:
        """Detect distress or growth signals"""
        signals = []
        if metrics.get('yoy_growth', 0) < -0.2:
            signals.append({'type': 'DISTRESS', 'name': 'Revenue Decline'})
        elif metrics.get('yoy_growth', 0) > 0.3:
            signals.append({'type': 'GROWTH', 'name': 'High Growth'})
        
        if metrics.get('avg_balance_90d', 0) > 500000:
            signals.append({'type': 'LIQUIDITY', 'name': 'High Cash Position'})
            
        return signals

    def _determine_role(self, signals: List[Dict], metrics: Dict) -> str:
        roles = [s['type'] for s in signals]
        if 'DISTRESS' in roles: return 'SELLER'
        if 'LIQUIDITY' in roles and metrics.get('annual_revenue', 0) > 1000000: return 'BUYER'
        return 'NEUTRAL'
