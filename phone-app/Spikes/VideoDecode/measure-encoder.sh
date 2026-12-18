#!/bin/bash
# ABOUTME: Measures the encoder for section 6, items 6 and 10, of the phone video design, from generated text with no capture.
# ABOUTME: Usage: measure-encoder.sh <name>; writes into results/<name>, made new, every stream and one decoded flood frame per setting.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
[ $# -eq 1 ] || { echo "usage: measure-encoder.sh <name>" >&2; exit 2; }
# The script deletes nothing: it writes only into the folder it makes here, which mkdir refuses to make over anything
# already at that path. A name of letters, digits, dots, dashes and underscores, other than . and .., keeps it inside
# results, and leaves ffmpeg no % to read as a pattern. The letters are listed, not a range, so no locale widens them.
refuse() {
  echo "measure-encoder.sh: the output folder must be a new name for a folder in $here/results, of letters, digits, dots, dashes and underscores, not '$1'" >&2
  exit 2
}
allowed=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-
case "$1" in ''|.|..|*[!$allowed]*) refuse "$1";; esac
command -v ffmpeg > /dev/null || { echo "measure-encoder.sh needs ffmpeg to decode the PNG frames" >&2; exit 1; }
command -v jq > /dev/null || { echo "measure-encoder.sh needs jq to read the manifests" >&2; exit 1; }
out="$here/results/$1"
mkdir "$out" || refuse "$1"
build="${GENERATOR_BUILD:-$here/Generator/.build}"
swift build -c release --package-path "$here/Generator" --scratch-path "$build"
bin="$(swift build -c release --package-path "$here/Generator" --scratch-path "$build" --show-bin-path)/generate-streams"
mkdir "$out/frames"
echo "commit $(git -C "$here" rev-parse --short HEAD)"
date -u
uptime
sysctl -n machdep.cpu.brand_string

# One decoded flood frame per stream and setting. The generator draws flood page index*7 mod 24, so every index
# that is 5 mod 24 shows page 11: the frame saved is the last such frame the encoder sent before the halfway
# keyframe, found by its position in the manifest, since a frame the encoder dropped leaves a gap in the indices.
# Page 11 is the same text only within one size and frame rate: the generator draws a stream's flood pages after a
# third as many lines of text as the stream has frames.
flood_frame() { # folder, stream, frame rate, label
  local position index
  read -r position index < <(jq -r --argjson half "$(($3 * 5))" \
    '.frames | to_entries | map(select(.value.index < $half and .value.index % 24 == 5)) | last | "\(.key) \(.value.index)"' "$1/$2.json")
  ffmpeg -hide_banner -loglevel error -y -i "$1/$2.h264" -vf "select=eq(n\,$position)" -fps_mode passthrough -frames:v 1 \
    -update 1 "$out/frames/$2-$4.png"
  echo "frame: $2 $4: index $index (position $position) saved as frames/$2-$4.png"
}

# Each slice's QP, 26 + pic_init_qp_minus26 + slice_qp_delta, from ffmpeg's header trace: what limits a stream's size
# once the encoder can lower the quality no further (H.264's highest QP is 51).
slice_qp() { # folder, stream, label
  ffmpeg -hide_banner -i "$1/$2.h264" -c copy -bsf:v trace_headers -f null - 2>&1 | awk -v name="$2 $3" '
    /pic_init_qp_minus26/ { init = $NF }
    /slice_qp_delta/ { count[26 + init + $NF]++ }
    END { printf "qp: %s:", name; for (qp = 0; qp <= 51; qp++) if (qp in count) printf " %d=%d", qp, count[qp]; print "" }'
}

# Item 6: a flood of new text, 10 s, at 30 fps with no limit and under DataRateLimits at 2, 1.5 and 1.25 times the
# target, and at 15 fps, the frame rate lowered for the whole stream, with no limit and at 1.5 times the target.
flood_run() { # label, frame rate, then any further settings
  local label="$1" fps="$2"
  shift 2
  echo "== flood $label: FPS=$fps SECONDS=10 SIZES=pane-phone,pane,pane-tall WORKLOADS=flood $*"
  env FPS="$fps" SECONDS=10 SIZES=pane-phone,pane,pane-tall WORKLOADS=flood "$@" "$bin" "$out/$label" | grep -v '^hardware'
  for stream in pane-phone-flood pane-flood pane-tall-flood; do
    flood_frame "$out/$label" "$stream" "$fps" "$label"
    slice_qp "$out/$label" "$stream" "$label"
  done
}
flood_run 30fps 30
flood_run 30fps-limit2 30 RATE_LIMIT_FACTOR=2
flood_run 30fps-limit1.5 30 RATE_LIMIT_FACTOR=1.5
flood_run 30fps-limit1.25 30 RATE_LIMIT_FACTOR=1.25
flood_run 15fps 15
flood_run 15fps-limit1.5 15 RATE_LIMIT_FACTOR=1.5

# Item 10: keyframes at the 2 s period, 30 fps, 30 s, at the phone-sized pane and both bounds of decision 4, each
# followed by ten keyframes of the buffer kept on the still pane, 2 s apart.
echo "== keyframes: FPS=30 SECONDS=30 KEYFRAME_PERIOD=2 STILL_KEYFRAMES=10 SIZES=pane-phone,pane-tall,pane-wide WORKLOADS=idle,stream"
env FPS=30 SECONDS=30 KEYFRAME_PERIOD=2 STILL_KEYFRAMES=10 SIZES=pane-phone,pane-tall,pane-wide WORKLOADS=idle,stream \
  "$bin" "$out/keyframes" | grep -v '^hardware'
uptime
echo "output: $out"
