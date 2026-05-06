from models import User
from fastapi import HTTPException

class RBACService:
    """
    Role-Based Access Control Compliance.
    """
    ROLES = {
        "admin": ["read", "write", "delete", "manage_users", "view_analytics"],
        "rm": ["read", "write", "view_analytics"], # Relationship Manager
        "viewer": ["read"]
    }

    def check_permission(self, user: User, permission: str) -> bool:
        """
        Verify if user has permission.
        """
        user_role = user.role or "viewer"
        allowed_permissions = self.ROLES.get(user_role, [])
        
        if permission in allowed_permissions:
            return True
            
        return False

    def require_permission(self, user: User, permission: str):
        if not self.check_permission(user, permission):
            raise HTTPException(status_code=403, detail=f"Permission denied. Required: {permission}")
