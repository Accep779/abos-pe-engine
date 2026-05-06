import asyncio
import os
import json
from agents.legal_agent import LegalSpecialistAgent
from agents.financial_agent import FinancialSpecialistAgent

async def test_cloud_ollama():
    # Explicitly set environment for the test
    os.environ["PRIMARY_LLM_PROVIDER"] = "ollama"
    os.environ["OLLAMA_URL"] = "http://localhost:11435"
    os.environ["OLLAMA_MODEL_LEGAL"] = "minimax-m2.5:cloud"
    os.environ["OLLAMA_MODEL_FINANCIAL"] = "minimax-m2.5:cloud"
    os.environ["OLLAMA_MODEL_GENERAL"] = "glm-5:cloud"
    
    print(f"--- Environment Config ---")
    print(f"PRIMARY_LLM_PROVIDER: {os.getenv('PRIMARY_LLM_PROVIDER')}")
    print(f"OLLAMA_URL: {os.getenv('OLLAMA_URL')}")
    print(f"OLLAMA_MODEL_LEGAL: {os.getenv('OLLAMA_MODEL_LEGAL')}")
    print(f"OLLAMA_MODEL_FINANCIAL: {os.getenv('OLLAMA_MODEL_FINANCIAL')}")
    
    # 1. Test Legal Agent (Llama 3.3)
    legal_agent = LegalSpecialistAgent()
    print(f"\nTesting {legal_agent.agent_name} (Specialist: Legal)...")
    legal_context = {
        "target_id": "cloud-legal-001",
        "objective": "Review the NDA for change-of-control risks."
    }
    try:
        legal_result = await legal_agent._run_reasoning_loop(legal_context)
        print(f"Result: {json.dumps(legal_result['findings'], indent=2)}")
    except Exception as e:
        print(f"Legal Test Failed: {e}")

    # 2. Test Financial Agent (Qwen 2.5-Math / 72B)
    fin_agent = FinancialSpecialistAgent()
    print(f"\nTesting {fin_agent.agent_name} (Specialist: Financial)...")
    fin_context = {
        "target_id": "cloud-fin-001",
        "objective": "Calculate EBITDA margin: Revenue $1M, OPEX $600k, CAPEX $100k."
    }
    try:
        fin_result = await fin_agent._run_reasoning_loop(fin_context)
        print(f"Result: {json.dumps(fin_result['findings'], indent=2)}")
    except Exception as e:
        print(f"Financial Test Failed: {e}")

if __name__ == "__main__":
    asyncio.run(test_cloud_ollama())
