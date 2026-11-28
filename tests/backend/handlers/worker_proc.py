"""A real worker process for crash tests: runs against the test database with
the slow handler, until it is killed.

    worker_proc.py <database> <pid_file> <sleep_seconds> <lease_seconds>
"""

import sys
from pathlib import Path

from glowlabs.config import Settings
from glowlabs.db.engine import make_engine
from glowlabs.worker.main import Worker

database, pid_file, sleep_seconds, lease_seconds = sys.argv[1:5]
settings = Settings(db_name=database, worker_poll_seconds=0.05)
handler = [
    sys.executable, "-X", "utf8", str(Path(__file__).parent / "slow_handler.py"),
    pid_file, sleep_seconds, "0",
]
Worker(
    settings,
    make_engine(settings, "worker", database),
    worker_id="crash-test-worker",
    handler_command=handler,
    lease_seconds=int(lease_seconds),
).run_forever()
