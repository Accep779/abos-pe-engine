import asyncio
import logging
from celery_app import celery_app
from database import sync_session_maker, async_session_maker
from services.subsystem_logger import get_logger

logger = get_logger("tasks")

def run_async(coro):
    """Event loop helper for Celery workers"""
    loop = asyncio.get_event_loop()
    if loop.is_running():
        # This shouldn't happen in a fresh worker process
        return asyncio.run_coroutine_threadsafe(coro, loop).result()
    else:
        return loop.run_until_complete(coro)

@celery_app.task(bind=True, max_retries=3)
def profile_company_task(self, client_id: str, bank_id: str):
    """Asynchronous pipeline to profile and enrich a company"""
    from services.onboarding import OnboardingOrchestrator
    from intelligence.profiler import CompanyProfiler
    
    logger.info(f"Starting profiling for company {client_id} from bank {bank_id}")
    
    async def process():
        async with async_session_maker() as session:
            profiler = CompanyProfiler(session)
            return await profiler.profile_company(client_id)
            
    try:
        return run_async(process())
    except Exception as exc:
        logger.error(f"Profiling failed for {client_id}: {exc}")
        self.retry(exc=exc, countdown=60)

@celery_app.task(bind=True, max_retries=3)
def generate_cim_task(self, deal_id: int):
    """Durable task for CIM generation"""
    from services.cim_generator import CIMGenerator
    
    logger.info(f"Starting CIM generation task for deal {deal_id}")
    
    async def process():
        async with async_session_maker() as session:
            generator = CIMGenerator(session)
            return await generator.generate_deal_cim(deal_id)
            
    try:
        return run_async(process())
    except Exception as exc:
        logger.error(f"CIM generation failed: {exc}")
        self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))

@celery_app.task(bind=True, max_retries=3)
def generate_audit_task(self, deal_id: int):
    """Durable task for SEC-compliant audit archiving"""
    from services.audit_export import AuditExporter
    from models import ThoughtLog
    from sqlalchemy import update
    
    logger.info(f"Starting Audit archiving task for deal {deal_id}")
    
    async def process():
        async with async_session_maker() as session:
            # 1. Seal ThoughtLogs
            await session.execute(
                update(ThoughtLog)
                .where(ThoughtLog.deal_id == deal_id)
                .values(is_sealed=True)
            )
            await session.commit()
            
            # 2. Generate Audit
            exporter = AuditExporter(session)
            return await exporter.generate_deal_audit(deal_id)
            
    try:
        return run_async(process())
    except Exception as exc:
        logger.error(f"Audit archiving failed: {exc}")
        self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))

@celery_app.task(bind=True, max_retries=3)
def generate_pitch_deck_task(self, deal_id: int):
    """Durable task for Pitch Deck generation"""
    from services.pitch_generator import PitchDeckGenerator
    
    logger.info(f"Starting Pitch Deck generation task for deal {deal_id}")
    
    async def process():
        async with async_session_maker() as session:
            generator = PitchDeckGenerator(session)
            return await generator.generate_and_save_pitch(deal_id)
            
    try:
        return run_async(process())
    except Exception as exc:
        logger.error(f"Pitch Deck generation failed: {exc}")
        self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
