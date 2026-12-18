#!/bin/bash
# ABOUTME: Builds the video decode spike's generator and writes the streams this spike sends into Streams/ (or STREAMS):
# ABOUTME: the phone-sized pane, 1180 by 738, idle, scrolling and flooded, at 1500 kbit/s and 30 fps, 10 s, a keyframe every 2 s.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
generator="$here/../VideoDecode/Generator"
build="${GENERATOR_BUILD:-$generator/.build}"
streams="${STREAMS:-$here/Streams}"
[ ! -e "$streams" ] || { echo "make-streams.sh: $streams exists; remove it first" >&2; exit 2; }
taskpolicy -b swift build -c release -j "${JOBS:-7}" --package-path "$generator" --scratch-path "$build"
bin="$(swift build -c release --package-path "$generator" --scratch-path "$build" --show-bin-path)/generate-streams"
env BITRATE=1500000 SIZES=pane-phone WORKLOADS=idle,stream,flood FPS=30 SECONDS=10 KEYFRAME_PERIOD=2 "$bin" "$streams" | grep -v '^hardware'
