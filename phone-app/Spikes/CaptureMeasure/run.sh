#!/bin/bash
# ABOUTME: Launches the helper through LaunchServices, so macOS charges Screen Recording to it and not to the terminal.
# ABOUTME: Usage: APP=<CaptureMeasure.app> run.sh <results name> <mode> [options]; writes results/<name>; exits 0 ok, 3 refused, else 1.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [ $# -lt 2 ]; then
  echo "usage: APP=<CaptureMeasure.app> run.sh <results name> <mode> [options]" >&2
  exit 2
fi
name="$1"
mode="$2"
shift 2
# Every result goes in the spike's results folder: the name is a bare file name, and the helper writes a --stream
# beside it, refusing one with a folder in it.
case "$name" in
  "" | . | .. | */*)
    echo "run.sh: '$name' is not a bare file name; results go in $here/results" >&2
    exit 2;;
esac
if [ -z "${APP:-}" ] || [ ! -d "$APP" ]; then
  echo "run.sh needs APP, the CaptureMeasure.app build.sh printed" >&2
  exit 2
fi
command -v jq > /dev/null || { echo "run.sh needs jq to read the end line" >&2; exit 2; }
mkdir -p "$here/results"
results="$here/results/$name"
if [ -e "$results" ]; then
  echo "run.sh: $results exists; name a new results file" >&2
  exit 2
fi
# open does not pass on the helper's exit code or stdout; the results file's last line is the outcome. When the helper
# ends before open looks for it, open says it cannot block on it and returns, at times with a failing exit code, so
# the launch is judged by the start line below, which prints open's complaint when the helper wrote none, and the
# wait follows the pid itself.
open -n -g -W --stderr "$results.stderr" "$APP" --args "$mode" --out "$results" "$@" 2> "$results.open" || true
pid="$(head -n 1 "$results" 2> /dev/null | jq -r 'select(.kind == "start") | .pid' 2> /dev/null || true)"
if [ -z "$pid" ]; then
  echo "run.sh: the helper wrote no start line; its stderr and open's:" >&2
  cat "$results.stderr" "$results.open" >&2
  exit 1
fi
while kill -0 "$pid" 2> /dev/null; do sleep 0.2; done
end="$(tail -n 1 "$results")"
status="$(printf '%s' "$end" | jq -r 'select(.kind == "end") | .status' 2> /dev/null || true)"
echo "$end"
case "$status" in
  ok) exit 0;;
  refused) exit 3;;
  error) exit 1;;
  *) echo "run.sh: the last line is not an end line, so the helper died before it finished; stderr is $results.stderr" >&2; exit 1;;
esac
