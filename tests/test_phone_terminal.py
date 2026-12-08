# ABOUTME: Drives phone terminals against a real tmux on a scratch server through real PTYs.
# ABOUTME: Checks exact bytes, sizes read back from tmux, and that every client process is gone.
import asyncio
import contextlib
import fcntl
import os
import pty
import secrets
import shutil
import struct
import subprocess
import tempfile
import termios
import time

import pytest

import phone_terminal
from phone_terminal import Refused, Terminals

TMUX = next(path for path in phone_terminal.TMUX_PATHS if os.path.exists(path))
#: The suite may itself run inside tmux; nothing it starts may talk to that server.
CLEAN_ENV = {key: value for key, value in os.environ.items() if key not in ("TMUX", "TMUX_PANE")}
CLEAN_ENV["TERM"] = "xterm-256color"


@pytest.fixture(autouse=True)
def home_of_the_tests_own(monkeypatch, tmp_path):
    """A tmux these tests start, theirs or the terminal's, reads no config of the developer's: HOME is the test's
    own, and a config there that ran would leave its marker."""
    home = tmp_path / "home"
    home.mkdir()
    marker = home / "config-ran"
    (home / ".tmux.conf").write_text(f"run-shell 'touch {marker}'\n")
    monkeypatch.setenv("HOME", str(home))
    yield
    assert not marker.exists()


def fifo_writer(fifo, failure):
    """A writer's descriptor on this FIFO, opened once a reader holds it open; ten seconds at most, as a loaded
    machine runs a tmux hook late."""
    deadline = time.monotonic() + 10
    while True:
        try:
            return os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:  # ENXIO until a reader has the FIFO open
            assert time.monotonic() < deadline, failure
            time.sleep(0.01)


class Server:
    """A scratch tmux server: session main, window 0 holding %0 (active) and %1, window 1 holding %2."""

    def __init__(self, prefix=None, env=CLEAN_ENV):
        self.name = "phone-test-" + secrets.token_hex(6)
        self.prefix = prefix or [TMUX, "-L", self.name, "-f", "/dev/null"]
        self.env = env

    def run(self, *args, check=True):
        # Ten seconds: a loaded machine stalls a tmux client for seconds now and then.
        result = subprocess.run([*self.prefix, *args], capture_output=True, text=True,
                                timeout=10, env=self.env)
        if check and result.returncode:
            raise AssertionError(f"tmux {args}: {result.stderr}")
        return result.stdout

    def clients(self):
        """{client pid: (session, window index, active pane, width, height)}."""
        out = self.run("list-clients", "-F",
                       "#{client_pid} #{client_session} #{window_index} #{pane_id} #{client_width} #{client_height}")
        rows = (line.split() for line in out.splitlines())
        return {int(pid): (session, int(window), pane, int(width), int(height))
                for pid, session, window, pane, width, height in rows}

    def sessions(self):
        return self.run("list-sessions", "-F", "#{session_name}").split()

    def panes(self):
        return self.run("list-panes", "-a", "-F", "#{pane_id}").split()

    def screen(self, pane):
        return [line for line in self.run("capture-pane", "-p", "-t", pane).splitlines() if line]

    @contextlib.contextmanager
    def held(self, folder):
        """Has the server hold itself, as one that stopped answering does: a window of its own ends, and the hook
        that runs on it reads a FIFO, which the server opens and reads in its one thread, so it accepts and answers
        nothing until the FIFO's writer goes. The server is held once a writer can open the FIFO, which happens
        only while the server has it open to read; the writer stays open for the hold. Not a SIGSTOP, which any
        other process may undo with a SIGCONT."""
        fifo, go = os.path.join(folder, "hold"), os.path.join(folder, "go")
        os.mkfifo(fifo)
        self.run("set-hook", "-g", "pane-exited", f"source-file {fifo}")
        self.run("new-window", "-d", f"sh -c 'until [ -e {go} ]; do sleep 0.05; done'")
        open(go, "w").close()
        writer = None
        try:
            writer = fifo_writer(fifo, "the server never held itself")
            yield
        finally:
            os.close(writer if writer is not None else fifo_writer(fifo, "the server never opened its FIFO"))
            self.run("set-hook", "-gu", "pane-exited")
            os.unlink(fifo)
            os.unlink(go)


def process_gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def processes_naming(text):
    out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True,
                         encoding="utf-8", errors="surrogateescape", timeout=5).stdout
    return [line for line in out.splitlines() if text in line]


class MacClient:
    """The Mac's own tmux client of session main, on a PTY of its own sized 120x40, drained as it writes."""

    def __init__(self, server):
        self.server = server

    async def __aenter__(self):
        self.master, slave = pty.openpty()
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        self.proc = await asyncio.create_subprocess_exec(
            *self.server.prefix, "attach-session", "-t", "main",
            stdin=slave, stdout=slave, stderr=slave, env=CLEAN_ENV, start_new_session=True)
        os.close(slave)
        asyncio.get_running_loop().add_reader(self.master, self._drain)
        deadline = time.monotonic() + 3
        while self.proc.pid not in self.server.clients():
            assert time.monotonic() < deadline, "the Mac client never attached"
            await asyncio.sleep(0.05)
        return self.proc.pid

    def _drain(self):
        try:
            os.read(self.master, 65536)
        except OSError:
            asyncio.get_running_loop().remove_reader(self.master)

    async def __aexit__(self, *exc):
        asyncio.get_running_loop().remove_reader(self.master)
        os.close(self.master)
        await asyncio.wait_for(self.proc.wait(), 3)


async def read_until(terminal, needle, timeout=5.0):
    """Everything the terminal printed up to and including the first chunk that completes `needle`."""
    seen = bytearray()
    deadline = time.monotonic() + timeout
    while needle not in seen:
        chunk = await asyncio.wait_for(terminal.read(), max(deadline - time.monotonic(), 0.01))
        assert chunk, f"output ended before {needle!r}; saw {bytes(seen)!r}"
        seen.extend(chunk)
    return bytes(seen)


async def settle(condition, timeout=3.0):
    """Waits until condition() holds; tmux applies a command a moment after it returns."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition never held"
        await asyncio.sleep(0.05)


def print_in_pane(tmux, pane, prefix):
    """Has the pane's cat print a fresh word the phone never typed; returns the word."""
    word = prefix + secrets.token_hex(4)
    tmux.run("send-keys", "-t", pane, "-l", word)
    tmux.run("send-keys", "-t", pane, "Enter")
    return word


@pytest.fixture
def server(process_with_non_utf8_argv):
    tmux = Server()
    tmux.run("new-session", "-d", "-s", "main", "-x", "120", "-y", "40", "cat")
    tmux.run("split-window", "-t", "main:0", "cat")
    tmux.run("new-window", "-t", "main:1", "cat")
    tmux.run("select-pane", "-t", "%0")
    tmux.run("select-window", "-t", "main:0")
    socket_path = tmux.run("display-message", "-p", "#{socket_path}").strip()
    tmux.socket = socket_path
    yield tmux
    tmux.run("kill-server", check=False)
    os.unlink(socket_path)  # tmux 3.8's kill-server leaves the socket file behind
    deadline = time.monotonic() + 3
    while processes_naming(tmux.name) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert processes_naming(tmux.name) == []


async def test_a_pane_id_that_is_not_percent_digits_is_refused_and_starts_nothing(server):
    terminals = Terminals(server.prefix)
    for pane in ("1", "%", "%1;kill-server", "%1 ", "%1\n", " %1", "%-1", "%١", "%12345678901", 1, None):
        assert terminals.create("pairing-a", pane, server.socket) == Refused("pane"), pane
    assert server.sessions() == ["main"]
    assert server.panes() == ["%0", "%1", "%2"]
    assert processes_naming(server.name) == [line for line in processes_naming(server.name)
                                             if "new-session -d -s main" in line]


async def test_a_terminal_is_found_only_by_its_own_pairing(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    assert len(terminal.id) == 22 and set(terminal.id) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
    assert (terminal.pairing_id, terminal.pane_id) == ("pairing-a", "%1")
    assert terminals.get(terminal.id, "pairing-a") is terminal
    assert terminals.get(terminal.id, "pairing-b") is None
    assert terminals.get("no-such-terminal-id-00", "pairing-a") is None
    assert terminals.create("pairing-a", "%1", server.socket).id != terminal.id
    await terminals.end_all()


async def test_typed_bytes_reach_the_pane_and_its_output_comes_back(server):
    server.run("select-window", "-t", "main:1")
    async with MacClient(server) as mac:
        assert server.clients()[mac] == ("main", 1, "%2", 120, 40)
        terminals = Terminals(server.prefix)
        terminal = terminals.create("pairing-a", "%1", server.socket)
        await terminal.attach()
        word = "typed-" + secrets.token_hex(4)
        await terminal.write(word.encode() + b"\r")
        await settle(lambda: server.screen("%1") == [word, word])
        printed = print_in_pane(server, "%1", "printed-")
        await read_until(terminal, printed.encode())
        assert server.screen("%1") == [word, word, printed, printed]
        assert server.screen("%0") == [] and server.screen("%2") == []
        assert server.clients()[mac] == ("main", 1, "%2", 120, 40)
        await terminal.end()


async def test_the_attach_reaches_the_server_its_socket_names_never_the_default_or_the_one_tmux_inherits(
        server, monkeypatch):
    # The daemon names the pane's server by its socket. The gateway's own default server, and the one TMUX in its
    # environment names, are another server here.
    home = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", home)
    default = Server([TMUX, "-f", "/dev/null"], dict(CLEAN_ENV, TMUX_TMPDIR=home))
    default.run("new-session", "-d", "-s", "work", "cat")
    default_pid = int(default.run("display-message", "-p", "#{pid}"))
    try:
        monkeypatch.setenv("TMUX", default.run("display-message", "-p", "#{socket_path}").strip() + ",1,0")
        monkeypatch.setenv("TMUX_PANE", "%0")
        terminal = Terminals([TMUX]).create("pairing-a", "%1", server.socket)
        await terminal.attach()
        word = "named-" + secrets.token_hex(4)
        await terminal.write(word.encode() + b"\r")
        await settle(lambda: server.screen("%1") == [word, word])
        await read_until(terminal, print_in_pane(server, "%1", "printed-").encode())
        assert default.screen("%0") == [] and default.run("list-clients") == ""
        await terminal.end()
    finally:
        default.run("kill-server", check=False)
        shutil.rmtree(home)
    await settle(lambda: process_gone(default_pid))


async def test_the_attach_starts_and_keeps_utf8_without_term_or_locale(server, monkeypatch):
    for name in ("TERM", "LANG", "LC_ALL", "LC_CTYPE"):
        monkeypatch.delenv(name, raising=False)
    terminal = Terminals(server.prefix).create("pairing-a", "%2", server.socket)
    await terminal.attach()
    word = "café-" + secrets.token_hex(4)
    await terminal.write(word.encode() + b"\r")
    await settle(lambda: server.screen("%2") == [word, word])
    await read_until(terminal, print_in_pane(server, "%2", "na\u00efve-").encode())
    await terminal.end()


async def test_a_resize_within_the_limits_reaches_the_tmux_client(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%2", server.socket)
    await terminal.attach()
    await settle(lambda: terminal.pid in server.clients())
    assert server.clients()[terminal.pid][3:] == (80, 24)
    for cols, rows in ((20, 5), (500, 200), (61, 33)):
        assert terminal.resize(cols, rows) is None
        await settle(lambda: server.clients()[terminal.pid][3:] == (cols, rows))
    await terminal.end()


async def test_a_resize_outside_the_limits_is_refused_and_changes_nothing(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%2", server.socket)
    await terminal.attach()
    await settle(lambda: terminal.pid in server.clients())
    for cols, rows in ((19, 24), (501, 24), (80, 4), (80, 201), (0, 0), (-80, 24), (True, 24),
                       (80.0, 24), ("80", 24), (None, 24), (2**70, 24)):
        assert terminal.resize(cols, rows) == Refused("size"), (cols, rows)
    await asyncio.sleep(0.3)
    assert server.clients()[terminal.pid][3:] == (80, 24)
    await terminal.end()


async def test_end_stops_the_client_only_and_leaves_panes_and_server(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    await terminal.attach()
    pid = terminal.pid
    await settle(lambda: pid in server.clients())
    phone_session = server.clients()[pid][0]
    assert phone_session.startswith("phone-") and server.sessions() == ["main", phone_session]
    await terminal.end()
    assert process_gone(pid)
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"] and server.clients() == {}
    assert terminals.get(terminal.id, "pairing-a") is None
    assert await terminal.read() == b""
    with pytest.raises(phone_terminal.NotRunning):
        await terminal.write(b"x")
    with pytest.raises(phone_terminal.NotRunning):
        terminal.resize(80, 24)
    await terminal.end()


async def test_end_removes_the_phones_own_session_even_one_set_to_outlive_its_client(server):
    """The client can die after new-session and before the option that ends its session with it: the end removes the
    phone's session by its name, whatever its options say, and only that session."""
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    await terminal.attach()
    await settle(lambda: len(server.clients()) == 1)
    [(session, *_)] = server.clients().values()
    server.run("set-option", "-t", session, "destroy-unattached", "off")
    await terminal.end()
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]

async def test_end_kills_a_client_whose_server_has_stopped_answering(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    await terminal.attach()
    pid = terminal.pid
    await settle(lambda: pid in server.clients())
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")
    try:
        with server.held(folder):
            started = time.monotonic()
            await terminal.end()
            elapsed = time.monotonic() - started
            # Judged while the server still holds itself: once it answers again the client leaves on its own.
            assert process_gone(pid), "client alive while the server is still held"
    finally:
        shutil.rmtree(folder)
    assert phone_terminal.END_GRACE <= elapsed < phone_terminal.END_GRACE + phone_terminal.KILL_WAIT
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]


async def test_a_pairing_holds_four_terminals_and_an_end_frees_a_place(server):
    terminals = Terminals(server.prefix)
    held = [terminals.create("pairing-a", "%1", server.socket) for _ in range(4)]
    assert all(isinstance(terminal, phone_terminal.Terminal) for terminal in held)
    assert terminals.create("pairing-a", "%2", server.socket) == Refused("limit")
    other = terminals.create("pairing-b", "%2", server.socket)
    assert isinstance(other, phone_terminal.Terminal)
    await held[0].attach()
    await held[0].end()
    fifth = terminals.create("pairing-a", "%2", server.socket)
    assert isinstance(fifth, phone_terminal.Terminal)
    assert terminals.create("pairing-a", "%2", server.socket) == Refused("limit")
    for terminal in [*held[1:], other, fifth]:
        await terminal.end()


async def test_a_terminal_nobody_attaches_in_time_is_ended(server):
    terminals = Terminals(server.prefix, unattached_limit=0.3)
    idle = [terminals.create("pairing-a", "%1", server.socket) for _ in range(3)]
    attached = terminals.create("pairing-a", "%2", server.socket)
    await attached.attach()
    await asyncio.sleep(0.5)
    assert [terminals.get(terminal.id, "pairing-a") for terminal in idle] == [None, None, None]
    assert await idle[0].attach() == Refused("ended")
    assert terminals.get(attached.id, "pairing-a") is attached
    assert attached.pid in server.clients()
    assert all(isinstance(terminals.create("pairing-a", "%1", server.socket), phone_terminal.Terminal)
               for _ in range(3))
    await terminals.end_all()


def test_the_gateway_looks_for_tmux_where_the_daemon_does_and_in_its_order():
    """A pane the daemon lists is one the gateway's tmux can reach only when both run the same tmux."""
    import sidebar
    assert phone_terminal.TMUX_PATHS == sidebar.TMUX_PATHS


def test_the_unattached_limit_is_thirty_seconds():
    assert phone_terminal.UNATTACHED_LIMIT == 30.0


async def test_end_all_ends_every_pairings_terminals_attached_or_not_and_leaves_the_panes(server):
    terminals = Terminals(server.prefix)
    a_attached, a_idle = (terminals.create("pairing-a", "%1", server.socket),
                          terminals.create("pairing-a", "%1", server.socket))
    b_attached, b_idle = (terminals.create("pairing-b", "%2", server.socket),
                          terminals.create("pairing-b", "%2", server.socket))
    await a_attached.attach()
    await b_attached.attach()
    a_pid, b_pid = a_attached.pid, b_attached.pid
    await settle(lambda: {a_pid, b_pid} <= set(server.clients()))
    await terminals.end_all()
    assert process_gone(a_pid) and process_gone(b_pid)
    for terminal in (a_attached, a_idle, b_attached, b_idle):
        assert terminals.get(terminal.id, terminal.pairing_id) is None
    assert await a_idle.attach() == Refused("ended") and await b_idle.attach() == Refused("ended")
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]


async def read_to_the_end(terminal, timeout=5.0):
    seen = bytearray()
    deadline = time.monotonic() + timeout
    while True:
        chunk = await asyncio.wait_for(terminal.read(), max(deadline - time.monotonic(), 0.01))
        if not chunk:
            return bytes(seen)
        seen.extend(chunk)


async def test_a_pane_gone_before_the_attach_ends_the_terminal_and_makes_no_session(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%7", server.socket)
    await terminal.attach()
    assert (await read_to_the_end(terminal)).strip() == b"can't find pane: %7"
    await settle(lambda: terminals.get(terminal.id, "pairing-a") is None)
    assert server.sessions() == ["main"] and server.panes() == ["%0", "%1", "%2"]
    with pytest.raises(phone_terminal.NotRunning):
        await terminal.write(b"x")
    with pytest.raises(phone_terminal.NotRunning):  # its pid is reaped and may be another's now
        terminal.resize(80, 24)
    await terminal.end()


async def test_two_terminals_on_one_pane_both_reach_it(server):
    terminals = Terminals(server.prefix)
    first, second = (terminals.create("pairing-a", "%1", server.socket),
                     terminals.create("pairing-b", "%1", server.socket))
    await first.attach()
    await second.attach()
    await settle(lambda: {first.pid, second.pid} <= set(server.clients()))
    (first_session, *first_view), (second_session, *second_view) = (
        server.clients()[first.pid][:3], server.clients()[second.pid][:3])
    assert first_view == second_view == [0, "%1"]
    assert first_session.startswith("phone-") and second_session.startswith("phone-")
    assert first_session != second_session
    await first.write(b"from-first\r")
    await settle(lambda: server.screen("%1") == ["from-first", "from-first"])
    await second.write(b"from-second\r")
    await settle(lambda: server.screen("%1") == ["from-first", "from-first", "from-second", "from-second"])
    await terminals.end_all()


async def test_an_end_while_the_client_starts_leaves_no_client(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    attaching = asyncio.ensure_future(terminal.attach())
    await asyncio.sleep(0)  # the attach is now waiting for its process to start
    await terminal.end()
    await attaching
    assert process_gone(terminal.pid)
    await settle(lambda: server.sessions() == ["main"])
    assert server.clients() == {} and terminals.get(terminal.id, "pairing-a") is None


def spawn_held(monkeypatch):
    """Holds the attach's process start open once the client exists -> (started, go): the client runs, made its
    session, and the attach has not yet heard back from its start."""
    real = asyncio.create_subprocess_exec
    started, go = asyncio.Event(), asyncio.Event()

    async def held(*argv, **kwargs):
        process = await real(*argv, **kwargs)
        if "attach-session" in argv:
            started.set()
            await go.wait()
        return process
    monkeypatch.setattr(phone_terminal.asyncio, "create_subprocess_exec", held)
    return started, go


async def outliving_session(server):
    """The phone's session once its client runs, set to outlive that client, as one is when the client dies before
    the attach's last command sets the option that ends it."""
    await settle(lambda: len(server.clients()) == 1)
    [(session, *_)] = server.clients().values()
    server.run("set-option", "-t", session, "destroy-unattached", "off")
    return session


async def test_an_end_that_lands_while_the_client_starts_removes_the_phones_session(server, monkeypatch):
    started, go = spawn_held(monkeypatch)
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    attaching = asyncio.ensure_future(terminal.attach())
    await started.wait()
    await outliving_session(server)
    await terminal.end()
    go.set()
    await attaching
    await settle(lambda: server.sessions() == ["main"])
    assert server.clients() == {}


async def test_an_attach_cancelled_while_its_client_starts_removes_the_phones_session(server, monkeypatch):
    started, _ = spawn_held(monkeypatch)
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    attaching = asyncio.ensure_future(terminal.attach())
    await started.wait()
    await outliving_session(server)
    attaching.cancel()
    with pytest.raises(asyncio.CancelledError):
        await attaching
    await settle(lambda: server.sessions() == ["main"] and server.clients() == {})
    assert terminals.get(terminal.id, "pairing-a") is None


async def test_a_read_waiting_for_output_returns_empty_at_the_end(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    await terminal.attach()
    await settle(lambda: terminal.pid in server.clients())
    await read_until(terminal, b"[phone-")  # the first screen, through its status line
    await asyncio.sleep(0.3)
    reading = asyncio.ensure_future(terminal.read())
    while True:  # whatever tmux drew late, until the read is waiting on output
        await asyncio.sleep(0.2)
        if not reading.done():
            break
        assert reading.result()
        reading = asyncio.ensure_future(terminal.read())
    await terminal.end()
    assert await asyncio.wait_for(reading, 1) == b""


async def test_a_second_attach_is_refused_and_starts_no_second_client(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    results = await asyncio.gather(terminal.attach(), terminal.attach())
    assert results == [None, Refused("attached")]
    await settle(lambda: terminal.pid in server.clients())
    await asyncio.sleep(0.3)
    assert list(server.clients()) == [terminal.pid]
    assert await terminal.attach() == Refused("attached")
    await terminal.end()
    assert await terminal.attach() == Refused("ended")


async def test_a_tmux_that_cannot_start_raises_and_frees_the_place(server):
    terminals = Terminals(["/nonexistent/tmux"])
    terminal = terminals.create("pairing-a", "%1", "/nonexistent/socket")
    with pytest.raises(FileNotFoundError, match="/nonexistent/tmux"):
        await terminal.attach()
    assert terminals.get(terminal.id, "pairing-a") is None
    held = [terminals.create("pairing-a", "%1", "/nonexistent/socket") for _ in range(4)]
    assert all(isinstance(each, phone_terminal.Terminal) for each in held)
    await terminal.end()
    await terminals.end_all()


@pytest.mark.usefixtures("process_with_non_utf8_argv")
async def test_no_tmux_server_ends_the_terminal_and_starts_no_server(monkeypatch):
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    socket_path = os.path.join(folder, "gone")
    terminals = Terminals([TMUX])
    terminal = terminals.create("pairing-a", "%0", socket_path)
    await terminal.attach()
    output = await read_to_the_end(terminal)
    assert output.strip() == f"error connecting to {socket_path} (No such file or directory)".encode()
    await settle(lambda: terminals.get(terminal.id, "pairing-a") is None)
    await terminal.end()
    assert (os.listdir(folder), processes_naming(socket_path)) == ([], [])
    shutil.rmtree(folder)


async def test_the_phones_session_killed_from_outside_ends_the_terminal_and_leaves_the_panes(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    await terminal.attach()
    pid = terminal.pid
    await settle(lambda: pid in server.clients())
    phone_session = server.clients()[pid][0]
    server.run("kill-session", "-t", phone_session)
    await read_to_the_end(terminal)
    await settle(lambda: terminals.get(terminal.id, "pairing-a") is None and process_gone(pid))
    assert server.sessions() == ["main"] and server.panes() == ["%0", "%1", "%2"]
    await terminal.end()


async def test_an_end_during_a_write_into_a_full_pty_raises_not_running(server):
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    await terminal.attach()
    await settle(lambda: terminal.pid in server.clients())
    writing = asyncio.ensure_future(terminal.write(b"x" * (8 * 1024 * 1024)))
    await asyncio.sleep(1.0)  # nobody reads the output, so the client stalls and the PTY fills
    assert not writing.done()
    await terminal.end()
    with pytest.raises(phone_terminal.NotRunning, match="ended during a write"):
        await asyncio.wait_for(writing, 1)
