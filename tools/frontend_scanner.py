import os
import re
import json

base_dir = r"C:\Users\Sagtiyini Gray\Desktop\Nodevs\abos-pe-engine"
frontend_dir = os.path.join(base_dir, "apps", "command-center")

inventory = {
    "api_calls": []
}

# Regex to catch fetch('url', axios.get('url', abosAxios.post('url', etc.
api_regex = re.compile(r'(?:fetch|axios(?:\.\w+)?|abosAxios(?:\.\w+)?|http(?:\.\w+)?)\([\'"\`]+([^\'"\`]+)[\'"\`]+')

def scan_frontend():
    for root, dirs, files in os.walk(frontend_dir):
        if 'node_modules' in root or '.next' in root or 'dist' in root:
            continue
        for file in files:
            if file.endswith(('.ts', '.tsx', '.js', '.jsx')):
                path = os.path.join(root, file)
                rel_path = os.path.relpath(path, base_dir)
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                        for i, line in enumerate(lines):
                            match = api_regex.search(line)
                            if match:
                                endpoint = match.group(1)
                                
                                # Try to infer method
                                method = "UNKNOWN"
                                if 'post' in line.lower():
                                    method = "POST"
                                elif 'put' in line.lower():
                                    method = "PUT"
                                elif 'delete' in line.lower():
                                    method = "DELETE"
                                elif 'patch' in line.lower():
                                    method = "PATCH"
                                elif 'get' in line.lower() or 'fetch(' in line:
                                    method = "GET"
                                
                                inventory["api_calls"].append({
                                    "method": method,
                                    "endpoint": endpoint,
                                    "file": f"{rel_path}:{i+1}"
                                })
                except Exception as e:
                    print(f"Error reading {path}: {e}")

if __name__ == "__main__":
    scan_frontend()
    
    output_dir = os.path.join(r"C:\Users\Sagtiyini Gray\.gemini\antigravity\brain\5c031195-929b-4d22-ac3d-4d8ec38ca6b2", "integration-analysis")
    os.makedirs(output_dir, exist_ok=True)
    
    output_file = os.path.join(output_dir, "frontend-inventory.json")
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(inventory, f, indent=2)
    print(f"Found {len(inventory['api_calls'])} frontend API calls.")
    print(f"Saved to {output_file}")
