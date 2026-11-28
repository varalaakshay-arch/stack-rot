"""GitHub repo signals: is the source repo archived?

An archived repo is read-only: no commits, issues or PRs. When the
package hasn't been released in a while either, that's a strong sign
nobody maintains it anymore.

Without a token GitHub allows 60 requests an hour, so set GITHUB_TOKEN
(or GH_TOKEN) for real projects. In GitHub Actions the built-in token works.
"""

from __future__ import annotations

import os
import re
import threading
from dataclasses import dataclass

import httpx

from stack_rot.registries.cache import DiskCache

GITHUB_API = "https://api.github.com"

_GITHUB = re.compile(r"github\.com[/:]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.IGNORECASE)
_SHORTHAND = re.compile(r"^(?:github:)?([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")


@dataclass(frozen=True)
class RepoInfo:
    owner: str
    repo: str
    archived: bool = False
    not_found: bool = False

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"


def parse_github_repo(url: str | None) -> tuple[str, str] | None:
    """Pull (owner, repo) out of the many ways registries write a GitHub URL.

    git+https://github.com/a/b.git, git@github.com:a/b.git, github:a/b,
    a/b (npm shorthand), https://github.com/a/b/tree/main/packages/x ...
    """
    if not url:
        return None
    url = url.strip()
    match = _GITHUB.search(url)
    if not match and "://" not in url and "@" not in url:
        match = _SHORTHAND.match(url)
    if not match:
        return None
    owner, repo = match.group(1), match.group(2)
    repo = re.sub(r"\.git$", "", repo)
    if not repo or repo in (".", ".."):
        return None
    return owner, repo


class GitHubChecker:
    def __init__(self, client: httpx.Client | None = None, cache: DiskCache | None = None, token: str | None = None) -> None:
        token = token if token is not None else os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self.has_token = bool(token)
        self._client = client or httpx.Client(timeout=10.0, follow_redirects=True)
        self._headers = headers
        self._cache = cache
        self._memo: dict[tuple[str, str], RepoInfo | None] = {}
        self._lock = threading.Lock()
        self.rate_limited = False
        self.refused = False

    def check(self, repository_url: str | None) -> RepoInfo | None:
        """RepoInfo for a GitHub URL, or None when it isn't GitHub or we couldn't tell."""
        parsed = parse_github_repo(repository_url)
        if parsed is None:
            return None
        key = (parsed[0].lower(), parsed[1].lower())
        with self._lock:
            if key in self._memo:
                return self._memo[key]

        info = self._from_disk(*key)
        if info is None and not (self.rate_limited or self.refused):
            info = self._fetch(*parsed)
            if info is not None and self._cache:
                self._cache.put_raw("github", f"{key[0]}/{key[1]}", {"archived": info.archived, "not_found": info.not_found})

        with self._lock:
            self._memo[key] = info
        return info

    def _from_disk(self, owner: str, repo: str) -> RepoInfo | None:
        if not self._cache:
            return None
        raw = self._cache.get_raw("github", f"{owner}/{repo}")
        if raw is None:
            return None
        return RepoInfo(owner, repo, archived=bool(raw.get("archived")), not_found=bool(raw.get("not_found")))

    def _fetch(self, owner: str, repo: str) -> RepoInfo | None:
        try:
            resp = self._client.get(f"{GITHUB_API}/repos/{owner}/{repo}", headers=self._headers)
        except httpx.HTTPError:
            return None
        if resp.status_code == 404:
            return RepoInfo(owner, repo, not_found=True)
        if resp.status_code in (401, 403, 429):
            # stop asking either way, the rest is "no signal"
            out_of_requests = resp.status_code == 429 or resp.headers.get("X-RateLimit-Remaining") == "0"
            if out_of_requests or "rate limit" in resp.text.lower():
                self.rate_limited = True
            else:
                self.refused = True
            return None
        if resp.status_code != 200:
            return None
        try:
            data = resp.json()
        except ValueError:
            return None
        # follow renames: the API answers for the new name
        full = str(data.get("full_name") or f"{owner}/{repo}")
        new_owner, _, new_repo = full.partition("/")
        return RepoInfo(new_owner, new_repo or repo, archived=bool(data.get("archived")))

    def close(self) -> None:
        self._client.close()
