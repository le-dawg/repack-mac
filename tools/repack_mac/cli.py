"""Thin repo-root CLI shim delegating directly to `skills/repack-mac/scripts/repack_mac/cli.py`."""

from __future__ import annotations

import tools.repack_mac  # noqa: F401 - ensures skills/repack-mac/scripts is on sys.path
from repack_mac.cli import build_parser, main

__all__ = ["build_parser", "main"]

if __name__ == "__main__":
    raise SystemExit(main())
