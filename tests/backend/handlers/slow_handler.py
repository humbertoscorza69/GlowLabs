"""Test handler: does the real snapshot, but slowly, and optionally spawns a
grandchild process so tests can verify the whole tree is killed.

    slow_handler.py <pid_file> <sleep_seconds> <spawn_grandchild: 0|1>
"""

import json
import os
import subprocess
import sys
import time

from glowlabs.domain.snapshot import build_snapshot

pid_file, sleep_seconds, spawn = sys.argv[1], float(sys.argv[2]), sys.argv[3] == "1"
task = json.loads(sys.stdin.read())

pids = {"handler": os.getpid()}
if spawn:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
    pids["grandchild"] = child.pid
with open(pid_file, "w", encoding="utf-8") as handle:
    json.dump(pids, handle)

print(json.dumps({"type": "progress", "percent": 10, "stage": "normalize"}), flush=True)
time.sleep(sleep_seconds)
print(json.dumps({"type": "result", "result": build_snapshot(task["brand"])}), flush=True)
