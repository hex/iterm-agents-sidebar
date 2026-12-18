#!/bin/bash
# ABOUTME: Makes the streams for the iPhone run of section 6, items 7 and 10: the nine at 60 fps, the tall pane at 30 fps,
# ABOUTME: and the stream that changes size at frame 300; then checks that one from its bytes. Needs ffprobe and PYTHON set.
set -euo pipefail
[ -n "${PYTHON:-}" ] || { echo "make-device-streams.sh: set PYTHON to the Python that runs check_size_change.py" >&2; exit 2; }
here="$(cd "$(dirname "$0")" && pwd)"
build="${GENERATOR_BUILD:-$here/Generator/.build}"
swift build -c release --package-path "$here/Generator" --scratch-path "$build"
bin="$(swift build -c release --package-path "$here/Generator" --scratch-path "$build" --show-bin-path)/generate-streams"
rm -rf "$here/App/Streams"
# The Simulator runs of section 8 used these settings: the nine at 60 fps, the tall pane at 30 fps.
"$bin" "$here/App/Streams" | grep -v '^hardware'
env FPS=30 SIZES=pane-tall "$bin" "$here/App/Streams" | grep -v '^hardware'
env SIZES=pane-switch WORKLOADS=stream "$bin" "$here/App/Streams" | grep -v '^hardware'
"$PYTHON" "$here/check_size_change.py" "$here/App/Streams/pane-switch-stream.h264"
echo "streams: $(cat "$here/App/Streams/streams.json")"
