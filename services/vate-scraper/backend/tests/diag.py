import sys
import os
import sqlalchemy
print(f"Python Version: {sys.version}")
print(f"SQLAlchemy Version: {sqlalchemy.__version__}")
print(f"SQLAlchemy Path: {sqlalchemy.__file__}")

try:
    from sqlalchemy import String
    print("Successfully imported String from sqlalchemy")
except Exception as e:
    print(f"Failed to import String from sqlalchemy: {e}")

# Adding backend to sys.path
sys.path.append(os.path.join(os.getcwd(), 'backend'))

try:
    import models
    print("Successfully imported models")
except Exception as e:
    import traceback
    traceback.print_exc()
    print(f"Failed to import models: {e}")
