# app/agents/reactivation.py
"""
Reactivation Agent
==================
Identifies dormant customers and manages re-engagement journeys.
EXTRACTED FROM: Cephly architecture
"""

import logging
import json
from datetime import datetime, timedelta
from typing import Dict, Any, List, Optional
from sqlalchemy import select, func
from app.database import async_session_maker
from app.models import Customer, CommercialJourney, TouchLog, Merchant
from app.services.llm_router import LLMRouter

logger = logging.getLogger(__name__)

from app.services.memory import MemoryService
# from app.services.thought_logger import ThoughtLogger # Removed direct dependency

class ReactivationAgent:
    """
    World-Class Reactivation Agent.
    
    Acts as the customer journey architect, reasoning about *why* customers 
    leave and *how* to bring them back.
    """
    
    def __init__(self, merchant_id: str):
        self.merchant_id = merchant_id
        self.router = LLMRouter()
        self.memory = MemoryService(merchant_id)
        self.agent_type = "reactivation"
        self.client_id = f"agent_{self.agent_type}_{merchant_id[:4]}"
        self._api_token = None

    async def _authenticate(self):
        """[HARDENING] Authenticates with Internal API using Vaulted Credentials."""
        if self._api_token: return
        import aiohttp
        from app.services.identity import IdentityService
        from app.database import async_session_maker
        async with async_session_maker() as db:
            identity_service = IdentityService(db, self.merchant_id)
            creds = await identity_service.get_agent_credentials("reactivation")
        if not creds:
             logger.error("Failed to fetch Reactivation credentials")
             return
        async with aiohttp.ClientSession() as http:
            async with http.post("http://localhost:8000/internal/agents/auth", json=creds) as resp:
                if resp.status == 200:
                     self._api_token = (await resp.json())['access_token']
                else:
                     logger.error(f"Reactivation Auth Failed: {await resp.text()}")

    async def _log_thought(self, **kwargs):
        """Helper to log thoughts via Internal API."""
        if not self._api_token: await self._authenticate()
        
        import aiohttp
        headers = {"Authorization": f"Bearer {self._api_token}"}
        
        # Map kwargs to API schema
        payload = {
            "agent_type": self.agent_type,
            "thought_type": kwargs.get("thought_type", "info"),
            "summary": kwargs.get("summary", ""),
            "detailed_reasoning": kwargs.get("detailed_reasoning", {}),
            "confidence_score": float(kwargs.get("confidence_score", 1.0)),
            "step_number": kwargs.get("step_number", 1),
            "execution_id": kwargs.get("execution_id"),
            "product_id": kwargs.get("detailed_reasoning", {}).get("product_id") or kwargs.get("product_id")
        }
        # Add customer_id to detailed reasoning if standalone (legacy compat)
        if kwargs.get("customer_id"):
             payload["detailed_reasoning"]["customer_id"] = kwargs.get("customer_id")
        
        try:
            async with aiohttp.ClientSession() as http:
                await http.post(
                    "http://localhost:8000/internal/agents/thoughts",
                    json=payload,
                    headers=headers
                )
        except Exception as e:
            logger.error(f"Failed to log thought via API: {e}")

    async def scan_for_dormant_customers(self):
        """
        Cognitive Trigger: Uses LLM to identify customers who are *sliding* 
        into dormancy, not just those who passed a fixed day count.
        """
        async with async_session_maker() as session:
            # 1. GATHER: High-value customers who haven't ordered recently
            # We broaden the window to 30-90 days to let the LLM decide
            window_start = datetime.utcnow() - timedelta(days=90)
            window_end = datetime.utcnow() - timedelta(days=30)
            
            stmt = (
                select(Customer)
                .where(Customer.merchant_id == self.merchant_id)
                .where(Customer.last_order_date.between(window_start, window_end))
                .where(Customer.rfm_segment.in_(['champions', 'loyal', 'at_risk']))
            )
            
            result = await session.execute(stmt)
            candidates = result.scalars().all()
            
            cooldown_start = datetime.utcnow() - timedelta(days=90)
            candidate_ids = [c.id for c in candidates]
            
            # 2. BATCH CHECK: Cooldown (customers with any journey in last 90 days)
            cooldown_res = await session.execute(
                select(CommercialJourney.customer_id)
                .where(CommercialJourney.customer_id.in_(candidate_ids))
                .where(CommercialJourney.created_at > cooldown_start)
            )
            cooldown_ids = {row[0] for row in cooldown_res.all()}
            
            for customer in candidates:
                if customer.id in cooldown_ids:
                    continue  # Still in cooldown period
                
                # REASON: Should we start a journey for this specific customer?
                should_reactivate = await self._reason_about_reactivation(customer)
                
                if should_reactivate['approved']:
                    # [SECURE REFACTOR] Use Internal API to start journey
                    await self._authenticate()
                    if self._api_token:
                         import aiohttp
                         headers = {"Authorization": f"Bearer {self._api_token}"}
                         async with aiohttp.ClientSession() as http:
                            await http.post(
                                "http://localhost:8000/internal/agents/reactivation/journey/start",
                                json={
                                    "customer_id": customer.id, 
                                    "reason": should_reactivate['reason'],
                                    "journey_type": 'reactivation'
                                },
                                headers=headers
                            )
                            new_journeys += 1
                    
                    await self._log_thought(
                        thought_type="trigger",
                        summary=f"Started reactivation for {customer.first_name}: {should_reactivate['reason']}",
                        detailed_reasoning=should_reactivate,
                        customer_id=customer.id
                    )
            
            await session.commit()
            logger.info(f"Started {new_journeys} reasoning-based reactivation journeys.")

    async def _reason_about_reactivation(self, customer: Customer) -> Dict:
        """Reason if a customer deserves a reactivation push now."""
        prompt = f"""Reason about reactivating this customer.
        
Customer: {customer.first_name}
RFM Segment: {customer.rfm_segment}
Last Order: {customer.last_order_date}
Total Orders: {customer.total_orders}
Total Spent: ${customer.total_spent}
Avg Order Value: ${customer.avg_order_value}

Is this customer 'slipping' based on their value? Champions might need a push at 40 days, while At-Risk might be expected to wait 60.

Respond with JSON:
{{
    "approved": true/false,
    "reason": "Rationale for starting journey",
    "churn_probability": 0.0-1.0
}}"""
        try:
            res = await self.router.complete(
                task_type='strategy_generation',
                system_prompt="You are a Retention Architect. Spot churn before it happens.",
                user_prompt=prompt,
                merchant_id=self.merchant_id
            )
            content = res['content'].strip()
            if '```' in content: content = content.split('```')[1].replace('json', '')
            return json.loads(content)
        except Exception as e:
            logger.error(f"Reactivation trigger reasoning failed: {e}")
            return {"approved": False, "reason": "Error", "churn_probability": 0}

    async def step_journeys(self):
        """Processes active journeys with adaptive touchpoints."""
        async with async_session_maker() as session:
            stmt = (
                select(CommercialJourney)
                .where(CommercialJourney.merchant_id == self.merchant_id)
                .where(CommercialJourney.status == 'active')
                .where(CommercialJourney.next_touch_due_at <= datetime.utcnow())
            )
            
            result = await session.execute(stmt)
            journeys = result.scalars().all()
            
            for journey in journeys:
                # 0. CONVERSION DETECTION: Check if they ordered since journey started
                customer = await session.get(Customer, journey.customer_id)
                if customer.last_order_date and customer.last_order_date > journey.created_at:
                    journey.status = 'converted'
                    logger.info(f"✨ [Reactivation] Conversion detected for {customer.first_name}! Closing journey.")
                    await self._log_thought(
                        thought_type="conversion",
                        summary=f"Customer converted! Order detected on {customer.last_order_date}.",
                        customer_id=customer.id
                    )
                    continue

                # ADAPTIVE: Reason about the NEXT touch
                past_touches = await session.execute(
                    select(TouchLog).where(TouchLog.journey_id == journey.id)
                )
                
                touch_plan = await self._reason_about_next_touch(customer, journey, past_touches.scalars().all())
                
                if touch_plan.get('terminate', False):
                    journey.status = 'completed'
                    continue
                
                await self._execute_touch(journey, customer, touch_plan, session)
                
            await session.commit()

    async def _reason_about_next_touch(self, customer: Customer, journey: CommercialJourney, history: List[TouchLog]) -> Dict:
        """
        [HARDENED]: Deterministic State Machine for Reactivation.
        Enforces strict 3-touch cadence:
        1. Soft Email (Day 0)
        2. SMS Pivot + Discount (Day 3)
        3. Final Omni-Channel Push (Day 10)
        """
        current_step = journey.current_touch + 1 # 1-based index for logic
        
        # --- STATE MACHINE ---
        if current_step > 3:
            return {"terminate": True, "reason": "Max touches reached"}
            
        # Define strict parameters per step
        if current_step == 1:
            channel = "email"
            tone = "warm_reminder"
            context = "We miss you. No discount yet, just value."
        elif current_step == 2:
            # Pivot to SMS if opted-in, otherwise stronger email
            channel = "sms" if customer.sms_optin else "email"
            tone = "casual_checkin"
            context = "Did you see our last note? Sweeten the deal (15% off)."
        elif current_step == 3:
            # Final push
            channel = "email" # Should be omni, but focusing on primary channel for now. 
            tone = "urgent_last_chance"
            context = "Final attempt. Max discount (25% off) expires soon."
        else:
            return {"terminate": True}

        # Validate Channel permissions (Fallback logic)
        if channel == "sms" and not customer.sms_optin:
            channel = "email"
        if channel == "email" and not customer.email_optin:
            return {"terminate": True, "reason": "No permitted channels"}

        # --- CONTENT GENERATION (LLM) ---
        prompt = f"""Generate content for Reactivation Touch points.
        
STATE: Step {current_step}/3
CHANNEL: {channel.upper()}
TONE: {tone}
STRATEGY: {context}

CUSTOMER: {customer.first_name} (Segment: {customer.rfm_segment})

MERCHANT DNA:
{{dna_summary}}

Respond with JSON:
{{
    "channel": "{channel}",
    "tone": "{tone}",
    "subject": "Subject line (if email)",
    "body": "Message content",
    "rationale": "Why this fits the state"
}}"""

        from app.services.dna import DNAService
        dna_service = DNAService(self.merchant_id)
        dna = await dna_service.get_dna()
        dna_summary = f"Tone: {dna.tone_type}, Vibe: {dna.brand_vibe}" if dna else "Default Professional"

        try:
            res = await self.router.complete(
                task_type='email_copy',
                system_prompt="You are a Retention Copywriter. Execute the state instructions perfectly.",
                user_prompt=prompt.format(dna_summary=dna_summary),
                merchant_id=self.merchant_id
            )
            content = res['content'].strip()
            if content.startswith("```"): content = content.split("```")[1]
            if content.startswith("json"): content = content[4:]
            
            plan = json.loads(content.strip())
            
            # Enforce the state machine's channel decision over LLM's hallucination
            plan['channel'] = channel
            plan['terminate'] = False
            
            return plan
            
        except Exception as e:
            logger.error(f"Touch generation failed: {e}")
            # Fallback content if LLM fails
            return {
                "channel": channel,
                "body": "We missed you! Come back and see what's new.",
                "subject": "We miss you",
                "terminate": False
            }

    async def _execute_touch(self, journey: CommercialJourney, customer: Customer, plan: Dict, session):
        """Executes the planned touchpoint."""
        from app.integrations.credentials import get_credential_provider
        from app.integrations.klaviyo import KlaviyoConnector
        from app.integrations.twilio import TwilioConnector

        provider = get_credential_provider()
        channel = plan['channel']
        success = False
        
        if channel == 'sms' and customer.sms_optin:
            creds = await provider.get_credentials(self.merchant_id, 'twilio')
            if creds:
                twilio = TwilioConnector(f"{creds['sid']}:{creds['token']}")
                success = await twilio.send_transactional(customer.phone, "", plan['body'])
        
        elif channel == 'email' and customer.email_optin:
            creds = await provider.get_credentials(self.merchant_id, 'klaviyo')
            if creds:
                klaviyo = KlaviyoConnector(creds['api_key'])
                success = await klaviyo.send_transactional(customer.email, plan['subject'], plan['body'])

        # [SECURE REFACTOR] Report result to Internal API
        await self._authenticate()
        if self._api_token:
             import aiohttp
             headers = {"Authorization": f"Bearer {self._api_token}"}
             async with aiohttp.ClientSession() as http:
                await http.post(
                    "http://localhost:8000/internal/agents/reactivation/journey/touch",
                    json={
                        "journey_id": journey.id,
                        "channel": channel,
                        "content": plan['body'],
                        "status": 'sent' if success else 'failed'
                    },
                    headers=headers
                )

        await self._log_thought(
            thought_type="execution",
            summary=f"Sent {channel} touch to {customer.first_name} ({plan['tone']} tone).",
            detailed_reasoning=plan,
            customer_id=customer.id
        )
