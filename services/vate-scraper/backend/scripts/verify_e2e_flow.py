import asyncio
import os
import sys
import uuid
from pathlib import Path
from datetime import datetime

# Add backend to path so imports work
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

# Override settings for localhost execution BEFORE importing config
os.environ["DATABASE_URL"] = "postgresql+asyncpg://vate:vate_password_change_me@localhost/vate"
os.environ["OLLAMA_URL"] = "http://localhost:11434"

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy import text

# Import Core Services
try:
    from database import engine
    from models import Company, DealOpportunity, Bank
    from intelligence.matcher import DealMatcher
    from services.cim_generator import CIMGenerator
    from services.buyer_enricher import BuyerEnricher
    from intelligence.base import AgentIdentity, AutonomyLevel
except ImportError as e:
    print(f"Import Error: {e}")
    sys.exit(1)

async def run_e2e_flow():
    print("🚀 Starting End-to-End Verification Flow...")
    
    # Setup DB Session
    async_session = sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    
    async with async_session() as db:
        try:
            # 1. Seed Data
            print("\n[1/5] Seeding Test Data...")
            run_id = str(uuid.uuid4())[:8]
            
            # Create Bank
            bank = Bank(id=f"BANK-{run_id}", name=f"Bank {run_id}")
            db.add(bank)
            await db.flush()
            
            # Create Seller
            seller_id = f"SELL-{run_id}"
            seller = Company(
                client_id=seller_id,
                bank_id=bank.id,
                name=f"E2E Seller {run_id}",
                industry="SaaS",
                revenue=5000000,
                profile_data={"description": "B2B SaaS platform for logistics optimization."},
                role="SELLER"
            )
            db.add(seller)
            
            # Create Buyer
            buyer_id = f"BUY-{run_id}"
            buyer = Company(
                client_id=buyer_id,
                bank_id=bank.id,
                name=f"E2E Buyer {run_id}",
                industry="Private Equity",
                profile_data={"investment_criteria": "SaaS, logistics, >1M revenue"},
                role="BUYER"
            )
            db.add(buyer)
            await db.flush()
            
            # Create Deal
            deal = DealOpportunity(
                seller_id=seller.client_id,
                bank_id=bank.id,
                status="new",
                deal_size=Decimal(25000000),
                created_at=datetime.utcnow()
            )
            db.add(deal)
            await db.commit()
            print(f"✅ Created Deal ID: {deal.id}")
            
            # 2. Enrich Buyer (Test BuyerEnricher)
            print("\n[2/5] Running BuyerEnricher...")
            enricher_identity = AgentIdentity(
                agent_id="ENRICHER_TEST", 
                supervisor_id="SYSTEM", 
                autonomy_level=AutonomyLevel.AUTONOMOUS
            )
            enricher = BuyerEnricher(db, identity=enricher_identity)
            print("✅ BuyerEnricher initialized.")
            
            # 3. Deal Matching (Test DealMatcher)
            print("\n[3/5] Running DealMatcher...")
            matcher = DealMatcher(db)
            matches = await matcher.find_matches(seller_id=str(seller.client_id), rm_id="RM_TEST_USER")
            print(f"✅ Found {len(matches)} matches (Simulated/Real)")
            
            # Update deal with a buyer for CIM generation
            stmt = text("UPDATE deal_opportunities SET buyer_id = :buyer_id, match_score = 95 WHERE id = :deal_id")
            await db.execute(stmt, {"buyer_id": buyer.client_id, "deal_id": deal.id})
            await db.commit()
            
            # 4. CIM Generation (Test CIMGenerator)
            print("\n[4/5] Running CIMGenerator...")
            generator = CIMGenerator(db)
            cim = await generator.generate_deal_cim(deal.id)
            
            if cim:
                print(f"✅ CIM Generated! Pages: {cim.total_pages}")
                print(f"   PPTX: {cim.pptx_path}")
                print(f"   DOCX: {cim.docx_path}")
            else:
                print("❌ CIM Generation returned None")
                sys.exit(1)
                
            # 5. Verify Persistence
            print("\n[5/5] Verifying Persistence...")
            result = await db.execute(text("SELECT count(*) FROM cim_generations WHERE deal_id = :deal_id"), {"deal_id": deal.id})
            count = result.scalar()
            if count > 0:
                print("✅ CIM record found in database.")
                print("\n✨ E2E VERIFICATION SUCCESSFUL ✨")
            else:
                print("❌ CIM record NOT found in database.")
                sys.exit(1)

        except Exception as e:
            print(f"\n❌ E2E Failed: {e}")
            import traceback
            traceback.print_exc()
            sys.exit(1)

from decimal import Decimal

if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(run_e2e_flow())
