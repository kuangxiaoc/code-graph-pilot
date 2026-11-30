from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    failed = False
    for key in ("fail_to_pass", "pass_to_pass"):
        test_ids = payload[key]
        print(f"::codegraph-tests::{key}::count={len(test_ids)}")
        if not test_ids:
            print(f"::codegraph-tests::{key}::returncode=0")
            continue
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", *test_ids],
            check=False,
        )
        print(f"::codegraph-tests::{key}::returncode={completed.returncode}")
        if completed.returncode != 0:
            failed = True
            break
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
