import os
import sys
import re
from pathlib import Path

def audit_file(file_path):
    """Audit a single file for AI-Workflow patterns."""
    content = ""
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()
    
    issues = []
    
    # 1. PII Scrubbing check (Pattern matching for email/phone)
    if re.search(r'[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+', content):
        if "_scrub_params" not in content and "email" in content.lower():
            issues.append("⚠️ Potential PII leakage: Found email-like pattern without scrubbing.")

    # 2. RS256/Security check
    if "HS256" in content and "/api/" in content:
        issues.append("🔴 Security Warning: HS256 detected in API route. Use RS256 for cross-service auth.")

    # 3. Durable Workflow Check
    if "async" in content and "temporal" in content.lower():
        if "retry_policy" not in content:
            issues.append("ℹ️ Workflow Optimization: Temporal activity missing explicit retry_policy.")

    return issues

def main():
    print("🤖 Running AI Workflow Sanity Audit...")
    root = Path("../..").absolute() # Assuming run from tools/ai-automation
    
    critical_found = False
    for path in root.rglob("*.py"):
        if "venv" in str(path) or ".gemini" in str(path):
            continue
            
        issues = audit_file(path)
        if issues:
            print(f"\n[{path.relative_to(root)}]")
            for issue in issues:
                print(f"  {issue}")
                if "🔴" in issue:
                    critical_found = True
                    
    if critical_found:
        print("\n❌ Audit failed with critical security issues.")
        sys.exit(1)
    else:
        print("\n✅ Audit passed (with warnings).")
        sys.exit(0)

if __name__ == "__main__":
    main()
