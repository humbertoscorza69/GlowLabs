"""Test handler that always dies without producing a result."""

import sys

sys.stdin.read()
sys.exit(3)
