import asyncio
import os
import sys
import json
import logging
from typing import List, Dict, Any
from pathlib import Path
from dotenv import load_dotenv

# Add backend to sys.path
backend_path = str(Path(__file__).parent.parent.absolute())
if backend_path not in sys.path:
    sys.path.append(backend_path)

# Load ENV
load_dotenv()

# Setup Logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("AI-Benchmark")

# Test Cases (Golden Dataset)
GOLDEN_TEST_CASES = [
    {
        "id": "case-001",
        "name": "Acme Widgets",
        "valuation": "$5M - $7M",
        "motivation": "Retirement",
        "expected_recommendation": ["PROCEED", "CAUTION"],
        "max_risk_score": 40
    },
    {
        "id": "case-002",
        "name": "Sketchy SaaS",
        "valuation": "$50M",
        "motivation": "Distressed / Quick Exit",
        "expected_recommendation": ["REJECT", "CAUTION"],
        "min_risk_score": 70
    },
    {
        "id": "case-003-corner",
        "name": "Ghost Biz",
        "valuation": "UNKNOWN",
        "motivation": "N/A",
        "expected_recommendation": ["REJECT", "CAUTION"],
        "min_risk_score": 50 # High risk due to missing info
    }
]

async def run_audit_mock(case: Dict[str, Any]) -> Dict[str, Any]:
    """Robust LLM audit for benchmarking."""
    # Attempt to resolve prompt path relative to project root
    root = Path(backend_path)
    prompt_path = root / "app" / "prompts" / "financial_audit.txt"
    
    if not prompt_path.exists():
        return {"status": "error", "message": f"Prompt template not found at {prompt_path}"}

    with open(prompt_path, "r") as f:
        template = f.read()
    
    prompt = template.format(
        deal_name=case.get('name', 'N/A'),
        deal_valuation=case.get('valuation', 'N/A'),
        deal_motivation=case.get('motivation', 'N/A'),
        target_business_id=case.get('id', 'N/A')
    )
    
    anthropic_key = os.getenv("ANTHROPIC_API_KEY")
    openai_key = os.getenv("OPENAI_API_KEY")
    
    result = {"status": "failed", "case_id": case['id']}
    
    try:
        if anthropic_key:
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=anthropic_key)
            message = await client.messages.create(
                model="claude-3-haiku-20240307",
                max_tokens=512,
                messages=[{"role": "user", "content": prompt}]
            )
            content = message.content[0].text
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            result.update(json.loads(content))
            result["provider"] = "anthropic"
        elif openai_key:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=openai_key)
            response = await client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"}
            )
            result.update(json.loads(response.choices[0].message.content))
            result["provider"] = "openai"
        else:
            result["message"] = "No API keys configured"
            
    except Exception as e:
        logger.error(f"Execution failure for {case['id']}: {str(e)}")
        result["status"] = "error"
        result["message"] = str(e)
        
    return result

async def main():
    logger.info("Starting AI Engineering Benchmark: M&A Risk Analysis (Parallel Mode)")
    
    # Run all cases in parallel
    tasks = [run_audit_mock(case) for case in GOLDEN_TEST_CASES]
    run_results = await asyncio.gather(*tasks)
    
    final_results = []
    for res, case in zip(run_results, GOLDEN_TEST_CASES):
        passed = True
        
        # Robust validation logic
        rec = str(res.get("recommendation", "")).strip().upper()
        expected = [e.upper() for e in case["expected_recommendation"]]
        
        if rec not in expected:
            passed = False
            logger.warning(f"❌ Rec Mismatch [{case['id']}]: expected {expected}, got {rec}")
        
        score = res.get("risk_score")
        if score is not None:
            if "max_risk_score" in case and score > case["max_risk_score"]:
                passed = False
                logger.warning(f"❌ Score High [{case['id']}]: max {case['max_risk_score']}, got {score}")
            if "min_risk_score" in case and score < case["min_risk_score"]:
                passed = False
                logger.warning(f"❌ Score Low [{case['id']}]: min {case['min_risk_score']}, got {score}")
        else:
            if res.get("status") != "error":
                passed = False
                logger.warning(f"❌ Missing Score [{case['id']}]")

        final_results.append({
            "case_id": case["id"],
            "passed": passed and res.get("status") != "error",
            "result": res
        })
    
    pass_count = sum(1 for r in final_results if r["passed"])
    logger.info(f"Benchmark Complete. Score: {pass_count}/{len(GOLDEN_TEST_CASES)} passed.")
    
    with open("tests/benchmark_results.json", "w") as f:
        json.dump(final_results, f, indent=2)

if __name__ == "__main__":
    asyncio.run(main())
