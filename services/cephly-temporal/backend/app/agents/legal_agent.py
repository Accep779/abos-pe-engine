from typing import Dict, Any, List
import json
import logging
from shared.py.audit_agents.base_agent import BaseSpecialistAgent
from shared.py.audit_agents.types import AuditConfig, AuditFinding, LLMClient
from .prompts.legal_audit import SYSTEM_PROMPT, build_legal_audit_prompt

class LegalSpecialistAgent(BaseSpecialistAgent):
    """
    Specialized Agent for PE Legal Due Diligence.
    Focuses on NDA compliance, contract risks, and regulatory alignment.
    Now inherits from the shared BaseSpecialistAgent and uses DI for LLM.
    """

    def __init__(self, llm_client: LLMClient, config: AuditConfig = None):
        if config is None:
            config = AuditConfig(
                agent_name="LegalDelegate",
                system_prompt=SYSTEM_PROMPT,
                risk_weight=1.0
            )
        super().__init__(config=config, llm_client=llm_client)

    async def _run_reasoning_loop(self, context: Dict[str, Any]) -> AuditFinding:
        target_id = context.get("target_id")
        objective = context.get("objective", f"Analyze Target {target_id} for legal standing.")
        deal_data = context.get("deal_data", {})
        financial_audit = context.get("primary_audit") # Key used by run_cross_examination

        self.logger.info(f"Agent {self.config.agent_name} auditing Target {target_id}")

        # 1. Build Adaptive Prompt using shared prompt utility
        prompt = build_legal_audit_prompt(deal_data, objective, financial_audit)

        # 2. Call LLM through shared protocol
        try:
            findings = await self._call_llm_json(prompt)
            
            return AuditFinding(
                agent_name=self.config.agent_name,
                risk_score=float(findings.get("risk_score", 30)),
                confidence=0.80,
                summary=findings.get("summary", "No summary provided by agent."),
                flags=findings.get("critical_clauses", []),
                raw_reasoning=json.dumps(findings)
            )
        except Exception as e:
            self.logger.error(f"Legal reasoning loop failed: {e}")
            raise
