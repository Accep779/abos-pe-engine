#!/usr/bin/env python3
"""
Password hashing and validation with Argon2
"""
import re
from passlib.context import CryptContext

# Use Argon2 for password hashing
pwd_context = CryptContext(
    schemes=["argon2"],
    deprecated="auto",
    argon2__time_cost=3,
    argon2__memory_cost=65536,
    argon2__parallelism=4,
    argon2__hash_len=32,
    argon2__salt_len=16,
)


def hash_password(password: str) -> str:
    """Hash a password using Argon2."""
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a password against its hash."""
    return pwd_context.verify(plain_password, hashed_password)


def validate_password_strength(password: str) -> tuple[bool, str]:
    """
    Validate password meets security requirements.
    Returns (is_valid, error_message)
    """
    if len(password) < 8:
        return False, "Password must be at least 8 characters long"

    if not re.search(r"[A-Z]", password):
        return False, "Password must contain at least one uppercase letter"

    if not re.search(r"[a-z]", password):
        return False, "Password must contain at least one lowercase letter"

    if not re.search(r"\d", password):
        return False, "Password must contain at least one digit"

    if not re.search(r"[!@#$%^*&*(),.?\":{}|<>]", password):
        return False, "Password must contain at least one special character"

    # Check for common passwords (simplified - use a proper list in production)
    common_passwords = ["password", "123456", "qwerty", "admin", "welcome"]
    if password.lower() in common_passwords:
        return False, "Password is too common"

    return True, ""


def generate_temp_password(length: int = 12) -> str:
    """Generate a secure temporary password."""
    import secrets
    import string

    alphabet = string.ascii_letters + string.digits + "!@#$%^*&*"
    while True:
        password = ''.join(secrets.choice(alphabet) for _ in range(length))
        is_valid, _ = validate_password_strength(password)
        if is_valid:
            return password
