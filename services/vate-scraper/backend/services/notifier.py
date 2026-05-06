from typing import List, Dict, Any, Optional
from services.subsystem_logger import get_logger
from services.task_tracker import TaskTracker

logger = get_logger("services.notifier")

class DealNotifier:
    """
    Handles proactive delivery of deal insights to Relationship Managers.
    Enables VATE to provide a "Deal of the Day" experience.
    Inspired by OpenClaw's notification delivery modules.
    """
    
    def __init__(self, task_tracker: TaskTracker = None):
        self.task_tracker = task_tracker or TaskTracker()

    def notify_new_matches(self, seller_name: str, matches: List[Dict[str, Any]]):
        """
        Notify appropriate RM of new synergistic matches found during heartbeat.
        Initially logs and updates task tracker for UI dashboard visibility.
        """
        best_match = matches[0] if matches else None
        
        if not best_match:
            return

        message = (
            f"✨ [PROACTIVE] New Match Found for {seller_name}: "
            f"{best_match.get('buyer_name')} with score {best_match.get('match_score')}!"
        )
        
        logger.info(message)
        
        # In a real bank deployment, this would push to:
        # 1. Internal Messaging (Slack/Teams)
        # 2. Email Summary
        # 3. CRM Dashboard Notification
        
        # For now, we update the task tracker as a mock "notification center"
        self.task_tracker.update_status(
            f"notif_{seller_name}", 
            "NOTIFICATION", 
            message=message,
            meta={"seller": seller_name, "best_match": best_match}
        )

    def generate_daily_digest(self, all_matches: List[Dict[str, Any]]):
        """
        Summarize all proactive matches found in the daily heartbeat scan.
        """
        summary_msg = f"🗞️ Daily Deal Digest: Found potential matches for {len(all_matches)} clients."
        logger.info(summary_msg)
        
        for item in all_matches:
            self.notify_new_matches(item["seller"], item["matches"])
