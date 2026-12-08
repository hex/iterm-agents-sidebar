#!/bin/bash
# ABOUTME: Builds libghostty-vt's XCFramework (macOS, iOS device, iOS Simulator) from Ghostty's vt-1.0.2 tag.
# ABOUTME: Puts it at Vendor/ghostty-vt.xcframework, where Package.swift's GhosttyVt target expects it.
set -euo pipefail

tag=vt-1.0.2
commit=573c4a21e02311ae87844af26b6a7a179f82858e
zig_wanted=0.17

bench=$(cd "$(dirname "$0")" && pwd)
work=${TERM_BENCH_WORK:?set TERM_BENCH_WORK to a scratch folder for the clone and the Zig cache}
mkdir -p "$work"

zig_version=$(zig version)
case "$zig_version" in
    "$zig_wanted".*) ;;
    *) echo "libghostty-vt $tag needs Zig $zig_wanted.x; zig version says $zig_version" >&2; exit 1 ;;
esac

if [ ! -d "$work/ghostty" ]; then
    git clone --depth 1 --branch "$tag" https://github.com/ghostty-org/ghostty "$work/ghostty"
fi
actual=$(git -C "$work/ghostty" rev-parse HEAD)
if [ "$actual" != "$commit" ]; then
    echo "$work/ghostty is at $actual, not $tag's $commit" >&2
    exit 1
fi

# -Demit-lib-vt: a git checkout builds the Ghostty app unless told to build the library (PACKAGING-LIBGHOSTTY.md).
(cd "$work/ghostty" && ZIG_GLOBAL_CACHE_DIR="$work/zig-cache" nice -n 10 zig build \
    -Demit-lib-vt -Demit-xcframework=true -Doptimize=ReleaseFast --prefix "$work/ghostty-out")

rm -rf "$bench/Vendor/ghostty-vt.xcframework"
mkdir -p "$bench/Vendor"
cp -R "$work/ghostty-out/lib/ghostty-vt.xcframework" "$bench/Vendor/"
echo "built $bench/Vendor/ghostty-vt.xcframework from $tag ($commit)"
