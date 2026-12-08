# ABOUTME: Counts, exactly, which pictures mixing two frames' markers still read as a valid frame index.
# ABOUTME: Mirrors the generator's marker (Generator/Sources/main.swift, Marker) and the app's check (markerCheck).
"""Usage: python marker_model.py [frames] [max distance]

A marker is 10 index blocks and 26 check blocks, the check being the low 26 bits
of the first SplitMix64 output seeded with the index. A picture decoded against a
wrong reference can show each block from either of two frames. Such a mix reads
as a valid index c only if every block of c's marker equals one of the two
frames' blocks, so for each pair of frames it is enough to test every c the 10
index bits allow, with no sampling.
"""
import statistics
import sys

INDEX_BITS = 10
CHECK_BITS = 26
MASK64 = (1 << 64) - 1


def check(index):
    state = (index + 0x9E3779B97F4A7C15) & MASK64
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return (z ^ (z >> 31)) & ((1 << CHECK_BITS) - 1)


def code(index):
    return index | check(index) << INDEX_BITS


def valid_mixes(a, b):
    """Every index other than a and b whose whole marker is a block-by-block mix of a's and b's."""
    first, second = code(a), code(b)
    same = ~(first ^ second)
    return [c for c in range(1 << INDEX_BITS) if c not in (a, b) and (code(c) ^ first) & same == 0]


def main():
    frames = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    distance = int(sys.argv[2]) if len(sys.argv) > 2 else 30
    changes = [bin(check(i) ^ check(i + 1)).count("1") for i in range(frames - 1)]
    print(f"check blocks changing between consecutive frames 0..{frames - 1}: "
          f"{min(changes)} to {max(changes)}, median {statistics.median(changes)}")
    pairs = admitting = mixes = inside = 0
    for a in range(frames):
        for b in range(a + 1, min(frames, a + distance + 1)):
            pairs += 1
            found = valid_mixes(a, b)
            if found:
                admitting += 1
                mixes += len(found)
                inside += sum(c < frames for c in found)
    print(f"pairs up to {distance} apart: {pairs}; pairs with a valid mix: {admitting}; "
          f"valid mixes: {mixes}, of which {inside} name a frame below {frames}")
    lost = [(b, c) for b in range(101, 300) for c in valid_mixes(99, b)]
    print(f"reference 99 against frames 101 to 299: {len(lost)} valid mixes {lost}")


if __name__ == "__main__":
    main()
