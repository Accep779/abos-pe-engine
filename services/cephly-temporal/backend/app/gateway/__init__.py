"""
Universal Gateway Module
========================

Provides a unified interface for all communication channels.
Includes webhook receivers, protocol definitions, and plugin registry.
"""

from app.gateway.protocol import InboundMessage, ChannelPlugin
from app.gateway.registry import PluginRegistry

__all__ = [
    "InboundMessage",
    "ChannelPlugin",
    "PluginRegistry",
]
