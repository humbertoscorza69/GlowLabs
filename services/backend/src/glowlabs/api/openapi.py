"""Write or check the versioned OpenAPI contract of the API.

    python -m glowlabs.api.openapi            # write contracts/openapi.json
    python -m glowlabs.api.openapi --check    # exit 1 if the file is out of date

``contracts/openapi.json`` is committed. The web client's types are generated
from it (``pnpm gen:api``), so a change to a request or response model shows up
as a diff in both files, and the test suite fails until they are regenerated.
Building the document does not connect to the database.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from glowlabs.api.app import create_app
from glowlabs.config import REPO_ROOT, Settings

CONTRACT_PATH = REPO_ROOT / "contracts" / "openapi.json"


def render() -> str:
    """The contract as stable text: sorted keys, two-space indent, one final newline."""
    # Defaults only: the contract must not depend on anyone's local .env.
    app = create_app(Settings(_env_file=None))
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def is_current(path: Path = CONTRACT_PATH) -> bool:
    return path.is_file() and path.read_text(encoding="utf-8") == render()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        if not is_current():
            print("contracts/openapi.json is out of date. Run scripts\\contract.ps1.", file=sys.stderr)
            raise SystemExit(1)
        print("contracts/openapi.json is up to date.")
        return
    CONTRACT_PATH.parent.mkdir(exist_ok=True)
    CONTRACT_PATH.write_text(render(), encoding="utf-8", newline="\n")
    print(f"Wrote {CONTRACT_PATH}")


if __name__ == "__main__":
    main()
