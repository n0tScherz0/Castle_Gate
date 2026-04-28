import pathlib

p = pathlib.Path("frontend/app.py")
raw = p.read_bytes().decode("utf-8-sig", errors="replace")

old = 'API = "http://localhost:8000"'
new = 'import os\nAPI = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")'

if old in raw:
    raw = raw.replace(old, new, 1)
    p.write_bytes(raw.encode("utf-8"))
    print("PATCHED OK")
else:
    # Try with CRLF variant
    old_crlf = 'API = "http://localhost:8000"'
    idx = raw.find(old_crlf)
    print(f"NOT FOUND. Nearby chars at expected position:")
    # find approximate position
    for marker in ['import streamlit', 'import requests', 'API =']:
        pos = raw.find(marker)
        if pos >= 0:
            print(f"  Found {marker!r} at pos {pos}: {raw[pos:pos+60]!r}")
