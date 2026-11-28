"""Tests for lockfile parsing and --deep merging."""

from __future__ import annotations

import json
from pathlib import Path

from click.testing import CliRunner

from stack_rot.cli import main
from stack_rot.parsers import find_lockfile, merge_lockfile, parse_manifest
from stack_rot.parsers.npm import parse_package_lock
from stack_rot.parsers.python import parse_pipfile_lock, parse_poetry_lock, parse_uv_lock
from stack_rot.parsers.rust import parse_cargo_lock
from stack_rot.registries import RegistryInfo
from stack_rot.rotdb import RotDB
from stack_rot.scanner import scan

LOCK = Path(__file__).parent / "fixtures" / "lock"


def _names(deps):
    return {d.name for d in deps}


def test_package_lock_v3_has_every_installed_package() -> None:
    deps = parse_package_lock(LOCK / "npm" / "package-lock.json")
    names = _names(deps)
    assert {"express", "request", "moment", "mocha"} <= names
    assert "body-parser" in names
    assert len(deps) > 100
    assert all(d.locked_version for d in deps)


def test_package_lock_v3_dev_flag() -> None:
    deps = {d.name: d for d in parse_package_lock(LOCK / "npm" / "package-lock.json")}
    assert deps["mocha"].dep_type == "dev"
    assert deps["express"].dep_type == "runtime"


def test_package_lock_v1_nested_tree() -> None:
    deps = {d.name: d for d in parse_package_lock(LOCK / "npm-v1-package-lock.json")}
    assert deps["debug"].locked_version == "2.6.9"
    assert deps["left-pad"].dep_type == "dev"
    assert deps["local-thing"].is_local


def test_package_lock_workspace_links_are_local(tmp_path: Path) -> None:
    path = tmp_path / "package-lock.json"
    path.write_text(
        json.dumps(
            {
                "lockfileVersion": 3,
                "packages": {
                    "": {"name": "root"},
                    "packages/app": {"name": "app", "version": "1.0.0"},
                    "node_modules/app": {"resolved": "packages/app", "link": True},
                    "node_modules/a/node_modules/b": {"version": "2.0.0"},
                },
            }
        )
    )
    deps = {d.name: d for d in parse_package_lock(path)}
    assert deps["app"].is_local
    assert not deps["b"].is_local


def test_cargo_lock() -> None:
    deps = {d.name: d for d in parse_cargo_lock(LOCK / "cargo" / "Cargo.lock")}
    assert deps["serde_yaml"].locked_version.endswith("+deprecated")
    assert deps["lockdemo"].is_local
    assert not deps["atty"].is_local


def test_poetry_lock() -> None:
    deps = _names(parse_poetry_lock(LOCK / "poetry" / "poetry.lock"))
    assert {"requests", "nose", "oauth2client", "urllib3"} <= deps


def test_uv_lock_marks_editable_project_local() -> None:
    deps = {d.name: d for d in parse_uv_lock(LOCK / "uv" / "uv.lock")}
    assert deps["stack-rot"].is_local
    assert not deps["httpx"].is_local


def test_pipfile_lock() -> None:
    deps = {d.name: d for d in parse_pipfile_lock(LOCK / "pipenv" / "Pipfile.lock")}
    assert deps["requests"].locked_version == "2.31.0"
    assert deps["pytest"].dep_type == "dev"
    assert deps["mylib"].is_local


def test_find_lockfile() -> None:
    assert find_lockfile(LOCK / "npm" / "package.json").name == "package-lock.json"
    assert find_lockfile(LOCK / "poetry" / "pyproject.toml").name == "poetry.lock"
    assert find_lockfile(LOCK / "cargo" / "Cargo.toml").name == "Cargo.lock"
    assert find_lockfile(Path(__file__).parent / "fixtures" / "go" / "go.mod") is None


def test_merge_marks_transitive_and_copies_locked_version() -> None:
    manifest = LOCK / "npm" / "package.json"
    merged = {d.name: d for d in merge_lockfile(parse_manifest(manifest), parse_manifest(find_lockfile(manifest)))}
    assert merged["express"].dep_type == "runtime"
    assert merged["express"].version_spec == "^4.18.2"
    assert merged["express"].locked_version
    assert merged["body-parser"].dep_type == "transitive"


def test_merge_matches_python_names_loosely() -> None:
    manifest = LOCK / "uv" / "pyproject.toml"
    merged = merge_lockfile(parse_manifest(manifest), parse_manifest(find_lockfile(manifest)))
    rich = [d for d in merged if d.name.lower() == "rich"]
    assert len(rich) == 1
    assert rich[0].dep_type == "runtime"


class _Reg:
    def __init__(self, info: RegistryInfo) -> None:
        self.info = info

    def fetch(self, name: str, ecosystem: str = "npm") -> RegistryInfo:
        return self.info


def test_deprecated_locked_version_is_flagged() -> None:
    from stack_rot.parsers import Dependency

    dep = Dependency("glob", "8.1.0", "npm", "transitive", locked_version="8.1.0")
    info = RegistryInfo(name="glob", latest_version="11.0.0", bad_versions={"8.1.0": "Old versions of glob are not supported"})
    [finding] = scan([dep], RotDB.from_json('{"packages": {}}'), _Reg(info))
    assert finding.status == "deprecated"
    assert "8.1.0" in finding.reason
    assert "11.0.0" in finding.reason


def test_yanked_locked_version_is_flagged() -> None:
    from stack_rot.parsers import Dependency

    dep = Dependency("x", "1.0.1", "crates", "runtime", locked_version="1.0.1")
    info = RegistryInfo(name="x", latest_version="1.0.2", bad_versions={"1.0.1": "yanked"})
    [finding] = scan([dep], RotDB.from_json('{"packages": {}}'), _Reg(info))
    assert finding.reason.startswith("Installed version 1.0.1 is yanked.")


def test_cli_deep_transitive_problems_do_not_fail_build(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text('{"dependencies": {"express": "^4"}}')
    (tmp_path / "package-lock.json").write_text(
        json.dumps(
            {
                "lockfileVersion": 3,
                "packages": {
                    "": {},
                    "node_modules/express": {"version": "4.18.2"},
                    "node_modules/request": {"version": "2.88.2"},
                },
            }
        )
    )
    result = CliRunner().invoke(main, ["--no-network", "--deep", "--format", "json", str(tmp_path)])
    findings = {f["name"]: f for f in json.loads(result.output)["manifests"][0]["findings"]}
    assert findings["request"]["status"] == "deprecated"
    assert findings["request"]["dep_type"] == "transitive"
    assert result.exit_code == 0


def test_cli_without_deep_ignores_lockfile() -> None:
    result = CliRunner().invoke(main, ["--no-network", "--format", "json", str(LOCK / "npm")])
    findings = json.loads(result.output)["manifests"][0]["findings"]
    assert len(findings) == 4
