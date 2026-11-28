"""Render scan findings to the terminal using rich.

Output format:

    📦 stack-rot v0.2.0 — scanning ./package.json

    🪦 ABANDONED (3 packages):
      ❌ moment ^2.29.4
         → Maintenance mode since 2020.
         → Migrate to: dayjs, date-fns
         → Evidence: momentjs.com/docs/...

    ✅ HEALTHY (14 packages)

    ────────────────────
    📊 Project health: 6/10
"""

from __future__ import annotations

from pathlib import Path

from rich.console import Console
from rich.text import Text

from stack_rot import __version__
from stack_rot.scanner import Finding


# Bucket order matters: most severe first.
_BUCKETS = [
    ("dead", "ABANDONED", "🪦", "red"),
    ("deprecated", "DEPRECATED", "⚠️ ", "yellow"),
    ("stale", "STALE", "🕸️ ", "yellow"),
    ("unknown", "UNKNOWN", "❓", "dim"),
]


def render(
    manifest_path: Path,
    findings: list[Finding],
    console: Console | None = None,
    offline: bool = False,
) -> None:
    """Print a human-readable report for the given findings."""
    console = console or Console()

    console.print()
    console.print(
        Text.assemble(
            ("📦 stack-rot ", "bold cyan"),
            (f"v{__version__}", "dim"),
            (" — scanning ", "white"),
            (str(manifest_path), "bold"),
        )
    )
    console.print()

    grouped = _group(findings)
    healthy_count = len(grouped.get("healthy", []))

    rendered_any_problem = False
    for status, label, emoji, color in _BUCKETS:
        items = grouped.get(status, [])
        if not items:
            continue
        rendered_any_problem = True
        _render_bucket(console, label, emoji, color, items)

    if not rendered_any_problem:
        console.print("[green]✅ No abandoned or deprecated dependencies found.[/green]")
        console.print()

    if healthy_count:
        word = "package" if healthy_count == 1 else "packages"
        console.print(f"[green]✅ HEALTHY ({healthy_count} {word})[/green]")
        console.print()

    skipped = len(grouped.get("skipped", []))
    if skipped:
        word = "package" if skipped == 1 else "packages"
        console.print(f"[dim]⏭  SKIPPED ({skipped} local, git or workspace {word})[/dim]")
        console.print()

    _render_footer(console, findings)
    if offline:
        console.print("[dim]   --no-network: only the curated rot-db was checked.[/dim]")
        console.print()


def _group(findings: list[Finding]) -> dict[str, list[Finding]]:
    out: dict[str, list[Finding]] = {}
    for f in findings:
        out.setdefault(f.status, []).append(f)
    return out


def _render_bucket(
    console: Console,
    label: str,
    emoji: str,
    color: str,
    items: list[Finding],
) -> None:
    word = "package" if len(items) == 1 else "packages"
    console.print(f"[bold {color}]{emoji} {label} ({len(items)} {word}):[/bold {color}]")
    for f in items:
        version = f.dependency.locked_version or f.dependency.version_spec
        via = " [dim](transitive)[/dim]" if f.dependency.dep_type == "transitive" else ""
        console.print(
            f"  [bold {color}]❌ {f.dependency.name}[/bold {color}] [dim]{version}[/dim]{via}"
        )
        if f.reason:
            console.print(f"     [white]→ {f.reason}[/white]")
        if f.alternatives:
            alt_list = ", ".join(f.alternatives)
            console.print(f"     [green]→ Migrate to:[/green] {alt_list}")
        if f.evidence:
            console.print(f"     [dim]→ Evidence: {f.evidence}[/dim]")
        console.print()


def health_score(findings: list[Finding]) -> tuple[float | None, int, int]:
    """Return (score out of 10, healthy count, scored count).

    unknown and skipped are monorepo, private or local packages, not rot,
    so they don't count. Score is None when nothing was scored.
    """
    scored = [f for f in findings if f.status not in ("unknown", "skipped")]
    total = len(scored)
    if total == 0:
        return None, 0, 0

    healthy = sum(1 for f in scored if f.status == "healthy")
    score = round(10 * healthy / total, 1)
    # A project with any problems should never display a perfect 10.0.
    if healthy < total and score >= 10.0:
        score = 9.9
    return score, healthy, total


def _render_footer(console: Console, findings: list[Finding]) -> None:
    score, healthy, total = health_score(findings)
    if score is None:
        return

    console.print("─" * 40)
    color = "green" if score >= 8 else "yellow" if score >= 5 else "red"
    score_str = f"{score:.1f}" if score < 10 else "10"
    console.print(f"[bold]📊 Project health:[/bold] [{color}]{score_str}/10[/{color}]")
    summary = f"{healthy}/{total} dependencies are healthy"
    unknown = sum(1 for f in findings if f.status == "unknown")
    if unknown:
        summary += f" ({unknown} unknown packages excluded)"
    console.print(f"[dim]   {summary}.[/dim]")
    console.print()
