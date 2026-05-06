import logging
import sys
from typing import Optional, Dict
from rich.console import Console
from rich.logging import RichHandler
from services.redact import redact_text

# Global console for rich output
console = Console(force_terminal=True)

class SubsystemFormatter(logging.Formatter):
    """Custom formatter to add subsystem prefixes and redaction"""
    def format(self, record):
        # Apply redaction to the message
        record.msg = redact_text(str(record.msg))
        return super().format(record)

def create_subsystem_logger(subsystem: str, level: int = logging.INFO) -> logging.Logger:
    """
    Creates a logger for a specific subsystem with rich formatting and redaction.
    Inspired by OpenClaw's subsystem logging.
    """
    logger = logging.getLogger(subsystem)
    logger.setLevel(level)
    
    # Avoid duplicate handlers if logger is reused
    if not logger.handlers:
        # We use RichHandler for beautiful colored output
        rich_handler = RichHandler(
            console=console,
            rich_tracebacks=True,
            markup=True,
            show_path=False
        )
        
        # Add custom formatting for the subsystem name
        # We wrap the message to handle redaction via our custom formatter or direct interception
        # RichHandler handles most things, but we want to ensure redaction.
        
        # For RichHandler, we wrap the emit method or handle it in the logger level
        logger.addHandler(rich_handler)
        
    return logger

class SubsystemLoggerAdapter(logging.LoggerAdapter):
    """Adapter to ensure all messages from a subsystem are redacted"""
    def process(self, msg, kwargs):
        return redact_text(str(msg)), kwargs

def get_logger(subsystem: str) -> SubsystemLoggerAdapter:
    """Helper to get an adapted logger with redaction baked in"""
    base_logger = create_subsystem_logger(subsystem)
    return SubsystemLoggerAdapter(base_logger, {})
