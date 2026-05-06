import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

from main import app
from fastapi.routing import APIRoute

with open("routes.txt", "w", encoding="utf-8") as f:
    f.write(f"{'METHOD':<10} {'PATH':<50} {'NAME'}\n")
    f.write("-" * 80 + "\n")

    for route in app.routes:
        if isinstance(route, APIRoute):
            methods = ", ".join(route.methods)
            f.write(f"{methods:<10} {route.path:<50} {route.name}\n")
    
    print("Routes written to routes.txt")
