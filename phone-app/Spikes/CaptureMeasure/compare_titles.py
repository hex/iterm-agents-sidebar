# ABOUTME: Section 6, item 1: how often a title variable read from iTerm2 differs from SCWindow.title read 0.1, 1 and 2 s later.
# ABOUTME: Usage: python compare_titles.py <iterm_layout watch name> <helper windows name> <CGWindowID> [--tolerance s] [--pairs name].
"""Joins the two files on `wall`, the clock both stamp. Each `title` line of iterm_layout.py's watch is one variable
read, stamped when its answer came. For each read and lag, the pair is the first helper `windows` read at or after the
read's time plus the lag, and only if it came within the lag plus --tolerance (default 0.15 s; the helper reads every
0.1 s): a later one is counted late, never as a pair, so a "1 s" figure holds only pairs from 1 to 1.15 s. A pair's
real lag is kept; the line gives their range, and --pairs writes each pair. An absent title on either side, both
absent, and a helper read that does not list the window are counted apart from same and differ.
"""
import argparse
import bisect
import json

from results_dir import open_new, results_path

LAGS = (0.1, 1.0, 2.0)
OUTCOMES = ("same", "differ", "both absent", "absent in iTerm2 only", "absent in SCWindow.title only", "window not listed")


def lines(name, kind):
    with open(results_path(name)) as source:
        return [line for line in map(json.loads, source) if line["kind"] == kind]


def outcome(read, listing, window_id):
    window = next((w for w in listing["windows"] if w["windowID"] == window_id), None)
    if window is None:
        return "window not listed"
    # A read of a window iTerm2 no longer lists has no value; it counts as absent on iTerm2's side.
    ours = None if "missing" in read else read["value"]
    theirs = window["title"]
    if ours is None and theirs is None:
        return "both absent"
    if ours is None:
        return "absent in iTerm2 only"
    if theirs is None:
        return "absent in SCWindow.title only"
    return "same" if ours == theirs else "differ"


def compare(reads, listings, window_id, tolerance):
    """Counts by variable and lag, and every pair with its real lag."""
    walls = [listing["wall"] for listing in listings]
    counts = {}
    pairs = []
    for read in reads:
        for lag in LAGS:
            tally = counts.setdefault((read["spec"], lag), {"outcomes": dict.fromkeys(OUTCOMES, 0), "late": 0,
                                                            "none after": 0, "lags": []})
            at = bisect.bisect_left(walls, read["wall"] + lag)
            if at == len(listings):
                tally["none after"] += 1
                continue
            real = listings[at]["wall"] - read["wall"]
            if real > lag + tolerance:
                tally["late"] += 1
                continue
            found = outcome(read, listings[at], window_id)
            tally["outcomes"][found] += 1
            tally["lags"].append(real)
            pairs.append({"spec": read["spec"], "lag": lag, "realLag": real, "readWall": read["wall"],
                          "helperWall": listings[at]["wall"], "outcome": found})
    return counts, pairs


def report(counts, tolerance):
    out = []
    for (spec, lag), tally in sorted(counts.items()):
        found = ", ".join(f"{tally['outcomes'][name]} {name}" for name in OUTCOMES)
        lags = tally["lags"]
        spread = f"lag of the {len(lags)} pairs {min(lags):.2f} to {max(lags):.2f} s" if lags else "no pairs"
        out.append(f"{spec} against SCWindow.title {lag:g} s later: {found}; {tally['late']} with no helper read within "
                   f"{lag + tolerance:g} s, {tally['none after']} with no helper read after; {spread}")
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("titles")
    parser.add_argument("windows")
    parser.add_argument("window_id", type=int)
    parser.add_argument("--tolerance", type=float, default=0.15)
    parser.add_argument("--pairs")
    args = parser.parse_args()
    reads = lines(args.titles, "title")
    listings = lines(args.windows, "windows")
    if not reads or not listings:
        raise SystemExit(f"nothing to join: {len(reads)} title reads, {len(listings)} helper reads")
    counts, pairs = compare(reads, listings, args.window_id, args.tolerance)
    if args.pairs:
        with open_new(args.pairs) as out:
            out.writelines(json.dumps(pair, sort_keys=True) + "\n" for pair in pairs)
    print("\n".join(report(counts, args.tolerance)))


if __name__ == "__main__":
    main()
