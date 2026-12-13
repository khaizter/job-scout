"""Helpers shared by every test folder: the fake page fetcher, the mock db and the
synthetic onlinejobs.ph pages."""

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
"""The repository root, where `alembic.ini`, `scheduling/` and `dry-runs/` live."""
