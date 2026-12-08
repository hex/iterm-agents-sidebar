#!/bin/bash
# ABOUTME: Builds the Mac-side generator and writes the spike's synthetic H.264 streams into App/Streams.
# ABOUTME: Draws text and encodes it with VideoToolbox; nothing is captured from the screen.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
build="${GENERATOR_BUILD:-$here/Generator/.build}"
swift build -c release --package-path "$here/Generator" --scratch-path "$build"
bin="$(swift build -c release --package-path "$here/Generator" --scratch-path "$build" --show-bin-path)"
rm -rf "$here/App/Streams"
"$bin/generate-streams" "$here/App/Streams"
