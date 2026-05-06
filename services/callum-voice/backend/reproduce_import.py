import sys
import os

# Add current directory to path just in case
sys.path.insert(0, os.getcwd())

print(f"CWD: {os.getcwd()}")
print(f"sys.path: {sys.path}")

print("-" * 20)
print("Attempting to import database...")
try:
    import database
    print("✅ Import database successful")
except ImportError as e:
    print(f"❌ Import database failed: {e}")

print("-" * 20)
print("Attempting to import dependencies.db...")
try:
    from dependencies import db
    print("✅ Import dependencies.db successful")
except ImportError as e:
    print(f"❌ Import dependencies.db failed: {e}")

print("-" * 20)
print("Attempting to import main...")
try:
    import main
    print("✅ Import main successful")
except ImportError as e:
    print(f"❌ Import main failed: {e}")
