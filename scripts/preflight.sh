#!/usr/bin/env bash
# This is the CI, locally. If it passes here and fails there, the difference
# between the two is the defect.
#
# Every command below is copied from .github/workflows/pr-checks.yml, with the
# same flags and the same scope: the files a push touches, not the whole tree.
# On 2026-12-11 two pushes went out after `ruff check` alone was called "lint",
# and the step that failed first was the one step nobody had measured:
# `ruff format --check`. A gate you believe you ran and did not is worse than a
# gate you know is missing.
#
# Usage:
#   scripts/preflight.sh              # everything against the merge base of main
#   BASE=origin/main scripts/preflight.sh
#   SKIP_TESTS=1 scripts/preflight.sh # every gate except the full suite
#
# The full suite is the last step and it is the slow one. It is not optional by
# default: it is the step a push most often gets wrong.

set -euo pipefail

PYTHON="${PYTHON:-python}"
BASE="${BASE:-$(git merge-base HEAD origin/main 2>/dev/null || echo HEAD~1)}"

cd "$(dirname "$0")/.."

echo "== preflight against $BASE"

mapfile -t changed < <(git diff --name-only "$BASE" HEAD; git diff --name-only)
mapfile -t py_changed < <(printf '%s\n' "${changed[@]}" | sort -u | grep -E '\.py$' || true)
mapfile -t src_changed < <(printf '%s\n' "${py_changed[@]}" | grep -E '^src/' || true)

echo "== step 6: lint (ruff)"
"$PYTHON" -m ruff check src tests scripts

echo "== step 7: format (ruff, changed files only)"
if [ "${#py_changed[@]}" -eq 0 ]; then
    echo "no changed Python files to format-check"
else
    "$PYTHON" -m ruff format --check "${py_changed[@]}"
fi

echo "== step 8: types (mypy strict, changed source files only)"
if [ "${#src_changed[@]}" -eq 0 ]; then
    echo "no changed source files to type-check"
else
    "$PYTHON" -m mypy --follow-imports=silent "${src_changed[@]}"
fi

echo "== step 9: architecture and design tokens"
QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" \
    "$PYTHON" -m pytest -q tests/test_architecture.py tests/test_theme_contract.py

if [ "${SKIP_TESTS:-0}" = "1" ]; then
    echo "== step 10: SKIPPED (SKIP_TESTS=1). The CI will run it."
    exit 0
fi

echo "== step 10: tests (bounded, -n auto)"
QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" \
    "$PYTHON" -m pytest -q -n auto tests

echo "== preflight passed"
