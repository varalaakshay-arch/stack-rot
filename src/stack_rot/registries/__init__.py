"""Registry clients, one module per ecosystem.

Registry is the single object the scanner talks to. It routes each
lookup to the right ecosystem, caches results for the length of a scan,
and never raises on network trouble: a failed lookup comes back as an
empty RegistryInfo, which the scanner treats as "no signal".
"""

from __future__ import annotations

from typing import Callable

import httpx

from stack_rot import __version__
from stack_rot.registries import crates, golang, npm, pypi
from stack_rot.registries.base import RegistryInfo
from stack_rot.registries.cache import DiskCache

REQUEST_TIMEOUT = 10.0

_FETCHERS: dict[str, Callable[[httpx.Client, str], RegistryInfo]] = {
    "npm": npm.fetch,
    "pypi": pypi.fetch,
    "go": golang.fetch,
    "crates": crates.fetch,
}

__all__ = ["DiskCache", "OfflineRegistry", "Registry", "RegistryInfo"]


class Registry:
    """One HTTP client, all ecosystems, in-memory cache."""

    def __init__(self, client: httpx.Client | None = None, cache: DiskCache | None = None) -> None:
        self._client = client or httpx.Client(
            timeout=REQUEST_TIMEOUT,
            follow_redirects=True,
            headers={
                "User-Agent": f"stack-rot/{__version__} (+https://github.com/varalaakshay-arch/stack-rot)"
            },
        )
        self._cache: dict[tuple[str, str], RegistryInfo] = {}
        self._disk = cache

    def fetch(self, name: str, ecosystem: str = "npm") -> RegistryInfo:
        key = (ecosystem, name)
        if key in self._cache:
            return self._cache[key]

        info = self._disk.get(ecosystem, name) if self._disk else None
        if info is None:
            info = self._fetch_uncached(name, ecosystem)
            if self._disk:
                self._disk.put(ecosystem, name, info)
        self._cache[key] = info
        return info

    def _fetch_uncached(self, name: str, ecosystem: str) -> RegistryInfo:
        fetcher = _FETCHERS.get(ecosystem)
        if fetcher is None:
            return RegistryInfo(name=name)
        try:
            return fetcher(self._client, name)
        except (httpx.HTTPError, ValueError):
            return RegistryInfo(name=name)

    def close(self) -> None:
        if self._disk:
            self._disk.save()
        self._client.close()

    def __enter__(self) -> "Registry":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()


class OfflineRegistry:
    """Returns empty info for everything. Used with --no-network."""

    def fetch(self, name: str, ecosystem: str = "npm") -> RegistryInfo:
        return RegistryInfo(name=name)

    def close(self) -> None:
        pass

    def __enter__(self) -> "OfflineRegistry":
        return self

    def __exit__(self, *_exc: object) -> None:
        return None
