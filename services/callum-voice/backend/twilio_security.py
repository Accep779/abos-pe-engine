#!/usr/bin/env python3
"""
Twilio webhook security utilities
Provides signature verification and security helpers
"""
import os
import hmac
import hashlib
from urllib.parse import urlencode, parse_qsl


def verify_twilio_signature(
    url: str,
    post_data: dict,
    signature: str,
    auth_token: str = None
) -> bool:
    """
    Verify Twilio webhook signature using HMAC-SHA1.

    Twilio signs webhook requests using your Auth Token as the key.
    The signature is computed as HMAC-SHA1 of the full URL plus
    sorted POST parameters.

    Args:
        url: The full URL of the webhook endpoint
        post_data: Dictionary of POST parameters
        signature: The X-Twilio-Signature header value
        auth_token: Twilio Auth Token (defaults to env var)

    Returns:
        bool: True if signature is valid, False otherwise
    """
    if not auth_token:
        auth_token = os.getenv("TWILIO_AUTH_TOKEN")

    if not auth_token:
        # In development, allow without auth token
        if os.getenv("ENV", "production") == "development":
            return True
        return False

    if not signature:
        return False

    # Build the string to sign: URL + sorted parameters
    data = url

    # Add sorted POST parameters
    if post_data:
        # Twilio expects parameters in sorted order
        sorted_params = sorted(post_data.items())
        for key, value in sorted_params:
            data += key
            data += str(value)

    # Compute HMAC-SHA1
    computed = hmac.new(
        auth_token.encode('utf-8'),
        data.encode('utf-8'),
        hashlib.sha1
    ).hexdigest()

    # Compare signatures (case-insensitive)
    return hmac.compare_digest(computed.lower(), signature.lower())


def verify_twilio_request(
    request_url: str,
    request_body: bytes,
    signature_header: str,
    auth_token: str = None
) -> bool:
    """
    Verify Twilio webhook request signature from raw request.

    Args:
        request_url: The full URL of the request
        request_body: Raw request body bytes
        signature_header: X-Twilio-Signature header value
        auth_token: Twilio Auth Token

    Returns:
        bool: True if signature is valid
    """
    # Parse form data from request body
    try:
        post_data = dict(parse_qsl(request_body.decode('utf-8')))
    except:
        post_data = {}

    return verify_twilio_signature(request_url, post_data, signature_header, auth_token)


def get_twilio_signature(
    url: str,
    post_data: dict,
    auth_token: str = None
) -> str:
    """
    Generate a Twilio-compatible signature for testing.

    Args:
        url: The full URL
        post_data: POST parameters
        auth_token: Auth token to use

    Returns:
        str: Base64-encoded signature
    """
    if not auth_token:
        auth_token = os.getenv("TWILIO_AUTH_TOKEN", "test_token")

    # Build the string to sign
    data = url

    if post_data:
        sorted_params = sorted(post_data.items())
        for key, value in sorted_params:
            data += key
            data += str(value)

    # Compute HMAC-SHA1
    signature = hmac.new(
        auth_token.encode('utf-8'),
        data.encode('utf-8'),
        hashlib.sha1
    ).hexdigest()

    return signature


class TwilioSecurityMiddleware:
    """Middleware for Twilio webhook security."""

    def __init__(self, auth_token: str = None):
        self.auth_token = auth_token or os.getenv("TWILIO_AUTH_TOKEN")

    def verify(self, url: str, post_data: dict, signature: str) -> bool:
        """Verify a Twilio request."""
        return verify_twilio_signature(url, post_data, signature, self.auth_token)


# Common Twilio webhook event types
TWILIO_EVENT_TYPES = {
    "voice": ["incoming", "status", "recording"],
    "sms": ["incoming", "status"],
    "conference": ["participant-join", "participant-leave", "end"],
}


def is_valid_twilio_event(event_type: str, event_subtype: str) -> bool:
    """Check if event type is a valid Twilio webhook event."""
    if event_type not in TWILIO_EVENT_TYPES:
        return False
    return event_subtype in TWILIO_EVENT_TYPES[event_type]
