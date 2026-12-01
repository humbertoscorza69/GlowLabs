"""Test handler that plays back a script instead of calling any provider.

    scripted_handler.py <script.json>

The script is {"lines": [json objects or raw strings], "sleep": seconds,
"exit": code}: every line is written to stdout, then the handler sleeps, then
exits. It reads its stdin task first, like the real handler.
"""

import json
import sys
import time

script = json.load(open(sys.argv[1], encoding="utf-8"))
sys.stdin.read()
for line in script.get("lines", []):
    print(line if isinstance(line, str) else json.dumps(line), flush=True)
time.sleep(script.get("sleep", 0))
sys.exit(script.get("exit", 0))
