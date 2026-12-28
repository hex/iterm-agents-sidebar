# ABOUTME: Manual live check, not collected by pytest: the tabs iTerm2 shows of a tmux -CC session stay, and a
# ABOUTME: split comes back, when a phone's terminal on it opens and ends. Opens throwaway windows, closes them.
"""Run with iTerm2's own python and its cookie:

    export ITERM2_COOKIE=$(osascript -e 'tell application "iTerm2" to request cookie')
    ~/Library/Application\\ Support/iTerm2/iterm2env/versions/3.10.*/bin/python3 tests/live/phone_terminal_tabs_check.py

Starts a scratch tmux server of its own, attaches iTerm2 to it with -CC, opens and ends a phone's
terminal on two of its panes, the first beside another pane, and prints which tmux windows iTerm2 has
tabs for after each step and how many panes the tab shows and hides. Then it opens the pane
of the split that iTerm2 does not have picked, and last has iTerm2 detach under a phone. Exits 1 when a tab went,
when the phone's pane was not alone in its tab, when the split did not come back at its sizes, when iTerm2 picked its
own pane again under the phone, or when iTerm2's detach took the phone's pane or its zoom away.
The windows it opens take the keyboard focus for a moment.
"""
import asyncio
import contextlib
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


async def keeps_its_pane(app, connection, gateway, terminals, socket):
    """Whether a terminal on %3 keeps its pane while iTerm2 has %1 beside it picked, and leaves the split as it was."""
    window = tmux("display-message", "-p", "-t", "%3", "#{window_id}")
    sizes = tmux("list-panes", "-t", window, "-F", "#{pane_id} #{pane_width}")
    tab = (await own_tabs(app, connection, gateway))[window.removeprefix("@")]
    [beside] = [session for session in tab.sessions if await session.async_get_variable("tmuxWindowPane") == 1]
    await beside.async_activate(select_tab=True, order_window_front=False)
    await asyncio.sleep(1.5)
    terminal = terminals.create("pairing", "%3", socket)
    await terminal.attach()
    looks = []
    for _ in range(12):
        await asyncio.sleep(0.25)
        looks.append((await terminal.look()).name)
    await terminal.end()
    await asyncio.sleep(1.5)
    again = tmux("list-panes", "-t", window, "-F", "#{pane_id} #{pane_width}")
    print(f"%3 on the phone, %1 picked in iTerm2: {looks}; ended: panes", again.splitlines())
    return (set(looks), again) == ({"SHOWN"}, sizes)


async def stays_once_iterm2_detached(connection, gateway, terminals, socket):
    """Whether a terminal on %3 keeps its pane alone as iTerm2 detaches from the server, and sees a pick after that."""
    terminal = terminals.create("pairing", "%3", socket)
    await terminal.attach()
    await asyncio.sleep(1.5)
    await terminal.write(b"typed")
    [own] = [each for each in await iterm2.async_get_tmux_connections(connection)
             if each.owning_session is not None and each.owning_session.session_id == gateway]
    with contextlib.suppress(asyncio.TimeoutError):  # iTerm2 can be gone from the server before the answer
        await asyncio.wait_for(own.async_send_command("detach-client"), 2)
    await asyncio.sleep(1.5)
    clients = tmux("list-clients", "-F", "#{client_pid}").split()
    alone = tmux("display-message", "-p", "-t", "%3", "#{window_zoomed_flag}")
    looks = [(await terminal.look()).name]
    tmux("select-pane", "-t", "%1")
    looks.append((await terminal.look()).name)
    print(f"iTerm2 detached: the phone alone {clients == [str(terminal.pid)]}, its pane alone {alone},"
          f" looks before and after a pick {looks}")
    await terminal.end()
    return (clients, alone, looks) == ([str(terminal.pid)], "1", ["SHOWN", "ANOTHER_PICKED"])


async def main(connection):
    app = await iterm2.async_get_app(connection)
    tmux("new-session", "-d", "-s", "main", "-x", "100", "-y", "30", "cat")
    for _ in PANES[1:]:
        tmux("new-window", "-d", "-t", "main", "cat")
    tmux("split-window", "-d", "-h", "-l", "25", "-t", "%1", "cat")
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
            sizes = tmux("list-panes", "-t", window, "-F", "#{pane_id} #{pane_width}")
            shown_before = len(before[window.removeprefix("@")].sessions)
            terminal = terminals.create("pairing", pane, socket)
            await terminal.attach()
            await asyncio.sleep(1.5)
            phone_width = tmux("display-message", "-p", "-t", pane, "#{window_width}")
            tab = (await own_tabs(app, connection, gateway))[window.removeprefix("@")]
            print(f"{pane} on the phone: its tab shows {len(tab.sessions)} pane, hides {len(tab.minimized_sessions)}")
            ok = ok and (len(tab.sessions), len(tab.minimized_sessions)) == (1, shown_before - 1)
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
                again = tmux("list-panes", "-t", window, "-F", "#{pane_id} #{pane_width}")
                print(f"  its tab picked: main shows {shown} at {back} columns, panes", again.splitlines())
                ok = shown == window and back == width and again == sizes
        print("sessions:", tmux("list-sessions", "-F", "#{session_name}").split())
        print("the tabs stayed" if ok else "a tab went, or the window kept the phone's size or its one pane")
        kept = await keeps_its_pane(app, connection, gateway, terminals, socket)
        print("the phone kept its pane" if kept else "iTerm2 picked its own pane again, or the split came back changed")
        stays = await stays_once_iterm2_detached(connection, gateway, terminals, socket)
        print("the phone stayed" if stays else "iTerm2's detach took the phone's pane or its zoom away")
        return ok and kept and stays
    finally:
        subprocess.run([*TMUX, "kill-server"], capture_output=True)
        await asyncio.sleep(1.0)
        await app.async_refresh()
        left = app.get_window_by_id(opened.window_id)
        if left is not None:
            await left.async_close(force=True)


if not iterm2.run_until_complete(main):
    sys.exit(1)
