#!/usr/bin/env python3
"""
Pipedrive OAuth 2.0 authentication flow
"""
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import httpx
from fastapi import HTTPException, status

# Pipedrive OAuth endpoints
PIPEDRIVE_OAUTH_URL = "https://oauth.pipedrive.com/oauth/authorize"
PIPEDRIVE_TOKEN_URL = "https://oauth.pipedrive.com/oauth/token"
PIPEDRIVE_API_BASE = "https://api.pipedrive.com/v1"

# Scopes for Pipedrive
REQUIRED_SCOPES = [
    "deals:read",
    "deals:write",
    "contacts:read",
    "contacts:write",
    "organizations:read",
    "organizations:write",
    "activities:read",
    "activities:write",
    "users:read",
    "webhooks:write",
]


class PipedriveOAuth:
    """Handle Pipedrive OAuth 2.0 flow."""

    def __init__(self):
        self.client_id = os.getenv("PIPEDRIVE_CLIENT_ID")
        self.client_secret = os.getenv("PIPEDRIVE_CLIENT_SECRET")
        self.redirect_uri = os.getenv("PIPEDRIVE_REDIRECT_URI", "http://localhost:8001/api/integrations/pipedrive/callback")

        if not self.client_id or not self.client_secret:
            raise ValueError("PIPEDRIVE_CLIENT_ID and PIPEDRIVE_CLIENT_SECRET must be set")

    def get_authorization_url(self, state: str) -> str:
        """Generate Pipedrive OAuth authorization URL."""
        scope_string = ",".join(REQUIRED_SCOPES)

        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": scope_string,
            "state": state,
        }

        from urllib.parse import urlencode
        return f"{PIPEDRIVE_OAUTH_URL}?{urlencode(params)}"

    async def exchange_code_for_tokens(self, code: str) -> Dict[str, Any]:
        """Exchange authorization code for access and refresh tokens."""
        import base64

        # Pipedrive uses Basic auth with client_id:client_secret
        credentials = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()

        async with httpx.AsyncClient() as client:
            response = await client.post(
                PIPEDRIVE_TOKEN_URL,
                headers={
                    "Authorization": f"Basic {credentials}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self.redirect_uri,
                },
            )

            if response.status_code != 200:
                error_data = response.json()
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Pipedrive OAuth error: {error_data.get('message', 'Unknown error')}"
                )

            return response.json()

    async def refresh_access_token(self, refresh_token: str) -> Dict[str, Any]:
        """Refresh access token using refresh token."""
        import base64

        credentials = base64.b64encode(
            f"{self.client_id}:{self.client_secret}".encode()
        ).decode()

        async with httpx.AsyncClient() as client:
            response = await client.post(
                PIPEDRIVE_TOKEN_URL,
                headers={
                    "Authorization": f"Basic {credentials}",
                    "Content-Type": "application/x-www-form-urlencoded",
                },
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": refresh_token,
                },
            )

            if response.status_code != 200:
                error_data = response.json()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=f"Token refresh failed: {error_data.get('message', 'Unknown error')}"
                )

            return response.json()

    async def get_token_expiry(self, expires_in: int) -> datetime:
        """Calculate token expiry time."""
        return datetime.utcnow() + timedelta(seconds=expires_in)

    @staticmethod
    def generate_state() -> str:
        """Generate secure random state parameter."""
        return secrets.token_urlsafe(32)

    async def get_company_domain(self, access_token: str) -> str:
        """Get the company domain for API calls."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{PIPEDRIVE_API_BASE}/users/me",
                headers={"Authorization": f"Bearer {access_token}"},
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Failed to get company info"
                )

            data = response.json()
            return data.get("data", {}).get("company_id", "")


class PipedriveTokenManager:
    """Manage OAuth tokens with automatic refresh."""

    def __init__(self, crm_connection):
        self.connection = crm_connection
        self.oauth = PipedriveOAuth()

    async def get_valid_access_token(self) -> str:
        """Get valid access token, refreshing if necessary."""
        # Check if token is expired or about to expire (5 min buffer)
        if self.connection.is_token_expired():
            if not self.connection.refresh_token:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="No refresh token available. Please reconnect Pipedrive."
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


# Reuse token encryption from hubspot
from integrations.hubspot.oauth import token_encryption
