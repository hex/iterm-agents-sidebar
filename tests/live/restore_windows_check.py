# ABOUTME: Manual live check, not collected by pytest: Restore against the running daemon and a real iTerm2.
# ABOUTME: Files an offer of two scratch windows whose session ids never existed, restores it, reads the split trees back.
"""Run with iTerm2's own python and its cookie, while the daemon runs this checkout:

    export ITERM2_COOKIE=$(osascript -e 'tell application "iTerm2" to request cookie')
    ~/.config/iterm2/AppSupport/uv/venvs/3.10/bin/python tests/live/restore_windows_check.py

It creates closed-layout.json in the daemon's status folder only where no file is, an exclusive create, and stops
when one is there: that file is a real offer. The offer names session ids no iTerm2 session has and directories under a scratch folder. One of
those directories is removed before the restore, and one pane names a Claude conversation that has no transcript,
so the answer must name both panes as shells and no pane gets anything typed. It posts /closed-windows/restore with
the token from endpoint.json, which it never prints, naming its own offer by layout.identity, so the daemon refuses it
should any other offer stand. Then it compares each restored window's split tree and each
pane's directory with the saved ones, and checks that a second Restore is refused. It closes only the windows whose
ids the restore answer names, the ones Restore made; any other new window stays open and is printed. It removes its
scratch folder, and exits non-zero when a check fails, when it stops before restoring, or when it crashes. The windows
open in the default profile with its command turned off, so each pane starts a login shell even when that command attaches tmux.
"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import AppKit
import iterm2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

import layout  # noqa: E402
import sidebar  # noqa: E402
from layout import Layout, Pane, Split, Window  # noqa: E402

OFFER = Path(sidebar.STATUS_DIR) / layout.OFFER_FILE
failures = []
#: Set once main reaches its summary, so a run that ended any other way exits non-zero.
finished = []


def expect(what, seen, wanted):
    ok = seen == wanted
    print(f"{'PASS' if ok else 'FAIL'} {what}: {seen!r}" + ("" if ok else f" != {wanted!r}"), flush=True)
    if not ok:
        failures.append(what)


def restore(named):
    """POST /closed-windows/restore of the offer whose layout.identity is `named` to the running daemon -> (status,
    answer)."""
    where = json.loads(sidebar.ENDPOINT_FILE.read_text(encoding="utf-8"))
    request = urllib.request.Request(
        f"http://127.0.0.1:{where['port']}/closed-windows/restore?token={where['token']}",
        data=json.dumps({"offer": named}).encode(), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=120) as answer:
            return answer.status, json.loads(answer.read())
    except urllib.error.HTTPError as refused:
        return refused.code, json.loads(refused.read())


def saved_shape(node):
    if isinstance(node, Pane):
        return "pane"
    return ("|" if node.vertical else "-", [saved_shape(child) for child in node.children])


def live_shape(item):
    if isinstance(item, iterm2.session.Splitter):
        children = [live_shape(child) for child in item.children]
        return children[0] if len(children) == 1 else ("|" if item.vertical else "-", children)
    return "pane"


def leaves(item):
    if isinstance(item, iterm2.session.Splitter):
        return [session for child in item.children for session in leaves(child)]
    return [item]


def file_fixture(saved):
    """Create OFFER holding `saved`, only where no file is: a real offer filed at any moment before is never
    overwritten. -> its bytes, or None when a file is there."""
    data = json.dumps(layout.serialise(saved)).encode()
    try:
        descriptor = os.open(OFFER, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return None
    with os.fdopen(descriptor, "wb") as out:
        out.write(data)
    return data


async def main(connection):
    app = await iterm2.async_get_app(connection)
    before = {window.window_id for window in app.terminal_windows}
    # Resolved: the shells report /private/var, where TMPDIR says /var.
    scratch = Path(tempfile.mkdtemp(prefix="restore-check-")).resolve()
    a, b, c, gone = (scratch / name for name in ("a", "b", "c", "gone"))
    for folder in (a, b, c, gone):
        folder.mkdir()
    gone.rmdir()
    ids = iter(f"restore-check-{uuid.uuid4()}" for _ in range(20))

    def pane(path, provider=None, conversation=None, columns=50, rows=14):
        return Pane(next(ids), str(path), provider, conversation, columns, rows)

    # The scratch windows open on the screen named by RESTORE_CHECK_SCREEN, the main screen when unset, so a
    # virtual screen keeps them off the displays in use.
    wanted_screen = os.environ.get("RESTORE_CHECK_SCREEN")
    screens = [screen for screen in AppKit.NSScreen.screens()
               if wanted_screen is None or screen.localizedName() == wanted_screen]
    if not screens:
        raise SystemExit(f"no screen named {wanted_screen!r}")
    target = screens[0].frame() if wanted_screen else AppKit.NSScreen.mainScreen().frame()
    x, y = target.origin.x + 80, target.origin.y + 80
    first = Window((x, y, 900.0, 560.0), (
        Split(True, (pane(a), Split(False, (pane(b), pane(c, "claude", str(uuid.uuid4())))))),
        pane(gone)))
    second = Window((x + 60, y + 60, 900.0, 560.0), (
        Split(False, (Split(True, (pane(a), pane(b))), Split(True, (pane(c), pane(a))))),))
    saved = Layout(0.0, (first, second))
    data = file_fixture(saved)
    if data is None:
        print(f"STOP: {OFFER} exists, a real offer; restore or dismiss it in the panel first", flush=True)
        failures.append("a real offer is filed")
        shutil.rmtree(scratch, ignore_errors=True)
        return
    # The ids of the windows Restore made, from its own answer: the only windows this run closes.
    made_ids = []
    try:
        status, answer = await asyncio.to_thread(restore, layout.identity(saved))
        if isinstance(answer.get("window_ids"), list):
            made_ids = [window_id for window_id in answer["window_ids"] if isinstance(window_id, str)]
        expect("Restore answers 200", status, 200)
        expect("what Restore did", {key: value for key, value in answer.items() if key != "window_ids"}, {
            "ok": True, "windows": 2, "panes": 8, "resumed": 0, "stopped": None,
            "shells": [{"path": str(c), "reason": "its conversation saved no transcript"},
                       {"path": str(gone), "reason": "its directory is gone"}]})
        expect("Restore names the 2 windows it made", len(set(made_ids)), 2)
        expect("the offer file is gone", OFFER.exists(), False)
        await asyncio.sleep(2.0)
        await app.async_refresh()
        restored = [window for window in app.terminal_windows if window.window_id in made_ids]
        checked = []
        for window_saved in saved.windows:
            wanted = [saved_shape(tab) for tab in window_saved.tabs]
            match = next((window for window in restored if window not in checked
                          and [live_shape(tab.root) for tab in window.tabs] == wanted), None)
            expect(f"a window split as saved: {wanted}", match is not None, True)
            if match is None:
                continue
            checked.append(match)
            paths = []
            for tab in match.tabs:
                for session in leaves(tab.root):
                    paths.append(await session.async_get_variable("path"))
            expect(f"each pane's directory, {wanted}",
                   paths, [kept.path if kept.path != str(gone) else str(Path.home())
                           for tab in window_saved.tabs for kept in layout.panes(tab)])
            frame = await match.async_get_frame()
            seen = (frame.origin.x, frame.origin.y, frame.size.width, frame.size.height)
            near = all(abs(got - want) <= 40 for got, want in zip(seen, window_saved.frame))
            print(f"{'PASS' if near else 'FAIL'} frame within 40 points of {window_saved.frame}: {seen}", flush=True)
            if not near:
                failures.append("frame")
        status, answer = await asyncio.to_thread(restore, layout.identity(saved))
        expect("a second Restore is refused", (status, answer),
               (409, {"error": "nothing to restore: the windows were restored or dismissed"}))
    finally:
        await app.async_refresh()
        for window in app.terminal_windows:
            # Never one open before the run, whatever the answer names.
            if window.window_id in made_ids and window.window_id not in before:
                await window.async_close(force=True)
        others = [window.window_id for window in app.terminal_windows
                  if window.window_id not in before and window.window_id not in made_ids]
        if others:
            print(f"left open, not named by the restore answer: {others}", flush=True)
        if OFFER.exists() and OFFER.read_bytes() == data:
            OFFER.unlink()
        shutil.rmtree(scratch, ignore_errors=True)
    print("FAILED: " + ", ".join(failures) if failures else "ALL PASS", flush=True)
    finished.append(True)


iterm2.run_until_complete(main)
sys.exit(1 if failures or not finished else 0)
