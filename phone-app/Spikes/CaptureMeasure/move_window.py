# ABOUTME: Moves or resizes the scratch window through iTerm2's API, for section 6, item 13; refuses any other window.
# ABOUTME: Usage: python move_window.py <windows read> <CGWindowID> <marker> <iTerm2 window id> --out <name> --step <s>:<x,y,w,h> ...
"""The one script here that changes iTerm2: it sets the frame of one window, the scratch window the runbook picked,
and nothing else. Each step's frame is in ScreenCaptureKit's coordinates, global points from the top left of the main
display, the coordinates `pick_window.py frame` prints; iTerm2 takes Cocoa's, from the bottom left of the main
display, so y becomes H - (y + h), H the main display's height (section 6, item 1).

Before any step it refuses unless the helper's windows read gives the marker to the CGWindowID named and to no other
window, exactly one iTerm2 window's title holds the marker and it is the iTerm2 window named, its frame converted is
the helper's frame for that CGWindowID to within half a point, and every step's frame lies wholly on the display that
window is on. Before each later step it stops unless the window is still where the script left it. Each step's line
gives the frame set, iTerm2's frame read back and the time, on the clock the helper's lines carry as `wall`.
"""
import argparse
import asyncio
import json
import time

import iterm2

from results_dir import open_new, results_path

SHORTEST_MARKER = 8
TOLERANCE = 0.5


def show(frame):
    return "[" + ", ".join(f"{value:g}" for value in frame) + "]"


def to_screen(frame, main_height):
    """iTerm2's Cocoa frame in ScreenCaptureKit's coordinates."""
    x, y, w, h = frame
    return [x, main_height - (y + h), w, h]


def to_cocoa(frame, main_height):
    """A frame in ScreenCaptureKit's coordinates as iTerm2 takes it; the conversion is its own inverse."""
    return to_screen(frame, main_height)


def contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and inner[0] + inner[2] <= outer[0] + outer[2] and inner[1] + inner[3] <= outer[1] + outer[3])


def close(a, b):
    return max(abs(p - q) for p, q in zip(a, b)) <= TOLERANCE


def main_height(read):
    mains = [display for display in read["displays"] if display["isMain"]]
    if len(mains) != 1:
        raise SystemExit(f"move_window.py: the helper's read lists {len(mains)} main displays; exactly one must")
    return mains[0]["cgBounds"][3]


def move_problem(read, iterm_windows, win_id, marker, iterm_id, targets):
    """Why the steps may not run, or None. `read` is the helper's last windows line, `iterm_windows` iTerm2's windows
    as {"id", "title", "frame"} with Cocoa frames, `targets` the steps' frames in ScreenCaptureKit's coordinates."""
    if len(marker) < SHORTEST_MARKER:
        return f"the marker '{marker}' is under {SHORTEST_MARKER} characters, too easily in another title"
    window = next((w for w in read["windows"] if w["windowID"] == win_id), None)
    if window is None:
        return f"window {win_id} is not in the helper's read; choose the scratch window again (runbook step 4)"
    if marker not in (window["title"] or ""):
        return f"window {win_id}'s title '{window['title']}' in the helper's read does not carry '{marker}'"
    marked = [w["windowID"] for w in read["windows"] if marker in (w["title"] or "")]
    if len(marked) != 1:
        return f"{len(marked)} windows in the helper's read carry '{marker}', windows {marked}; exactly one must"
    marked = [w for w in iterm_windows if marker in (w["title"] or "")]
    if len(marked) != 1:
        return (f"{len(marked)} of iTerm2's windows carry '{marker}' in their title, windows "
                f"{[w['id'] for w in marked]}; exactly one must")
    if marked[0]["id"] != iterm_id:
        return f"iTerm2 window {iterm_id} was named, but '{marker}' is in the title of iTerm2 window {marked[0]['id']}"
    now = to_screen(marked[0]["frame"], main_height(read))
    if not close(now, window["frame"]):
        return (f"iTerm2 window {iterm_id} carries '{marker}', but the helper's read gives that marker to window "
                f"{win_id} at {show(window['frame'])}, and iTerm2 window {iterm_id} is at {show(now)}")
    display = next((d for d in read["displays"] if contains(d["cgBounds"], window["frame"])), None)
    if display is None:
        return f"window {win_id} at {show(window['frame'])} is not wholly on one display"
    for target in targets:
        if not contains(display["cgBounds"], target):
            return (f"the step to {show(target)} leaves display {display['displayID']}'s {show(display['cgBounds'])}, "
                    f"where window {win_id} is")
    return None


def drift_problem(iterm_id, expected, now, step):
    """Why a later step may not run: the window is not where the script last left it."""
    if close(expected, now):
        return None
    return (f"iTerm2 window {iterm_id} is at {show(now)}, not the {show(expected)} it was left at; "
            f"stopped before step {step}")


def last_read(name):
    with open(results_path(name)) as source:
        reads = [line for line in map(json.loads, source) if line["kind"] == "windows"]
    if not reads:
        raise SystemExit(f"move_window.py: {name} holds no windows read")
    return reads[-1]


def parse_step(text):
    seconds, _, frame = text.partition(":")
    try:
        values = [float(value) for value in frame.split(",")]
        due = float(seconds)
    except ValueError:
        raise SystemExit(f"move_window.py: a step is <seconds>:<x,y,w,h>, not {text!r}")
    if len(values) != 4 or values[2] <= 0 or values[3] <= 0 or due < 0:
        raise SystemExit(f"move_window.py: a step is <seconds>:<x,y,w,h> with w and h above 0, not {text!r}")
    return due, values


def frame_list(frame):
    return [frame.origin.x, frame.origin.y, frame.size.width, frame.size.height]


async def itermed(app):
    windows = []
    for window in app.terminal_windows:
        windows.append({"id": window.window_id, "title": await window.async_get_variable("title"),
                        "frame": frame_list(await window.async_get_frame())})
    return windows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("windows")
    parser.add_argument("win_id", type=int)
    parser.add_argument("marker")
    parser.add_argument("iterm_id")
    parser.add_argument("--out", required=True)
    parser.add_argument("--step", action="append", required=True, type=parse_step)
    args = parser.parse_args()
    steps = args.step
    if [due for due, _ in steps] != sorted(due for due, _ in steps):
        raise SystemExit("move_window.py: the steps must come in order of their seconds")
    read = last_read(args.windows)
    height = main_height(read)
    out = open_new(args.out)

    def write(kind, **fields):
        out.write(json.dumps({"kind": kind, "wall": time.time(), **fields}, sort_keys=True) + "\n")
        out.flush()

    refusals = []

    async def run(connection):
        app = await iterm2.async_get_app(connection)
        problem = move_problem(read, await itermed(app), args.win_id, args.marker, args.iterm_id,
                               [frame for _, frame in steps])
        if problem:
            refusals.append(problem)
            write("end", status="refused", why=problem)
            return
        window = app.get_window_by_id(args.iterm_id)
        expected = to_screen(frame_list(await window.async_get_frame()), height)
        start = time.monotonic()
        write("start", window=args.win_id, iterm_window=args.iterm_id, frame=expected, steps=steps)
        for number, (due, target) in enumerate(steps, 1):
            await asyncio.sleep(max(0, start + due - time.monotonic()))
            now = to_screen(frame_list(await window.async_get_frame()), height)
            title = await window.async_get_variable("title")
            problem = drift_problem(args.iterm_id, expected, now, number) or (
                None if args.marker in (title or "") else
                f"iTerm2 window {args.iterm_id}'s title '{title}' no longer carries '{args.marker}'; stopped before step {number}")
            if problem:
                refusals.append(problem)
                write("end", status="refused", why=problem)
                return
            x, y, w, h = to_cocoa(target, height)
            asked = time.time()
            await window.async_set_frame(iterm2.Frame(iterm2.Point(x, y), iterm2.Size(w, h)))
            read_back = to_screen(frame_list(await window.async_get_frame()), height)
            write("step", step=number, due=due, asked=asked, target=target, read_back=read_back)
            expected = read_back
        write("end", status="ok")

    iterm2.run_until_complete(run)
    if refusals:
        raise SystemExit(f"move_window.py: {refusals[0]}")


if __name__ == "__main__":
    main()
