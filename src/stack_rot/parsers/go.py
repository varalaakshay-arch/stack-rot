"""go.mod parser."""

from __future__ import annotations

import re
from pathlib import Path

from stack_rot.parsers.base import Dependency, ManifestError

_REPLACE = re.compile(r"^(\S+)(?:\s+\S+)?\s+=>\s+(\S+)")


def parse_go_mod(path: Path) -> list[Dependency]:
    """Parse a go.mod file.

    Reads every require directive, single line and block form. Indirect
    requirements are kept but tagged "indirect". Modules replaced with a
    local directory are marked local.
    """
    if not path.exists():
        raise ManifestError(f"No such file: {path}")

    requires: list[tuple[str, str, bool]] = []
    local_replaced: set[str] = set()
    block: str | None = None

    for raw in path.read_text(encoding="utf-8").splitlines():
        indirect = "// indirect" in raw
        line = raw.split("//", 1)[0].strip()
        if not line:
            continue

        if block:
            if line == ")":
                block = None
                continue
            directive, body = block, line
        else:
            directive, _, body = line.partition(" ")
            body = body.strip()
            if body == "(":
                block = directive
                continue

        _handle(directive, body, indirect, requires, local_replaced)

    return [
        Dependency(
            name=module,
            version_spec=version,
            ecosystem="go",
            dep_type="indirect" if indirect else "runtime",
            is_local=module in local_replaced,
        )
        for module, version, indirect in requires
    ]


def _handle(
    directive: str,
    body: str,
    indirect: bool,
    requires: list[tuple[str, str, bool]],
    local_replaced: set[str],
) -> None:
    if directive == "require":
        parts = body.split()
        if len(parts) >= 2:
            requires.append((parts[0], parts[1], indirect))
    elif directive == "replace":
        match = _REPLACE.match(body)
        if match and match.group(2).startswith((".", "/")):
            local_replaced.add(match.group(1))
