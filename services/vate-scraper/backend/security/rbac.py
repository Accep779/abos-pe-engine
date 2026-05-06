from enum import Enum
from typing import List, Dict, Set

class UserRole(str, Enum):
    ADMIN = "ADMIN"
    BANKER = "BANKER"
    COMPLIANCE = "COMPLIANCE"
    ANALYST = "ANALYST"

class Permission(str, Enum):
    # Deal Flow
    READ_DEAL = "READ_DEAL"
    WRITE_DEAL = "WRITE_DEAL"
    APPROVE_MATCH = "APPROVE_MATCH"
    
    # User Management
    MANAGE_USERS = "MANAGE_USERS"
    
    # Audit/Compliance
    VIEW_AUDIT_LOGS = "VIEW_AUDIT_LOGS"
    EXPORT_DATA = "EXPORT_DATA"
    
    # System
    CONFIGURE_SYSTEM = "CONFIGURE_SYSTEM"

class RoleManager:
    """Defines and enforces role-based permission sets"""
    
    # Define Role -> Permissions mapping
    _ROLE_PERMISSIONS: Dict[UserRole, Set[Permission]] = {
        UserRole.ADMIN: {
            Permission.READ_DEAL,
            Permission.WRITE_DEAL,
            Permission.APPROVE_MATCH,
            Permission.MANAGE_USERS,
            Permission.VIEW_AUDIT_LOGS,
            Permission.EXPORT_DATA,
            Permission.CONFIGURE_SYSTEM,
        },
        UserRole.BANKER: {
            Permission.READ_DEAL,
            Permission.WRITE_DEAL,
            Permission.APPROVE_MATCH,
            Permission.EXPORT_DATA,
        },
        UserRole.COMPLIANCE: {
            Permission.READ_DEAL,
            Permission.VIEW_AUDIT_LOGS,
            Permission.EXPORT_DATA,
        },
        UserRole.ANALYST: {
            Permission.READ_DEAL,
        }
    }

    @classmethod
    def get_permissions(cls, role: str) -> Set[Permission]:
        """Get all permissions for a given role string"""
        try:
            enum_role = UserRole(role.upper())
            return cls._ROLE_PERMISSIONS.get(enum_role, set())
        except ValueError:
            return set()

    @classmethod
    def has_permission(cls, user_role: str, permission: Permission) -> bool:
        """Check if a role has detailed permission"""
        perms = cls.get_permissions(user_role)
        return permission in perms
