"""Tests for `stack-rot why`."""

from __future__ import annotations

import json

from click.testing import CliRunner

from stack_rot.cli import main
from stack_rot.registries import RegistryInfo
from stack_rot.rotdb import RotDB
from stack_rot.why import explain


class _Reg:
    def __init__(self, infos: dict[tuple[str, str], RegistryInfo]) -> None:
        self.infos = infos

    def fetch(self, name: str, ecosystem: str = "npm") -> RegistryInfo:
        return self.infos.get((ecosystem, name), RegistryInfo(name=name, not_found=True))


def test_curated_package() -> None:
    [answer] = explain("moment", None, RotDB.load_default(), _Reg({}))
    assert answer["ecosystem"] == "npm"
    assert answer["status"] == "dead"
    assert "dayjs" in answer["alternatives"]
    assert answer["verified_by"]


def test_package_on_several_registries() -> None:
    reg = _Reg(
        {
            ("npm", "requests"): RegistryInfo(name="requests", latest_version="0.3.0"),
            ("pypi", "requests"): RegistryInfo(name="requests", latest_version="2.34.2"),
        }
    )
    answers = explain("requests", None, RotDB.load_default(), reg)
    assert [a["ecosystem"] for a in answers] == ["npm", "pypi"]
    assert all(a["status"] == "healthy" for a in answers)


def test_registry_deprecation() -> None:
    reg = _Reg({("npm", "old"): RegistryInfo(name="old", latest_version="1.0.0", is_deprecated=True, deprecation_message="use new")})
    [answer] = explain("old", "npm", RotDB.load_default(), reg)
    assert (answer["status"], answer["reason"]) == ("deprecated", "use new")


def test_go_module_paths_only_ask_go() -> None:
    asked = []

    class Spy(_Reg):
        def fetch(self, name, ecosystem="npm"):
            asked.append(ecosystem)
            return super().fetch(name, ecosystem)

    explain("github.com/spf13/cobra", None, RotDB.load_default(), Spy({}))
    assert set(asked) == {"go"}


def test_unknown_package_returns_nothing() -> None:
    assert explain("nope-nope", None, RotDB.load_default(), _Reg({})) == []


def test_cli_why_offline_json() -> None:
    result = CliRunner().invoke(main, ["why", "--no-network", "--format", "json", "failure"])
    assert result.exit_code == 0
    [answer] = json.loads(result.output)
    assert answer["ecosystem"] == "crates"
    assert "anyhow" in answer["alternatives"]


def test_cli_why_not_found_exits_2() -> None:
    result = CliRunner().invoke(main, ["why", "--no-network", "definitely-not-curated"])
    assert result.exit_code == 2


def test_scan_is_still_the_default_command() -> None:
    explicit = CliRunner().invoke(main, ["scan", "--no-network", "tests/fixtures/sample-package.json"])
    implicit = CliRunner().invoke(main, ["--no-network", "tests/fixtures/sample-package.json"])
    assert explicit.exit_code == implicit.exit_code == 1
    assert explicit.output == implicit.output


def test_version_flag() -> None:
    result = CliRunner().invoke(main, ["--version"])
    assert result.exit_code == 0
    assert "stack-rot" in result.output
