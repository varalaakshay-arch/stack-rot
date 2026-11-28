#!/usr/bin/env bash
# Runs stack-rot for the GitHub Action. Reads its settings from SR_* env vars.
set -u

args=("$SR_PATH")
[ "${SR_DEEP:-false}" = "true" ] && args+=(--deep)
[ -n "${SR_STALE:-}" ] && args+=(--stale-after "$SR_STALE")
[ "${SR_ARCHIVED:-false}" = "true" ] && args+=(--check-archived)
read -r -a ignores <<< "${SR_IGNORE:-}"
for name in "${ignores[@]}"; do
  args+=(--ignore "$name")
done

report="${RUNNER_TEMP:-/tmp}/stack-rot.json"

stack-rot scan "${args[@]}"
code=$?

stack-rot scan "${args[@]}" --format json > "$report" || true
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  stack-rot scan "${args[@]}" --format markdown >> "$GITHUB_STEP_SUMMARY" || true
fi

echo "exit-code=$code" >> "${GITHUB_OUTPUT:-/dev/null}"
echo "report=$report" >> "${GITHUB_OUTPUT:-/dev/null}"

if [ "$code" -eq 2 ]; then
  echo "::error::stack-rot could not read the manifest"
  exit 2
fi
if [ "$code" -eq 1 ] && [ "${SR_FAIL:-true}" = "true" ]; then
  echo "::error::stack-rot found dead or deprecated dependencies"
  exit 1
fi
exit 0
