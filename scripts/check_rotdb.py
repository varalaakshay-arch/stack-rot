"""Re-verify rot-db.json against live sources.

For every entry: does the evidence URL still respond, and does the
package still exist on its registry? Prints anything that needs a human
to look at it again.

    uv run python scripts/check_rotdb.py
"""

from __future__ import annotations

import sys

import httpx

from stack_rot.registries import Registry
from stack_rot.rotdb import RotDB


def main() -> int:
    db = RotDB.load_default()
    problems = 0
    with Registry() as reg, httpx.Client(timeout=15, follow_redirects=True) as http:
        for entry in sorted(db.entries(), key=lambda e: (e.ecosystem, e.name)):
            notes = []

            try:
                status = http.get(entry.evidence).status_code
                if status >= 400:
                    notes.append(f"evidence returned {status}")
            except httpx.HTTPError as exc:
                notes.append(f"evidence unreachable ({type(exc).__name__})")

            # alternatives like "os.UserHomeDir (standard library)" aren't packages
            info = reg.fetch(entry.name, entry.ecosystem)
            if info.not_found:
                notes.append("not found on registry")
            elif info.last_published and info.last_published.date().isoformat() > entry.verified_date:
                notes.append(f"new release {info.latest_version} since verification")

            mark = "!!" if notes else "ok"
            print(f"{mark} {entry.ecosystem:7} {entry.name:40} {'; '.join(notes)}")
            problems += bool(notes)

    print(f"\n{problems} of {len(db)} entries need a look.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
