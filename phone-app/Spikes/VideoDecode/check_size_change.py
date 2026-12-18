# ABOUTME: Checks a stream whose size changes mid-stream from its bytes alone: each frame's size, the keyframes, the SPS.
# ABOUTME: Usage: python check_size_change.py <stream.h264> [frame] [before] [after]; exits 1 naming each mismatch.
"""Defaults: the change at frame 300, from 1600x1000 to 1180x738 (the generator's pane-switch).

Frame sizes and keyframes come from ffprobe, which decodes the stream; the SPS
are read from the Annex B bytes directly, so the check trusts nothing the
generator wrote about the stream.
"""
import json
import subprocess
import sys


def frames(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
         "-show_entries", "frame=key_frame,width,height", "-of", "json", path],
        check=True, capture_output=True, text=True).stdout
    return [(f["width"], f["height"], f["key_frame"] == 1) for f in json.loads(out)["frames"]]


def sequence_parameter_sets(path):
    data = open(path, "rb").read()
    starts = []
    i = 0
    while i + 2 < len(data):
        if data[i] == 0 and data[i + 1] == 0 and data[i + 2] == 1:
            starts.append(i + 3)
            i += 3
        else:
            i += 1
    units = []
    for n, start in enumerate(starts):
        end = starts[n + 1] - 3 if n + 1 < len(starts) else len(data)
        while end > start and data[end - 1] == 0:
            end -= 1
        units.append(data[start:end])
    return [unit for unit in units if unit[0] & 0x1F == 7]


def main():
    path = sys.argv[1]
    at = int(sys.argv[2]) if len(sys.argv) > 2 else 300
    before = tuple(map(int, (sys.argv[3] if len(sys.argv) > 3 else "1600x1000").split("x")))
    after = tuple(map(int, (sys.argv[4] if len(sys.argv) > 4 else "1180x738").split("x")))
    problems = []
    decoded = frames(path)
    if len(decoded) <= at:
        problems.append(f"{len(decoded)} frames decoded, none at or after frame {at}")
    wrong = [(n, (w, h)) for n, (w, h, _) in enumerate(decoded) if (w, h) != (before if n < at else after)]
    if wrong:
        problems.append(f"{len(wrong)} frames of the wrong size, the first {wrong[:3]}")
    keyframes = [n for n, (_, _, key) in enumerate(decoded) if key]
    if keyframes != [0, at]:
        problems.append(f"keyframes at {keyframes}, expected [0, {at}]")
    sets = sequence_parameter_sets(path)
    if len(sets) != 2 or sets[0] == sets[1]:
        problems.append(f"{len(sets)} SPS, {len(set(sets))} distinct; expected 2 that differ")
    for problem in problems:
        print(f"FAIL {path}: {problem}")
    if problems:
        sys.exit(1)
    print(f"OK {path}: {len(decoded)} frames, {before[0]}x{before[1]} to {at - 1}, "
          f"{after[0]}x{after[1]} from {at}, keyframes {keyframes}, 2 different SPS")


if __name__ == "__main__":
    main()
