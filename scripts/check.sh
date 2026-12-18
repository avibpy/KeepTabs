#!/usr/bin/env bash
# Local checks exclude CodeQL, dependency review and authenticated online workflow audits.
set -euo pipefail
cd "$(dirname "$0")/.."

uv sync --locked --all-groups
uv run ruff check .
uv run ruff format --check .
uv run mypy
npm ci --ignore-scripts --prefix web
npm run build --prefix web
npm audit --prefix web --audit-level=low
uv run pytest -m security
uv run pytest
uv run --no-sync zizmor --offline .github/

req="$(mktemp)"
trap 'rm -f "$req"' EXIT
uv export --locked --all-groups --no-emit-project --format requirements.txt -o "$req" -q
uv run --no-sync pip-audit --strict --require-hashes --disable-pip -r "$req"

if command -v gitleaks >/dev/null 2>&1; then
  gitleaks git --redact .
else
  echo "warning: gitleaks not installed; secret scan skipped (CI will run it)" >&2
fi
