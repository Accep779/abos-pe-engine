"""
GatewayService — Processes webhooks and routes messages.

This service is the entry point for all incoming webhooks from
external channels (Twilio, SendGrid, Meta, etc.).
"""

from typing import Optional
import logging

from app.gateway.protocol import InboundMessage
from app.gateway.registry import get_plugin_registry

logger = logging.getLogger(__name__)


class GatewayService:
    """
    Service for processing incoming webhooks and routing messages.
    """

    def __init__(self):
        self.registry = get_plugin_registry()

    async def process_webhook(self, channel_id: str, payload: dict) -> Optional[InboundMessage]:
        """
        Process an incoming webhook from a channel.

        Args:
            channel_id: The channel identifier (e.g., 'twilio_sms')
            payload: The raw webhook payload

        Returns:
            Normalized InboundMessage or None if invalid
        """
        plugin = self.registry.get(channel_id)
        if not plugin:
            logger.warning(f"No plugin registered for channel: {channel_id}")
            return None

        # Create a mock request object for validation
        class MockRequest:
            def __init__(self, payload):
                self._payload = payload

            async def json(self):
                return self._payload

            async def form(self):
                return self._payload

        request = MockRequest(payload)
        message = await plugin.validate_webhook(request)

        if message:
            logger.info(f"Processed webhook from {channel_id}: {message.session_key}")
            # Here you would route to the appropriate handler
            # e.g., inbox service, agent service, etc.

        return message

    async def send_message(self, channel_id: str, session_key: str, content: str, **kwargs) -> Optional[str]:
        """
        Send a message through a channel.

        Args:
            channel_id: The channel to send through
            session_key: The recipient session key
            content: The message content
            **kwargs: Additional channel-specific args

        Returns:
            Message ID or None if failed
        """
        plugin = self.registry.get(channel_id)
        if not plugin:
            logger.error(f"Cannot send: no plugin for {channel_id}")
            return None

        try:
            message_id = await plugin.send_message(session_key, content, **kwargs)
            return message_id
        except Exception as e:
            logger.error(f"Failed to send message via {channel_id}: {e}")
            return None
