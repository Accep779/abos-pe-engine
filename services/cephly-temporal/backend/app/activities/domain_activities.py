"""
Temporal Activities specifically for Domain Workers.
Each activity instantiates and runs the specialized agent.
"""

from temporalio import activity
from typing import Dict, Any
from app.agents.financial_agent import FinancialSpecialistAgent
from app.agents.legal_agent import LegalSpecialistAgent

@activity.defn
async def run_financial_audit_activity(context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes the FinancialSpecialistAgent.
    """
    agent = FinancialSpecialistAgent()
    result = await agent._run_reasoning_loop(context)
    return result

@activity.defn
async def run_legal_review_activity(context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Executes the LegalSpecialistAgent.
    """
    agent = LegalSpecialistAgent()
    result = await agent._run_reasoning_loop(context)
    return result
