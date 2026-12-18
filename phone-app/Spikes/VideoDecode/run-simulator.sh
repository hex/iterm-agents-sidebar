#!/bin/bash
# ABOUTME: Builds the spike for the iOS Simulator, runs every stream in every mode, and copies results.json out.
# ABOUTME: Usage: run-simulator.sh <simulator udid> [rounds]; makes the streams first when App/Streams has none.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 1 ] || { echo "usage: run-simulator.sh <simulator udid> [rounds]" >&2; exit 2; }
device="$1"
rounds="${2:-5}"
derived="${DERIVED_DATA:-${TMPDIR:-/tmp}/video-decode-spike-dd}"
test -f "$here/App/Streams/streams.json" || "$here/make-streams.sh"
# A Mac without XcodeGen can run a project generated elsewhere and copied in.
if command -v xcodegen > /dev/null; then
  xcodegen generate --spec "$here/project.yml" --project "$here" --quiet
fi
test -d "$here/VideoDecode.xcodeproj" || { echo "no VideoDecode.xcodeproj: install XcodeGen" >&2; exit 1; }
xcodebuild -project "$here/VideoDecode.xcodeproj" -scheme VideoDecode -configuration Release ${JOBS:+-jobs "$JOBS"} \
  -destination "id=$device" -derivedDataPath "$derived" CODE_SIGNING_ALLOWED=NO build > "$derived.build.log" 2>&1 \
  || { tail -40 "$derived.build.log" >&2; exit 1; }
app="$derived/Build/Products/Release-iphonesimulator/VideoDecode.app"
xcrun simctl boot "$device" 2>/dev/null || true
xcrun simctl bootstatus "$device" -b > /dev/null
xcrun simctl install "$device" "$app"
bundle=com.hexul.agents-sidebar.video-decode-spike
xcrun simctl launch --console --terminate-running-process "$device" "$bundle" -autorun -exit -runs "$rounds"
mkdir -p "$here/results"
cp "$(xcrun simctl get_app_container "$device" "$bundle" data)/Documents/results.json" "$here/results/simulator.json"
echo "results: $here/results/simulator.json"
