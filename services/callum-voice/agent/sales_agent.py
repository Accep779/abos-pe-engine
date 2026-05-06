#!/usr/bin/env python3
"""
LiveKit AI Sales Qualification Agent - Skill-Based Version

This agent uses the skill engine to dynamically load and execute skills
from .skill.md files. The qualification flow is no longer hardcoded but
configured via skills/qualification.skill.md.
"""
import asyncio
import os
import sys
import json
import uuid
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from datetime import datetime

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from livekit import rtc
from livekit.agents import (
    AutoSubscribe,
    JobContext,
    WorkerOptions,
    cli,
    llm,
)
from livekit.agents.voice_assistant import VoiceAssistant
from livekit.plugins import deepgram, elevenlabs, openai, turn_detector

# Skill engine imports
from skills import get_engine, SkillEngine
from skills.base_skill import SkillState as AgentSkillState, Tool
from skills.skill_registry import get_registry
from .supervisor import Supervisor

# Import built-in skills
from skills.builtin.greeting import GreetingSkill
from skills.builtin.qualification import QualificationSkill
from skills.builtin.closing import ClosingSkill
from skills.builtin.hubspot_sync import HubSpotSyncSkill
from skills.builtin.setter import SetterSkill
from skills.builtin.pe_seller_qualification import PESellerQualificationSkill

# Integration imports
from integrations.personal_number import get_personal_number_config

# Database imports (optional - for persistence)
try:
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))
    from services.skill_state_service import SkillStateService
    from services.transcript_service import TranscriptService, TranscriptStreamer
    from services.rag_service import RAGService
    from database import AsyncSessionLocal
    DATABASE_AVAILABLE = True
except ImportError:
    DATABASE_AVAILABLE = False
    print("[WARN] Database service not available - skill state will not persist")


@dataclass
class CallContext:
    """Context for a single call session."""
    call_id: str
    organization_id: str
    lead_id: Optional[str] = None
    caller_phone: str = ""
    caller_name: str = ""
    state: Dict[str, Any] = field(default_factory=dict)
    transcript: List[Dict[str, Any]] = field(default_factory=list)
    current_skill: Optional[str] = None
    skill_stack: List[str] = field(default_factory=list)


class SkillBasedSalesAgent:
    """Sales agent that uses the skill engine for dynamic behavior."""

    def __init__(
        self,
        prompt_variant: str = None,
        skills_dir: Optional[Path] = None,
        enable_hot_reload: bool = False,
        db_session = None,
        organization_id: str = "default"
    ):
        self.prompt_variant = prompt_variant or os.getenv("PROMPT_VARIANT", "default")
        self.skills_dir = skills_dir or Path(__file__).parent.parent / "skills"
        
        # Add user's .gemini/skills directory
        self.user_skills_dir = Path.home() / ".gemini" / "skills"
        self.extra_skills_dirs = [self.user_skills_dir]
        
        self.engine: Optional[SkillEngine] = None
        self.call_contexts: Dict[str, CallContext] = {}
        self._enable_hot_reload = enable_hot_reload

        # Database integration for state persistence
        self.db_session = db_session
        self.organization_id = organization_id
        self.state_service = None
        if DATABASE_AVAILABLE and db_session:
            self.state_service = SkillStateService(db_session, organization_id)
            
        # Initialize Supervisor (Routing Brain)
        llm_provider = os.getenv("LLM_PROVIDER", "openai")
        if llm_provider == "ollama":
            ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
            if not ollama_url.startswith("http"):
                ollama_url = f"http://{ollama_url}"
            # Ensure URL ends with /v1 for OpenAI client compatibility if needed, 
            # but usually for ChatCompletions it might need adjustment. 
            # However, Supervisor uses AsyncOpenAI.
            # Standard Ollama OpenAI-compatible endpoint is /v1
            if not ollama_url.endswith("/v1"):
                ollama_base_url = f"{ollama_url}/v1"
            else:
                ollama_base_url = ollama_url
                
            self.supervisor = Supervisor(
                model=os.getenv("OLLAMA_MODEL", "minimax-m2.5:cloud"),
                base_url=ollama_base_url,
                api_key="ollama"
            )
        else:
            self.supervisor = Supervisor(model="gpt-4o")

        # Personal Number Integration
        self.personal_number_bridge = get_personal_number_config()
        if self.personal_number_bridge:
            print(f"[PERSONAL NUMBER] Enabled for {self.personal_number_bridge.personal_number}")

    async def initialize(self) -> None:
        """Initialize the skill engine and load skills."""
        # Create and initialize skill engine
        self.engine = get_engine(
            skills_dir=self.skills_dir,
            extra_skills_dirs=self.extra_skills_dirs,
            hot_reload=self._enable_hot_reload
        )
        await self.engine.initialize()

        # Personal Number Setup Guide
        if self.personal_number_bridge:
            await self.personal_number_bridge.setup_call_forwarding()
            # In a real scenario, we might want to wait for user confirmation or just proceed
            # For now, we just print the instructions so they see them on startup

        # Register built-in skill classes
        self.engine.register_skill_class("greeting", GreetingSkill)
        self.engine.register_skill_class("qualification", QualificationSkill)
        self.engine.register_skill_class("setter", SetterSkill)
        self.engine.register_skill_class("closing", ClosingSkill)
        self.engine.register_skill_class("hubspot_sync", HubSpotSyncSkill)
        # PE-specific seller qualification (outbound calls from Cephly)
        self.engine.register_skill_class("pe_seller_qualification", PESellerQualificationSkill)

        # Load all skills
        loaded = self.engine.load_all()

        # Log loaded skills
        print(f"[SKILL ENGINE] Loaded {len(loaded)} skill(s):")
        for name, skill in loaded.items():
            tools = [t.name for t in self.engine.registry.get_skill_tools(name)]
            print(f"  - {name} v{skill.version} ({len(tools)} tool(s): {', '.join(tools)})")

    def _build_system_prompt(self, call_context: CallContext) -> str:
        """Build system prompt using skill engine."""
        # Get prompts from all loaded skills
        skill_prompts = self.engine.get_system_prompts()

        # Build dynamic context
        context = {
            "call_id": call_context.call_id,
            "organization_id": call_context.organization_id,
            "caller_name": call_context.caller_name or "Unknown",
            "caller_phone": call_context.caller_phone,
            "lead_id": call_context.lead_id or "",
            **call_context.state  # Merge skill state
        }

        # Base system prompt with personality and guardrails
        base_prompt = f"""You are an elite AI Sales Agent named 'Alex'.
Your role is to qualify leads for {context['organization_id']} in a professional, conversational manner.

CORE PERSONA:
- Tone: Professional, warm, empathetic, but business-focused.
- Voice: Clear, concise, and natural. Avoid "AI" sounding phrases like "I understand" or "That is interesting."
- Style: You are a consultant, not a telemarketer. You help people solve problems.

CONVERSATION GUARDRAILS:
1. Keep responses under 2-3 sentences max. Be brief.
2. Ask only ONE question at a time.
3. If the user interrupts, stop talking immediately (handle via interruption mode).
4. Never mention you are an AI unless explicitly asked. If asked, say "I'm a virtual assistant for {context['organization_id']}."
5. Never be pushy or aggressive. If they aren't interested, respect that.

OBJECTION HANDLING FRAMEWORK:
If the user objects (e.g., "I'm busy", "Not interested", "Too expensive"):
1. Acknowledge: "I hear you."
2. Validate: "That makes sense."
3. Pivot/Permission: "Would it be okay if I just sent you an email instead?"

DO-NOT-SAY LIST:
- "I hope you are doing well today" (Too generic)
- "Is now a good time?" ( invites a "No")
- "Cheapest" (Use "Cost-effective" or "High value")
- Competitor names (Never disparage competitors)

Current call context:
- Call ID: {context['call_id']}
- Caller: {context['caller_name']} ({context['caller_phone']})
- Organization: {context['organization_id']}

Agent Memory (Notes from previous interactions):
"""
        
        # Add agent notes if they exist
        notes = call_context.state.get('agent_notes', {})
        if notes:
            for topic, note_content in notes.items():
                base_prompt += f"\n[{topic.upper()}]\n{note_content}\n"
        else:
            base_prompt += "\nNo notes saved yet.\n"
            
        base_prompt += "\nAvailable skills and their tools:\n"

        # Add skill-specific prompts
        for skill_name in self.engine.registry.list_skills():
            skill = self.engine.registry.get_skill(skill_name)
            tools = self.engine.registry.get_skill_tools(skill_name)

            base_prompt += f"\n[{skill_name}]\n"
            base_prompt += f"  Description: {skill.config.description if skill.config else 'N/A'}\n"
            base_prompt += "  Tools:\n"
            for tool in tools:
                base_prompt += f"    - {tool.name}: {tool.description}\n"

        # Add skill-specific prompt templates
        for prompt in skill_prompts:
            if prompt:
                base_prompt += f"\n\n{prompt}"

        return base_prompt

    def _get_openai_tools(self) -> List[Dict[str, Any]]:
        """Get all tools formatted for OpenAI function calling."""
        return self.engine.get_openai_tools()

    async def _handle_tool_call(
        self,
        call_context: CallContext,
        tool_name: str,
        tool_params: Dict[str, Any]
    ) -> Any:
        """Handle a tool call from the voice assistant."""
        print(f"[TOOL CALL] {tool_name}({json.dumps(tool_params)})")

        import time
        start_time = time.time()

        # Create skill state for execution
        execution_id = f"{call_context.call_id}_{uuid.uuid4().hex[:8]}"
        state = AgentSkillState(
            skill_name=tool_name.split('.')[0] if '.' in tool_name else 'general',
            execution_id=execution_id,
            data=call_context.state
        )

        result = None
        success = True
        error_msg = None

        try:
            # Execute the tool through the skill registry
            result = await self.engine.registry.execute_tool(tool_name, tool_params, state)

            # Update call context state with any changes from skill
            call_context.state.update(state.data)

            print(f"[TOOL RESULT] {result}")

            # Persist state to database if available
            if self.state_service:
                try:
                    await self._persist_skill_state(call_context, tool_name, state)
                except Exception as db_error:
                    print(f"[DB WARN] Failed to persist state: {db_error}")

            # Handle special events
            await self._handle_skill_events(call_context, tool_name, result)

        except Exception as e:
            print(f"[TOOL ERROR] {e}")
            success = False
            error_msg = str(e)
            result = {"error": str(e)}

        # Record execution in database if available
        if self.state_service:
            try:
                duration_ms = int((time.time() - start_time) * 1000)
                await self.state_service.record_skill_execution(
                    skill_name=tool_name.split('.')[0] if '.' in tool_name else 'general',
                    tool_name=tool_name.split('.')[-1] if '.' in tool_name else tool_name,
                    input_data=tool_params,
                    output_data=result if isinstance(result, dict) else {"result": str(result)},
                    call_id=call_context.call_id,
                    lead_id=call_context.lead_id,
                    state_snapshot=state.data,
                    duration_ms=duration_ms,
                    success=success,
                    error_message=error_msg
                )
                print(f"[DB] Recorded execution of {tool_name}")
            except Exception as db_error:
                print(f"[DB WARN] Failed to record execution: {db_error}")

        return result

    async def _persist_skill_state(
        self,
        call_context: CallContext,
        tool_name: str,
        state: AgentSkillState
    ) -> None:
        """Persist skill state to database."""
        if not self.state_service:
            return

        skill_name = tool_name.split('.')[0] if '.' in tool_name else 'general'

        # Save state to database
        await self.state_service.save_skill_state(
            skill_name=skill_name,
            state_data=state.data,
            call_id=call_context.call_id,
            lead_id=call_context.lead_id,
            execution_id=state.execution_id
        )

        print(f"[DB] Saved skill state for {skill_name}")

        # If qualification completed, update lead
        if skill_name == "qualification" and call_context.lead_id:
            if state.data.get("qualification_completed") or state.data.get("qualification_score"):
                try:
                    await self.state_service.update_lead_qualification(
                        lead_id=call_context.lead_id,
                        qualification_data=state.data
                    )
                    print(f"[DB] Updated lead {call_context.lead_id} qualification")
                except Exception as e:
                    print(f"[DB WARN] Failed to update lead: {e}")

    async def _load_skill_state(
        self,
        call_context: CallContext,
        skill_name: str
    ) -> Dict[str, Any]:
        """Load skill state from database for resuming calls.

        If lead_id exists, loads the most recent state for that lead.
        Otherwise, returns empty state for fresh start.
        """
        if not self.state_service:
            return {}

        # If no lead_id, this is a fresh call - no state to load
        if not call_context.lead_id:
            print(f"[DB] No lead_id, starting fresh {skill_name} state")
            return {}

        try:
            # Load most recent state for this lead
            state_data = await self.state_service.load_skill_state(
                skill_name=skill_name,
                lead_id=call_context.lead_id,
                default_data={}
            )

            if state_data:
                print(f"[DB] Loaded {skill_name} state for lead {call_context.lead_id}")
                # Check if qualification was already completed
                if skill_name == "qualification" and state_data.get("qualification_completed"):
                    print(f"[DB] Lead {call_context.lead_id} already qualified, will skip to closing")
                    call_context.state["skip_to_closing"] = True
            else:
                print(f"[DB] No previous {skill_name} state for lead {call_context.lead_id}")

            return state_data

        except Exception as e:
            print(f"[DB WARN] Failed to load skill state: {e}")
            return {}

    async def _handle_skill_events(
        self,
        call_context: CallContext,
        tool_name: str,
        result: Any
    ) -> None:
        """Handle events emitted by skills."""
        # Extract skill name from tool name
        skill_name = tool_name.split('.')[0] if '.' in tool_name else 'general'

        # Handle greeting completion
        if skill_name == "greeting" and tool_name.endswith(".confirm_identity"):
            if isinstance(result, dict) and result.get("confirmed"):
                call_context.caller_name = call_context.state.get("caller_name", "")
                print(f"[EVENT] Caller identified: {call_context.caller_name}")

                # Consult Supervisor for next step instead of hardcoded 'qualification'
                # await self._transition_skill(call_context, "qualification")
                await self._consult_supervisor(call_context)

        # Handle qualification completion
        elif skill_name == "qualification":
            if tool_name.endswith(".record_answer"):
                # Progress in qualification - could broadcast to WebSocket
                pass
            elif tool_name.endswith(".calculate_score"):
                if isinstance(result, dict):
                    score = result.get("score", 0)
                    recommendation = result.get("recommendation", "cold")
                    call_context.state["qualification_score"] = score
                    call_context.state["recommendation"] = recommendation
                    print(f"[EVENT] Lead scored: {score} ({recommendation})")

                    # Broadcast to WebSocket if available
                    await self._broadcast_event("lead.qualified", {
                        "call_id": call_context.call_id,
                        "lead_id": call_context.lead_id,
                        "score": score,
                        "recommendation": recommendation
                    })

                    # Trigger HubSpot sync for qualified leads
                    if call_context.lead_id and recommendation in ["hot", "warm"]:
                        await self._trigger_hubspot_sync(call_context)

            elif tool_name.endswith(".escalate_to_human"):
                if isinstance(result, dict) and result.get("escalated"):
                    print(f"[EVENT] Lead escalated to human agent")
                    await self._broadcast_event("lead.escalated", {
                        "call_id": call_context.call_id,
                        "lead_id": call_context.lead_id,
                        "reason": result.get("reason", "")
                    })

        # Handle call completion
        elif skill_name == "closing" and tool_name.endswith(".record_outcome"):
            print(f"[EVENT] Call completed: {result}")
            await self._broadcast_event("call.completed", {
                "call_id": call_context.call_id,
                "lead_id": call_context.lead_id,
                "outcome": result.get("outcome") if isinstance(result, dict) else "unknown",
                "duration": len(call_context.transcript)
            })

    async def _trigger_hubspot_sync(self, call_context: CallContext) -> None:
        """Trigger HubSpot sync for a qualified lead."""
        try:
            # Get lead data from state
            qualification_data = {
                "score": call_context.state.get("qualification_score", 0),
                "recommendation": call_context.state.get("recommendation", "cold"),
                "bant_criteria": call_context.state.get("bant_criteria", {}),
                "responses": call_context.state.get("responses", {})
            }

            # Build sync parameters
            sync_params = {
                "lead_id": call_context.lead_id,
                "name": call_context.caller_name or call_context.state.get("caller_name", "Unknown"),
                "email": call_context.state.get("caller_email"),
                "phone": call_context.caller_phone,
                "company": call_context.state.get("caller_company"),
                "status": call_context.state.get("recommendation", "cold"),
                "temperature": call_context.state.get("recommendation", "cold"),
                "qualification_data": qualification_data
            }

            # Execute the HubSpot sync tool
            result = await self.engine.registry.execute_tool(
                "hubspot_sync.sync_lead_to_hubspot",
                sync_params,
                AgentSkillState(
                    skill_name="hubspot_sync",
                    execution_id=f"{call_context.call_id}_hubspot",
                    data=call_context.state
                )
            )

            print(f"[HUBSPOT SYNC] Lead {call_context.lead_id}: {result.get('message', 'Sync completed')}")

            # Update state with HubSpot IDs
            if result.get("contact_id"):
                call_context.state["hubspot_contact_id"] = result["contact_id"]
            if result.get("deal_id"):
                call_context.state["hubspot_deal_id"] = result["deal_id"]
            call_context.state["hubspot_synced"] = True

            # Broadcast sync event
            await self._broadcast_event("crm.synced", {
                "call_id": call_context.call_id,
                "lead_id": call_context.lead_id,
                "contact_id": result.get("contact_id"),
                "deal_id": result.get("deal_id"),
                "is_new_contact": result.get("is_new_contact", False)
            })

        except Exception as e:
            print(f"[HUBSPOT SYNC ERROR] {e}")
            # Don't fail the call if HubSpot sync fails
            # The lead is still qualified in our system

    async def _add_transcript_segment(
        self,
        call_context: CallContext,
        speaker: str,
        text: str,
        confidence: float = None
    ) -> None:
        """Add a transcript segment and broadcast it."""
        segment = {
            "speaker": speaker,  # "agent" or "lead"
            "text": text,
            "timestamp": datetime.utcnow().isoformat(),
            "confidence": confidence,
            "sequence": len(call_context.transcript)
        }

        # Add to call transcript
        call_context.transcript.append(segment)

        # Broadcast to WebSocket
        await self._broadcast_event("transcript.new", {
            "call_id": call_context.call_id,
            "lead_id": call_context.lead_id,
            "segment": segment
        })

        print(f"[TRANSCRIPT] {speaker}: {text[:80]}...")

    async def _persist_transcript(self, call_context: CallContext) -> None:
        """Persist transcript to database via service."""
        if not self.state_service or not call_context.transcript:
            return

        try:
            # Import here to avoid circular dependency
            import sys
            sys.path.insert(0, str(Path(__file__).parent.parent / "backend"))
            from services.transcript_service import TranscriptService

            # We need a DB session - for now just log
            print(f"[TRANSCRIPT] Would persist {len(call_context.transcript)} segments for call {call_context.call_id}")

        except Exception as e:
            print(f"[TRANSCRIPT PERSIST ERROR] {e}")

    async def _transition_skill(self, call_context: CallContext, new_skill: str) -> None:
        """Transition to a new skill in the conversation flow."""
        if call_context.current_skill:
            call_context.skill_stack.append(call_context.current_skill)

        call_context.current_skill = new_skill
        call_context.state["current_skill"] = new_skill
        print(f"[SKILL TRANSITION] -> {new_skill}")

    async def _consult_supervisor(self, call_context: CallContext) -> None:
        """Ask Supervisor what to do next based on transcript and compact old context if needed."""
        # 1. Prepare context with compaction
        total_turns = len(call_context.transcript)
        recent_turns_count = 10
        
        # Compaction logic: If we have many turns, summarize the older ones
        if total_turns > 20:
            old_turns = call_context.transcript[:-recent_turns_count]
            recent_turns = call_context.transcript[-recent_turns_count:]
            
            # Simple summarization request (in production, use a dedicated cheap model call)
            # For now, we store a structural marker. If a summary doesn't exist, we'd generate one.
            if not call_context.state.get("transcript_summary"):
                old_text = "\n".join([f"{s['speaker']}: {s['text']}" for s in old_turns])
                print(f"[COMPACTION] Summarizing {len(old_turns)} old turns to prevent context rot...")
                
                # Mock LLM summarization for the older context
                # Real implementation would await assistant_llm.generate() or supervisor
                summary = f"Call started with {call_context.caller_name}. Covered initial greeting and moved into {call_context.current_skill}."
                call_context.state["transcript_summary"] = summary
            
            # Build the transcript text for the supervisor using the summary + recent turns
            transcript_text = f"[PREVIOUS CONTEXT SUMMARY]\n{call_context.state['transcript_summary']}\n\n[RECENT TRANSCRIPT]\n"
            transcript_text += "\n".join([f"{s['speaker']}: {s['text']}" for s in recent_turns])
            
        else:
            # We are under the compaction limit
            transcript_text = "\n".join([f"{s['speaker']}: {s['text']}" for s in call_context.transcript[-recent_turns_count:]])
            
        last_msg = call_context.transcript[-1]['text'] if call_context.transcript else ""
        
        # 2. Ask Supervisor
        print(f"[SUPERVISOR] Consulting on {call_context.current_skill}...")
        decision = await self.supervisor.decide_next_step(
            current_skill=call_context.current_skill or "greeting",
            transcript_summary=transcript_text,
            last_user_message=last_msg,
            session_state=call_context.state
        )
        
        # 3. Act on decision
        print(f"[SUPERVISOR] Decision: {decision.model_dump_json()}")
        
        if decision.should_switch and decision.next_skill != call_context.current_skill:
            print(f"[SUPERVISOR] Switching to {decision.next_skill} (Reason: {decision.reasoning})")
            await self._transition_skill(call_context, decision.next_skill)


    async def _broadcast_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Broadcast an event to the WebSocket server."""
        try:
            # Import here to avoid circular dependency
            import aiohttp

            # This would connect to the WebSocket server
            # For now, just log the event
            print(f"[BROADCAST] {event_type}: {json.dumps(data)}")

            # In production, this would send to websocket_server.py
            # async with aiohttp.ClientSession() as session:
            #     await session.post(
            #         "http://localhost:8000/api/internal/events",
            #         json={"type": event_type, "data": data}
            #     )

        except Exception as e:
            print(f"[BROADCAST ERROR] {e}")

    async def entrypoint(self, ctx: JobContext):
        """Main entry point for the voice agent."""
        # Initialize on first call
        if not self.engine:
            await self.initialize()

        # Connect to the room
        await ctx.connect(auto_subscribe=AutoSubscribe.AUDIO_ONLY)

        # Get call metadata from LiveKit
        room_name = ctx.room.name
        metadata = ctx.room.metadata or {}

        # Create call context
        call_id = str(uuid.uuid4())
        call_context = CallContext(
            call_id=call_id,
            organization_id=metadata.get("organization_id", "default"),
            lead_id=metadata.get("lead_id"),
            caller_phone=metadata.get("caller_phone", ""),
            caller_name=metadata.get("caller_name", ""),
        )
        self.call_contexts[call_id] = call_context

        print(f"[CALL STARTED] {call_id} - Room: {room_name}")

        # Load previous skill state if resuming a call with existing lead
        if self.state_service and call_context.lead_id:
            print(f"[CALL] Loading previous state for lead {call_context.lead_id}")

            # Load qualification state (most important for resuming)
            qual_state = await self._load_skill_state(call_context, "qualification")
            if qual_state:
                # Merge qualification state into call context
                call_context.state.update(qual_state)
                print(f"[CALL] Restored qualification progress: q{qual_state.get('current_question', 0)}/{qual_state.get('total_questions', 5)}")

            # Load greeting state (to know if we've greeted this lead before)
            greeting_state = await self._load_skill_state(call_context, "greeting")
            if greeting_state:
                call_context.state.update(greeting_state)
                # If already greeted and identified, we know their name
                if greeting_state.get("caller_identified"):
                    call_context.caller_name = greeting_state.get("caller_name", call_context.caller_name)
                    print(f"[CALL] Restored caller identity: {call_context.caller_name}")

        # --- AUDIT REMEDIATION: Initialize Database Services ---
        db_session = None
        streamer = None
        rag_service = None
        if DATABASE_AVAILABLE:
            db_session = AsyncSessionLocal()
            streamer = TranscriptStreamer(db_session, call_context.organization_id, call_context.call_id, call_context.lead_id)
            await streamer.start()
            rag_service = RAGService(db_session, call_context.organization_id)

        # Build system prompt with skill context
        system_prompt = self._build_system_prompt(call_context)

        # Get tools for OpenAI function calling
        tools = self._get_openai_tools()



        # Configure LLM based on provider
        llm_provider = os.getenv("LLM_PROVIDER", "openai")
        if llm_provider == "ollama":
            ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
            if not ollama_url.startswith("http"):
                ollama_url = f"http://{ollama_url}"
            # Ensure URL ends with /v1 for OpenAI client compatibility
            if not ollama_url.endswith("/v1"):
                ollama_base_url = f"{ollama_url}/v1"
            else:
                ollama_base_url = ollama_url

            print(f"[LLM] Using Ollama at {ollama_base_url} with model: {os.getenv('OLLAMA_MODEL', 'minimax-m2.5:cloud')}")
            assistant_llm = openai.LLM(
                base_url=ollama_base_url,
                api_key="ollama",
                model=os.getenv("OLLAMA_MODEL", "minimax-m2.5:cloud"),
                temperature=0.7,
            )
        else:
            assistant_llm = openai.LLM(
                model="gpt-4o-mini",
                temperature=0.7,
            )

        # Create the voice assistant with skills
        assistant = VoiceAssistant(
            vad=turn_detector.EOVAD(),
            stt=deepgram.STT(),
            llm=assistant_llm,
            tts=elevenlabs.TTS(
                voice_id="21m00Tcm4TlvDq8ikWAM",
                model_id="eleven_turbo_v2"
            ),
            chat_ctx=llm.ChatContext().append(
                role="system",
                text=system_prompt
            ),
        )

        # Set up tool handling
        if tools:
            # Configure function calling in the LLM
            # For Ollama, function calling might be limited depending on the model
            # Configure function calling in the LLM
            # For Ollama, function calling might be limited depending on the model
            if llm_provider == "ollama":
                ollama_url = os.getenv("OLLAMA_HOST", "http://localhost:11434")
                if not ollama_url.startswith("http"):
                    ollama_url = f"http://{ollama_url}"
                if not ollama_url.endswith("/v1"):
                    ollama_base_url = f"{ollama_url}/v1"
                else:
                    ollama_base_url = ollama_url

                assistant._llm = openai.LLM(
                    base_url=ollama_base_url,
                    api_key="ollama",
                    model=os.getenv("OLLAMA_MODEL", "minimax-m2.5:cloud"),
                    temperature=0.7,
                )
            else:
                assistant._llm = openai.LLM(
                    model="gpt-4o-mini",
                    temperature=0.7,
                )

        # Start the assistant
        assistant.start(ctx.room)

        # --- AUDIT REMEDIATION: Connect Transcript Streamer & Heartbeat ---
        if streamer:
            @assistant.on("user_speech_committed")
            def on_user_speech(msg: llm.ChatMessage):
                if isinstance(msg.content, str):
                    asyncio.create_task(streamer.add_segment("lead", msg.content))
                    # Trigger RAG context update in background
                    if rag_service:
                        asyncio.create_task(self._update_rag_context(assistant, rag_service, msg.content))

            @assistant.on("agent_speech_committed")
            def on_agent_speech(msg: llm.ChatMessage):
                if isinstance(msg.content, str):
                    asyncio.create_task(streamer.add_segment("agent", msg.content))

        # Start Heartbeat
        heartbeat_task = asyncio.create_task(self._presence_heartbeat(call_context.organization_id, call_id))

        # Initial greeting using greeting skill
        await asyncio.sleep(1)

        # Determine starting skill based on loaded state
        if call_context.state.get("skip_to_closing"):
            # Lead already qualified - skip to closing
            print("[CALL] Lead already qualified, skipping to closing")
            await self._transition_skill(call_context, "closing")
            await assistant.say(
                f"Hi {call_context.caller_name or 'there'}! Welcome back. "
                f"I see we've already discussed your needs. Let's move forward!"
            )
        elif call_context.state.get("caller_identified") and call_context.state.get("greeting_completed"):
            # Returning caller already identified - resume qualification
            print(f"[CALL] Returning caller {call_context.caller_name}, resuming qualification")
            await self._transition_skill(call_context, "qualification")
            await assistant.say(
                f"Welcome back {call_context.caller_name}! "
                f"Let's continue where we left off. You were telling me about..."
            )
        else:
            # New call or not yet identified - start with greeting
            await self._transition_skill(call_context, "greeting")

            # Get greeting prompt from skill
            greeting_skill = self.engine.registry.get_skill("greeting")
            if greeting_skill:
                greeting_prompt = greeting_skill.get_prompt()
                if greeting_prompt:
                    # Render with context
                    greeting_message = greeting_prompt.replace("{{caller_name}}", call_context.caller_name or "there")
                    await assistant.say(greeting_message.split("\n")[0])  # First line only
                else:
                    await assistant.say(
                        f"Hello! This is Alex from our sales team. "
                        f"May I ask who's calling?"
                    )
            else:
                await assistant.say(
                    "Hello! This is Alex from our sales team. May I ask who's calling?"
                )

            # Capture initial greeting as transcript segment
            # Note: In production, this would be captured from the actual TTS output
            await self._add_transcript_segment(
                call_context,
                speaker="agent",
                text="Hello! This is Alex from our sales team. May I ask who's calling?",
                confidence=1.0
            )

        # Keep the agent running
        try:
            # Note: LiveKit VoiceAssistant doesn't expose direct transcript hooks.
            # For production transcript capture, you need:
            # 1. A custom VoiceAssistant subclass that overrides _on_user_speech_committed
            # 2. Or use LiveKit's STT events directly from the room
            # 3. Or use LiveKit's webhook to receive transcripts post-call
            #
            # Example integration pattern:
            # - room.on("transcription", lambda event: self._add_transcript_segment(...))
            # - assistant.on("user_speech_committed", lambda msg: self._add_transcript_segment(...))
            # - assistant.on("agent_speech_committed", lambda msg: self._add_transcript_segment(...))

            while ctx.room.connection_state == rtc.ConnectionState.CONN_CONNECTED:
                await asyncio.sleep(1)

        finally:
            # Cleanup
            print(f"[CALL ENDED] {call_id}")
            
            # Stop Heartbeat
            heartbeat_task.cancel()

            # Persist transcript to database
            if streamer:
                await streamer.stop()
            else:
                await self._persist_transcript(call_context)

            # Close DB session
            if db_session:
                await db_session.close()

            if call_id in self.call_contexts:
                del self.call_contexts[call_id]

    async def _presence_heartbeat(self, org_id: str, agent_id: str):
        """Send periodic heartbeats to the Presence API."""
        import httpx
        api_url = os.getenv("API_URL", "http://localhost:8000")
        while True:
            try:
                async with httpx.AsyncClient() as client:
                    await client.post(
                        f"{api_url}/api/presence/heartbeat",
                        json={"agent_id": agent_id, "status": "busy"},
                        headers={"X-Organization-Id": org_id}
                    )
            except Exception as e:
                print(f"[PRESENCE ERROR] {e}")
            await asyncio.sleep(30)

    async def _update_rag_context(self, assistant: VoiceAssistant, rag_service: RAGService, user_text: str):
        """Look up relevant context and inject into the conversation if highly relevant."""
        context = await rag_service.get_relevant_context(user_text, limit=1, min_rank=0.3)
        if context:
            context_str = rag_service.format_context_for_prompt(context)
            # Find system message and update it or append
            # For simplicity in this implementation, we append a user-hidden context message
            # but in a production system, you'd want to refresh the system prompt.
            assistant.chat_ctx.append(
                role="system", 
                text=f"RAG CONTEXT: {context_str}\nUse this information if it helps answer the user's specific pain point."
            )
            print(f"[RAG] Injected context from call {context[0]['call_id']}")

    def get_stats(self) -> Dict[str, Any]:
        """Get agent statistics."""
        return {
            "active_calls": len(self.call_contexts),
            "loaded_skills": self.engine.get_skill_info() if self.engine else [],
            "call_ids": list(self.call_contexts.keys())
        }


# Legacy class for backward compatibility
class SalesQualificationAgent(SkillBasedSalesAgent):
    """Legacy name for backward compatibility."""
    pass


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="LiveKit Sales Agent (Skill-Based)")
    parser.add_argument(
        "--prompt-variant",
        choices=["default", "consultative", "direct"],
        default=os.getenv("PROMPT_VARIANT", "default"),
        help="Which prompt variant to use"
    )
    parser.add_argument(
        "--hot-reload",
        action="store_true",
        help="Enable hot-reload for skills in development"
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate skill files and exit"
    )
    parser.add_argument(
        "--skills-dir",
        type=Path,
        help="Path to skills directory"
    )

    args, remaining = parser.parse_known_args()

    if args.validate:
        # Validate skills
        from skills.skill_loader import get_skill_loader
        loader = get_skill_loader(args.skills_dir)
        skills = loader.list_skills()
        print(f"Found {len(skills)} skill(s):")
        for name in skills:
            valid, errors = loader.validate(name)
            status = "OK" if valid else "FAIL"
            print(f"  [{status}] {name}")
            if errors:
                for error in errors:
                    print(f"    - {error}")
        exit(0)

    # Run the agent
    agent = SkillBasedSalesAgent(
        prompt_variant=args.prompt_variant,
        skills_dir=args.skills_dir,
        enable_hot_reload=args.hot_reload
    )

    cli.run_app(WorkerOptions(entrypoint_fnc=agent.entrypoint))
