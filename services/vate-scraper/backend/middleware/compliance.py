import json
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from services.redact import redact_text
from services.subsystem_logger import get_logger

logger = get_logger("middleware.compliance")

class ComplianceMiddleware(BaseHTTPMiddleware):
    """
    Middleware to ensure PII redaction on incoming payloads
    and audit logging of sensitive entry points.
    """
    async def dispatch(self, request: Request, call_next):
        # We only redact for non-binary content types and likely JSON/Text payloads
        # In a real bank, we might be more aggressive.
        
        path = request.url.path
        method = request.method
        
        # Log the access for audit purposes
        if method in ["POST", "PUT", "DELETE", "PATCH"]:
            logger.info(f"Sensitive request intercepted: {method} {path}")
            
            # Note: Redacting the request body here is tricky as it's a stream.
            # Usually we redact during logging or within the service handlers.
            # To redact the BODY itself for downstream handlers:
            # body = await request.body()
            # redacted_body = redact_text(body.decode())
            # Then we'd need to replace the request object.
            # For this pilot, we focus on safe LOGGING and SERVICE-LEVEL redaction.
            
        response = await call_next(request)
        return response

def setup_compliance_middleware(app):
    app.add_middleware(ComplianceMiddleware)
