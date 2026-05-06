import stripe
import logging
from config import settings
from typing import Optional, Dict, Any
from enum import Enum
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from models import User, Organization
from datetime import datetime

logger = logging.getLogger(__name__)

class SubscriptionStatus(str, Enum):
    TRIAL = "trial"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELED = "canceled"
    UNPAID = "unpaid"
    INCOMPLETE = "incomplete"

class BillingService:
    def __init__(self):
        self.api_key = getattr(settings, "STRIPE_SECRET_KEY", None)
        self.webhook_secret = getattr(settings, "STRIPE_WEBHOOK_SECRET", None)
        self.price_id = getattr(settings, "STRIPE_PRICE_ID", None)
        self.simulated = not self.api_key or "mock" in self.api_key
        
        if self.api_key:
            stripe.api_key = self.api_key
        else:
            logger.warning("Stripe API Key missing. Running in SIMULATED mode.")

    async def create_customer(self, email: str, metadata: Dict[str, Any]) -> str:
        """Create a Stripe customer"""
        if self.simulated:
            logger.info(f"Simulating create_customer for {email}")
            return f"cus_mock_{abs(hash(email))}"

        try:
            customer = stripe.Customer.create(
                email=email,
                metadata=metadata
            )
            return customer.id
        except Exception as e:
            logger.error(f"Stripe create_customer failed: {e}")
            raise

    async def create_subscription(self, customer_id: str, price_id: str = None) -> str:
        """Create a subscription"""
        if self.simulated:
             logger.info(f"Simulating create_subscription for {customer_id}")
             return f"sub_mock_{abs(hash(customer_id))}"

        target_price = price_id or self.price_id
        
        try:
            subscription = stripe.Subscription.create(
                customer=customer_id,
                items=[{'price': target_price}],
                payment_behavior='default_incomplete',
                expand=['latest_invoice.payment_intent'],
            )
            return subscription.id
        except Exception as e:
            logger.error(f"Stripe create_subscription failed: {e}")
            raise

    async def check_subscription_status(self, subscription_id: str) -> str:
        if self.simulated:
             return "active"

        try:
            sub = stripe.Subscription.retrieve(subscription_id)
            return sub.status
        except Exception as e:
            logger.error(f"Stripe retrieve failed: {e}")
            return "canceled"

    async def handle_webhook(self, payload: bytes, sig_header: str, db: AsyncSession):
        """Process Stripe Webhooks with idempotency tracking"""
        if self.simulated:
            return {"status": "simulated"}

        event = None
        try:
            event = stripe.Webhook.construct_event(
                payload, sig_header, self.webhook_secret
            )
        except ValueError as e:
            # Invalid payload
            raise ValueError("Invalid payload")
        except stripe.error.SignatureVerificationError as e:
            # Invalid signature
            raise ValueError("Invalid signature")

        # 1. Idempotency Check
        event_id = event['id']
        from models import ProcessedWebhookEvent
        
        result = await db.execute(select(ProcessedWebhookEvent).where(ProcessedWebhookEvent.event_id == event_id))
        if result.scalars().first():
            logger.info(f"Webhook event {event_id} already processed. Skipping.")
            return {"status": "already_processed"}

        # 2. Handle the event
        try:
            if event['type'] == 'customer.subscription.updated':
                await self._handle_subscription_updated(event['data']['object'], db)
            elif event['type'] == 'customer.subscription.deleted':
                await self._handle_subscription_deleted(event['data']['object'], db)
            elif event['type'] == 'invoice.payment_succeeded':
                # Could unlock features here
                pass
            
            # 3. Mark as processed
            db.add(ProcessedWebhookEvent(
                event_id=event_id,
                event_type=event['type'],
                status="processed"
            ))
            
        except Exception as e:
            logger.error(f"Failed to process webhook {event_id}: {e}")
            db.add(ProcessedWebhookEvent(
                event_id=event_id,
                event_type=event['type'],
                status="failed",
                error_message=str(e)
            ))
            raise
            
        return {"status": "success"}

    async def _handle_subscription_updated(self, subscription: Dict, db: AsyncSession):
        """Sync subscription status to User/Organization"""
        customer_id = subscription.get('customer')
        status = subscription.get('status')
        
        # Find user by strip_customer_id
        result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
        user = result.scalars().first()
        
        if user:
            # Map Stripe status to Plan
            new_plan = "free"
            if status == SubscriptionStatus.ACTIVE:
                new_plan = "pro"
            elif status == SubscriptionStatus.TRIAL:
                new_plan = "pro" # Grant access during trial
                
            # Update Organization if exists
            if user.organization_id:
                await db.execute(
                    update(Organization)
                    .where(Organization.id == user.organization_id)
                    .values(plan=new_plan)
                )
                logger.info(f"Updated Organization {user.organization_id} plan to {new_plan} (Stripe status: {status})")
                
                # Emit real-time update
                from services.socket_manager import socket_manager
                await socket_manager.emit_to_org(
                    user.organization_id, 
                    "organization_updated", 
                    {"plan": new_plan, "status": status}
                )

    async def _handle_subscription_deleted(self, subscription: Dict, db: AsyncSession):
        customer_id = subscription.get('customer')
        result = await db.execute(select(User).where(User.stripe_customer_id == customer_id))
        user = result.scalars().first()
        
        if user and user.organization_id:
             await db.execute(
                update(Organization)
                .where(Organization.id == user.organization_id)
                .values(plan="free")
            )
             logger.info(f"Downgraded Organization {user.organization_id} to free (Subscription deleted)")
             
             # Emit real-time update
             from services.socket_manager import socket_manager
             await socket_manager.emit_to_org(
                 user.organization_id, 
                 "organization_updated", 
                 {"plan": "free", "status": "canceled"}
             )

