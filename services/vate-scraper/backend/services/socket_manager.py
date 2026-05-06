import socketio
import logging
from typing import Dict, Any
from config import settings

logger = logging.getLogger(__name__)

class SocketManager:
    def __init__(self):
        self.sio = socketio.AsyncServer(
            async_mode='asgi',
            cors_allowed_origins=settings.CORS_ORIGINS,
            logger=True,
            engineio_logger=True
        )
        self.app = socketio.ASGIApp(self.sio)
        
        # Register events
        self.sio.on('connect', self.connect)
        self.sio.on('disconnect', self.disconnect)
        self.sio.on('join', self.join_room)
        self.sio.on('leave', self.leave_room)

    async def connect(self, sid, environ, auth=None):
        logger.info(f"Socket connected: {sid}")
        # In prod, verify auth token here
        # user_id = verify_token(auth.get('token'))
        # await self.sio.save_session(sid, {'user_id': user_id})

    async def disconnect(self, sid):
        logger.info(f"Socket disconnected: {sid}")

    async def join_room(self, sid, data):
        room = data.get('room')
        if room:
            await self.sio.enter_room(sid, room)
            logger.info(f"Socket {sid} joined room {room}")

    async def leave_room(self, sid, data):
        room = data.get('room')
        if room:
            await self.sio.leave_room(sid, room)
            logger.info(f"Socket {sid} left room {room}")

    async def emit_to_user(self, user_id: str, event: str, data: Any):
        """Emit event to specific user's room"""
        room = f"user_{user_id}"
        await self.sio.emit(event, data, room=room)
        
    async def emit_to_org(self, org_id: int, event: str, data: Any):
         """Emit event to organization room"""
         room = f"org_{org_id}"
         await self.sio.emit(event, data, room=room)

# Singleton
socket_manager = SocketManager()
