from __future__ import annotations

import sys
from pathlib import Path

from stack_rot.parsers.base import ManifestError

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib


def load_toml(path: Path) -> dict:
    if not path.exists():
        raise ManifestError(f"No such file: {path}")
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ManifestError(f"Invalid TOML in {path}: {e}") from e
