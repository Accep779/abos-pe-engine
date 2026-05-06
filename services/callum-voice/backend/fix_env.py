from cryptography.fernet import Fernet
import os

key = Fernet.generate_key().decode()
env_content = f"""TOKEN_ENCRYPTION_KEY={key}
DATABASE_URL=sqlite+aiosqlite:///./sales_agent.db
"""

with open(".env", "w") as f:
    f.write(env_content)

print(f"Generated new key: {key}")
