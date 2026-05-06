import pytest
from security.rbac import RoleManager, UserRole, Permission

def test_banker_permissions():
    """Verify BANKER role has correct limited permissions"""
    role = UserRole.BANKER.value
    
    # Should have
    assert RoleManager.has_permission(role, Permission.READ_DEAL)
    assert RoleManager.has_permission(role, Permission.WRITE_DEAL)
    
    # Should NOT have
    assert not RoleManager.has_permission(role, Permission.MANAGE_USERS)
    assert not RoleManager.has_permission(role, Permission.CONFIGURE_SYSTEM)

def test_admin_permissions():
    """Verify ADMIN role has superset permissions"""
    role = UserRole.ADMIN.value
    
    assert RoleManager.has_permission(role, Permission.MANAGE_USERS)
    assert RoleManager.has_permission(role, Permission.CONFIGURE_SYSTEM)
    assert RoleManager.has_permission(role, Permission.READ_DEAL)

def test_compliance_permissions():
    """Verify COMPLIANCE role visibility"""
    role = UserRole.COMPLIANCE.value
    
    assert RoleManager.has_permission(role, Permission.VIEW_AUDIT_LOGS)
    assert RoleManager.has_permission(role, Permission.READ_DEAL)
    
    # Should NOT have operational write access
    assert not RoleManager.has_permission(role, Permission.WRITE_DEAL)
    assert not RoleManager.has_permission(role, Permission.MANAGE_USERS)

def test_invalid_role():
    """Verify unknown roles get no permissions"""
    assert RoleManager.get_permissions("SUPER_HACKER") == set()
    assert not RoleManager.has_permission("SUPER_HACKER", Permission.READ_DEAL)
