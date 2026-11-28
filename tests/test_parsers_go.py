"""Tests for stack_rot.parsers.go."""

from __future__ import annotations

from pathlib import Path

from stack_rot.parsers.go import parse_go_mod

FIXTURE = Path(__file__).parent / "fixtures" / "go" / "go.mod"


def test_reads_single_line_and_block_requires() -> None:
    deps = {d.name: d for d in parse_go_mod(FIXTURE)}
    assert set(deps) == {
        "github.com/golang/protobuf",
        "github.com/spf13/cobra",
        "github.com/mitchellh/go-homedir",
        "example.com/internal/tools",
    }
    assert deps["github.com/golang/protobuf"].version_spec == "v1.5.4"
    assert all(d.ecosystem == "go" for d in deps.values())


def test_indirect_requires_are_tagged() -> None:
    deps = {d.name: d for d in parse_go_mod(FIXTURE)}
    assert deps["github.com/mitchellh/go-homedir"].dep_type == "indirect"
    assert deps["github.com/spf13/cobra"].dep_type == "runtime"


def test_local_replace_marks_module_local() -> None:
    deps = {d.name: d for d in parse_go_mod(FIXTURE)}
    assert deps["example.com/internal/tools"].is_local
    # replaced with another module version, still a registry module
    assert not deps["github.com/spf13/cobra"].is_local


def test_empty_go_mod(tmp_path: Path) -> None:
    path = tmp_path / "go.mod"
    path.write_text("module example.com/x\n\ngo 1.22\n")
    assert parse_go_mod(path) == []
