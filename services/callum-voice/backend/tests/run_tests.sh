#!/bin/bash
# Test runner script for Sales Agent API

set -e

echo "=============================================="
echo "Sales Agent API Test Suite"
echo "=============================================="

# Set environment
export ENV=test
export DATABASE_URL=sqlite+aiosqlite:///:memory:
export JWT_SECRET=test-secret-key
export LOG_LEVEL=WARNING

# Check if we're in the backend directory
if [ ! -f "pytest.ini" ]; then
    echo "Error: Must run from backend directory"
    exit 1
fi

echo ""
echo "Installing test dependencies..."
pip install -q pytest pytest-asyncio pytest-cov httpx aiosqlite

echo ""
echo "Running tests with coverage..."
pytest -v \
    --cov=backend \
    --cov-report=term-missing \
    --cov-report=html:htmlcov \
    --cov-fail-under=80 \
    "$@"

echo ""
echo "=============================================="
echo "Tests complete! Coverage report: htmlcov/index.html"
echo "=============================================="
