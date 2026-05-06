#!/usr/bin/env python3
"""
Salesforce OAuth 2.0 authentication flow
"""
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
import httpx
from fastapi import HTTPException, status

# Salesforce OAuth endpoints
SALESFORCE_LOGIN_URL = "https://login.salesforce.com"
SALESFORCE_OAUTH_URL = f"{SALESFORCE_LOGIN_URL}/services/oauth2/authorize"
SALESFORCE_TOKEN_URL = f"{SALESFORCE_LOGIN_URL}/services/oauth2/token"
SALESFORCE_REVOKE_URL = f"{SALESFORCE_LOGIN_URL}/services/oauth2/revoke"

# Scopes for Salesforce
# https://help.salesforce.com/s/articleView?id=sf.remoteaccess_oauth_tokens_scopes.htm
REQUIRED_SCOPES = [
    "api",
    "refresh_token",
    "web",
]


class SalesforceOAuth:
    """Handle Salesforce OAuth 2.0 flow."""

    def __init__(self):
        self.client_id = os.getenv("SALESFORCE_CLIENT_ID")
        self.client_secret = os.getenv("SALESFORCE_CLIENT_SECRET")
        self.redirect_uri = os.getenv("SALESFORCE_REDIRECT_URI", "http://localhost:8001/api/integrations/salesforce/callback")

        if not self.client_id or not self.client_secret:
            raise ValueError("SALESFORCE_CLIENT_ID and SALESFORCE_CLIENT_SECRET must be set")

    def get_authorization_url(self, state: str) -> str:
        """Generate Salesforce OAuth authorization URL."""
        scope_string = " ".join(REQUIRED_SCOPES)

        params = {
            "client_id": self.client_id,
            "redirect_uri": self.redirect_uri,
            "response_type": "code",
            "scope": scope_string,
            "state": state,
        }

        from urllib.parse import urlencode
        return f"{SALESFORCE_OAUTH_URL}?{urlencode(params)}"

    async def exchange_code_for_tokens(self, code: str) -> Dict[str, Any]:
        """Exchange authorization code for access and refresh tokens."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                SALESFORCE_TOKEN_URL,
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
                    detail=f"Salesforce OAuth error: {error_data.get('error_description', 'Unknown error')}"
                )

            return response.json()

    async def refresh_access_token(self, refresh_token: str) -> Dict[str, Any]:
        """Refresh access token using refresh token."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                SALESFORCE_TOKEN_URL,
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

    async def revoke_token(self, token: str) -> bool:
        """Revoke an access or refresh token."""
        async with httpx.AsyncClient() as client:
            response = await client.post(
                SALESFORCE_REVOKE_URL,
                data={"token": token},
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            return response.status_code == 200

    async def get_token_expiry(self, expires_in: int) -> datetime:
        """Calculate token expiry time."""
        return datetime.utcnow() + timedelta(seconds=expires_in)

    @staticmethod
    def generate_state() -> str:
        """Generate secure random state parameter."""
        return secrets.token_urlsafe(32)

    async def validate_token(self, access_token: str, instance_url: str) -> Dict[str, Any]:
        """Validate access token and get user info."""
        async with httpx.AsyncClient() as client:
            response = await client.get(
                f"{instance_url}/services/oauth2/userinfo",
                headers={"Authorization": f"Bearer {access_token}"},
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired access token"
                )

            return response.json()


class SalesforceTokenManager:
    """Manage OAuth tokens with automatic refresh."""

    def __init__(self, crm_connection):
        self.connection = crm_connection
        self.oauth = SalesforceOAuth()

    async def get_valid_access_token(self) -> str:
        """Get valid access token, refreshing if necessary."""
        # Salesforce tokens expire quickly (usually 15 minutes to 2 hours)
        # Check if token is expired or about to expire (5 min buffer)
        if self.connection.is_token_expired():
            if not self.connection.refresh_token:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="No refresh token available. Please reconnect Salesforce."
                )

            # Decrypt refresh token for API call
            decrypted_refresh = token_encryption.decrypt(self.connection.refresh_token)

            # Refresh the token
            token_data = await self.oauth.refresh_access_token(decrypted_refresh)

            # Update connection with new tokens (ENCRYPTED)
            # Note: Salesforce refresh tokens don't change on refresh
            self.connection.access_token = token_encryption.encrypt(token_data["access_token"])

            # Update instance URL if provided
            if "instance_url" in token_data:
                self.connection.field_mappings = self.connection.field_mappings or {}
                self.connection.field_mappings["instance_url"] = token_data["instance_url"]

            # Calculate new expiry
            expires_in = token_data.get("expires_in", 7200)  # Default 2 hours
            self.connection.token_expires_at = await self.oauth.get_token_expiry(expires_in)

            # Return the RAW new access token
            return token_data["access_token"]

        # If not expired, decrypt and return current token
        return token_encryption.decrypt(self.connection.access_token)


# Reuse token encryption from hubspot
from integrations.hubspot.oauth import token_encryption
