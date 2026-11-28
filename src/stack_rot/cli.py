"""Command-line entry point for stack-rot.

Usage:
    stack-rot                         # scan every manifest in the current directory
    stack-rot path/to/project         # scan every manifest in that directory
    stack-rot path/to/requirements.txt
    stack-rot --no-network            # rot-db only, no registry calls
    stack-rot --format json           # machine-readable output for CI
    stack-rot --stale-after 3         # also flag packages with no release in 3 years
    stack-rot --deep                  # also scan everything in the lockfile
"""

from __future__ import annotations

import sys
from pathlib import Path

import click

from stack_rot.parsers import (
    ManifestError,
    find_lockfile,
    find_manifests,
    is_manifest,
    merge_lockfile,
    parse_manifest,
)
from stack_rot.registries import DiskCache, OfflineRegistry, Registry
from stack_rot.report import render
from stack_rot.report_json import render_json
from stack_rot.rotdb import RotDB
from stack_rot.scanner import Finding, scan

SUPPORTED = "package.json, requirements*.txt, pyproject.toml, Pipfile, go.mod, Cargo.toml"


@click.command()
@click.argument("path", type=click.Path(path_type=Path), required=False)
@click.option(
    "--no-network",
    is_flag=True,
    default=False,
    help="Skip the registries. Use only the curated rot-db.",
)
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
    help="Output format.",
)
@click.option(
    "--stale-after",
    type=click.FloatRange(min=0.5),
    default=None,
    metavar="YEARS",
    help="Flag packages with no release in this many years as stale.",
)
@click.option(
    "--ignore",
    multiple=True,
    metavar="NAME",
    help="Package name to leave out of the scan. Repeat for more.",
)
@click.option(
    "--deep",
    is_flag=True,
    default=False,
    help="Also scan indirect dependencies from the lockfile (package-lock.json, poetry.lock, uv.lock, Pipfile.lock, Cargo.lock).",
)
@click.option(
    "--no-cache",
    is_flag=True,
    default=False,
    help="Don't read or write the on-disk registry cache (kept for 24 hours).",
)
@click.option("--debug", is_flag=True, default=False, help="Show full tracebacks on errors.")
@click.version_option(package_name="stack-rot", prog_name="stack-rot")
def main(
    path: Path | None,
    no_network: bool,
    output_format: str,
    stale_after: float | None,
    ignore: tuple[str, ...],
    deep: bool,
    no_cache: bool,
    debug: bool,
) -> None:
    """Scan a project's dependencies for dead, deprecated, or abandoned packages.

    PATH can be a manifest file or a project directory. Supported files:
    package.json, requirements*.txt, pyproject.toml, Pipfile, go.mod, Cargo.toml.
    """
    try:
        code = _run(path, no_network, output_format, stale_after, set(ignore), deep, not no_cache)
    except ManifestError as exc:
        click.echo(f"error: {exc}", err=True)
        code = 2
    except Exception as exc:
        if debug:
            raise
        click.echo(f"error: {exc} (run with --debug for details)", err=True)
        code = 2
    sys.exit(code)


def _run(
    path: Path | None,
    no_network: bool,
    output_format: str,
    stale_after: float | None,
    ignore: set[str],
    deep: bool = False,
    use_cache: bool = True,
) -> int:
    manifests = _resolve_manifests(path or Path.cwd())
    if not manifests:
        raise ManifestError(
            f"no supported manifest found. Pass a file or run from a project directory ({SUPPORTED})."
        )

    rotdb = RotDB.load_default()
    results: list[tuple[Path, list[Finding]]] = []

    if no_network:
        registry = OfflineRegistry()
    else:
        registry = Registry(cache=DiskCache() if use_cache else None)
    with registry as reg:
        for manifest in manifests:
            deps = parse_manifest(manifest)
            label = manifest
            lockfile = find_lockfile(manifest) if deep else None
            if lockfile is not None:
                deps = merge_lockfile(deps, parse_manifest(lockfile))
                label = Path(f"{manifest} + {lockfile.name}")
            deps = [d for d in deps if d.name not in ignore]
            results.append((label, scan(deps, rotdb, reg, stale_after_years=stale_after)))

    if output_format == "json":
        click.echo(render_json(results))
    else:
        for manifest, findings in results:
            render(manifest, findings, offline=no_network)

    # Non-zero exit if a dependency you declared is dead/deprecated. Lets CI
    # fail the build. Transitive ones are reported but you can't fix them
    # directly, so they don't fail it.
    bad = any(
        f.status in ("dead", "deprecated") and f.dependency.dep_type != "transitive"
        for _, findings in results
        for f in findings
    )
    return 1 if bad else 0


def _resolve_manifests(path: Path) -> list[Path]:
    if path.is_dir():
        return find_manifests(path)
    if not path.exists():
        raise ManifestError(f"No such file: {path}")
    if not is_manifest(path):
        raise ManifestError(f"Don't know how to read {path.name}. Supported: {SUPPORTED}")
    return [path]
