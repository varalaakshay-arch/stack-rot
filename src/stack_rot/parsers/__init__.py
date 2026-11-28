"""Parsers for dependency manifests.

Each ecosystem lives in its own module. This package picks the right
parser for a file name and finds manifests inside a project directory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from stack_rot.parsers.base import Dependency, ManifestError
from stack_rot.parsers.go import parse_go_mod
from stack_rot.parsers.npm import parse_package_json
from stack_rot.parsers.python import (
    parse_pipfile,
    parse_pyproject_toml,
    parse_requirements_txt,
)
from stack_rot.parsers.rust import parse_cargo_toml

__all__ = [
    "Dependency",
    "ManifestError",
    "find_manifests",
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


def _parser_for(path: Path) -> Callable[[Path], list[Dependency]] | None:
    if path.name in _PARSERS:
        return _PARSERS[path.name]

    # renamed copies like ghost.json or django-pyproject.toml
    lower = path.name.lower()
    if path.suffix == ".json":
        return parse_package_json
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
