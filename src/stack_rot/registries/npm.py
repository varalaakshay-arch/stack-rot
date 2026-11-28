"""npm registry (https://registry.npmjs.org)."""

from __future__ import annotations

import httpx

from stack_rot.registries.base import RegistryInfo, parse_time

NPM_REGISTRY = "https://registry.npmjs.org"


def fetch(client: httpx.Client, name: str) -> RegistryInfo:
    resp = client.get(f"{NPM_REGISTRY}/{name.replace('/', '%2F')}")
    if resp.status_code == 404:
        return RegistryInfo(name=name, not_found=True)
    if resp.status_code != 200:
        return RegistryInfo(name=name)
    return parse_payload(name, resp.json())


def parse_payload(name: str, data: dict) -> RegistryInfo:
    """npm returns a big document per package. We only need dist-tags, time and versions."""
    latest = (data.get("dist-tags") or {}).get("latest")
    last_published = parse_time((data.get("time") or {}).get(latest)) if latest else None

    message: str | None = None
    if latest:
        deprecated = ((data.get("versions") or {}).get(latest) or {}).get("deprecated")
        if deprecated:
            message = deprecated if isinstance(deprecated, str) else "deprecated"

    return RegistryInfo(
        name=name,
        latest_version=latest,
        last_published=last_published,
        is_deprecated=message is not None,
        deprecation_message=message,
        url=f"https://www.npmjs.com/package/{name}",
    )
