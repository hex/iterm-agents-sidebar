# ABOUTME: Manual live check, not collected by pytest: the tabs iTerm2 shows of a tmux -CC session stay
# ABOUTME: when a phone's terminal on that session opens and ends. Opens throwaway windows, closes them.
"""Run with iTerm2's own python and its cookie:

    export ITERM2_COOKIE=$(osascript -e 'tell application "iTerm2" to request cookie')
    ~/Library/Application\\ Support/iTerm2/iterm2env/versions/3.10.*/bin/python3 tests/live/phone_terminal_tabs_check.py

Starts a scratch tmux server of its own, attaches iTerm2 to it with -CC, opens and ends a phone's
terminal on two of its panes, and prints which tmux windows iTerm2 has tabs for after each step.
Exits 1 when a tab went. The windows it opens take the keyboard focus for a moment.
"""
import asyncio
import os
import secrets
import subprocess
import sys

import iterm2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import phone_terminal

SERVER = "phone-tabs-" + secrets.token_hex(4)
TMUX = [phone_terminal.tmux_command()[0], "-L", SERVER, "-f", "/dev/null"]
PANES = ["%0", "%1", "%2"]


def tmux(*args):
    return subprocess.run([*TMUX, *args], capture_output=True, text=True, timeout=10, check=True).stdout.strip()


async def own_tabs(app, connection, gateway):
    """{tmux window id: its tab} for the tabs of the tmux connection session `gateway` holds; none until it is up.
    iTerm2 may bury that session once it connects, and its window goes then."""
    await app.async_refresh()
    ids = {each.connection_id for each in await iterm2.async_get_tmux_connections(connection)
           if each.owning_session is not None and each.owning_session.session_id == gateway}
    return {tab.tmux_window_id: tab for window in app.windows for tab in window.tabs
            if tab.tmux_connection_id in ids and tab.tmux_window_id not in (None, "-1")}


async def main(connection):
    app = await iterm2.async_get_app(connection)
    tmux("new-session", "-d", "-s", "main", "-x", "100", "-y", "30", "cat")
    for _ in PANES[1:]:
        tmux("new-window", "-d", "-t", "main", "cat")
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_use_custom_command("Yes")
    profile.set_command(" ".join([*TMUX, "-CC", "attach-session", "-t", "main"]))
    opened = await iterm2.Window.async_create(connection, profile_customizations=profile)
    gateway = opened.tabs[0].sessions[0].session_id
    try:
        for _ in range(50):
            await asyncio.sleep(0.2)
            before = await own_tabs(app, connection, gateway)
            if len(before) == len(PANES):
                break
        print("tabs:", sorted(before))
        assert len(before) == len(PANES), "iTerm2 never showed the three windows"
        terminals = phone_terminal.Terminals(phone_terminal.tmux_command())
        socket = tmux("display-message", "-p", "#{socket_path}")
        ok = True
        for pane in PANES[1:]:
            window, width = tmux("display-message", "-p", "-t", pane, "#{window_id} #{window_width}").split()
            terminal = terminals.create("pairing", pane, socket)
            await terminal.attach()
            await asyncio.sleep(1.5)
            phone_width = tmux("display-message", "-p", "-t", pane, "#{window_width}")
            await terminal.end()
            await asyncio.sleep(1.5)
            after = await own_tabs(app, connection, gateway)
            named = tmux("display-message", "-p", "-t", pane, "#{session_name}")
            print(f"{pane}: {width} columns, {phone_width} on the phone; ended: tabs", sorted(after), "session", named)
            ok = ok and after.keys() == before.keys() and named == "main"
            if ok:
                await after[window.removeprefix("@")].async_activate(order_window_front=False)
                await asyncio.sleep(1.5)
                shown, back = tmux("display-message", "-p", "-t", "main:", "#{window_id} #{window_width}").split()
                print(f"  its tab picked: main shows {shown} at {back} columns")
                ok = shown == window and back == width
        print("sessions:", tmux("list-sessions", "-F", "#{session_name}").split())
        print("the tabs stayed" if ok else "a tab went, or the window kept the phone's size")
        return ok
    finally:
        subprocess.run([*TMUX, "kill-server"], capture_output=True)
        await asyncio.sleep(1.0)
        await app.async_refresh()
        left = app.get_window_by_id(opened.window_id)
        if left is not None:
            await left.async_close(force=True)


if not iterm2.run_until_complete(main):
    sys.exit(1)
