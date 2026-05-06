from typing import Dict, Any, List
import json
import logging
from shared.py.audit_agents.base_agent import BaseSpecialistAgent
from shared.py.audit_agents.types import AuditConfig, AuditFinding, LLMClient
from .prompts.financial_audit import SYSTEM_PROMPT, build_audit_prompt

class FinancialSpecialistAgent(BaseSpecialistAgent):
    """
    Specialized Agent for PE Financial Audit.
    Focuses on EBITDA, margins, and anomaly detection in OPEX/CAPEX.
    Now inherits from the shared BaseSpecialistAgent and uses DI for LLM.
    """

    def __init__(self, llm_client: LLMClient, config: AuditConfig = None):
        if config is None:
            config = AuditConfig(
                agent_name="FinancialAuditor",
                system_prompt=SYSTEM_PROMPT,
                risk_weight=1.5  # Financial risk is heavily weighted in PE
            )
        super().__init__(config=config, llm_client=llm_client)

    async def _run_reasoning_loop(self, context: Dict[str, Any]) -> AuditFinding:
        target_id = context.get("target_id")
        objective = context.get("objective", f"Analyze Target {target_id} for financial viability and valuation accuracy.")
        deal_data = context.get("deal_data", {})
        human_patterns = context.get("human_patterns", [])

        self.logger.info(f"Agent {self.config.agent_name} auditing Target {target_id}")

        # 1. Build Adaptive Prompt using shared prompt utility
        prompt = build_audit_prompt(deal_data, objective, human_patterns)

        # 2. Call LLM through shared protocol (never direct SDK imports)
        try:
            findings = await self._call_llm_json(prompt)
            
            return AuditFinding(
                agent_name=self.config.agent_name,
                risk_score=float(findings.get("risk_score", 50)),
                confidence=0.85, # Base confidence for LLM results
                summary=findings.get("summary", "No summary provided by agent."),
                flags=findings.get("risk_factors", []),
                raw_reasoning=json.dumps(findings)
            )
        except Exception as e:
            self.logger.error(f"Financial reasoning loop failed: {e}")
            raise # Let base class handle fallback based on strategy
