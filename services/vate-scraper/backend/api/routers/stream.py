from fastapi import APIRouter, Request
from sse_starlette.sse import EventSourceResponse
import asyncio
import json
from datetime import datetime

router = APIRouter(prefix="/deals", tags=["stream"])

# Mock Generator for Agent Events
# In production, this would subscribe to Redis Pub/Sub or a Python Queue
async def agent_event_generator(deal_id: str, request: Request):
    # Initial Connection Event
    yield {
        "event": "connected",
        "data": json.dumps({"deal_id": deal_id, "timestamp": str(datetime.now())})
    }

    steps = [
         {"agent": "DealMatcher", "status": "running", "progress": 10, "currentAction": "Analyzing Deal Requirements..."},
         {"agent": "DealMatcher", "status": "running", "progress": 30, "currentAction": "Scanning Buyer Universe..."},
         {"agent": "DealMatcher", "status": "running", "progress": 60, "currentAction": "Filtering by Strategic Fit..."},
         {"log": {"level": "info", "message": "Identified 12 potential strategic buyers."}},
         {"agent": "DealMatcher", "status": "paused", "progress": 65, "currentAction": "Ambiguity Detected."},
         {"recovery": {"type": "ambiguity", "reason": "Market Sector Classification unclear.", "options": ["Industrial", "Software", "Split"]}},
         {"agent": "DealMatcher", "status": "running", "progress": 85, "currentAction": "Ranking Candidates..."},
         {"agent": "DealMatcher", "status": "completed", "progress": 100, "currentAction": "Match Complete."},
         {"log": {"level": "success", "message": "Top match: Oracle Corp (96% Fit)."}}
    ]

    for step in steps:
        if await request.is_disconnected():
            break

        await asyncio.sleep(2) # Simulate processing time

        if "log" in step:
            yield {
                "event": "thought_log",
                "data": json.dumps({"log": step["log"]})
            }
        elif "recovery" in step:
            yield {
                "event": "recovery_needed",
                "data": json.dumps({"recovery": step["recovery"]})
            }
        else:
            yield {
                "event": "agent_status",
                "data": json.dumps({
                    "agent": step["agent"],
                    "status": step["status"],
                    "progress": step["progress"],
                    "currentAction": step["currentAction"]
                })
            }

@router.get("/{deal_id}/stream")
async def run_agent_stream(deal_id: str, request: Request):
    """
    SSE Endpoint for Real-time Agent Status & Thought Logs
    """
    return EventSourceResponse(agent_event_generator(deal_id, request))

@router.post("/{deal_id}/clarify")
async def clarify_agent(deal_id: str, payload: dict):
    """
    Endpoint for user to provide clarification or override to the agent.
    In a real system, this would push to the agent's context window.
    """
    user_message = payload.get("message")
    # Simulate processing
    print(f"User Clarification for Deal {deal_id}: {user_message}")
    
    # In a real event-driven system, this would be an async event.
    # For now, we just acknowledge. The SSE stream would pick up the reaction.
    return {"status": "received", "action": "adjusting_criteria"}
