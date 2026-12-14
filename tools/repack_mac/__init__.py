"""Repo-root shim exposing the skill's repack_mac package for `python3 -m tools.repack_mac.cli`."""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "skills" / "repack-mac" / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from repack_mac import __version__  # noqa: E402

__all__ = ["__version__"]
