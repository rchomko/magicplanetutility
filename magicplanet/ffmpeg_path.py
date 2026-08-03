"""Locate the ffmpeg.exe binary.

Search order:
  1. Env var MAGICPLANET_FFMPEG
  2. ffmpeg.exe next to the project root (sibling of the magicplanet folder)
  3. ffmpeg.exe on PATH
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def find_ffmpeg() -> str | None:
    env = os.environ.get("MAGICPLANET_FFMPEG")
    if env and Path(env).is_file():
        return env

    # Walk up from this file looking for a bundled ffmpeg.exe.
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "ffmpeg.exe"
        if candidate.is_file():
            return str(candidate)
        if parent == parent.parent:
            break

    on_path = shutil.which("ffmpeg")
    return on_path
