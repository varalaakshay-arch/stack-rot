"""package.json parser (npm, yarn, pnpm)."""

from __future__ import annotations

import json
from pathlib import Path

from stack_rot.parsers.base import Dependency, ManifestError

# version specs that point somewhere other than the npm registry
_LOCAL_PREFIXES = (
    "workspace:", "file:", "link:", "portal:", "patch:",
    "git:", "git+", "github:", "gitlab:", "bitbucket:",
    "http://", "https://",
)


def parse_package_json(path: Path) -> list[Dependency]:
    """Parse a package.json file and return all dependencies.

    Reads "dependencies" and "devDependencies". Peer and optional
    dependencies are ignored.
    """
    if not path.exists():
        raise ManifestError(f"No such file: {path}")

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ManifestError(f"Invalid JSON in {path}: {e}") from e

    if not isinstance(data, dict):
        raise ManifestError(f"{path} is not a JSON object")

    deps: list[Dependency] = []
    for section, dep_type in (("dependencies", "runtime"), ("devDependencies", "dev")):
        for name, version in (data.get(section) or {}).items():
            deps.append(_make(name, str(version), dep_type))
    return deps


def _make(name: str, spec: str, dep_type: str) -> Dependency:
    # "foo": "npm:bar@^1.0.0" installs bar under the name foo
    if spec.startswith("npm:"):
        target = spec[4:]
        at = target.rfind("@")
        if at > 0:
            name, spec = target[:at], target[at + 1:]
        else:
            name, spec = target, "*"

    return Dependency(
        name=name,
        version_spec=spec,
        ecosystem="npm",
        dep_type=dep_type,
        is_local=_is_local(spec),
    )


def _is_local(spec: str) -> bool:
    if spec.startswith(_LOCAL_PREFIXES):
        return True
    if spec.startswith((".", "/", "~/")):
        return True
    # github shorthand: "user/repo" or "user/repo#branch"
    first = spec.split("#", 1)[0]
    return "/" in first and not first.startswith("@") and " " not in first
