"""Scan dependencies against the rot DB and registry signals.

For each dependency, produce a Finding describing its health. Order of
precedence:

  1. Local, path, git and workspace deps are skipped (no registry to ask)
  2. Curated entry in rot-db.json wins (human-verified evidence)
  3. Otherwise, the registry's own deprecation signal wins
  4. Optionally (--check-archived): the source repo on GitHub is archived
     and there's been no release for a year
  5. Optionally (--stale-after): nothing was released in N years
  6. Otherwise, the package looks healthy
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from stack_rot.parsers import Dependency
from stack_rot.registries import RegistryInfo
from stack_rot.rotdb import RotDB, RotEntry

MAX_WORKERS = 8

# an archived repo with a fresh release usually means the code moved
# somewhere else (a monorepo, a new org), not that it's dead
ARCHIVED_QUIET_DAYS = 365


class _Registry(Protocol):
    def fetch(self, name: str, ecosystem: str = ...) -> RegistryInfo: ...


class _RepoChecker(Protocol):
    def check(self, repository_url: str | None): ...


@dataclass(frozen=True)
class Finding:
    """The result of evaluating a single dependency."""

    dependency: Dependency
    status: str
    reason: str
    alternatives: tuple[str, ...]
    evidence: str | None
    source: str
    latest_version: str | None = None
    last_published: datetime | None = None


def scan(
    dependencies: list[Dependency],
    rotdb: RotDB,
    registry: _Registry,
    stale_after_years: float | None = None,
    now: datetime | None = None,
    repo_checker: _RepoChecker | None = None,
) -> list[Finding]:
    """Evaluate each dependency. Returns one Finding per dependency, same order."""
    now = now or datetime.now(timezone.utc)

    def evaluate(dep: Dependency) -> Finding:
        return _evaluate(dep, rotdb, registry, stale_after_years, now, repo_checker)

    if len(dependencies) <= 1:
        return [evaluate(d) for d in dependencies]
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        return list(pool.map(evaluate, dependencies))


def _evaluate(
    dep: Dependency,
    rotdb: RotDB,
    registry: _Registry,
    stale_after_years: float | None,
    now: datetime,
    repo_checker: _RepoChecker | None = None,
) -> Finding:
    if dep.is_local:
        return Finding(dep, "skipped", "Local, git or workspace dependency.", (), None, "none")

    entry = rotdb.lookup(dep.name, dep.ecosystem)
    if entry is not None:
        return _from_rotdb(dep, entry)

    info = registry.fetch(dep.name, dep.ecosystem)
    if info.not_found:
        return Finding(dep, "unknown", "Package not found on registry.", (), None, "registry")

    locked = dep.locked_version
    if locked and locked in info.bad_versions and not info.is_deprecated:
        upgrade = f" Latest is {info.latest_version}." if info.latest_version else ""
        return Finding(
            dependency=dep,
            status="deprecated",
            reason=f"Installed version {locked} is {_as_sentence(info.bad_versions[locked])}{upgrade}",
            alternatives=(),
            evidence=info.url,
            source="registry",
            latest_version=info.latest_version,
            last_published=info.last_published,
        )

    if info.is_deprecated:
        return Finding(
            dependency=dep,
            status="deprecated",
            reason=info.deprecation_message or "Package marked deprecated on registry.",
            alternatives=(),
            evidence=info.url,
            source="registry",
            latest_version=info.latest_version,
            last_published=info.last_published,
        )

    if repo_checker is not None and info.repository:
        repo = repo_checker.check(info.repository)
        quiet = info.last_published is None or (now - info.last_published).days >= ARCHIVED_QUIET_DAYS
        if repo is not None and repo.archived and quiet:
            last = f" Last release {info.last_published:%Y-%m-%d}." if info.last_published else ""
            return Finding(
                dependency=dep,
                status="dead",
                reason=f"Source repo github.com/{repo.owner}/{repo.repo} is archived (read-only).{last}",
                alternatives=(),
                evidence=repo.url,
                source="github",
                latest_version=info.latest_version,
                last_published=info.last_published,
            )

    if stale_after_years is not None and info.last_published is not None:
        age_years = (now - info.last_published).days / 365.25
        if age_years >= stale_after_years:
            return Finding(
                dependency=dep,
                status="stale",
                reason=(
                    f"No release since {info.last_published:%Y-%m-%d} "
                    f"({age_years:.1f} years). Check if it is still maintained."
                ),
                alternatives=(),
                evidence=info.url,
                source="registry",
                latest_version=info.latest_version,
                last_published=info.last_published,
            )

    return Finding(
        dependency=dep,
        status="healthy",
        reason="",
        alternatives=(),
        evidence=None,
        source="none",
        latest_version=info.latest_version,
        last_published=info.last_published,
    )


def _as_sentence(text: str) -> str:
    text = text.strip()
    if text.lower().startswith(("yanked", "deprecated")):
        return text if text.endswith(".") else text + "."
    return "deprecated: " + (text if text.endswith(".") else text + ".")


def _from_rotdb(dep: Dependency, entry: RotEntry) -> Finding:
    return Finding(
        dependency=dep,
        status=entry.status,
        reason=entry.reason,
        alternatives=entry.alternatives,
        evidence=entry.evidence,
        source="rot-db",
    )
