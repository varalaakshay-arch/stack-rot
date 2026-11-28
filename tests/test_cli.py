"""Tests for the stack-rot command. All run with --no-network."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from click.testing import CliRunner

from stack_rot.cli import main

FIXTURES = Path(__file__).parent / "fixtures"


def _run(*args: str):
    return CliRunner().invoke(main, ["--no-network", *args])


def test_flags_known_rot_and_exits_1() -> None:
    result = _run(str(FIXTURES / "sample-package.json"))
    assert result.exit_code == 1
    assert "moment" in result.output
    assert "dayjs" in result.output


def test_clean_project_exits_0(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"dependencies": {"express": "^4"}}')
    result = _run(str(tmp_path))
    assert result.exit_code == 0


def test_missing_path_exits_2(tmp_path: Path) -> None:
    result = _run(str(tmp_path / "nope.json"))
    assert result.exit_code == 2


def test_directory_without_manifest_exits_2(tmp_path: Path) -> None:
    result = _run(str(tmp_path))
    assert result.exit_code == 2
    assert "no supported manifest" in result.output


def test_unknown_file_type_exits_2(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text("hi")
    assert _run(str(path)).exit_code == 2


def test_scans_every_manifest_in_directory(tmp_path: Path) -> None:
    shutil.copy(FIXTURES / "go" / "go.mod", tmp_path / "go.mod")
    shutil.copy(FIXTURES / "rust" / "Cargo.toml", tmp_path / "Cargo.toml")
    (tmp_path / "requirements.txt").write_text("nose\n")

    result = _run("--format", "json", str(tmp_path))
    data = json.loads(result.output)
    names = {Path(m["path"]).name for m in data["manifests"]}
    assert names == {"go.mod", "Cargo.toml", "requirements.txt"}
    assert result.exit_code == 1


def test_json_output_shape() -> None:
    result = _run("--format", "json", str(FIXTURES / "python" / "Pipfile"))
    data = json.loads(result.output)
    [manifest] = data["manifests"]
    by_name = {f["name"]: f for f in manifest["findings"]}
    assert by_name["sklearn"]["status"] == "deprecated"
    assert by_name["sklearn"]["alternatives"] == ["scikit-learn"]
    assert by_name["mylib"]["status"] == "skipped"
    assert manifest["health_score"] is not None


def test_ignore_option() -> None:
    result = _run("--ignore", "sklearn", str(FIXTURES / "python" / "Pipfile"))
    assert "sklearn" not in result.output
    assert result.exit_code == 0


def test_rust_fixture_finds_rustsec_entries() -> None:
    result = _run("--format", "json", str(FIXTURES / "rust" / "Cargo.toml"))
    statuses = {f["name"]: f["status"] for f in json.loads(result.output)["manifests"][0]["findings"]}
    assert statuses["failure"] in ("dead", "deprecated")
    assert statuses["serde_yaml"] == "deprecated"
    assert statuses["atty"] == "dead"
    assert statuses["local-crate"] == "skipped"


def test_markdown_output() -> None:
    result = _run("--format", "markdown", str(FIXTURES / "sample-package.json"))
    assert result.output.startswith("## stack-rot report")
    assert "| Package | Version | Status | Why | Migrate to |" in result.output
    assert "[moment](https://" in result.output
    assert "dayjs" in result.output


def test_markdown_clean_project(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"dependencies": {"express": "^4"}}')
    result = _run("--format", "markdown", str(tmp_path))
    assert "No abandoned or deprecated dependencies found" in result.output


def test_output_works_with_windows_encoding() -> None:
    """Windows CI and `stack-rot > file` use cp1252, which can't print emoji."""
    import os
    import subprocess
    import sys

    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    result = subprocess.run(
        [sys.executable, "-m", "stack_rot.cli", "--no-network", str(FIXTURES / "sample-package.json")],
        capture_output=True,
        env=env,
    )
    assert result.returncode == 1, result.stderr.decode(errors="replace")
    assert "moment" in result.stdout.decode("utf-8")
