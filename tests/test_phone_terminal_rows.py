# ABOUTME: The daemon's rows name a session's tmux pane as `%<n>` when this Mac's own tmux server holds it, so a phone
# ABOUTME: can open a terminal on it; a pane of a server elsewhere, or no pane, names none.
import asyncio
import os
import shlex
import shutil
import tempfile

import phone_terminal

# The sidebar module test_rebuild loads for its fakes, with its fixture that points every file a rebuild reads at
# the test's own folder.
from test_rebuild import NoWindows, Session, Tab, Window, bridge, one_session, own_settings, sidebar  # noqa: F401
from test_phone_terminal import CLEAN_ENV, TMUX, Server, home_of_the_tests_own, settle  # noqa: F401


class LocalTmuxPane(Session):
    async def async_get_variable(self, name):
        return {"tmuxWindowPane": 72, "path": "/Users/x/atlas", "tty": "/dev/ttys008"}.get(name)


class RemoteTmuxPane(Session):
    async def async_get_variable(self, name):
        return {"tmuxWindowPane": 4, "jobName": "ssh", "path": "/Users/x/elsewhere"}.get(name)


def rows_of(b):
    sessions = asyncio.run(b.read_sessions())
    return [row for group in sidebar.snapshot(sessions, here="desk")["groups"] for row in group["rows"]]


def test_a_pane_of_this_macs_tmux_server_names_its_pane_id_and_its_servers_socket_on_its_row(monkeypatch):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {72: {"job": None, "tty": "ttys011", "path": "/Users/x/atlas", "server": 1111,
                                "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    b.app = one_session(LocalTmuxPane())
    [row] = rows_of(b)
    assert (row["tmux_pane"], row["tmux_socket"]) == ("%72", "/private/tmp/scratch-tmux/default")


def test_a_session_outside_tmux_names_no_pane(monkeypatch):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {72: {"job": None, "tty": "ttys011", "path": "/Users/x/atlas", "server": 1111,
                                "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    b.app = one_session(Session())
    [row] = rows_of(b)
    assert "tmux_pane" not in row


def test_a_pane_this_macs_server_does_not_list_names_no_pane(monkeypatch):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (({}, {}, {}, {}), {}, {}, {}, {}, {}))
    b.app = one_session(LocalTmuxPane())
    [row] = rows_of(b)
    assert "tmux_pane" not in row


def test_a_pane_of_a_tmux_server_elsewhere_names_no_pane_even_where_a_local_pane_has_its_number(monkeypatch):
    """Pane numbers start at zero on every server: %4 here is another pane than %4 on the other machine."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {4: {"job": "claude", "path": "/Users/x/atlas", "tty": "ttys004", "server": 1111,
                               "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar, "local_host", lambda: "desk")

    async def tables(ids):
        return {"there": {"host": "box", "server": 2222, "socket": "/private/tmp/scratch-tmux/default",
                          "panes": {4: {"tty": "ttys005", "path": "/srv/app"}}}}
    b.read_tmux_tables = tables
    tab = type("RemoteTab", (Tab,), {"sessions": (RemoteTmuxPane(),), "tmux_connection_id": "there"})
    window = type("W", (Window,), {"tabs": (tab(),)})
    b.app = type("A", (NoWindows,), {"terminal_windows": (window(),)})()
    [row] = rows_of(b)
    assert "tmux_pane" not in row


class IntegrationPane(Session):
    """A pane of iTerm2's tmux integration: iTerm2 names its pane and has no terminal of its own for it."""
    async def async_get_variable(self, name):
        return {"tmuxWindowPane": 72, "path": "/Users/x/atlas"}.get(name)


def connected(b, monkeypatch, table):
    """The session's tab on a tmux integration whose server answers with `table`, on a Mac named desk whose default
    tmux server, pid 1111, lists %72."""
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {72: {"job": None, "tty": "ttys011", "path": "/Users/x/atlas", "server": 1111,
                                "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar, "local_host", lambda: "desk")

    async def tables(ids):
        return {"conn": table}
    b.read_tmux_tables = tables
    tab = type("ConnectedTab", (Tab,), {"sessions": (IntegrationPane(),), "tmux_connection_id": "conn"})
    window = type("W", (Window,), {"tabs": (tab(),)})
    b.app = type("A", (NoWindows,), {"terminal_windows": (window(),)})()


def test_a_pane_of_a_tmux_integration_with_this_macs_default_server_names_its_pane_id(monkeypatch):
    b = bridge(monkeypatch, [])
    connected(b, monkeypatch, {"host": "desk", "server": 1111, "socket": "/private/tmp/scratch-tmux/default",
                               "panes": {72: {"tty": "ttys011", "path": "/Users/x/atlas"}}})
    [row] = rows_of(b)
    assert row["tmux_pane"] == "%72"


def test_a_pane_of_another_server_under_this_macs_name_names_no_pane(monkeypatch):
    """A second server here (tmux -L other -CC), or a machine elsewhere that shares this Mac's short name: its %72 is
    another pane than the default server's %72, which the gateway would attach to."""
    b = bridge(monkeypatch, [])
    connected(b, monkeypatch, {"host": "desk", "server": 3333, "socket": "/private/tmp/scratch-tmux/other",
                               "panes": {72: {"tty": "ttys019", "path": "/Users/x/other"}}})
    [row] = rows_of(b)
    assert "tmux_pane" not in row


def test_a_namesake_machine_elsewhere_gives_its_folder_and_host_and_no_terminal_of_its_own(monkeypatch, tmp_path):
    """A machine elsewhere under this Mac's name: its server's socket answers nothing here, so its %72 gives the
    folder and the host, as any machine elsewhere does, and never its own terminal, which names none here."""
    b = bridge(monkeypatch, [])
    connected(b, monkeypatch, {"host": "desk", "server": 3333, "socket": str(tmp_path / "default"),
                               "panes": {72: {"tty": "ttys019", "path": "/srv/app"}}})
    [row] = rows_of(b)
    assert ("tty" in row, row["host"], row["label"], "tmux_pane" in row) == (False, "desk", "/srv/app", False)


def test_a_second_tmux_server_on_this_mac_gives_its_own_panes_terminal_and_names_no_pane(
        monkeypatch, lets_into_this_machines_home):
    """tmux -L other -CC here: its socket answers with its pid, so its %0 is a pane of this Mac, with its own
    terminal; the gateway attaches only to the default server's panes, so the row names none."""
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    # The test judges an answer, not its time: a loaded machine can take over a second to start a tmux client.
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 10)
    # The daemon asks the socket through a tmux client it hands no HOME, which starts no server and writes nothing.
    lets_into_this_machines_home(sidebar.local_tmux())
    second = Server(env=dict(CLEAN_ENV, TMUX_TMPDIR=folder, HOME=os.environ["HOME"]))
    try:
        second.run("new-session", "-d", "-s", "main", "cat")
        socket_path = second.run("display-message", "-p", "#{socket_path}").strip()
        pid = int(second.run("display-message", "-p", "#{pid}"))
        tty = second.run("display-message", "-p", "-t", "%0", "#{pane_tty}").strip().removeprefix("/dev/")
        b = bridge(monkeypatch, [])
        connected(b, monkeypatch, {"host": "desk", "server": pid, "socket": socket_path,
                                   "panes": {72: {"tty": tty, "path": "/Users/x/other"}}})
        [row] = rows_of(b)
        assert (row["tty"], "host" in row, row["label"], "tmux_pane" in row) == (tty, False, "/Users/x/other", False)
        # The same socket under a pid that is not its server's is not this Mac's.
        connected(b, monkeypatch, {"host": "desk", "server": pid + 1, "socket": socket_path,
                                   "panes": {72: {"tty": tty, "path": "/Users/x/other"}}})
        [row] = rows_of(b)
        assert ("tty" in row, row["host"]) == (False, "desk")
    finally:
        second.run("kill-server", check=False)
        shutil.rmtree(folder)


async def attach_once(socket_path, reached, passed_over):
    terminal = phone_terminal.Terminals([TMUX]).create("pairing-a", "%0", socket_path)
    await terminal.attach()
    await settle(lambda: len(reached.clients()) == 1)
    assert passed_over.run("list-clients") == ""
    await terminal.end()


def test_the_socket_the_daemon_lists_a_pane_from_takes_a_terminal_there_whatever_the_gateway_inherits(monkeypatch):
    """The daemon's own listing and a tmux integration's table name the default server's pid and socket alike, and a
    terminal at that socket reaches that server where the gateway's own TMUX_TMPDIR names another."""
    for name in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(name, raising=False)
    folders = [tempfile.mkdtemp(prefix="pt-", dir="/private/tmp") for _ in range(2)]  # socket paths stay short
    daemons, gateways = (Server([TMUX, "-f", "/dev/null"], dict(CLEAN_ENV, TMUX_TMPDIR=folder)) for folder in folders)
    try:
        for each in (daemons, gateways):
            each.run("new-session", "-d", "-s", "main", "cat")
        monkeypatch.setenv("TMUX_TMPDIR", folders[0])
        [pane] = sidebar.read_tmux_panes("").values()
        pid = int(daemons.run("display-message", "-p", "#{pid}"))
        assert (pane["server"], pane["socket"]) == (pid, os.path.join(folders[0], f"tmux-{os.getuid()}", "default"))
        table = sidebar.parse_tmux_table(daemons.run(*shlex.split(sidebar.TMUX_TABLE_COMMAND)))
        assert (table["server"], table["socket"]) == (pid, pane["socket"])
        monkeypatch.setenv("TMUX_TMPDIR", folders[1])
        asyncio.run(attach_once(pane["socket"], daemons, gateways))
    finally:
        for each in (daemons, gateways):
            each.run("kill-server", check=False)
        for folder in folders:
            shutil.rmtree(folder)
