# stack-rot

A dependency health scanner that finds dead, deprecated, and abandoned packages in your project — and tells you what to migrate to.

```
📦 stack-rot v0.2.0 — scanning go.mod

🪦 ABANDONED (2 packages):
  ❌ gopkg.in/yaml.v3 v3.0.1
     → The go-yaml project was marked unmaintained and archived in April 2025. The YAML organization maintains a fork.
     → Migrate to: go.yaml.in/yaml/v3
     → Evidence: https://github.com/go-yaml/yaml/tree/v3#this-project-is-unmaintained

  ❌ github.com/mitchellh/go-homedir v1.1.0
     → Archived by its author in 2024. The standard library has had os.UserHomeDir since Go 1.12.
     → Migrate to: os.UserHomeDir (standard library)
     → Evidence: https://github.com/mitchellh/go-homedir

⚠️  DEPRECATED (1 package):
  ❌ github.com/aws/aws-sdk-go v1.55.8
     → aws-sdk-go is deprecated. Use aws-sdk-go-v2.
     → Evidence: https://pkg.go.dev/github.com/aws/aws-sdk-go

✅ HEALTHY (250 packages)

────────────────────────────────────────
📊 Project health: 9.9/10
   250/253 dependencies are healthy.
```

The example above is a real scan of [prometheus/prometheus](https://github.com/prometheus/prometheus)'s `go.mod`. The same command works on `package.json`, `requirements.txt`, `pyproject.toml`, `Pipfile` and `Cargo.toml`.

## What it does

`stack-rot` reads your project's dependency files and reports which dependencies are:

- **Abandoned** — community has moved away, even if the registry doesn't say so (e.g. moment, nose, structopt)
- **Deprecated** — officially marked deprecated by the registry or the maintainers (e.g. request, node-sass, golang/protobuf)
- **Stale** — optional, with `--stale-after`: no release in N years
- **Archived** — optional, with `--check-archived`: source repo archived on GitHub and no recent release
- **Healthy** — everything else

For each problematic dependency, it tells you:

- Why it's flagged
- A link to public evidence (maintainer announcement, deprecation notice, archived repo, RustSec advisory)
- Recommended alternatives

### Supported ecosystems

| Ecosystem | Files | Registry checked |
|---|---|---|
| JavaScript | `package.json` | npm |
| Python | `requirements*.txt`, `pyproject.toml` (PEP 621, Poetry, dependency groups), `Pipfile` | PyPI |
| Go | `go.mod` | proxy.golang.org |
| Rust | `Cargo.toml` (including workspaces) | crates.io |

Local, git and workspace dependencies (`workspace:*`, `file:`, `path = ...`, `-e git+...`, `replace => ./dir`) are skipped instead of reported as unknown.

## Why this exists

Existing tools handle adjacent problems:

| Tool | Primary focus |
|---|---|
| `npm outdated` | Newer versions available |
| `npm audit` | Security vulnerabilities |
| Dependabot | Automated version bumps |
| Snyk | Security vulnerabilities + license issues |
| Socket.dev | Supply-chain risk |
| `stack-rot` | Community migration intelligence (open-source, free, CLI) |

None of those answer the question developers actually ask when they inherit an old codebase: *which of these packages should I stop using?*

`stack-rot` answers that. It combines a hand-curated database of known-abandoned packages with each registry's own deprecation signal:

- npm's `deprecated` message
- PyPI's `Development Status :: 7 - Inactive` classifier and fully yanked releases
- Go's `// Deprecated:` comment in a module's go.mod
- crates.io's fully yanked crates and `+deprecated` releases

## Install

```
pip install stack-rot
```

Requires Python 3.10 or newer.

## Usage

Scan every supported file in the current directory:

```
stack-rot
```

Scan a specific project folder or file:

```
stack-rot path/to/project
stack-rot path/to/requirements.txt
stack-rot path/to/go.mod
```

Options:

```
--deep                Also scan transitive dependencies from the lockfile
--check-archived      Also flag packages whose GitHub repo is archived
--stale-after YEARS   Also flag packages with no release in YEARS years
--format FORMAT       text (default), json, or markdown
--ignore NAME         Leave a package out of the scan (repeatable)
--no-network          Use only the curated database, no registry calls
--no-cache            Don't use the 24-hour registry cache
--debug               Show full tracebacks on errors
```

Explain one package:

```
$ stack-rot why moment

moment (npm)  DEAD
  Why:          Legacy project in maintenance mode. Still gets security fixes (2.31.0 in September 2026) but no new features.
  Migrate to:   dayjs, date-fns, luxon
  Evidence:     https://github.com/moment/moment#readme
  Verified:     by founder on 2026-11-28 (curated rot-db)
  Latest:       2.31.0, published 2026-09-15
  Repository:   https://github.com/moment/moment
```

`why` checks every ecosystem that has the package. Use `-e npm|pypi|go|crates` to pick one.

### Transitive dependencies (`--deep`)

Your `package.json` lists the packages you chose. The lockfile lists everything that actually gets installed, usually ten times more. With `--deep`, stack-rot reads the lockfile next to the manifest:

| Manifest | Lockfile |
|---|---|
| `package.json` | `package-lock.json`, `npm-shrinkwrap.json` |
| `pyproject.toml` | `uv.lock`, `poetry.lock` |
| `Pipfile` | `Pipfile.lock` |
| `Cargo.toml` | `Cargo.lock` |

`go.mod` already lists every module the build needs (the `// indirect` ones), so Go needs no lockfile.

Because the lockfile gives exact versions, `--deep` also catches a single deprecated or yanked release, like `uuid 3.4.0` or `glob 8.1.0`, even when the latest version of that package is fine.

Transitive problems are reported but don't change the exit code. You can't fix them directly; upgrading the direct dependency that pulls them in usually does.

### Archived repos (`--check-archived`)

Looks up each package's source repo on GitHub. If the repo is archived and there hasn't been a release in a year, the package is flagged as abandoned. A recent release from an archived repo usually means the code moved, so that isn't flagged.

GitHub allows 60 lookups an hour without a token. Set `GITHUB_TOKEN` (or `GH_TOKEN`) for real projects.

### Cache

Registry answers are cached on disk for 24 hours, so a second scan is almost instant. The cache lives in `~/.cache/stack-rot` (Linux), `~/Library/Caches/stack-rot` (macOS) or `%LOCALAPPDATA%\stack-rot\Cache` (Windows). Set `STACK_ROT_CACHE_DIR` to move it, or pass `--no-cache`.

### Exit codes

- `0` — no abandoned or deprecated direct dependencies
- `1` — problems found (useful for CI)
- `2` — error reading the manifest

Stale and transitive findings are reported but never change the exit code.

## GitHub Action

```yaml
- uses: actions/checkout@v4
- uses: varalaakshay-arch/stack-rot@v0.2.0
  with:
    path: .
    deep: true
    check-archived: true
```

The job fails when a direct dependency is dead or deprecated. A markdown report shows up on the run's summary page.

| Input | Default | |
|---|---|---|
| `path` | `.` | file or directory to scan |
| `deep` | `false` | include lockfile dependencies |
| `check-archived` | `false` | check GitHub repos (uses the job's token) |
| `stale-after` | | years without a release |
| `ignore` | | space-separated package names |
| `fail-on-findings` | `true` | set `false` to only report |
| `python-version` | `3.12` | |

Outputs: `exit-code` and `report` (path to the JSON report).

## What's in v0.2

- Python, Go and Rust support alongside npm
- Lockfile scanning with `--deep`, including single deprecated or yanked versions
- 46 hand-verified entries in the curated database (13 npm, 13 PyPI, 8 Go, 12 Rust), each with an evidence URL
- Registry deprecation signals for all four ecosystems
- Optional archived-repo check on GitHub
- `stack-rot why <package>`
- GitHub Action, JSON and markdown output, 24-hour cache

## Roadmap

- **v0.1** — npm ✅
- **v0.2** — Python, Go, Rust, lockfiles, archived-repo check, `why`, GitHub Action, cache ✅
- **Next** — `yarn.lock` and `pnpm-lock.yaml`, more curated entries, pre-commit hook
- **Later** — More ecosystems (Maven, RubyGems, Composer)
- **v0.8** — Safe codemods for trivial migrations
- **v0.9** — Web dashboard and README badges
- **v1.0** — Stability and sustainability

## Contributing

The curated database (`src/stack_rot/rot-db.json`) grows by community contribution. Every new entry requires:

- An `ecosystem` group (`npm`, `pypi`, `go`, `crates`) and a `status` of `dead`, `deprecated`, or `stale`
- A `reason` explaining the verdict
- A list of at least one `alternative` package
- A public `evidence` URL (maintainer announcement, deprecation notice, archived repo, registry flag, or RustSec advisory)
- `verified_by` and `verified_date` fields

PRs missing any of these will be rejected automatically. See `CONTRIBUTING.md` for full rules.

## License

MIT. See `LICENSE`.