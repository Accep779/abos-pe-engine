#!/bin/bash
# Vercel deployment script for dashboard

echo "🚀 Deploying dashboard to Vercel..."

# Check if Vercel CLI is installed
if ! command -v vercel &> /dev/null; then
    echo "Installing Vercel CLI..."
    npm install -g vercel
fi

# Login if needed
vercel login

cd dashboard

# Set environment variables
echo "🔐 Setting environment variables..."
vercel env add NEXT_PUBLIC_API_URL
vercel env add NEXT_PUBLIC_LIVEKIT_URL

# Deploy to production
echo "📤 Deploying to production..."
vercel --prod

echo "✅ Dashboard deployed!"
