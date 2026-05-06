from fastapi import Depends, HTTPException, status
from security.rbac import Permission, RoleManager
# from auth import get_current_user # Need to confirm auth import path
from models import User
from typing import Callable

# Mock for now if auth.py is not fully robust or exposed
# Ideally: from auth import get_current_user
async def get_current_user_mock() -> User:
    # MVP: Return a mock user with BANKER role
    user = User(
        id="mock_user_id",
        email="banker@vem.com",
        role="BANKER"
    )
    return user

def requires_permission(permission: Permission):
    """
    Dependency to enforce permissions on a route.
    Usage: @router.get("/", dependencies=[Depends(requires_permission(Permission.READ_DEAL))])
    """
    async def permission_dependency(current_user: User = Depends(get_current_user_mock)): # Replace with real auth
        if not current_user:
             raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Not authenticated",
            )
            
        if not RoleManager.has_permission(current_user.role, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User role '{current_user.role}' lacks permission: {permission.value}",
            )
        return current_user

    return permission_dependency
