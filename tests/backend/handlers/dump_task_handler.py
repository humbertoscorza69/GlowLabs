"""Test handler: records the task document and the environment variable
names it received, then behaves exactly like the real handler.

    dump_task_handler.py <dump.json>
"""

import json
import os
import sys

from glowlabs.worker import handler_main, summary_handler

raw = sys.stdin.read()
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"task": json.loads(raw), "env": sorted(os.environ)}, handle)

task = json.loads(raw)
sys.exit(summary_handler.run(task, handler_main.emit))
