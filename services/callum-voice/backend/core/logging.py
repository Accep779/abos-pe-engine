"""
Structured logging configuration using structlog with context management.
"""
import sys
import logging
import structlog
import uuid
import contextvars
from typing import Any, Dict, Optional

# Context variables for request tracing
_correlation_id_ctx = contextvars.ContextVar("correlation_id", default=None)
_tenant_id_ctx = contextvars.ContextVar("tenant_id", default=None)
_user_id_ctx = contextvars.ContextVar("user_id", default=None)

# Sensitive keys to redact from logs
SENSITIVE_KEYS = {
    "token", "password", "secret", "api_key", "access_token", "refresh_token",
    "authorization", "client_secret", "credit_card", "ssn"
}

def redact_sensitive_data(logger, log_method, event_dict: Dict[str, Any]) -> Dict[str, Any]:
    """
    Processor to redact sensitive information from log entries.
    Recursively checks for keys in the SENSITIVE_KEYS set.
    """
    def _redact(data: Any) -> Any:
        if isinstance(data, dict):
            return {
                k: "[REDACTED]" if k.lower() in SENSITIVE_KEYS else _redact(v)
                for k, v in data.items()
            }
        elif isinstance(data, list):
            return [_redact(item) for item in data]
        return data

    return _redact(event_dict)

def configure_logging(log_level: str = "INFO", json_format: bool = True):
    """
    Configure structured logging for the application.
    """
    # Allow env override
    import os
    if os.getenv("LOG_FORMAT", "").lower() == "console":
        json_format = False

    shared_processors = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        inject_context_info, # Inject context vars
        redact_sensitive_data, # Redact sensitive info
    ]

    if json_format:
        processors = shared_processors + [
            # Rename event to message for better compatibility
            structlog.processors.EventRenamer("message"),
            structlog.processors.JSONRenderer()
        ]
    else:
        processors = shared_processors + [
            structlog.dev.ConsoleRenderer(colors=True)
        ]

    structlog.configure(
        processors=processors,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Configure standard library logging to use structlog
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.processors.EventRenamer("message") if json_format else structlog.processors.EventRenamer("event"),
            structlog.processors.JSONRenderer() if json_format else structlog.dev.ConsoleRenderer(colors=True)
        ],
    )

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    
    root_logger = logging.getLogger()
    root_logger.handlers = [handler]
    root_logger.setLevel(log_level.upper())
    
    # Silence noisy libraries
    logging.getLogger("uvicorn.access").handlers = [handler]
    logging.getLogger("uvicorn.access").propagate = False

def get_logger(name: str = None):
    """Get a structured logger."""
    return structlog.get_logger(name)

def inject_context_info(logger, log_method, event_dict):
    """Inject context variables into the log event."""
    correlation_id = _correlation_id_ctx.get()
    if correlation_id:
        event_dict["correlation_id"] = correlation_id
        
    tenant_id = _tenant_id_ctx.get()
    if tenant_id:
        event_dict["tenant_id"] = tenant_id
        
    user_id = _user_id_ctx.get()
    if user_id:
        event_dict["user_id"] = user_id
        
    return event_dict

# Context management functions
def get_correlation_id() -> Optional[str]:
    return _correlation_id_ctx.get()

def set_correlation_id(request_id: str):
    _correlation_id_ctx.set(request_id)

def set_tenant_id(tenant_id: str):
    _tenant_id_ctx.set(tenant_id)

def set_user_id(user_id: str):
    _user_id_ctx.set(user_id)

def clear_context():
    _correlation_id_ctx.set(None)
    _tenant_id_ctx.set(None)
    _user_id_ctx.set(None)
