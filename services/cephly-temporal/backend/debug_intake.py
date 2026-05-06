import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.models import Deal, Base
from app.config import get_settings
from shared_python_models.models.deal import DealIntakePayload

async def test_intake():
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL)
    async_session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    async with async_session_maker() as session:
        payload = {
            "name": "TestArctic",
            "valuation": "$1M",
            "seller_motivation": "Retirement",
            "seller_phone": "+155501",
            "location": "AK",
            "source_url": "http://test"
        }
        new_deal = Deal(
            name=payload['name'],
            valuation=payload['valuation'],
            seller_motivation=payload['seller_motivation'],
            seller_phone=payload['seller_phone'],
            location=payload['location'],
            source_url=payload['source_url'],
            status="Radar"
        )
        session.add(new_deal)
        try:
            await session.commit()
            print(f"✅ Created Deal: {new_deal.id}")
        except Exception as e:
            print(f"❌ Commit Failed: {e}")
            import traceback
            traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(test_intake())
