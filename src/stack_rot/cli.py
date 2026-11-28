"""Command-line entry point for stack-rot.

Usage:
    stack-rot                         # scan every manifest in the current directory
    stack-rot path/to/project         # scan every manifest in that directory
    stack-rot path/to/requirements.txt
    stack-rot --no-network            # rot-db only, no registry calls
    stack-rot --format json           # machine-readable output for CI
    stack-rot --stale-after 3         # also flag packages with no release in 3 years
    stack-rot --deep                  # also scan everything in the lockfile
    stack-rot --check-archived        # also flag packages whose GitHub repo is archived
    stack-rot why moment              # explain the verdict for one package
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
from stack_rot.registries.github import GitHubChecker
from stack_rot.report import render
from stack_rot.report_json import render_json
from stack_rot.report_markdown import render_markdown
from stack_rot.rotdb import RotDB
from stack_rot.scanner import Finding, scan
from stack_rot.why import ECOSYSTEMS, explain, render_why

SUPPORTED = "package.json, requirements*.txt, pyproject.toml, Pipfile, go.mod, Cargo.toml"


def _use_utf8_output() -> None:
    """Windows writes to files and pipes in cp1252, which has no emoji.

    Without this, `stack-rot > report.txt` and CI logs on Windows crash on
    the first emoji. Real terminals are fine either way.
    """
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", None) or "").lower().replace("-", "")
        if encoding != "utf8" and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


class _DefaultToScan(click.Group):
    """Makes "scan" the default command, so `stack-rot path` keeps working."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        _use_utf8_output()
        if not args or (args[0] not in self.commands and args[0] not in ("--help", "-h", "--version")):
            args = ["scan", *args]
        return super().parse_args(ctx, args)


@click.group(cls=_DefaultToScan, context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(package_name="stack-rot", prog_name="stack-rot")
def main() -> None:
    """Find dead, deprecated and abandoned dependencies.

    Running `stack-rot [PATH]` is the same as `stack-rot scan [PATH]`.
    """


@main.command("scan")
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
    type=click.Choice(["text", "json", "markdown"]),
    default="text",
    show_default=True,
    help="Output format. markdown is meant for GitHub job summaries and PR comments.",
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
    "--check-archived",
    is_flag=True,
    default=False,
    help="Also flag packages whose GitHub repo is archived. Set GITHUB_TOKEN for more than 60 lookups an hour.",
)
@click.option(
    "--no-cache",
    is_flag=True,
    default=False,
    help="Don't read or write the on-disk registry cache (kept for 24 hours).",
)
@click.option("--debug", is_flag=True, default=False, help="Show full tracebacks on errors.")
def scan_command(
    path: Path | None,
    no_network: bool,
    output_format: str,
    stale_after: float | None,
    ignore: tuple[str, ...],
    deep: bool,
    check_archived: bool,
    no_cache: bool,
    debug: bool,
) -> None:
    """Scan a project's dependencies for dead, deprecated, or abandoned packages.

    PATH can be a manifest file or a project directory. Supported files:
    package.json, requirements*.txt, pyproject.toml, Pipfile, go.mod, Cargo.toml.
    """
    try:
        code = _run(path, no_network, output_format, stale_after, set(ignore), deep, not no_cache, check_archived)
    except ManifestError as exc:
        click.echo(f"error: {exc}", err=True)
        code = 2
    except Exception as exc:
        if debug:
            raise
        click.echo(f"error: {exc} (run with --debug for details)", err=True)
        code = 2
    sys.exit(code)


@main.command("why")
@click.argument("package")
@click.option(
    "-e",
    "--ecosystem",
    type=click.Choice(ECOSYSTEMS),
    default=None,
    help="Which registry to look in. Default: every one that has the package.",
)
@click.option("--no-network", is_flag=True, default=False, help="Only check the curated rot-db.")
@click.option(
    "--format",
    "output_format",
    type=click.Choice(["text", "json"]),
    default="text",
    show_default=True,
)
def why_command(package: str, ecosystem: str | None, no_network: bool, output_format: str) -> None:
    """Explain the verdict for one PACKAGE: status, reason, evidence, alternatives."""
    registry = OfflineRegistry() if no_network else Registry(cache=DiskCache())
    with registry as reg:
        answers = explain(package, ecosystem, RotDB.load_default(), reg, offline=no_network)

    if output_format == "json":
        import json

        click.echo(json.dumps(answers, indent=2))
    else:
        render_why(package, answers)
    sys.exit(0 if answers else 2)


def _run(
    path: Path | None,
    no_network: bool,
    output_format: str,
    stale_after: float | None,
    ignore: set[str],
    deep: bool = False,
    use_cache: bool = True,
    check_archived: bool = False,
) -> int:
    manifests = _resolve_manifests(path or Path.cwd())
    if not manifests:
        raise ManifestError(
            f"no supported manifest found. Pass a file or run from a project directory ({SUPPORTED})."
        )

    rotdb = RotDB.load_default()
    results: list[tuple[Path, list[Finding]]] = []

    cache = DiskCache() if use_cache and not no_network else None
    if no_network:
        registry = OfflineRegistry()
    else:
        registry = Registry(cache=cache)

    checker = None
    if check_archived and not no_network:
        checker = GitHubChecker(cache=cache)
        if not checker.has_token and output_format == "text":
            click.echo("note: no GITHUB_TOKEN set, GitHub allows 60 repo lookups an hour.", err=True)
    with registry as reg:
        for manifest in manifests:
            deps = parse_manifest(manifest)
            label = manifest
            lockfile = find_lockfile(manifest) if deep else None
            if lockfile is not None:
                deps = merge_lockfile(deps, parse_manifest(lockfile))
                label = Path(f"{manifest} + {lockfile.name}")
            deps = [d for d in deps if d.name not in ignore]
            results.append(
                (label, scan(deps, rotdb, reg, stale_after_years=stale_after, repo_checker=checker))
            )

    if checker is not None:
        if cache is not None:
            cache.save()
        checker.close()
        if checker.rate_limited:
            click.echo(
                "warning: hit GitHub's rate limit, some repos were not checked. Set GITHUB_TOKEN.",
                err=True,
            )
        elif checker.refused:
            click.echo("warning: GitHub API refused the requests (bad token or blocked network). Repos were not checked.", err=True)

    if output_format == "json":
        click.echo(render_json(results))
    elif output_format == "markdown":
        click.echo(render_markdown(results))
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


if __name__ == "__main__":
    main()
