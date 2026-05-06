import sys
import os
from pathlib import Path

# Add backend to path so imports work correctly across different environments
backend_path = str(Path(__file__).parent.parent)
if backend_path not in sys.path:
    sys.path.insert(0, backend_path)

from unittest.mock import MagicMock
import logging

# Mock rich library before other imports
mock_rich = MagicMock()
mock_console = MagicMock()
mock_rich.console.Console.return_value = mock_console

class MockRichHandler(logging.Handler):
    def __init__(self, *args, **kwargs):
        super().__init__()
        self.level = logging.NOTSET
    def emit(self, record):
        pass

mock_rich.logging.RichHandler = MockRichHandler
sys.modules["rich"] = mock_rich
sys.modules["rich.console"] = mock_rich.console
sys.modules["rich.logging"] = mock_rich.logging

pytest_plugins = ("pytest_asyncio",)

import pytest
from httpx import AsyncClient
from api.main import app
from database import get_db

class MockSession:
    """A stateful mock session that tracks added objects for logic verification."""
    def __init__(self):
        self.added_objects = []
        self.committed = False

    def add(self, obj):
        if obj.id is None:
            obj.id = len(self.added_objects) + 1 # Simple auto-increment
        self.added_objects.append(obj)
    
    def add_all(self, objs):
        for o in objs:
            self.add(o)

    async def commit(self):
        self.committed = True
    
    async def refresh(self, obj):
        pass
    
    async def get(self, model, id):
        for obj in self.added_objects:
            if isinstance(obj, model) and obj.id == id:
                return obj
        return None

    async def execute(self, stmt, params=None, **kwargs):
        from sqlalchemy import select
        results = []
        target_class_name = None

        if hasattr(stmt, "column_descriptions"):
            for desc in stmt.column_descriptions:
                t = desc.get("type")
                # Handle Mapper objects
                if hasattr(t, "class_"):
                    target_class_name = t.class_.__name__
                elif hasattr(t, "__name__"):
                    target_class_name = t.__name__
                
                if target_class_name: break

        if not target_class_name:
            s = str(stmt).lower()
            if "aipreference" in s:
                target_class_name = "AIPreference"

        if target_class_name:
            results = [o for o in self.added_objects if type(o).__name__ == target_class_name]
            
            # IMPROVED MOCK FILTERING
            s = str(stmt).lower()
            filtered = []
            
            # Check for rm_id filter
            filter_rm_id = None
            if params and "rm_id" in params:
                filter_rm_id = params["rm_id"]
            # Also handle simple "rm_id = 'XYZ'" in logic if possible, 
            # but usually it's bound param. 
            # If the test uses .filter(Col == val), SA generates bound params.
            # But AsyncSession.execute usually receives the statement with bounds compiled?
            # actually usually params are inside the statement object if created via select()
            
            # Attempt to extract bound params from statement if not explicitly passed
            if filter_rm_id is None and hasattr(stmt, "compile"):
                 # This is tricky without a dialect. 
                 # We'll rely on the fact that our test passes rm_id via API query param
                 # which eventually becomes a filter.
                 # Let's inspect the compiled params if possible, or just naive.
                 try:
                     compiled = stmt.compile()
                     filter_rm_id = compiled.params.get("rm_id_1") or compiled.params.get("rm_id")
                 except:
                     pass

            for r in results:
                match = True
                if "active = true" in s and not getattr(r, 'active', True):
                    match = False
                
                # Apply rm_id filter if we found it
                if filter_rm_id and hasattr(r, "rm_id") and r.rm_id != filter_rm_id:
                    match = False
                    
                if match:
                    filtered.append(r)
            results = filtered

        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = results
        mock_result.scalars.return_value.first.return_value = results[0] if results else None
        mock_result.scalar_one_or_none.return_value = results[0] if results else None
        mock_result.all.return_value = results
        
        return mock_result

@pytest.fixture
def test_db():
    return MockSession()

@pytest.fixture
async def async_client(test_db):
    from httpx import ASGITransport
    from api.main import fastapi_app
    transport = ASGITransport(app=fastapi_app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            fastapi_app.dependency_overrides[get_db] = lambda: test_db
            yield ac
    finally:
        fastapi_app.dependency_overrides.clear()
