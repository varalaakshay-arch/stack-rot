"""Shared types for all manifest parsers."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Dependency:
    """A single dependency declared in a manifest file.

    Attributes:
        name: Package name as the registry knows it (e.g. "moment", "requests").
        version_spec: Raw version string from the manifest (e.g. "^2.29.4", ">=2.0").
        ecosystem: "npm", "pypi", "go" or "crates".
        dep_type: Where it was declared ("runtime", "dev", "optional", "build",
            "indirect", or "transitive" for packages only found in a lockfile).
        is_local: True for path, git, url and workspace deps. These never hit a registry.
        locked_version: Exact installed version, when a lockfile tells us.
    """

    name: str
    version_spec: str
    ecosystem: str
    dep_type: str
    is_local: bool = False
    locked_version: str | None = None


class ManifestError(Exception):
    """Raised when a manifest file is missing or malformed."""
