"""Tests for stack_rot.registries. No real network calls."""

from __future__ import annotations

import httpx
import pytest

from stack_rot.registries import OfflineRegistry, Registry, crates, golang, npm, pypi


def test_npm_deprecated_latest() -> None:
    info = npm.parse_payload(
        "request",
        {
            "dist-tags": {"latest": "2.88.2"},
            "time": {"2.88.2": "2020-02-11T16:35:33.000Z"},
            "versions": {"2.88.2": {"deprecated": "request has been deprecated"}},
        },
    )
    assert info.is_deprecated
    assert info.deprecation_message == "request has been deprecated"
    assert info.last_published.year == 2020
    assert info.url == "https://www.npmjs.com/package/request"


def test_pypi_inactive_classifier() -> None:
    info = pypi.parse_payload(
        "oauth2client",
        {
            "info": {
                "version": "4.1.3",
                "summary": "OAuth 2.0 client library",
                "classifiers": [pypi.INACTIVE],
            },
            "releases": {"4.1.3": [{"upload_time_iso_8601": "2018-09-07T21:38:16Z"}]},
        },
    )
    assert info.is_deprecated
    assert "Inactive" in info.deprecation_message
    assert info.last_published.year == 2018


def test_pypi_all_files_yanked() -> None:
    info = pypi.parse_payload(
        "x",
        {
            "info": {"version": "1.0", "summary": "x"},
            "releases": {"1.0": [{"yanked": True, "yanked_reason": "broken build"}]},
        },
    )
    assert info.is_deprecated
    assert "broken build" in info.deprecation_message


@pytest.mark.parametrize(
    "summary,flagged",
    [
        ("deprecated sklearn package, use scikit-learn instead", True),
        ('Removed: please install "tensorflow" instead.', True),
        ("Parameterized testing (DEPRECATED; See parameterized)", True),
        ("A tool to find deprecated API usage", False),
        ("Python HTTP for Humans.", False),
    ],
)
def test_pypi_summary_heuristic(summary: str, flagged: bool) -> None:
    info = pypi.parse_payload("x", {"info": {"version": "1", "summary": summary}, "releases": {}})
    assert info.is_deprecated is flagged


def test_go_deprecation_comment() -> None:
    text = '// Deprecated: Use the "google.golang.org/protobuf" module instead.\nmodule github.com/golang/protobuf\n\ngo 1.17\n'
    assert golang.deprecation_from_go_mod(text) == 'Use the "google.golang.org/protobuf" module instead.'


def test_go_deprecation_inline_comment() -> None:
    assert golang.deprecation_from_go_mod("module x // Deprecated: use y\n") == "use y"


def test_go_no_deprecation() -> None:
    text = "// Copyright notice\n\nmodule github.com/spf13/cobra\n// Deprecated: not attached\n"
    assert golang.deprecation_from_go_mod(text) is None


def test_go_escape_path() -> None:
    assert golang.escape_path("github.com/BurntSushi/toml") == "github.com/!burnt!sushi/toml"


def test_crates_deprecated_build_tag() -> None:
    info = crates.parse_payload(
        "serde_yaml",
        {
            "crate": {"max_stable_version": "0.9.34+deprecated"},
            "versions": [{"num": "0.9.34+deprecated", "yanked": False, "created_at": "2024-03-25T00:00:00Z"}],
        },
    )
    assert info.is_deprecated
    assert info.last_published.year == 2024


def test_crates_all_yanked() -> None:
    info = crates.parse_payload(
        "x", {"crate": {"max_version": "0.1.0"}, "versions": [{"yanked": True}]}
    )
    assert info.is_deprecated


def _registry(handler) -> Registry:
    return Registry(client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_registry_routes_by_ecosystem_and_caches() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if request.url.host == "pypi.org":
            return httpx.Response(200, json={"info": {"version": "1.0", "summary": ""}, "releases": {}})
        return httpx.Response(404)

    with _registry(handler) as reg:
        assert reg.fetch("requests", "pypi").latest_version == "1.0"
        reg.fetch("requests", "pypi")
        assert reg.fetch("nope", "npm").not_found

    assert calls == ["https://pypi.org/pypi/requests/json", "https://registry.npmjs.org/nope"]


def test_registry_never_raises_on_network_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline")

    with _registry(handler) as reg:
        info = reg.fetch("moment", "npm")
    assert not info.is_deprecated
    assert not info.not_found


def test_registry_handles_bad_json() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    with _registry(handler) as reg:
        assert reg.fetch("x", "npm").latest_version is None


def test_offline_registry() -> None:
    with OfflineRegistry() as reg:
        assert reg.fetch("anything", "go").latest_version is None
