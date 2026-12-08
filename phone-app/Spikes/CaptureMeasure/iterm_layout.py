# ABOUTME: Reads iTerm2's windows, tabs and sessions through its Python API, read only, for section 6, item 1.
# ABOUTME: Usage: python iterm_layout.py snapshot|watch --out <results name> [--seconds N] [--title-window <id> --title-vars ...]
"""Read only: it lists, reads variables and frames, and subscribes to notifications; it sets nothing, activates nothing
and sends no text. check_capture.py holds it to that by the API calls it makes.

snapshot: the raw list_sessions hierarchy (every window's frame, and every session's frame and title, as iTerm2 sends
them), each window's frame from Window.async_get_frame, and every variable of each window, tab and session, which
iTerm2 gives for "*". A window's variables include `title`, the candidate for the title SCWindow.title lists.

watch: for --seconds, each layout notification with the hierarchy it carries, then a list_sessions call made just after
it and, window by window, whether the two match; each FocusMonitor update; a list_sessions poll every 2 s, the
daemon's POLL_SECONDS; and with --title-window, the variables --title-vars names (scope:name, scope one of window, tab
or session, the window's current tab and that tab's current session) every --title-every seconds, for compare_titles.py.

Every line carries `wall`, seconds since 1970, the clock the helper and the CPU sampler stamp theirs with. Results hold
the owner's window titles and paths: keep them out of anything committed.
"""
import argparse
import asyncio
import json
import time

import iterm2
from google.protobuf.json_format import MessageToDict

from results_dir import open_new

POLL_SECONDS = 2


class Out:
    def __init__(self, name):
        self.file = open_new(name)

    def write(self, kind, **fields):
        self.file.write(json.dumps({"kind": kind, "wall": time.time(), **fields}, sort_keys=True, default=str) + "\n")
        self.file.flush()


def frame(value):
    return [value.origin.x, value.origin.y, value.size.width, value.size.height]


async def hierarchy(connection):
    response = await iterm2.rpc.async_list_sessions(connection)
    return MessageToDict(response.list_sessions_response, preserving_proto_field_name=True)


def windows_by_id(listed):
    return {window["window_id"]: window for window in listed.get("windows", [])}


async def variables(scope):
    """Every variable in the scope with its value: iTerm2 answers "*" with all of them, keyed by name."""
    try:
        values = await scope.async_get_variable("*")
    except iterm2.rpc.RPCException as error:
        return {"error": f"* refused: {error}"}
    if not isinstance(values, dict):
        return {"error": f"* gave {type(values).__name__}, not the variables by name", "value": values}
    return values


async def snapshot(connection, out):
    out.write("list_sessions", hierarchy=await hierarchy(connection))
    app = await iterm2.async_get_app(connection)
    for window in app.terminal_windows:
        out.write("window", window_id=window.window_id, frame=frame(await window.async_get_frame()),
                  variables=await variables(window))
        for tab in window.tabs:
            out.write("tab", window_id=window.window_id, tab_id=tab.tab_id, variables=await variables(tab))
            for session in tab.sessions:
                out.write("session", window_id=window.window_id, tab_id=tab.tab_id, session_id=session.session_id,
                          variables=await variables(session))


def carried_hierarchy(notification):
    """The hierarchy a layout notification carries, in the shape list_sessions gives."""
    return MessageToDict(notification, preserving_proto_field_name=True).get("list_sessions_response", {})


def focus_fields(update):
    if update.window_changed:
        return {"what": "window_changed", "window_id": update.window_changed.window_id,
                "event": update.window_changed.event.name}
    if update.selected_tab_changed:
        return {"what": "selected_tab_changed", "tab_id": update.selected_tab_changed.tab_id}
    if update.active_session_changed:
        return {"what": "active_session_changed", "session_id": update.active_session_changed.session_id}
    if update.application_active:
        return {"what": "application_active", "active": update.application_active.application_active}
    return {"what": "none"}


def compare(carried, listed):
    """Window by window: which windows the notification's hierarchy and the list made after it disagree on."""
    a, b = windows_by_id(carried), windows_by_id(listed)
    return {
        "same": sorted(w for w in a.keys() & b.keys() if a[w] == b[w]),
        "differ": sorted(w for w in a.keys() & b.keys() if a[w] != b[w]),
        "onlyCarried": sorted(a.keys() - b.keys()),
        "onlyListed": sorted(b.keys() - a.keys()),
    }


async def watch(connection, out, seconds, title_window, title_vars, title_every):
    """Returns the failures of the run: a missing layout or focus line must mean iTerm2 sent nothing, never that the
    task that would have written it died."""
    failures = []

    async def on_layout(connection, notification):
        arrived = time.time()
        # The package runs each notification as a task of its own and drops what it raises; record it instead.
        try:
            carried = carried_hierarchy(notification)
            listed = await hierarchy(connection)
            out.write("layout", arrived=arrived, carried=carried, listed=listed, comparison=compare(carried, listed))
        except Exception as error:
            failures.append(f"layout notification at {arrived}: {error!r}")
            out.write("error", where="layout", arrived=arrived, error=repr(error))

    async def focus():
        async with iterm2.FocusMonitor(connection) as monitor:
            while True:
                out.write("focus", **focus_fields(await monitor.async_get_next_update()))

    async def poll():
        while True:
            out.write("poll", hierarchy=await hierarchy(connection))
            await asyncio.sleep(POLL_SECONDS)

    async def titles(app):
        # One line a read, stamped when its answer came: reads made one after another do not share a time, and a
        # read of a window, tab or session iTerm2 no longer lists is a line saying so, not a gap.
        while True:
            window = app.get_window_by_id(title_window)
            tab = window.current_tab if window else None
            session = tab.current_session if tab else None
            scopes = {"window": window, "tab": tab, "session": session}
            for spec in title_vars:
                scope, name = spec.split(":", 1)
                if scopes[scope] is None:
                    out.write("title", window_id=title_window, spec=spec, missing=scope)
                    continue
                asked = time.time()
                value = await scopes[scope].async_get_variable(name)
                out.write("title", window_id=title_window, spec=spec, asked=asked, value=value)
            await asyncio.sleep(title_every)

    token = await iterm2.notifications.async_subscribe_to_layout_change_notification(connection, on_layout)
    app = await iterm2.async_get_app(connection)
    tasks = [asyncio.ensure_future(focus()), asyncio.ensure_future(poll())]
    if title_window:
        tasks.append(asyncio.ensure_future(titles(app)))
    await asyncio.sleep(seconds)
    for task in tasks:
        if task.done() and not task.cancelled() and task.exception():
            failures.append(f"{task.get_coro().__name__} stopped: {task.exception()!r}")
        task.cancel()
    await iterm2.notifications.async_unsubscribe(connection, token)
    return failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["snapshot", "watch"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--seconds", type=float)
    parser.add_argument("--title-window")
    parser.add_argument("--title-vars", default="")
    parser.add_argument("--title-every", type=float, default=0.1)
    args = parser.parse_args()
    title_vars = [spec for spec in args.title_vars.split(",") if spec]
    if args.mode == "watch" and not args.seconds:
        parser.error("watch needs --seconds")
    if bool(args.title_window) != bool(title_vars):
        parser.error("--title-window and --title-vars go together")
    for spec in title_vars:
        if spec.split(":", 1)[0] not in ("window", "tab", "session") or ":" not in spec:
            parser.error(f"--title-vars takes scope:name, scope window, tab or session, not {spec!r}")
    out = Out(args.out)
    out.write("start", mode=args.mode, seconds=args.seconds, title_window=args.title_window, title_vars=title_vars)

    failures = []

    async def run(connection):
        if args.mode == "snapshot":
            await snapshot(connection, out)
        else:
            failures.extend(await watch(connection, out, args.seconds, args.title_window, title_vars, args.title_every))
        out.write("end", status="error" if failures else "ok", failures=failures)

    iterm2.run_until_complete(run)
    if failures:
        raise SystemExit(f"iterm_layout.py: {len(failures)} failures, the first {failures[0]}")


if __name__ == "__main__":
    main()
