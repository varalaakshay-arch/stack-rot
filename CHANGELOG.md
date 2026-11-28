# Changelog

All notable changes to stack-rot are documented here. The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] — Unreleased

### Added

- Python support: `requirements*.txt` (with `-r` includes, editables, hashes, markers), `pyproject.toml` (PEP 621, PEP 735 dependency groups, Poetry) and `Pipfile`.
- Go support: `go.mod`, including indirect requirements and local `replace` directives.
- Rust support: `Cargo.toml`, including dev/build/target tables, renamed crates and workspaces.
- Registry clients for PyPI, the Go module proxy and crates.io. Each reads that registry's own deprecation signal.
- 38 new curated entries (5 npm, 13 PyPI, 8 Go, 12 Rust). All verified against primary sources on 2026-11-28.
- Directory scanning: `stack-rot path/to/project` scans every supported manifest it finds.
- `--format json` for CI and scripts.
- `--stale-after YEARS` to flag packages with no recent release. Off by default.
- `--ignore NAME` and `--debug` options.
- Lockfile scanning with `--deep`: `package-lock.json`, `npm-shrinkwrap.json`, `poetry.lock`, `uv.lock`, `Pipfile.lock`, `Cargo.lock`. Transitive findings are reported but don't fail the build.
- Version-specific signals: a locked version that was deprecated (npm) or yanked (PyPI, crates.io) is flagged even when the latest version is fine.
- `stack-rot why <package>` explains one package across every ecosystem that has it.
- `--check-archived` flags packages whose GitHub repo is archived and that haven't released in a year. Uses `GITHUB_TOKEN` when set.
- On-disk registry cache (24 hours). `--no-cache` and `STACK_ROT_CACHE_DIR`.
- `--format markdown` for GitHub job summaries.
- GitHub Action (`action.yml`).
- `scripts/check_rotdb.py` to re-verify curated entries against live sources.
- GitHub Actions CI on Linux and Windows, Python 3.10 to 3.13.
- Tests grew from 14 to 136.

### Changed

- Local, git and workspace dependencies are now `skipped` instead of `unknown`. Ghost's `workspace:*` packages no longer show up as problems.
- `scan` is now a subcommand, and still the default: `stack-rot [PATH]` works as before.
- Registry lookups run in parallel (8 at a time). Ghost (212 deps) went from about 25 seconds to about 2.5.
- `rot-db.json` schema 0.2 groups entries by ecosystem. The 0.1 flat format still loads.
- `parsers.py` and `registry.py` became the `parsers/` and `registries/` packages, one module per ecosystem.
- `moment` entry reworded: it shipped a security release (2.31.0) in September 2026 but is still in maintenance mode.
- CONTRIBUTING: alternatives rule no longer requires a release in the last 12 months.

## [0.1.0] — 2026-05-19

First release.

### Added

- CLI command `stack-rot` that scans a `package.json` and reports dependency health.
- npm registry client that detects packages marked deprecated.
- Curated rot database (`rot-db.json`) with 8 verified entries: `moment`, `request`, `node-sass`, `tslint`, `bower`, `coffee-script`, `phantomjs`, `phantomjs-prebuilt`.
- Terminal report with severity buckets, recommended alternatives, evidence URLs, and a 0–10 project health score.
- `--no-network` flag for offline scans against the curated database only.
- Exit codes for CI integration: `0` clean, `1` problems found, `2` error.
- 14 pytest tests covering parsing and rot-db loading.

### Notes

- Python 3.10 or newer is required.
- The curated database starts intentionally small. Entries grow by community contribution (see `CONTRIBUTING.md`).