import os
import re
import json

base_dir = r"C:\Users\Sagtiyini Gray\Desktop\Nodevs\abos-pe-engine"
services_dir = os.path.join(base_dir, "services")
gateway_dir = os.path.join(base_dir, "apps", "openclaw-gateway", "src")

inventory = {
    "endpoints": []
}

# Regex for FastApi
py_regex = re.compile(r'@(?:app|router)\.(get|post|put|delete|patch)\([\'"]([^\'"]+)[\'"]')
# Regex for Express router or app
ts_regex = re.compile(r'(?:[a-zA-Z0-9_]+)\.(get|post|put|delete|patch)\([\'"]([^\'"]+)[\'"]')

def scan_python():
    for root, dirs, files in os.walk(services_dir):
        if 'venv' in root or '__pycache__' in root or 'node_modules' in root:
            continue
        for file in files:
            if file.endswith('.py'):
                path = os.path.join(root, file)
                rel_path = os.path.relpath(path, base_dir)
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                        for i, line in enumerate(lines):
                            match = py_regex.search(line)
                            if match:
                                method = match.group(1).upper()
                                endpoint = match.group(2)
                                inventory["endpoints"].append({
                                    "method": method,
                                    "path": endpoint,
                                    "file": f"{rel_path}:{i+1}"
                                })
                except Exception as e:
                    print(f"Error reading {path}: {e}")

def scan_ts():
    if not os.path.exists(gateway_dir):
        return
    for root, dirs, files in os.walk(gateway_dir):
        for file in files:
            if file.endswith('.ts') or file.endswith('.js'):
                path = os.path.join(root, file)
                rel_path = os.path.relpath(path, base_dir)
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                        for i, line in enumerate(lines):
                            match = ts_regex.search(line)
                            if match:
                                method = match.group(1).upper()
                                endpoint = match.group(2)
                                inventory["endpoints"].append({
                                    "method": method,
                                    "path": endpoint,
                                    "file": f"{rel_path}:{i+1}"
                                })
                except Exception as e:
                    print(f"Error reading {path}: {e}")

if __name__ == "__main__":
    scan_python()
    scan_ts()
    
    output_dir = os.path.join(r"C:\Users\Sagtiyini Gray\.gemini\antigravity\brain\5c031195-929b-4d22-ac3d-4d8ec38ca6b2", "integration-analysis")
    os.makedirs(output_dir, exist_ok=True)
    
    output_file = os.path.join(output_dir, "backend-inventory.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(inventory, f, indent=2)
    print(f"Found {len(inventory['endpoints'])} backend endpoints.")
    print(f"Saved to {output_file}")
