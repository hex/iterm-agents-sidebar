# ABOUTME: Runs TerminalUITests on one Simulator against a test Mac whose agent card sits in a pane of a scratch tmux server,
# ABOUTME: and reads that pane with capture-pane to check exactly the bytes the key bar and the composer typed.
"""Usage: python phone-app/UITests/terminal_e2e.py <derived data> <log folder> <screenshot folder>

The app and its UI tests must be built for testing into <derived data> first, with signing on. The run reuses
panel_actions_e2e.py's machinery: one Simulator created and booted, the wait for the Mac's load to settle, the daemon's
page server and link in this process, the real gateway at this Mac's LAN address, and the pairing. It starts its own
tmux server (its own -L name, under a TMUX_TMPDIR of its own, never this Mac's server) whose first pane prints each read
of its input in hex and turns bracketed paste (mode 2004) on or off when the run signals it, and whose second pane runs cat. The test opens the
terminal on the first pane, taps Shift-Tab on the key bar, sends "hello world" from the composer, then the two lines "one"
and "two" once with the pane's bracketed paste on and once with it off, sends a photo from the composer's camera, steps
to the shell's pane with the next key and types into it, stays on it while the agent's card goes and comes back, steps
back, reads why the terminal closed once the run picks a pane beside the agent's, opens it again and types Shift-Tab,
and leaves, then opens the terminal of a shell's card on a second pane, which must offer no camera; the run checks the pane
read exactly
ESC [ Z, then "hello world" and CR, then the two lines inside ESC [ 200 ~ and ESC [ 201 ~ with one CR after them, then
the two lines bare, each break and the end a CR; that the photo's path went as one stroke to the card's iTerm2 pane,
not the tmux pane; that the pane picked beside it read nothing; that the tmux client takes the size the app shows; and
that leaving ends the client at once. It shoots the terminal light and dark, and closed by the pick, into
<screenshot folder>. Everything the run makes goes
when it ends; <log folder> keeps the listeners' starts and stops, the load every 15 s, the xcodebuild, gateway and
daemon logs and the pane's last screen."""
import asyncio
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from panel_actions_e2e import (FRAME, Listeners, Panes, booted, isolated, load_settled, mac_up, new_simulator,  # noqa: E402
                               pairing_link, photo_folders, photo_in_library, photo_typed, run_ui_test, sample_load,
                               stand_in_mac, taken_down, watch_row)

import pytest  # noqa: E402

import gateway_process  # noqa: E402
import sidebar  # noqa: E402
from e2e_teardown import kill_tmux_server  # noqa: E402
from gateway_peer import TOKEN, until  # noqa: E402
from gateway_process import spare_home  # noqa: E402
from stand_in_agent import agent_on_a_terminal  # noqa: E402
from test_gateway_e2e import turned_on  # noqa: E402
from test_phone_terminal import CLEAN_ENV, Server  # noqa: E402

PYTHON = sys.executable
#: The pane's program: its input raw, each read written back as one line of hex, after a line saying it is ready.
#: SIGUSR1 has it ask for bracketed paste (ESC [ ? 2004 h) and SIGUSR2 end that (ESC [ ? 2004 l), each followed by
#: a line the screen shows, so the run sees that tmux has read the switch.
PRINTER = ("import os, signal, tty\n"
           "tty.setraw(0)\n"
           "signal.signal(signal.SIGUSR1, lambda *_: os.write(1, b'\\x1b[?2004h<on>\\r\\n'))\n"
           "signal.signal(signal.SIGUSR2, lambda *_: os.write(1, b'\\x1b[?2004l<off>\\r\\n'))\n"
           "os.write(1, b'ready\\r\\n')\n"
           "while data := os.read(0, 4096):\n"
           "    os.write(1, data.hex().encode() + b'\\r\\n')\n")
#: What the pane must read: the key bar's Shift-Tab, then the composer's line and Enter.
SHIFT_TAB = "1b5b5a"
LINE = "hello world\r".encode().hex()
#: The composer's two lines, "one" and "two", as the pane must read them. With its bracketed paste on: ESC [ 200 ~, the
#: lines with their break a CR, ESC [ 201 ~, then the one Enter. With it off: the lines bare, the break and the end
#: each an Enter, because tmux takes the brackets the app sent away.
PASTED = "1b5b3230307e" + "one\rtwo".encode().hex() + "1b5b3230317e" + "0d"
BARE = "one\rtwo\r".encode().hex()
ON, OFF = "<on>", "<off>"


def staged(fixture, socket, tty):
    """The fixture frame with two cards, in the Simulator's appearance: an agent in pane %0 of the scratch server at
    `socket`, whose iTerm2 pane is the terminal `tty`, and a shell in the server's pane %1."""
    frame = copy.deepcopy(fixture)
    frame["groups"] = [{"name": "AGENTS", "rows": [{
        "depth": 0, "label": "term-e2e", "position": "t1", "remote": None, "session_id": "s-term", "tab_id": "t1",
        "window_id": "w1", "state": "idle", "idle_since": int(time.time()) - 60, "model": "Opus 5",
        "link_refusal": "linking is off in Settings", "tmux_pane": "%0", "tmux_socket": socket, "tty": tty}]},
        {"name": "SESSIONS", "rows": [{
            "depth": 0, "label": "shell-e2e", "position": "t2", "remote": None, "session_id": "s-shell",
            "tab_id": "t2", "window_id": "w1", "link_refusal": "linking is off in Settings", "tmux_pane": "%1",
            "tmux_socket": socket}]}]
    # No terminal colour of the Mac's: the panel follows the Simulator's own appearance, light or dark, for the shots.
    frame["terminal_background"] = None
    return frame


def typed(tmux):
    """What the pane has read since it said it was ready, as hex, its reads joined, with <on> and <off> where it
    switched bracketed paste. Read from the pane's whole history with wrapped lines joined, so neither the phone's
    narrower window nor a full screen loses a read."""
    screen = [line for line in tmux.run("capture-pane", "-p", "-J", "-S", "-", "-t", "%0").splitlines() if line]
    assert screen and screen[0] == "ready", f"the pane shows {screen}"
    return "".join(screen[1:])


async def pane_reads(tmux, expected, seconds=10):
    """Waits until the pane has read exactly `expected`; fails naming what it read."""
    try:
        await until(lambda: typed(tmux) == expected, seconds)
    except (TimeoutError, AssertionError):
        raise AssertionError(f"the pane read {typed(tmux)!r}, not {expected!r}") from None


def shoot(udid, path):
    subprocess.run(["xcrun", "simctl", "io", udid, "screenshot", str(path)], check=True, capture_output=True,
                   timeout=60)


#: The steps the UI test asks the host for, in its order.
STEPS = ("link", "attached", "key", "typed", "paste-on", "pasted", "paste-off", "bare", "photo", "typed-next",
         "agent-gone", "agent-back", "another-picked", "closed", "key-again", "left", "shell")


async def take_steps(env, tmux, steps, shots, listeners, done):
    """Takes each step the UI test asks for: the pairing link, then a look at the pane after each thing it types."""
    for name in STEPS:
        while not (steps / name).exists():
            await asyncio.sleep(0.1)
        written = ""
        if name == "link":
            await turned_on(env)
            written = await pairing_link(env)
            listeners.say(f"gateway listening at {env.address}:{env.panel} and {env.address}:{env.pairing}: its QR read")
        elif name == "attached":
            await until(lambda: len(tmux.clients()) == 1, 10)
            [env.client] = tmux.clients()
            await pane_reads(tmux, "")
        elif name == "key":
            await pane_reads(tmux, SHIFT_TAB)
        elif name == "typed":
            await pane_reads(tmux, SHIFT_TAB + LINE)
            shown = (steps / "size.txt").read_text()
            match = re.fullmatch(r"(\d+) columns by (\d+) rows", shown)
            assert match, f"the app shows the size {shown!r}"
            size = (int(match[1]), int(match[2]))
            await until(lambda: tmux.clients().get(env.client, ())[3:] == size, 10)
            for scheme in ("light", "dark"):
                subprocess.run(["xcrun", "simctl", "ui", env.udid, "appearance", scheme], check=True, timeout=60)
                await asyncio.sleep(3)
                shoot(env.udid, shots / f"terminal-{scheme}.png")
            subprocess.run(["xcrun", "simctl", "ui", env.udid, "appearance", "light"], check=True, timeout=60)
        elif name == "paste-on":
            # The line after the switch is on the pane's screen only once tmux has read the switch before it.
            os.kill(env.pane_pid, signal.SIGUSR1)
            await pane_reads(tmux, SHIFT_TAB + LINE + ON)
        elif name == "pasted":
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED)
        elif name == "paste-off":
            os.kill(env.pane_pid, signal.SIGUSR2)
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED + OFF)
        elif name == "bare":
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED + OFF + BARE)
        elif name == "photo":
            # The photo's path goes to the card's iTerm2 pane, never to the terminal's tmux pane.
            assert done == [photo_typed(done, "s-term")], f"the daemon did {done} to the stand-in panes"
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED + OFF + BARE)
        elif name == "typed-next":
            # cat's terminal echoes the line and cat writes it again; the agent's pane reads none of it.
            await until(lambda: tmux.screen("%1") == ["to the shell", "to the shell"], 10)
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED + OFF + BARE)
        elif name in ("agent-gone", "agent-back"):
            groups = env.groups if name == "agent-back" else [group for group in env.groups if group["name"] != "AGENTS"]
            env.bridge.latest["groups"] = groups
            env.server.broadcast(sidebar.sse_frame(env.bridge.latest))
        elif name == "another-picked":
            await until(lambda: [client[2] for client in tmux.clients().values()] == ["%0"], 10)
            # Without -d tmux goes to the pane it makes, as a split on the Mac does.
            env.beside = tmux.run("split-window", "-t", "%0", "-P", "-F", "#{pane_id}", "/bin/cat").strip()
        elif name == "closed":
            await until(lambda: tmux.clients() == {}, 10)
            shoot(env.udid, shots / "terminal-another-picked.png")
        elif name == "key-again":
            await pane_reads(tmux, SHIFT_TAB + LINE + ON + PASTED + OFF + BARE + SHIFT_TAB)
            assert tmux.screen(env.beside) == [], f"the pane beside shows {tmux.screen(env.beside)}"
        elif name == "left":
            # The close goes at once, so the client ends now, not when the gateway's 35 s without a pong run out.
            await until(lambda: tmux.clients() == {}, 25)
        elif name == "shell":
            # The shell's terminal came and went with no photo sent.
            await until(lambda: tmux.clients() == {}, 25)
            assert done == [photo_typed(done, "s-term")], f"the daemon did {done} to the stand-in panes"
        env.taken.append(name)
        (steps / f"{name}.done").write_text(written)


async def main(derived, logs, shots):
    logs.mkdir(parents=True, exist_ok=True)
    shots.mkdir(parents=True, exist_ok=True)
    listeners = Listeners(logs / "listeners.log")
    done = []
    with (pytest.MonkeyPatch.context() as patch, spare_home() as home,
          agent_on_a_terminal(False) as (agent_pid, agent_tty)):
        folder = Path(tempfile.mkdtemp(prefix="term-e2e-"))
        # A Unix socket's path has about 104 bytes, so the scratch server's folder sits directly under /private/tmp.
        tmux_folder = Path(tempfile.mkdtemp(prefix="te-", dir="/private/tmp"))
        isolated(patch, folder)
        photo_folders(patch, home)
        tmux = Server(env={**CLEAN_ENV, "TMUX_TMPDIR": str(tmux_folder), "HOME": str(home)})
        # The gateway's tmux reaches only the socket the row names; its default server, under this folder, runs none.
        started = gateway_process.Gateway
        patch.setattr(gateway_process, "Gateway", lambda home, argv, env=None, stdout=None: started(
            home, argv, {**(env or {}), "TMUX_TMPDIR": str(tmux_folder)}, stdout))
        env = stand_in_mac(patch, home, folder)
        app = sidebar.Sidebar(TOKEN, env.page, lambda: bridge.frame(),
                              lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text,
                                                                                              asker)),
                              settings_path=env.settings,
                              photo_fn=lambda session_id, name, asker, **options: bridge.type_photo(session_id, name, asker, **options))
        env.app, env.server = app, sidebar.Server(app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        bridge.rows = []
        env.sampling = asyncio.ensure_future(sample_load(logs / "load.log"))

        def kill_tmux():
            pid = kill_tmux_server(tmux)
            listeners.say(f"tmux server {tmux.name} killed (pid {pid})" if pid is not None
                          else f"tmux server {tmux.name}: none ran to kill")

        try:
            tmux.run("new-session", "-d", "-s", "main", "-x", "120", "-y", "40", PYTHON, "-I", "-c", PRINTER)
            tmux.run("new-window", "-d", "-t", "main", "/bin/cat")
            listeners.say(f"tmux server {tmux.name} started under {tmux_folder}")
            socket = tmux.run("display-message", "-p", "#{socket_path}").strip()
            env.pane_pid = int(tmux.run("display-message", "-p", "-t", "%0", "#{pane_pid}"))
            frame = staged(json.loads(FRAME.read_text()), socket, agent_tty)
            bridge.app = Panes(frame, done, agent_pid)
            bridge.latest = frame
            env.groups = frame["groups"]
            env.udid = new_simulator(listeners, name="terminal-ui-e2e")
            await booted(env.udid)
            listeners.say(f"simulator {env.udid} booted")
            await load_settled(listeners)
            await photo_in_library(env.udid, folder, listeners)
            await mac_up(env, listeners)
            watching = asyncio.ensure_future(watch_row(env, logs / "phone-row.log"))
            steps = folder / "steps"
            steps.mkdir()
            stepping = asyncio.ensure_future(take_steps(env, tmux, steps, shots, listeners, done))
            status = await run_ui_test(env, derived, env.udid, steps, logs / "xcodebuild.log",
                                       only="AgentsSidebarUITests/TerminalUITests")
            if stepping.done() and stepping.exception() is not None:
                raise stepping.exception()
            assert status == 0, f"TerminalUITests exited {status}; see {logs / 'xcodebuild.log'}"
            await asyncio.wait_for(stepping, 5)
            watching.cancel()
            assert env.taken == list(STEPS), env.taken
            assert done == [photo_typed(done, "s-term")], f"the daemon did {done} to the stand-in panes"
            print("TERMINAL-E2E: passed", flush=True)
        finally:
            # The tmux server goes whether or not the run read anything from it: it is killed through its socket.
            await taken_down(env, logs, listeners, own=[
                ("keep the pane's last screen", lambda: (logs / "pane.txt").write_text(
                    tmux.run("capture-pane", "-p", "-t", "%0", check=False))),
                ("kill the scratch tmux server", kill_tmux),
                ("remove the tmux server's folder", lambda: shutil.rmtree(tmux_folder))])


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))
