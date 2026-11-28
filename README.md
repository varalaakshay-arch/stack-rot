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
--no-network          Use only the curated database, no registry calls
--format json         Machine-readable output for CI and scripts
--stale-after YEARS   Also flag packages with no release in YEARS years
--ignore NAME         Leave a package out of the scan (repeatable)
--debug               Show full tracebacks on errors
```

In CI, a plain `stack-rot` step fails the build when anything is dead or deprecated. To keep a report as a build artifact:

```
stack-rot --format json > stack-rot.json
```

Exit codes:

- `0` — no abandoned or deprecated dependencies found
- `1` — problems found (useful for CI)
- `2` — error reading the manifest

Stale packages are reported but never change the exit code. A library with no release in three years is often just finished, not dead.

## What's in v0.2

- Python, Go and Rust support alongside npm
- 46 hand-verified entries in the curated database (13 npm, 13 PyPI, 8 Go, 12 Rust), each with an evidence URL
- Registry deprecation signals for all four ecosystems
- Scans a whole directory at once, in parallel
- `--format json`, `--stale-after`, `--ignore`, `--debug`

## Roadmap

- **v0.1** — npm ✅
- **v0.2** — Python, Go, Rust, JSON output, optional stale detection ✅
- **v0.3** — Repo activity signals (archived repos, last commit), `why <package>` command
- **v0.4** — Lockfile support (`package-lock.json`, `poetry.lock`, `go.sum`, `Cargo.lock`) for transitive deps
- **v0.5** — More ecosystems (Maven, RubyGems, Composer)
- **v0.6** — Community sentiment data from public sources
- **v0.7** — HTML reports, GitHub Action, pre-commit hook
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