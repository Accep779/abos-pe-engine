"""
Plugin Registry — Manages all communication channel plugins.

Plugins are registered at startup. The Gateway service uses
this registry to route incoming/outgoing messages.
"""

from typing import Dict, Optional
from app.gateway.protocol import ChannelPlugin


class PluginRegistry:
    """
    Registry for channel plugins.
    """

    def __init__(self):
        self._plugins: Dict[str, ChannelPlugin] = {}

    def register(self, plugin: ChannelPlugin):
        """Register a channel plugin."""
        self._plugins[plugin.channel_id] = plugin

    def get(self, channel_id: str) -> Optional[ChannelPlugin]:
        """Get a plugin by channel ID."""
        return self._plugins.get(channel_id)

    def list_channels(self) -> list[str]:
        """List all registered channel IDs."""
        return list(self._plugins.keys())


# Global registry instance
_registry = None

def get_plugin_registry() -> PluginRegistry:
    """Get or create the global plugin registry."""
    global _registry
    if _registry is None:
        _registry = PluginRegistry()
    return _registry
