import sys
from pathlib import Path
backend_path = str(Path(__file__).parent)
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

try:
    print("Attempting to import database...")
    import database
    print(f"Database file: {database.__file__}")
    print(f"Has sync_session_maker: {hasattr(database, 'sync_session_maker')}")
    from database import sync_session_maker
    print("Success!")
except Exception as e:
    print(f"Failure: {e}")
    import traceback
    traceback.print_exc()
