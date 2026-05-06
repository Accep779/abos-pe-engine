import re
from typing import List, Dict

class PIIRedactor:
    """
    Redacts PII from text inputs/outputs.
    Uses regex for MVP. Production should use Microsoft Presidio.
    """
    
    PATTERNS = {
        "EMAIL": r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b',
        "PHONE": r'\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}',
        "SSN": r'\b\d{3}-\d{2}-\d{4}\b'
    }

    def redact(self, text: str) -> str:
        redacted_text = text
        for label, pattern in self.PATTERNS.items():
            redacted_text = re.sub(pattern, f"[{label}]", redacted_text)
        return redacted_text

    def analyze(self, text: str) -> List[Dict[str, str]]:
        redactions = []
        for label, pattern in self.PATTERNS.items():
            for match in re.finditer(pattern, text):
                redactions.append({
                    "start": match.start(),
                    "end": match.end(),
                    "entity_type": label,
                    "text": match.group()
                })
        return redactions
