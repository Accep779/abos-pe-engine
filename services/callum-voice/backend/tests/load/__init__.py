"""
Load testing suite for the Sales Agent API.

This module provides load testing capabilities using k6.
Tests include:
- API load testing
- Concurrent user simulation
- Database connection stress testing
- Rate limiting verification

Usage:
    # Install k6 first: https://k6.io/docs/get-started/installation/
    k6 run tests/load/api_load_test.js

Or use the Python wrapper:
    python tests/load/run_load_tests.py
"""

# This file exists to make the load tests directory a Python package
# The actual load tests are written in JavaScript for k6
