"""Shared CLI bootstrap & JSON printer for all 11 in-trader-* scripts."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def bootstrap_sys_path(script_file: str) -> None:
    """Ensure shared/india_trader is importable from workspace or global install."""
    here = Path(script_file).resolve()
    candidates = [
        here.parents[3] / "shared",                      # india-day-trader-skill/skills/<skill>/scripts/<file>
        Path.home() / ".india-trader" / "shared",        # global install cache
        here.parents[1] / "shared",
    ]
    for path in candidates:
        if path.is_dir() and str(path) not in sys.path:
            sys.path.insert(0, str(path))


def print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
