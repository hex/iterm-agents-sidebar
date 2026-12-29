# ABOUTME: Drives the daemon's end of the phone link: daemon.sock's listener, the leases it serves and their
# ABOUTME: admission, against real Unix-socket peers in a short temporary folder, the daemon's loop blocked where it matters.
import asyncio
import gc
import json
import os
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

import phone_gateway
import phone_link
import sidebar
from gateway_peer import TOKEN, StandInLaunchd, connected, daemon_at, message, presence_up, read_to_end, refusal_of, until
from test_gateway_control import control_at

JSON = "application/json"


def request_bytes(method, target, body=b""):
    return (f"{method} {target} HTTP/1.1\r\nContent-Length: {len(body)}\r\n\r\n").encode() + body


@pytest.mark.asyncio
async def test_a_peer_of_another_uid_is_closed_with_no_byte_and_no_asker_built(short_folder, monkeypatch):
    built = counting_askers(monkeypatch)
    routed = []
    async with daemon_at(short_folder, uid=os.getuid() + 1,
                         action_fn=lambda *args: routed.append(args)) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            assert await read_to_end(client) == b""
        assert built == [] and routed == []
        assert env.logs == [f"link: refused a peer of uid {os.getuid()}"]


#: A peer of daemon.sock in a process of its own: it sends argv[2], says so, then prints everything the daemon writes
#: until it ends the connection.
PEER_PROCESS = """
import socket, sys
client = socket.socket(socket.AF_UNIX)
client.connect(sys.argv[1])
client.sendall(sys.argv[2].encode("latin-1"))
print("sent", flush=True)
chunks = []
while chunk := client.recv(65536):
    chunks.append(chunk)
print(repr(b"".join(chunks)), flush=True)
"""


def peer_process(path, sent):
    """A peer process that sends `sent` on daemon.sock; Popen, so its pid is known before the loop next turns."""
    return subprocess.Popen([sys.executable, "-c", PEER_PROCESS, path, sent.decode("latin-1")],
                            stdout=subprocess.PIPE, text=True)


async def line_of(process):
    return await asyncio.wait_for(asyncio.to_thread(process.stdout.readline), 10)


def ended(process):
    process.kill()
    process.wait(10)
    process.stdout.close()


PRESENCE_OPENING = b"GET /presence HTTP/1.1\r\n\r\n"


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", [request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'),
                                  PRESENCE_OPENING + message(rev=9)], ids=["a lease", "presence"])
async def test_a_peer_of_another_pid_is_closed_with_no_byte_and_no_asker_built(short_folder, monkeypatch, sent):
    built = counting_askers(monkeypatch)
    routed = []
    async with daemon_at(short_folder, gateway=True, action_fn=lambda *args: routed.append(args)) as env:
        present, changes = env.presence.current(), list(env.changes)
        peer = peer_process(env.path, sent)
        try:
            assert await line_of(peer) == "sent\n"
            assert await line_of(peer) == "b''\n"
        finally:
            ended(peer)
        assert built == [] and routed == []
        assert env.presence.current() == present == sidebar.PresenceState("2026.11.9", phone_link.PROTOCOL, 1, None)
        assert env.changes == changes
        assert env.logs == [f"link: refused a peer of pid {peer.pid}, not the gateway's pid {os.getpid()}"]


@pytest.mark.asyncio
async def test_a_gateway_launchd_started_again_is_admitted_once_its_presence_connects_and_the_old_pid_is_not(
        short_folder):
    """launchd's answer is read again on each presence connection: the new gateway's presence comes in under the
    new pid, and the old gateway's lease after that is refused under the answer kept."""
    routed = []
    lease = request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}')
    async with daemon_at(short_folder, gateway=True, action_fn=lambda *args: routed.append(args)) as env:
        with connected(env.path) as client:
            client.sendall(lease)
            assert await read_to_end(client) == answer_bytes(200, {"ok": True})
        restarted = peer_process(env.path, PRESENCE_OPENING + message(rev=7))
        env.launchd.pid = restarted.pid
        try:
            assert await line_of(restarted) == "sent\n"
            await until(lambda: env.presence.current() == sidebar.PresenceState("2026.11.9", phone_link.PROTOCOL, 7,
                                                                                None))
            with connected(env.path) as client:
                client.sendall(lease)
                assert await read_to_end(client) == b""
        finally:
            ended(restarted)
        await until(lambda: env.presence.current() is None)
    assert len(routed) == 1
    assert env.logs == ["link: a second presence connection replaces the first",
                        f"link: refused a peer of pid {os.getpid()}, not the gateway's pid {restarted.pid}"]


@pytest.mark.asyncio
@pytest.mark.parametrize("sent", [request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'),
                                  PRESENCE_OPENING + message()], ids=["a lease", "presence"])
async def test_a_peer_is_refused_while_launchd_names_no_pid_for_the_gateway(short_folder, sent):
    async with daemon_at(short_folder, launchd_pid=None) as env:
        with connected(env.path) as client:
            client.sendall(sent)
            assert await read_to_end(client) == b""
        assert env.presence.current() is None and env.changes == []
        assert env.logs == [f"link: refused a peer of pid {os.getpid()}: launchd names no pid for the gateway's job"]


#: launchctl print's answers for a job, as the fake launchctl gives them: what it prints, its exit, and whether it
#: hangs; and what the daemon makes of each.
LAUNCHCTL_ANSWERS = {
    "running": ("printf '%s = {\\n\\tstate = running\\n\\tprogram = /usr/bin/python3\\n\\tpid = 4242\\n}\\n' \"$2\"",
                4242, []),
    "loaded, not running": ("printf '%s = {\\n\\tstate = not running\\n}\\n' \"$2\"", None,
                            ["link: {launchctl} print gui/501/com.example.gateway named 0 pids"]),
    "two pids": ("printf '%s = {\\n\\tpid = 4242\\n\\tpid = 4243\\n}\\n' \"$2\"", None,
                 ["link: {launchctl} print gui/501/com.example.gateway named 2 pids"]),
    "not loaded": ("echo 'Bad request.' >&2; echo 'Could not find service in domain for user gui: 501' >&2; "
                   "exit 113", None,
                   ["link: {launchctl} print gui/501/com.example.gateway exited 113: Bad request. Could not find "
                    "service in domain for user gui: 501"]),
    "hung": ("exec sleep 60", None, ["link: {launchctl} print gui/501/com.example.gateway took over 3 s"]),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", list(LAUNCHCTL_ANSWERS))
async def test_the_gateway_pid_is_the_one_launchctl_print_names_and_none_on_anything_else(tmp_path, answer):
    script, pid, logs = LAUNCHCTL_ANSWERS[answer]
    launchctl = tmp_path / "launchctl"
    asked = tmp_path / "asked"
    launchctl.write_text(f'#!/bin/bash\nprintf "%s\\n" "$@" > {asked}\n{script}\n')
    launchctl.chmod(0o755)
    logged = []
    began = time.monotonic()
    # Ten times what a script written a moment ago takes to start on a busy Mac, and under the 5 s asserted below.
    assert await sidebar.launchd_job_pid("gui/501/com.example.gateway", logged.append, launchctl=str(launchctl),
                                         seconds=3) == pid
    assert time.monotonic() - began < 5
    assert asked.read_text() == "print\ngui/501/com.example.gateway\n"
    assert logged == [line.format(launchctl=launchctl) for line in logs]


@pytest.mark.asyncio
async def test_a_folder_that_is_not_this_users_alone_binds_nothing(short_folder):
    os.chmod(short_folder, 0o755)
    listener = sidebar.LeaseListener(None, None, sidebar.PhoneOnFlag(True), print, StandInLaunchd(os.getpid()).job_pid,
                                     folder=short_folder)
    with pytest.raises(phone_link.LinkRefused):
        await listener.start()
    assert sorted(os.listdir(short_folder)) == []


#: Another panel: it holds daemon.lock, binds daemon.sock and answers one connection on it, until killed.
OTHER_PANEL = """
import fcntl, os, socket, sys
folder = sys.argv[1]
lock = os.open(os.path.join(folder, "daemon.lock"), os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
listener = socket.socket(socket.AF_UNIX)
listener.bind(os.path.join(folder, "daemon.sock"))
listener.listen(1)
print("ready", flush=True)
conn, _ = listener.accept()
conn.sendall(b"the other panel")
conn.close()
sys.stdin.read()
"""


@pytest.mark.asyncio
async def test_a_lock_held_by_another_panel_binds_nothing_and_leaves_its_socket(short_folder):
    other = await asyncio.create_subprocess_exec(sys.executable, "-c", OTHER_PANEL, str(short_folder),
                                                 stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try:
        assert await asyncio.wait_for(other.stdout.readline(), 10) == b"ready\n"
        before = os.stat(short_folder / "daemon.sock").st_ino
        logs = []
        listener = sidebar.LeaseListener(None, None, sidebar.PhoneOnFlag(True), logs.append,
                                         StandInLaunchd(os.getpid()).job_pid, folder=short_folder)
        assert await listener.start() == sidebar.LinkHeld()
        assert listener.held is True
        assert os.stat(short_folder / "daemon.sock").st_ino == before
        with connected(str(short_folder / "daemon.sock")) as client:
            assert await read_to_end(client) == b"the other panel"
        await listener.stop()
        assert os.stat(short_folder / "daemon.sock").st_ino == before
        assert logs == ["link: daemon.lock is held by another panel; phones are served there"]
    finally:
        other.kill()
        await other.wait()


HELD_LINE = "link: daemon.lock is held by another panel; phones are served there"
TAKEN_LINE = "link: daemon.lock taken after another panel let it go; serving phones"


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_first", [False, True], ids=["take-over", "stop-while-held"])
async def test_link_after_another_panel_releases_the_lock(short_folder, monkeypatch, stop_first):
    other = await asyncio.create_subprocess_exec(sys.executable, "-c", OTHER_PANEL, str(short_folder),
                                                 stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    path = short_folder / "daemon.sock"
    logs, hellos, changes, starts = [], [], [], []
    control = control_at(short_folder, reread_fn=lambda: hellos.append("hello"), logs=logs)
    listener = None
    start = sidebar.LeaseListener.start

    async def record_start(self, *args, **kwargs):
        result = await start(self, *args, **kwargs)
        starts.append(result)
        return result

    monkeypatch.setattr(sidebar.LeaseListener, "start", record_start)
    try:
        assert await asyncio.wait_for(other.stdout.readline(), 10) == b"ready\n"
        before = path.stat().st_ino
        assert isinstance(await control.start(), phone_gateway.ControlListening)
        app = SimpleNamespace(phone_on=sidebar.PhoneOnFlag(True))
        listener = await sidebar.start_phone_link(SimpleNamespace(sidebar=app), lambda: changes.append(1),
                                                  logs.append, StandInLaunchd(os.getpid()).job_pid, folder=short_folder)
        assert starts == [sidebar.LinkHeld()]
        assert listener.held is True
        assert hellos == []
        assert logs == [HELD_LINE]
        assert sidebar.LINK_RETRY_SECONDS == 1
        await asyncio.sleep(1.25 * sidebar.LINK_RETRY_SECONDS)
        assert listener.held is True
        assert path.stat().st_ino == before
        assert hellos == []
        assert logs == [HELD_LINE]
        if stop_first:
            await listener.stop()
        other.kill()
        await other.wait()
        if stop_first:
            await asyncio.sleep(2.5 * sidebar.LINK_RETRY_SECONDS)
            assert path.stat().st_ino == before
            assert listener.listener is None
            assert listener.lock is None
            assert hellos == []
            assert logs == [HELD_LINE]
            return

        await until(lambda: not listener.held, seconds=4)
        assert listener.held is False
        assert path.stat().st_ino != before
        await until(lambda: hellos == ["hello"])
        env = SimpleNamespace(path=str(path), presence=listener.presence)
        with await presence_up(env):
            assert listener.presence.current() == sidebar.PresenceState("2026.11.9", phone_link.PROTOCOL, 1, None)
            assert changes == [1, 1]
        await until(lambda: changes == [1, 1, 1])
        assert hellos == ["hello"]
        assert logs == [HELD_LINE, TAKEN_LINE]
    finally:
        if other.returncode is None:
            other.kill()
            await other.wait()
        if listener is not None:
            await listener.stop()
        await control.stop()


def answer_bytes(status, payload, reason="OK"):
    """Server.answer's reply, as a lease carries it."""
    body = json.dumps(payload).encode()
    return (f"HTTP/1.1 {status} {reason}\r\nContent-Type: {JSON}\r\nContent-Length: {len(body)}\r\n"
            f"Cache-Control: no-store\r\nConnection: close\r\n\r\n").encode() + body


FROM_GATEWAY = sidebar.FromGateway


def counting_askers(monkeypatch):
    """-> the list of every FromGateway the daemon builds from here on."""
    built = []
    monkeypatch.setattr(sidebar, "FromGateway", lambda *args: built.append(FROM_GATEWAY(*args)) or built[-1])
    return built


@pytest.mark.asyncio
async def test_a_request_on_a_lease_is_asked_by_the_gateway(short_folder, monkeypatch):
    built = counting_askers(monkeypatch)
    askers = []
    async with daemon_at(short_folder, gateway=True, action_fn=lambda sid, verb, text, asker: askers.append(asker)) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            assert await read_to_end(client) == answer_bytes(200, {"ok": True})
    assert len(built) == 1 and askers == built
    assert type(askers[0]) is FROM_GATEWAY
    assert askers[0].phone_on is env.phone_on


@pytest.mark.asyncio
async def test_a_loopback_request_with_the_pages_token_is_the_mac(short_folder, monkeypatch):
    built = counting_askers(monkeypatch)
    askers = []
    async with daemon_at(short_folder, action_fn=lambda sid, verb, text, asker: askers.append(asker)) as env:
        port = await env.server.start()
        env.server.heartbeat_task.cancel()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            body = b'{"verb":"focus","session_id":"abc"}'
            writer.write(f"POST /action?token={TOKEN} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n"
                         f"Content-Length: {len(body)}\r\n\r\n".encode() + body)
            assert await reader.read() == answer_bytes(200, {"ok": True})
            writer.close()
        finally:
            env.server.listener.close()
            await env.server.listener.wait_closed()
    assert askers == [sidebar.FROM_MAC]
    assert built == []


@pytest.mark.asyncio
@pytest.mark.parametrize("method, target, body, refusal", [
    ("GET", "/phone", b"", "pairing is managed on the Mac"),
    ("POST", "/phone/forget", b'{"pairing":"pairing-1"}', "pairing is managed on the Mac"),
    ("POST", "/uninstall", b"{}", "uninstall stays on the Mac"),
    ("POST", "/settings", b'{"phone_access":true}', "pairing is managed on the Mac"),
    ("POST", "/settings", b'{"phone_access":false,"ui_scale":1.3}', "pairing is managed on the Mac"),
    ("POST", "/settings", b'{"phone_networks":[]}', "pairing is managed on the Mac"),
    ("POST", "/settings", b'{"phone_networks":[],"ui_scale":1.3}', "pairing is managed on the Mac"),
    ("POST", "/phone/networks/on", b'{"hardware":"02:00:5e:10:00:01","router":"192.0.2.30"}',
     "pairing is managed on the Mac"),
    ("POST", "/phone/networks/off", b'{"hardware":"02:00:5e:10:00:01","router":"192.0.2.30"}',
     "pairing is managed on the Mac"),
])
async def test_a_lease_is_refused_what_only_the_mac_may_ask(short_folder, method, target, body, refusal):
    rows = []
    async with daemon_at(short_folder, gateway=True) as env:
        # Where the Mac's own phone routes go: nothing a lease asks may reach it.
        env.app.phone_proxy = SimpleNamespace(forward=lambda *asked: rows.append(asked), say=rows.append)
        with connected(env.path) as client:
            client.sendall(request_bytes(method, target, body))
            assert await read_to_end(client) == answer_bytes(403, {"error": refusal})
    assert rows == []
    assert not (short_folder / "settings.json").exists()


def without_networks(settings):
    return {key: value for key, value in settings.items() if key != "phone_networks"}


@pytest.mark.asyncio
async def test_a_lease_is_never_shown_the_networks_turned_on_and_its_save_keeps_them(short_folder):
    entry = {"hardware": "02:00:5e:10:00:01", "router": "192.0.2.30", "since": 1796126400}
    settings = short_folder / "settings.json"
    settings.write_text(json.dumps({"phone_networks": [entry]}))
    async with daemon_at(short_folder, gateway=True) as env:
        before = json.loads(env.app.handle("GET", f"/settings?token={TOKEN}", b"")[2])
        assert before["phone_networks"] == [entry]
        with connected(env.path) as client:
            client.sendall(request_bytes("GET", "/settings"))
            assert await read_to_end(client) == answer_bytes(200, without_networks(before))
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/settings", b'{"ui_scale":1.3}'))
            assert await read_to_end(client) == answer_bytes(200, without_networks({**before, "ui_scale": 1.3}))
        # Only the Mac's own page sees the list, which the device's save left as it was.
        after = json.loads(env.app.handle("GET", f"/settings?token={TOKEN}", b"")[2])
        assert after == {**before, "ui_scale": 1.3}
    assert json.loads(settings.read_text())["phone_networks"] == [entry]


@pytest.mark.asyncio
async def test_a_lease_saves_taskmaster_settings_but_cannot_replace_the_folder_list(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        expected = without_networks(sidebar.DEFAULT_SETTINGS)
        for change in ({"taskmaster": True}, {"taskmaster_model": "haiku"}, {"taskmaster_sureness": 60},
                       {"taskmaster_wait": 5}, {"taskmaster_prompt": "Ask before merging."}):
            expected.update(change)
            with connected(env.path) as client:
                client.sendall(request_bytes("POST", "/settings", json.dumps(change).encode()))
                assert await read_to_end(client) == answer_bytes(200, expected)
            with connected(env.path) as client:
                client.sendall(request_bytes("GET", "/settings"))
                assert await read_to_end(client) == answer_bytes(200, expected)
        settings = short_folder / "settings.json"
        before = settings.read_bytes()
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/settings", b'{"taskmaster_left":["/work"],"taskmaster":false}'))
            assert await read_to_end(client) == answer_bytes(
                400, {"error": "taskmaster_left changes only through /taskmaster"})
        assert settings.read_bytes() == before


class WaitingDuty:
    def __init__(self):
        self.inside, self.release = threading.Event(), threading.Event()

    def go_back(self, pane, answer):
        self.inside.set()
        assert self.release.wait(10)
        return "Ask again."


@pytest.mark.asyncio
@pytest.mark.parametrize("disconnect", [True, False])
async def test_a_lease_lost_while_go_back_reads_the_answer_types_nothing(short_folder, disconnect):
    duty = WaitingDuty()
    calls = []
    async with daemon_at(short_folder, gateway=True, action_fn=lambda *args: calls.append(args)) as env:
        env.app.duty = duty
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/taskmaster", b'{"op":"go_back","session":"abc","id":"one"}'))
            assert await asyncio.to_thread(duty.inside.wait, 10)
            if disconnect:
                client.shutdown(socket.SHUT_WR)
            else:
                # The gateway still holds the lease open to read the refusal.
                env.phone_on.value = False
            duty.release.set()
            reply = await read_to_end(client)
            if not disconnect:
                assert reply == answer_bytes(503, {"error": "phone access changed"})
    assert calls == []


@pytest.mark.asyncio
async def test_a_lease_lost_before_leave_saves_keeps_the_settings(short_folder):
    settings = short_folder / "settings.json"
    settings.write_bytes(b'{"taskmaster":true}')
    async with daemon_at(short_folder, gateway=True) as env:
        def folder(pane):
            env.phone_on.value = False
            return str(short_folder)

        env.app.duty = SimpleNamespace(folder=folder, changed=lambda: None)
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/taskmaster", b'{"op":"leave","session":"abc","on":true}'))
            assert await read_to_end(client) == answer_bytes(503, {"error": "phone access changed"})
        assert settings.read_bytes() == b'{"taskmaster":true}'


class WaitingAccounts:
    """An accounts route that checks its admission at once, then waits in its worker thread to be released
    and checks again; each check's outcome is recorded."""

    def __init__(self):
        self.inside, self.release, self.checked = threading.Event(), threading.Event(), threading.Event()
        self.outcomes = []
        self.check = None

    def __call__(self, op, request, check):
        self.check = check
        self.outcomes.append(self.outcome(check))
        self.inside.set()
        assert self.release.wait(10)
        self.outcomes.append(self.outcome(check))
        self.checked.set()
        return None

    @staticmethod
    def outcome(check):
        try:
            check()
        except sidebar.PhoneAccessChanged:
            return "refused"
        return "admitted"


@pytest.mark.asyncio
async def test_a_thread_effect_refuses_once_the_gateway_shuts_the_lease_with_the_daemons_loop_blocked(short_folder):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            # From here to the assertion nothing awaits: the loop cannot read the lease's end, run its
            # watcher or cancel a task; only the kernel and the worker thread move.
            client.shutdown(socket.SHUT_WR)
            accounts.release.set()
            assert accounts.checked.wait(10)
            assert accounts.outcomes == ["admitted", "refused"]
            await read_to_end(client)


@pytest.mark.asyncio
async def test_the_macs_off_refuses_a_lease_the_gateway_still_holds_open_and_on_admits_it_again(short_folder):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            asker = accounts.check.asker
            env.phone_on.value = False
            assert asker.admits() is False
            env.phone_on.value = True
            assert asker.admits() is True
            accounts.release.set()
            assert await read_to_end(client) == answer_bytes(200, {"ok": True, "account": None})


def admission_of(asker):
    try:
        return asker.admits()
    except AssertionError as error:
        return str(error)


@pytest.mark.asyncio
async def test_a_byte_after_the_request_is_never_admitted_and_ends_the_lease(short_folder, capsys):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            asker = accounts.check.asker
            # The loop blocked: the byte is still in the kernel's buffer, where the peek finds it.
            client.sendall(b"x")
            assert admission_of(asker) == "the lease carried bytes after its request: b'x'"
            # The loop running: its watcher reads the byte off the lease, which a peek can no longer see.
            await asyncio.sleep(0.2)
            assert admission_of(asker) is False
            accounts.release.set()
            assert await read_to_end(client) == b""
    assert capsys.readouterr().out == "sidebar: lease protocol error, a byte after the request: b'x'\n"


@pytest.mark.asyncio
async def test_a_byte_sent_with_the_request_ends_the_lease_before_its_route_runs(short_folder, capsys):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}') + b"x")
            assert await read_to_end(client) == b""
    assert accounts.outcomes == []
    assert capsys.readouterr().out == "sidebar: lease protocol error, a byte after the request: b'x'\n"


#: The gateway in a process of its own: it opens its presence with argv[3] and says so, then, once told on stdin,
#: sends one request on a lease, says so, and waits to be killed.
GATEWAY_PROCESS = """
import socket, sys, time
presence = socket.socket(socket.AF_UNIX)
presence.connect(sys.argv[1])
presence.sendall(sys.argv[3].encode("latin-1"))
print("present", flush=True)
sys.stdin.readline()
client = socket.socket(socket.AF_UNIX)
client.connect(sys.argv[1])
client.sendall(sys.argv[2].encode("latin-1"))
print("sent", flush=True)
time.sleep(60)
"""


@pytest.mark.asyncio
async def test_a_lease_whose_gateway_was_killed_outright_refuses_once_the_process_is_gone(short_folder):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, accounts_fn=accounts) as env:
        # Not asyncio's subprocess: its child watcher would reap the process behind the test's back.
        gateway = subprocess.Popen(
            [sys.executable, "-c", GATEWAY_PROCESS, env.path,
             request_bytes("POST", "/accounts", b'{"op":"read"}').decode("latin-1"),
             (b"GET /presence HTTP/1.1\r\n\r\n" + message()).decode("latin-1")],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        env.launchd.pid = gateway.pid
        try:
            assert await asyncio.to_thread(gateway.stdout.readline) == b"present\n"
            await until(lambda: env.presence.current() is not None)
            gateway.stdin.write(b"\n")
            gateway.stdin.flush()
            assert await asyncio.to_thread(gateway.stdout.readline) == b"sent\n"
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            asker = accounts.check.asker
            assert asker.admits() is True
            # From here nothing awaits: the process is killed and reaped with the loop blocked, so only the
            # kernel can have ended the lease the worker thread then checks.
            gateway.kill()
            assert gateway.wait(10) == -9
            accounts.release.set()
            assert accounts.checked.wait(10)
            assert accounts.outcomes == ["admitted", "refused"]
            assert asker.admits() is False
        finally:
            gateway.kill()
            gateway.wait(10)
            gateway.stdin.close()
            gateway.stdout.close()


def read_reply(client):
    """One reply off a lease, by its Content-Length, leaving the lease open."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = client.recv(65536)
        assert chunk, f"the lease ended inside a reply head: {data!r}"
        data += chunk
    head, _, body = data.partition(b"\r\n\r\n")
    length = int(next(line.split(b":", 1)[1] for line in head.split(b"\r\n")
                      if line.lower().startswith(b"content-length:")))
    while len(body) < length:
        chunk = client.recv(65536)
        assert chunk, f"the lease ended inside a reply body: {body!r}"
        body += chunk
    assert len(body) == length, f"bytes past the reply: {body[length:]!r}"
    return head + b"\r\n\r\n" + body


def still_open(client, seconds=0.2):
    """Whether the daemon kept the lease open, with nothing more on it, for `seconds`."""
    client.settimeout(seconds)
    try:
        return client.recv(1, socket.MSG_PEEK) == b"never"
    except socket.timeout:
        return True
    finally:
        client.settimeout(5)


class Dispatched:
    """An action route that dispatches one task under its asker; the task waits until released. It keeps the
    asker, as a worker thread's AdmissionCheck would, so the asker's duplicate of the lease stays open."""

    def __init__(self):
        self.release = asyncio.Event()
        self.ended = []
        self.asker = None

    def __call__(self, session_id, verb, text, asker):
        self.asker = asker
        asker.dispatch(self.wait())

    async def wait(self):
        try:
            await self.release.wait()
            self.ended.append("finished")
        except asyncio.CancelledError:
            self.ended.append("cancelled")
            raise


@pytest.mark.asyncio
async def test_a_task_dispatched_under_a_lease_is_cancelled_at_the_leases_end(short_folder):
    dispatched = Dispatched()
    async with daemon_at(short_folder, gateway=True, action_fn=dispatched) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            assert await asyncio.to_thread(read_reply, client) == answer_bytes(200, {"ok": True})
            assert await asyncio.to_thread(still_open, client)
            assert dispatched.ended == []
            client.shutdown(socket.SHUT_WR)
            await until(lambda: dispatched.ended)
            assert dispatched.ended == ["cancelled"]
            assert await read_to_end(client) == b""


@pytest.mark.asyncio
async def test_a_lease_ended_before_its_reply_cancels_the_answer_and_writes_none(short_folder):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            client.shutdown(socket.SHUT_WR)
            # The daemon ends the lease with its worker thread still waiting: the answer was cancelled.
            assert await read_to_end(client) == b""
            accounts.release.set()
            assert await asyncio.to_thread(accounts.checked.wait, 10)
            assert accounts.outcomes == ["admitted", "refused"]


@pytest.mark.asyncio
async def test_a_lease_closes_only_once_its_reply_is_written_and_its_held_tasks_ended(short_folder):
    dispatched = Dispatched()
    async with daemon_at(short_folder, gateway=True, action_fn=dispatched) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            assert await asyncio.to_thread(read_reply, client) == answer_bytes(200, {"ok": True})
            assert await asyncio.to_thread(still_open, client, 0.5)
            dispatched.release.set()
            assert await read_to_end(client) == b""
            assert dispatched.ended == ["finished"]


@pytest.mark.asyncio
async def test_an_update_that_installed_restarts_once_although_its_lease_ended_mid_install(short_folder):
    inside, release = threading.Event(), threading.Event()
    restarted = []

    def take(check):
        inside.set()
        assert release.wait(10)
        return True, ""

    async with daemon_at(short_folder, gateway=True, update_fn=take, restart_fn=lambda: restarted.append("restart")) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/update", b"{}"))
            assert await asyncio.to_thread(inside.wait, 10)
            client.shutdown(socket.SHUT_WR)
            assert await read_to_end(client) == b""
            assert restarted == []
            release.set()
            await until(lambda: restarted)
            await asyncio.sleep(0.2)
            assert restarted == ["restart"]


LIVE_KEY = "dGhlIHNhbXBsZSBub25jZQ=="
#: RFC 6455's worked example: the accept its sample key asks for.
LIVE_ACCEPT = "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="
LIVE_HEAD = (b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
             b"Sec-WebSocket-Accept: " + LIVE_ACCEPT.encode() + b"\r\n\r\n")


def read_exactly(client, length):
    data = b""
    while len(data) < length:
        chunk = client.recv(length - len(data))
        assert chunk, f"the lease ended after {data!r}"
        data += chunk
    return data


async def live_lease(env):
    """A phone's /live as the gateway forwards it: the head, then nothing. -> the client, past the 101 and
    the two frames every stream starts with."""
    client = connected(env.path)
    client.sendall(f"GET /live HTTP/1.1\r\nSec-WebSocket-Key: {LIVE_KEY}\r\n\r\n".encode())
    start = (LIVE_HEAD + sidebar.live_message(sidebar.sse_frame({"groups": []}))
             + sidebar.live_message(sidebar.heartbeat_frame(True)))
    assert await asyncio.to_thread(read_exactly, client, len(start)) == start
    return client


@pytest.mark.asyncio
async def test_a_live_lease_carries_the_frames_and_ends_at_the_leases_end(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as client:
            frame = sidebar.sse_frame({"groups": [], "phone_rev": 3})
            env.server.broadcast(frame)
            assert await asyncio.to_thread(read_exactly, client, len(sidebar.live_message(frame))) \
                == sidebar.live_message(frame)
            client.shutdown(socket.SHUT_WR)
            assert await read_to_end(client) == sidebar.live_message(b"", sidebar.LIVE_CLOSE)
        assert env.server.subscribers == set()
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_byte_on_a_live_lease_ends_its_stream_as_a_protocol_error(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as client:
            # A masked ping, which the panel's own stream would answer: on a lease the gateway answers it.
            client.sendall(bytes([0x89, 0x80, 1, 2, 3, 4]))
            assert await read_to_end(client) == sidebar.live_message(b"", sidebar.LIVE_CLOSE)
        assert env.server.subscribers == set()
        assert env.logs == ["link: live lease protocol error, a byte after its head: b'\\x89'"]


@pytest.mark.asyncio
async def test_a_live_lease_with_no_websocket_key_is_a_bad_request(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with connected(env.path) as client:
            client.sendall(b"GET /live HTTP/1.1\r\n\r\n")
            assert await read_to_end(client) == b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n"
        assert env.server.subscribers == set()


@pytest.mark.parametrize("stored, expected", [({"phone_access": True}, True), ({"phone_access": False}, False),
                                              (None, False)])
def test_the_on_flag_starts_from_the_settings_file(tmp_path, stored, expected):
    settings = tmp_path / "settings.json"
    if stored is not None:
        settings.write_text(json.dumps(stored))
    app = sidebar.Sidebar(TOKEN, tmp_path / "page.html", lambda: {"groups": []}, lambda *args: None,
                          settings_path=settings)
    assert app.phone_on.value is expected


class OrderOfWrites:
    """A reply's writer that records the flag as it stands when the reply is written."""

    def __init__(self, flag):
        self.flag, self.at_write = flag, []

    def write(self, data):
        self.at_write.append(self.flag.value)

    async def drain(self):
        pass

    def close(self):
        pass


@pytest.mark.asyncio
async def test_the_macs_off_lowers_the_flag_before_it_answers(tmp_path):
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"phone_access": True}))
    seen_by_switch = []
    app = sidebar.Sidebar(TOKEN, tmp_path / "page.html", lambda: {"groups": []}, lambda *args: None,
                          settings_path=settings)
    # The word to the gateway, recorded where the proxy would say it, with the flag as it stood then.
    app.phone_proxy = SimpleNamespace(say=lambda word: seen_by_switch.append((word, app.phone_on.value)))
    assert app.phone_on.value is True
    writer = OrderOfWrites(app.phone_on)
    await sidebar.Server(app).answer("POST", f"/settings?token={TOKEN}", b'{"phone_access":false}', writer, app.handle,
                                     sidebar.FROM_MAC)
    assert writer.at_write == [False]
    assert seen_by_switch == [("switch", False)]
    assert sidebar.load_settings(settings)["phone_access"] is False


def test_the_macs_on_raises_the_flag_and_other_settings_leave_it(tmp_path):
    settings = tmp_path / "settings.json"
    app = sidebar.Sidebar(TOKEN, tmp_path / "page.html", lambda: {"groups": []}, lambda *args: None, settings_path=settings)
    assert app.phone_on.value is False
    assert app.handle("POST", f"/settings?token={TOKEN}", b'{"phone_access":true}')[0] == 200
    assert app.phone_on.value is True
    app.phone_on.value = False
    assert app.handle("POST", f"/settings?token={TOKEN}", b'{"ui_scale":1.3}')[0] == 200
    assert app.phone_on.value is False


@pytest.mark.asyncio
async def test_the_macs_off_refuses_a_lease_already_open_and_a_phone_cannot_move_the_flag(short_folder):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            asker = accounts.check.asker
            assert env.app.route("POST", "/settings", b'{"phone_access":false}', asker)[0] == 403
            assert asker.admits() is True
            assert env.app.handle("POST", f"/settings?token={TOKEN}", b'{"phone_access":false}')[0] == 200
            assert asker.admits() is False
            accounts.release.set()
            await read_to_end(client)


def unhandled_in(loop):
    """-> the list every exception no task retrieved lands in."""
    found = []
    loop.set_exception_handler(lambda _, context: found.append(context))
    return found


@pytest.mark.asyncio
async def test_a_gateway_gone_entirely_ends_the_lease_with_nothing_unhandled(short_folder, capsys):
    """Its end fully closed, a shutdown of ours finds the socket disconnected (ENOTCONN), which counts as ended."""
    dispatched = Dispatched()
    found = unhandled_in(asyncio.get_running_loop())
    async with daemon_at(short_folder, gateway=True, action_fn=dispatched) as env:
        client = connected(env.path)
        client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
        assert await asyncio.to_thread(read_reply, client) == answer_bytes(200, {"ok": True})
        client.close()
        await until(lambda: dispatched.ended)
        await asyncio.sleep(0.1)
    dispatched.asker = None
    gc.collect()
    await asyncio.sleep(0)
    assert dispatched.ended == ["cancelled"]
    assert found == []
    assert capsys.readouterr().out == ""


@pytest.mark.asyncio
async def test_a_byte_from_a_gateway_then_gone_still_cancels_what_the_lease_held(short_folder, capsys):
    dispatched = Dispatched()
    found = unhandled_in(asyncio.get_running_loop())
    async with daemon_at(short_folder, gateway=True, action_fn=dispatched) as env:
        client = connected(env.path)
        client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
        assert await asyncio.to_thread(read_reply, client) == answer_bytes(200, {"ok": True})
        client.sendall(b"x")
        client.close()
        await until(lambda: dispatched.ended)
        await asyncio.sleep(0.1)
        assert dispatched.asker.admits() is False
    dispatched.asker = None
    gc.collect()
    await asyncio.sleep(0)
    assert dispatched.ended == ["cancelled"]
    assert found == []
    assert capsys.readouterr().out == "sidebar: lease protocol error, a byte after the request: b'x'\n"


OFF_REFUSAL = "phone access changed"


@pytest.mark.asyncio
@pytest.mark.parametrize("method, target, body", [
    ("GET", "/settings", b""),
    ("POST", "/action", b'{"verb":"focus","session_id":"abc"}'),
    ("GET", "/live", b""),
], ids=["a read", "an effect", "the stream"])
async def test_with_the_macs_off_a_new_lease_is_refused_before_anything_is_routed(short_folder, method, target, body):
    routed = []
    async with daemon_at(short_folder, gateway=True, phone_on=False,
                         action_fn=lambda *args: routed.append(args)) as env:
        with connected(env.path) as client:
            key = "Sec-WebSocket-Key: " + LIVE_KEY + "\r\n" if target == "/live" else ""
            client.sendall(f"{method} {target} HTTP/1.1\r\n{key}Content-Length: {len(body)}\r\n\r\n".encode() + body)
            assert await read_to_end(client) == refusal_of(OFF_REFUSAL)
        assert routed == [] and env.server.subscribers == set()


class SubscribersAtWrite:
    """A reply's writer that records the streams still subscribed when the reply is written."""

    def __init__(self, server):
        self.server, self.at_write = server, []

    def write(self, data):
        self.at_write.append(set(self.server.subscribers))

    async def drain(self):
        pass

    def close(self):
        pass


async def macs_off_answered(env):
    """POST /settings {"phone_access": false} as the page sends it -> the streams subscribed when its answer was written."""
    writer = SubscribersAtWrite(env.server)
    await env.server.answer("POST", f"/settings?token={TOKEN}", b'{"phone_access":false}', writer, env.app.handle,
                            sidebar.FROM_MAC)
    return writer.at_write


FRAME_AFTER_OFF = sidebar.sse_frame({"groups": [{"name": "AGENTS", "rows": [{"label": "after-off"}]}]})


@pytest.mark.asyncio
async def test_the_macs_off_ends_every_open_live_lease_before_it_answers(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as first, await live_lease(env) as second:
            assert await macs_off_answered(env) == [set()]
            env.server.broadcast(FRAME_AFTER_OFF)
            assert await read_to_end(first) == sidebar.live_message(b"", sidebar.LIVE_CLOSE)
            assert await read_to_end(second) == sidebar.live_message(b"", sidebar.LIVE_CLOSE)
        await until(lambda: not env.listener.live_streams)
        assert env.server.subscribers == set()


@pytest.mark.asyncio
async def test_a_frame_queued_before_the_macs_off_never_reaches_the_lease(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as client:
            # In one turn of the loop: the stream's task has not written this frame when Off arrives.
            env.server.broadcast(sidebar.sse_frame({"groups": [], "phone_rev": 3}))
            assert await macs_off_answered(env) == [set()]
            assert await read_to_end(client) == sidebar.live_message(b"", sidebar.LIVE_CLOSE)


@pytest.mark.asyncio
async def test_the_macs_off_leaves_the_panels_own_stream_alone(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        panels = asyncio.Queue()
        env.server.subscribers.add(panels)
        assert await macs_off_answered(env) == [{panels}]
        env.server.broadcast(FRAME_AFTER_OFF)
        assert panels.get_nowait() == FRAME_AFTER_OFF


@pytest.mark.asyncio
async def test_a_setting_other_than_phone_access_leaves_a_live_lease_open(short_folder):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as client:
            assert env.app.handle("POST", f"/settings?token={TOKEN}", b'{"ui_scale":1.3}')[0] == 200
            env.server.broadcast(FRAME_AFTER_OFF)
            expected = sidebar.live_message(FRAME_AFTER_OFF)
            assert await asyncio.to_thread(read_exactly, client, len(expected)) == expected


@pytest.mark.asyncio
async def test_a_byte_in_the_kernel_at_the_leases_start_ends_it_with_no_route_run(short_folder, monkeypatch, capsys):
    """Sent after asyncio has read the request, so the peek at the start is what finds it."""
    routed = []
    found = unhandled_in(asyncio.get_running_loop())
    leases = []
    reads = sidebar.read_request

    async def request_then_a_byte(reader):
        request = await reads(reader)
        if leases:
            leases[0].sendall(b"x")
        return request

    monkeypatch.setattr(sidebar, "read_request", request_then_a_byte)
    async with daemon_at(short_folder, gateway=True, action_fn=lambda *args: routed.append(args)) as env:
        with connected(env.path) as client:
            leases.append(client)
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            assert await read_to_end(client) == b""
    gc.collect()
    await asyncio.sleep(0)
    assert routed == []
    assert found == []
    assert capsys.readouterr().out == "sidebar: lease protocol error, a byte after the request: b'x'\n"


@pytest.mark.asyncio
async def test_a_byte_the_leases_watcher_has_consumed_is_never_admitted_before_the_read_side_shuts(short_folder, monkeypatch):
    """Off the kernel's buffer and off the reader's: only what the reader remembers still refuses."""
    accounts = WaitingAccounts()
    admissions = []
    shutdown = socket.socket.shutdown

    def admission_then_shutdown(self, how):
        if how == socket.SHUT_RD:
            admissions.append(admission_of(accounts.check.asker))
        shutdown(self, how)

    monkeypatch.setattr(socket.socket, "shutdown", admission_then_shutdown)
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            client.sendall(b"x")
            await until(lambda: admissions)
            accounts.release.set()
            await read_to_end(client)
    assert admissions == [False]


async def leave_right_after_sending(env, sent, times=20):
    """A gateway that sends `sent` and closes at once, again and again: a refusal then writes to a peer already gone."""
    for _ in range(times):
        client = socket.socket(socket.AF_UNIX)
        client.connect(env.path)
        client.sendall(sent)
        client.close()
    await asyncio.sleep(0.5)


LEASE_ACTION = request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}')


@pytest.mark.asyncio
@pytest.mark.parametrize("sent, gateway, phone_on, skew", [
    (b"POST /action HTTP/1.1\r\nContent-Length: abc\r\n\r\n", True, True, False),
    (b"GET /live HTTP/1.1\r\n\r\n", True, True, False),
    (LEASE_ACTION, False, True, False),
    (LEASE_ACTION, True, False, False),
    (LEASE_ACTION, True, True, True),
], ids=["a refused head", "a live head with no key", "no presence", "the Mac's Off", "protocol skew"])
async def test_a_gateway_that_closes_right_after_sending_leaves_nothing_unhandled(short_folder, sent, gateway, phone_on, skew):
    found = unhandled_in(asyncio.get_running_loop())
    async with daemon_at(short_folder, gateway=gateway, phone_on=phone_on) as env:
        if skew:
            presence = connected(env.path)
            presence.sendall(b"GET /presence HTTP/1.1\r\n\r\n" + message(protocol=phone_link.PROTOCOL + 1))
        await asyncio.sleep(0.05)
        await leave_right_after_sending(env, sent)
        if skew:
            presence.close()
            await until(lambda: env.presence.current() is None)
    gc.collect()
    await asyncio.sleep(0.1)
    assert found == []


@pytest.mark.asyncio
async def test_a_stale_socket_file_is_replaced_and_stop_removes_daemon_sock(short_folder):
    stale = socket.socket(socket.AF_UNIX)
    stale.bind(str(short_folder / "daemon.sock"))
    stale.close()
    os.chmod(short_folder, 0o700)
    async with daemon_at(short_folder, gateway=True) as env:
        assert env.started == sidebar.LinkListening()
        with connected(env.path) as client:
            client.sendall(LEASE_ACTION)
            assert await read_to_end(client) == answer_bytes(200, {"ok": True})
    assert not (short_folder / "daemon.sock").exists()


@pytest.mark.asyncio
async def test_a_leases_asker_holds_a_descriptor_of_its_own(short_folder, monkeypatch):
    """Its own, so the descriptor number a worker thread can still peek is not the one the transport closes."""
    accounts = WaitingAccounts()
    transports = []
    peer_uid = phone_link.peer_uid

    def peer_uid_noting_the_descriptor(sock):
        transports.append(sock.fileno())
        return peer_uid(sock)

    monkeypatch.setattr(phone_link, "peer_uid", peer_uid_noting_the_descriptor)
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            descriptor = accounts.check.asker.lease.fileno()
            transport = transports[-1]
            accounts.release.set()
            await read_to_end(client)
    assert descriptor != transport


@pytest.mark.asyncio
async def test_a_reset_on_a_lease_counts_as_its_end_and_cancels_what_it_held():
    """Through a StreamReader holding the reset: a peer gone from a Unix socket reads as an end of stream."""
    loop = asyncio.get_running_loop()
    held = sidebar.HeldTasks()
    waiting = held.hold(asyncio.ensure_future(asyncio.sleep(60)))
    reader = sidebar.LeaseReader(sidebar.REQUEST_HEAD_LIMIT, loop)
    reader.set_exception(ConnectionResetError("the peer reset the connection"))
    ours, theirs = socket.socketpair(socket.AF_UNIX)
    with ours, theirs:
        await sidebar.Server._lease_end(reader, sidebar.FromGateway(ours, held, sidebar.PhoneOnFlag(True), reader))
        await asyncio.wait({waiting}, timeout=1)
    assert waiting.cancelled()


@pytest.mark.asyncio
async def test_a_stream_whose_reader_stopped_reading_is_ended_at_its_backlog_bound_and_the_others_go_on(
        short_folder, capsys):
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as stuck, await live_lease(env) as reading:
            await until(lambda: len(env.server.subscribers) == 2)
            frame = sidebar.sse_frame({"groups": [], "pad": "x" * 20000})
            wire = sidebar.live_message(frame)
            received = []
            reader = threading.Thread(target=lambda: received.append(read_until_gone(reading)), daemon=True)
            reader.start()
            sent, most_waiting = 0, 0
            while len(env.server.subscribers) == 2 and sent < 2000:
                env.server.broadcast(frame)
                sent += 1
                most_waiting = max(most_waiting, *(queue.qsize() for queue in env.server.subscribers))
                await asyncio.sleep(0.002)
            assert sent < 2000, "the stream that nobody reads was never ended"
            assert most_waiting == sidebar.STREAM_BACKLOG == 64
            assert len(env.server.subscribers) == 1
            # The daemon let go of the stuck stream's connection, with nothing of it read here yet: of the three
            # connections it was serving, presence and the stream that is read are left.
            await until(lambda: serving(asyncio.all_tasks()) == 2)
            leftover = await asyncio.to_thread(read_until_gone, stuck)
            assert len(leftover) < (sent - 64) * len(wire)
            last = sidebar.sse_frame({"groups": [], "last": True})
            env.server.broadcast(last)
            await until(lambda: env.server.subscribers and all(queue.empty() for queue in env.server.subscribers))
            reading.shutdown(socket.SHUT_WR)
            await asyncio.to_thread(reader.join, 10)
            assert received[0].startswith(wire * sent)
            assert sidebar.live_message(last) in received[0][len(wire) * sent:]
        await until(lambda: env.server.subscribers == set())
    assert capsys.readouterr().out == ("sidebar: page connected\n" * 2
                                       + "sidebar: a stream fell 64 frames behind its reader and was ended\n")


def serving(tasks):
    """How many daemon.sock connections are being served."""
    return sum(task.get_coro().__qualname__ == "LeaseListener._client" for task in tasks)


def read_until_gone(client):
    """Everything left to read on a connection the daemon ended, whether it closed or reset it."""
    chunks = []
    try:
        while chunk := client.recv(65536):
            chunks.append(chunk)
    except ConnectionResetError:
        pass
    return b"".join(chunks)


@pytest.mark.asyncio
async def test_a_stream_at_its_backlog_bound_whose_gateway_then_ends_it_ends_cleanly(short_folder, capsys):
    loop = asyncio.get_running_loop()
    failures = []
    loop.set_exception_handler(lambda loop, context: failures.append(context))
    async with daemon_at(short_folder, gateway=True) as env:
        with await live_lease(env) as stuck:
            await until(lambda: len(env.server.subscribers) == 1)
            queue, = env.server.subscribers
            frame = sidebar.sse_frame({"groups": [], "pad": "x" * 20000})
            sent = 0
            while not queue.full():
                assert sent < 2000, "the stream that nobody reads never reached its backlog bound"
                env.server.broadcast(frame)
                sent += 1
                await asyncio.sleep(0.002)
            stuck.shutdown(socket.SHUT_WR)
            await until(lambda: env.server.subscribers == set())
            await asyncio.to_thread(read_until_gone, stuck)
        await until(lambda: serving(asyncio.all_tasks()) == 1)
    gc.collect()
    await asyncio.sleep(0)
    assert failures == []
    assert capsys.readouterr().out == "sidebar: page connected\n"


@pytest.mark.asyncio
async def test_a_lease_whose_connection_task_is_cancelled_ends_what_it_holds_before_the_gateway_hears_its_end(
        short_folder):
    dispatched = Dispatched()
    def connections_served():
        return {task for task in asyncio.all_tasks() if task.get_coro().__qualname__ == "LeaseListener._client"}

    async with daemon_at(short_folder, gateway=True, action_fn=dispatched) as env:
        before = connections_served()
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/action", b'{"verb":"focus","session_id":"abc"}'))
            reply = answer_bytes(200, {"ok": True})
            assert await asyncio.to_thread(read_exactly, client, len(reply)) == reply
            await until(lambda: dispatched.asker is not None)
            serving_it, = connections_served() - before
            serving_it.cancel()
            # The gateway reads the lease's end as "everything the daemon ran for this request has ended".
            assert await read_to_end(client) == b""
            assert dispatched.ended == ["cancelled"]


@pytest.mark.asyncio
async def test_a_byte_after_the_request_stays_in_the_kernel_so_no_turn_of_the_loop_hides_it_from_a_check(
        short_folder, capsys, monkeypatch):
    accounts = WaitingAccounts()
    moved = []
    feed = sidebar.LeaseReader.feed_data

    def recorded(self, data):
        moved.append((self.strayed or self._sealed, data))
        feed(self, data)

    monkeypatch.setattr(sidebar.LeaseReader, "feed_data", recorded)
    transports = []
    serve = sidebar.Server.serve_lease

    async def recorded_serve(self, request, reader, writer, asker):
        transports.append(writer.transport)
        await serve(self, request, reader, writer, asker)

    monkeypatch.setattr(sidebar.Server, "serve_lease", recorded_serve)
    async with daemon_at(short_folder, gateway=True, accounts_fn=accounts) as env:
        with connected(env.path) as client:
            client.sendall(request_bytes("POST", "/accounts", b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            asker = accounts.check.asker
            # The lease's own transport reads nothing more: only the watcher's peek looks at the lease.
            assert [transport.is_reading() for transport in transports] == [False]
            client.sendall(b"x")
            await asyncio.sleep(0.2)
            # Nothing was read off the lease after its request: the byte never left the kernel for the reader,
            # where a check could have missed it until the lease's watcher ran.
            assert [data for sealed, data in moved if sealed] == []
            assert admission_of(asker) is False
            accounts.release.set()
            assert await read_to_end(client) == b""
    assert accounts.outcomes == ["admitted", "refused"]
    assert capsys.readouterr().out == "sidebar: lease protocol error, a byte after the request: b'x'\n"
