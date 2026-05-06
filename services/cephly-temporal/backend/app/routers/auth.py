"""
Shopify OAuth Authentication Router.

Handles the complete OAuth 2.0 flow for Shopify app installation:
1. /install - Initiates OAuth flow
2. /callback - Handles OAuth callback, stores tokens, registers webhooks
"""

import hmac
import hashlib
import base64
import secrets
from urllib.parse import urlencode, parse_qs
from datetime import datetime

import httpx
from fastapi import APIRouter, Request, HTTPException, Query, Depends
from app.auth_middleware import get_current_tenant
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy import select

from app.config import get_settings
from app.database import async_session_maker
from app.models import Merchant

router = APIRouter()
settings = get_settings()


def verify_hmac(query_params: dict, secret: str) -> bool:
    """Verify Shopify's HMAC signature on OAuth callback."""
    hmac_param = query_params.pop("hmac", [None])[0]
    if not hmac_param:
        return False
    
    # Rebuild query string without HMAC
    sorted_params = sorted(query_params.items())
    query_string = urlencode([(k, v[0] if isinstance(v, list) else v) for k, v in sorted_params])
    
    # Calculate HMAC
    digest = hmac.new(
        secret.encode("utf-8"),
        query_string.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()
    
    return hmac.compare_digest(digest, hmac_param)


@router.get("/install")
async def install(shop: str = Query(..., description="Shopify shop domain")):
    """
    Step 1: Initiate Shopify OAuth flow.
    
    Redirect merchant to Shopify's authorization page.
    URL: /api/auth/install?shop=mystore.myshopify.com
    
    Security: Generates random state parameter for CSRF protection.
    """
    if not shop.endswith(".myshopify.com"):
        raise HTTPException(status_code=400, detail="Invalid shop domain")
    
    # Generate random state for CSRF protection
    state = secrets.token_urlsafe(32)
    
    # Build OAuth authorization URL
    redirect_uri = f"{settings.HOST}/api/auth/callback"
    scopes = settings.SHOPIFY_SCOPES
    
    auth_url = f"https://{shop}/admin/oauth/authorize?" + urlencode({
        "client_id": settings.SHOPIFY_API_KEY,
        "scope": scopes,
        "redirect_uri": redirect_uri,
        "state": state,  # CSRF protection
    })
    
    # Set state in secure cookie for validation on callback
    response = RedirectResponse(url=auth_url)
    response.set_cookie(
        key="oauth_state",
        value=state,
        httponly=True,
        secure=True,
        samesite="lax",
        max_age=600  # 10 minutes
    )
    return response


@router.get("/callback")
async def callback(request: Request):
    """
    Step 2: Handle Shopify OAuth callback.
    
    - Verify state parameter (CSRF protection)
    - Verify HMAC
    - Exchange code for access token
    - Store merchant in database
    - Register webhooks
    - Trigger initial data sync
    """
    query_params = dict(request.query_params)
    
    # Verify state parameter (CSRF protection)
    state = query_params.get("state")
    cookie_state = request.cookies.get("oauth_state")
    if not state or not cookie_state or state != cookie_state:
        raise HTTPException(status_code=400, detail="Invalid state parameter - possible CSRF attack")
    
    # Verify HMAC signature
    # (Create a copy for verification since we need to remove hmac)
    params_for_verify = {k: [v] for k, v in query_params.items()}
    if not verify_hmac(params_for_verify, settings.SHOPIFY_API_SECRET):
        raise HTTPException(status_code=400, detail="Invalid HMAC signature")
    
    shop = query_params.get("shop")
    code = query_params.get("code")
    
    if not shop or not code:
        raise HTTPException(status_code=400, detail="Missing shop or code parameter")
    
    # Exchange code for access token
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            f"https://{shop}/admin/oauth/access_token",
            json={
                "client_id": settings.SHOPIFY_API_KEY,
                "client_secret": settings.SHOPIFY_API_SECRET,
                "code": code,
            }
        )
        
        if token_response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to get access token")
        
        token_data = token_response.json()
        access_token = token_data.get("access_token")
        
        # Fetch shop info
        shop_response = await client.get(
            f"https://{shop}/admin/api/{settings.SHOPIFY_API_VERSION}/shop.json",
            headers={"X-Shopify-Access-Token": access_token}
        )
        
        if shop_response.status_code != 200:
            raise HTTPException(status_code=400, detail="Failed to get shop info")
        
        shop_data = shop_response.json().get("shop", {})
    
    # Store merchant in database
    async with async_session_maker() as session:
        # Check if merchant exists
        result = await session.execute(
            select(Merchant).where(Merchant.shopify_domain == shop)
        )
        existing_merchant = result.scalar_one_or_none()
        
        if existing_merchant:
            # Update existing merchant
            existing_merchant.access_token = access_token
            existing_merchant.store_name = shop_data.get("name", shop)
            existing_merchant.email = shop_data.get("email", "")
            existing_merchant.phone = shop_data.get("phone", "")  # Capture phone for SMS CIBA
            existing_merchant.updated_at = datetime.utcnow()
            merchant = existing_merchant
        else:
            # Create new merchant
            merchant = Merchant(
                shopify_domain=shop,
                shopify_shop_id=str(shop_data.get("id", shop)),
                access_token=access_token,
                store_name=shop_data.get("name", shop),
                email=shop_data.get("email", ""),
                phone=shop_data.get("phone", ""),  # Capture phone for SMS CIBA
            )
            session.add(merchant)
        
        await session.commit()
        await session.refresh(merchant)
        merchant_id = merchant.id
    
    # Register webhooks (async, background)
    await register_webhooks(shop, access_token)
    
    # Trigger initial data sync (products, customers, orders)
    from app.tasks.sync import initial_sync
    initial_sync.delay(merchant_id)
    print(f"🚀 Triggered initial sync for merchant {merchant_id}")
    
    # Generate JWT for frontend authentication
    from app.auth_middleware import create_access_token
    jwt_token = create_access_token(merchant_id)
    
    # [SECURITY FIX] Use HttpOnly cookie instead of URL query parameter
    # This prevents token exposure in browser history, logs, and Referer headers
    response = RedirectResponse(url=f"{settings.FRONTEND_URL}/scan")
    response.set_cookie(
        key="auth_token",
        value=jwt_token,
        httponly=True,
        secure=True,  # Only sent over HTTPS
        samesite="lax",
        max_age=60 * 60 * 24 * 7,  # 7 days
        path="/"
    )
    # Clear the OAuth state cookie
    response.delete_cookie(key="oauth_state")
    return response


async def register_webhooks(shop: str, access_token: str):
    """
    Register webhooks for real-time data sync.
    
    This is REAL webhook registration, not a mock.
    """
    webhooks = [
        {"topic": "products/create", "address": f"{settings.HOST}/api/webhooks/products"},
        {"topic": "products/update", "address": f"{settings.HOST}/api/webhooks/products"},
        {"topic": "products/delete", "address": f"{settings.HOST}/api/webhooks/products"},
        {"topic": "orders/create", "address": f"{settings.HOST}/api/webhooks/orders"},
        {"topic": "customers/create", "address": f"{settings.HOST}/api/webhooks/customers"},
        {"topic": "customers/update", "address": f"{settings.HOST}/api/webhooks/customers"},
        {"topic": "inventory_levels/update", "address": f"{settings.HOST}/api/webhooks/inventory"},
        {"topic": "app/uninstalled", "address": f"{settings.HOST}/api/webhooks/app-uninstalled"},
    ]
    
    async with httpx.AsyncClient() as client:
        for webhook in webhooks:
            try:
                response = await client.post(
                    f"https://{shop}/admin/api/{settings.SHOPIFY_API_VERSION}/webhooks.json",
                    headers={"X-Shopify-Access-Token": access_token},
                    json={
                        "webhook": {
                            "topic": webhook["topic"],
                            "address": webhook["address"],
                            "format": "json",
                        }
                    }
                )
                if response.status_code in (200, 201):
                    print(f"✅ Registered webhook: {webhook['topic']}")
                else:
                    print(f"⚠️ Failed to register webhook {webhook['topic']}: {response.status_code}")
            except Exception as e:
                print(f"❌ Error registering webhook {webhook['topic']}: {e}")


@router.get("/me")
async def get_current_merchant(merchant_id: str = Depends(get_current_tenant)):
    """Get current merchant info. Uses JWT-derived merchant_id for tenant isolation."""
    async with async_session_maker() as session:
        result = await session.execute(
            select(Merchant).where(Merchant.id == merchant_id)
        )
        merchant = result.scalar_one_or_none()
        
        if not merchant:
            raise HTTPException(status_code=404, detail="Merchant not found")
        
        return {
            "id": merchant.id,
            "store_name": merchant.store_name,
            "shopify_domain": merchant.shopify_domain,
            "email": merchant.email,
            "plan": merchant.plan,
            "is_active": merchant.is_active,
        }
