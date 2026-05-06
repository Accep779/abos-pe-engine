import os
from dotenv import load_dotenv
import sys

print(f"CWD: {os.getcwd()}")
print(f"File exists: {os.path.exists('.env')}")

load_dotenv()

key = os.getenv("TOKEN_ENCRYPTION_KEY")
print(f"TOKEN_ENCRYPTION_KEY: {key}")
if key:
    print(f"Key length: {len(key)}")
    print(f"Key hex: {key.encode().hex()}")

if key:
    from cryptography.fernet import Fernet
    try:
        f = Fernet(key.encode())
        print("Fernet key is valid")
    except Exception as e:
        print(f"Fernet key is INVALID: {e}")
else:
    print("TOKEN_ENCRYPTION_KEY is NOT set")

print(f"DATABASE_URL: {os.getenv('DATABASE_URL')}")
