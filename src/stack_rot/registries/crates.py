"""crates.io API (https://crates.io/api/v1/crates/<name>).

crates.io asks crawlers to stay at one request per second and to send a
User-Agent, so requests here go through a small rate limiter.
"""

from __future__ import annotations

import threading
import time

import httpx

from stack_rot.registries.base import RegistryInfo, parse_time

CRATES_API = "https://crates.io/api/v1/crates"
MIN_INTERVAL = 1.0

_lock = threading.Lock()
_last_call = 0.0


def _wait_turn() -> None:
    global _last_call
    with _lock:
        delay = MIN_INTERVAL - (time.monotonic() - _last_call)
        if delay > 0:
            time.sleep(delay)
        _last_call = time.monotonic()


def fetch(client: httpx.Client, name: str) -> RegistryInfo:
    _wait_turn()
    resp = client.get(f"{CRATES_API}/{name}")
    if resp.status_code == 404:
        return RegistryInfo(name=name, not_found=True)
    if resp.status_code != 200:
        return RegistryInfo(name=name)
    return parse_payload(name, resp.json())


def parse_payload(name: str, data: dict) -> RegistryInfo:
    crate = data.get("crate") or {}
    versions = data.get("versions") or []
    live = [v for v in versions if not v.get("yanked")]

    latest = crate.get("max_stable_version") or crate.get("max_version")
    times = [t for t in (parse_time(v.get("created_at")) for v in live) if t is not None]
    newest = max(times) if times else None

    message = None
    if versions and not live:
        message = "Every published version has been yanked."
    elif latest and "+deprecated" in latest:
        # dtolnay's convention: publish a final "x.y.z+deprecated" release
        message = f"Latest release is tagged {latest}."

    return RegistryInfo(
        name=name,
        latest_version=latest,
        last_published=newest,
        is_deprecated=message is not None,
        deprecation_message=message,
        url=f"https://crates.io/crates/{name}",
        bad_versions={v["num"]: "yanked" for v in versions if v.get("yanked") and v.get("num")},
        repository=crate.get("repository"),
    )
