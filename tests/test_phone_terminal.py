# ABOUTME: Drives phone terminals against a real tmux on a scratch server through real PTYs.
# ABOUTME: Checks exact bytes, sizes read back from tmux, and that every client process is gone.
import asyncio
import contextlib
import fcntl
import os
import pty
import secrets
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time

import pytest

import phone_terminal
from phone_terminal import Look, NotRunning, Refused, Terminals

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

    def start_no_login_shells(self):
        """The phone's session starts with a window that tmux drops at once. A login shell there can miss the hangup
        and then waits for good to open its terminal, which keeps one of the few hundred macOS has."""
        self.run("set-option", "-g", "default-command", "cat")

    def clients(self):
        """{client pid: (session, window index, active pane, width, height)}; a control client has no height: None."""
        out = self.run("list-clients", "-F",
                       "#{client_pid} #{client_session} #{window_index} #{pane_id} #{client_width} #{client_height}")
        rows = (line.split(" ") for line in out.splitlines())
        return {int(pid): (session, int(window), pane, int(width), int(height) if height else None)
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

    def __init__(self, server, session="main"):
        self.server = server
        self.session = session

    async def __aenter__(self):
        self.master, slave = pty.openpty()
        fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 120, 0, 0))
        self.proc = await asyncio.create_subprocess_exec(
            *self.server.prefix, "attach-session", "-t", self.session,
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


@contextlib.asynccontextmanager
async def control_client(server, session="main"):
    """A control client on `session` -> the closes of its windows it has heard since the last call. Each call reads
    through the reply to its own command, so no earlier close can still be on its way. A session grouped with it
    starts with a window of its own, whose close every control client hears too: that one is left out."""
    windows = {window.encode() for window in server.run("list-windows", "-t", session, "-F", "#{window_id}").split()}
    master, slave = pty.openpty()
    try:
        proc = await asyncio.create_subprocess_exec(
            *server.prefix, "-C", "attach-session", "-t", session,
            stdin=slave, stdout=slave, stderr=slave, env=CLEAN_ENV, start_new_session=True)
    finally:
        os.close(slave)
    loop = asyncio.get_running_loop()
    output = asyncio.StreamReader()

    def drain():
        try:
            data = os.read(master, 65536)
        except OSError as error:
            output.set_exception(error)
            loop.remove_reader(master)
            return
        if data:
            output.feed_data(data)
        else:
            output.feed_eof()
            loop.remove_reader(master)

    async def closes():
        token = secrets.token_hex(12).encode()
        os.write(master, b"display-message -p " + token + b"\n")
        heard = []
        replied = False
        async with asyncio.timeout(5):
            while True:
                line = await output.readline()
                assert line, "control client left before its reply"
                if line.startswith((b"%window-close ", b"%unlinked-window-close ")) and line.split()[1] in windows:
                    heard.append(line.strip())
                if line.strip() == token:
                    replied = True
                if replied and line.startswith(b"%end "):
                    return heard

    loop.add_reader(master, drain)
    try:
        assert await closes() == []
        yield closes
    finally:
        loop.remove_reader(master)
        os.close(master)
        await asyncio.wait_for(proc.wait(), 3)


async def read_until(terminal, needle, timeout=5.0):
    """Everything the terminal printed up to and including the first chunk that completes `needle`."""
    seen = bytearray()
    deadline = time.monotonic() + timeout
    while needle not in seen:
        chunk = await asyncio.wait_for(terminal.read(), max(deadline - time.monotonic(), 0.01))
        assert chunk, f"output ended before {needle!r}; saw {bytes(seen)!r}"
        seen.extend(chunk)
    return bytes(seen)


async def settle(condition, timeout=10.0):
    """Waits until condition() holds; tmux applies a command a moment after it returns. Ten seconds: on a loaded
    machine an end's own look can pass its limit, and the look that follows five seconds later takes over."""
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
    tmux.start_no_login_shells()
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


async def open_phone(server, terminals, pane="%1"):
    terminal = terminals.create("pairing-a", pane, server.socket)
    assert await terminal.attach() is None
    await settle(lambda: terminal.pid in server.clients())
    session, _, active, *_ = server.clients()[terminal.pid]
    assert active == pane
    return terminal, session


def phone_device(server, terminal):
    """The terminal device of the phone's tmux client."""
    rows = server.run("list-clients", "-F", "#{client_pid} #{client_tty}").splitlines()
    [device] = [row.split()[1] for row in rows if row.startswith(f"{terminal.pid} ")]
    return device


@contextlib.asynccontextmanager
async def person_on(server, session):
    """The person's own tmux client on `session` -> the terminal device it runs on."""
    master, slave = pty.openpty()
    device = os.ttyname(slave)
    client = subprocess.Popen([*server.prefix, "attach-session", "-t", session], stdin=slave, stdout=slave, stderr=slave,
                              env={**server.env, "TERM": "xterm-256color"}, start_new_session=True)
    os.close(slave)
    try:
        await settle(lambda: client.pid in server.clients())
        yield device
    finally:
        client.terminate()
        client.wait(timeout=10)
        os.close(master)


async def test_control_client_hears_no_window_close_on_either_phone_end(server):
    terminals = Terminals(server.prefix)
    async with control_client(server) as closes:
        server.run("set-option", "-g", "destroy-unattached", "on")
        first, session = await open_phone(server, terminals)
        await first.end()
        assert await closes() == []
        assert server.sessions() == ["main", session]
        assert [row[0] for row in server.clients().values()] == ["main"]
        assert sorted(set(server.panes())) == ["%0", "%1", "%2"]
        second, reused = await open_phone(server, terminals, "%2")
        assert reused == session
        await second.end()
        assert await closes() == []
        assert server.sessions() == ["main", session]
        assert sorted(set(server.panes())) == ["%0", "%1", "%2"]


async def test_while_a_session_is_kept_a_pane_still_means_the_macs_own_session(server, monkeypatch):
    """tmux takes the most recently used session that has the pane, and keys typed through a control client use
    none: a kept session used last would name itself to every script in the pane and take the Mac's tab changes.
    The session keeps its environment too, which tmux gives every window opened in it later."""
    monkeypatch.setenv("SSH_AUTH_SOCK", "/private/tmp/the-gateways-agent")
    monkeypatch.setattr(phone_terminal, "END_GRACE", 10)  # the end's own look is what is asked about
    async with control_client(server):
        server.run("set-environment", "-t", "main", "SSH_AUTH_SOCK", "/private/tmp/the-macs-agent")
        environment = server.run("show-environment", "-t", "main")
        terminal, session = await open_phone(server, Terminals(server.prefix))
        await terminal.write(b"typed\r")
        await settle(lambda: server.screen("%1") == ["typed", "typed"])
        await terminal.end()
        assert server.sessions() == ["main", session]
        assert server.run("display-message", "-p", "-t", "%1", "#{session_name}") == "main\n"
        assert server.run("show-environment", "-t", "main") == environment
        server.run("select-window", "-t", "%2")
        assert server.run("display-message", "-p", "-t", "main:", "#{pane_id}") == "%2\n"
        assert [row[0] for row in server.clients().values()] == ["main"]


async def test_kept_session_goes_when_control_client_leaves_even_after_off(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    terminals = Terminals(server.prefix)
    async with control_client(server):
        _, session = await open_phone(server, terminals)
        await terminals.end_all()
        assert server.sessions() == ["main", session]
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]


async def test_kept_session_does_not_keep_pane_programs_alive_when_main_goes(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    pids = [int(pid) for pid in server.run("list-panes", "-a", "-F", "#{pane_pid}").split()]
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        assert server.sessions() == ["main", session]
        server.run("kill-session", "-t", "main")
        await settle(lambda: all(process_gone(pid) for pid in pids))


async def test_a_kept_session_renamed_from_its_pane_goes_like_any_kept_session(server, monkeypatch):
    """A rename typed in a pane renames that pane's most recently used session, which can be the phone's."""
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix))
        server.run("rename-session", "-t", session, "work")
        await terminal.end()
        assert server.sessions() == ["main", "work"]
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]


#: With the first two, tmux ends a session its last client leaves while its group has another one. With the third, it
#: moves the clients of a session that ends to another one. A kept phone session would then cost the person theirs.
KEEPS_NOTHING = pytest.mark.parametrize("setting", [
    ("destroy-unattached", "keep-last"), ("destroy-unattached", "keep-group"), ("detach-on-destroy", "off")],
    ids=["keep-last", "keep-group", "detach off"])


@KEEPS_NOTHING
@pytest.mark.parametrize("scope", [("-g",), ("-t", "main")], ids=["server", "session"])
async def test_where_a_kept_session_would_cost_the_person_theirs_the_phones_ends_with_its_terminal(
        server, setting, scope):
    """A control client then hears its windows close."""
    server.run("set-option", "-t", "main", "status-left", "the person's own")
    main = server.run("display-message", "-p", "-t", "main:", "#{session_id}")
    async with control_client(server) as closes:
        server.run("set-option", *scope, *setting)
        terminal, _ = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        await settle(lambda: server.sessions() == ["main"])
        assert sorted(await closes()) == [b"%window-close @0", b"%window-close @1"]
    await settle(lambda: not server.clients())
    await asyncio.sleep(0.5)
    assert server.run("display-message", "-p", "-t", "main:", "#{session_id}") == main
    assert server.panes() == ["%0", "%1", "%2"]
    assert server.run("show-options", "-v", "-t", "main", "status-left") == "the person's own\n"


async def test_only_the_persons_sessions_decide_whether_a_session_is_kept(server):
    """The kept session takes the server's detach-on-destroy off; the person's session says on."""
    server.run("set-option", "-g", "detach-on-destroy", "off")
    server.run("set-option", "-t", "main", "detach-on-destroy", "on")
    terminals = Terminals(server.prefix)
    async with control_client(server) as closes:
        first, session = await open_phone(server, terminals)
        await first.end()
        assert server.sessions() == ["main", session]
        second, again = await open_phone(server, terminals, "%2")
        assert again == session
        await second.end()
        assert await closes() == []
        assert server.sessions() == ["main", session]


@KEEPS_NOTHING
async def test_a_setting_that_rules_out_keeping_removes_the_kept_session_at_the_next_look(
        server, monkeypatch, setting):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        assert server.sessions() == ["main", session]
        server.run("set-option", "-t", "main", *setting)
        await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]


ATTACH_AND_WAIT = """
import asyncio, sys
from phone_terminal import Terminals

async def main(socket, *tmux):
    terminal = Terminals(tmux).create("pairing-a", "%1", socket)
    assert await terminal.attach() is None
    await asyncio.sleep(60)

asyncio.run(main(*sys.argv[1:]))
"""


@KEEPS_NOTHING
async def test_a_gateway_that_dies_leaves_no_session_where_none_is_kept(server, setting):
    async with control_client(server):
        server.run("set-option", "-t", "main", *setting)
        gateway = await asyncio.create_subprocess_exec(
            sys.executable, "-c", ATTACH_AND_WAIT, server.socket, *server.prefix,
            cwd=os.path.dirname(phone_terminal.__file__), env=CLEAN_ENV)
        try:
            await settle(lambda: len(server.clients()) == 2)
            assert len(server.sessions()) == 2
        finally:
            gateway.kill()
            await gateway.wait()
        await settle(lambda: server.sessions() == ["main"])

async def test_where_the_look_at_the_open_is_too_slow_the_phones_session_ends_with_its_terminal(
        server, tmp_path):
    """The gateway cannot tell whether keeping is safe, so the session goes as the client does, with no look needed:
    also when the gateway dies. A control client then hears its windows close."""
    terminals = Terminals(tmux_with(tmp_path, 'case "$*" in *list-sessions*) sleep 1.5;; esac'))
    async with control_client(server) as closes:
        terminal, _ = await open_phone(server, terminals)
        await terminal.end()
        await settle(lambda: server.sessions() == ["main"], timeout=2.0)
        assert sorted(await closes()) == [b"%window-close @0", b"%window-close @1"]
    assert server.panes() == ["%0", "%1", "%2"]



async def test_a_pane_means_the_session_of_its_group_the_person_used_last(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "END_GRACE", 10)  # the end's own look is what is asked about
    server.run("new-session", "-d", "-t", "main", "-s", "other")
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix), "%2")
        async with MacClient(server, "other") as mac:
            await asyncio.sleep(1.1)  # tmux tells uses apart by whole seconds here
            await settle(lambda: server.clients()[mac][0] == "other")
            server.run("switch-client", "-c", server.run("list-clients", "-f", f"#{{==:#{{client_pid}},{mac}}}",
                                                          "-F", "#{client_tty}").strip(), "-t", "other")
            await asyncio.sleep(1.1)
            await terminal.write(b"typed\r")
            await settle(lambda: server.screen("%2") == ["typed", "typed"])
            await terminal.end()
            assert server.sessions() == ["main", "other", session]
            assert server.run("display-message", "-p", "-t", "%2", "#{session_name}") == "other\n"


async def test_no_session_is_kept_where_another_session_links_one_of_its_windows(server):
    """It would keep the programs of a session the person ends, for as long as a control client shows that window."""
    server.run("new-session", "-d", "-s", "other", "cat")
    server.run("link-window", "-d", "-s", "main:0", "-t", "other:5")
    program = int(server.run("display-message", "-p", "-t", "%3", "#{pane_pid}"))
    async with control_client(server) as closes:
        terminal, _ = await open_phone(server, Terminals(server.prefix), "%3")
        await terminal.end()
        await settle(lambda: server.sessions() == ["main", "other"])
        assert await closes() == [b"%window-close @0"]
        server.run("kill-session", "-t", "other")
        await settle(lambda: process_gone(program))


async def test_a_session_another_gateway_left_is_taken_up_by_the_next_attach(server):
    async with control_client(server):
        first, session = await open_phone(server, Terminals(server.prefix))
        await first.end()
        second, taken = await open_phone(server, Terminals(server.prefix), "%2")
        assert taken == session
        await second.end()
        assert server.sessions() == ["main", session]


@pytest.mark.parametrize("leaving", ["the-macs", "another-sessions"])
async def test_a_client_detached_beside_the_phone_takes_nothing_of_the_phones_with_it(server, leaving):
    """tmux runs the hook of a client that was detached in the session used last, which is the phone's."""
    server.run("new-session", "-d", "-s", "other", "cat")
    session = {"the-macs": "main", "another-sessions": "other"}[leaving]
    async with person_on(server, session):
        terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
        await terminal.write(b"y")
        await settle(lambda: server.screen("%0") == ["y"])
        server.run("detach-client", "-s", session)
        await settle(lambda: list(server.clients()) == [terminal.pid])
        await asyncio.sleep(0.3)
        assert layout(server)[1]
        assert await terminal.look() is Look.SHOWN
        await terminal.end()


@pytest.mark.parametrize("leaving", ["ended", "in-the-macs-session", "detached", "killed"])
async def test_nothing_of_a_phone_that_has_gone_stays_on_its_kept_session(server, leaving):
    """The person can get into that session, and their terminal can have the device the phone's had."""
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix), "%0")
        device = phone_device(server, terminal)
        if leaving == "in-the-macs-session":
            server.run("switch-client", "-c", device, "-t", "main")
        if leaving == "detached":
            server.run("detach-client", "-t", device)
        if leaving == "killed":  # as with a gateway that died: tmux alone cleans up
            os.kill(terminal.pid, signal.SIGKILL)
        else:
            await terminal.end()
        await settle(lambda: server.run("show-hooks", "-t", session) == "", 3)
        assert server.run("show-options", "-t", session) == "@agents-sidebar-phone 1\ndestroy-unattached off\n"
        assert server.run("show-options", "-w", "-t", "main:0") == ""
        await terminal.end()


async def test_the_pane_before_a_pick_is_the_phones_once_it_has_gone(server):
    """tmux's C-b ; on the Mac goes there, as it does without a phone."""
    server.run("split-window", "-d", "-h", "-t", "%1", "cat")  # with two panes tmux takes the other one, last or not
    async with MacClient(server):
        terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
        server.run("select-pane", "-t", "%1")
        await terminal.end()
        await settle(lambda: server.run("show-options", "-w", "-t", "main:0") == "")
        server.run("last-pane", "-t", "main:0")
        assert server.run("display-message", "-p", "-t", "main:0", "#{pane_id}") == "%0\n"


async def test_a_phones_pane_that_is_killed_leaves_nothing_on_its_window_and_no_error_on_the_persons_screen(server):
    async with person_on(server, "main") as device:
        terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
        server.run("kill-pane", "-t", "%0")
        await terminal.end()
        await settle(lambda: server.run("show-options", "-w", "-t", "main:0") == "", 3)
        shown = server.run("show-messages", "-t", device).splitlines()
        assert [line for line in shown if f" {device} message: " in line] == []


@pytest.mark.parametrize("elsewhere", ["off", "previous", "next"])
async def test_keys_typed_as_the_last_pane_of_its_session_ends_reach_no_other_session(server, tmp_path, elsewhere):
    """With these settings of the person's tmux takes a client whose session ends to another one."""
    server.run("set-option", "-g", "detach-on-destroy", elsewhere)
    typed = tmp_path / "typed"
    server.run("new-session", "-d", "-s", "other", f"stty raw -echo; exec cat -u > {typed}")
    await settle(typed.exists)
    server.run("kill-pane", "-a", "-t", "%0")
    server.run("kill-window", "-a", "-t", "main:0")
    terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
    server.run("kill-pane", "-t", "%0")
    await settle(lambda: terminal.pid not in server.clients(), 3)
    with contextlib.suppress(NotRunning):
        await terminal.write(b"yes\r")
    await asyncio.sleep(0.3)
    assert typed.read_bytes() == b""
    await terminal.end()


async def test_a_tab_put_before_the_phones_ends_its_terminal(server):
    """The phone's session keeps its place in the row of tabs, which is another tab's then."""
    terminal, _ = await open_phone(server, Terminals(server.prefix), "%2")
    assert await terminal.look() is Look.SHOWN
    server.run("new-window", "-d", "-a", "-t", "main:0", "cat")
    assert await terminal.look() is Look.ANOTHER_PICKED
    await terminal.end()


async def test_a_phone_that_went_to_the_macs_own_session_is_no_longer_on_its_terminal(server):
    """What the person picks there takes its keys along, also while it still shows the same pane."""
    terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
    server.run("switch-client", "-c", phone_device(server, terminal), "-t", "main")
    assert await terminal.look() is Look.ANOTHER_PICKED
    await terminal.end()


async def test_a_kept_session_renamed_as_the_next_terminal_takes_it_up_still_shows_the_pane(server, monkeypatch):
    """A rename typed in a pane can land between the choice of the kept session and the attach to it."""
    claim = phone_terminal._PhoneSessions.claim

    async def claim_then_rename(self, pane):
        chosen = await claim(self, pane)
        if chosen[1]:
            server.run("rename-session", "-t", chosen[0], "work")
        return chosen

    monkeypatch.setattr(phone_terminal._PhoneSessions, "claim", claim_then_rename)
    terminals = Terminals(server.prefix)
    async with control_client(server):
        first, _ = await open_phone(server, terminals)
        await first.end()
        second, taken = await open_phone(server, terminals, "%2")
        assert taken == "work"
        await second.end()


async def test_kept_session_with_a_client_of_its_own_stays_and_is_not_reused(server):
    terminals = Terminals(server.prefix)
    async with control_client(server):
        first, session = await open_phone(server, terminals)
        await first.end()
        assert server.sessions() == ["main", session]
    async with MacClient(server, session) as pid:
        second, other = await open_phone(server, terminals, "%2")
        assert other != session
        await second.end()
        assert server.sessions() == ["main", session]
        assert server.clients()[pid][0] == session


async def test_a_pane_means_the_kept_session_while_the_person_is_on_it(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        await asyncio.sleep(1.1)  # tmux tells uses apart by whole seconds here
        async with MacClient(server, session):
            for _ in range(5):
                await asyncio.sleep(0.2)
                assert server.run("display-message", "-p", "-t", "%1", "#{session_name}").strip() == session


async def test_an_attach_takes_no_session_that_a_look_is_removing(server, monkeypatch, tmp_path):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    terminals = Terminals(tmux_with(tmp_path, 'case "$*" in *kill-session*) sleep 0.5;; esac'))
    async with control_client(server):
        first, session = await open_phone(server, terminals)
        await first.end()
        assert server.sessions() == ["main", session]
    await asyncio.sleep(0.3)
    assert server.sessions() == ["main", session]
    second, other = await open_phone(server, terminals)
    assert other != session and server.sessions() == ["main", other]
    await second.end()


async def test_end_leaves_a_phone_session_another_client_is_on_until_that_client_goes(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    terminal, session = await open_phone(server, Terminals(server.prefix))
    async with MacClient(server, session) as pid:
        await terminal.end()
        await asyncio.sleep(0.3)
        assert server.clients()[pid][0] == session
    await settle(lambda: server.sessions() == ["main"])


async def test_a_pane_the_kept_session_does_not_have_gets_a_session_of_its_own(server):
    server.run("new-session", "-d", "-s", "other", "cat")
    terminals = Terminals(server.prefix)
    async with control_client(server):
        first, session = await open_phone(server, terminals)
        await first.end()
        second, other = await open_phone(server, terminals, "%3")
        assert other != session
        await second.end()
        assert server.sessions() == ["main", "other", session]


async def test_end_removes_a_phone_session_left_by_another_gateway_only(server, monkeypatch):
    """A session is the phone's by the option the gateway sets on it, whatever its name says."""
    monkeypatch.setattr(phone_terminal, "END_GRACE", 10)  # the end's own look is what is asked about
    for name in ("left-by-a-gateway", "phone-012345abcdef"):
        server.run("new-session", "-d", "-s", name, "-t", "main")
    server.run("set-option", "-t", "=left-by-a-gateway:", "@agents-sidebar-phone", "1")
    terminal, _ = await open_phone(server, Terminals(server.prefix))
    await terminal.end()
    assert server.sessions() == ["main", "phone-012345abcdef"]


async def test_two_attaches_cannot_take_the_same_kept_session(server):
    terminals = Terminals(server.prefix)
    async with control_client(server):
        first, session = await open_phone(server, terminals)
        await first.end()
        assert server.sessions() == ["main", session]
        (_, a), (_, b) = await asyncio.gather(open_phone(server, terminals), open_phone(server, terminals, "%2"))
        assert a != b and session in (a, b)
        await terminals.end_all()


async def test_end_removes_the_phones_own_session_even_one_set_to_outlive_its_client(server):
    """The end removes the phone's session by its id, whatever its options say, and only that session."""
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    await terminal.attach()
    await settle(lambda: len(server.clients()) == 1)
    [(session, *_)] = server.clients().values()
    server.run("set-option", "-t", session, "destroy-unattached", "off")
    await terminal.end()
    await settle(lambda: server.sessions() == ["main"])
    assert server.panes() == ["%0", "%1", "%2"]

async def test_end_kills_a_client_whose_server_has_stopped_answering(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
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


async def test_a_silent_server_costs_no_descriptors_and_its_sessions_go_once_it_answers(server, monkeypatch):
    """A server that answers nothing holds on to what each client sent to look at it passed along, and looks go on
    every few seconds for as long as it is silent."""
    async def fewest_descriptors():
        # A look has two files of its own open while it runs: the fewest are those open between looks.
        counts = []
        for _ in range(40):
            counts.append(len(os.listdir("/dev/fd")))
            await asyncio.sleep(0.01)
        return min(counts)

    terminals = Terminals(server.prefix)
    both = [(await open_phone(server, terminals, pane))[0] for pane in ("%0", "%1")]
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")
    try:
        with server.held(folder), monkeypatch.context() as pace:
            pace.setattr(phone_terminal, "END_GRACE", 0.1)
            pace.setattr(phone_terminal, "PANE_CHECK_TIMEOUT", 0.1)
            pace.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.05)
            await asyncio.gather(*(terminal.end() for terminal in both))
            descriptors = await fewest_descriptors()
            await asyncio.sleep(0.6)
            assert await fewest_descriptors() == descriptors
    finally:
        shutil.rmtree(folder)
    await settle(lambda: server.sessions() == ["main"])


def tmux_with(folder, line):
    """A tmux that runs `line` of shell first, its arguments in "$*"."""
    path = folder / "tmux"
    path.write_text(f'#!/bin/sh\n{line}\nexec {TMUX} "$@"\n')
    path.chmod(0o755)
    return [str(path)]


async def test_a_look_that_fails_is_reported_once_and_the_session_still_goes(server, monkeypatch, tmp_path):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.05)
    failing = tmp_path / "failing"
    tmux = tmux_with(tmp_path, f'case "$*" in *list-sessions*) [ -e {failing} ] && echo "no luck" >&2 && exit 1;; esac')
    terminal, session = await open_phone(server, Terminals(tmux))
    reported = []
    asyncio.get_running_loop().set_exception_handler(lambda loop, context: reported.append(str(context["exception"])))
    failing.touch()
    await terminal.end()
    await asyncio.sleep(0.5)
    assert server.sessions() == ["main", session]
    assert len(reported) == 1 and reported[0].endswith("exited 1: no luck")
    failing.unlink()
    await settle(lambda: server.sessions() == ["main"])
    assert len(reported) == 1


async def test_a_server_left_with_no_session_stops_the_looks_and_reports_nothing(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.05)
    reported = []
    asyncio.get_running_loop().set_exception_handler(lambda loop, context: reported.append(str(context["exception"])))
    server.run("set-option", "-g", "exit-empty", "off")
    async with control_client(server):
        terminal, session = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        assert server.sessions() == ["main", session]
        server.run("kill-session", "-t", session)
        server.run("kill-session", "-t", "main")
    await asyncio.sleep(0.5)
    assert server.run("list-sessions", check=False) == ""
    assert reported == []


async def test_a_pairing_holds_four_terminals_and_an_end_frees_a_place(server):
    terminals = Terminals(server.prefix)
    held = [terminals.create("pairing-a", "%1", server.socket) for _ in range(4)]
    for terminal in held:
        assert await terminal.attach() is None
    assert terminals.create("pairing-a", "%2", server.socket) == Refused("limit")
    other = terminals.create("pairing-b", "%2", server.socket)
    assert isinstance(other, phone_terminal.Terminal)
    await held[0].end()
    fifth = terminals.create("pairing-a", "%2", server.socket)
    assert isinstance(fifth, phone_terminal.Terminal)
    assert await fifth.attach() is None
    assert terminals.create("pairing-a", "%2", server.socket) == Refused("limit")
    for terminal in [*held[1:], other, fifth]:
        await terminal.end()


async def test_a_fifth_terminal_ends_its_pairings_oldest_one_never_attached(server):
    terminals = Terminals(server.prefix)
    another_phones = terminals.create("pairing-b", "%1", server.socket)
    attached = terminals.create("pairing-a", "%1", server.socket)
    assert await attached.attach() is None
    await settle(lambda: attached.pid in server.clients())
    waiting = [terminals.create("pairing-a", "%2", server.socket) for _ in range(3)]
    fifth = terminals.create("pairing-a", "%2", server.socket)
    assert isinstance(fifth, phone_terminal.Terminal)
    assert await waiting[0].attach() == Refused("ended")
    assert [terminals.get(terminal.id, "pairing-a") for terminal in [attached, *waiting, fifth]] == [
        attached, None, waiting[1], waiting[2], fifth]
    assert terminals.get(another_phones.id, "pairing-b") is another_phones
    assert attached.pid in server.clients()
    await terminals.end_all()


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


def layout(server):
    """[(pane, width, height), whether the window shows one pane alone] of main's first window."""
    rows = [line.split() for line in server.run("list-panes", "-t", "main:0", "-F", "#{pane_id} #{pane_width} "
                                                "#{pane_height} #{window_zoomed_flag}").splitlines()]
    return [(pane, int(width), int(height)) for pane, width, height, _ in rows], rows[0][3] == "1"


@pytest.mark.parametrize("ending", ["the terminal ends", "its client is killed", "its client goes to another session first",
                                    "its session is ended"])
async def test_the_phone_sees_its_pane_alone_and_the_split_comes_back_as_it_was(server, ending):
    server.run("select-layout", "-t", "main:0", "even-horizontal")
    server.run("resize-pane", "-t", "%1", "-x", "29")
    async with MacClient(server):
        before = layout(server)
        assert before == ([("%0", 90, 39), ("%1", 29, 39)], False)
        terminal, session = await open_phone(server, Terminals(server.prefix), "%0")
        assert terminal.resize(46, 30) is None
        await settle(lambda: layout(server)[1] and layout(server)[0][0] == ("%0", 46, 29))
        if ending == "its client is killed":
            os.kill(terminal.pid, signal.SIGKILL)
        elif ending == "its session is ended":
            server.run("kill-session", "-t", session)
        elif ending == "its client goes to another session first":
            server.run("new-session", "-d", "-s", "elsewhere", "cat")
            tty = next(line.split()[1] for line in server.run("list-clients", "-F", "#{client_pid} #{client_tty}").splitlines()
                       if line.split()[0] == str(terminal.pid))
            server.run("switch-client", "-c", tty, "-t", "elsewhere")
        await terminal.end()
        await settle(lambda: layout(server) == before)
        assert server.run("show-options", "-w", "-t", "main:0") == ""


async def test_a_pane_the_person_shows_alone_stays_so_when_the_phone_leaves(server):
    async with MacClient(server):
        server.run("resize-pane", "-Z", "-t", "%1")
        terminal, _ = await open_phone(server, Terminals(server.prefix))
        await terminal.end()
        await settle(lambda: [row[0] for row in server.clients().values()] == ["main"])
        assert layout(server)[1] and server.run("display-message", "-p", "-t", "main:0", "#{pane_id}") == "%1\n"


async def test_a_pane_stays_alone_until_the_last_terminal_on_it_leaves(server):
    """The app opens the next pane's terminal while the one before still ends, and two devices can be on one pane."""
    server.run("resize-pane", "-t", "%1", "-y", "9")
    async with MacClient(server):
        before = layout(server)
        assert before == ([("%0", 120, 29), ("%1", 120, 9)], False)
        terminals = Terminals(server.prefix)
        first, _ = await open_phone(server, terminals, "%0")
        assert first.resize(46, 10) is None
        await settle(lambda: layout(server)[0][0] == ("%0", 46, 9))
        second, _ = await open_phone(server, terminals, "%1")
        third, _ = await open_phone(server, terminals, "%1")
        for leaving, left in ((first, 3), (second, 2)):
            await leaving.end()
            await settle(lambda: len(server.clients()) == left)
            assert layout(server)[1], f"{leaving.pane_id}'s end gave {third.pane_id} its neighbour back"
        await third.end()
        await settle(lambda: layout(server) == before)


async def test_a_person_in_the_phones_kept_session_does_not_keep_the_pane_alone(server):
    """A plain `tmux attach` can land in the session the gateway keeps for the next terminal."""
    async with control_client(server):
        terminals = Terminals(server.prefix)
        before = layout(server)
        gone, kept = await open_phone(server, terminals, "%0")
        await gone.end()
        await settle(lambda: layout(server) == before)
        async with MacClient(server, kept):
            terminal, session = await open_phone(server, terminals, "%0")
            assert session != kept and layout(server)[1]
            await terminal.end()
            await settle(lambda: not layout(server)[1])


@pytest.mark.parametrize("change", ["a pane opens", "a hidden pane closes"])
async def test_a_pane_opened_or_closed_beside_the_phones_leaves_it_alone(server, change):
    """An agent opens a pane for a teammate, or a teammate's closes: tmux ends the zoom for either."""
    server.run("split-window", "-d", "-t", "%1", "cat")
    terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
    watching = asyncio.ensure_future(terminal.keep_pane_alone())
    if change == "a pane opens":
        server.run("split-window", "-d", "-t", "%0", "cat")
    else:
        server.run("kill-pane", "-t", "%1")
    assert not layout(server)[1]
    await settle(lambda: layout(server)[1])
    assert server.run("display-message", "-p", "-t", "main:0", "#{pane_id}") == "%0\n"
    await terminal.end()
    await settle(lambda: not layout(server)[1])
    assert server.run("show-options", "-w", "-t", "main:0") == ""
    watching.cancel()


async def test_a_pane_the_person_goes_to_ends_the_phones_zoom_for_good(server):
    """The person at the Mac splits the tab and types into the new pane, which must not vanish under them."""
    terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
    watching = asyncio.ensure_future(terminal.keep_pane_alone())
    opened = server.run("split-window", "-t", "%0", "-P", "-F", "#{pane_id}", "cat").strip()
    await asyncio.sleep(phone_terminal.PANE_CHECK_SECONDS + 1)
    assert not layout(server)[1] and server.run("display-message", "-p", "-t", "main:0", "#{pane_id}").strip() == opened
    server.run("select-pane", "-t", "%0")
    await asyncio.sleep(phone_terminal.PANE_CHECK_SECONDS + 1)
    assert not layout(server)[1]
    await terminal.end()
    watching.cancel()


async def test_sizes_the_person_gives_the_panes_while_the_phone_is_on_stay_when_they_go_to_the_other_pane(server):
    server.run("select-layout", "-t", "main:0", "even-horizontal")
    server.run("resize-pane", "-t", "%1", "-x", "29")
    mac = MacClient(server)
    async with mac:
        terminal, _ = await open_phone(server, Terminals(server.prefix), "%0")
        watching = asyncio.ensure_future(terminal.keep_pane_alone())
        os.write(mac.master, b"\x02z")  # tmux's own keys, typed on the Mac: the window takes the Mac's size again
        await settle(lambda: layout(server) == ([("%0", 90, 39), ("%1", 29, 39)], False))
        server.run("resize-pane", "-t", "%0", "-x", "50")
        given = layout(server)
        assert given == ([("%0", 50, 39), ("%1", 69, 39)], False)
        await asyncio.sleep(phone_terminal.PANE_CHECK_SECONDS + 1)
        server.run("select-pane", "-t", "%1")
        assert await asyncio.wait_for(watching, 5) is phone_terminal.Look.ANOTHER_PICKED
        await terminal.end()
        await settle(lambda: server.run("show-options", "-w", "-t", "main:0") == "")
        assert layout(server) == given


async def test_an_end_while_the_attach_looks_for_a_kept_session_starts_no_client(server):
    terminals = Terminals(server.prefix)
    terminal = terminals.create("pairing-a", "%1", server.socket)
    attaching = asyncio.ensure_future(terminal.attach())
    await asyncio.sleep(0)  # the attach is now waiting for its look at the server
    await terminal.end()
    assert await attaching == Refused("ended")
    with pytest.raises(phone_terminal.NotRunning):
        terminal.pid
    assert server.sessions() == ["main"]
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
    """The phone's session once its client runs, set to outlive that client, as the attach's last command sets it."""
    await settle(lambda: len(server.clients()) == 1)
    [(session, *_)] = server.clients().values()
    server.run("set-option", "-t", session, "destroy-unattached", "off")
    return session


async def test_an_end_that_lands_while_the_client_starts_removes_the_phones_session(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
    started, go = spawn_held(monkeypatch)
    terminal = Terminals(server.prefix).create("pairing-a", "%1", server.socket)
    attaching = asyncio.ensure_future(terminal.attach())
    await started.wait()
    await outliving_session(server)
    await terminal.end()
    go.set()
    await attaching
    assert process_gone(terminal.pid)
    await settle(lambda: server.sessions() == ["main"])
    assert server.clients() == {}


async def test_an_attach_cancelled_while_its_client_starts_removes_the_phones_session(server, monkeypatch):
    monkeypatch.setattr(phone_terminal, "KEPT_CHECK_SECONDS", 0.1)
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
