"""Tests for the archived-repo check. GitHub is mocked."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from stack_rot.parsers import Dependency
from stack_rot.registries import DiskCache, RegistryInfo
from stack_rot.registries.github import GitHubChecker, RepoInfo, parse_github_repo
from stack_rot.rotdb import RotDB
from stack_rot.scanner import scan

NOW = datetime(2026, 11, 28, tzinfo=timezone.utc)
EMPTY_DB = RotDB.from_json('{"packages": {}}')


@pytest.mark.parametrize(
    "url,expected",
    [
        ("git+https://github.com/request/request.git", ("request", "request")),
        ("github:moment/moment", ("moment", "moment")),
        ("moment/moment", ("moment", "moment")),
        ("git@github.com:a/b.git", ("a", "b")),
        ("git+ssh://git@github.com/a/b.git", ("a", "b")),
        ("https://github.com/babel/babel/tree/main/packages/x", ("babel", "babel")),
        ("https://github.com/a/b.js", ("a", "b.js")),
        ("https://gitlab.com/a/b", None),
        ("https://example.com", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_github_repo(url, expected) -> None:
    assert parse_github_repo(url) == expected


def _checker(handler, cache: DiskCache | None = None) -> GitHubChecker:
    return GitHubChecker(client=httpx.Client(transport=httpx.MockTransport(handler)), cache=cache, token="t")


def test_archived_repo() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("Authorization")
        return httpx.Response(200, json={"full_name": "request/request", "archived": True})

    info = _checker(handler).check("git+https://github.com/request/request.git")
    assert info == RepoInfo("request", "request", archived=True)
    assert seen["auth"] == "Bearer t"


def test_renamed_repo_uses_new_name() -> None:
    handler = lambda r: httpx.Response(200, json={"full_name": "new-org/thing", "archived": False})
    info = _checker(handler).check("https://github.com/old-org/thing")
    assert (info.owner, info.repo) == ("new-org", "thing")


def test_rate_limit_stops_further_calls() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(403, json={"message": "API rate limit exceeded"})

    checker = _checker(handler)
    assert checker.check("a/b") is None
    assert checker.check("c/d") is None
    assert checker.rate_limited
    assert calls == ["/repos/a/b"]


def test_non_github_is_skipped() -> None:
    def handler(request):
        raise AssertionError("should not be called")

    assert _checker(handler).check("https://gitlab.com/a/b") is None


def test_results_are_cached_on_disk(tmp_path: Path) -> None:
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(200, json={"full_name": "a/b", "archived": True})

    path = tmp_path / "registry.json"
    cache = DiskCache(path)
    _checker(handler, cache).check("a/b")
    cache.save()
    assert _checker(handler, DiskCache(path)).check("a/b").archived
    assert len(calls) == 1


class _Reg:
    def __init__(self, info: RegistryInfo) -> None:
        self.info = info

    def fetch(self, name, ecosystem="npm"):
        return self.info


class _Checker:
    def __init__(self, archived: bool) -> None:
        self.archived = archived

    def check(self, url):
        owner, repo = parse_github_repo(url)
        return RepoInfo(owner, repo, archived=self.archived)


def _scan(last_published, archived=True, checker=True):
    info = RegistryInfo(name="old", latest_version="1.0.0", last_published=last_published, repository="github:old/old")
    dep = Dependency("old", "*", "npm", "runtime")
    return scan([dep], EMPTY_DB, _Reg(info), now=NOW, repo_checker=_Checker(archived) if checker else None)[0]


def test_archived_and_quiet_is_dead() -> None:
    finding = _scan(datetime(2020, 1, 1, tzinfo=timezone.utc))
    assert finding.status == "dead"
    assert finding.source == "github"
    assert finding.evidence == "https://github.com/old/old"
    assert "2020-01-01" in finding.reason


def test_archived_but_recently_released_is_not_flagged() -> None:
    assert _scan(datetime(2026, 10, 1, tzinfo=timezone.utc)).status == "healthy"


def test_not_archived_is_healthy() -> None:
    assert _scan(datetime(2020, 1, 1, tzinfo=timezone.utc), archived=False).status == "healthy"


def test_off_by_default() -> None:
    assert _scan(datetime(2020, 1, 1, tzinfo=timezone.utc), checker=False).status == "healthy"


def test_refused_is_not_reported_as_rate_limit() -> None:
    checker = _checker(lambda r: httpx.Response(403, text="Forbidden"))
    assert checker.check("a/b") is None
    assert checker.refused
    assert not checker.rate_limited
