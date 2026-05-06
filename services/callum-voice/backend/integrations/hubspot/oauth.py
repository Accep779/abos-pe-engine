#!/usr/bin/env python3
"""
HubSpot OAuth 2.0 authentication flow
"""
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, Tuple
import httpx
from fastapi import HTTPException, status

# HubSpot OAuth endpoints
HUBSPOT_OAUTH_URL = "https://app.hubspot.com/oauth/authorize"
HUBSPOT_TOKEN_URL = "https://api.hubapi.com/oauth/v1/token"
HUBSPOT_API_BASE = "https://api.hubapi.com"

# Scopes required for the integration
REQUIRED_SCOPES = [
    "oauth",
    "crm.objects.contacts.read",
    "crm.objects.contacts.write",
    "crm.objects.deals.read",
    "crm.objects.deals.write",
    "crm.schemas.contacts.read",
    "crm.schemas.deals.read",
    "crm.objects.owners.read",
]


class HubSpotOAuth:
    """Handle HubSpot OAuth 2.0 flow."""

    def __init__(self):
        self.client_id = os.getenv("HUBSPOT_CLIENT_ID")
        self.client_secret = os.getenv("HUBSPOT_CLIENT_SECRET")
        self.redirect_uri = os.getenv("HUBSPOT_REDIRECT_URI", "http://localhost:8001/api/integrations/hubspot/callback")

        if not self.client_id or not self.client_secret:
            raise ValueError("HUBSPOT_CLIENT_ID and HUBSPOT_CLIENT_SECRET must be set")

    def get_authorization_url(self, state: str) -> str:
        """Generate HubSpot OAuth authorization URL."""
        scope_string = " ".join(REQUIRED_SCOPES)

        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": scope_string,
            "state": state,
        }

        from urllib.parse import urlencode
        return f"{HUBSPOT_OAUTH_URL}?{urlencode(params)}"

    async def exchange_code_for_tokens(self, code: str) -> Dict[str, Any]:
        """Exchange authorization code for access and refresh tokens."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                HUBSPOT_TOKEN_URL,
                data={
                    "grant_type": "authorization_code",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "redirect_uri": self.redirect_uri,
                    "code": code,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

            if response.status_code != 200:
                error_data = response.json()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"HubSpot OAuth error: {error_data.get('error_description', 'Unknown error')}"
                )

            return response.json()

    async def refresh_access_token(self, refresh_token: str) -> Dict[str, Any]:
        """Refresh access token using refresh token."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                HUBSPOT_TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "refresh_token": refresh_token,
                },
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )

            if response.status_code != 200:
                error_data = response.json()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Token refresh failed: {error_data.get('error_description', 'Unknown error')}"
                )

            return response.json()

    async def get_token_expiry(self, expires_in: int) -> datetime:
        """Calculate token expiry time."""
        return datetime.utcnow() + timedelta(seconds=expires_in)

    @staticmethod
    def generate_state() -> str:
        """Generate secure random state parameter."""
        return secrets.token_urlsafe(32)

    async def validate_token(self, access_token: str) -> Dict[str, Any]:
        """Validate access token and get token info."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{HUBSPOT_API_BASE}/oauth/v1/access-tokens/{access_token}"
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired access token"
                )

            return response.json()


class OAuthTokenManager:
    """Manage OAuth tokens with automatic refresh."""

    def __init__(self, crm_connection):
        self.connection = crm_connection
        self.oauth = HubSpotOAuth()

    async def get_valid_access_token(self) -> str:
        """Get valid access token, refreshing if necessary."""
        # Check if token is expired or about to expire (5 min buffer)
        if self.connection.is_token_expired():
            if not self.connection.refresh_token:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="No refresh token available. Please reconnect HubSpot."
                )

            # Decrypt refresh token for API call
            decrypted_refresh = token_encryption.decrypt(self.connection.refresh_token)

            # Refresh the token
            token_data = await self.oauth.refresh_access_token(decrypted_refresh)

            # Update connection with new tokens (ENCRYPTED)
            self.connection.access_token = token_encryption.encrypt(token_data["access_token"])
            if "refresh_token" in token_data:
                self.connection.refresh_token = token_encryption.encrypt(token_data["refresh_token"])
            
            self.connection.token_expires_at = await self.oauth.get_token_expiry(
                token_data["expires_in"]
            )

            # Return the RAW new access token
            return token_data["access_token"]

        # If not expired, decrypt and return current token
        return token_encryption.decrypt(self.connection.access_token)


# Encryption for storing tokens (simple Fernet encryption)
from cryptography.fernet import Fernet

class TokenEncryption:
    """Encrypt/decrypt sensitive tokens at rest."""

    def __init__(self):
        key = os.getenv("TOKEN_ENCRYPTION_KEY")
        if not key:
            # Generate a key if not set (for development only!)
            key = Fernet.generate_key().decode()
            print(f"WARNING: TOKEN_ENCRYPTION_KEY not set. Generated key: {key}")

        self.cipher = Fernet(key.encode() if isinstance(key, str) else key)

    def encrypt(self, value: str) -> str:
        """Encrypt a string value."""
        if not value:
            return value
        return self.cipher.encrypt(value.encode()).decode()

    def decrypt(self, value: str) -> str:
        """Decrypt an encrypted string."""
        if not value:
            return value
        return self.cipher.decrypt(value.encode()).decode()


# Global encryption instance
token_encryption = TokenEncryption()
