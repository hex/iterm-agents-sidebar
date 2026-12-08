# ABOUTME: Samples the CPU of one capture's path once a second: the helper by the pid its start record gives, VTEncoderXPCService
# ABOUTME: and WindowServer; summarises the helper's capture interval against a baseline. Usage: README, step 11.
"""Section 6, item 4. Start it a few seconds before the helper: `cpu_sampler.py --helper <helper results name> --out
<name>`. Each second it reads the helper's results file, takes the helper's pid from its start record (never from a
process search, which would find any other helper running), and its interval from the `interval_start` and
`interval_end` lines, the moment startCapture returned to the end of the last second. It finds VTEncoderXPCService and
WindowServer with `pgrep -x` (never -f or -l, which would read command lines) and reads each pid's total CPU time with
`ps -o cputime=`; a pid's share of a core is the change over the wall time between two samples, and a pid first seen
has no share yet. It stops one sample after the helper's end line.

The summary counts only samples wholly inside the interval, and WindowServer's samples wholly before it as its
baseline; WindowServer's figures are medians, so another app's busy second moves neither. An encoder service is the
helper's only when exactly one ran in the interval, a pid seen once included, and the sampler saw it absent before the
helper started: with more, the share is "shared, not attributable", and with one
already running, or no sample before the helper, the path's total is not summed. content-cost makes no encoder, so its
total is the helper and WindowServer alone. Lines carry `wall`, seconds since 1970, the clock the
helper stamps its lines with.
"""
import argparse
import json
import statistics
import subprocess
import time

from results_dir import open_new, results_path

HELPER = "CaptureMeasure"
ENCODER = "VTEncoderXPCService"
WINDOW_SERVER = "WindowServer"


def cputime_seconds(text):
    """ps's cputime: [days-][hours:]minutes:seconds.fraction, with minutes not capped at 59 on macOS."""
    days, _, clock = text.strip().rpartition("-")
    parts = [float(part) for part in clock.split(":")]
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + part
    return seconds + (int(days) * 86400 if days else 0)


def pids(name):
    found = subprocess.run(["pgrep", "-x", name], capture_output=True, text=True)
    if found.returncode not in (0, 1):
        raise RuntimeError(f"pgrep -x {name} exited {found.returncode}: {found.stderr.strip()}")
    return [int(pid) for pid in found.stdout.split()]


def cputimes(all_pids):
    if not all_pids:
        return {}
    # ps exits 1 when a listed pid has gone, and lists the others.
    out = subprocess.run(["ps", "-o", "pid=,cputime=", "-p", ",".join(map(str, all_pids))], capture_output=True, text=True)
    times = {}
    for line in out.stdout.splitlines():
        pid, cputime = line.split()
        times[int(pid)] = cputime_seconds(cputime)
    return times


def helper_state(name):
    """The helper's pid, mode, interval and whether it has ended, from its results file so far."""
    state = {"pid": None, "mode": None, "started": None, "start": None, "end": None, "ended": False}
    path = results_path(name)
    if not path.exists():
        return state
    with open(path) as source:
        for text in source:
            if not text.endswith("\n"):
                break
            line = json.loads(text)
            if line["kind"] == "start":
                state["pid"] = line["pid"]
                state["mode"] = line["mode"]
                state["started"] = line["wall"]
            elif line["kind"] == "interval_start":
                state["start"] = line["wall"]
            elif line["kind"] == "interval_end":
                state["end"] = line["wall"]
            elif line["kind"] == "end":
                state["ended"] = True
    return state


def mean(values):
    return sum(values) / len(values) if values else None


def median(values):
    return statistics.median(values) if values else None


def summarize(lines, interval, helper_pid, mode):
    """The helper, its encoder service and WindowServer over the interval, from the sampler's sample lines. `mode` is the
    helper's: content-cost makes no encoder, so no encoder service's CPU is its."""
    start, end = interval["start"], interval["end"]
    every = [line for line in lines if line["kind"] == "sample"]
    samples = [line for line in every if line["since"] is not None]

    def inside(name):
        return [s for s in samples if s["name"] == name and s["since"] >= start and s["wall"] <= end]

    def known(chosen):
        return [s["percent"] for s in chosen if s["percent"] is not None]

    helper = inside(HELPER)
    helper_summary = {"pid": helper_pid, "samples": len(known(helper)), "intervalMean": mean(known(helper))}

    # WindowServer serves every app, and one app's busy second reads 70% or more beside the 1 to 8% of a quiet screen,
    # so its figures are medians, which such a second does not move; the helper's and its encoder's are means.
    server = inside(WINDOW_SERVER)
    baseline = known([s for s in samples if s["name"] == WINDOW_SERVER and s["wall"] <= start])
    server_summary = {"baselineSamples": len(baseline), "baselineMedian": median(baseline), "samples": len(known(server)),
                      "intervalMedian": median(known(server))}
    server_summary["overBaseline"] = (server_summary["intervalMedian"] - server_summary["baselineMedian"]
                                      if baseline and known(server) else None)
    unsummed = None in (helper_summary["intervalMean"], server_summary["overBaseline"])

    if mode == "content-cost":
        encoder = {"status": "not counted: content-cost makes no encoder"}
        if unsummed:
            total, path = None, "not summed: no helper sample in the interval, or no WindowServer baseline"
        else:
            total = helper_summary["intervalMean"] + server_summary["overBaseline"]
            path = "the helper, and WindowServer over its baseline; content-cost makes no encoder"
        return {"interval": interval, HELPER: helper_summary, ENCODER: encoder,
                WINDOW_SERVER: server_summary, "pathPercent": total, "path": path}

    # A service ran in the interval if any sample line overlapping it lists its pid, one first seen there, with no share
    # yet, included; and it ran before the helper if a sample line before the helper's start lists it.
    overlapping = [s for s in every if s["name"] == ENCODER and s["wall"] >= start and (s["since"] is None or s["since"] < end)]
    encoder_pids = sorted({p["pid"] for s in overlapping for p in s["pids"]})
    sampled_before = any(s["wall"] < interval["helperStarted"] for s in every)
    before = {p["pid"] for s in every if s["name"] == ENCODER and s["wall"] < interval["helperStarted"] for p in s["pids"]}
    encoders = inside(ENCODER)
    if not encoder_pids:
        encoder = {"status": "absent", "samples": 0}
    elif len(encoder_pids) > 1:
        encoder = {"status": "shared, not attributable", "pids": encoder_pids, "samples": len(known(encoders)),
                   "intervalMean": mean(known(encoders))}
    else:
        encoder = {"status": "one service", "pid": encoder_pids[0],
                   "runningBeforeHelper": encoder_pids[0] in before if sampled_before else None,
                   "samples": len(known(encoders)), "intervalMean": mean(known(encoders))}

    if encoder["status"] == "absent":
        total, path = None, f"not summed: no {ENCODER} ran in the interval"
    elif encoder["status"] != "one service":
        total, path = None, (f"not summed: {len(encoder_pids)} {ENCODER} processes ran in the interval, so the helper's "
                             "share of them is unknown")
    elif not sampled_before:
        total, path = None, (f"not summed: the sampler has no sample from before the helper started, so whether a "
                             f"{ENCODER} was already running is unknown")
    elif encoder["runningBeforeHelper"]:
        total, path = None, (f"not summed: {ENCODER} {encoder_pids[0]} ran before the helper started, so its CPU may "
                             "be another process's")
    elif unsummed:
        total, path = None, "not summed: no helper sample in the interval, or no WindowServer baseline"
    else:
        total = helper_summary["intervalMean"] + encoder["intervalMean"] + server_summary["overBaseline"]
        path = "the helper, its encoder service, and WindowServer over its baseline"
    return {"interval": interval, HELPER: helper_summary, ENCODER: encoder,
            WINDOW_SERVER: server_summary, "pathPercent": total, "path": path}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--helper", required=True, help="the helper's results name, which run.sh is given")
    parser.add_argument("--out", required=True)
    parser.add_argument("--timeout", type=int, default=900, help="seconds to wait for the helper's end line")
    args = parser.parse_args()
    previous = {}
    lines = []
    with open_new(args.out) as out:
        def write(kind, wall=None, **fields):
            line = {"kind": kind, "wall": time.time() if wall is None else wall, **fields}
            lines.append(line)
            out.write(json.dumps(line, sort_keys=True) + "\n")
            out.flush()

        write("start", helper=args.helper)
        start = time.monotonic()
        since = None
        ended_at = None
        checked = None
        for sample in range(args.timeout + 1):
            delay = start + sample - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            state = helper_state(args.helper)
            # Checked once, when the start record first names it: the helper runs for its whole interval after that.
            if state["pid"] is not None and state["pid"] != checked:
                if state["pid"] not in pids(HELPER):
                    raise SystemExit(f"pid {state['pid']} from {args.helper}'s start record is not a running {HELPER}")
                checked = state["pid"]
            by_name = {ENCODER: pids(ENCODER), WINDOW_SERVER: pids(WINDOW_SERVER),
                       HELPER: [state["pid"]] if state["pid"] is not None else []}
            wall = time.time()
            now = time.monotonic()
            times = cputimes(sorted({pid for found in by_name.values() for pid in found}))
            current = {}
            for name, found in by_name.items():
                entries = []
                for pid in found:
                    if pid not in times:
                        entries.append({"pid": pid, "gone": True, "percent": None})
                        continue
                    current[pid] = (now, times[pid])
                    share = None
                    if pid in previous:
                        then, cpu = previous[pid]
                        share = (times[pid] - cpu) / (now - then) * 100
                    entries.append({"pid": pid, "cpuSeconds": times[pid], "percent": share})
                known = [entry["percent"] for entry in entries if entry["percent"] is not None]
                write("sample", wall=wall, sample=sample, name=name, since=since, pids=entries,
                      percent=sum(known) if known else None, absent=not found)
            previous = current
            since = wall
            if state["ended"]:
                if ended_at is not None:
                    break
                ended_at = sample
        else:
            write("end", status="error", why=f"no end line in {args.helper} within {args.timeout} s")
            raise SystemExit(f"cpu_sampler.py: no end line in {args.helper} within {args.timeout} s")
        state = helper_state(args.helper)
        if state["start"] is None or state["end"] is None:
            write("end", status="error", why=f"{args.helper} has no interval_start and interval_end lines")
            raise SystemExit(f"cpu_sampler.py: {args.helper} has no interval_start and interval_end lines")
        summary = summarize(lines, {"start": state["start"], "end": state["end"], "helperStarted": state["started"]},
                            state["pid"], state["mode"])
        write("end", status="ok", summary=summary)
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
