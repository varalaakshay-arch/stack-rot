# stack-rot Architecture

A walkthrough of every file in the project, what it does, and why it's built that way. Updated for v0.2 (npm, Python, Go, Rust, lockfiles, archived-repo check, `why`, GitHub Action, cache).

## Project layout

```
stack-rot/
├── pyproject.toml              Package manifest (metadata, dependencies, entry point)
├── README.md                   Public-facing description
├── CONTRIBUTING.md             Rules for rot-db entries and PRs
├── CHANGELOG.md                Version history
├── uv.lock                     Exact dependency versions (lockfile)
├── action.yml                  The GitHub Action other projects use
├── .github/workflows/ci.yml    Runs the tests on every push and PR, and tests the Action
├── docs/ARCHITECTURE.md        This file
├── scripts/check_rotdb.py      Re-verifies rot-db entries against live sources
├── scripts/action_scan.sh      What the Action runs
├── src/stack_rot/
│   ├── __init__.py             Exposes __version__
│   ├── cli.py                  The stack-rot command (scan, why)
│   ├── why.py                  stack-rot why <package>
│   ├── scanner.py              Decision logic: rot-db > registry > stale > healthy
│   ├── report.py               Terminal output (rich) + health score
│   ├── report_json.py          --format json output
│   ├── report_markdown.py      --format markdown output
│   ├── rotdb.py                Loads and queries rot-db.json
│   ├── rot-db.json             The curated database (46 entries, 4 ecosystems)
│   ├── parsers/
│   │   ├── __init__.py         Picks a parser by file name, finds manifests in a folder
│   │   ├── base.py             Dependency dataclass, ManifestError
│   │   ├── _toml.py            tomllib on 3.11+, tomli on 3.10
│   │   ├── npm.py              package.json, package-lock.json
│   │   ├── python.py           requirements*.txt, pyproject.toml, Pipfile + their lockfiles
│   │   ├── go.py               go.mod
│   │   └── rust.py             Cargo.toml, Cargo.lock
│   └── registries/
│       ├── __init__.py         Registry (router + cache), OfflineRegistry
│       ├── base.py             RegistryInfo dataclass, date parsing
│       ├── npm.py              registry.npmjs.org
│       ├── pypi.py             pypi.org JSON API
│       ├── golang.py           proxy.golang.org
│       ├── crates.py           crates.io API (rate limited)
│       ├── github.py           archived-repo check (api.github.com)
│       └── cache.py            24-hour on-disk cache
└── tests/                      136 tests, one file per module
```

## How a scan flows

```
manifest file ──► parser ──► [Dependency, ...] ──► scanner ──► [Finding, ...] ──► report
                                                     │   ▲
                                         rot-db.json ┘   └── registry (npm / PyPI / Go proxy / crates.io)
```

1. `cli.py` decides which files to scan. A file path scans that file. A directory scans every supported manifest in it.
2. `parsers/` turns each file into a list of `Dependency(name, version_spec, ecosystem, dep_type, is_local)`.
3. `scanner.py` checks each dependency (8 at a time, in threads) and returns a `Finding` with a status.
4. `report.py` or `report_json.py` prints the result. Exit code 1 if anything is dead or deprecated.

---

## Lockfiles and `--deep`

A manifest (`package.json`) lists what you chose. A lockfile (`package-lock.json`) lists everything that got installed, with exact versions. Example: 4 packages in `package.json` became 181 in the lockfile.

- Each lockfile parser lives next to its manifest parser: `npm.py` reads `package-lock.json` (formats v1, v2, v3), `python.py` reads `poetry.lock`, `uv.lock` and `Pipfile.lock`, `rust.py` reads `Cargo.lock`.
- `find_lockfile(manifest)` picks the lockfile that sits next to a manifest.
- `merge_lockfile(direct, locked)` keeps the manifest's own entries (so you still see `^4.18.2`), copies the exact locked version onto them, and adds everything else as `dep_type="transitive"`.
- Go has no lockfile step. Since Go 1.17, `go.mod` already lists every module the build needs (marked `// indirect`). `go.sum` is just checksums.
- With an exact version we can catch something the latest-version check can't: npm deprecates single versions (`uuid@3.4.0`, `glob@8.1.0`), and PyPI and crates.io yank single releases. Registries return these in `RegistryInfo.bad_versions`.
- Transitive problems don't change the exit code. You can't edit them directly; you upgrade the direct dependency that pulls them in.

---

## parsers/ — input layer

**Job:** read a manifest, return a flat list of `Dependency` objects. Nothing else. No network.

**Why one module per ecosystem:** every format is different and has its own edge cases. Keeping them apart means a bug in the Cargo parser can't break npm, and each has its own test file.

### `npm.py`
- Reads `dependencies` and `devDependencies`.
- `workspace:*`, `file:`, `link:`, git URLs, tarball URLs and GitHub shorthand (`user/repo`) are marked `is_local=True`. These aren't on the npm registry, so asking npm about them gives false "unknown" results. In v0.1 Ghost's `@tryghost/*` workspace packages showed as unknown because of this.
- npm aliases (`"foo": "npm:bar@^1"`) are resolved to the real package name `bar`.

### `python.py`
- **requirements.txt**: handles comments, line continuations (`\`), `-r` includes (with loop protection), `-e` editables, `--hash`, environment markers (`; python_version < "3.8"`), extras (`requests[socks]`), and `name @ url` direct references. File names with dev/test/lint/doc are tagged `dev`.
- **pyproject.toml**: PEP 621 `[project]` dependencies and optional-dependencies, PEP 735 `[dependency-groups]`, uv's old `dev-dependencies`, and Poetry's `[tool.poetry]` tables. A package that lists itself with extras (`mypkg[test]`) is dropped.
- **Pipfile**: `[packages]` and `[dev-packages]`. Same shape as Poetry tables, so they share `_poetry_table()`.
- `normalize_name()` is PEP 503: `Flask_Script`, `flask.script` and `flask-script` are the same package on PyPI.

No `packaging` library dependency. One regex covers the PEP 508 name/extras/spec split we need. We only need the name to look it up; we don't resolve versions.

### `go.py`
- Reads `require` lines in both forms (`require x v1` and `require ( ... )` blocks).
- `// indirect` deps are kept but tagged `indirect`.
- `replace x => ./local/path` marks `x` as local. Kubernetes has 33 of these (its `staging/` modules).

### `rust.py`
- `[dependencies]`, `[dev-dependencies]`, `[build-dependencies]`, platform tables like `[target.'cfg(unix)'.dependencies]`, and `[workspace.dependencies]`.
- Renamed crates (`yaml = { package = "serde_yaml" }`) are looked up by the real name.
- `path` and `git` deps are local. `workspace = true` deps are real crates, version comes from the workspace.

### `_toml.py`
`tomllib` is in the standard library from Python 3.11. We support 3.10, so on 3.10 we use `tomli` (same API, it's the project tomllib came from). That's the only new runtime dependency in v0.2, and only on 3.10.

---

## registries/ — network layer

**Job:** given a package name and ecosystem, return a `RegistryInfo`: latest version, last publish date, deprecated or not (and why), public URL.

**`Registry` class (`__init__.py`)** is the only thing the scanner talks to:
- routes `fetch(name, ecosystem)` to the right module,
- caches results per `(ecosystem, name)` for one scan,
- catches every network or JSON error and returns an empty `RegistryInfo`. A scanner that crashes because one request timed out is useless in CI.

`OfflineRegistry` has the same `fetch()` method but never touches the network. Used by `--no-network`. Same interface = the scanner doesn't care which one it gets (duck typing).

### What each registry can tell us

| Ecosystem | Source | "Deprecated" signal we read |
|---|---|---|
| npm | `registry.npmjs.org/<name>` | `versions[latest].deprecated` message |
| PyPI | `pypi.org/pypi/<name>/json` | `Development Status :: 7 - Inactive` classifier, latest release fully yanked, or a summary that starts with "Deprecated"/"Removed" |
| Go | `proxy.golang.org/<module>/@latest` + `.mod` | `// Deprecated:` comment on the `module` line of the latest go.mod (official Go mechanism since 1.17) |
| crates.io | `crates.io/api/v1/crates/<name>` | every version yanked, or latest version tagged `+deprecated` |

Notes:
- **Go module paths are case-encoded** on the proxy. `github.com/BurntSushi/toml` becomes `github.com/!burnt!sushi/toml`. See `escape_path()`.
- **crates.io asks crawlers to stay at 1 request per second.** `crates.py` has a small lock-based rate limiter. A 120-crate workspace takes about 2 minutes. Slow but polite; getting the tool IP-blocked would be worse.
- **The PyPI summary check is deliberately narrow.** It only matches when the summary *starts* with deprecated/removed/obsolete, or contains "(deprecated". "A tool to find deprecated API usage" is not flagged. Tested on FastAPI, Flask, Django, Poetry, Pipenv and Home Assistant manifests: zero false positives.

---

## scanner.py — the decision logic

For each dependency, in this order:

1. **Local / git / workspace dep?** → `skipped`. Never sent to a registry.
2. **Curated rot-db entry?** → use it. Human-verified evidence beats automated flags.
3. **Registry says not found?** → `unknown` (private or internal package).
4. **The exact locked version is deprecated or yanked?** → `deprecated` (only with a lockfile).
5. **Registry says the package is deprecated?** → `deprecated`, with the registry's own message and URL.
6. **`--check-archived` and the GitHub repo is archived and no release in a year?** → `dead`.
7. **`--stale-after N` and no release in N years?** → `stale`.
8. Otherwise → `healthy`.

**Why stale is opt-in:** I tested `--stale-after 3` on Express and got 11 "stale" packages out of 44. Most of them are small, finished libraries that just don't need releases. That's exactly the gulp/grunt mistake from day 1 at scale. So stale is a hint you ask for, not a default verdict, and it doesn't fail the build.

**Concurrency:** `scan()` uses a `ThreadPoolExecutor` with 8 workers. Network calls are I/O-bound, so threads help even with the GIL. Ghost (212 deps): about 25s one at a time, about 2.5s with 8 threads. `pool.map` keeps results in input order.

---

## registries/github.py — archived repos

- Every registry module now also returns `repository`, the source repo URL from the package metadata.
- Those URLs are messy: `git+https://github.com/a/b.git`, `git@github.com:a/b.git`, `github:a/b`, plain `a/b`, or a deep link into a monorepo. `parse_github_repo()` turns all of them into `(owner, repo)`. Tested on 191 real packages from Ghost, FastAPI, Hugo and ripgrep: all parsed.
- `GitHubChecker` calls `GET /repos/{owner}/{repo}` and reads `archived`. It follows renames, caches answers on disk, and stops asking for the rest of the scan once GitHub says no (rate limit or refused), so one bad response doesn't turn into 500.
- **Why "archived + no release in a year" and not just "archived":** some projects archive an old repo after moving the code into a monorepo or a new org, and keep publishing. A fresh release from an archived repo usually means that, not death.
- Without a token GitHub allows 60 requests an hour. `GITHUB_TOKEN` or `GH_TOKEN` raises that to 5,000. In GitHub Actions the job's own token is used.

---

## registries/cache.py — on-disk cache

- One JSON file: `~/.cache/stack-rot/registry.json` on Linux, `~/Library/Caches/stack-rot` on macOS, `%LOCALAPPDATA%\stack-rot\Cache` on Windows. `STACK_ROT_CACHE_DIR` overrides it.
- Entries expire after 24 hours. Ghost: about 4s cold, 0.25s warm.
- Failed lookups (network error, empty answer) are not cached, so a blip doesn't stick for a day.
- Written to a temp file and renamed, so a crash mid-write can't leave a half-written cache. A corrupt or unreadable cache is ignored, never fatal.
- `Registry` checks memory first, then disk, then the network. `--no-cache` skips the disk.

---

## why.py — `stack-rot why <package>`

- Uses the same `scan()` as a normal run, on a single fake dependency, so `why` can never disagree with `scan`.
- Without `-e`, it asks every ecosystem that could have the package. `requests` exists on npm, PyPI and crates.io, and each gets its own answer. A name like `github.com/x/y` is a Go module path, so only Go is asked.
- The CLI is a click group with a custom `parse_args`: if the first word isn't a known command, `scan` is put in front. That keeps `stack-rot path/` working exactly as in v0.1.

---

## action.yml — the GitHub Action

- A composite action: set up Python, `pip install` stack-rot from the action's own folder (so it doesn't depend on what's on PyPI), restore a per-day cache, run `scripts/action_scan.sh`.
- The script runs the scan three times (text for the log, JSON for the `report` output, markdown for the job summary). The 2nd and 3rd runs come straight from the cache.
- **Inputs are passed through environment variables, not pasted into the script.** Pasting `${{ inputs.path }}` into a `run:` block lets a crafted input run shell commands (script injection). Env vars are treated as plain strings.
- CI runs the action against a clean fixture and a rotten one, and checks the `exit-code` output.

---

## rotdb.py and rot-db.json

Schema 0.2 groups entries by ecosystem:

```json
{
  "schema_version": "0.2",
  "packages": {
    "npm":    { "moment": { "status": "...", "reason": "...", "alternatives": [...], "evidence": "https://...", "verified_by": "...", "verified_date": "YYYY-MM-DD" } },
    "pypi":   { "nose": { ... } },
    "go":     { "github.com/golang/mock": { ... } },
    "crates": { "failure": { ... } }
  }
}
```

The loader still accepts the v0.1 flat format (each entry carries an `ecosystem` field), so old forks and tests keep working.

Lookups are normalized per ecosystem: PyPI names by PEP 503, crates.io treats `-` and `_` as the same. npm and Go are exact.

**Current contents (46):** 13 npm, 13 PyPI, 8 Go, 12 Rust. Every entry was checked on 2026-11-28 against a primary source: the maintainer's README notice, an archived GitHub repo, a registry deprecation flag, or a RustSec "unmaintained" advisory. Rust entries mostly come from RustSec because it's an existing, reviewed list of unmaintained crates.

`test_every_bundled_entry_follows_the_schema` enforces the CONTRIBUTING rules on every entry, so a bad PR fails CI.

---

## report.py, report_json.py and report_markdown.py

- `report.py` prints buckets (abandoned → deprecated → stale → unknown), then a healthy count, a skipped count, and the score.
- `health_score()` lives here and is shared with JSON output. Unknown and skipped don't count. Any problem caps the score at 9.9.
- `report_markdown.py` prints a table of problems per manifest, for GitHub job summaries and PR comments. Package names link to the evidence.
- `report_json.py` prints one object with a `manifests` list; each has `path`, `health_score`, and every finding with status, reason, alternatives, evidence, latest version and last publish date. Meant for CI scripts and `jq`.

---

## cli.py

```
stack-rot [scan] [PATH] [--deep] [--check-archived] [--stale-after YEARS] [--format text|json|markdown]
                        [--ignore NAME]... [--no-network] [--no-cache] [--debug]
stack-rot why PACKAGE [-e npm|pypi|go|crates] [--no-network] [--format text|json]
```

- `PATH` is a file or directory, default is the current directory.
- Renamed files still work by extension (`ghost.json`, `hugo-go.mod`, `bat-cargo.toml`), which is how the `tests/fixtures/real/` files are scanned.
- `--ignore` drops a package from the scan (for when you've accepted the risk).
- `--debug` shows the full traceback instead of a one-line error.

Exit codes: `0` clean, `1` a direct dependency is dead or deprecated, `2` error. For `why`: `0` found, `2` not found anywhere.

---

## scripts/check_rotdb.py

Re-checks every rot-db entry: does the evidence URL still respond, and does the package still exist on its registry? Run it every few months. If a "dead" package suddenly has a new release, the entry needs a second look (the gulp/grunt lesson).

---

## Tests

| File | Covers |
|---|---|
| `test_parsers.py` | package.json, local specs, npm aliases |
| `test_parsers_python.py` | requirements.txt, pyproject (PEP 621, PEP 735, Poetry), Pipfile |
| `test_parsers_go.py` | require forms, indirect, local replace |
| `test_parsers_rust.py` | all sections, renames, path/git, workspace |
| `test_registries.py` | payload parsing per registry, routing, caching, network failures (uses `httpx.MockTransport`, no real network) |
| `test_scanner.py` | precedence, normalization, stale, skipped, ordering |
| `test_rotdb.py` | loading, both schemas, normalization, schema rules on every entry |
| `test_cli.py` | exit codes, directory scans, JSON and markdown output, `--ignore` |
| `test_lockfiles.py` | every lockfile format, merging, version-specific deprecation, `--deep` exit codes |
| `test_cache.py` | round trip, expiry, failed lookups not cached, corrupt file, reuse across runs |
| `test_why.py` | curated, multi-ecosystem, Go paths, not found, scan still the default |
| `test_github.py` | repo URL parsing, archived, renames, rate limit vs refused, scanner rules |

`tests/fixtures/real/` holds manifests downloaded from real projects (Ghost, Strapi, Express, FastAPI, Flask, Django, Poetry, Pipenv, Home Assistant, Kubernetes, Hugo, Prometheus, ripgrep, bat, cargo) for smoke testing with live registries.

---

## Dependencies

- **click** — CLI framework.
- **httpx** — HTTP client. `MockTransport` makes registry tests easy without a network.
- **rich** — terminal colors, falls back to plain text in CI logs.
- **tomli** — only on Python 3.10, for reading TOML.
