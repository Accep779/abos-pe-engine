#!/usr/bin/env python3
"""
Transcript Service

Handles real-time transcript streaming, storage, and search.
Integrates with WebSocket for live dashboard updates.
"""
import json
import asyncio
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from sqlalchemy.dialects.postgresql import insert

from models.call import Call, CallTranscript
from models.lead import Lead
from websocket_server import broadcast_transcript

logger = logging.getLogger(__name__)


class TranscriptService:
    """Service for managing call transcripts."""

    def __init__(self, db: AsyncSession, organization_id: str):
        self.db = db
        self.organization_id = organization_id
        self._sequence_counters: Dict[str, int] = {}  # call_id -> sequence number

    async def add_transcript_segment(
        self,
        call_id: str,
        speaker: str,  # "agent", "lead", "system"
        text: str,
        confidence: Optional[float] = None,
        word_timings: Optional[List[Dict]] = None,
        broadcast: bool = True
    ) -> CallTranscript:
        """Add a new transcript segment and optionally broadcast it."""
        # Get next sequence number
        if call_id not in self._sequence_counters:
            # Query existing count from database
            result = await self.db.execute(
                select(func.count(CallTranscript.id)).where(
                    CallTranscript.call_id == call_id
                )
            )
            self._sequence_counters[call_id] = result.scalar() or 0

        self._sequence_counters[call_id] += 1
        sequence_number = self._sequence_counters[call_id]

        # Create transcript segment
        transcript = CallTranscript(
            organization_id=self.organization_id,
            call_id=call_id,
            speaker=speaker,
            text=text,
            timestamp=datetime.utcnow(),
            confidence=str(confidence) if confidence else None,
            sequence_number=sequence_number,
            word_timings=word_timings
        )

        self.db.add(transcript)
        await self.db.flush()

        # Build segment data for broadcast
        segment_data = {
            "id": transcript.id,
            "call_id": call_id,
            "speaker": speaker,
            "text": text,
            "timestamp": transcript.timestamp.isoformat(),
            "confidence": confidence,
            "sequence_number": sequence_number,
            "word_timings": word_timings
        }

        # Broadcast to WebSocket if enabled
        if broadcast:
            try:
                await broadcast_transcript(
                    self.organization_id,
                    call_id,
                    segment_data
                )
            except Exception as e:
                logger.warning(f"Failed to broadcast transcript: {e}")

        logger.debug(f"Added transcript segment #{sequence_number} for call {call_id}")
        return transcript

    async def add_transcript_batch(
        self,
        call_id: str,
        segments: List[Dict[str, Any]],
        broadcast: bool = True
    ) -> List[CallTranscript]:
        """Add multiple transcript segments in batch."""
        transcripts = []
        segment_data_list = []

        # Get starting sequence number
        if call_id not in self._sequence_counters:
            result = await self.db.execute(
                select(func.count(CallTranscript.id)).where(
                    CallTranscript.call_id == call_id
                )
            )
            self._sequence_counters[call_id] = result.scalar() or 0

        start_sequence = self._sequence_counters[call_id]

        for idx, segment in enumerate(segments):
            sequence_number = start_sequence + idx + 1

            transcript = CallTranscript(
                organization_id=self.organization_id,
                call_id=call_id,
                speaker=segment.get("speaker", "unknown"),
                text=segment.get("text", ""),
                timestamp=segment.get("timestamp") or datetime.utcnow(),
                confidence=str(segment.get("confidence")) if segment.get("confidence") else None,
                sequence_number=sequence_number,
                word_timings=segment.get("word_timings")
            )

            self.db.add(transcript)
            transcripts.append(transcript)

            segment_data_list.append({
                "id": transcript.id,
                "call_id": call_id,
                "speaker": segment.get("speaker"),
                "text": segment.get("text"),
                "timestamp": transcript.timestamp.isoformat(),
                "confidence": segment.get("confidence"),
                "sequence_number": sequence_number,
                "word_timings": segment.get("word_timings")
            })

        try:
            await self.db.commit()
            # Reset sequence counter after successful commit
            self._sequence_counters[call_id] = start_sequence + len(segments)
        except Exception as e:
            await self.db.rollback()
            logger.error(f"Failed to commit transcript batch: {e}")
            raise

        # Broadcast all segments after successful commit
        if broadcast and segment_data_list:
            try:
                for segment_data in segment_data_list:
                    await broadcast_transcript(
                        self.organization_id,
                        call_id,
                        segment_data
                    )
            except Exception as e:
                logger.warning(f"Failed to broadcast transcript batch: {e}")

        return transcripts

    async def get_call_transcript(
        self,
        call_id: str,
        include_word_timings: bool = False
    ) -> List[Dict[str, Any]]:
        """Get full transcript for a call."""
        result = await self.db.execute(
            select(CallTranscript).where(
                CallTranscript.call_id == call_id,
                CallTranscript.organization_id == self.organization_id
            ).order_by(CallTranscript.sequence_number)
        )

        transcripts = result.scalars().all()

        return [
            {
                "id": t.id,
                "speaker": t.speaker,
                "text": t.text,
                "timestamp": t.timestamp.isoformat() if t.timestamp else None,
                "confidence": float(t.confidence) if t.confidence else None,
                "sequence_number": t.sequence_number,
                "word_timings": t.word_timings if include_word_timings else None
            }
            for t in transcripts
        ]

    async def search_transcripts(
        self,
        query: str,
        call_ids: Optional[List[str]] = None,
        speaker: Optional[str] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        limit: int = 50,
        offset: int = 0
    ) -> Dict[str, Any]:
        """Search transcripts by text content."""
        # Build base query
        base_query = select(CallTranscript).where(
            CallTranscript.organization_id == self.organization_id,
            CallTranscript.text.ilike(f"%{query}%")
        )

        # Apply filters
        if call_ids:
            base_query = base_query.where(CallTranscript.call_id.in_(call_ids))
        if speaker:
            base_query = base_query.where(CallTranscript.speaker == speaker)
        if start_time:
            base_query = base_query.where(CallTranscript.timestamp >= start_time)
        if end_time:
            base_query = base_query.where(CallTranscript.timestamp <= end_time)

        # Get total count
        count_query = select(func.count(CallTranscript.id)).select_from(base_query.subquery())
        result = await self.db.execute(count_query)
        total = result.scalar()

        # Get results with pagination
        query = base_query.order_by(desc(CallTranscript.timestamp)).offset(offset).limit(limit)
        result = await self.db.execute(query)
        transcripts = result.scalars().all()

        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "results": [
                {
                    "id": t.id,
                    "call_id": t.call_id,
                    "speaker": t.speaker,
                    "text": t.text,
                    "timestamp": t.timestamp.isoformat() if t.timestamp else None,
                    "confidence": float(t.confidence) if t.confidence else None,
                    "sequence_number": t.sequence_number
                }
                for t in transcripts
            ]
        }

    async def generate_summary(self, call_id: str) -> str:
        """Generate a summary from transcript segments."""
        result = await self.db.execute(
            select(CallTranscript).where(
                CallTranscript.call_id == call_id,
                CallTranscript.organization_id == self.organization_id
            ).order_by(CallTranscript.sequence_number)
        )

        transcripts = result.scalars().all()

        if not transcripts:
            return "No transcript available."

        # Build conversation text
        conversation = []
        for t in transcripts:
            speaker_label = "AI" if t.speaker == "agent" else "Lead" if t.speaker == "lead" else "System"
            conversation.append(f"{speaker_label}: {t.text}")

        return "\n".join(conversation)

    async def get_talk_time_stats(self, call_id: str) -> Dict[str, Any]:
        """Calculate talk time statistics from transcript."""
        result = await self.db.execute(
            select(CallTranscript).where(
                CallTranscript.call_id == call_id,
                CallTranscript.organization_id == self.organization_id,
                CallTranscript.speaker.in_(["agent", "lead"])
            ).order_by(CallTranscript.sequence_number)
        )

        transcripts = result.scalars().all()

        agent_segments = [t for t in transcripts if t.speaker == "agent"]
        lead_segments = [t for t in transcripts if t.speaker == "lead"]

        # Estimate talk time based on word count (approx 130 words per minute)
        WORDS_PER_MINUTE = 130
        WORDS_PER_SECOND = WORDS_PER_MINUTE / 60

        agent_words = sum(len(t.text.split()) for t in agent_segments)
        lead_words = sum(len(t.text.split()) for t in lead_segments)

        return {
            "agent_segments": len(agent_segments),
            "lead_segments": len(lead_segments),
            "total_segments": len(transcripts),
            "estimated_agent_talk_time": int(agent_words / WORDS_PER_SECOND),
            "estimated_lead_talk_time": int(lead_words / WORDS_PER_SECOND),
            "agent_word_count": agent_words,
            "lead_word_count": lead_words
        }


class TranscriptStreamer:
    """Handles streaming transcript segments from the agent to the database."""

    def __init__(self, db: AsyncSession, organization_id: str, call_id: str, lead_id: str = None):
        self.db = db
        self.organization_id = organization_id
        self.call_id = call_id
        self.lead_id = lead_id
        self.service = TranscriptService(db, organization_id)
        self._buffer: List[Dict[str, Any]] = []
        self._buffer_lock = asyncio.Lock()
        self._flush_task: Optional[asyncio.Task] = None
        self._flush_interval = 2.0  # Flush every 2 seconds

    async def start(self):
        """Start the transcript streamer."""
        self._flush_task = asyncio.create_task(self._flush_loop())
        logger.info(f"Started transcript streamer for call {self.call_id}")

    async def stop(self):
        """Stop the transcript streamer and flush remaining buffer."""
        if self._flush_task:
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass

        # Final flush
        await self._flush_buffer()
        logger.info(f"Stopped transcript streamer for call {self.call_id}")

    async def add_segment(
        self,
        speaker: str,
        text: str,
        confidence: Optional[float] = None,
        word_timings: Optional[List[Dict]] = None
    ):
        """Add a segment to the buffer for batching."""
        async with self._buffer_lock:
            self._buffer.append({
                "speaker": speaker,
                "text": text,
                "timestamp": datetime.utcnow(),
                "confidence": confidence,
                "word_timings": word_timings
            })

    async def _flush_loop(self):
        """Background task to periodically flush the buffer."""
        while True:
            try:
                await asyncio.sleep(self._flush_interval)
                await self._flush_buffer()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in transcript flush loop: {e}")

    async def _flush_buffer(self):
        """Flush buffered segments to database."""
        async with self._buffer_lock:
            if not self._buffer:
                return

            segments = self._buffer.copy()
            self._buffer.clear()

        try:
            await self.service.add_transcript_batch(
                self.call_id,
                segments,
                broadcast=True
            )
        except Exception as e:
            logger.error(f"Failed to flush transcript buffer: {e}")
            # Re-add segments to buffer for retry
            async with self._buffer_lock:
                self._buffer.extend(segments)


async def create_transcript_streamer(
    db: AsyncSession,
    organization_id: str,
    call_id: str,
    lead_id: str = None
) -> TranscriptStreamer:
    """Factory function to create and start a transcript streamer."""
    streamer = TranscriptStreamer(db, organization_id, call_id, lead_id)
    await streamer.start()
    return streamer
