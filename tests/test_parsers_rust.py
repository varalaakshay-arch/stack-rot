"""Tests for stack_rot.parsers.rust."""

from __future__ import annotations

from pathlib import Path

from stack_rot.parsers.rust import parse_cargo_toml

FIXTURE = Path(__file__).parent / "fixtures" / "rust" / "Cargo.toml"


def _deps():
    return {d.name: d for d in parse_cargo_toml(FIXTURE)}


def test_reads_all_sections() -> None:
    deps = _deps()
    assert deps["serde"].dep_type == "runtime"
    assert deps["tempdir"].dep_type == "dev"
    assert deps["cc"].dep_type == "build"
    assert deps["atty"].dep_type == "runtime"
    assert all(d.ecosystem == "crates" for d in deps.values())


def test_renamed_crate_uses_package_name() -> None:
    deps = _deps()
    assert "yaml" not in deps
    assert deps["serde_yaml"].version_spec == "0.9"


def test_path_and_git_are_local() -> None:
    deps = _deps()
    assert deps["local-crate"].is_local
    assert deps["from-git"].is_local
    assert not deps["serde"].is_local


def test_workspace_inherited_dep_not_duplicated() -> None:
    tokio = [d for d in parse_cargo_toml(FIXTURE) if d.name == "tokio"]
    assert len(tokio) == 1
    assert tokio[0].version_spec == "workspace"
