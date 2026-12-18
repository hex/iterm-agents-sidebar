# ABOUTME: Reads one sender run's results and prints the figures section 6, item 9 and Open questions 10 ask for, in ms and
# ABOUTME: bytes, as JSON: record-to-decode on the phone's clock, round trips, where bytes waited and what capped them, drops,
# ABOUTME: and each drop's wait for a keyframe.
import argparse
import json
from pathlib import Path

MS = 1e6


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(fraction * len(ordered)))]


def spread(values: list[float]) -> dict:
    return {"n": len(values), "min": min(values, default=None), "median": percentile(values, 0.5),
            "p90": percentile(values, 0.9), "p99": percentile(values, 0.99), "max": max(values, default=None)}


def clock_estimate(pings: list[dict]) -> dict:
    """The phone's clock minus the Mac's, from the ping with the shortest round trip: the phone stamped its pong
    somewhere inside that round trip, so the estimate is within half of it."""
    best = min(pings, key=lambda p: p["arrived"] - p["sent"])
    rtt = best["arrived"] - best["sent"]
    return {"at": best["sent"], "offset": best["phone"] - (best["sent"] + best["arrived"]) / 2, "bound": rtt / 2}


class Clock:
    """Maps the phone's ns to the Mac's: one estimate, or two interpolated over Mac time."""

    def __init__(self, estimates: list[dict]):
        self.estimates = sorted(estimates, key=lambda e: e["at"])
        self.bound = max(e["bound"] for e in self.estimates)

    def offset(self, mac_t: float) -> float:
        first, last = self.estimates[0], self.estimates[-1]
        if first is last or last["at"] == first["at"]:
            return first["offset"]
        share = (mac_t - first["at"]) / (last["at"] - first["at"])
        return first["offset"] + share * (last["offset"] - first["offset"])

    def to_mac(self, phone_t: float, near_mac_t: float) -> float:
        return phone_t - self.offset(near_mac_t)


def round_trips(pings: list[dict]) -> dict:
    return spread([(p["arrived"] - p["sent"]) / MS for p in pings])


def summarize(result: dict, rtt_runs: list[dict]) -> dict:
    if rtt_runs:
        estimates = [clock_estimate(r["pings"]) for r in rtt_runs]
        clock_source = "unthrottled round-trip runs"
    else:
        by_phase = [[p for p in result["pings"] if p["phase"] == phase] for phase in ("before", "after")]
        estimates = [clock_estimate(pings) for pings in by_phase if pings]
        clock_source = "the run's own pings"
    clock = Clock(estimates)
    units = result["units"]
    decoded = [u for u in units if "phone_decoded" in u and u["marker"] >= 0]
    record_to_decode = [(clock.to_mac(u["phone_decoded"], u["queued"]) - u["queued"]) / MS for u in decoded]
    echo_upper = [(u["echo_arrived"] - u["queued"]) / MS for u in decoded]
    decode_time = [(u["phone_decoded"] - u["phone_received"]) / MS for u in decoded]
    markers = {"read": 0, "wrong frame": 0, "corrupt": 0, "unread": 0, "decode error": 0, "not decoded (gap)": 0,
               "no echo": 0}
    names = {-1: "corrupt", -2: "unread", -3: "decode error", -4: "not decoded (gap)"}
    for u in units:
        if "taken" not in u:
            continue
        if "marker" not in u:
            markers["no echo"] += 1
        elif u["marker"] >= 0:
            markers["read" if u["marker"] == u["frame"] else "wrong frame"] += 1
        else:
            markers[names[u["marker"]]] += 1
    by_seq = {u["seq"]: u for u in units}
    waits = []
    for notice in result["notices"]:
        first = by_seq[notice["first_dropped"]]
        resumed = next((u for u in units if u["seq"] > first["seq"] and "phone_decoded" in u and u["marker"] >= 0), None)
        wait = {"first_dropped": first["seq"], "dropped_by_then": notice["dropped_by_then"],
                "notice_taken_after_first_queued_ms": (notice["taken"] - first["queued"]) / MS}
        if "phone_heard" in notice:
            wait["phone_heard_after_notice_taken_ms"] = (clock.to_mac(notice["phone_heard"], notice["taken"]) - notice["taken"]) / MS
        if resumed is not None:
            wait.update({
                "resumed_at_seq": resumed["seq"], "resumed_keyframe": resumed["keyframe"],
                "resumed_bytes": resumed["bytes"],
                "keyframe_queued_after_first_queued_ms": (resumed["queued"] - first["queued"]) / MS,
                "keyframe_queued_to_decoded_ms": (clock.to_mac(resumed["phone_decoded"], resumed["queued"]) - resumed["queued"]) / MS,
                "first_queued_to_keyframe_decoded_ms": (clock.to_mac(resumed["phone_decoded"], resumed["queued"]) - first["queued"]) / MS,
            })
        waits.append(wait)
    decode_times = sorted(clock.to_mac(u["phone_decoded"], u["queued"]) for u in decoded)
    gaps = [(b - a) / MS for a, b in zip(decode_times, decode_times[1:])]
    samples = result["samples"]

    def peak(key):
        return max((s[key] for s in samples if s[key] is not None), default=None)

    # A result with no "budget" key carries none of the in-flight cap's keys; those figures read None.
    capped = "budget" in result

    seconds = result["seconds"] or 1
    relayed = [u for u in units if "taken" in u]
    # The rate the phone got: bytes echoed over the time from the first unit taken to the last echo. The bytes taken
    # over the run's seconds overstate it on a throttled link by whatever was still in flight at the end.
    echoed = [u for u in relayed if "echo_arrived" in u]
    delivered_kbit_s = None
    if echoed:
        echo_span = (max(u["echo_arrived"] for u in echoed) - min(u["taken"] for u in relayed)) / 1e9
        delivered_kbit_s = sum(u["bytes"] for u in echoed) * 8 / echo_span / 1000
    return {
        "mode": result["mode"], "write": result["write"], "lowat_bytes": result["lowat_read"],
        "sndbuf_set": result["sndbuf_set"] if capped else None, "sndbuf_read": result["sndbuf_read"] if capped else None,
        "budget": result["budget"] if capped else None,
        "stream": {k: result["stream"][k] for k in ("name", "width", "height", "fps", "targetBitrate", "achievedBitrate")},
        "keyframe_bytes": result["keyframe_bytes"],
        "clock": {"source": clock_source, "bound_ms": clock.bound / MS,
                  "offset_change_ms": (estimates[-1]["offset"] - estimates[0]["offset"]) / MS},
        "round_trip_ms": {"run": round_trips(result["pings"]),
                          **{f"rtt_run_{i + 1}": round_trips(r["pings"]) for i, r in enumerate(rtt_runs)}},
        "record_to_decode_ms": spread(record_to_decode),
        "record_to_echo_at_mac_ms (upper bound)": spread(echo_upper),
        "phone_decode_ms": spread(decode_time),
        "longest_gap_between_decodes_ms": max(gaps, default=None),
        "markers": markers,
        "units": {"queued": len(units), "relayed": len(relayed), "dropped": len(result["dropped"]),
                  "skipped_waiting_for_keyframe": len(result["skipped"]),
                  "relayed_kbit_s": sum(u["bytes"] for u in relayed) * 8 / seconds / 1000,
                  "delivered_kbit_s": delivered_kbit_s},
        "pacing_late_max_ms": max(((u["queued"] - u["due"]) / MS for u in units), default=None),
        "bytes": {"so_sndbuf_peak": peak("so_sndbuf"), "so_sndbuf_least": min(s["so_sndbuf"] for s in samples),
                  "so_nwrite_peak": peak("so_nwrite"),
                  "unsent_peak": peak("unsent"), "unsent_least": min(s["unsent"] for s in samples),
                  "samples_with_unsent_over_so_nwrite": sum(1 for s in samples if s["unsent"] > s["so_nwrite"]),
                  "in_flight_peak": peak("in_flight"),
                  "transport_held_peak": peak("transport_held"), "queue_bytes_peak": peak("queue_bytes"),
                  "past_queue_peak": peak("past_queue") if capped else None,
                  "unacked_app_peak": peak("unacked_app") if capped else None,
                  "queue_head_age_peak_ms": (peak("queue_head_age") or 0) / MS,
                  "retransmitted_bytes": samples[-1]["retransmitted"]},
        "send_buffer_drained_after_end_ms": (result["send_buffer_drained_after_ns"] / MS
                                             if result["send_buffer_drained_after_ns"] is not None else None),
        "drops": waits,
        "worst_wait_ms": max((w["first_queued_to_keyframe_decoded_ms"] for w in waits
                              if "first_queued_to_keyframe_decoded_ms" in w), default=None),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="The figures of one link latency run.")
    parser.add_argument("result")
    parser.add_argument("--rtt", action="append", default=[], help="an unthrottled rtt run, before or after; twice for both")
    args = parser.parse_args()
    result = json.loads(Path(args.result).read_text())
    rtt_runs = [json.loads(Path(p).read_text()) for p in args.rtt]
    print(json.dumps(summarize(result, rtt_runs), indent=1))


if __name__ == "__main__":
    main()
