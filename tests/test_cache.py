"""Tests for the on-disk registry cache."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import httpx

from stack_rot.registries import DiskCache, Registry, RegistryInfo


def _info(**kw) -> RegistryInfo:
    base = dict(
        name="moment",
        latest_version="2.31.0",
        last_published=datetime(2026, 9, 15, tzinfo=timezone.utc),
        bad_versions={"2.0.0": "old"},
        repository="https://github.com/moment/moment",
    )
    base.update(kw)
    return RegistryInfo(**base)


def test_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "registry.json"
    cache = DiskCache(path)
    cache.put("npm", "moment", _info())
    cache.save()

    again = DiskCache(path).get("npm", "moment")
    assert again == _info()


def test_expired_entries_are_ignored(tmp_path: Path) -> None:
    path = tmp_path / "registry.json"
    cache = DiskCache(path, ttl=0)
    cache.put("npm", "moment", _info())
    assert cache.get("npm", "moment") is None


def test_failed_lookups_are_not_cached(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "registry.json")
    cache.put("npm", "x", RegistryInfo(name="x"))
    assert cache.get("npm", "x") is None


def test_not_found_is_cached(tmp_path: Path) -> None:
    cache = DiskCache(tmp_path / "registry.json")
    cache.put("npm", "x", RegistryInfo(name="x", not_found=True))
    assert cache.get("npm", "x").not_found


def test_corrupt_file_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "registry.json"
    path.write_text("{not json")
    assert DiskCache(path).get("npm", "moment") is None


def test_unwritable_location_does_not_crash(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("")
    cache = DiskCache(blocker / "sub" / "registry.json")
    cache.put("npm", "moment", _info())
    cache.save()


def test_registry_uses_disk_cache_across_runs(tmp_path: Path) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={"dist-tags": {"latest": "1.0.0"}, "versions": {"1.0.0": {}}})

    path = tmp_path / "registry.json"
    for _ in range(2):
        client = httpx.Client(transport=httpx.MockTransport(handler))
        with Registry(client=client, cache=DiskCache(path)) as reg:
            assert reg.fetch("left-pad", "npm").latest_version == "1.0.0"

    assert calls == ["/left-pad"]


def test_cache_dir_override(tmp_path: Path, monkeypatch) -> None:
    from stack_rot.registries.cache import default_cache_dir

    monkeypatch.setenv("STACK_ROT_CACHE_DIR", str(tmp_path))
    assert default_cache_dir() == tmp_path
