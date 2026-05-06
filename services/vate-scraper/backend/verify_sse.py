import requests
import sys

url = "http://localhost:8000/api/deals/123/stream"
print(f"Connecting to {url}...")

try:
    with requests.get(url, stream=True) as r:
        r.raise_for_status()
        print("Connected! Listening for events...")
        for line in r.iter_lines():
            if line:
                decoded_line = line.decode('utf-8')
                print(decoded_line)
                if "Match Complete" in decoded_line:
                    print("Stream verification successful.")
                    break
except Exception as e:
    print(f"Error: {e}")
    sys.exit(1)
