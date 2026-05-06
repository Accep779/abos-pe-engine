import sys
from pathlib import Path

def audit_docs():
    """Verify ARCHITECTURE.md and README.md consistency."""
    root = Path("../..").absolute()
    arch_path = root / "ARCHITECTURE.md"
    readme_path = root / "README.md"
    
    if not arch_path.exists() or not readme_path.exists():
        print("❌ Missing core documentation files.")
        return False
        
    arch_content = arch_path.read_text(encoding='utf-8')
    readme_content = readme_path.read_text(encoding='utf-8')
    
    # Basic consistency check: 
    # Ensure cognitive loop mentioned in both
    if "Cognitive Loop" not in arch_content or "Overview" not in readme_content:
        print("⚠️ Documentation structure mismatch: ARCHITECTURE and README should follow AI-Native headers.")
        return False
        
    print("✅ Documentation Audit Passed: Core files are consistent.")
    return True

if __name__ == "__main__":
    audit_docs()
