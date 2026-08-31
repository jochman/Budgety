#!/usr/bin/env bash
# Run every check CI runs, in the same order, and report them all instead of
# stopping at the first failure — one pass tells you everything that is broken.
#
#   ./scripts/verify.sh              # all checks
#   ./scripts/verify.sh api          # backend only
#   ./scripts/verify.sh web          # frontend only
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
SCOPE="${1:-all}"

VENV="apps/api/.venv"
if [[ -x "${VENV}/bin/python" ]]; then
  PYBIN="$(cd "${VENV}/bin" && pwd)"
  export PATH="${PYBIN}:${PATH}"
fi

FAILED=()

run() {
  local name="$1"
  shift
  printf '\n\033[1m==> %s\033[0m\n' "${name}"
  if "$@"; then
    printf '\033[32m    ok\033[0m\n'
  else
    printf '\033[31m    FAILED\033[0m\n'
    FAILED+=("${name}")
  fi
}

if [[ "${SCOPE}" == "all" || "${SCOPE}" == "api" ]]; then
  run "ruff check" ruff check apps/api
  run "ruff format" ruff format --check apps/api
  run "mypy" bash -c 'cd apps/api && mypy app'
  # TASK_ALWAYS_EAGER keeps the worker pipeline tests in-process; the AI models
  # themselves are stubbed by the fixtures in apps/api/tests/conftest.py.
  run "pytest" bash -c 'cd apps/api && ENVIRONMENT=test TASK_ALWAYS_EAGER=true pytest'
fi

if [[ "${SCOPE}" == "all" || "${SCOPE}" == "web" ]]; then
  run "tsc (packages + web)" npm run typecheck --workspaces --if-present
  run "eslint" npm run lint --workspace @voice-protocol/web
  run "vitest" npm run test --workspace @voice-protocol/web
  run "next build" npm run build
fi

if [[ "${SCOPE}" == "all" || "${SCOPE}" == "compose" ]]; then
  if command -v docker >/dev/null 2>&1; then
    run "compose config" docker compose config --quiet
  else
    echo "docker not installed; skipping compose validation"
  fi
fi

printf '\n'
if (( ${#FAILED[@]} )); then
  printf '\033[31m%d check(s) failed: %s\033[0m\n' "${#FAILED[@]}" "${FAILED[*]}"
  exit 1
fi
printf '\033[32mAll checks passed.\033[0m\n'
