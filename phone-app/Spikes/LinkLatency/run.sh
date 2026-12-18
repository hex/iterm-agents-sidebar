#!/bin/bash
# ABOUTME: One run on the iPhone: starts the sender on the Mac's LAN address with a fresh token, launches the app with
# ABOUTME: them, and waits for the sender to write results/<label>.json. Usage: run.sh <device udid> <label> rtt|video [sender options].
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 3 ] || { echo "usage: run.sh <device udid> <label> rtt|video [sender options]" >&2; exit 2; }
device="$1"
label="$2"
mode="$3"
shift 3
case "$label" in
  ""|.|..|*[!A-Za-z0-9._-]*) echo "run.sh: a label is letters, digits, dots, dashes and underscores, not '$label'" >&2; exit 2;;
esac
[ -n "${PYTHON:-}" ] || { echo "run.sh: set PYTHON to the Python that runs sender.py" >&2; exit 2; }
# The address is never printed or written to results: committed files carry no LAN address.
host="${HOST:-$(ipconfig getifaddr en0)}"
[ -n "$host" ] || { echo "run.sh: en0 has no address; set HOST to the Mac's LAN address" >&2; exit 2; }
mkdir -p "$here/results"
out="$here/results/$label.json"
[ ! -e "$out" ] || { echo "run.sh: results/$label.json exists; pick another label" >&2; exit 2; }
token="$(openssl rand -hex 16)"
port_file="$(mktemp "${TMPDIR:-/tmp}/link-latency-port.XXXXXX")"
sender=""
trap 'rm -f "$port_file"; if [ -n "$sender" ]; then kill "$sender" 2> /dev/null || true; fi' EXIT
LINK_TOKEN="$token" PYTHONDONTWRITEBYTECODE=1 "$PYTHON" "$here/sender.py" --host "$host" --port-file "$port_file" \
  --mode "$mode" --streams "${STREAMS:-$here/Streams}" --out "$out" "$@" &
sender=$!
for _ in $(seq 100); do
  grep -q . "$port_file" && break
  sleep 0.1
done
port="$(cat "$port_file")"
[ -n "$port" ] || { echo "run.sh: the sender did not start listening" >&2; exit 1; }
xcrun devicectl device process launch --device "$device" --terminate-existing com.hexul.agents-sidebar.link-latency-spike \
  -- -host "$host" -port "$port" -token "$token" > /dev/null
wait "$sender"
sender=""
