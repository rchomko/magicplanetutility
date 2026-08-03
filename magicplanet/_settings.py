"""Persistent app settings stored as JSON next to the executable (frozen)
or next to pyproject.toml (development)."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _app_root() -> Path:
    """Directory that contains settings.json, examples/, etc."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent.parent


def _path() -> Path:
    return _app_root() / "settings.json"


def examples_dir() -> Path:
    """Path to the bundled examples folder (may not exist on all installs)."""
    return _app_root() / "examples"


def cache_dir() -> Path:
    """Writable cache directory for downloaded assets (world GeoJSON etc.)."""
    d = _app_root() / "cache"
    d.mkdir(exist_ok=True)
    return d


def get(key: str, default=None):
    try:
        return json.loads(_path().read_text(encoding="utf-8")).get(key, default)
    except Exception:
        return default


def put(key: str, value: str) -> None:
    try:
        p = _path()
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        data[key] = value
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass
