# ABOUTME: Which tmux servers that iTerm2's tmux connections name the daemon takes as this Mac's own: only one at a
# ABOUTME: socket in this user's own tmux folder that answers, within its limit, with the pid its table names.
import asyncio
import os
import shutil
import stat
import tempfile
import time
from types import SimpleNamespace

import pytest

# The sidebar module test_rebuild loads for its fakes, with its fixture that points every file a rebuild reads at
# the test's own folder.
from test_rebuild import bridge, own_settings, sidebar  # noqa: F401
from test_phone_terminal import CLEAN_ENV, TMUX, Server, home_of_the_tests_own  # noqa: F401


@pytest.fixture
def tmux_here(monkeypatch, lets_into_this_machines_home):
    """A tmux server of the test's own in this user's tmux folder, under a TMUX_TMPDIR the daemon and the server
    share and nothing else uses. The daemon asks its socket through a tmux client it hands no HOME, and a client
    that starts no server writes nothing under the one it finds."""
    lets_into_this_machines_home(sidebar.local_tmux())
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    for name in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(name, raising=False)
    server = Server(env=dict(CLEAN_ENV, TMUX_TMPDIR=folder, HOME=os.environ["HOME"]))
    try:
        server.run("new-session", "-d", "-s", "main", "cat")
        server.socket = server.run("display-message", "-p", "#{socket_path}").strip()
        server.pid = int(server.run("display-message", "-p", "#{pid}"))
        server.folder = folder
        assert os.path.dirname(server.socket) == os.path.join(folder, f"tmux-{os.getuid()}")
        yield server
    finally:
        try:
            server.run("kill-server", check=False)
        finally:
            shutil.rmtree(folder)


@pytest.fixture
def asks(tmp_path, monkeypatch, lets_into_this_machines_home):
    """The tmux the daemon runs: one that notes each run and the environment it was handed, then is the real tmux."""
    log, seen = tmp_path / "asked", tmp_path / "environment"
    tmux = tmp_path / "tmux"
    tmux.write_text(f"#!/bin/sh\necho asked >> '{log}'\nenv > '{seen}'\nexec '{TMUX}' \"$@\"\n")
    tmux.chmod(0o755)
    lets_into_this_machines_home(str(tmux))
    monkeypatch.setattr(sidebar, "TMUX_PATHS", (str(tmux),))
    # These tests judge an answer, not its time: a loaded machine can take over a second to start a tmux client.
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 10)
    return SimpleNamespace(count=lambda: len(log.read_text().splitlines()) if log.exists() else 0,
                           environment=lambda: seen.read_text())


def table(socket_path, pid):
    return {"host": "desk", "server": pid, "socket": socket_path, "panes": {}}


def servers_here(b, *tables, local=None):
    """One rebuild's servers here, for connections that answer with these tables, on a Mac named desk; never
    longer than a minute, a guard against a hang only: a loaded machine stalls one ask for seconds now and then."""
    return asyncio.run(asyncio.wait_for(
        b.tmux_servers_here({f"conn-{n}": each for n, each in enumerate(tables)}, "desk", local or {}), 60))


def test_a_server_in_this_users_tmux_folder_is_here_under_the_pid_it_answers_and_no_other(
        monkeypatch, tmux_here, asks):
    b = bridge(monkeypatch, [])
    here = servers_here(b, table(tmux_here.socket, tmux_here.pid + 1), table(tmux_here.socket, tmux_here.pid))
    assert (here, asks.count()) == ({(tmux_here.socket, tmux_here.pid)}, 1)


@pytest.mark.parametrize("named", ["outside the folder", "a link in the folder", "a folder others can read"])
def test_a_socket_outside_this_users_closed_tmux_folder_is_never_asked(monkeypatch, tmux_here, asks, named):
    """A machine elsewhere under this Mac's name may name any path here; only this user's own tmux sockets are
    asked who serves them."""
    elsewhere = os.path.join(tmux_here.folder, "elsewhere")
    os.mkdir(elsewhere, 0o700)
    other = Server([TMUX, "-S", os.path.join(elsewhere, "s"), "-f", "/dev/null"], tmux_here.env)
    other.run("new-session", "-d", "-s", "main", "cat")
    other_pid = int(other.run("display-message", "-p", "#{pid}"))
    socket_folder = os.path.dirname(tmux_here.socket)
    try:
        if named == "outside the folder":
            socket_path, pid = os.path.join(elsewhere, "s"), other_pid
        elif named == "a link in the folder":
            socket_path, pid = os.path.join(socket_folder, "link"), other_pid
            os.symlink(os.path.join(elsewhere, "s"), socket_path)
        else:
            socket_path, pid = tmux_here.socket, tmux_here.pid
            os.chmod(socket_folder, 0o750)
        b = bridge(monkeypatch, [])
        assert (servers_here(b, table(socket_path, pid)), asks.count()) == (set(), 0)
    finally:
        os.chmod(socket_folder, 0o700)
        other.run("kill-server", check=False)


def stat_of(mode, uid):
    return os.stat_result((mode, 0, 0, 1, uid, 0, 0, 0, 0, 0))


def test_a_socket_or_a_folder_of_another_user_is_not_this_users_tmux():
    """No test can make a file of another user's without root; the verdict on what the files are is its own."""
    me, socket_file, folder = os.getuid(), stat.S_IFSOCK | 0o700, stat.S_IFDIR | 0o700
    verdicts = [sidebar.own_tmux_socket(stat_of(socket_mode, socket_uid), stat_of(folder_mode, folder_uid), me)
                for socket_mode, socket_uid, folder_mode, folder_uid in (
                    (socket_file, me, folder, me),
                    (socket_file, me + 1, folder, me),
                    (socket_file, me, folder, me + 1),
                    (stat.S_IFREG | 0o700, me, folder, me),
                    (stat.S_IFLNK | 0o700, me, folder, me),
                    (socket_file, me, stat.S_IFDIR | 0o701, me),
                    (socket_file, me, stat.S_IFDIR | 0o770, me),
                    (socket_file, me, stat.S_IFLNK | 0o700, me))]
    assert verdicts == [True, False, False, False, False, False, False, False]


def test_the_question_carries_none_of_the_daemons_environment(monkeypatch, tmux_here, asks):
    """The daemon's environment holds iTerm2's API cookie; a tmux client is handed none of it."""
    monkeypatch.setenv("ITERM2_COOKIE", "cookie-of-the-test")
    monkeypatch.setenv("ITERM2_KEY", "key-of-the-test")
    b = bridge(monkeypatch, [])
    assert servers_here(b, table(tmux_here.socket, tmux_here.pid)) == {(tmux_here.socket, tmux_here.pid)}
    seen = dict(line.split("=", 1) for line in asks.environment().splitlines())
    # PWD, SHLVL and _ are the stand-in's shell's own.
    assert (sorted(seen), seen["PATH"]) == (["PATH", "PWD", "SHLVL", "_"], "/usr/bin:/bin")


def open_descriptors():
    return len(os.listdir("/dev/fd"))


def test_a_socket_that_answers_nothing_is_asked_once_for_its_hold_and_keeps_no_descriptor(
        monkeypatch, tmux_here, asks):
    """Its silence holds as an answer does, so three rebuilds start one tmux client; a client given up on at its
    limit leaves no descriptor. The limit leaves the stand-in tmux time to note its start on a loaded machine."""
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 3)
    b = bridge(monkeypatch, [])
    named = table(tmux_here.socket, tmux_here.pid)
    with tmux_here.held(tmux_here.folder):
        assert ([servers_here(b, named) for _ in range(3)], asks.count()) == ([set()] * 3, 1)
        monkeypatch.setattr(sidebar, "TMUX_SOCKET_SECONDS", 0)
        before = open_descriptors()
        assert ([servers_here(b, named) for _ in range(4)], asks.count()) == ([set()] * 4, 5)
        assert open_descriptors() == before


def test_a_socket_that_answers_nothing_is_given_up_on_at_its_limit(monkeypatch, tmux_here):
    """Judged by the quickest of three asks at a limit of five seconds: a loaded machine stalls a single ask for
    seconds now and then, never the quickest of three by a whole limit."""
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 5)
    monkeypatch.setattr(sidebar, "TMUX_SOCKET_SECONDS", 0)
    b = bridge(monkeypatch, [])
    named = table(tmux_here.socket, tmux_here.pid)
    spent = []
    with tmux_here.held(tmux_here.folder):
        for _ in range(3):
            started = time.monotonic()
            assert servers_here(b, named) == set()
            spent.append(time.monotonic() - started)
    assert 5 <= min(spent) < 10, spent


def test_a_socket_that_answers_nothing_leaves_the_rebuild_loop_free_while_it_is_asked(monkeypatch, tmux_here):
    """The question runs beside the daemon's loop, so a silent socket stalls no other task for its limit. At a
    five-second limit, as a loaded machine runs the loop's own clock late."""
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 5)
    b = bridge(monkeypatch, [])

    async def rebuild_beside_a_clock():
        ticks = 0

        async def clock():
            nonlocal ticks
            while True:
                await asyncio.sleep(0.05)
                ticks += 1
        ticking = asyncio.ensure_future(clock())
        here = await b.tmux_servers_here({"conn-0": table(tmux_here.socket, tmux_here.pid)}, "desk", {})
        ticking.cancel()
        return here, ticks

    with tmux_here.held(tmux_here.folder):
        here, ticks = asyncio.run(rebuild_beside_a_clock())
    # A hundred ticks fit in the limit; a question asked on the loop lets none through.
    assert (here, ticks >= 5) == (set(), True)


def test_a_tmux_folder_named_through_a_link_is_the_folder_the_link_names(monkeypatch, tmux_here, asks):
    """TMUX_TMPDIR may name its folder through a link, as the /tmp default does here; tmux names its sockets under
    the folder the link resolves to, and so does the daemon."""
    assert os.path.realpath("/tmp") == "/private/tmp" and tmux_here.folder.startswith("/private/tmp/")
    monkeypatch.setenv("TMUX_TMPDIR", os.path.join("/tmp", os.path.basename(tmux_here.folder)))
    b = bridge(monkeypatch, [])
    assert (servers_here(b, table(tmux_here.socket, tmux_here.pid)), asks.count()) == (
        {(tmux_here.socket, tmux_here.pid)}, 1)


def test_a_socket_is_asked_once_for_its_hold_whatever_pid_a_table_names(monkeypatch, tmux_here, asks):
    """A table elsewhere that names another pid at each rebuild costs this Mac one tmux client per socket per hold."""
    b = bridge(monkeypatch, [])
    serving = {(tmux_here.socket, tmux_here.pid)}
    rebuilds = [servers_here(b, table(tmux_here.socket, 5000 + n)) for n in range(5)]
    assert (rebuilds, asks.count()) == ([serving] * 5, 1)
    assert (servers_here(b, table(tmux_here.socket, tmux_here.pid)), asks.count()) == (serving, 1)
    monkeypatch.setattr(sidebar, "TMUX_SOCKET_SECONDS", 0)
    assert (servers_here(b, table(tmux_here.socket, 5005)), asks.count()) == (serving, 2)


#: This Mac's default server, from a tmux too old to name its socket.
SOCKETLESS_HERE = {4: {"job": None, "tty": "ttys004", "path": "/Users/x/atlas", "server": 1111, "socket": None}}


@pytest.mark.parametrize("pid, local", [(1111, True), (2222, False)], ids=["the-default-servers-pid", "another-pid"])
@pytest.mark.parametrize("beside", [False, True], ids=["alone", "beside-a-named-connection"])
def test_a_table_without_a_socket_is_the_default_server_only_by_its_pid_alone_or_beside_another(
        monkeypatch, tmp_path, pid, local, beside):
    b = bridge(monkeypatch, [])
    socketless = {"host": "desk", "server": pid, "socket": None, "panes": {4: {"tty": "ttys009", "path": "/srv/app"}}}
    tables = {"conn": socketless}
    if beside:
        tables["named"] = table(str(tmp_path / "no-server"), 3333)
    here = asyncio.run(b.tmux_servers_here(tables, "desk", SOCKETLESS_HERE))
    pane = sidebar.tmux_pane("conn", tables, 4, "desk", SOCKETLESS_HERE, here)
    assert pane == (SOCKETLESS_HERE[4] if local else {"path": "/srv/app", "host": "desk"})
