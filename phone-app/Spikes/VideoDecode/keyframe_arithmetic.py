# ABOUTME: Reads a measure-keyframes.sh log and prints each stream's keyframes with the arithmetic the phone video design gives from them.
# ABOUTME: Usage: python keyframe_arithmetic.py <log>; any Python 3. Arithmetic only: it measures nothing itself.
"""For each run of the log (its BITRATE line) and each stream: the target and the rate the encoder sent; the largest
regular keyframe, the first frame's aside (the keyframe forced halfway in the `forced` streams); the link that keyframe
needs to arrive within the gateway's 500 ms age bound (decision 7: bytes x 8 / 0.5 s); decision 3's worst wait on a
1 Mbit/s link for a phone that fell behind (0.5 s, then the period, which is longer than the 1.05 s the default send
buffer of 131,072 bytes takes on that link, then bytes x 8 / 1 Mbit/s; the encode left out, as decision 3 says); a
keyframe a second of that size (Open questions, 1: bytes x 8 a second); and, where the stream has them, the largest
keyframe of the kept buffer and what one every 2 s costs (decision 3: bytes x 8 / 2 s).
"""
import re
import sys

LINE = re.compile(r"^(?P<name>[a-z-]+?)(?: with a keyframe every (?P<period>\d+) s)? seed \d+ (?P<size>\d+x\d+) "
                  r"profile \d+ level \d+: (?P<rate>\d+) kbit/s \(target (?P<target>\d+)\), .*?"
                  r"keyframes at (?P<at>\[[^]]*\]) .*?keyframe bytes (?P<bytes>\[[^]]*\])"
                  r"(?:, kept-buffer keyframes every 2 s after the last frame (?P<kept>\[[^]]*\]) bytes)?")
AGE_BOUND = 0.5
LINK = 1_000_000
SEND_BUFFER_SECONDS = 131_072 * 8 / LINK


def numbers(text):
    return [int(value) for value in text.strip("[]").split(",") if value.strip()]


def main():
    run = section = None
    for line in open(sys.argv[1]):
        line = line.rstrip("\n")
        if line.startswith("BITRATE="):
            run = line
            print(f"\n# {run}")
        elif line.startswith("== "):
            section = line[3:].split(":", 1)[0]
            print(f"\n## {section}")
        elif match := LINE.match(line):
            keyframe_bytes = numbers(match["bytes"])[1:]
            largest = max(keyframe_bytes)
            period = int(match["period"]) if match["period"] else None
            fields = [f"{match['name']} {match['size']}: {match['rate']} kbit/s against {match['target']}",
                      f"regular keyframes {min(keyframe_bytes):,} to {largest:,} bytes" if period
                      else f"keyframe forced halfway {largest:,} bytes",
                      f"500 ms needs {largest * 8 / AGE_BOUND / 1e6:.2f} Mbit/s",
                      f"a keyframe a second {largest * 8 / 1e6:.2f} Mbit/s"]
            if period:
                wait = AGE_BOUND + max(period, SEND_BUFFER_SECONDS) + largest * 8 / LINK
                fields.append(f"worst wait on 1 Mbit/s {AGE_BOUND:g} + {max(period, SEND_BUFFER_SECONDS):.3g} + "
                              f"{largest * 8 / LINK:.2f} = {wait:.1f} s")
            if match["kept"]:
                kept = max(numbers(match["kept"]))
                fields.append(f"kept buffer up to {kept:,} bytes, {kept * 8 / 2 / 1000:.0f} kbit/s every 2 s")
            print("; ".join(fields))
    if run is None:
        raise SystemExit(f"keyframe_arithmetic.py: {sys.argv[1]} holds no BITRATE line; is it a measure-keyframes.sh log?")


if __name__ == "__main__":
    main()
