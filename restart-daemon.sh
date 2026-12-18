#!/bin/bash
# ABOUTME: Stops this install's daemon and waits for it to leave before asking iTerm2 to launch another.
# ABOUTME: Checks the replacement's endpoint and phone link without opening a gateway connection.
set -euo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$repo/daemon-pids.sh"
stub="$HOME/Library/Application Support/iTerm2/Scripts/AutoLaunch/agents_sidebar.py"
share="$HOME/.local/share/agents-sidebar"
endpoint="$share/endpoint.json"

fail() { printf '%s\n' "$1" >&2; exit 1; }

wait_seconds=60
if [ "$#" -ne 0 ]; then
  if [ "$#" -ne 2 ] || [ "$1" != --wait ] || ! [[ "$2" =~ ^[0-9]+$ ]]; then
    fail "usage: ./restart-daemon.sh [--wait SECONDS]"
  fi
  wait_seconds=$((10#$2))
fi
limit=$((wait_seconds * 1000))

# Bash 3.2's SECONDS counts whole seconds. Use a monotonic clock for both
# deadlines so time spent checking the process table and files counts too.
milliseconds() {
  /usr/bin/perl -MTime::HiRes=clock_gettime,CLOCK_MONOTONIC -e 'printf "%.0f", 1000 * clock_gettime(CLOCK_MONOTONIC)'
}

# Shorten the last sleep so a nearly expired wait does not buy another quarter second.
poll_delay() {
  local remaining=$((start + limit - $1))
  [ "$remaining" -gt 0 ] || return 1
  if [ "$remaining" -gt 250 ]; then remaining=250; fi
  sleep "$(printf '0.%03d' "$remaining")"
}

scan() {
  local status
  pids=$(daemon_pids "$repo") || {
    status=$?
    printf '  ! daemon      pgrep exited with status %s\n' "$status" >&2
    exit "$status"
  }
  pids=${pids//$'\n'/ }
}

# The rest of the endpoint is private. A missing or malformed pid is never
# passed to kill, even for a liveness check.
endpoint_pid() {
  local pid
  pid=$(plutil -extract pid raw -o - "$endpoint" 2>/dev/null) || return 0
  if [[ "$pid" =~ ^[1-9][0-9]*$ ]]; then printf '%s' "$pid"; fi
}

# Include ancestors (-a) because iTerm2 starts both the pane's shell and the daemon.
pgrep -a -x iTerm2 >/dev/null || fail "iTerm2 is not running."
[ -f "$stub" ] || fail "The AutoLaunch stub is missing. Run $repo/install.sh."
scan
case "$pids" in
  *" "*) fail "Found more than one daemon: $pids." ;;
esac
old=$(endpoint_pid)
if [ -z "$pids" ]; then
  if [ -n "$old" ] && kill -0 "$old" 2>/dev/null; then
    fail "No daemon found for this checkout, but endpoint.json names live pid $old."
  fi
  echo "No daemon found, nothing to stop."
else
  [ "$pids" = "$old" ] || fail "Found daemon $pids but endpoint.json names ${old:-no pid (missing or unreadable)}."
  start=$(milliseconds)
  kill -TERM "$old" 2>/dev/null || fail "Could not send SIGTERM to daemon $old."
  while kill -0 "$old" 2>/dev/null; do
    now=$(milliseconds)
    if ! poll_delay "$now"; then
      fail "Daemon $old still runs after $wait_seconds s. Read ~/.claude/agents-sidebar-status/daemon.log, then run kill -9 $old and run this script again."
    fi
  done
  now=$(milliseconds)
  tenths=$(((now - start + 50) / 100))
  printf 'stopped %s in %d.%d s\n' "$old" "$((tenths / 10))" "$((tenths % 10))"
fi

if ! launch_message=$(osascript -e 'tell application "iTerm2" to launch API script named "agents_sidebar"' 2>&1); then
  fail "$launch_message"
fi

# The daemon treats a connection to daemon.sock as the gateway. Inspect
# ownership instead, in order, so a timeout identifies the first failed check.
ready() {
  local file holders
  new=$(endpoint_pid)
  if [ -z "$new" ]; then
    problem="endpoint.json has no pid"
  elif [ "$new" = "$old" ]; then
    problem="endpoint.json still names old pid $old"
  elif ! kill -0 "$new" 2>/dev/null; then
    problem="endpoint.json names pid $new, which is not alive"
  else
    scan
    if [ "$pids" != "$new" ]; then
      problem="daemon scan expected $new, found ${pids:-none}"
      return 1
    fi
    for file in daemon.lock daemon.sock; do
      holders=$(lsof -t "$share/link/$file" 2>/dev/null || true)
      if [ "$holders" != "$new" ]; then
        holders=${holders//$'\n'/ }
        problem="$file expected pid $new, found ${holders:-none}"
        return 1
      fi
    done
    return 0
  fi
  return 1
}

start=$(milliseconds)
until ready; do
  now=$(milliseconds)
  if ! poll_delay "$now"; then
    fail "Daemon not ready after $wait_seconds s: $problem."
  fi
done
echo "daemon $new runs; reopen the panel: View > Toolbelt > Agents"
