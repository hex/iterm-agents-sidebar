#!/bin/bash
# ABOUTME: Builds the terminal bench in Release, runs its suite or its per-engine memory runs on a Simulator or an
# ABOUTME: iPhone, and collects the JSON reports, the console and the screenshots into one output directory.
set -euo pipefail

usage() {
    echo "usage: $0 [--clean] sim <simulator-udid> <out-dir> [suite|memory]" >&2
    echo "       $0 [--clean] device <device-id-or-name> <out-dir> [suite|memory]" >&2
    echo "--clean uninstalls the app and deletes the build's DerivedData when the script ends, however it ends." >&2
    exit 2
}
clean=no
if [ "${1-}" = --clean ]; then
    clean=yes
    shift
fi
[ $# -eq 3 ] || [ $# -eq 4 ] || usage
target=$1
destination_id=$2
out=$3
workload=${4:-suite}
bench=$(cd "$(dirname "$0")" && pwd)
derived=${TERMBENCH_DERIVED_DATA:-${TMPDIR:-/tmp}/termbench-derived-data}

# One launch of the app per entry: the suite runs every engine in one process; the memory runs give each engine a
# process of its own, so its footprint holds one terminal and nothing else.
case $workload in
suite) launches=("-suite") ;;
memory) launches=("-memory swiftterm" "-memory swiftterm-metal" "-memory ghostty") ;;
*) usage ;;
esac
case $target in
sim | device) ;;
*) usage ;;
esac

if [ ! -d "$bench/Vendor/ghostty-vt.xcframework" ]; then
    echo "Vendor/ghostty-vt.xcframework is missing: run build-ghostty.sh first (see README.md)." >&2
    exit 1
fi
mkdir -p "$out"

id=""
cleanup() {
    [ $clean = yes ] || return 0
    if [ -n "$id" ]; then
        if [ "$target" = sim ]; then
            xcrun simctl uninstall "$destination_id" "$id" || echo "could not uninstall $id from $destination_id" >&2
        else
            xcrun devicectl device uninstall app --device "$destination_id" "$id" \
                || echo "could not uninstall $id from $destination_id" >&2
        fi
    fi
    rm -rf "$derived"
    echo "cleaned: uninstalled ${id:-nothing}, deleted $derived"
}
trap cleanup EXIT

# ENABLE_CODE_COVERAGE=NO: without it the Release build carried coverage counters in SwiftTerm and the app's
# Swift code, and none in libghostty-vt, which skews every speed and CPU number.
# CLANG_COVERAGE_MAPPING=NO: xcodebuild sets it to YES even then, and the coverage linker arguments follow it
# (CLANG_COVERAGE_MAPPING_LINKER_ARGS in Clang.xcspec).
build() {
    xcodebuild -project "$bench/TermBench.xcodeproj" -scheme TermBench -configuration Release \
        -destination "$1" -derivedDataPath "$derived" -skipPackagePluginValidation ENABLE_CODE_COVERAGE=NO CLANG_COVERAGE_MAPPING=NO \
        "${@:2}" build \
        > "$out/build.log" 2>&1 || { tail -40 "$out/build.log" >&2; exit 1; }
}

bundle_id() {
    /usr/libexec/PlistBuddy -c 'Print CFBundleIdentifier' "$1/Info.plist"
}

# A launch's console, named after its arguments: "-memory ghostty" writes console-memory-ghostty.log.
console_name() {
    local words
    read -r -a words <<< "$1"
    local name=console
    for word in "${words[@]}"; do name="$name-${word#-}"; done
    echo "$name.log"
}

# The report a launch writes to the app's Documents.
report_name() {
    local words
    read -r -a words <<< "$1"
    case ${words[0]} in
    -suite) echo termbench-results.json ;;
    -memory) echo "termbench-memory-${words[1]}.json" ;;
    esac
}

case $target in
sim)
    # The XCFramework's Simulator slice is arm64 only.
    build "platform=iOS Simulator,id=$destination_id" ONLY_ACTIVE_ARCH=YES
    app="$derived/Build/Products/Release-iphonesimulator/TermBench.app"
    id=$(bundle_id "$app")
    xcrun simctl bootstatus "$destination_id" -b > /dev/null
    xcrun simctl install "$destination_id" "$app"
    container=$(xcrun simctl get_app_container "$destination_id" "$id" data)
    for launch in "${launches[@]}"; do
        read -r -a arguments <<< "$launch"
        console=$(console_name "$launch")
        # simctl opens --stdout inside the Simulator, where /tmp is the device's own data/tmp; a path in the app's
        # data container is the same file on both sides. --console is not used: under it, the app's write of a long
        # line blocked in __write_nocancel. simctl launch prints "<bundle id>: <pid>".
        rm -f "$container/tmp/$console"
        launched=$(xcrun simctl launch --terminate-running-process --stdout="$container/tmp/$console" \
            "$destination_id" "$id" "${arguments[@]}")
        pid=${launched##*: }
        while kill -0 "$pid" 2>/dev/null; do sleep 2; done
        cp "$container/tmp/$console" "$out/$console"
    done
    documents="$container/Documents"
    if [ "$workload" = suite ]; then
        rm -rf "$out/screens"
        cp -R "$documents/screens" "$out/screens"
    fi
    ;;
device)
    # -jobs 7: device builds run on the owner's laptop, where builds take half its cores.
    build "generic/platform=iOS" -allowProvisioningUpdates -jobs 7
    app="$derived/Build/Products/Release-iphoneos/TermBench.app"
    id=$(bundle_id "$app")
    xcrun devicectl device install app --device "$destination_id" "$app"
    for launch in "${launches[@]}"; do
        read -r -a arguments <<< "$launch"
        # "--" ends devicectl's own options: without it, devicectl reads -suite as its short options -s -u -i -t -e.
        xcrun devicectl device process launch --console --terminate-existing --device "$destination_id" "$id" \
            -- "${arguments[@]}" | tee "$out/$(console_name "$launch")"
    done
    rm -rf "$out/Documents"
    xcrun devicectl device copy from --device "$destination_id" --domain-type appDataContainer \
        --domain-identifier "$id" --source Documents --destination "$out/Documents"
    documents="$out/Documents"
    ;;
esac

# A report from an earlier run can still sit in Documents, so a report is taken only from a launch whose console
# says it finished.
for launch in "${launches[@]}"; do
    console="$out/$(console_name "$launch")"
    grep -q '^TERMBENCH-DONE' "$console" || { echo "$launch did not finish; see $console" >&2; exit 1; }
    cp "$documents/$(report_name "$launch")" "$out/"
    echo "report: $out/$(report_name "$launch")"
done
