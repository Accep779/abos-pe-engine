#!/bin/bash
# Database Migration Script for CI/CD
# Usage: ./migrate-db.sh [staging|production] [--dry-run]

set -e

ENVIRONMENT=$1
DRY_RUN=${2:-""}

if [ -z "$ENVIRONMENT" ]; then
    echo "❌ Error: Environment not specified"
    echo "Usage: $0 [staging|production] [--dry-run]"
    exit 1
fi

if [ "$ENVIRONMENT" != "staging" ] && [ "$ENVIRONMENT" != "production" ]; then
    echo "❌ Error: Invalid environment. Use 'staging' or 'production'"
    exit 1
fi

echo "🔄 Database Migration Script"
echo "=============================="
echo "Environment: $ENVIRONMENT"
echo "Dry Run: $([ "$DRY_RUN" = "--dry-run" ] && echo 'Yes' || echo 'No')"
echo ""

# Set database URL based on environment
if [ "$ENVIRONMENT" = "production" ]; then
    DATABASE_URL="${PROD_DATABASE_URL:-}"
else
    DATABASE_URL="${STAGING_DATABASE_URL:-}"
fi

if [ -z "$DATABASE_URL" ]; then
    echo "❌ Error: DATABASE_URL not set for $ENVIRONMENT"
    exit 1
fi

cd backend

echo "📊 Current Migration Status:"
alembic current

echo ""
echo "📋 Pending Migrations:"
alembic history --rev-range head:base || echo "No pending migrations"

if [ "$DRY_RUN" = "--dry-run" ]; then
    echo ""
    echo "🔍 DRY RUN - Generating migration SQL..."
    alembic upgrade head --sql > "../migration_${ENVIRONMENT}_$(date +%Y%m%d_%H%M%S).sql"
    echo "✅ Migration SQL saved for review"
else
    echo ""
    echo "💾 Creating backup before migration..."
    BACKUP_FILE="pre_migration_$(date +%Y%m%d_%H%M%S).sql"
    pg_dump "$DATABASE_URL" > "$BACKUP_FILE" 2>/dev/null || echo "⚠️  Backup skipped (pg_dump not available)"

    echo ""
    echo "🚀 Running migrations..."
    alembic upgrade head

    echo ""
    echo "✅ Migration complete!"
    echo "New version: $(alembic current)"
fi

echo ""
echo "Done!"
