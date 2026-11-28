"""Go module proxy (https://proxy.golang.org).

Go has a real deprecation mechanism: a "// Deprecated:" comment on the
module line of go.mod. The proxy serves the go.mod of the latest version,
so we fetch that and look for it.
"""

from __future__ import annotations

import re

import httpx

from stack_rot.registries.base import RegistryInfo, parse_time

GO_PROXY = "https://proxy.golang.org"


def escape_path(module: str) -> str:
    """The proxy wants uppercase letters as "!" + lowercase (github.com/Azure -> github.com/!azure)."""
    return re.sub(r"[A-Z]", lambda m: "!" + m.group(0).lower(), module)


def fetch(client: httpx.Client, module: str) -> RegistryInfo:
    base = f"{GO_PROXY}/{escape_path(module)}"
    resp = client.get(f"{base}/@latest")
    if resp.status_code in (404, 410):
        return RegistryInfo(name=module, not_found=True)
    if resp.status_code != 200:
        return RegistryInfo(name=module)

    latest = resp.json()
    version = latest.get("Version")
    message = None
    if version:
        mod = client.get(f"{base}/@v/{version}.mod")
        if mod.status_code == 200:
            message = deprecation_from_go_mod(mod.text)

    return RegistryInfo(
        name=module,
        latest_version=version,
        last_published=parse_time(latest.get("Time")),
        is_deprecated=message is not None,
        deprecation_message=message,
        url=f"https://pkg.go.dev/{module}",
        repository=repo_for_module(module),
    )


def repo_for_module(module: str) -> str | None:
    """github.com/a/b/v2/sub -> https://github.com/a/b, gopkg.in/yaml.v3 -> https://github.com/go-yaml/yaml."""
    parts = module.split("/")
    if parts[0] in ("github.com", "gitlab.com", "bitbucket.org") and len(parts) >= 3:
        return f"https://{parts[0]}/{parts[1]}/{parts[2]}"
    if parts[0] == "gopkg.in" and len(parts) >= 2:
        if len(parts) == 2:
            pkg = parts[1].split(".v")[0]
            return f"https://github.com/go-{pkg}/{pkg}"
        return f"https://github.com/{parts[1]}/{parts[2].split('.v')[0]}"
    return None


def deprecation_from_go_mod(text: str) -> str | None:
    """Return the "Deprecated:" text attached to the module directive, if any."""
    comments: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith("//"):
            comments.append(line[2:].strip())
            continue
        if line.startswith("module"):
            if "//" in line:
                comments.append(line.split("//", 1)[1].strip())
            break
        if line:
            comments = []

    text = " ".join(comments)
    if "Deprecated:" not in text:
        return None
    return text.split("Deprecated:", 1)[1].strip() or "Module is deprecated."
