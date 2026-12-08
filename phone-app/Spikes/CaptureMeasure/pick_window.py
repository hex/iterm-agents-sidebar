# ABOUTME: Chooses the scratch window once, from two windows reads around the owner opening it, and reads its frame again.
# ABOUTME: Usage: python pick_window.py new <before> <after> <marker> | frame <windows> <window id> <marker>; exits 1 on any doubt.
"""`new` prints the one window in the after read's last listing that the before read's last listing lacks, with its
title and frame, for the owner to check by sight against the window just opened; the parent keeps its id for the whole
session. It never searches by title: a window of the owner's whose title happens to hold the marker is never chosen.
`frame` prints the kept window's frame from the helper's last windows read, for capture and encode, and refuses it as
the helper does: unless that window is listed, its title holds the marker, and no other window's does.
"""
import argparse
import json

from results_dir import results_path


def last_listing(name):
    with open(results_path(name)) as source:
        reads = [line for line in map(json.loads, source) if line["kind"] == "windows"]
    if not reads:
        raise SystemExit(f"pick_window.py: {name} holds no windows read")
    return reads[-1]["windows"]


def frame_text(window):
    return ",".join(f"{value:g}" for value in window["frame"])


def new(before, after, marker):
    known = {w["windowID"] for w in last_listing(before)}
    opened = [w for w in last_listing(after) if w["windowID"] not in known]
    if len(opened) != 1:
        raise SystemExit(f"pick_window.py: {len(opened)} windows opened between the reads, windows "
                         f"{[w['windowID'] for w in opened]}; exactly one must, so read again around opening the "
                         "scratch window alone")
    window = opened[0]
    if marker not in (window["title"] or ""):
        raise SystemExit(f"pick_window.py: window {window['windowID']}, the one opened between the reads, has title "
                         f"{window['title']!r}, without {marker!r}; stop before any capture")
    print(f"window {window['windowID']}, title {window['title']!r}, at {frame_text(window)}")


def frame(name, window_id, marker):
    windows = last_listing(name)
    window = next((w for w in windows if w["windowID"] == window_id), None)
    if window is None:
        raise SystemExit(f"pick_window.py: window {window_id} is not in the last read; it was closed, so choose the "
                         "scratch window again (runbook step 4)")
    if marker not in (window["title"] or ""):
        raise SystemExit(f"pick_window.py: window {window_id}'s title {window['title']!r} does not carry {marker!r}; "
                         "stop before any capture")
    marked = [w["windowID"] for w in windows if marker in (w["title"] or "")]
    if len(marked) != 1:
        raise SystemExit(f"pick_window.py: {len(marked)} of iTerm2's windows carry {marker!r} in their title, windows "
                         f"{marked}; exactly one must")
    print(frame_text(window))


def main():
    parser = argparse.ArgumentParser()
    modes = parser.add_subparsers(dest="mode", required=True)
    choose = modes.add_parser("new")
    choose.add_argument("before")
    choose.add_argument("after")
    choose.add_argument("marker")
    again = modes.add_parser("frame")
    again.add_argument("windows")
    again.add_argument("window_id", type=int)
    again.add_argument("marker")
    args = parser.parse_args()
    if args.mode == "new":
        new(args.before, args.after, args.marker)
    else:
        frame(args.windows, args.window_id, args.marker)


if __name__ == "__main__":
    main()
