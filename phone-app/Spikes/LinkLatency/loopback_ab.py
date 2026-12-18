# ABOUTME: Runs the sender's write arms on loopback against check_loopback's slow receiver (60 KB/s, 8 s) and writes
# ABOUTME: results/loopback-<label>-<arm>.json and .summary.json: where the backlog sits with each arm. Usage: loopback_ab.py <scratch folder> <label> [arm ...].
import json
import pathlib
import sys
import tempfile

import check_loopback as c
import summarize as s

GATED = ["--write", "gated", "--lowat", "16384"]
ARMS = {"drain-off": ["--lowat", "0"], "drain-on": ["--lowat", "16384"], "gated-on": GATED,
        "sndbuf": [*GATED, "--sndbuf", "32768"], "budget": [*GATED, "--budget", "32768"],
        "budget-128k": [*GATED, "--budget", "131072"]}
#: The bytes each unit's message adds to its access unit: the message head and the unit head.
OVERHEAD = c.sender.MESSAGE_HEAD.size + c.sender.UNIT_HEAD.size
scratch, label, *chosen = sys.argv[1:]
for name in chosen or ARMS:
    work = pathlib.Path(tempfile.mkdtemp(dir=scratch))
    result, *_ = c.run_sender(work, *ARMS[name], seconds=8, rate=60_000)
    base = pathlib.Path("results") / f"loopback-{label}-{name}"
    if base.with_suffix(".json").exists():
        raise SystemExit(f"{base}.json exists; pick another label")
    figures = s.summarize(result, [])
    base.with_suffix(".json").write_text(json.dumps(result) + "\n")
    base.with_suffix(".summary.json").write_text(json.dumps(figures, indent=1) + "\n")
    relayed = [u for u in result["units"] if "taken" in u]
    # A unit whose write left more in asyncio's transport than its own message: earlier units were still there.
    stacked = sum(1 for u in relayed if u["transport_held"] > u["bytes"] + OVERHEAD)
    b = figures["bytes"]
    print(name, json.dumps({"relayed": len(relayed), "dropped": figures["units"]["dropped"], "stacked_in_transport": stacked,
                            "longest_gap_ms": figures["longest_gap_between_decodes_ms"], "p99_ms": figures["record_to_decode_ms"]["p99"],
                            "worst_wait_ms": figures["worst_wait_ms"], "sndbuf_read": figures["sndbuf_read"],
                            "so_sndbuf_least": b["so_sndbuf_least"], "so_sndbuf_peak": b["so_sndbuf_peak"],
                            "unsent_peak": b["unsent_peak"], "in_flight_peak": b["in_flight_peak"],
                            "transport_held_peak": b["transport_held_peak"], "past_queue_peak": b["past_queue_peak"],
                            "unacked_app_peak": b["unacked_app_peak"]}), flush=True)
