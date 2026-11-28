"""Parsers for dependency manifests and lockfiles.

Each ecosystem lives in its own module. This package picks the right
parser for a file name, finds manifests inside a project directory, and
pairs a manifest with its lockfile for --deep scans.
"""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path
from typing import Callable

from stack_rot.parsers.base import Dependency, ManifestError
from stack_rot.parsers.go import parse_go_mod
from stack_rot.parsers.npm import parse_package_json, parse_package_lock
from stack_rot.parsers.python import (
    parse_pipfile,
    parse_pipfile_lock,
    parse_poetry_lock,
    parse_pyproject_toml,
    parse_requirements_txt,
    parse_uv_lock,
)
from stack_rot.parsers.rust import parse_cargo_lock, parse_cargo_toml

__all__ = [
    "Dependency",
    "ManifestError",
    "find_lockfile",
    "find_manifests",
    "merge_lockfile",
    "parse_cargo_toml",
    "parse_go_mod",
    "parse_manifest",
    "parse_package_json",
    "parse_pipfile",
    "parse_pyproject_toml",
    "parse_requirements_txt",
]

_PARSERS: dict[str, Callable[[Path], list[Dependency]]] = {
    "package.json": parse_package_json,
    "pyproject.toml": parse_pyproject_toml,
    "Pipfile": parse_pipfile,
    "go.mod": parse_go_mod,
    "Cargo.toml": parse_cargo_toml,
}

_LOCKFILES: dict[str, Callable[[Path], list[Dependency]]] = {
    "package-lock.json": parse_package_lock,
    "npm-shrinkwrap.json": parse_package_lock,
    "poetry.lock": parse_poetry_lock,
    "uv.lock": parse_uv_lock,
    "Pipfile.lock": parse_pipfile_lock,
    "Cargo.lock": parse_cargo_lock,
}

# which lockfiles belong to which manifest, in order of preference.
# go.mod has no entry: since Go 1.17 it already lists every module the
# build needs (the "// indirect" ones), so go.sum adds nothing.
_LOCK_FOR = {
    "package.json": ("npm-shrinkwrap.json", "package-lock.json"),
    "pyproject.toml": ("uv.lock", "poetry.lock"),
    "Pipfile": ("Pipfile.lock",),
    "Cargo.toml": ("Cargo.lock",),
}


def _parser_for(path: Path) -> Callable[[Path], list[Dependency]] | None:
    if path.name in _PARSERS:
        return _PARSERS[path.name]
    if path.name in _LOCKFILES:
        return _LOCKFILES[path.name]

    # renamed copies like ghost.json or django-pyproject.toml
    lower = path.name.lower()
    if path.suffix == ".json":
        return parse_package_lock if "lock" in lower else parse_package_json
    if path.suffix in (".txt", ".in") and "requirements" in lower:
        return parse_requirements_txt
    if path.suffix == ".mod":
        return parse_go_mod
    if path.suffix == ".toml":
        if "cargo" in lower:
            return parse_cargo_toml
        if "pipfile" in lower:
            return parse_pipfile
        return parse_pyproject_toml
    if "pipfile" in lower and not path.suffix:
        return parse_pipfile
    return None


def is_manifest(path: Path) -> bool:
    return _parser_for(path) is not None


def parse_manifest(path: Path) -> list[Dependency]:
    """Parse any supported manifest. Raises ManifestError for unknown files."""
    parser = _parser_for(path)
    if parser is None:
        raise ManifestError(f"Don't know how to read {path.name}")
    return parser(path)


def find_manifests(directory: Path) -> list[Path]:
    """Supported manifests directly inside a directory (not recursive)."""
    found = [directory / name for name in _PARSERS if (directory / name).is_file()]
    found += sorted(p for p in directory.glob("requirements*.txt") if p.is_file())
    return found


def find_lockfile(manifest: Path) -> Path | None:
    """The lockfile next to a manifest, if there is one."""
    for name in _LOCK_FOR.get(manifest.name, ()):
        candidate = manifest.parent / name
        if candidate.is_file():
            return candidate
    return None


def merge_lockfile(direct: list[Dependency], locked: list[Dependency]) -> list[Dependency]:
    """Combine a manifest's deps with its lockfile.

    Direct deps keep their manifest entry and get the exact locked version.
    Everything else in the lockfile is added with dep_type "transitive".
    """
    def key(dep: Dependency) -> str:
        if dep.ecosystem == "pypi":
            return re.sub(r"[-_.]+", "-", dep.name).lower()
        return dep.name

    versions: dict[str, str] = {}
    for dep in locked:
        if dep.locked_version:
            versions.setdefault(key(dep), dep.locked_version)

    direct_keys = {key(d) for d in direct}
    merged = [
        dataclasses.replace(d, locked_version=versions.get(key(d))) if not d.is_local else d
        for d in direct
    ]
    for dep in locked:
        if key(dep) not in direct_keys and not dep.is_local:
            merged.append(dataclasses.replace(dep, dep_type="transitive"))
    return merged
