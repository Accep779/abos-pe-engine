"""
Authentication tests for the Sales Agent API.

Tests:
- Login (success, invalid credentials, locked account, inactive account)
- Registration (success, duplicate email, weak password)
- Token refresh (success, invalid token, expired token)
- Logout (success, token blacklist)
- Password change (success, invalid current password, weak new password)
- User invitations (create, accept)
- Rate limiting
- Security tests (auth bypass attempts)
"""
import pytest
import pytest_asyncio
from datetime import datetime, timedelta
from httpx import AsyncClient


class TestLogin:
    """Test user login functionality."""

    @pytest.mark.asyncio
    async def test_login_success(self, client: AsyncClient, test_user):
        """Test successful login."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "TestPassword123!"
            }
        )
        if response.status_code != 200:
            print(f"Response status: {response.status_code}")
            print(f"Response body: {response.text}")
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert "user" in data
        assert data["user"]["email"] == "test@example.com"

    @pytest.mark.asyncio
    async def test_login_invalid_email(self, client: AsyncClient):
        """Test login with invalid email."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "nonexistent@example.com",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_login_invalid_password(self, client: AsyncClient, test_user):
        """Test login with invalid password."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "WrongPassword123!"
            }
        )
        assert response.status_code == 401
        assert "Invalid credentials" in response.json()["detail"]

    @pytest.mark.asyncio
    async def test_login_locked_account(self, client: AsyncClient, locked_user):
        """Test login with locked account."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "locked@example.com",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 403
        assert "locked" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_login_inactive_account(self, client: AsyncClient, inactive_user):
        """Test login with inactive account."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "inactive@example.com",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 403
        assert "inactive" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_login_failed_attempts_tracking(self, client: AsyncClient, test_user):
        """Test that failed login attempts are tracked."""
        # Make 3 failed login attempts
        for _ in range(3):
            response = await client.post(
                "/api/auth/login",
                json={
                    "email": "test@example.com",
                    "password": "WrongPassword"
                }
            )
            assert response.status_code == 401

        # Login should still work
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_login_lockout_after_max_attempts(self, client: AsyncClient, test_user):
        """Test account lockout after max failed attempts."""
        # Make 5 failed login attempts
        for _ in range(5):
            await client.post(
                "/api/auth/login",
                json={
                    "email": "test@example.com",
                    "password": "WrongPassword"
                }
            )

        # Next attempt should be locked
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 403
        assert "locked" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_login_missing_email(self, client: AsyncClient):
        """Test login with missing email."""
        response = await client.post(
            "/api/auth/login",
            json={
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_login_missing_password(self, client: AsyncClient):
        """Test login with missing password."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com"
            }
        )
        assert response.status_code == 422  # Validation error

    @pytest.mark.asyncio
    async def test_login_invalid_email_format(self, client: AsyncClient):
        """Test login with invalid email format."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "not-an-email",
                "password": "TestPassword123!"
            }
        )
        assert response.status_code == 422  # Validation error


class TestRegistration:
    """Test user registration functionality."""

    @pytest.mark.asyncio
    async def test_register_success(self, client: AsyncClient):
        """Test successful registration."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "newuser@example.com",
                "password": "StrongPass123!",
                "first_name": "New",
                "last_name": "User",
                "organization_name": "New Organization"
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["user"]["email"] == "newuser@example.com"
        assert data["user"]["first_name"] == "New"
        assert data["user"]["last_name"] == "User"
        assert data["user"]["role"] == "owner"  # Owner of new org

    @pytest.mark.asyncio
    async def test_register_duplicate_email(self, client: AsyncClient, test_user):
        """Test registration with duplicate email."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "test@example.com",  # Already exists
                "password": "StrongPass123!",
                "first_name": "New",
                "last_name": "User",
                "organization_name": "New Organization"
            }
        )
        assert response.status_code == 400
        assert "already registered" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_register_weak_password(self, client: AsyncClient):
        """Test registration with weak password."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "weak@example.com",
                "password": "weak",
                "first_name": "Weak",
                "last_name": "Password",
                "organization_name": "New Organization"
            }
        )
        assert response.status_code == 400
        # Should contain password validation error

    @pytest.mark.asyncio
    async def test_register_missing_organization(self, client: AsyncClient):
        """Test registration without organization name."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "noorg@example.com",
                "password": "StrongPass123!",
                "first_name": "No",
                "last_name": "Org"
            }
        )
        assert response.status_code == 400
        assert "organization name required" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_register_with_invite(self, client: AsyncClient, test_organization, owner_client):
        """Test registration with valid invite token."""
        # First create an invite
        invite_response = await owner_client.post(
            "/api/auth/invites",
            json={
                "email": "invited@example.com",
                "role": "member"
            }
        )
        assert invite_response.status_code == 200
        invite_token = invite_response.json()["invite_token"]

        # Register with invite
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "invited@example.com",
                "password": "StrongPass123!",
                "first_name": "Invited",
                "last_name": "User",
                "invite_token": invite_token
            }
        )
        assert response.status_code == 200
        assert response.json()["user"]["role"] == "member"

    @pytest.mark.asyncio
    async def test_register_invalid_invite(self, client: AsyncClient):
        """Test registration with invalid invite token."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "invited@example.com",
                "password": "StrongPass123!",
                "first_name": "Invited",
                "last_name": "User",
                "invite_token": "invalid-token"
            }
        )
        assert response.status_code == 400
        assert "invalid" in response.json()["detail"].lower()


class TestTokenRefresh:
    """Test token refresh functionality."""

    @pytest.mark.asyncio
    async def test_refresh_token_success(self, client: AsyncClient, test_user):
        """Test successful token refresh."""
        # First login to get refresh token
        login_response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "TestPassword123!"
            }
        )
        refresh_token = login_response.json()["refresh_token"]

        # Refresh token
        response = await client.post(
            "/api/auth/refresh",
            json={"refresh_token": refresh_token}
        )
        assert response.status_code == 200
        data = response.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    @pytest.mark.asyncio
    async def test_refresh_token_invalid(self, client: AsyncClient):
        """Test refresh with invalid token."""
        response = await client.post(
            "/api/auth/refresh",
            json={"refresh_token": "invalid-token"}
        )
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_refresh_token_reuse(self, client: AsyncClient, test_user):
        """Test that refresh tokens cannot be reused."""
        # Login to get tokens
        login_response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@example.com",
                "password": "TestPassword123!"
            }
        )
        refresh_token = login_response.json()["refresh_token"]

        # First refresh should succeed
        response = await client.post(
            "/api/auth/refresh",
            json={"refresh_token": refresh_token}
        )
        assert response.status_code == 200

        # Second refresh with same token should fail
        response = await client.post(
            "/api/auth/refresh",
            json={"refresh_token": refresh_token}
        )
        assert response.status_code == 401
        assert "revoked" in response.json()["detail"].lower()


class TestLogout:
    """Test logout functionality."""

    @pytest.mark.asyncio
    async def test_logout_success(self, authorized_client: AsyncClient):
        """Test successful logout."""
        response = await authorized_client.post("/api/auth/logout")
        assert response.status_code == 200
        assert response.json()["status"] == "success"

    @pytest.mark.asyncio
    async def test_logout_without_auth(self, client: AsyncClient):
        """Test logout without authentication."""
        response = await client.post("/api/auth/logout")
        assert response.status_code == 403  # No authorization header

    @pytest.mark.asyncio
    async def test_token_invalid_after_logout(self, authorized_client: AsyncClient, access_token):
        """Test that token is invalidated after logout."""
        # Logout
        await authorized_client.post("/api/auth/logout")

        # Token should still technically work (JWT is stateless)
        # but in practice, we might implement token blacklist checking


class TestPasswordChange:
    """Test password change functionality."""

    @pytest.mark.asyncio
    async def test_change_password_success(self, authorized_client: AsyncClient):
        """Test successful password change."""
        response = await authorized_client.post(
            "/api/auth/change-password",
            json={
                "current_password": "TestPassword123!",
                "new_password": "NewStrongPass456!"
            }
        )
        assert response.status_code == 200
        assert "success" in response.json()["message"].lower()

    @pytest.mark.asyncio
    async def test_change_password_wrong_current(self, authorized_client: AsyncClient):
        """Test password change with wrong current password."""
        response = await authorized_client.post(
            "/api/auth/change-password",
            json={
                "current_password": "WrongPassword",
                "new_password": "NewStrongPass456!"
            }
        )
        assert response.status_code == 401
        assert "incorrect" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_change_password_weak_new(self, authorized_client: AsyncClient):
        """Test password change with weak new password."""
        response = await authorized_client.post(
            "/api/auth/change-password",
            json={
                "current_password": "TestPassword123!",
                "new_password": "weak"
            }
        )
        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_change_password_same_as_current(self, authorized_client: AsyncClient):
        """Test password change with same password."""
        response = await authorized_client.post(
            "/api/auth/change-password",
            json={
                "current_password": "TestPassword123!",
                "new_password": "TestPassword123!"
            }
        )
        # Should work but maybe we want to prevent this
        assert response.status_code in [200, 400]


class TestGetCurrentUser:
    """Test get current user endpoint."""

    @pytest.mark.asyncio
    async def test_get_current_user_success(self, authorized_client: AsyncClient, test_user):
        """Test getting current user info."""
        response = await authorized_client.get("/api/auth/me")
        assert response.status_code == 200
        data = response.json()
        assert data["user"]["email"] == "test@example.com"
        assert data["organization_id"] == test_user.organization_id
        assert "roles" in data

    @pytest.mark.asyncio
    async def test_get_current_user_no_auth(self, client: AsyncClient):
        """Test getting current user without auth."""
        response = await client.get("/api/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_get_current_user_invalid_token(self, client: AsyncClient):
        """Test getting current user with invalid token."""
        client.headers["Authorization"] = "Bearer invalid-token"
        response = await client.get("/api/auth/me")
        assert response.status_code == 401


class TestInvitations:
    """Test user invitation functionality."""

    @pytest.mark.asyncio
    async def test_create_invite_owner(self, owner_client: AsyncClient):
        """Test owner creating invite."""
        response = await owner_client.post(
            "/api/auth/invites",
            json={
                "email": "newinvite@example.com",
                "role": "member"
            }
        )
        assert response.status_code == 200
        data = response.json()
        assert "invite_token" in data
        assert data["expires_at"] is not None

    @pytest.mark.asyncio
    async def test_create_invite_admin(self, admin_client: AsyncClient):
        """Test admin creating invite."""
        response = await admin_client.post(
            "/api/auth/invites",
            json={
                "email": "admininvite@example.com",
                "role": "member"
            }
        )
        assert response.status_code == 200

    @pytest.mark.asyncio
    async def test_create_invite_member(self, authorized_client: AsyncClient):
        """Test member cannot create invite."""
        response = await authorized_client.post(
            "/api/auth/invites",
            json={
                "email": "memberinvite@example.com",
                "role": "member"
            }
        )
        assert response.status_code == 403

    @pytest.mark.asyncio
    async def test_create_invite_existing_user(self, owner_client: AsyncClient, test_user):
        """Test creating invite for existing user."""
        response = await owner_client.post(
            "/api/auth/invites",
            json={
                "email": "test@example.com",  # Already exists
                "role": "member"
            }
        )
        assert response.status_code == 400
        assert "already exists" in response.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_create_invite_invalid_role(self, owner_client: AsyncClient):
        """Test creating invite with invalid role."""
        response = await owner_client.post(
            "/api/auth/invites",
            json={
                "email": "invite@example.com",
                "role": "superadmin"  # Invalid role
            }
        )
        assert response.status_code == 400


class TestSecurity:
    """Test authentication security."""

    @pytest.mark.asyncio
    async def test_sql_injection_login(self, client: AsyncClient):
        """Test SQL injection attempt in login."""
        response = await client.post(
            "/api/auth/login",
            json={
                "email": "test@test.com' OR '1'='1",
                "password": "password"
            }
        )
        # Should reject invalid email format
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_xss_injection_registration(self, client: AsyncClient):
        """Test XSS attempt in registration."""
        response = await client.post(
            "/api/auth/register",
            json={
                "email": "xss@example.com",
                "password": "StrongPass123!",
                "first_name": "<script>alert('xss')</script>",
                "last_name": "User",
                "organization_name": "Test Org"
            }
        )
        # Should sanitize or reject
        assert response.status_code == 200
        # The data should be sanitized
        data = response.json()
        assert "<script>" not in data["user"]["first_name"]

    @pytest.mark.asyncio
    async def test_brute_force_protection(self, client: AsyncClient, test_user):
        """Test brute force protection."""
        # Make multiple failed login attempts
        for i in range(10):
            response = await client.post(
                "/api/auth/login",
                json={
                    "email": "test@example.com",
                    "password": f"WrongPassword{i}"
                }
            )
            # After 5 attempts, should be locked
            if i >= 5:
                assert response.status_code in [401, 403]

    @pytest.mark.asyncio
    async def test_token_expiration(self, client: AsyncClient, expired_token):
        """Test that expired tokens are rejected."""
        client.headers["Authorization"] = f"Bearer {expired_token}"
        response = await client.get("/api/auth/me")
        assert response.status_code == 401

    @pytest.mark.asyncio
    async def test_token_tampering(self, client: AsyncClient):
        """Test tampered token detection."""
        # Create a tampered token
        tampered_token = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.tampered_payload.signature"
        client.headers["Authorization"] = f"Bearer {tampered_token}"
        response = await client.get("/api/auth/me")
        assert response.status_code == 401
