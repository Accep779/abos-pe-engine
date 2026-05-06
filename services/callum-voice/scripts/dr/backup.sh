#!/bin/bash
# automated-backup.sh
# Performs a compressed backup of the Sales Agent database

set -e

BACKUP_DIR="./backups"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/sales_agent_$TIMESTAMP.sql.gz"

# Ensure backup directory exists
mkdir -p "$BACKUP_DIR"

echo "🚀 Starting backup to $BACKUP_FILE..."

# Check if DATABASE_URL is set
if [ -z "$DATABASE_URL" ]; then
    echo "❌ ERROR: DATABASE_URL environment variable is not set."
    exit 1
fi

# Perform backup using pg_dump
# We use -v for verbose and -Z for compression level if supported
pg_dump "$DATABASE_URL" | gzip > "$BACKUP_FILE"

# Retention policy: Delete backups older than 7 days
find "$BACKUP_DIR" -type f -name "*.sql.gz" -mtime +7 -delete

echo "✅ Backup completed successfully."
echo "📦 Size: $(du -sh "$BACKUP_FILE" | cut -f1)"
