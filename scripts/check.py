"""Run every check: start local Postgres, then Ruff, Pyright (strict) and pytest.

Usage: uv run scripts/check.py
"""

import subprocess
import sys

STEPS: list[list[str]] = [
    ["docker", "compose", "up", "-d", "--wait", "db"],
    ["ruff", "check", "."],
    ["ruff", "format", "--check", "."],
    ["pyright"],
    ["pytest"],
]


def main() -> int:
    for step in STEPS:
        print(f"$ {' '.join(step)}", flush=True)
        if subprocess.run(step).returncode != 0:
            print(f"FAILED: {' '.join(step)}", file=sys.stderr)
            return 1
    print("All checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
