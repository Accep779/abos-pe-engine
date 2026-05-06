"""
Personal Ghana Number Integration for Zero-Cost Demo
Uses LiveKit SIP + your existing phone number
"""

import os
import asyncio
from typing import Optional, Dict
# Removed unused imports: rtc, JobContext

class PersonalNumberBridge:
    """
    Bridges your personal Ghana number to LiveKit AI agent.

    How it works:
    1. Configure call forwarding on your phone: **67*[LiveKit SIP]#
    2. When someone calls your number, it forwards to LiveKit
    3. AI answers with your voice agent
    4. You can listen/join from dashboard
    """

    def __init__(self, personal_number: str):
        self.personal_number = personal_number
        self.livekit_sip_uri = None
        self.call_forwarding_active = False

    async def setup_call_forwarding(self) -> bool:
        """
        Guide user to enable call forwarding on their Ghana phone.

        MTN Ghana: **67*[SIP_NUMBER]#
        Vodafone: **67*[SIP_NUMBER]#
        AirtelTigo: **67*[SIP_NUMBER]#

        To deactivate: ##67#
        """
        print(f"""
        ============================================
        SETUP CALL FORWARDING ON YOUR PHONE
        ============================================

        Your number: {self.personal_number}

        Step 1: Dial this on your phone:

        MTN/Vodafone/AirtelTigo:
        **67*[LiveKit SIP Number]#

        (Replace [LiveKit SIP Number] with the SIP URI from LiveKit Cloud)

        Step 2: Test by calling your number from another phone
        Step 3: You should hear the AI answer!

        To turn off when demo is done:
        Dial: ##67#

        WARNING: Your phone won't ring directly while this is active.
        All calls go to the AI first.
        ============================================
        """)

        return True

    def get_sip_config(self) -> dict:
        """
        Get SIP configuration for LiveKit.
        """
        return {
            "incoming_number": self.personal_number,
            "sip_uri": f"sip:{self.personal_number.replace('+', '')}@your-livekit-sip.livekit.cloud",
            "protocol": "sip",
            "codec": "opus",
        }

    async def demo_mode(self, test_number: str):
        """
        Demo mode: Make test call to your own number.
        """
        print(f"""
        ============================================
        DEMO MODE ACTIVATED
        ============================================

        Calling your number: {self.personal_number}
        From: Test line

        The AI will answer and demonstrate the qualification flow.

        You can:
        1. Answer and talk to the AI (test the conversation)
        2. Watch it on the dashboard
        3. See the lead get created automatically

        Ready to demo to Stoubos!
        ============================================
        """)

        # In production, this triggers the actual call via LiveKit
        return True


def get_personal_number_config() -> Optional[PersonalNumberBridge]:
    """
    Factory function to get personal number bridge.
    """
    number = os.getenv("GHANA_NUMBER")
    if number and os.getenv("PERSONAL_NUMBER_MODE") == "true":
        return PersonalNumberBridge(number)
    return None
