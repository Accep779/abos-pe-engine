import asyncio
import sys
import os

# Add backend to path
sys.path.append(os.getcwd())

from database import async_session_maker
from models import ExternalBuyer
from services.embeddings import get_embedding_provider
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

EXTERNAL_BUYERS_DATA = [
    {
        "name": "Highland Capital Partners",
        "buyer_type": "PE_FIRM",
        "min_revenue": 5000000,
        "max_revenue": 50000000,
        "target_industries": "SaaS,Fintech,Healthcare",
        "investment_thesis": "Growth-stage B2B SaaS companies with $5M+ ARR and strong retention.",
        "website": "highland.example.com",
        "contact_email": "dealflow@highland.example.com"
    },
    {
        "name": "Midwest Manufacturing Holdings",
        "buyer_type": "STRATEGIC",
        "min_revenue": 2000000,
        "max_revenue": 20000000,
        "target_industries": "Manufacturing,Industrial,Logistics",
        "investment_thesis": "Acquiring family-owned manufacturing businesses in the Midwest with EBITDA > $500k.",
        "website": "mmh.example.com",
        "contact_email": "acquisitions@mmh.example.com"
    },
    {
        "name": "TechStrat Aggregators",
        "buyer_type": "AGGREGATOR",
        "min_revenue": 1000000,
        "max_revenue": 10000000,
        "target_industries": "E-commerce,Digital Media",
        "investment_thesis": "Rolling up profitable neiche e-commerce brands and content sites.",
        "website": "techstrat.example.com",
        "contact_email": "partners@techstrat.example.com"
    },
    {
        "name": "Main Street HVAC Rollup",
        "buyer_type": "STRATEGIC",
        "min_revenue": 1000000,
        "max_revenue": 15000000,
        "target_industries": "HVAC,Plumbing,Field Services",
        "investment_thesis": "Consolidating residential HVAC and plumbing providers in metro areas.",
        "website": "hvacrollup.example.com",
        "contact_email": "growth@hvacrollup.example.com"
    },
     {
        "name": "Blue Water Healthcare",
        "buyer_type": "PE_FIRM",
        "min_revenue": 10000000,
        "max_revenue": 100000000,
        "target_industries": "Healthcare,Dental,Veterinary",
        "investment_thesis": "Private equity backed platform specifically targeting dental and veterinary practice consolidation.",
        "website": "bluewater.example.com",
        "contact_email": "deals@bluewater.example.com"
    }
]

async def seed_buyers():
    logger.info("Starting External Buyer Seeding...")
    provider = get_embedding_provider()
    
    async with async_session_maker() as session:
        count = 0
        for data in EXTERNAL_BUYERS_DATA:
            # Check if exists
            # (Simple check by name for now, or just upsert logic)
            # For simplicity, just appending. In prod, check unique constraint.
            
            logger.info(f"Processing {data['name']}...")
            
            # Generate Embedding
            embedding = await provider.embed_query(data["investment_thesis"])
            
            buyer = ExternalBuyer(
                name=data["name"],
                buyer_type=data["buyer_type"],
                min_revenue=data["min_revenue"],
                max_revenue=data["max_revenue"],
                target_industries=data["target_industries"],
                investment_thesis=data["investment_thesis"],
                investment_thesis_embedding=embedding,
                website=data["website"],
                contact_email=data["contact_email"],
                enrichment_confidence=0.95, # Manual entry = high confidence
                implicit_thesis=data["investment_thesis"] # Copy for explicit
            )
            session.add(buyer)
            count += 1
            
        await session.commit()
        logger.info(f"Successfully seeded {count} external buyers.")

if __name__ == "__main__":
    asyncio.run(seed_buyers())
