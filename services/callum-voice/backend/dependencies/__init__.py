#!/usr/bin/env python3
"""
FastAPI dependencies
"""
from dependencies.tenant import get_tenant, require_tenant
from dependencies.db import get_db_session
from dependencies.rate_limit import rate_limit

__all__ = [
    "get_tenant",
    "require_tenant",
    "get_db_session",
    "rate_limit",
]
