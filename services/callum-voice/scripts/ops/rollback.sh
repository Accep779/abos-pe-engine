#!/bin/bash
# rollback.sh
# Safely rolls back the database and prepares for application reversion

set -e

echo "⚠️  CRITICAL: Initiating automated rollback..."

# 1. Rollback Database Schema (Alembic)
echo "🔄 Rolling back database schema by 1 version..."
cd backend
python3 -m alembic downgrade -1
cd ..

# 2. Clear application cache (Redis)
echo "🧹 Clearing application cache..."
# Assuming REDIS_URL is set
if [ ! -z "$REDIS_URL" ]; then
    redis-cli -u "$REDIS_URL" FLUSHDB
fi

echo "✅ Database and cache rolled back."
echo "ℹ️  NEXT STEP: Manually revert the Docker image or Git commit in your CI/CD provider (e.g., Railway/GitHub)."
