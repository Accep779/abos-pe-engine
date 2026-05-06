import asyncio
from typing import List, Dict, Any
from services.subsystem_logger import get_logger
from intelligence.matcher import DealMatcher
from services.task_tracker import TaskTracker
from sqlalchemy import text
from database import engine

logger = get_logger("services.heartbeat")

class HeartbeatManager:
    """
    Manages proactive "agent heartbeats" for VATE.
    Periodically scans for new deal opportunities without user intervention.
    Inspired by OpenClaw's cron heartbeats.
    """
    
    def __init__(self, task_tracker: TaskTracker = None):
        self.matcher = DealMatcher()
        self.task_tracker = task_tracker or TaskTracker()

    async def run_daily_deal_scan(self, task_id: str = "daily_heartbeat"):
        """
        Scan all active sellers and buyers for new strategic synergies.
        """
        logger.info("💓 Starting proactive deal scan heartbeat...")
        self.task_tracker.update_status(task_id, "RUNNING", progress=10.0, message="Fetching active sellers...")
        
        async with engine.connect() as conn:
            # Get all active sellers
            res = await conn.execute(text("SELECT client_id, name FROM companies WHERE role = 'SELLER'"))
            sellers = res.mappings().fetchall()
            
            total_sellers = len(sellers)
            if total_sellers == 0:
                logger.info("No active sellers found for proactive scan.")
                self.task_tracker.mark_complete(task_id, message="No active sellers found")
                return

            logger.info(f"Found {total_sellers} sellers to scan.")
            
            all_new_opportunities = []
            
            for i, seller in enumerate(sellers):
                progress = 10.0 + (float(i) / total_sellers * 80.0)
                self.task_tracker.update_status(
                    task_id, 
                    "RUNNING", 
                    progress=progress, 
                    message=f"Scanning matches for {seller['name']}..."
                )
                
                matches = await self.matcher.find_matches(seller["client_id"], limit=3)
                
                if matches:
                    logger.info(f"✨ Found {len(matches)} potential matches for {seller['name']}")
                    all_new_opportunities.append({
                        "seller": seller["name"],
                        "matches": matches
                    })

            self.task_tracker.mark_complete(
                task_id, 
                message=f"Scan complete. Found {len(all_new_opportunities)} sellers with new matches."
            )
            
            return all_new_opportunities
