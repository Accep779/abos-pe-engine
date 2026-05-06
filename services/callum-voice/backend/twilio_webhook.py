#!/usr/bin/env python3
"""
Twilio Webhook Handler - Bridges phone calls to LiveKit
"""
from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse
import os
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse, Connect, Stream

app = FastAPI()

LIVEKIT_WS_URL = os.getenv("LIVEKIT_WS_URL", "wss://sales-agent-prod.livekit.cloud")
LIVEKIT_API_KEY = os.getenv("LIVEKIT_API_KEY")
LIVEKIT_API_SECRET = os.getenv("LIVEKIT_API_SECRET")


@app.post("/twilio/voice")
async def handle_incoming_call(request: Request):
    """Handle incoming Twilio voice calls"""
    
    form_data = await request.form()
    from_number = form_data.get("From", "unknown")
    to_number = form_data.get("To", "unknown")
    
    print(f"📞 Incoming call: {from_number} -> {to_number}")
    
    # Create TwiML response
    response = VoiceResponse()
    
    # Connect to LiveKit via WebSocket stream
    connect = Connect()
    stream = Stream(url=f"{LIVEKIT_WS_URL}/twilio")
    connect.append(stream)
    response.append(connect)
    
    # Play initial greeting while connecting
    response.say("Connecting you to our AI sales representative. Please hold.")
    
    return PlainTextResponse(
        content=str(response),
        media_type="application/xml"
    )


@app.post("/twilio/status")
async def handle_call_status(request: Request):
    """Handle call status callbacks"""
    form_data = await request.form()
    call_sid = form_data.get("CallSid")
    call_status = form_data.get("CallStatus")
    
    print(f"📊 Call {call_sid} status: {call_status}")
    
    return {"status": "ok"}


@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "service": "twilio-webhook"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
