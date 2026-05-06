import asyncio
import os
import sys
from pathlib import Path
from sqlalchemy import select

# Add backend to path
backend_path = Path(__file__).parent.parent
sys.path.append(str(backend_path))

# Ensure env vars are set for local execution if needed
# Ensure env vars are set for local execution if needed
os.environ["DATABASE_URL"] = "postgresql+asyncpg://vate:vate_password_change_me@127.0.0.1/vate"
print(f"DEBUG: Enforced DATABASE_URL: {os.environ['DATABASE_URL']}")

if not os.getenv("OLLAMA_URL"):
    os.environ["OLLAMA_URL"] = "http://localhost:11434"

try:
    from database import async_session_maker
    from models import ExternalBuyer
    # from services.buyer_enricher import BuyerEnricher # Removed to avoid deps
except ImportError as e:
    print(f"Import Error: {e}")
    sys.exit(1)

CURATED_BUYERS = [
    {
        "name": "Vista Equity Partners",
        "investment_thesis": "Enterprise software companies with recurring revenue, strong unit economics, and path to market leadership",
        "min_revenue": 50000000, # $50M
        "max_revenue": 5000000000, # $5B
        "target_industries": "B2B SaaS, Enterprise Software, Fintech",
        "contact_email": "deals@vistaequitypartners.com",
        "website": "https://www.vistaequitypartners.com",
        "buyer_type": "PE_FIRM"
    },
    {
        "name": "Thoma Bravo",
        "investment_thesis": "Software and technology-enabled services businesses with defensible market positions",
        "min_revenue": 50000000,
        "max_revenue": 10000000000,
        "target_industries": "Cybersecurity, Application Software, Infrastructure Software",
        "contact_email": "opportunities@thomabravo.com",
        "website": "https://www.thomabravo.com",
        "buyer_type": "PE_FIRM"
    },
    {
        "name": "Insight Partners",
        "investment_thesis": "High-growth software/internet companies at any stage (ScaleUp focus)",
        "min_revenue": 10000000,
        "max_revenue": 1000000000,
        "target_industries": "Software, Internet, Data",
        "contact_email": "dealteam@insightpartners.com",
        "website": "https://www.insightpartners.com",
        "buyer_type": "PE_FIRM"
    },
    {
        "name": "Summit Partners",
        "investment_thesis": "Profitable, growth-stage technology and healthcare companies",
        "min_revenue": 20000000,
        "max_revenue": 500000000,
        "target_industries": "Technology, Healthcare, Life Sciences",
        "contact_email": "deals@summitpartners.com",
        "website": "https://www.summitpartners.com",
        "buyer_type": "PE_FIRM"
    },
    {
        "name": "TA Associates",
        "investment_thesis": "Profitable growth companies in technology, healthcare, and financial services",
        "min_revenue": 30000000,
        "max_revenue": 600000000,
        "target_industries": "Technology, Fintech, Healthcare",
        "contact_email": "proposals@ta.com",
        "website": "https://www.ta.com",
        "buyer_type": "PE_FIRM"
    }
    # Add 45 more for production...
]

async def seed_buyer_database():
    """
    Manually curate top PE firms for MVP.
    """
    print("🌱 Seeding Buyer Database...")
    
    # Initialize services
    # enricher = BuyerEnricher() # Not needed for simple seeding
    from services.embeddings import get_embedding_provider
    provider = get_embedding_provider()
    
    async with async_session_maker() as db:
        for buyer_data in CURATED_BUYERS:
            # Check if exists
            result = await db.execute(select(ExternalBuyer).where(ExternalBuyer.name == buyer_data['name']))
            existing = result.scalars().first()
            if existing:
                print(f"Skipping {buyer_data['name']} (Already exists)")
                continue

            print(f"Processing {buyer_data['name']}...")
            
            # Generate embedding
            thesis_embedding = await provider.embed_query(buyer_data['investment_thesis'])
            
            new_buyer = ExternalBuyer(
                name=buyer_data['name'],
                buyer_type=buyer_data['buyer_type'],
                investment_thesis=buyer_data['investment_thesis'],
                investment_thesis_embedding=thesis_embedding, # Assign embedding
                min_revenue=buyer_data['min_revenue'],
                max_revenue=buyer_data['max_revenue'],
                target_industries=buyer_data['target_industries'],
                contact_email=buyer_data['contact_email'],
                website=buyer_data['website'],
                enrichment_confidence=1.0 # Manual curation
            )
            
            db.add(new_buyer)
            print(f"✅ Added {buyer_data['name']}")
        
        await db.commit()
        
        # --- Seed Admin User & Org ---
        from models import User, Organization
        
        # Check/Create Admin Org
        result = await db.execute(select(Organization).where(Organization.name == "Vate Admin Org"))
        admin_org = result.scalars().first()
        if not admin_org:
            print("Creating Admin Organization...")
            admin_org = Organization(name="Vate Admin Org", plan="enterprise")
            db.add(admin_org)
            await db.commit()
            print("✅ Admin Organization Created")
        
        # Check/Create Admin User
        admin_email = "admin@vate.ai"
        result = await db.execute(select(User).where(User.email == admin_email))
        admin_user = result.scalars().first()
        if not admin_user:
            print("Creating Admin User...")
            admin_user = User(
                id="user_admin_000",
                email=admin_email,
                name="System Admin",
                organization_id=admin_org.id,
                role="admin",
                companies_remaining=999999
            )
            db.add(admin_user)
            await db.commit()
            print("✅ Admin User Created (admin@vate.ai)")
        else:
            print("Skipping Admin User (Already exists)")

    print("\n✅ Seeding Complete")

if __name__ == "__main__":
    asyncio.run(seed_buyer_database())
