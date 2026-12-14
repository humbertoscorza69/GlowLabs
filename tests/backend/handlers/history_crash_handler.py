"""Test handler: the real ``instagram_history`` handler, which dies abruptly
(no result, no error line, non-zero exit) right after sending N pages.

    history_crash_handler.py <pages>
"""

import json
import os
import sys

from glowlabs.worker import instagram_handler

limit = int(sys.argv[1])
task = json.loads(sys.stdin.read())
sent = 0


def emit(message: dict) -> None:
    global sent
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()
    if message.get("type") == "page":
        sent += 1
        if sent >= limit:
            os._exit(3)


instagram_handler.run_history_task(task, emit)
os._exit(0)
