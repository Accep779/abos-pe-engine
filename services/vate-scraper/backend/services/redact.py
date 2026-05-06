import re
from typing import List, Optional
from config import settings

DEFAULT_REDACT_PATTERNS = [
    # Banking & Financial PII
    r'\b(?:\d{4}[ -]?){3,4}\d{4}\b',                 # Credit Cards
    r'\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b',           # IBAN
    r'\b\d{9,12}\b',                                 # Generic Account Numbers (heuristic)
    
    # Personal Identifiers
    r'\b\d{3}-\d{2}-\d{4}\b',                       # US SSN
    r'\b(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b', # Phone Numbers
    r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',           # Emails
    
    # API Keys & Secrets
    r'\b(sk-[A-Za-z0-9_-]{8,})\b',                   # OpenAI
    r'\b(ghp_[A-Za-z0-9]{20,})\b',                  # GitHub
    r'\b(github_pat_[A-Za-z0-9_]{20,})\b',           # GitHub PAT
    r'\b(xox[baprs]-[A-Za-z0-9-]{10,})\b',           # Slack
    r'\b(gsk_[A-Za-z0-9_-]{10,})\b',                # Groq
    r'\b(AIza[0-9A-Za-z\-_]{20,})\b',               # Google
    r'\b(pplx-[A-Za-z0-9_-]{10,})\b',               # Perplexity
    r'\b(npm_[A-Za-z0-9]{10,})\b',                  # NPM
    
    # Generic Sensitive Patterns
    r'(?i)"(?:apiKey|token|secret|password|passwd|accessToken|refreshToken)"\s*[:=]\s*"(?P<secret>[^"]+)"',
    r'(?i)--(?:api[-_]?key|token|secret|password|passwd)\s+(?P<secret_flag>["\']?)(?P<secret_val>[^\s"\']+)(?P=secret_flag)',
    r'(?i)(?:Authorization|Auth)\s*[:=]\s*Bearer\s+(?P<bearer>[A-Za-z0-9._\-+=]+)',
    
    # PEM Private Keys
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----'

]

def mask_token(token: str) -> str:
    """Mask a sensitive token keeping first 6 and last 4 chars"""
    if len(token) < 18:
        return "***"
    return f"{token[:6]}…{token[-4:]}"

def redact_text(text: str, extra_patterns: Optional[List[str]] = None) -> str:
    """Redact sensitive information from text using regex patterns"""
    if not text:
        return text
        
    patterns = DEFAULT_REDACT_PATTERNS + (extra_patterns or [])
    redacted = text
    
    for pattern in patterns:
        def replace(match):
            # If we named groups, use the meaningful part
            if 'secret' in match.groupdict() and match.group('secret'):
                return match.group(0).replace(match.group('secret'), mask_token(match.group('secret')))
            if 'secret_val' in match.groupdict() and match.group('secret_val'):
                return match.group(0).replace(match.group('secret_val'), mask_token(match.group('secret_val')))
            if 'bearer' in match.groupdict() and match.group('bearer'):
                return match.group(0).replace(match.group('bearer'), mask_token(match.group('bearer')))
            
            # Use the last capturing group if any, otherwise the whole match
            groups = match.groups()
            if groups:
                token = groups[-1]
                if token:
                    return match.group(0).replace(token, mask_token(token))
            
            if "-----BEGIN" in match.group(0):
                return "***REDACTED PRIVATE KEY***"
                
            return mask_token(match.group(0))
            
        redacted = re.sub(pattern, replace, redacted)
        
    return redacted
