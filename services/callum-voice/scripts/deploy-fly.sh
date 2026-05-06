#!/bin/bash
# Fly.io deployment script for agent workers

echo "🚀 Deploying agent workers to Fly.io..."

# Check if Fly CLI is installed
if ! command -v flyctl &> /dev/null; then
    echo "Installing Fly CLI..."
    curl -L https://fly.io/install.sh | sh
fi

# Login if needed
flyctl auth login

cd agent

# Launch if not already launched
if [ ! -f fly.toml ]; then
    echo "🆕 Creating new Fly.io app..."
    flyctl launch --name sales-agent-worker --region iad --no-deploy
fi

# Set secrets
echo "🔐 Setting secrets..."
flyctl secrets set LIVEKIT_URL="$LIVEKIT_WS_URL"
flyctl secrets set LIVEKIT_API_KEY="$LIVEKIT_API_KEY"
flyctl secrets set LIVEKIT_API_SECRET="$LIVEKIT_API_SECRET"
flyctl secrets set OPENAI_API_KEY="$OPENAI_API_KEY"
flyctl secrets set DEEPGRAM_API_KEY="$DEEPGRAM_API_KEY"
flyctl secrets set ELEVENLABS_API_KEY="$ELEVENLABS_API_KEY"
flyctl secrets set BACKEND_API_URL="$RAILWAY_API_URL"

# Deploy
echo "📤 Deploying..."
flyctl deploy

# Scale to multiple regions if needed
echo "🌍 Scaling workers..."
flyctl scale count 2

# Show status
echo "✅ Deployment complete!"
flyctl status
