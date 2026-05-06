import unittest
from jose import jwt
from datetime import datetime, timedelta
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

# Generate a test RSA pair
private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
public_key = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.PEM,
    format=serialization.PublicFormat.SubjectPublicKeyInfo
).decode()

# Generate a WRONG RSA pair for rejection testing
wrong_private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

class SecurityVerification:
    def mint_token(self, priv_key, alg='RS256', sub='gateway', iss='master_orchestrator', expired=False):
        exp = datetime.utcnow() - timedelta(minutes=5) if expired else datetime.utcnow() + timedelta(minutes=5)
        payload = {
            "iss": iss,
            "sub": sub,
            "allowed_scopes": ["all"],
            "iat": datetime.utcnow(),
            "exp": exp
        }
        # We use our own private key bytes for signing
        key_bytes = priv_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        )
        return jwt.encode(payload, key_bytes, algorithm=alg)

def run_audit():
    verifier = SecurityVerification()
    
    print("--- Phase 15 Security Audit: RS256 Validation ---")
    
    # Test 1: Wrong Private Key
    token_wrong_key = verifier.mint_token(wrong_private_key)
    try:
        jwt.decode(token_wrong_key, public_key, algorithms=['RS256'], issuer='master_orchestrator')
        print("❌ FAILED: Accepted token signed with wrong key")
    except Exception as e:
        print(f"✅ PASSED: Rejected wrong key ({e})")

    # Test 2: Expired Token
    token_expired = verifier.mint_token(private_key, expired=True)
    try:
        jwt.decode(token_expired, public_key, algorithms=['RS256'], issuer='master_orchestrator')
        print("❌ FAILED: Accepted expired token")
    except Exception as e:
        print(f"✅ PASSED: Rejected expired token ({e})")

    # Test 3: Wrong Algorithm (HS256)
    token_hs256 = jwt.encode({"sub": "gateway"}, "secret", algorithm="HS256")
    try:
        jwt.decode(token_hs256, public_key, algorithms=['RS256'], issuer='master_orchestrator')
        print("❌ FAILED: Accepted HS256 token")
    except Exception as e:
        print(f"✅ PASSED: Rejected HS256 ({e})")

    # Test 4: Valid Token
    token_valid = verifier.mint_token(private_key)
    try:
        jwt.decode(token_valid, public_key, algorithms=['RS256'], issuer='master_orchestrator')
        print("✅ PASSED: Accepted valid RS256 token")
    except Exception as e:
        print(f"❌ FAILED: Rejected valid token ({e})")

if __name__ == "__main__":
    run_audit()
