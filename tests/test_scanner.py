"""Tests for stack_rot.scanner."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from stack_rot.parsers import Dependency
from stack_rot.registries import RegistryInfo
from stack_rot.rotdb import RotDB
from stack_rot.scanner import scan

NOW = datetime(2026, 11, 1, tzinfo=timezone.utc)

DB = RotDB.from_json(
    json.dumps(
        {
            "packages": {
                "pypi": {
                    "nose": {
                        "status": "dead",
                        "reason": "unmaintained",
                        "alternatives": ["pytest"],
                        "evidence": "https://example.com",
                        "verified_by": "test",
                        "verified_date": "2026-11-01",
                    }
                }
            }
        }
    )
)


class FakeRegistry:
    def __init__(self, infos: dict[str, RegistryInfo]) -> None:
        self.infos = infos
        self.calls: list[tuple[str, str]] = []

    def fetch(self, name: str, ecosystem: str = "npm") -> RegistryInfo:
        self.calls.append((ecosystem, name))
        return self.infos.get(name, RegistryInfo(name=name))


def _dep(name: str, ecosystem: str = "pypi", is_local: bool = False) -> Dependency:
    return Dependency(name, "*", ecosystem, "runtime", is_local)


def test_rotdb_wins_and_skips_registry() -> None:
    reg = FakeRegistry({})
    [finding] = scan([_dep("nose")], DB, reg)
    assert finding.status == "dead"
    assert finding.source == "rot-db"
    assert reg.calls == []


def test_rotdb_lookup_uses_normalized_python_names() -> None:
    [finding] = scan([_dep("Nose")], DB, FakeRegistry({}))
    assert finding.status == "dead"


def test_registry_deprecation() -> None:
    reg = FakeRegistry(
        {"old": RegistryInfo(name="old", is_deprecated=True, deprecation_message="gone", url="https://x")}
    )
    [finding] = scan([_dep("old")], DB, reg)
    assert (finding.status, finding.reason, finding.evidence) == ("deprecated", "gone", "https://x")


def test_not_found_is_unknown() -> None:
    reg = FakeRegistry({"ghost": RegistryInfo(name="ghost", not_found=True)})
    assert scan([_dep("ghost")], DB, reg)[0].status == "unknown"


def test_local_deps_are_skipped_without_network() -> None:
    reg = FakeRegistry({})
    [finding] = scan([_dep("mylib", is_local=True)], DB, reg)
    assert finding.status == "skipped"
    assert reg.calls == []


def test_stale_only_when_asked() -> None:
    old = RegistryInfo(name="slow", last_published=datetime(2020, 1, 1, tzinfo=timezone.utc))
    reg = FakeRegistry({"slow": old})
    assert scan([_dep("slow")], DB, reg, now=NOW)[0].status == "healthy"
    stale = scan([_dep("slow")], DB, reg, stale_after_years=3, now=NOW)[0]
    assert stale.status == "stale"
    assert "2020-01-01" in stale.reason


def test_recent_release_is_not_stale() -> None:
    fresh = RegistryInfo(name="fresh", last_published=datetime(2026, 6, 1, tzinfo=timezone.utc))
    reg = FakeRegistry({"fresh": fresh})
    assert scan([_dep("fresh")], DB, reg, stale_after_years=1, now=NOW)[0].status == "healthy"


def test_results_keep_input_order() -> None:
    deps = [_dep(f"pkg{i}") for i in range(30)]
    findings = scan(deps, DB, FakeRegistry({}))
    assert [f.dependency.name for f in findings] == [d.name for d in deps]
