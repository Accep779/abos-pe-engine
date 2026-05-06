import pytest
from integrations.retry_handler import RetryHandler, RetryPolicy, NonRetryableError

def test_calculate_delay_exponential():
    handler = RetryHandler(base_delay_seconds=1.0, jitter=False)
    
    # 2^0 * 1 = 1
    assert handler.calculate_delay(0) == 1.0
    # 2^1 * 1 = 2
    assert handler.calculate_delay(1) == 2.0
    # 2^2 * 1 = 4
    assert handler.calculate_delay(2) == 4.0

def test_calculate_delay_max():
    handler = RetryHandler(base_delay_seconds=1.0, max_delay_seconds=5.0, jitter=False)
    # 2^3 * 1 = 8 -> capped at 5
    assert handler.calculate_delay(3) == 5.0

def test_should_retry_status_codes():
    handler = RetryHandler(max_retries=3)
    
    # Retryable
    assert handler.should_retry(Exception("500 Internal Server Error"), 0) is True
    assert handler.should_retry(Exception("429 Too Many Requests"), 0) is True
    assert handler.should_retry(Exception("timeout"), 0) is True
    
    # Non-retryable
    assert handler.should_retry(Exception("401 Unauthorized"), 0) is False
    assert handler.should_retry(Exception("404 Not Found"), 0) is False
    assert handler.should_retry(NonRetryableError("Manual failure"), 0) is False
    
    # Max retries
    assert handler.should_retry(Exception("500"), 3) is False

def test_should_retry_unknown_4xx():
    handler = RetryHandler(max_retries=3)
    # 418 I'm a teapot (unlikely but 4xx)
    assert handler.should_retry(Exception("418"), 0) is False
