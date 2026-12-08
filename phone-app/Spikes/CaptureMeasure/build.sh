#!/bin/bash
# ABOUTME: Builds the helper signed with the owner's team from phone-app/Local.xcconfig, and checks it is not signed ad hoc.
# ABOUTME: Usage: DERIVED_DATA=<folder> [LOCAL_XCCONFIG=<file to copy in>] build.sh; prints the app's path.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ -n "${DERIVED_DATA:-}" ] || { echo "build.sh needs DERIVED_DATA, a folder for Xcode's build output" >&2; exit 2; }
# Measure.xcconfig includes this file. Without it the build is signed ad hoc, and macOS would tie the grant to that one
# build's hash; so it is copied in from LOCAL_XCCONFIG when absent, and the copy deleted on any exit. It is never printed.
team_config="$here/../../Local.xcconfig"
copied=""
cleanup() { if [ -n "$copied" ]; then rm -f "$copied"; fi; }
trap cleanup EXIT
if [ ! -f "$team_config" ]; then
  if [ -z "${LOCAL_XCCONFIG:-}" ] || [ ! -f "$LOCAL_XCCONFIG" ]; then
    echo "build.sh: no phone-app/Local.xcconfig, and LOCAL_XCCONFIG names no file to copy in" >&2
    exit 2
  fi
  copied="$team_config"
  cp "$LOCAL_XCCONFIG" "$team_config"
fi
xcodegen generate --spec "$here/project.yml" --project "$here" --quiet
log="$DERIVED_DATA.build.log"
mkdir -p "$DERIVED_DATA"
taskpolicy -b xcodebuild -project "$here/CaptureMeasure.xcodeproj" -scheme CaptureMeasure -configuration Release \
  -jobs "${JOBS:-7}" -derivedDataPath "$DERIVED_DATA" -allowProvisioningUpdates CAPTURE_MEASURE_RESULTS="$here/results" \
  build > "$log" 2>&1 || {
  grep -E "error:" "$log" | head -20 >&2 || true
  echo "build.sh: xcodebuild failed; the log is $log" >&2
  exit 1
}
app="$DERIVED_DATA/Build/Products/Release/CaptureMeasure.app"
codesign --verify --strict "$app"
# Counted, never printed: the signature names the owner's team.
details="$(codesign -dv "$app" 2>&1)"
teams="$(printf '%s\n' "$details" | grep -c '^TeamIdentifier=' || true)"
unsigned="$(printf '%s\n' "$details" | grep -c -e '^TeamIdentifier=not set' -e '^Signature=adhoc' || true)"
if [ "$teams" != 1 ] || [ "$unsigned" != 0 ]; then
  echo "build.sh: the app is not signed with a team ($teams team lines, $unsigned ad hoc or unset)" >&2
  exit 1
fi
echo "$app"
