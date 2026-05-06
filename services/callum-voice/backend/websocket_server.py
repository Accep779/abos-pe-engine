#!/usr/bin/env python3
"""
WebSocket server for real-time call events and dashboard updates
Supports JWT authentication, tenant scoping, and connection pooling
"""
import os
import json
import asyncio
import uuid
from datetime import datetime, timedelta
from typing import Dict, Set, Optional
from dataclasses import dataclass, field

import websockets
from websockets.server import WebSocketServerProtocol
from websockets.exceptions import ConnectionClosed

import redis.asyncio as redis
from auth.jwt import verify_token

# Redis client for WebSocket state management
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
redis_client = redis.from_url(REDIS_URL, decode_responses=True)


@dataclass
class Connection:
    """Represents a WebSocket connection with metadata."""
    websocket: WebSocketServerProtocol
    organization_id: str
    user_id: str
    connection_id: str
    connected_at: datetime
    last_ping: datetime
    subscriptions: Set[str] = field(default_factory=set)


class WebSocketManager:
    """Manages WebSocket connections with tenant isolation."""

    def __init__(self):
        # In-memory connection storage (use Redis for distributed systems)
        self.connections: Dict[str, Connection] = {}
        self.org_connections: Dict[str, Set[str]] = {}
        self.heartbeat_interval = 30  # seconds
        self.heartbeat_timeout = 60  # seconds

    async def authenticate(self, websocket: WebSocketServerProtocol, path: str) -> Optional[Connection]:
        """Authenticate WebSocket connection via JWT token."""
        try:
            # Extract token from query parameters
            # Format: /ws/{organization_id}/live-calls?token=xxx
            if "?" in path:
                path_part, query = path.split("?", 1)
            else:
                path_part = path
                query = ""

            # Parse query parameters
            params = {}
            for param in query.split("&"):
                if "=" in param:
                    key, value = param.split("=", 1)
                    params[key] = value

            token = params.get("token", "")

            # Verify JWT token
            token_data = verify_token(token)
            if not token_data:
                await websocket.close(code=4001, reason="Invalid or expired token")
                return None

            # Extract organization_id from path
            path_parts = path_part.strip("/").split("/")
            if len(path_parts) < 3:
                await websocket.close(code=4002, reason="Invalid path format")
                return None

            org_id = path_parts[1]

            # Verify user belongs to organization
            if token_data.organization_id != org_id:
                await websocket.close(code=4003, reason="Organization mismatch")
                return None

            # Create connection record
            connection_id = str(uuid.uuid4())
            now = datetime.utcnow()

            conn = Connection(
                websocket=websocket,
                organization_id=org_id,
                user_id=token_data.user_id,
                connection_id=connection_id,
                connected_at=now,
                last_ping=now
            )

            # Store connection
            self.connections[connection_id] = conn

            # Track organization connections
            if org_id not in self.org_connections:
                self.org_connections[org_id] = set()
            self.org_connections[org_id].add(connection_id)

            # Store in Redis for distributed systems
            await redis_client.hset(
                f"ws:connection:{connection_id}",
                mapping={
                    "organization_id": org_id,
                    "user_id": token_data.user_id,
                    "connected_at": now.isoformat(),
                    "last_ping": now.isoformat()
                }
            )
            await redis_client.expire(f"ws:connection:{connection_id}", 3600)

            return conn

        except Exception as e:
            print(f"❌ WebSocket authentication error: {e}")
            await websocket.close(code=4000, reason="Authentication failed")
            return None

    async def handle_message(self, conn: Connection, message: str):
        """Handle incoming WebSocket message."""
        try:
            data = json.loads(message)
            msg_type = data.get("type")

            if msg_type == "ping":
                # Handle ping - update last ping time
                conn.last_ping = datetime.utcnow()
                await self.send_pong(conn)

            elif msg_type == "subscribe":
                # Subscribe to event channels
                channels = data.get("channels", [])
                for channel in channels:
                    conn.subscriptions.add(channel)
                    await redis_client.sadd(f"ws:channel:{channel}", conn.connection_id)

                await self.send_message(conn, {
                    "type": "subscribed",
                    "channels": list(conn.subscriptions)
                })

            elif msg_type == "unsubscribe":
                # Unsubscribe from channels
                channels = data.get("channels", [])
                for channel in channels:
                    conn.subscriptions.discard(channel)
                    await redis_client.srem(f"ws:channel:{channel}", conn.connection_id)

                await self.send_message(conn, {
                    "type": "unsubscribed",
                    "channels": list(conn.subscriptions)
                })

            elif msg_type == "get_active_calls":
                # Get active calls for organization
                active_calls = await self.get_active_calls(conn.organization_id)
                await self.send_message(conn, {
                    "type": "active_calls",
                    "data": active_calls
                })

            elif msg_type == "get_transcript":
                # Get transcript for a specific call
                call_id = data.get("call_id")
                transcript = await self.get_call_transcript(call_id)
                await self.send_message(conn, {
                    "type": "transcript",
                    "call_id": call_id,
                    "data": transcript
                })

        except json.JSONDecodeError:
            await self.send_message(conn, {
                "type": "error",
                "message": "Invalid JSON"
            })
        except Exception as e:
            print(f"❌ WebSocket message handling error: {e}")
            await self.send_message(conn, {
                "type": "error",
                "message": str(e)
            })

    async def send_pong(self, conn: Connection):
        """Send pong response."""
        await self.send_message(conn, {
            "type": "pong",
            "timestamp": datetime.utcnow().isoformat()
        })

    async def send_message(self, conn: Connection, message: dict):
        """Send message to a connection."""
        try:
            await conn.websocket.send(json.dumps(message))
        except ConnectionClosed:
            await self.remove_connection(conn)

    async def broadcast_to_org(self, organization_id: str, message: dict, exclude: str = None):
        """Broadcast message to all connections in an organization."""
        if organization_id not in self.org_connections:
            return

        message_str = json.dumps(message)
        connection_ids = list(self.org_connections[organization_id])
        
        tasks = []
        for conn_id in connection_ids:
            if conn_id == exclude:
                continue

            conn = self.connections.get(conn_id)
            if conn:
                tasks.append(self._safely_send(conn, message_str))
        
        if tasks:
            await asyncio.gather(*tasks)

    async def _safely_send(self, conn: Connection, message_str: str):
        """Send message safely and handle closure."""
        try:
            await conn.websocket.send(message_str)
        except ConnectionClosed:
            await self.remove_connection(conn)
        except Exception as e:
            print(f"⚠️ Error sending to {conn.connection_id}: {e}")
            await self.remove_connection(conn)

    async def broadcast_to_channel(self, channel: str, message: dict, exclude: str = None):
        """Broadcast message to all subscribers of a channel."""
        connection_ids = await redis_client.smembers(f"ws:channel:{channel}")

        for conn_id in connection_ids:
            if conn_id == exclude:
                continue

            conn = self.connections.get(conn_id)
            if conn:
                try:
                    await conn.websocket.send(json.dumps(message))
                except ConnectionClosed:
                    await self.remove_connection(conn)

    async def remove_connection(self, conn: Connection):
        """Remove a connection safely."""
        conn_id = conn.connection_id
        org_id = conn.organization_id

        # Remove from connections dict immediately to prevent further sends
        if conn_id in self.connections:
            del self.connections[conn_id]

        # Remove from organization tracking
        if org_id in self.org_connections:
            self.org_connections[org_id].discard(conn_id)
            if not self.org_connections[org_id]:
                del self.org_connections[org_id]

        # Clean up Redis
        try:
            await redis_client.delete(f"ws:connection:{conn_id}")
            for channel in conn.subscriptions:
                await redis_client.srem(f"ws:channel:{channel}", conn_id)
        except Exception as e:
            print(f"⚠️ Redis cleanup error for {conn_id}: {e}")

        # Close websocket if still open
        try:
            if conn.websocket.open:
                await conn.websocket.close()
        except:
            pass

    async def check_heartbeats(self):
        """Check for stale connections and clean them up."""
        now = datetime.utcnow()
        stale_connections = []

        for conn_id, conn in self.connections.items():
            if (now - conn.last_ping).total_seconds() > self.heartbeat_timeout:
                stale_connections.append(conn)

        for conn in stale_connections:
            print(f"⚠️ Closing stale connection: {conn.connection_id}")
            await self.remove_connection(conn)

    async def get_active_calls(self, organization_id: str) -> list:
        """Get active calls for an organization from Redis."""
        call_keys = await redis_client.keys(f"call:{organization_id}:*")
        active_calls = []

        for key in call_keys:
            call_data = await redis_client.hgetall(key)
            if call_data and call_data.get("status") in ["in_progress", "ringing"]:
                active_calls.append(call_data)

        return active_calls

    async def get_call_transcript(self, call_id: str) -> list:
        """Get transcript for a call from Redis."""
        transcript_key = f"transcript:{call_id}"
        transcript_data = await redis_client.lrange(transcript_key, 0, -1)

        return [json.loads(entry) for entry in transcript_data]

    def get_stats(self) -> dict:
        """Get WebSocket server statistics."""
        return {
            "total_connections": len(self.connections),
            "organizations": len(self.org_connections),
            "connections_per_org": {
                org_id: len(conns)
                for org_id, conns in self.org_connections.items()
            }
        }


# Global WebSocket manager instance
ws_manager = WebSocketManager()


async def websocket_handler(websocket: WebSocketServerProtocol, path: str):
    """Main WebSocket handler."""
    # Authenticate connection
    conn = await ws_manager.authenticate(websocket, path)
    if not conn:
        return

    print(f"🔌 WebSocket connected: {conn.connection_id} for org {conn.organization_id}")

    try:
        # Send welcome message
        await ws_manager.send_message(conn, {
            "type": "connected",
            "connection_id": conn.connection_id,
            "organization_id": conn.organization_id,
            "timestamp": datetime.utcnow().isoformat()
        })

        # Handle messages
        async for message in websocket:
            await ws_manager.handle_message(conn, message)

    except ConnectionClosed:
        print(f"🔌 WebSocket disconnected: {conn.connection_id}")
    except Exception as e:
        print(f"❌ WebSocket error: {e}")
    finally:
        await ws_manager.remove_connection(conn)


async def start_websocket_server(host: str = "0.0.0.0", port: int = 8765):
    """Start the WebSocket server."""
    print(f"🚀 Starting WebSocket server on ws://{host}:{port}")

    # Start heartbeat checker
    asyncio.create_task(heartbeat_checker())

    # Start WebSocket server
    server = await websockets.serve(
        websocket_handler,
        host,
        port,
        ping_interval=20,
        ping_timeout=10
    )

    return server


async def heartbeat_checker():
    """Background task to check connection heartbeats."""
    while True:
        await asyncio.sleep(30)  # Check every 30 seconds
        await ws_manager.check_heartbeats()


# Event broadcasting functions
async def broadcast_call_started(organization_id: str, call_data: dict):
    """Broadcast call started event."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "call.started",
        "data": call_data,
        "timestamp": datetime.utcnow().isoformat()
    })


async def broadcast_call_ended(organization_id: str, call_data: dict):
    """Broadcast call ended event."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "call.ended",
        "data": call_data,
        "timestamp": datetime.utcnow().isoformat()
    })


async def broadcast_transcript(organization_id: str, call_id: str, transcript_segment: dict):
    """Broadcast new transcript segment."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "transcript.new",
        "call_id": call_id,
        "data": transcript_segment,
        "timestamp": datetime.utcnow().isoformat()
    })


async def broadcast_lead_qualified(organization_id: str, call_id: str, lead_data: dict):
    """Broadcast lead qualified event."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "lead.qualified",
        "call_id": call_id,
        "data": lead_data,
        "timestamp": datetime.utcnow().isoformat()
    })


async def broadcast_campaign_progress(organization_id: str, campaign_id: str, progress: dict):
    """Broadcast campaign progress update."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "campaign.progress",
        "campaign_id": campaign_id,
        "data": progress,
        "timestamp": datetime.utcnow().isoformat()
    })


async def broadcast_agent_status(organization_id: str, agent_id: str, status: str, details: dict = None):
    """Broadcast agent status update."""
    await ws_manager.broadcast_to_org(organization_id, {
        "type": "agent.status",
        "agent_id": agent_id,
        "status": status,
        "details": details or {},
        "timestamp": datetime.utcnow().isoformat()
    })


if __name__ == "__main__":
    # Run WebSocket server standalone
    asyncio.run(start_websocket_server())
