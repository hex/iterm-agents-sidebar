#!/bin/bash
# ABOUTME: One command for the owner's iPhone: builds and signs the spike, installs it, runs the plan, copies results.json out.
# ABOUTME: Usage: [STREAMS=a,b] run-on-device.sh <device name or udid> [rounds]; signing comes from phone-app/Local.xcconfig.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -ge 1 ] || { echo "usage: run-on-device.sh <device name or udid> [rounds]" >&2; exit 2; }
device="$1"
rounds="${2:-5}"
derived="${DERIVED_DATA:-${TMPDIR:-/tmp}/video-decode-spike-dd}"
# The iPhone run is the plan over the thirteen streams make-device-streams.sh makes: the nine, the tall pane and the
# size change. Any other list, or a listed stream without its files, would run part of the plan or stop in the app.
streams="$here/App/Streams"
thirteen="pane-idle pane-stream pane-flood pane-phone-idle pane-phone-stream pane-phone-flood window-idle window-stream
window-flood pane-tall-idle pane-tall-stream pane-tall-flood pane-switch-stream"
command -v jq > /dev/null || { echo "run-on-device.sh needs jq to read App/Streams/streams.json" >&2; exit 1; }
# Read as the app decodes it: one JSON array of strings and nothing else, each name kept in its JSON quotes so a
# newline inside one cannot split it into two.
listed=""
[ -f "$streams/streams.json" ] && listed="$(jq -r -s \
  'if length == 1 and (.[0] | type == "array" and all(.[]; type == "string")) then .[0][] | @json else empty end' \
  "$streams/streams.json" 2> /dev/null | sort)" || listed=""
[ "$listed" = "$(printf '"%s"\n' $thirteen | sort)" ] || {
  echo "run-on-device.sh: App/Streams/streams.json must list the thirteen streams make-device-streams.sh makes, and no others; make them with make-device-streams.sh" >&2
  exit 2
}
# STREAMS runs the plan over some of the thirteen only, each named one in every mode and round.
only=()
if [ -n "${STREAMS:-}" ]; then
  # The app splits -streams at each comma and keeps every character between, so the list is read here only when the
  # shell's split at commas and blanks, which expands patterns too, can read no other one. The letters are listed, not a
  # range, so no locale widens them.
  name_characters=abcdefghijklmnopqrstuvwxyz0123456789-
  case "$STREAMS" in
    ,*|*,|*,,*|*[!,$name_characters]*)
      echo "run-on-device.sh: STREAMS must be stream names of lowercase letters, digits and dashes joined by single commas, not '$STREAMS'" >&2
      exit 2;;
  esac
  for name in ${STREAMS//,/ }; do
    case " $(echo $thirteen) " in
      *" $name "*) ;;
      *) echo "run-on-device.sh: STREAMS names '$name', not one of the thirteen streams make-device-streams.sh makes" >&2; exit 2;;
    esac
  done
  only=(-streams "$STREAMS")
fi
for name in $thirteen; do
  for kind in h264 json; do
    [ -f "$streams/$name.$kind" ] || {
      echo "run-on-device.sh: App/Streams/$name.$kind is missing; make the streams with make-device-streams.sh" >&2
      exit 2
    }
  done
done
# A Mac without XcodeGen can run a project generated elsewhere and copied in.
if command -v xcodegen > /dev/null; then
  xcodegen generate --spec "$here/project.yml" --project "$here" --quiet
fi
test -d "$here/VideoDecode.xcodeproj" || { echo "no VideoDecode.xcodeproj: install XcodeGen" >&2; exit 1; }
xcodebuild -project "$here/VideoDecode.xcodeproj" -scheme VideoDecode -configuration Release ${JOBS:+-jobs "$JOBS"} \
  -destination "generic/platform=iOS" -derivedDataPath "$derived" -allowProvisioningUpdates build > "$derived.build.log" 2>&1 \
  || { tail -40 "$derived.build.log" >&2; exit 1; }
app="$derived/Build/Products/Release-iphoneos/VideoDecode.app"
bundle=com.hexul.agents-sidebar.video-decode-spike
xcrun devicectl device install app --device "$device" "$app"
# The app's own arguments after --, or devicectl reads -autorun and the rest as its options and refuses them.
xcrun devicectl device process launch --device "$device" --terminate-existing --console "$bundle" -- -autorun -exit -runs "$rounds" ${only[@]+"${only[@]}"}
mkdir -p "$here/results"
xcrun devicectl device copy from --device "$device" --domain-type appDataContainer --domain-identifier "$bundle" \
  --source Documents/results.json --destination "$here/results/device.json"
echo "results: $here/results/device.json"
