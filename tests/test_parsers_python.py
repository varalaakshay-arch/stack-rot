"""Tests for stack_rot.parsers.python."""

from __future__ import annotations

from pathlib import Path

import pytest

from stack_rot.parsers import ManifestError, parse_manifest
from stack_rot.parsers.python import (
    normalize_name,
    parse_pipfile,
    parse_pyproject_toml,
    parse_requirement,
    parse_requirements_txt,
)

FIXTURES = Path(__file__).parent / "fixtures" / "python"


def _by_name(deps):
    return {d.name: d for d in deps}


def test_requirements_txt_reads_names_and_specs() -> None:
    deps = _by_name(parse_requirements_txt(FIXTURES / "requirements.txt"))
    assert deps["Django"].version_spec == ">=4.2,<5.0"
    assert deps["requests"].version_spec == "==2.31.0"
    assert deps["nose"].version_spec == "==1.3.7"
    assert deps["Flask_Script"].version_spec == "*"
    assert deps["boto"].version_spec == "*"
    assert deps["cryptography"].version_spec == "==41.0.0"
    assert all(d.ecosystem == "pypi" for d in deps.values())


def test_requirements_txt_marks_vcs_and_editable_as_local() -> None:
    deps = _by_name(parse_requirements_txt(FIXTURES / "requirements.txt"))
    assert deps["pkg-from-git"].is_local
    assert deps["editable-pkg"].is_local
    assert not deps["Django"].is_local


def test_requirements_txt_follows_includes_without_looping() -> None:
    deps = _by_name(parse_requirements_txt(FIXTURES / "requirements.txt"))
    assert "pytest" in deps


def test_requirements_dev_file_is_tagged_dev() -> None:
    deps = parse_requirements_txt(FIXTURES / "requirements-dev.txt")
    assert {d.dep_type for d in deps} == {"dev"}


def test_requirements_txt_skips_options(tmp_path: Path) -> None:
    path = tmp_path / "requirements.txt"
    path.write_text("--index-url https://x\n-c constraints.txt\n\n# comment\nrich\n")
    assert [d.name for d in parse_requirements_txt(path)] == ["rich"]


def test_requirements_txt_missing_include_is_ignored(tmp_path: Path) -> None:
    path = tmp_path / "requirements.txt"
    path.write_text("-r does-not-exist.txt\nrich\n")
    assert [d.name for d in parse_requirements_txt(path)] == ["rich"]


def test_requirements_txt_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match="No such file"):
        parse_requirements_txt(tmp_path / "requirements.txt")


@pytest.mark.parametrize(
    "line,name,spec",
    [
        ("requests", "requests", "*"),
        ("requests >= 2.0", "requests", ">=2.0"),
        ("uvicorn[standard]>=0.20", "uvicorn", ">=0.20"),
        ("build (>=1.2.1,<2.0.0)", "build", ">=1.2.1,<2.0.0"),
        ("tomli; python_version < '3.11'", "tomli", "*"),
    ],
)
def test_parse_requirement(line: str, name: str, spec: str) -> None:
    dep = parse_requirement(line)
    assert dep is not None
    assert (dep.name, dep.version_spec) == (name, spec)


def test_normalize_name() -> None:
    assert normalize_name("Flask_Script") == "flask-script"
    assert normalize_name("zope.interface") == "zope-interface"


def test_pyproject_pep621_and_groups() -> None:
    deps = parse_pyproject_toml(FIXTURES / "pyproject.toml")
    got = {(d.name, d.dep_type) for d in deps}
    assert got == {
        ("httpx", "runtime"),
        ("typed-ast", "runtime"),
        ("sphinx", "optional"),
        ("pytest", "dev"),
        ("nose", "dev"),
        ("ruff", "dev"),
    }


def test_pyproject_poetry() -> None:
    deps = _by_name(parse_pyproject_toml(FIXTURES / "poetry" / "pyproject.toml"))
    assert "python" not in deps
    assert deps["requests"].version_spec == "^2.31"
    assert deps["oauth2client"].version_spec == "^4.1"
    assert deps["local-lib"].is_local
    assert deps["pytest"].dep_type == "dev"


def test_pipfile() -> None:
    deps = _by_name(parse_pipfile(FIXTURES / "Pipfile"))
    assert deps["flask"].version_spec == "*"
    assert deps["sklearn"].version_spec == "==0.0"
    assert deps["mylib"].is_local
    assert deps["pytest"].dep_type == "dev"


def test_invalid_toml_raises(tmp_path: Path) -> None:
    path = tmp_path / "pyproject.toml"
    path.write_text("[project\nname=")
    with pytest.raises(ManifestError, match="Invalid TOML"):
        parse_pyproject_toml(path)


def test_parse_manifest_dispatches_by_name() -> None:
    assert parse_manifest(FIXTURES / "Pipfile")
    assert parse_manifest(FIXTURES / "requirements.txt")
