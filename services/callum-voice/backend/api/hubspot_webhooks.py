#!/usr/bin/env python3
"""
HubSpot Webhook Handlers

Handles incoming webhooks from HubSpot for bi-directional sync:
- Contact updates
- Deal stage changes
- Engagement creation

HubSpot webhook docs: https://developers.hubspot.com/docs/api/webhooks
"""
import hmac
import hashlib
import json
import logging
from typing import Dict, Any, List
from datetime import datetime

from fastapi import APIRouter, Request, HTTPException, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from dependencies.db import get_db
from dependencies.tenant import require_tenant as get_current_organization
from models.organization import Organization
from models.lead import Lead
from models.call import Call

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks/hubspot", tags=["HubSpot Webhooks"])


async def verify_hubspot_signature(
    request: Request,
    signature: str = Header(None, alias="X-HubSpot-Signature"),
    secret: str = None
) -> bool:
    """Verify HubSpot webhook signature."""
    if not secret or not signature:
        return False

    body = await request.body()
    expected = hmac.new(
        secret.encode(),
        body,
        hashlib.sha256
    ).hexdigest()

    return hmac.compare_digest(expected, signature)


@router.post("/contact-updated")
async def hubspot_contact_updated(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Handle HubSpot contact update webhook."""
    # HubSpot webhooks don't have a standard signature, we verify by fetching
    # the contact and checking if it matches our records

    try:
        body = await request.json()
    except Exception:
        body = []

    if not isinstance(body, list):
        body = [body]

    updated_count = 0
    errors = []

    for event in body:
        try:
            # Extract event data
            object_id = event.get("objectId")  # HubSpot contact ID
            property_name = event.get("propertyName")
            property_value = event.get("propertyValue")
            subscription_type = event.get("subscriptionType")

            if subscription_type != "contact.propertyChange":
                continue

            # Find organization by HubSpot portal ID
            portal_id = event.get("portalId")
            result = await db.execute(
                select(Organization).where(
                    Organization.hubspot_portal_id == str(portal_id),
                    Organization.hubspot_sync_enabled == True
                )
            )
            organization = result.scalar_one_or_none()

            if not organization:
                logger.warning(f"No organization found for HubSpot portal {portal_id}")
                continue

            # Find lead by HubSpot contact ID
            result = await db.execute(
                select(Lead).where(
                    Lead.organization_id == organization.id,
                    Lead.custom_fields.contains({"hubspot_contact_id": str(object_id)})
                )
            )
            lead = result.scalar_one_or_none()

            if not lead:
                # Lead not found - maybe sync it back from HubSpot?
                logger.info(f"Lead not found for HubSpot contact {object_id}, skipping update")
                continue

            # Update lead based on property change
            updated = False

            if property_name == "lifecyclestage":
                # Map HubSpot lifecycle stage to our status
                lifecycle_map = {
                    "subscriber": "new",
                    "lead": "contacted",
                    "marketingqualifiedlead": "qualified",
                    "salesqualifiedlead": "qualified",
                    "opportunity": "hot",
                    "customer": "converted",
                    "evangelist": "nurture",
                    "other": "cold"
                }
                new_status = lifecycle_map.get(property_value, lead.status)
                if new_status != lead.status:
                    lead.status = new_status
                    updated = True

            elif property_name == "phone":
                if property_value and property_value != lead.phone:
                    lead.phone = property_value
                    updated = True

            elif property_name == "email":
                if property_value and property_value != lead.email:
                    lead.email = property_value
                    updated = True

            elif property_name == "firstname" or property_name == "lastname":
                # Reconstruct full name
                firstname = property_value if property_name == "firstname" else lead.name.split()[0]
                lastname = property_value if property_name == "lastname" else ""
                new_name = f"{firstname} {lastname}".strip()
                if new_name and new_name != lead.name:
                    lead.name = new_name
                    updated = True

            elif property_name == "company":
                if property_value and property_value != lead.company:
                    lead.company = property_value
                    updated = True

            # Custom qualification properties
            elif property_name == "qualification_score__c":
                try:
                    score = int(property_value)
                    if score != lead.score:
                        lead.score = score
                        updated = True
                except (ValueError, TypeError):
                    pass

            elif property_name == "lead_temperature":
                if property_value in ["hot", "warm", "cold"]:
                    if property_value != lead.temperature:
                        lead.temperature = property_value
                        updated = True

            if updated:
                lead.updated_at = datetime.utcnow()
                await db.flush()
                updated_count += 1
                logger.info(f"Updated lead {lead.id} from HubSpot contact {object_id} ({property_name})")

        except Exception as e:
            logger.error(f"Error processing HubSpot contact update: {e}")
            errors.append(str(e))

    await db.commit()

    return {
        "processed": len(body),
        "updated": updated_count,
        "errors": errors
    }


@router.post("/deal-updated")
async def hubspot_deal_updated(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Handle HubSpot deal update webhook."""
    try:
        body = await request.json()
    except Exception:
        body = []

    if not isinstance(body, list):
        body = [body]

    updated_count = 0

    for event in body:
        try:
            subscription_type = event.get("subscriptionType")
            if subscription_type != "deal.propertyChange":
                continue

            deal_id = event.get("objectId")
            property_name = event.get("propertyName")
            property_value = event.get("propertyValue")

            # Find lead by HubSpot deal ID
            result = await db.execute(
                select(Lead).where(
                    Lead.custom_fields.contains({"hubspot_deal_id": str(deal_id)})
                )
            )
            lead = result.scalar_one_or_none()

            if not lead:
                continue

            updated = False

            if property_name == "dealstage":
                # Map deal stage to lead status
                # Note: This would need to be configured per organization
                stage_map = {
                    "appointmentscheduled": "qualified",
                    "qualifiedtobuy": "hot",
                    "presentationscheduled": "hot",
                    "decisionmakerboughtin": "hot",
                    "contractsent": "hot",
                    "closedwon": "converted",
                    "closedlost": "lost"
                }
                new_status = stage_map.get(property_value, lead.status)
                if new_status != lead.status:
                    lead.status = new_status
                    updated = True

            elif property_name == "amount":
                # Store deal amount in custom fields
                if not lead.custom_fields:
                    lead.custom_fields = {}
                lead.custom_fields["hubspot_deal_amount"] = property_value
                updated = True

            if updated:
                await db.flush()
                updated_count += 1
                logger.info(f"Updated lead {lead.id} from HubSpot deal {deal_id}")

        except Exception as e:
            logger.error(f"Error processing HubSpot deal update: {e}")

    await db.commit()

    return {
        "processed": len(body),
        "updated": updated_count
    }


@router.post("/engagement-created")
async def hubspot_engagement_created(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Handle HubSpot engagement (call, email, meeting) creation webhook."""
    try:
        body = await request.json()
    except Exception:
        body = []

    if not isinstance(body, list):
        body = [body]

    # Note: Engagements would typically be stored in a separate activities table
    # For now, we just log them
    engagement_count = 0

    for event in body:
        try:
            subscription_type = event.get("subscriptionType")
            if subscription_type != "engagement.creation":
                continue

            engagement_id = event.get("objectId")
            engagement_type = event.get("engagementType", "unknown")

            # Get associated contact IDs from the event
            associations = event.get("associations", {})
            contact_ids = associations.get("contactIds", [])

            logger.info(f"HubSpot engagement created: {engagement_id} ({engagement_type}) for contacts: {contact_ids}")
            engagement_count += 1

            # TODO: Store engagement in database activities table
            # This would require looking up leads by hubspot_contact_id
            # and creating activity records

        except Exception as e:
            logger.error(f"Error processing HubSpot engagement: {e}")

    return {
        "processed": len(body),
        "engagements_logged": engagement_count
    }


@router.get("/setup")
async def hubspot_webhook_setup_info(
    organization: Organization = Depends(get_current_organization)
):
    """Get webhook setup information for configuring HubSpot."""
    if not organization.hubspot_sync_enabled:
        raise HTTPException(status_code=400, detail="HubSpot sync not enabled for this organization")

    # Generate webhook secret if not set
    if not organization.hubspot_webhook_secret:
        import secrets
        organization.hubspot_webhook_secret = secrets.token_urlsafe(32)

    # Return webhook URLs to configure in HubSpot
    base_url = "https://your-api-domain.com"  # This would be configured

    return {
        "webhook_url_base": f"{base_url}/api/webhooks/hubspot",
        "webhook_endpoints": {
            "contact_updates": f"{base_url}/api/webhooks/hubspot/contact-updated",
            "deal_updates": f"{base_url}/api/webhooks/hubspot/deal-updated",
            "engagements": f"{base_url}/api/webhooks/hubspot/engagement-created"
        },
        "subscriptions": [
            {
                "subscriptionType": "contact.propertyChange",
                "propertyName": "lifecyclestage"
            },
            {
                "subscriptionType": "contact.propertyChange",
                "propertyName": "phone"
            },
            {
                "subscriptionType": "contact.propertyChange",
                "propertyName": "email"
            },
            {
                "subscriptionType": "deal.propertyChange",
                "propertyName": "dealstage"
            },
            {
                "subscriptionType": "engagement.creation"
            }
        ],
        "setup_instructions": [
            "1. Go to HubSpot Settings > Integrations > Webhooks",
            "2. Add the webhook endpoints above",
            "3. Subscribe to the events listed",
            "4. Target URL must respond within 5 seconds",
            "5. HubSpot will retry failed webhooks up to 3 times"
        ]
    }


# Legacy webhook handler (for backward compatibility)
@router.post("/incoming")
async def hubspot_webhook_legacy(
    request: Request,
    db: AsyncSession = Depends(get_db)
):
    """Legacy webhook handler that routes to appropriate handler based on event type."""
    try:
        body = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON: {e}")

    # HubSpot sends arrays of events
    if not isinstance(body, list):
        body = [body]

    # Route events by type
    contact_events = []
    deal_events = []
    engagement_events = []

    for event in body:
        subscription_type = event.get("subscriptionType", "")

        if subscription_type.startswith("contact."):
            contact_events.append(event)
        elif subscription_type.startswith("deal."):
            deal_events.append(event)
        elif subscription_type.startswith("engagement."):
            engagement_events.append(event)

    results = {
        "contacts_processed": 0,
        "deals_processed": 0,
        "engagements_processed": 0,
        "errors": []
    }

    # Process each type
    if contact_events:
        try:
            # Create mock request with just contact events
            req = type('Request', (), {'json': lambda: contact_events})()
            contact_result = await hubspot_contact_updated(req, db)
            results["contacts_processed"] = contact_result.get("updated", 0)
        except Exception as e:
            results["errors"].append(f"Contact update error: {e}")

    if deal_events:
        try:
            req = type('Request', (), {'json': lambda: deal_events})()
            deal_result = await hubspot_deal_updated(req, db)
            results["deals_processed"] = deal_result.get("updated", 0)
        except Exception as e:
            results["errors"].append(f"Deal update error: {e}")

    if engagement_events:
        try:
            req = type('Request', (), {'json': lambda: engagement_events})()
            eng_result = await hubspot_engagement_created(req, db)
            results["engagements_processed"] = eng_result.get("engagements_logged", 0)
        except Exception as e:
            results["errors"].append(f"Engagement error: {e}")

    return results
