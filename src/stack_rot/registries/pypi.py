"""PyPI JSON API (https://pypi.org/pypi/<name>/json)."""

from __future__ import annotations

import re

import httpx

from stack_rot.registries.base import RegistryInfo, parse_time

PYPI = "https://pypi.org/pypi"
INACTIVE = "Development Status :: 7 - Inactive"

# summaries like "deprecated sklearn package, use scikit-learn instead",
# "Removed: please install tensorflow instead" or "(DEPRECATED; See ...)"
_DEAD_SUMMARY = re.compile(
    r"^\W*(deprecated|removed|obsolete|unmaintained|no longer maintained)\b|\(deprecated\b",
    re.IGNORECASE,
)


def fetch(client: httpx.Client, name: str) -> RegistryInfo:
    resp = client.get(f"{PYPI}/{name}/json")
    if resp.status_code == 404:
        return RegistryInfo(name=name, not_found=True)
    if resp.status_code != 200:
        return RegistryInfo(name=name)
    return parse_payload(name, resp.json())


def parse_payload(name: str, data: dict) -> RegistryInfo:
    info = data.get("info") or {}
    latest = info.get("version")
    files = (data.get("releases") or {}).get(latest) or data.get("urls") or []

    uploads = [parse_time(f.get("upload_time_iso_8601") or f.get("upload_time")) for f in files]
    uploads = [u for u in uploads if u is not None]
    last_published = max(uploads) if uploads else None

    message: str | None = None
    summary = (info.get("summary") or "").strip()
    if INACTIVE in (info.get("classifiers") or []):
        message = f"Marked '{INACTIVE}' by its maintainers on PyPI."
    elif files and all(f.get("yanked") for f in files):
        reason = next((f.get("yanked_reason") for f in files if f.get("yanked_reason")), None)
        message = f"Latest release {latest} was yanked" + (f": {reason}" if reason else ".")
    elif _DEAD_SUMMARY.search(summary):
        message = f"PyPI summary: {summary}"

    bad_versions: dict[str, str] = {}
    for version, release_files in (data.get("releases") or {}).items():
        if release_files and all(f.get("yanked") for f in release_files):
            reason = next((f.get("yanked_reason") for f in release_files if f.get("yanked_reason")), None)
            bad_versions[version] = "yanked" + (f": {reason}" if reason else "")

    return RegistryInfo(
        name=name,
        latest_version=latest,
        last_published=last_published,
        is_deprecated=message is not None,
        deprecation_message=message,
        url=f"https://pypi.org/project/{name}/",
        bad_versions=bad_versions,
        repository=_repo_url(info),
    )


def _repo_url(info: dict) -> str | None:
    """First link that looks like a source repo. Falls back to home_page."""
    urls = list((info.get("project_urls") or {}).items())
    for label, url in urls:
        if label.lower() in ("source", "source code", "repository", "code", "github"):
            return url
    for _label, url in urls:
        if url and ("github.com/" in url or "gitlab.com/" in url):
            return url
    home = info.get("home_page") or ""
    return home if "github.com/" in home else None
