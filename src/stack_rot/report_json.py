"""Machine-readable output for CI and scripts (--format json)."""

from __future__ import annotations

import json
from pathlib import Path

from stack_rot import __version__
from stack_rot.report import health_score
from stack_rot.scanner import Finding


def to_dict(results: list[tuple[Path, list[Finding]]]) -> dict:
    manifests = []
    for path, findings in results:
        score, healthy, total = health_score(findings)
        manifests.append(
            {
                "path": str(path),
                "health_score": score,
                "healthy": healthy,
                "scored": total,
                "findings": [_finding(f) for f in findings],
            }
        )
    return {"tool": "stack-rot", "version": __version__, "manifests": manifests}


def render_json(results: list[tuple[Path, list[Finding]]]) -> str:
    return json.dumps(to_dict(results), indent=2)


def _finding(f: Finding) -> dict:
    return {
        "name": f.dependency.name,
        "ecosystem": f.dependency.ecosystem,
        "version_spec": f.dependency.version_spec,
        "dep_type": f.dependency.dep_type,
        "locked_version": f.dependency.locked_version,
        "status": f.status,
        "reason": f.reason or None,
        "alternatives": list(f.alternatives),
        "evidence": f.evidence,
        "source": f.source,
        "latest_version": f.latest_version,
        "last_published": f.last_published.isoformat() if f.last_published else None,
    }
