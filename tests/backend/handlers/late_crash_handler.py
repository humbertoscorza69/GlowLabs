"""Test handler: signals that it started, waits, then dies without a result.

    late_crash_handler.py <started_file> <sleep_seconds>
"""

import sys
import time

started_file, sleep_seconds = sys.argv[1], float(sys.argv[2])
sys.stdin.read()
with open(started_file, "w", encoding="utf-8") as handle:
    handle.write("started")
time.sleep(sleep_seconds)
sys.exit(3)
