import time

def test_import(module_name):
    print(f"⌛ Importing {module_name}...")
    start = time.time()
    try:
        __import__(module_name)
        print(f"✅ Success! ({time.time() - start:.2f}s)")
    except Exception as e:
        print(f"❌ Failed: {e}")

test_import("anthropic")
test_import("openai")
test_import("google.generativeai")
test_import("PIL.Image")
test_import("httpx")
test_import("tenacity")
test_import("sqlalchemy")
