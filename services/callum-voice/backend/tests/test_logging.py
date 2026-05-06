import structlog
import pytest
from core.logging import redact_sensitive_data

def test_redact_sensitive_data():
    """Verify that sensitive keys are redacted from log entries."""
    event_dict = {
        "event": "user_login",
        "user_id": "123",
        "password": "secret_password",
        "nested": {
            "api_key": "key_123",
            "safe": "data"
        },
        "list": [
            {"token": "abc"},
            {"safe": "value"}
        ]
    }
    
    redacted = redact_sensitive_data(None, "info", event_dict)
    
    assert redacted["password"] == "[REDACTED]"
    assert redacted["nested"]["api_key"] == "[REDACTED]"
    assert redacted["nested"]["safe"] == "data"
    assert redacted["list"][0]["token"] == "[REDACTED]"
    assert redacted["list"][1]["safe"] == "value"
    assert redacted["user_id"] == "123"

def test_redact_case_insensitive():
    """Verify redaction is case-insensitive."""
    event_dict = {"PASSWORD": "123", "Secret": "456"}
    redacted = redact_sensitive_data(None, "info", event_dict)
    
    assert redacted["PASSWORD"] == "[REDACTED]"
    assert redacted["Secret"] == "[REDACTED]"
