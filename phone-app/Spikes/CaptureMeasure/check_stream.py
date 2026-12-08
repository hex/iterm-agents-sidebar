# ABOUTME: Checks a stream the helper wrote, and its mp4, against its manifest, from the bytes and ffprobe's decode alone.
# ABOUTME: Usage: python check_stream.py <stream path without extension> [--corners-green]; exits 1 naming each mismatch.
"""What it checks, each a way the encode path can go wrong without a crash:

- the manifest's frames tile the file: offsets from 0, each where the last ended, the last ending at the file's end;
- each frame starts with a 4-byte start code, a keyframe with its SPS and PPS, any other frame with neither;
- ffprobe decodes exactly the manifest's frames, each keyframe where the manifest says, each at the manifest's size,
  with no B-frame, in the High profile, at even sizes;
- every keyframe was forced by the helper (reason start or tick) and every changed frame (reason frame) is not one,
  so VideoToolbox inserted no keyframe of its own and dropped no forced one;
- the hardware encoder was in use;
- `<stream>.mp4` holds the same frames at the manifest's times: each packet as far after the first as its frame's
  `time` is after the first frame's, and each changed frame's packet has its Annex B length, so a player shows each
  picture for as long as the capture held it;
- the manifest's times against anchors outside its frame list: none at or after the interval's `seconds`, and each
  tick within 20 ms of a whole multiple of `keyframeSeconds`, when it was due;
- with --corners-green, a pixel 4 pixels in from each corner of every decoded frame is green: the synthetic source
  paints the pane green and the rest magenta, so a crop taken from the wrong place shows magenta.
"""
import json
import subprocess
import sys


def ffprobe(path, entries, section):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", section, "-show_entries", entries,
                          "-of", "json", path], check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def nal_types(unit):
    types = []
    i = 0
    while i + 4 <= len(unit):
        if unit[i:i + 4] == b"\0\0\0\1":
            types.append(unit[i + 4] & 0x1F)
            i += 4
        else:
            i += 1
    return types


def corner_problems(path, width, height):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         check=True, capture_output=True).stdout
    size = width * height * 3
    problems = []
    for n in range(len(raw) // size):
        frame = raw[n * size:(n + 1) * size]
        for x, y in ((4, 4), (width - 5, 4), (4, height - 5), (width - 5, height - 5)):
            r, g, b = frame[(y * width + x) * 3:(y * width + x) * 3 + 3]
            if not (g > 150 and r < 100 and b < 100):
                problems.append(f"frame {n} pixel ({x}, {y}) is rgb({r}, {g}, {b}), not green")
    return problems


def movie_problems(stem, manifest):
    try:
        packets = ffprobe(stem + ".mp4", "packet=pts_time,size,flags", "-show_packets")["packets"]
    except subprocess.CalledProcessError as error:
        return [f"ffprobe could not read {stem}.mp4: {error.stderr.strip()}"]
    frames = manifest["frames"]
    if len(packets) != len(frames):
        return [f"the mp4 holds {len(packets)} packets, the manifest lists {len(frames)}"]
    problems = []
    first_packet, first_frame = float(packets[0]["pts_time"]), frames[0]["time"]
    for position, (packet, frame) in enumerate(zip(packets, frames)):
        after, due = float(packet["pts_time"]) - first_packet, frame["time"] - first_frame
        # ffprobe prints times to the microsecond; the helper stamps at 1/90,000 s.
        if abs(after - due) > 2e-5:
            problems.append(f"packet {position} {after:.6f} s after the first, the manifest's frame {due:.6f} s")
        if not frame["keyframe"] and int(packet["size"]) != frame["length"]:
            problems.append(f"packet {position} is {packet['size']} bytes, the manifest's frame {frame['length']}")
    return problems


# How late a tick's timer may fire after it was due; a tick pushed by a frame's slot is 33 ms late at 30 fps.
TICK_LATENESS = 0.02


def interval_problems(manifest):
    """Frames at or after the interval's end, and ticks away from when they were due."""
    times = [frame["time"] for frame in manifest["frames"]]
    problems = [f"frame {n} at {time:.3f} s, at or after the interval's end at {manifest['seconds']:g} s"
                for n, time in enumerate(times) if time >= manifest["seconds"]]
    for n, (time, reason) in enumerate(zip(times, manifest["reasons"])):
        if reason == "tick":
            due = round(time / manifest["keyframeSeconds"]) * manifest["keyframeSeconds"]
            if abs(time - due) > TICK_LATENESS:
                problems.append(f"tick {n} at {time:.3f} s, {1000 * (time - due):.0f} ms from its {due:g} s")
    return problems


def check(stem, corners):
    manifest = json.load(open(stem + ".json"))
    data = open(stem + ".h264", "rb").read()
    frames = manifest["frames"]
    problems = []
    end = 0
    for position, frame in enumerate(frames):
        if frame["offset"] != end:
            problems.append(f"frame {position} starts at {frame['offset']}, the last ended at {end}")
        end = frame["offset"] + frame["length"]
        unit = data[frame["offset"]:end]
        if unit[:4] != b"\0\0\0\1":
            problems.append(f"frame {position} does not start with a 4-byte start code")
        types = nal_types(unit)
        if frame["keyframe"] and types[:2] != [7, 8]:
            problems.append(f"keyframe {position} starts with NAL types {types[:3]}, not SPS and PPS")
        if not frame["keyframe"] and (7 in types or 8 in types):
            problems.append(f"frame {position} is not a keyframe but carries parameter sets {types}")
    if end != len(data):
        problems.append(f"the manifest's frames end at {end}, the file at {len(data)}")
    decoded = ffprobe(stem + ".h264", "frame=key_frame,width,height,pict_type", "-show_frames")["frames"]
    if len(decoded) != len(frames):
        problems.append(f"ffprobe decoded {len(decoded)} frames, the manifest lists {len(frames)}")
    flags = [f["key_frame"] == 1 for f in decoded]
    if flags != [f["keyframe"] for f in frames][:len(flags)]:
        problems.append(f"keyframes at {[n for n, k in enumerate(flags) if k]}, the manifest's at "
                        f"{[n for n, f in enumerate(frames) if f['keyframe']]}")
    sizes = {(f["width"], f["height"]) for f in decoded}
    if sizes != {(manifest["width"], manifest["height"])}:
        problems.append(f"decoded sizes {sorted(sizes)}, the manifest's {manifest['width']}x{manifest['height']}")
    if manifest["width"] % 2 or manifest["height"] % 2:
        problems.append(f"{manifest['width']}x{manifest['height']} is not even on both sides")
    if any(f["pict_type"] == "B" for f in decoded):
        problems.append("a B-frame, which the encoder's no-reordering setting forbids")
    stream = ffprobe(stem + ".h264", "stream=profile,has_b_frames", "-show_streams")["streams"][0]
    if stream["profile"] != "High" or stream["has_b_frames"] != 0:
        problems.append(f"profile {stream['profile']} with has_b_frames {stream['has_b_frames']}, not High with none")
    reasons = manifest["reasons"]
    if reasons[:1] != ["start"] or "start" in reasons[1:]:
        problems.append(f"reasons start {reasons[:2]}; only the first frame is the start")
    wrong = [(n, r, f["keyframe"]) for n, (r, f) in enumerate(zip(reasons, frames)) if (r in ("start", "tick")) != f["keyframe"]]
    if wrong:
        problems.append(f"{len(wrong)} frames whose reason and keyframe flag disagree, the first {wrong[:3]}")
    found = movie_problems(stem, manifest)
    if found:
        problems.append(f"{len(found)} mp4 mismatches, the first {found[:2]}")
    found = interval_problems(manifest)
    if found:
        problems.append(f"{len(found)} frames outside the interval or ticks off their time: {found}")
    if not manifest["usingHardwareEncoder"]:
        problems.append("the hardware encoder was not in use")
    if corners:
        found = corner_problems(stem + ".h264", manifest["width"], manifest["height"])
        if found:
            problems.append(f"{len(found)} corner pixels not green, the first {found[:2]}")
    return manifest, problems


def main():
    stem = sys.argv[1]
    manifest, problems = check(stem, "--corners-green" in sys.argv[2:])
    for problem in problems:
        print(f"FAIL {stem}: {problem}")
    if problems:
        sys.exit(1)
    keyframes = [n for n, f in enumerate(manifest["frames"]) if f["keyframe"]]
    print(f"OK {stem}: {len(manifest['frames'])} frames at {manifest['width']}x{manifest['height']}, keyframes at "
          f"positions {keyframes} ({[manifest['reasons'][n] for n in keyframes]}), {manifest['achievedBitrate'] // 1000} kbit/s")


if __name__ == "__main__":
    main()
