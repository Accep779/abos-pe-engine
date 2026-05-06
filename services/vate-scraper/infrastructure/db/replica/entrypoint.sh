#!/bin/bash
set -e

# Wait for primary to be ready
until pg_isready -h postgres -p 5432 -U vate
do
  echo "Waiting for primary database..."
  sleep 2
done

# Check if data directory is empty
if [ -z "$(ls -A /var/lib/postgresql/data)" ]; then
    echo "Data directory is empty. Cloning from primary..."
    PGPASSWORD=replicator_password pg_basebackup -h postgres -D /var/lib/postgresql/data -U replicator -v -P -X stream -R
else
    echo "Data directory not empty. Skipping clone."
fi

# Fix permissions
chmod 0700 /var/lib/postgresql/data

# Run the standard entrypoint
exec docker-entrypoint.sh postgres
