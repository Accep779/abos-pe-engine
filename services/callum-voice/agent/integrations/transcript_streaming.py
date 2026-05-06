#!/usr/bin/env python3
"""
LiveKit Agent integration module for transcript streaming
This module provides utilities for the LiveKit agent to stream transcripts
and events to the backend in real-time.
"""
import os
import json
import asyncio
from datetime import datetime
from typing import Optional, List, Dict
import httpx


class TranscriptStreamClient:
    """
    Client for streaming transcripts from LiveKit agent to backend.
    """

    def __init__(
        self,
        base_url: str = None,
        api_key: str = None,
        organization_id: str = None,
        call_id: str = None
    ):
        self.base_url = base_url or os.getenv("BACKEND_URL", "http://localhost:8000")
        self.api_key = api_key or os.getenv("AGENT_API_KEY", "")
        self.organization_id = organization_id
        self.call_id = call_id

        self._headers = {
            "Content-Type": "application/json",
            "X-API-Key": self.api_key
        }

    async def add_segment(
        self,
        speaker: str,
        text: str,
        confidence: float = 0.0,
        word_timings: Optional[List[dict]] = None
    ) -> dict:
        """
        Add a transcript segment.

        Args:
            speaker: "agent", "lead", or "system"
            text: The transcribed text
            confidence: Confidence score (0.0 to 1.0)
            word_timings: Optional word-level timestamps

        Returns:
            Response from backend
        """
        url = f"{self.base_url}/api/agent/transcript/segment"

        payload = {
            "call_id": self.call_id,
            "speaker": speaker,
            "text": text,
            "confidence": confidence,
            "word_timings": word_timings
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                json=payload,
                headers=self._headers
            )
            response.raise_for_status()
            return response.json()

    async def agent_speaking(self, text: str, confidence: float = 0.95):
        """Log when the AI agent speaks."""
        return await self.add_segment(
            speaker="agent",
            text=text,
            confidence=confidence
        )

    async def lead_speaking(self, text: str, confidence: float = 0.85):
        """Log when the lead speaks."""
        return await self.add_segment(
            speaker="lead",
            text=text,
            confidence=confidence
        )

    async def end_call(self) -> dict:
        """
        Mark call as ended and persist transcript.
        """
        url = f"{self.base_url}/api/agent/call/{self.call_id}/end"

        async with httpx.AsyncClient() as client:
            response = await client.post(url, headers=self._headers)
            response.raise_for_status()
            return response.json()

    async def update_status(self, status: str, details: Optional[dict] = None):
        """
        Update agent status.

        Args:
            status: "online", "offline", "busy", "error"
            details: Additional status details
        """
        url = f"{self.base_url}/api/agent/status"

        payload = {
            "agent_id": self.call_id,  # Use call_id as agent session identifier
            "status": status,
            "details": {
                "organization_id": self.organization_id,
                "call_id": self.call_id,
                **(details or {})
            }
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                url,
                json=payload,
                headers=self._headers
            )
            response.raise_for_status()
            return response.json()


class TranscriptStreamer:
    """
    Async context manager for streaming transcripts during a call.
    """

    def __init__(
        self,
        organization_id: str,
        call_id: str,
        base_url: str = None,
        api_key: str = None
    ):
        self.client = TranscriptStreamClient(
            base_url=base_url,
            api_key=api_key,
            organization_id=organization_id,
            call_id=call_id
        )
        self._buffer: List[dict] = []
        self._flush_task: Optional[asyncio.Task] = None

    async def __aenter__(self):
        """Start streaming session."""
        await self.client.update_status("busy", {"started_at": datetime.utcnow().isoformat()})
        self._flush_task = asyncio.create_task(self._periodic_flush())
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """End streaming session."""
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass

        # Flush remaining buffer
        await self._flush_buffer()

        # End call
        await self.client.end_call()

        # Update status
        await self.client.update_status(
            "online" if exc_type is None else "error",
            {
                "ended_at": datetime.utcnow().isoformat(),
                "error": str(exc_val) if exc_val else None
            }
        )

    async def log_agent(self, text: str, confidence: float = 0.95):
        """Log agent speech."""
        self._buffer.append({
            "speaker": "agent",
            "text": text,
            "confidence": confidence,
            "timestamp": datetime.utcnow().isoformat()
        })

    async def log_lead(self, text: str, confidence: float = 0.85):
        """Log lead speech."""
        self._buffer.append({
            "speaker": "lead",
            "text": text,
            "confidence": confidence,
            "timestamp": datetime.utcnow().isoformat()
        })

    async def _periodic_flush(self):
        """Periodically flush buffer every 2 seconds."""
        while True:
            try:
                await asyncio.sleep(2)
                await self._flush_buffer()
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"❌ Error flushing buffer: {e}")

    async def _flush_buffer(self):
        """Flush buffer to backend."""
        if not self._buffer:
            return

        buffer_copy = self._buffer.copy()
        self._buffer.clear()

        for entry in buffer_copy:
            try:
                await self.client.add_segment(
                    speaker=entry["speaker"],
                    text=entry["text"],
                    confidence=entry["confidence"]
                )
            except Exception as e:
                print(f"❌ Failed to send transcript: {e}")


# Simple usage example for LiveKit agent integration
class LiveKitTranscriptHandler:
    """
    Helper class for integrating with LiveKit agents.
    """

    def __init__(
        self,
        organization_id: str,
        call_id: str,
        base_url: str = None
    ):
        self.streamer = TranscriptStreamer(
            organization_id=organization_id,
            call_id=call_id,
            base_url=base_url
        )

    async def on_agent_speech(self, text: str):
        """Call this when agent speaks."""
        await self.streamer.log_agent(text)

    async def on_lead_speech(self, text: str):
        """Call this when lead speaks."""
        await self.streamer.log_lead(text)

    async def start(self):
        """Start streaming."""
        return await self.streamer.__aenter__()

    async def stop(self):
        """Stop streaming."""
        return await self.streamer.__aexit__(None, None, None)


# Factory function for easy integration
def create_transcript_streamer(
    organization_id: str,
    call_id: str,
    base_url: str = None
) -> TranscriptStreamer:
    """
    Create a transcript streamer for a call.

    Usage:
        async with create_transcript_streamer("org_id", "call_id") as streamer:
            await streamer.log_agent("Hello, how can I help?")
            await streamer.log_lead("I'm interested in your product")
    """
    return TranscriptStreamer(
        organization_id=organization_id,
        call_id=call_id,
        base_url=base_url
    )
