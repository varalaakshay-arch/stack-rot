from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True)
class RegistryInfo:
    """Metadata about a package from its registry.

    Attributes:
        name: Package name as queried.
        latest_version: Latest stable version string, or None if unknown.
        last_published: When the latest version was published (UTC), or None.
        is_deprecated: True if the registry marks the package deprecated,
            inactive, or fully yanked.
        deprecation_message: Text explaining the deprecation, if any.
        not_found: True if the package does not exist on the registry.
        url: Public page for the package. Used as evidence in the report.
        bad_versions: Specific versions that were deprecated or yanked, with the
            reason. Only useful when a lockfile tells us the exact version.
        repository: Source repo URL from the registry metadata, if any.
    """

    name: str
    latest_version: str | None = None
    last_published: datetime | None = None
    is_deprecated: bool = False
    deprecation_message: str | None = None
    not_found: bool = False
    url: str | None = None
    bad_versions: dict[str, str] = field(default_factory=dict)
    repository: str | None = None


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed
