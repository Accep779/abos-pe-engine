#!/bin/bash
# Complete deployment to all platforms

set -e

echo "🚀 Starting full deployment..."

# Check environment variables
echo "🔍 Checking environment variables..."
required_vars=("LIVEKIT_API_KEY" "LIVEKIT_API_SECRET" "OPENAI_API_KEY" "TWILIO_ACCOUNT_SID")
for var in "${required_vars[@]}"; do
    if [ -z "${!var}" ]; then
        echo "❌ Missing required environment variable: $var"
        exit 1
    fi
done

echo "✅ All required environment variables set"

# Deploy backend to Railway
echo ""
echo "📦 Step 1: Deploying backend to Railway..."
cd backend
if ! command -v railway &> /dev/null; then
    npm install -g @railway/cli
fi
railway login
railway up --detach
RAILWAY_URL=$(railway domain)
echo "✅ Backend deployed to: $RAILWAY_URL"
cd ..

# Deploy agent to Fly.io
echo ""
echo "📦 Step 2: Deploying agent to Fly.io..."
cd agent
if ! command -v flyctl &> /dev/null; then
    curl -L https://fly.io/install.sh | sh
fi
flyctl auth login
flyctl deploy
echo "✅ Agent deployed"
cd ..

# Deploy dashboard to Vercel
echo ""
echo "📦 Step 3: Deploying dashboard to Vercel..."
cd dashboard
if ! command -v vercel &> /dev/null; then
    npm install -g vercel
fi
vercel --prod --yes
echo "✅ Dashboard deployed"
cd ..

echo ""
echo "========================================"
echo "✅ Deployment Complete!"
echo "========================================"
echo ""
echo "🔗 URLs:"
echo "   Backend API: $RAILWAY_URL"
echo "   Dashboard:   https://your-project.vercel.app"
echo ""
echo "Next steps:"
echo "1. Configure your domain DNS"
echo "2. Set up webhook endpoints in Twilio"
echo "3. Test the application"
echo ""
