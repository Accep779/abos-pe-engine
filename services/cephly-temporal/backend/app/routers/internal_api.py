"""
Internal API Router for Autonomous Agents.
This API is NOT exposed to the public internet. It is for internal agent-to-system communication only.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from pydantic import BaseModel

from app.database import get_db
from app.auth_middleware import get_current_agent, create_agent_token
from datetime import datetime, timezone
from sqlalchemy import select, update, func, bindparam
from sqlalchemy.ext.asyncio import AsyncSession

router = APIRouter(
    prefix="/internal/agents",
    tags=["internal-agents"],
    responses={404: {"description": "Not found"}},
)

# -----------------------------------------------------------------------------
# 1. AGENT AUTHENTICATION (The "Login" Endpoint)
# -----------------------------------------------------------------------------

class AgentLoginRequest(BaseModel):
    client_id: str
    client_secret: str

class AgentTokenResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int

@router.post("/auth", response_model=AgentTokenResponse)
async def authenticate_agent(
    request: AgentLoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    Exchange Client Credentials for an Agent Access Token.
    """
    # 1. Verify Client ID belongs to a merchant
    # Ideally we'd need to know *which* merchant, but client_id is unique globally in our schema
    from sqlalchemy import select
    from app.models import AgentClient
    
    result = await db.execute(select(AgentClient).where(AgentClient.client_id == request.client_id))
    client = result.scalar_one_or_none()
    
    if not client:
        raise HTTPException(status_code=401, detail="Invalid Client ID")
        
    # 2. Use Identity Service to verify secret
    identity_service = IdentityService(db, client.merchant_id)
    agent_ctx = await identity_service.authenticate_agent(request.client_id, request.client_secret)
    
    if not agent_ctx:
        raise HTTPException(status_code=401, detail="Invalid Client Secret")
        
    # 3. Mint Token
    token_data = {
        "client_id": agent_ctx.client_id,
        "agent_type": agent_ctx.agent_type,
        "merchant_id": agent_ctx.merchant_id,
        "scopes": client.allowed_scopes
    }
    
    token = create_agent_token(token_data)
    
    return {
        "access_token": token,
        "token_type": "bearer",
        "expires_in": 3600 # 1 hour
    }


# -----------------------------------------------------------------------------
# 2. PROTECTED RESOURCES (Requires Agent Token)
# -----------------------------------------------------------------------------

@router.get("/me")
async def get_agent_identity(current_agent: dict = Depends(get_current_agent)):
    """Self-inspection endpoint for agents."""
    return {
        "identity": f"Agent {current_agent['agent_type']}",
        "scopes": current_agent['scopes'],
        "merchant_id": current_agent['merchant_id']
    }

class ThoughtLogRequest(BaseModel):
    agent_type: str
    thought_type: str
    summary: str
    detailed_reasoning: dict = {}
    confidence_score: float = 1.0
    step_number: int = 1
    execution_id: str = None
    product_id: str = None

@router.post("/thoughts")
async def log_agent_thought(
    request: ThoughtLogRequest,
    current_agent: dict = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db)
):
    """
    Log an agent's internal monologue securely.
    """
    from app.services.thought_logger import ThoughtLogger
    
    await ThoughtLogger.log_thought(
        merchant_id=current_agent['merchant_id'],
        agent_type=current_agent['agent_type'], # Enforce identity
        thought_type=request.thought_type,
        summary=request.summary,
        detailed_reasoning=request.detailed_reasoning,
        execution_id=request.execution_id,
        confidence_score=request.confidence_score,
        step_number=request.step_number,
        product_id=request.product_id
    )
    return {"status": "logged"}



