#!/bin/bash
# ABOUTME: Builds the spike's app signed with the team in phone-app/Local.xcconfig and installs it on one device.
# ABOUTME: Usage: build-app.sh <device udid>; needs XcodeGen; prints only the error lines of a failed build.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 1 ] || { echo "usage: build-app.sh <device udid>" >&2; exit 2; }
device="$1"
derived="${DERIVED_DATA:-${TMPDIR:-/tmp}/link-latency-spike-dd}"
[ -f "$here/../../Local.xcconfig" ] || { echo "build-app.sh: phone-app/Local.xcconfig names the signing team, and is not there" >&2; exit 2; }
xcodegen generate --spec "$here/project.yml" --project "$here" --quiet
taskpolicy -b xcodebuild -project "$here/LinkLatency.xcodeproj" -scheme LinkLatency -configuration Release -jobs "${JOBS:-7}" \
  -destination "generic/platform=iOS" -derivedDataPath "$derived" -allowProvisioningUpdates build > "$derived.build.log" 2>&1 \
  || { grep -E "error:" "$derived.build.log" | head -20 >&2; echo "build-app.sh: the build failed; its log is $derived.build.log" >&2; exit 1; }
xcrun devicectl device install app --device "$device" "$derived/Build/Products/Release-iphoneos/LinkLatency.app"
