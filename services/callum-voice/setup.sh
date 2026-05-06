#!/bin/bash
set -e

echo "🤖 LiveKit AI Sales Agent - Setup Script"
echo "=========================================="

# Check if running as root
if [ "$EUID" -eq 0 ]; then 
   echo "⚠️  Don't run as root. Use a regular user."
   exit 1
fi

# Create directories
mkdir -p data logs

echo ""
echo "📦 Installing Python dependencies..."
pip install -q -r requirements.txt

echo ""
echo "🔧 Creating environment file..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo "✅ Created .env file. Please edit it with your API keys."
else
    echo "✅ .env file already exists."
fi

echo ""
echo "🗄️  Initializing database..."
cd backend
python3 -c "from models import init_db; init_db()"
cd ..

echo ""
echo "📱 Checking Twilio CLI..."
if ! command -v twilio &> /dev/null; then
    echo "⚠️  Twilio CLI not found. Install with: npm install -g twilio-cli"
fi

echo ""
echo "✅ Setup Complete!"
echo ""
echo "Next steps:"
echo "1. Edit .env with your API keys"
echo "2. Run: python agent/phone_provision.py (to get a phone number)"
echo "3. Start the backend: python backend/main.py"
echo "4. Start the agent: python agent/sales_agent.py start"
echo ""
echo "Or use Docker: docker-compose up -d"
echo ""
