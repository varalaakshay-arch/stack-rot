"""Python manifest parsers: requirements.txt, pyproject.toml, Pipfile."""

from __future__ import annotations

import json
import re
from pathlib import Path

from stack_rot.parsers._toml import load_toml
from stack_rot.parsers.base import Dependency, ManifestError

# PEP 508: name, optional [extras], then the rest (version spec, url, markers)
_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")
_EGG = re.compile(r"#egg=([A-Za-z0-9][A-Za-z0-9._-]*)")
_INCLUDE = re.compile(r"^(?:-r|--requirement)(?:\s+|=)?(\S+)$")
_EDITABLE = re.compile(r"^(?:-e|--editable)(?:\s+|=)?(\S+)$")
_VCS_PREFIXES = ("git+", "hg+", "svn+", "bzr+", "http://", "https://", "file:")


def normalize_name(name: str) -> str:
    """PEP 503 normalized name. "Flask_Script" and "flask-script" are the same package."""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_requirement(line: str, dep_type: str = "runtime") -> Dependency | None:
    """Parse one PEP 508 requirement string. Returns None if it isn't one."""
    line = line.strip()
    if not line:
        return None

    match = _REQ.match(line)
    if not match:
        return None
    name, _extras, rest = match.groups()

    rest = rest.split(";", 1)[0].strip()
    is_local = rest.startswith("@")
    # poetry writes "build (>=1.2.1,<2.0.0)"
    spec = rest.lstrip("@").strip() if is_local else rest.replace(" ", "").strip("()")

    return Dependency(
        name=name,
        version_spec=spec or "*",
        ecosystem="pypi",
        dep_type=dep_type,
        is_local=is_local,
    )


def parse_requirements_txt(path: Path, dep_type: str | None = None) -> list[Dependency]:
    """Parse a pip requirements file. Follows -r includes.

    requirements-dev.txt, requirements_test.txt and the like are tagged "dev".
    """
    if dep_type is None:
        dep_type = "dev" if re.search(r"dev|test|lint|doc", path.name.lower()) else "runtime"
    return _parse_requirements(path, dep_type, seen=set())


def _parse_requirements(path: Path, dep_type: str, seen: set[Path]) -> list[Dependency]:
    if not path.exists():
        raise ManifestError(f"No such file: {path}")

    resolved = path.resolve()
    if resolved in seen:
        return []
    seen.add(resolved)

    deps: list[Dependency] = []
    for line in _logical_lines(path.read_text(encoding="utf-8")):
        include = _INCLUDE.match(line)
        if include:
            nested = path.parent / include.group(1)
            if nested.exists():
                deps.extend(_parse_requirements(nested, dep_type, seen))
            continue

        editable = _EDITABLE.match(line)
        if editable:
            target = editable.group(1)
            egg = _EGG.search(target)
            if egg:
                deps.append(Dependency(egg.group(1), target, "pypi", dep_type, is_local=True))
            continue

        # -c constraints, --index-url, --hash-only lines and friends
        if line.startswith("-"):
            continue

        if line.startswith(_VCS_PREFIXES) or line.startswith((".", "/")):
            egg = _EGG.search(line)
            if egg:
                deps.append(Dependency(egg.group(1), line, "pypi", dep_type, is_local=True))
            continue

        line = re.split(r"\s--", line, maxsplit=1)[0]
        dep = parse_requirement(line, dep_type)
        if dep is not None:
            deps.append(dep)
    return deps


def _logical_lines(text: str) -> list[str]:
    lines: list[str] = []
    buf = ""
    for raw in text.splitlines():
        if raw.rstrip().endswith("\\"):
            buf += raw.rstrip()[:-1] + " "
            continue
        full = buf + raw
        buf = ""
        full = re.sub(r"(^|\s)#.*$", "", full).strip()
        if full:
            lines.append(full)
    if buf.strip():
        lines.append(buf.strip())
    return lines


def parse_pyproject_toml(path: Path) -> list[Dependency]:
    """Parse pyproject.toml.

    Reads PEP 621 [project] dependencies and optional-dependencies,
    PEP 735 [dependency-groups], and Poetry's [tool.poetry] tables.
    """
    data = load_toml(path)
    project = data.get("project") or {}
    own_name = normalize_name(str(project.get("name") or (data.get("tool", {}).get("poetry", {}).get("name") or "")))

    deps: list[Dependency] = []

    for req in project.get("dependencies") or []:
        deps.append(parse_requirement(str(req), "runtime"))

    for reqs in (project.get("optional-dependencies") or {}).values():
        for req in reqs or []:
            deps.append(parse_requirement(str(req), "optional"))

    for reqs in (data.get("dependency-groups") or {}).values():
        for req in reqs or []:
            # {include-group = "..."} entries just point at another group
            if isinstance(req, str):
                deps.append(parse_requirement(req, "dev"))

    for req in (data.get("tool", {}).get("uv", {}).get("dev-dependencies") or []):
        deps.append(parse_requirement(str(req), "dev"))

    poetry = data.get("tool", {}).get("poetry") or {}
    deps.extend(_poetry_table(poetry.get("dependencies"), "runtime"))
    deps.extend(_poetry_table(poetry.get("dev-dependencies"), "dev"))
    for group in (poetry.get("group") or {}).values():
        deps.extend(_poetry_table((group or {}).get("dependencies"), "dev"))

    # a package listing itself with extras, e.g. "stack-rot[test]"
    return [d for d in deps if d is not None and normalize_name(d.name) != own_name]


def parse_pipfile(path: Path) -> list[Dependency]:
    """Parse a Pipfile ([packages] and [dev-packages])."""
    data = load_toml(path)
    return _poetry_table(data.get("packages"), "runtime") + _poetry_table(
        data.get("dev-packages"), "dev"
    )


def _poetry_table(table: dict | None, dep_type: str) -> list[Dependency]:
    """Poetry and Pipfile use the same shape: name = "spec" or name = {version = ...}."""
    deps: list[Dependency] = []
    for name, value in (table or {}).items():
        if name.lower() == "python":
            continue
        if isinstance(value, list):
            value = value[0] if value else "*"
        if isinstance(value, dict):
            is_local = any(k in value for k in ("path", "git", "url", "file", "editable"))
            spec = str(value.get("version", "*"))
        else:
            is_local = False
            spec = str(value)
        deps.append(Dependency(name, spec, "pypi", dep_type, is_local=is_local))
    return deps


def parse_poetry_lock(path: Path) -> list[Dependency]:
    """Parse poetry.lock. Packages from a path, git or url source are local."""
    data = load_toml(path)
    deps: list[Dependency] = []
    for pkg in data.get("package") or []:
        source = (pkg.get("source") or {}).get("type")
        groups = pkg.get("groups") or []
        dep_type = "runtime" if not groups or "main" in groups else "dev"
        deps.append(_locked(pkg["name"], str(pkg.get("version", "*")), dep_type, source in ("directory", "file", "git", "url")))
    return deps


def parse_uv_lock(path: Path) -> list[Dependency]:
    """Parse uv.lock. Only packages with a registry source are looked up."""
    data = load_toml(path)
    deps: list[Dependency] = []
    for pkg in data.get("package") or []:
        source = pkg.get("source") or {}
        deps.append(_locked(pkg["name"], str(pkg.get("version", "*")), "runtime", "registry" not in source))
    return deps


def parse_pipfile_lock(path: Path) -> list[Dependency]:
    """Parse Pipfile.lock (JSON, "default" and "develop" sections)."""
    if not path.exists():
        raise ManifestError(f"No such file: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ManifestError(f"Invalid JSON in {path}: {e}") from e

    deps: list[Dependency] = []
    for section, dep_type in (("default", "runtime"), ("develop", "dev")):
        for name, info in (data.get(section) or {}).items():
            info = info or {}
            is_local = any(k in info for k in ("path", "git", "file", "editable"))
            version = str(info.get("version", "*")).lstrip("=")
            deps.append(_locked(name, version, dep_type, is_local))
    return deps


def _locked(name: str, version: str, dep_type: str, is_local: bool) -> Dependency:
    return Dependency(
        name=name,
        version_spec=version,
        ecosystem="pypi",
        dep_type=dep_type,
        is_local=is_local,
        locked_version=None if is_local else version,
    )
