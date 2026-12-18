#!/bin/bash
# ABOUTME: Measures keyframe sizes for section 6, item 15, of the phone video design, from generated text with no capture.
# ABOUTME: Usage: [BITRATE=<bits/s>] measure-keyframes.sh <name>; writes every stream into results/<name>, made new.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 1 ] || { echo "usage: [BITRATE=<bits/s>] measure-keyframes.sh <name>" >&2; exit 2; }
# As in measure-encoder.sh: the script deletes nothing and writes only into the folder it makes here, which mkdir
# refuses to make over anything already at that path; the name keeps it inside results.
refuse() {
  echo "measure-keyframes.sh: the output folder must be a new name for a folder in $here/results, of letters, digits, dots, dashes and underscores, not '$1'" >&2
  exit 2
}
allowed=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-
case "$1" in ''|.|..|*[!$allowed]*) refuse "$1";; esac
out="$here/results/$1"
mkdir "$out" || refuse "$1"
build="${GENERATOR_BUILD:-$here/Generator/.build}"
swift build -c release --package-path "$here/Generator" --scratch-path "$build"
bin="$(swift build -c release --package-path "$here/Generator" --scratch-path "$build" --show-bin-path)/generate-streams"
echo "commit $(git -C "$here" rev-parse --short HEAD)"
date -u
uptime
sysctl -n machdep.cpu.brand_string
# The generator reads BITRATE itself; without it every size keeps its own target, as in the earlier runs.
echo "BITRATE=${BITRATE:-unset: every size at its own target}"

run() { # label, then the generator's settings
  local label="$1"
  shift
  echo "== $label: $*"
  env "$@" "$bin" "$out/$label" | grep -v '^hardware'
}
# The regular keyframes at the 2 s period, 30 fps, 30 s, phone-sized (pane-phone, a 1600 by 1000 pane scaled to a
# portrait phone's width; pane, the same pane unscaled, which a landscape phone's box takes whole) and at both bounds
# of decision 4, each followed by ten keyframes of the buffer kept on the still pane, 2 s apart (measure-encoder.sh's
# keyframe run, with pane added).
run keyframes FPS=30 SECONDS=30 KEYFRAME_PERIOD=2 STILL_KEYFRAMES=10 SIZES=pane-phone,pane,pane-tall,pane-wide WORKLOADS=idle,stream
# The other periods decision 3 weighs, and a keyframe every second, which a phone asking once a second would bring.
for period in 1 5 10; do
  run "period-$period" FPS=30 SECONDS=30 KEYFRAME_PERIOD=$period SIZES=pane-phone,pane WORKLOADS=idle,stream
done
# One keyframe forced halfway into a 10 s stream at 30 fps, as section 1 measured the bounds and the window.
run forced FPS=30 SECONDS=10 SIZES=pane-tall,pane-wide,window WORKLOADS=idle,stream
uptime
echo "output: results/$1"
