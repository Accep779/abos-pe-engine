import os
import re
import logging
from typing import List, Dict, Any
from config import settings
from services.redact import DEFAULT_REDACT_PATTERNS

logger = logging.getLogger(__name__)

class SecurityAuditManager:
    """
    Performs security audits on the VATE platform.
    Inspired by OpenClaw's security/audit.ts.
    """
    
    def __init__(self):
        self.findings: List[Dict[str, Any]] = []

    def run_audit(self) -> Dict[str, Any]:
        """Run all security checks"""
        self.findings = []
        
        self._check_config_security()
        self._check_filesystem_permissions()
        self._check_for_exposed_secrets()
        
        severity_counts = {
            "CRITICAL": len([f for f in self.findings if f["severity"] == "CRITICAL"]),
            "HIGH": len([f for f in self.findings if f["severity"] == "HIGH"]),
            "MEDIUM": len([f for f in self.findings if f["severity"] == "MEDIUM"]),
            "LOW": len([f for f in self.findings if f["severity"] == "LOW"]),
        }
        
        return {
            "summary": severity_counts,
            "findings": self.findings
        }

    def _check_config_security(self):
        """Check for security pitfalls in configuration"""
        # Example: Debug mode enabled
        if getattr(settings, "DEBUG", False):
            self.findings.append({
                "check_id": "CONF001",
                "severity": "HIGH",
                "title": "Debug Mode Enabled",
                "detail": "Application is running with DEBUG=True. This can leak sensitive tracebacks.",
                "remediation": "Set DEBUG=False in production environment."
            })
            
        # Example: Weak CORS 
        cors_origins = getattr(settings, "CORS_ORIGINS", [])
        if "*" in cors_origins:
            self.findings.append({
                "check_id": "CONF002",
                "severity": "MEDIUM",
                "title": "Permissive CORS Policy",
                "detail": "CORS_ORIGINS contains '*', allowing requests from any domain.",
                "remediation": "Specify exact domain names in CORS_ORIGINS."
            })

    def _check_filesystem_permissions(self):
        """Check for permissive filesystem permissions on sensitive paths"""
        paths_to_check = [
            settings.UPLOAD_DIR,
            os.path.join(os.getcwd(), ".env"),
            os.path.join(os.getcwd(), "backend/config.py")
        ]
        
        for p in paths_to_check:
            if not os.path.exists(p):
                continue
                
            # On Windows, os.stat().st_mode is limited, but we can check if it's world-writable
            mode = os.stat(p).st_mode
            if mode & 0o002:  # World writable 
                self.findings.append({
                    "check_id": "FS001",
                    "severity": "CRITICAL",
                    "title": "World Writable Path Detected",
                    "detail": f"Path {p} is world-writable, allowing any user to modify it.",
                    "remediation": f"Restrict permissions on {p} (e.g., chmod 700 or 600)."
                })

    def _check_for_exposed_secrets(self):
        """Scan sensitive files for hardcoded secrets"""
        files_to_scan = [
            os.path.join(os.getcwd(), "backend/config.py"),
            os.path.join(os.getcwd(), "docker-compose.yml")
        ]
        
        for f_path in files_to_scan:
            if not os.path.exists(f_path):
                continue
                
            try:
                with open(f_path, 'r', encoding='utf-8') as f:
                    content = f.read()
                    
                    for pattern in DEFAULT_REDACT_PATTERNS:
                        matches = re.findall(pattern, content)
                        if matches:
                            self.findings.append({
                                "check_id": "SEC001",
                                "severity": "HIGH",
                                "title": "Hardcoded Secret Detected",
                                "detail": f"A potential secret matching pattern {pattern} was found in {f_path}.",
                                "remediation": "Move secrets to environment variables or a secure vault."
                            })
            except Exception as e:
                logger.error(f"Failed to scan {f_path}: {e}")

if __name__ == "__main__":
    # Simple CLI runner for audit
    manager = SecurityAuditManager()
    report = manager.run_audit()
    print(f"\n--- VATE SECURITY AUDIT REPORT ---")
    print(f"Critical: {report['summary']['CRITICAL']}")
    print(f"High: {report['summary']['HIGH']}")
    print(f"Medium: {report['summary']['MEDIUM']}")
    print(f"Low: {report['summary']['LOW']}")
    print("-" * 34)
    for f in report['findings']:
        print(f"[{f['severity']}] {f['title']}: {f['detail']}")
