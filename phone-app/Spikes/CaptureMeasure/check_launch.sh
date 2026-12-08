#!/bin/bash
# ABOUTME: Checks how the helper treats its own launch, with grant-watch only, which never calls ScreenCaptureKit.
# ABOUTME: Usage: APP=<CaptureMeasure.app> check_launch.sh; prints OK or each failure and exits 1; removes its result files.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [ -z "${APP:-}" ] || [ ! -d "$APP" ]; then
  echo "check_launch.sh needs APP, the CaptureMeasure.app build.sh printed" >&2
  exit 2
fi
bin="$APP/Contents/MacOS/CaptureMeasure"
mkdir -p "$here/results"
stamp="check-launch-$$-$(date +%s)"
outside="$(mktemp -d)"
trap 'rm -f "$here/results/$stamp"-* "$here/$stamp"-*; rm -rf "$outside"' EXIT
failures=0
fail() { echo "FAIL $1"; failures=$((failures + 1)); }
field() { jq -r "select(.kind == \"$2\") | .$3" "$1" | head -n 1; }
# A helper must refuse before reading the grant, so no line of a refused run names it.
no_grant_read() { if jq -e 'select(has("granted"))' "$1" > /dev/null; then fail "$2: the grant was read before the refusal"; fi; }

# An --out outside the spike's results folder: refused before anything is written, the launch's refusal included.
for out in "$outside/$stamp.jsonl" "$here/results/../$stamp-up.jsonl"; do
  "$bin" grant-watch --out "$out" --seconds 1 2> "$outside/stderr" && code=0 || code=$?
  [ "$code" = 2 ] || fail "--out $out: exit $code, not 2"
  [ ! -e "$out" ] || fail "--out $out: the helper wrote it"
  expected="--out $out is not in $here/results, the spike's results folder; run.sh puts it there"
  [ "$(cat "$outside/stderr")" = "$expected" ] || fail "--out $out: stderr '$(cat "$outside/stderr")', not '$expected'"
done

# Started from this shell: macOS holds the shell's terminal responsible, so its grant would be the terminal's.
shell="$here/results/$stamp-shell.jsonl"
"$bin" grant-watch --out "$shell" --seconds 1 2> /dev/null && code=0 || code=$?
[ "$code" = 3 ] || fail "from the shell: exit $code, not 3"
[ "$(field "$shell" end status)" = refused ] || fail "from the shell: ended $(field "$shell" end status), not refused"
no_grant_read "$shell" "from the shell"

# Orphaned: the subshell that starts it exits at once and launchd adopts it, so its parent is pid 1, yet the terminal
# is still responsible for it. A parent of 1 alone does not make a helper its own responsible process.
orphan="$here/results/$stamp-orphan.jsonl"
( "$bin" grant-watch --out "$orphan" --seconds 1 2> /dev/null & )
for _ in $(seq 1 50); do
  if [ -f "$orphan" ] && [ -n "$(field "$orphan" end status)" ]; then break; fi
  sleep 0.1
done
[ "$(field "$orphan" end status)" = refused ] || fail "orphaned (parent $(field "$orphan" start parentPid)): ended $(field "$orphan" end status), not refused"
no_grant_read "$orphan" "orphaned"
echo "orphaned run's parent: $(field "$orphan" start parentPid)"

# Through run.sh, which launches with open: LaunchServices makes the helper its own responsible process.
APP="$APP" "$here/run.sh" "$stamp-open.jsonl" grant-watch --seconds 1 > /dev/null && code=0 || code=$?
opened="$here/results/$stamp-open.jsonl"
[ "$code" = 0 ] || fail "through run.sh: exit $code, not 0"
[ "$(field "$opened" start responsiblePid)" = "$(field "$opened" start pid)" ] ||
  fail "through run.sh: responsible pid $(field "$opened" start responsiblePid), not its own $(field "$opened" start pid)"
[ -n "$(field "$opened" granted granted)" ] || fail "through run.sh: no line with the grant it read"

if [ "$failures" -gt 0 ]; then exit 1; fi
echo "OK the helper refused an --out outside results/ before writing it, a shell launch and an orphaned one before reading the grant, and ran as its own responsible process through run.sh"
