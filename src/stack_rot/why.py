"""`stack-rot why <package>`: everything we know about one package."""

from __future__ import annotations

from rich.console import Console

from stack_rot.parsers import Dependency
from stack_rot.registries.github import parse_github_repo
from stack_rot.rotdb import RotDB
from stack_rot.scanner import scan

ECOSYSTEMS = ["npm", "pypi", "go", "crates"]

_COLORS = {"dead": "red", "deprecated": "yellow", "stale": "yellow", "healthy": "green"}


def explain(name: str, ecosystem: str | None, rotdb: RotDB, registry, offline: bool = False) -> list[dict]:
    """One answer per ecosystem where the package exists (or is curated)."""
    if ecosystem:
        candidates = [ecosystem]
    else:
        curated = [e for e in ECOSYSTEMS if rotdb.lookup(name, e)]
        candidates = curated or (["npm"] if offline else _guess(name))

    answers = []
    for eco in candidates:
        entry = rotdb.lookup(name, eco)
        info = registry.fetch(name, eco)
        exists = info.latest_version is not None and not info.not_found
        if entry is None and not exists and not (offline and ecosystem):
            continue

        [finding] = scan([Dependency(name, "*", eco, "runtime")], rotdb, registry)
        answers.append(
            {
                "name": name,
                "ecosystem": eco,
                "status": finding.status if exists or entry else "unknown",
                "source": finding.source,
                "reason": finding.reason or None,
                "alternatives": list(finding.alternatives),
                "evidence": finding.evidence,
                "verified_by": entry.verified_by if entry else None,
                "verified_date": entry.verified_date if entry else None,
                "latest_version": info.latest_version,
                "last_published": info.last_published.date().isoformat() if info.last_published else None,
                "registry_deprecation": info.deprecation_message,
                "registry_url": info.url,
                "repository": _pretty_repo(info.repository),
            }
        )
    return answers


def _pretty_repo(url: str | None) -> str | None:
    parsed = parse_github_repo(url)
    return f"https://github.com/{parsed[0]}/{parsed[1]}" if parsed else url


def _guess(name: str) -> list[str]:
    # a dot in the first path segment means a Go module path (github.com/x/y)
    if "/" in name and "." in name.split("/", 1)[0]:
        return ["go"]
    return [e for e in ECOSYSTEMS if e != "go"]


def render_why(name: str, answers: list[dict], console: Console | None = None) -> None:
    console = console or Console()
    console.print()
    if not answers:
        console.print(f"[bold]{name}[/bold]: not in the rot-db and not found on any registry.")
        console.print()
        return

    for a in answers:
        color = _COLORS.get(a["status"], "dim")
        console.print(f"[bold]{a['name']}[/bold] [dim]({a['ecosystem']})[/dim]  [bold {color}]{a['status'].upper()}[/bold {color}]")
        if a["reason"]:
            console.print(f"  Why:          {a['reason']}")
        if a["alternatives"]:
            console.print(f"  Migrate to:   [green]{', '.join(a['alternatives'])}[/green]")
        if a["evidence"]:
            console.print(f"  Evidence:     {a['evidence']}")
        if a["verified_by"]:
            console.print(f"  Verified:     by {a['verified_by']} on {a['verified_date']} (curated rot-db)")
        elif a["source"] == "registry":
            console.print("  Verdict from: the registry's own deprecation signal")
        if a["latest_version"]:
            published = f", published {a['last_published']}" if a["last_published"] else ""
            console.print(f"  Latest:       {a['latest_version']}{published}")
        if a["registry_deprecation"] and a["source"] == "rot-db":
            console.print(f"  Registry says: {a['registry_deprecation']}")
        if a["repository"]:
            console.print(f"  Repository:   {a['repository']}")
        if a["registry_url"]:
            console.print(f"  Page:         {a['registry_url']}")
        console.print()
