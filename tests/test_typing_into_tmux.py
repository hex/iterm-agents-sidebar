# ABOUTME: Keys the daemon types into a pane in tmux: refused while tmux would copy them to the other panes of the
# ABOUTME: pane's window (synchronize-panes), and when that cannot be read; typed while it is off. A real tmux server.
import asyncio
import contextlib
import json
import os
import pty
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import types

import pytest

from test_rebuild import NoWindows, Session, Tab, Window, bridge, one_session, own_settings, sidebar  # noqa: F401

TMUX = sidebar.local_tmux()
needs_tmux = pytest.mark.skipif(TMUX is None, reason=f"no tmux at any of {sidebar.TMUX_PATHS}")


class Server:
    """A scratch tmux server, the default one of a TMUX_TMPDIR of its own: session main, its one window holding %0
    and %1, each running cat."""

    def __init__(self, folder):
        # The suite may itself run inside tmux; nothing it starts may talk to that server.
        self.env = {key: value for key, value in os.environ.items() if key not in ("TMUX", "TMUX_PANE")}
        self.env.update(TMUX_TMPDIR=folder, TERM="xterm-256color")

    def run(self, *args):
        # Ten seconds: a loaded machine stalls a tmux client for seconds now and then.
        result = subprocess.run([TMUX, "-f", "/dev/null", *args], capture_output=True, text=True, timeout=10,
                                env=self.env)
        assert result.returncode == 0, f"tmux {args}: {result.stderr}"
        return result.stdout


@pytest.fixture
def server(monkeypatch, lets_into_this_machines_home):
    """The daemon looks for tmux servers in the folder TMUX_TMPDIR names, as tmux itself does. It asks them through
    a tmux client it hands no HOME, which starts no server and writes nothing."""
    lets_into_this_machines_home(TMUX)
    folder = tempfile.mkdtemp(prefix="ts-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    scratch = Server(folder)
    scratch.run("new-session", "-d", "-s", "main", "-x", "80", "-y", "24", "cat")
    scratch.run("split-window", "-t", "main", "cat")
    yield scratch
    subprocess.run([TMUX, "-f", "/dev/null", "kill-server"], capture_output=True, timeout=10, env=scratch.env)
    shutil.rmtree(folder)


@contextlib.contextmanager
def terminal(server=None):
    """A terminal, as iTerm2 gives a session one -> its name; with `server`, a tmux client of it in front."""
    master, slave = pty.openpty()
    name = os.ttyname(slave)
    client = None
    try:
        if server is not None:
            client = subprocess.Popen([TMUX, "-f", "/dev/null", "attach", "-t", "main"], stdin=slave, stdout=slave,
                                      stderr=slave, env=server.env, start_new_session=True)
            deadline = time.monotonic() + 5
            while name not in server.run("list-clients", "-F", "#{client_tty}").split():
                assert time.monotonic() < deadline, "the client never attached"
                time.sleep(0.05)
        yield name
    finally:
        if client is not None:
            client.kill()
            client.wait(timeout=10)
        os.close(slave)
        os.close(master)


class TmuxInFront(Session):
    """An ordinary iTerm2 session on `tty` whose foreground job is a tmux client, recording what is typed."""

    def __init__(self, tty):
        self.tty, self.typed = tty, []

    async def async_get_variable(self, name):
        return {"jobName": "tmux", "tty": self.tty, "path": "/Users/x/atlas"}.get(name)

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)


def typed_after_a_rebuild(monkeypatch, pane, app=None):
    """What type_keys answers for one line typed into `pane` once a rebuild has listed it, in `app` or a window of
    its own -> (answer, log lines)."""
    b = bridge(monkeypatch, [])
    logs = []
    b.log = lambda *parts: logs.append(" ".join(str(part) for part in parts))
    b.app = app or one_session(pane)
    asyncio.run(b.read_sessions())
    return asyncio.run(b.type_keys(pane, pane.session_id, ["hi\n"], sidebar.FROM_MAC)), logs


SYNCHRONIZED = ("tmux_synchronized", "tmux would copy the keys to every pane of its window: synchronize-panes is on")


@needs_tmux
@pytest.mark.parametrize("synchronize", ["on", "off"])
def test_a_session_with_a_tmux_client_in_front_is_typed_into_only_while_its_window_does_not_synchronize(
        monkeypatch, server, synchronize):
    """What is typed at a tmux client goes to the pane it shows, and tmux copies it to every pane of that window
    while synchronize-panes is on there."""
    server.run("set-option", "-w", "-t", "main", "synchronize-panes", synchronize)
    with terminal(server) as tty:
        pane = TmuxInFront(tty)
        answer, logs = typed_after_a_rebuild(monkeypatch, pane)
    if synchronize == "on":
        assert (pane.typed, logs) == ([], [f"typing refused s1 {SYNCHRONIZED[1]}"])
        assert answer == sidebar.AnswerRefused(*SYNCHRONIZED)
    else:
        assert (answer, pane.typed, logs) == (1, ["hi\n"], [])


@needs_tmux
def test_a_session_whose_tmux_client_no_server_lists_is_refused(monkeypatch, server):
    """The rebuild saw tmux in front; a client that has gone since, or one of a server outside this user's tmux
    folder, leaves synchronize-panes unread, and the keys could reach every pane of a window."""
    with terminal() as tty:
        pane = TmuxInFront(tty)
        answer, logs = typed_after_a_rebuild(monkeypatch, pane)
    reason = f"tmux's synchronize-panes could not be read: no tmux server of yours lists a client on {tty}"
    assert (pane.typed, logs) == ([], [f"typing refused s1 {reason}"])
    assert answer == sidebar.AnswerRefused("tmux_unread", reason)


class IntegrationPane(Session):
    """A session iTerm2's tmux integration draws for pane %1, recording what is typed: iTerm2 types it with tmux's
    send-keys."""

    def __init__(self):
        self.typed = []

    async def async_get_variable(self, name):
        return {"tmuxWindowPane": 1, "path": "/Users/x/atlas"}.get(name)

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)


class Integration:
    """iTerm2's tmux connection "conn" to `server`, as iterm2.TmuxConnection: a command goes to the server as one
    tmux command line, and its answer comes back."""
    connection_id = "conn"

    def __init__(self, server):
        self.server = server

    async def async_send_command(self, command):
        return self.server.run(*shlex.split(command))


def in_the_integration(monkeypatch, pane, connections):
    """`pane` in a tab of the tmux connection "conn", iTerm2 holding `connections` -> the app."""
    async def tmux_connections(_connection):
        return connections
    monkeypatch.setitem(sys.modules, "iterm2", types.SimpleNamespace(async_get_tmux_connections=tmux_connections))
    tab = type("ConnectedTab", (Tab,), {"sessions": (pane,), "tmux_connection_id": "conn"})
    window = type("W", (Window,), {"tabs": (tab(),)})
    return type("A", (NoWindows,), {"terminal_windows": (window(),),
                                    "get_session_by_id": lambda self, sid: pane if sid == pane.session_id else None})()


@needs_tmux
@pytest.mark.parametrize("synchronize", ["on", "off"])
def test_a_pane_of_the_tmux_integration_is_typed_into_only_while_it_does_not_synchronize(
        monkeypatch, server, synchronize):
    """On the pane itself, not its window: tmux copies a key by the pane's own value, which show-options -w misses."""
    server.run("set-option", "-p", "-t", "%1", "synchronize-panes", synchronize)
    pane = IntegrationPane()
    answer, logs = typed_after_a_rebuild(monkeypatch, pane, in_the_integration(monkeypatch, pane, [Integration(server)]))
    if synchronize == "on":
        assert (pane.typed, logs) == ([], [f"typing refused s1 {SYNCHRONIZED[1]}"])
        assert answer == sidebar.AnswerRefused(*SYNCHRONIZED)
    else:
        assert (answer, pane.typed, logs) == (1, ["hi\n"], [])


def test_a_pane_of_a_tmux_connection_iterm2_no_longer_holds_is_refused(monkeypatch):
    """A connection that has closed since the rebuild, or that does not answer, leaves synchronize-panes unread."""
    pane = IntegrationPane()
    answer, logs = typed_after_a_rebuild(monkeypatch, pane, in_the_integration(monkeypatch, pane, []))
    reason = "tmux's synchronize-panes could not be read: iTerm2 has no tmux connection 'conn'"
    assert (pane.typed, logs) == ([], [f"typing refused s1 {reason}"])
    assert answer == sidebar.AnswerRefused("tmux_unread", reason)


def test_a_card_click_tmux_cannot_vouch_for_is_refused_with_its_code_and_offered_again(monkeypatch):
    """The answer's 409 carries the refusal's code, and a click that typed nothing is not remembered, so the card
    offers it again."""
    pane = IntegrationPane()
    b = bridge(monkeypatch, [])
    b.log = lambda *parts: None
    b.app = in_the_integration(monkeypatch, pane, [])
    asyncio.run(b.read_sessions())
    asked = {"question": "Which one?", "options": ["This", "That"], "multi": False, "more": 0}
    b.latest = {"groups": [{"name": "AGENTS", "rows": [{"session_id": "s1", "state": "blocked", "question": asked}]}]}
    refused = asyncio.run(b.act("s1", "answer", json.dumps({"pick": 2, "question": "Which one?"}), sidebar.FROM_MAC))
    assert (pane.typed, b.answered) == ([], {})
    assert refused == sidebar.AnswerRefused(
        "tmux_unread", "tmux's synchronize-panes could not be read: iTerm2 has no tmux connection 'conn'")
