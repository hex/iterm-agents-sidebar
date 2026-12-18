#!/usr/bin/env python3
# ABOUTME: Turns the bench's JSON reports into the Markdown tables RESULTS.md shows, so every cell traces to a report.
# ABOUTME: Prints the metrics, parse speed by place, independent key and screen checks, and the memory runs.
"""Usage: summarize.py <termbench-results.json> [<termbench-memory-*.json> ...]"""

import json
import pathlib
import statistics
import sys
import zlib

ENGINES = ["swiftterm", "swiftterm-metal", "ghostty"]
LABELS = {"swiftterm": "SwiftTerm (Core Graphics)", "swiftterm-metal": "SwiftTerm (Metal)", "ghostty": "Ghostty"}
# Both SwiftTerm renderers run one terminal model and one key path, so their screen and key checks count once.
MODEL = {"swiftterm": "swiftterm", "swiftterm-metal": "swiftterm", "ghostty": "ghostty"}
# Reports written before KeyBytes carried chosenBy: SwiftTerm's engine sent these keys as fixed bytes of the app's.
APP_CHOSEN_BEFORE_CHOSEN_BY = {("swiftterm", k) for k in ["escape", "ctrlC", "tab", "shiftTab", "enter"]}


RECORDINGS = pathlib.Path(__file__).resolve().parent.parent / "Recordings"


def stream_bytes():
    """The bytes each heavy replay feeds: tmux's stream up to its heavy mark, and the raw seq output."""
    shell = json.loads((RECORDINGS / "shell.json").read_text())
    heavy = next(mark["offset"] for mark in shell["marks"] if mark["name"] == "heavy")
    raw = len(zlib.decompress((RECORDINGS / "heavy-raw.stream.z").read_bytes(), -15))
    return {"seq 1 200000 through tmux": heavy, "seq 1 200000 raw": raw}


def with_current_names(report):
    """Renames the metrics of reports from before this suite's names, so their rows say what they measured.

    Those reports took footprint every 15 display-link frames: a seq replay lasts fewer, so its value is the
    footprint at about the workload's start, and the streaming one is the highest of its samples. They gave
    on-screen parsing as MB/s, which for the raw stream is a few ms inside one frame; it becomes ms here."""
    sizes = stream_bytes()
    renamed = []
    for metric in report["metrics"]:
        name, unit, samples = metric["name"], metric["unit"], metric["samples"]
        stream = name.split(":")[0]
        if name.endswith(": throughput"):
            name, unit = f"{stream}: until parsed", "ms"
            samples = [sizes[stream] / (value * 1_000_000) * 1000 for value in samples]
        elif name.endswith(": until drawn"):
            name = f"{stream}: until the next frame is due"
        elif name == "Claude Code streaming, paced: peak footprint":
            name = "Claude Code streaming, paced: highest footprint, sampled every 15 frames"
        elif name.endswith(": peak footprint"):
            name = f"{stream}: footprint about the workload's start, sampled every 15 frames"
        renamed.append({**metric, "name": name, "unit": unit, "samples": samples})
    return {**report, "metrics": renamed}


def number(value):
    if value == 0:
        return "0.00"
    if abs(value) >= 100:
        return f"{value:.0f}"
    if abs(value) >= 10:
        return f"{value:.1f}"
    return f"{value:.2f}"


def spread(samples):
    return f"{number(statistics.median(samples))} ({number(min(samples))}–{number(max(samples))})"


def metrics_table(report):
    names = []
    for metric in report["metrics"]:
        if (metric["name"], metric["unit"]) not in names:
            names.append((metric["name"], metric["unit"]))
    by_key = {(m["name"], m["engine"]): m["samples"] for m in report["metrics"]}
    lines = ["| Measure | Unit | " + " | ".join(LABELS[e] for e in ENGINES) + " |",
             "|---|---|" + "---|" * len(ENGINES)]
    for name, unit in names:
        cells = [spread(by_key[(name, e)]) if (name, e) in by_key else "–" for e in ENGINES]
        lines.append(f"| {name} | {unit} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def parse_places(report):
    """Parse-only speed compared only at the same place in a round, since a round's first parse runs slower."""
    by_key = {(m["name"], m["engine"]): m["samples"] for m in report["metrics"]}
    lines = []
    # Reports from before the suite named places: each round parsed tmux's stream, then the raw one; rounds 1, 3 and
    # 5 put SwiftTerm first in each pair, rounds 2 and 4 Ghostty.
    pairs = [name for (name, engine) in by_key if engine == "ghostty" and name.endswith(": parse only")]
    for index, name in enumerate(pairs):
        swiftterm, ghostty = by_key[(name, "swiftterm")], by_key[(name, "ghostty")]
        for place, s, g in [(2 * index + 1, swiftterm[0::2], ghostty[1::2]),
                            (2 * index + 2, swiftterm[1::2], ghostty[0::2])]:
            lines.append(f"- {name}, parse {place} of the round: Ghostty {spread(g)} MB/s, SwiftTerm {spread(s)} MB/s, "
                         f"ratio of medians {statistics.median(g) / statistics.median(s):.1f}")
    for (name, engine), samples in by_key.items():
        if engine != "ghostty" or " of the round" not in name:
            continue
        swiftterm = by_key[(name, "swiftterm")]
        lines.append(f"- {name}: Ghostty {spread(samples)} MB/s, SwiftTerm {spread(swiftterm)} MB/s, "
                     f"ratio of medians {statistics.median(samples) / statistics.median(swiftterm):.1f}")
    return "\n".join(lines)


def key_checks(report):
    checked, app_chosen, mismatches, renderer_disagreements = {}, 0, [], []
    sent = {}
    for key in report["keys"]:
        model = MODEL[key["engine"]]
        chosen = key.get("chosenBy") or ("app" if (model, key["key"]) in APP_CHOSEN_BEFORE_CHOSEN_BY else "engine")
        identity = (model, key["state"], key["key"])
        if identity in sent and sent[identity] != key["sent"]:
            renderer_disagreements.append(identity)
        sent[identity] = key["sent"]
        if key["sent"] != key["xterm"]:
            mismatches.append((key["engine"], key["state"], key["key"], key["sent"], key["xterm"]))
        if chosen == "app":
            app_chosen += 1
            continue
        checked.setdefault(model, set()).add(identity)
    independent = sum(len(v) for v in checked.values())
    per_model = ", ".join(f"{m} {len(v)}" for m, v in sorted(checked.items()))
    return (f"- Key pairs: {len(report['keys'])} recorded, {app_chosen} with bytes the app fixed (no check), "
            f"{independent} independent checks ({per_model}); mismatches {len(mismatches)} {mismatches}; "
            f"renderers of one model disagreeing {len(renderer_disagreements)}")


def screen_checks(report):
    results = {}
    for item in report["correctness"]:
        identity = (MODEL[item["engine"]], item["recording"], item["mark"])
        matches = not item["comparison"]["differences"]
        results.setdefault(identity, []).append(matches)
    independent = len(results)
    passing = sum(all(v) for v in results.values())
    failing = sorted(k for k, v in results.items() if not all(v))
    return (f"- Screen checks (parser text, not pixels): {len(report['correctness'])} engine-screen pairs, "
            f"{independent} independent, {passing} of {independent} match tmux; failing {failing}")


def memory_table(paths):
    reports = sorted((json.load(open(p)) for p in paths), key=lambda r: ENGINES.index(r["engine"]))
    lines = ["| One engine per launch | Unit | " + " | ".join(LABELS[r["engine"]] for r in reports) + " |",
             "|---|---|" + "---|" * len(reports)]
    rows = [
        ("before mounting the view", "MB", lambda r: number(r["beforeMount"])),
        ("mounted, Claude Code's screen drawn", "MB", lambda r: number(r["mounted"])),
        ("streaming, 1 s samples", "MB", lambda r: spread([s[1] for s in r["streaming"]])),
        ("streaming, samples taken", "", lambda r: str(len(r["streaming"]))),
        ("after streaming", "MB", lambda r: number(r["streamingEnd"])),
        ("idle 6 s after streaming", "MB", lambda r: number(r["idle"])),
        ("streaming CPU, in-process", "% of one core", lambda r: number(r["streamingCPUPercentOfOneCore"])),
        ("streaming missed frames", "frames", lambda r: str(r["streamingMissedFrames"])),
        ("streaming time", "s", lambda r: number(r["streamingSeconds"])),
    ]
    for name, unit, cell in rows:
        lines.append(f"| {name} | {unit} | " + " | ".join(cell(r) for r in reports) + " |")
    run = reports[0]["run"]
    lines.append(f"\n{run['device']}, {run['system']}, {run['configuration']}")
    return "\n".join(lines)


def main(arguments):
    if not arguments:
        sys.exit(__doc__)
    report = with_current_names(json.load(open(arguments[0])))
    print(f"{report['device']}, {report['system']}, {report['configuration']}, {report['rounds']} rounds\n")
    print(metrics_table(report))
    print()
    print(parse_places(report) or "- Parse only: no per-place metrics in this report")
    print(key_checks(report))
    print(screen_checks(report))
    if len(arguments) > 1:
        print()
        print(memory_table(arguments[1:]))


if __name__ == "__main__":
    main(sys.argv[1:])
