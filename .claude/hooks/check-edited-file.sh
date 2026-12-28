#!/usr/bin/env bash
# After Claude Code edits a file, run the check that covers it, so the agent sees a failure
# straight away instead of in CI (DECISION_LOG.md D-072). Wired up in .claude/settings.json.
#
# Reads the hook's JSON on stdin. Exits 0 and says nothing when the file passes, isn't one
# DewBetter checks, or its tool isn't installed here. Exits 2 with the tools' output on stderr
# when a check fails: Claude Code shows that to the agent. Formatting is left to CI, because
# rewriting a file under the agent would break its next edit.

set -uo pipefail

file=$(jq -r '.tool_input.file_path // empty' 2>/dev/null)
root=${CLAUDE_PROJECT_DIR:-$(cd "$(dirname "$0")/../.." && pwd)}

[[ -n $file && -f $file ]] || exit 0
case $file in
  "$root"/*) rel=${file#"$root"/} ;;
  *) exit 0 ;;
esac

output=""
failed=0

# check <folder> <command...>: run it from that folder, and keep its output if it fails.
check() {
  local folder=$1 out
  shift
  if ! out=$(cd "$root/$folder" && "$@" 2>&1); then
    failed=1
    output+="$out"$'\n'
  fi
}

case $rel in
  mobile/*.ts | mobile/*.tsx | mobile/*.js | mobile/*.jsx)
    [[ -x $root/mobile/node_modules/.bin/eslint ]] || exit 0
    check mobile node_modules/.bin/eslint --no-warn-ignored "$file"
    ;;
  backend/*.py)
    [[ -x $root/backend/.venv/bin/ruff ]] || exit 0
    check backend .venv/bin/ruff check --quiet "$file"
    check backend .venv/bin/python scripts/check_boundaries.py "$file"
    ;;
  ml/*.py)
    [[ -x $root/ml/.venv/bin/ruff ]] || exit 0
    check ml .venv/bin/ruff check --quiet "$file"
    ;;
  *) exit 0 ;;
esac

if ((failed)); then
  printf "DewBetter's checks failed on %s. Fix this before moving on:\n%s" "$rel" "$output" >&2
  exit 2
fi
exit 0
