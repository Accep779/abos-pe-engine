import asyncio
import sys
import os
from unittest.mock import MagicMock, AsyncMock, patch

# Add backend to path
sys.path.insert(0, os.path.join(os.getcwd(), 'backend'))

# MOCK EVERYTHING BEFORE IMPORTS
sys.modules["services.subsystem_logger"] = MagicMock()
mock_engine = MagicMock()
sys.modules["database"] = MagicMock(engine=mock_engine, SessionLocal=MagicMock())
sys.modules["models"] = MagicMock()

# Mock Stripe
sys.modules["stripe"] = MagicMock()

# Mock CircuitBreaker
mock_cb = MagicMock()
mock_cb.circuit = lambda *args, **kwargs: lambda f: f # decorator mock
mock_cb.CircuitBreakerError = Exception
sys.modules["circuitbreaker"] = mock_cb

# Mock SocketIO
mock_sio = MagicMock()
mock_sio.AsyncServer.return_value = AsyncMock()
sys.modules["socketio"] = mock_sio
sys.modules["services.socket_manager"] = MagicMock()

# Mock Observability & RateLimiting (Missing in Env)
sys.modules["structlog"] = MagicMock()
sys.modules["opentelemetry"] = MagicMock()
sys.modules["opentelemetry.trace"] = MagicMock()
sys.modules["slowapi"] = MagicMock()
sys.modules["slowapi.util"] = MagicMock()
sys.modules["slowapi.errors"] = MagicMock()

# Now import app
from fastapi.testclient import TestClient
from api.main import app
from services.billing import BillingService

def test_phase20_verification():
    print("==================================================")
    print("   PHASE 20: RESILIENCE & FEATURE SMOKE TEST")
    print("==================================================\n")
    
    client = TestClient(app)
    
    # 1. Health Check
    print("[1/4] Checking Health Endpoint...")
    response = client.get("/health")
    if response.status_code == 200 and response.json()["status"] == "healthy":
        print("    ✅ /health is reachable and healthy.")
    else:
        print(f"    ❌ Health check failed: {response.text}")
        
    # 2. Stripe Webhook (Route Existence)
    print("\n[2/4] Checking Stripe Webhook (Security)...")
    # Should fail with 400 Missing Signature
    response = client.post("/billing/webhook", json={"type": "test"})
    if response.status_code == 400 and "Missing Stripe Signature" in response.text:
         print("    ✅ Webhook rejects missing signature.")
    else:
         print(f"    ❌ Webhook failed security check: {response.status_code} {response.text}")
         
    # 3. Socket.IO Mount
    print("\n[3/4] Checking Socket.IO Mount...")
    # Starlette/FastAPI mounts usually return 404 for GET /socket.io/ without params
    # or 200/400 depending on engine.io. 
    # With TestClient, hitting a mounted ASGI app can be tricky.
    # We'll rely on the traceback check: if it didn't crash during import, good.
    # And check app.routes
    routes = [r.path for r in app.routes if getattr(r, 'path', None)]
    # SocketIO is mounted as ASGIApp, so it might not show in standard router list...
    # But main.py wraps it: app = socketio.ASGIApp(...)
    # So 'app' IS the socketio app. TestClient wraps THAT.
    
    # Try handshake
    response = client.get("/socket.io/?EIO=4&transport=polling")
    # engine.io should respond (even if 400 'Session ID unknown') or 200 handshake
    if response.status_code in [200, 400]:
        print(f"    ✅ Socket.IO endpoint active (Code: {response.status_code})")
    else:
        print(f"    ⚠️ Socket.IO status unexpected: {response.status_code} (Might need real server)")

    # 4. LLM Manager Resilience Logic (Mock)
    print("\n[4/4] Verifying LLM Manager Logic...")
    from gateways.llm_manager import LLMManager
    with patch('circuitbreaker.CircuitBreakerMonitor.get') as mock_monitor:
        # Case A: Circuit Open
        mock_monitor.return_value.open = True
        mgr = LLMManager()
        # Mock providers
        mgr.primary = MagicMock() 
        mgr.fallback = MagicMock()
        mgr.fallback.client = True # ready
        
        status = asyncio.run(mgr.check_health())
        if "degraded" in status["system"] and "circuit open" in status["primary"]:
            print("    ✅ LLM Manager correctly reports degraded state on Circuit Open.")
        else:
            print(f"    ❌ Failed to detect degraded state: {status}")

    print("\n==================================================")
    print("      PHASE 20 VERIFICATION COMPLETE")
    print("==================================================")

if __name__ == "__main__":
    test_phase20_verification()
