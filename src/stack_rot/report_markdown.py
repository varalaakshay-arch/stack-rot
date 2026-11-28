"""Markdown output (--format markdown) for GitHub job summaries and PR comments."""

from __future__ import annotations

from pathlib import Path

from stack_rot.report import health_score
from stack_rot.scanner import Finding

_ORDER = ["dead", "deprecated", "stale", "unknown"]
_LABEL = {"dead": "🪦 abandoned", "deprecated": "⚠️ deprecated", "stale": "🕸️ stale", "unknown": "❓ unknown"}


def render_markdown(results: list[tuple[Path, list[Finding]]]) -> str:
    lines = ["## stack-rot report", ""]
    for path, findings in results:
        score, healthy, total = health_score(findings)
        score_text = f"**{score:.1f}/10**" if score is not None else "n/a"
        lines.append(f"### `{path}` — {score_text} ({healthy}/{total} healthy)")
        lines.append("")

        problems = sorted(
            (f for f in findings if f.status in _ORDER),
            key=lambda f: (_ORDER.index(f.status), f.dependency.dep_type == "transitive", f.dependency.name),
        )
        if not problems:
            lines += ["No abandoned or deprecated dependencies found. ✅", ""]
            continue

        lines.append("| Package | Version | Status | Why | Migrate to |")
        lines.append("|---|---|---|---|---|")
        for f in problems:
            name = f"[{f.dependency.name}]({f.evidence})" if f.evidence else f.dependency.name
            if f.dependency.dep_type == "transitive":
                name += " _(transitive)_"
            version = f.dependency.locked_version or f.dependency.version_spec
            lines.append(
                f"| {name} | `{version}` | {_LABEL[f.status]} | {_cell(f.reason)} | {_cell(', '.join(f.alternatives))} |"
            )
        lines.append("")
    return "\n".join(lines)


def _cell(text: str) -> str:
    text = " ".join((text or "").split()).replace("|", "\\|")
    return text[:200] + "…" if len(text) > 200 else text
