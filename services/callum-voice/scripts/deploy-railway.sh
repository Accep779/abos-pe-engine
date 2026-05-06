#!/bin/bash
# Railway deployment script

echo "🚀 Deploying to Railway..."

# Check if Railway CLI is installed
if ! command -v railway &> /dev/null; then
    echo "Installing Railway CLI..."
    npm install -g @railway/cli
fi

# Login if needed
railway login

# Initialize project if not already
cd backend

if [ ! -f .railway/config.json ]; then
    echo "🆕 Creating new Railway project..."
    railway init
fi

# Add PostgreSQL if not exists
echo "📦 Adding PostgreSQL..."
railway add --database postgres

# Add Redis if not exists
echo "📦 Adding Redis..."
railway add --database redis

# Deploy
echo "📤 Deploying..."
railway up

# Show deployment status
echo "✅ Deployment complete!"
railway status

# Show URL
echo "🌐 Your API is available at:"
railway open
