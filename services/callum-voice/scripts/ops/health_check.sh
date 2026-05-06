#!/bin/bash
# health_check.sh
# Verifies if the backend and core services are healthy after a deployment

API_URL=${1:-"http://localhost:8001"}
TIMEOUT=30
INTERVAL=2

echo "🔍 Monitoring health of $API_URL..."

for i in $(seq 1 $(($TIMEOUT / $INTERVAL))); do
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$API_URL/health" || echo "000")
    
    if [ "$STATUS" == "200" ]; then
        echo "✅ Backend is healthy (HTTP 200)."
        
        # Check if Metrics endpoint is also up (Observability check)
        METRICS_STATUS=$(curl -s -o /dev/null -w "%{http_code}" "$API_URL/metrics" || echo "000")
        if [ "$METRICS_STATUS" == "200" ]; then
            echo "📊 Metrics are populating."
        fi
        
        exit 0
    fi
    
    echo "⏳ Waiting for backend to be ready... (Attempt $i, Status: $STATUS)"
    sleep $INTERVAL
done

echo "❌ ERROR: Backend failed to become healthy within $TIMEOUT seconds."
exit 1
