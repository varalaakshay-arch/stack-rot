"""On-disk cache for registry answers.

A second scan of the same project within a day doesn't need to ask npm,
PyPI, the Go proxy or crates.io again. Saves time locally and keeps CI
from hammering the registries.

The cache is one JSON file. Delete it any time; it gets rebuilt.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path

from stack_rot.registries.base import RegistryInfo, parse_time

CACHE_FORMAT = 1
DEFAULT_TTL = 24 * 60 * 60


def default_cache_dir() -> Path:
    """Where the cache lives. STACK_ROT_CACHE_DIR overrides it."""
    override = os.environ.get("STACK_ROT_CACHE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "stack-rot" / "Cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "stack-rot"
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "stack-rot"


class DiskCache:
    def __init__(self, path: Path | None = None, ttl: float = DEFAULT_TTL) -> None:
        self.path = path or default_cache_dir() / "registry.json"
        self.ttl = ttl
        self._lock = threading.Lock()
        self._dirty = False
        self._entries: dict[str, dict] = self._load()

    def get(self, ecosystem: str, name: str) -> RegistryInfo | None:
        with self._lock:
            entry = self._entries.get(f"{ecosystem}:{name}")
        if not entry or time.time() - entry.get("saved_at", 0) >= self.ttl:
            return None
        if "info" not in entry:
            return None
        try:
            return _from_dict(entry["info"])
        except (KeyError, TypeError, ValueError):
            return None

    def put(self, ecosystem: str, name: str, info: RegistryInfo) -> None:
        # an empty answer usually means the request failed. Don't keep that for a day.
        if info.latest_version is None and not info.not_found:
            return
        with self._lock:
            self._entries[f"{ecosystem}:{name}"] = {"saved_at": time.time(), "info": _to_dict(info)}
            self._dirty = True

    def get_raw(self, kind: str, key: str) -> dict | None:
        """Plain dict entries, for things that aren't RegistryInfo (e.g. GitHub repo data)."""
        with self._lock:
            entry = self._entries.get(f"{kind}:{key}")
        if not entry or time.time() - entry.get("saved_at", 0) >= self.ttl:
            return None
        raw = entry.get("raw")
        return raw if isinstance(raw, dict) else None

    def put_raw(self, kind: str, key: str, value: dict) -> None:
        with self._lock:
            self._entries[f"{kind}:{key}"] = {"saved_at": time.time(), "raw": value}
            self._dirty = True

    def save(self) -> None:
        with self._lock:
            if not self._dirty:
                return
            now = time.time()
            fresh = {k: v for k, v in self._entries.items() if now - v.get("saved_at", 0) < self.ttl}
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                tmp = self.path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"format": CACHE_FORMAT, "entries": fresh}), encoding="utf-8")
                tmp.replace(self.path)
                self._dirty = False
            except OSError:
                pass

    def _load(self) -> dict[str, dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict) or data.get("format") != CACHE_FORMAT:
            return {}
        entries = data.get("entries")
        return entries if isinstance(entries, dict) else {}


def _to_dict(info: RegistryInfo) -> dict:
    data = asdict(info)
    data["last_published"] = info.last_published.isoformat() if info.last_published else None
    return data


def _from_dict(data: dict) -> RegistryInfo:
    data = dict(data)
    data["last_published"] = parse_time(data.get("last_published"))
    return RegistryInfo(**data)
