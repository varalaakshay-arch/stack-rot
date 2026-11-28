"""Cargo.toml parser."""

from __future__ import annotations

from pathlib import Path

from stack_rot.parsers._toml import load_toml
from stack_rot.parsers.base import Dependency

_SECTIONS = (
    ("dependencies", "runtime"),
    ("dev-dependencies", "dev"),
    ("build-dependencies", "build"),
)


def parse_cargo_toml(path: Path) -> list[Dependency]:
    """Parse a Cargo.toml.

    Covers [dependencies], [dev-dependencies], [build-dependencies],
    platform tables like [target.'cfg(unix)'.dependencies], and
    [workspace.dependencies].
    """
    data = load_toml(path)
    tables: list[tuple[dict, str]] = []

    for key, dep_type in _SECTIONS:
        tables.append((data.get(key) or {}, dep_type))

    for target in (data.get("target") or {}).values():
        for key, dep_type in _SECTIONS:
            tables.append(((target or {}).get(key) or {}, dep_type))

    workspace = data.get("workspace") or {}
    tables.append((workspace.get("dependencies") or {}, "runtime"))

    deps: list[Dependency] = []
    seen: set[tuple[str, str]] = set()
    for table, dep_type in tables:
        for key, value in table.items():
            dep = _make(key, value, dep_type)
            if (dep.name, dep.dep_type) in seen:
                continue
            seen.add((dep.name, dep.dep_type))
            deps.append(dep)
    return deps


def _make(key: str, value, dep_type: str) -> Dependency:
    if isinstance(value, str):
        return Dependency(key, value, "crates", dep_type)

    value = value or {}
    # foo = { package = "real-name", version = "1" } renames a crate
    name = value.get("package", key)
    is_local = "path" in value or "git" in value
    if value.get("workspace") is True:
        spec = "workspace"
    else:
        spec = str(value.get("version", "*"))
    return Dependency(name, spec, "crates", dep_type, is_local=is_local)


def parse_cargo_lock(path: Path) -> list[Dependency]:
    """Parse Cargo.lock. Every crate in the build, with its exact version.

    Crates without a registry source are the workspace's own crates or
    path/git deps, so they are marked local.
    """
    data = load_toml(path)
    deps: list[Dependency] = []
    for pkg in data.get("package") or []:
        source = pkg.get("source") or ""
        version = str(pkg.get("version", "*"))
        deps.append(
            Dependency(
                name=pkg["name"],
                version_spec=version,
                ecosystem="crates",
                dep_type="runtime",
                is_local=not source.startswith("registry+"),
                locked_version=version,
            )
        )
    return deps
