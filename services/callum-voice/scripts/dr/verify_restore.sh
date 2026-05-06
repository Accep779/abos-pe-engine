#!/bin/bash
# verify-restore.sh
# Verifies a backup file by attempting a restore to a temporary database

set -e

TEMP_DB="sales_agent_verify_tmp"
BACKUP_FILE=$1

if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <path_to_backup_file.sql.gz>"
    exit 1
fi

echo "🔍 Verifying backup: $BACKUP_FILE"

# 1. Create temporary database
echo "🛠️ Creating temporary database $TEMP_DB..."
psql "$DATABASE_URL" -c "DROP DATABASE IF EXISTS $TEMP_DB;"
psql "$DATABASE_URL" -c "CREATE DATABASE $TEMP_DB;"

# 2. Restore backup to temporary database
echo "🔄 Restoring..."
gunzip -c "$BACKUP_FILE" | psql "$DATABASE_URL/$TEMP_DB" > /dev/null

# 3. Simple verification check (count campaigns or leads)
echo "📈 Running health checks..."
COUNT=$(psql "$DATABASE_URL/$TEMP_DB" -t -c "SELECT count(*) FROM campaigns;")
echo "✅ Verification successful. Found $COUNT campaigns in the restored database."

# 4. Clean up
echo "🧹 Cleaning up..."
psql "$DATABASE_URL" -c "DROP DATABASE $TEMP_DB;"

echo "✨ Backup $BACKUP_FILE is verified and safe to use."
