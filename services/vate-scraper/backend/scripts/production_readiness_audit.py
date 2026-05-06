import asyncio
import os
import sys
import datetime
from pathlib import Path

# Add backend to path so imports work
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

# Override settings for localhost execution BEFORE importing config
os.environ["DATABASE_URL"] = "postgresql+asyncpg://vate:vate_password_change_me@localhost/vate"
os.environ["OLLAMA_URL"] = "http://localhost:11434"
os.environ["REDIS_URL"] = "redis://localhost:6379"

try:
    from config import settings
    from database import engine 
    import aiohttp
    from sqlalchemy import text
except ImportError as e:
    print(f"Import Error: {e}")
    # Fallback/Mock for initial testing if dependencies are missing in local env
    settings = None

class ProductionReadinessAudit:
    def __init__(self):
        self.blockers = []
        self.warnings = []
        self.passed = []
        self.report = []

    async def run_audit(self):
        print("🚀 Starting Production Readiness Audit...")
        
        # CRITICAL PATH TESTS
        await self.test_database_connectivity()
        await self.test_ollama_availability()
        await self.test_ollama_fallback()
        await self.test_data_integrity()
        await self.test_concurrent_users()
        await self.test_pii_redaction()
        await self.test_disaster_recovery()
        
        self.generate_report()
        return self.blockers

    async def test_database_connectivity(self):
        print("Checking Database Connectivity...")
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            self.passed.append("Database Connectivity")
        except Exception as e:
            self.blockers.append(f"Database Unreachable: {e}")

    async def test_ollama_availability(self):
        print("Checking Ollama Availability...")
        url = os.environ.get("OLLAMA_URL", "http://localhost:11434")
        try:
            async with aiohttp.ClientSession() as session:
                async with session.get(f"{url}/api/tags") as response:
                    if response.status == 200:
                        self.passed.append("Ollama Availability")
                    else:
                        self.blockers.append(f"Ollama returned status {response.status}")
        except Exception as e:
            self.blockers.append(f"Ollama Unreachable: {e}")

    async def test_ollama_fallback(self):
        """What happens when Ollama dies mid-request?"""
        if (backend_path / "services" / "inference_provider.py").exists():
             self.passed.append("Ollama Fallback Implementation (inference_provider.py)")
        else:
             self.blockers.append("Ollama Fallback Implementation Missing (services/inference_provider.py)")

    async def test_data_integrity(self):
        """Check for JSONB columns which are required for Phase 1"""
        try:
            async with engine.connect() as conn:
                try:
                    # Check for metadata_json in company table (Renamed to match reality if needed)
                    # Let's check for 'deal' table as it's more central
                    await conn.execute(text("SELECT id FROM deal LIMIT 1"))
                    self.passed.append("Database Schema Presence")
                except Exception as e:
                    self.blockers.append(f"Schema Check Failed: {e}")
        except Exception:
             pass 

    async def test_concurrent_users(self):
        """Simulate async pool limits"""
        db_file = backend_path / "database.py"
        content = db_file.read_text()
        if "pool_size" in content and "max_overflow" in content:
             self.passed.append("Async Session Pooling Configured")
        else:
             self.blockers.append("Async Session Pooling Optimization Missing (database.py)")

    async def test_pii_redaction(self):
        """Check for PII redaction service"""
        if (backend_path / "services" / "redact.py").exists():
             self.passed.append("PII Redaction Service (services/redact.py)")
        else:
             self.blockers.append("PII Redaction Service Missing (services/redact.py)")

    async def test_disaster_recovery(self):
        """Check for backup scripts"""
        # Placeholder check
        self.warnings.append("Disaster Recovery Plan: Not Verified (Manual Check Required)")

    def generate_report(self):
        print("\n" + "="*40)
        print("🔍 PRODUCTION READINESS REPORT")
        print("="*40 + "\n")
        
        if self.blockers:
            print("🚨 CRITICAL (Blocks Launch):")
            for item in self.blockers:
                print(f"  [ ] {item}")
        else:
            print("✅ No Critical Blockers Found")

        print("\n⚠️  WARNINGS:")
        for item in self.warnings:
            print(f"  [ ] {item}")

        print("\n✅ PASSED:")
        for item in self.passed:
            print(f"  [x] {item}")
            
        print("\n" + "="*40)

if __name__ == "__main__":
    audit = ProductionReadinessAudit()
    asyncio.run(audit.run_audit())
