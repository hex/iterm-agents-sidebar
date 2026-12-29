# ABOUTME: Drives gateway.sock's ControlListener over real Unix sockets: its folder and lock, the peer's user id, and
# ABOUTME: its routes as the daemon's real GatewayProxy reads them.
import asyncio
import json
import os
import sys

import pytest

import phone_gateway
import sidebar
from gateway_peer import connected, daemon_at, read_to_end

VERSION = "2026.11.10"


def unrouted(body):
    raise AssertionError(f"a phone route ran with {body!r}")


def control_at(folder, reread_fn=lambda: None, switch_fn=lambda: None, uid=None, logs=None, **routes):
    """A ControlListener in `folder`; each phone route not given fails the test if it runs."""
    table = {key: routes.get(name, unrouted) for name, key in ROUTE_NAMES.items()}
    return phone_gateway.ControlListener(VERSION, reread_fn, switch_fn, table, (logs if logs is not None else []).append,
                                         folder=folder, **({} if uid is None else {"uid": uid}))


ROUTE_NAMES = {"row": ("GET", "/phone"), "pair": ("POST", "/phone/pair"), "allow": ("POST", "/phone/allow"),
               "deny": ("POST", "/phone/deny"), "forget": ("POST", "/phone/forget"), "reset": ("POST", "/phone/reset"),
               "network_on": ("POST", "/phone/networks/on"), "notice": ("POST", "/notice")}


@pytest.mark.asyncio
async def test_a_folder_that_is_not_this_users_alone_binds_nothing(short_folder):
    os.chmod(short_folder, 0o755)
    assert await control_at(short_folder).start() == phone_gateway.ControlRefused(
        f"{short_folder} has mode 755, not 700")
    assert sorted(os.listdir(short_folder)) == []


#: Another gateway: it holds gateway.lock, binds gateway.sock and answers one connection on it, until killed.
OTHER_GATEWAY = """
import fcntl, os, socket, sys
folder = sys.argv[1]
lock = os.open(os.path.join(folder, "gateway.lock"), os.O_RDWR | os.O_CREAT, 0o600)
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
listener = socket.socket(socket.AF_UNIX)
listener.bind(os.path.join(folder, "gateway.sock"))
listener.listen(1)
print("ready", flush=True)
conn, _ = listener.accept()
conn.sendall(b"the other gateway")
conn.close()
sys.stdin.read()
"""


@pytest.mark.asyncio
async def test_a_lock_held_by_another_gateway_binds_nothing_and_leaves_its_socket(short_folder):
    other = await asyncio.create_subprocess_exec(sys.executable, "-c", OTHER_GATEWAY, str(short_folder),
                                                 stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
    try:
        assert await asyncio.wait_for(other.stdout.readline(), 10) == b"ready\n"
        before = os.stat(short_folder / "gateway.sock").st_ino
        logs = []
        listener = control_at(short_folder, logs=logs)
        assert await listener.start() == phone_gateway.ControlHeld()
        assert os.stat(short_folder / "gateway.sock").st_ino == before
        with connected(str(short_folder / "gateway.sock")) as client:
            assert await read_to_end(client) == b"the other gateway"
        await listener.stop()
        assert os.stat(short_folder / "gateway.sock").st_ino == before
        # serve() says it once; start() runs again on every retry.
        assert logs == []
    finally:
        other.kill()
        await other.wait()


@pytest.mark.asyncio
async def test_a_peer_of_another_uid_is_closed_with_no_byte_and_nothing_runs(short_folder):
    rereads, logs = [], []
    listener = control_at(short_folder, reread_fn=lambda: rereads.append("reread"),
                          switch_fn=lambda: rereads.append("switch"), uid=os.getuid() + 1, logs=logs)
    assert await listener.start() == phone_gateway.ControlListening()
    try:
        with connected(str(short_folder / "gateway.sock")) as client:
            client.sendall(b"GET /hello HTTP/1.1\r\nContent-Length: 0\r\n\r\n")
            assert await read_to_end(client) == b""
    finally:
        await listener.stop()
    assert rereads == []
    assert logs == [f"link: refused a peer of uid {os.getuid()}"]


def asked(method, path, body=b""):
    """A request as the daemon's GatewayProxy writes it."""
    return f"{method} {path} HTTP/1.1\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body


def answered(status, reason, body):
    return (f"HTTP/1.1 {status} {reason}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            f"Connection: close\r\n\r\n").encode() + body


@pytest.mark.asyncio
async def test_hello_rereads_the_setting_and_says_the_version_and_switch_reads_it_as_the_owners_change(short_folder):
    rereads = []
    listener = control_at(short_folder, reread_fn=lambda: rereads.append("reread"),
                          switch_fn=lambda: rereads.append("switch"))
    assert await listener.start() == phone_gateway.ControlListening()
    try:
        with connected(str(short_folder / "gateway.sock")) as client:
            client.sendall(asked("GET", "/hello"))
            assert await read_to_end(client) == answered(200, "OK", b'{"version": "2026.11.10"}')
        assert rereads == ["reread"]
        with connected(str(short_folder / "gateway.sock")) as client:
            client.sendall(asked("POST", "/switch"))
            assert await read_to_end(client) == answered(200, "OK", b'{"ok": true}')
        assert rereads == ["reread", "switch"]
    finally:
        await listener.stop()


#: A row the size of one with its QR and several phones, more than one read of the socket.
ROW = json.dumps({"status": "on", "detail": None, "window": None, "ended": None,
                  "phones": [{"pairing": f"p{n}", "label": "x" * 900} for n in range(100)]}).encode()


@pytest.mark.asyncio
async def test_the_daemons_proxy_reads_the_row_and_a_forget_reply_byte_for_byte(short_folder):
    forgotten = []

    def forget(body):
        forgotten.append(body)
        return phone_gateway.Reply(409, "application/json", b'{"error": "no such phone"}')

    listener = control_at(short_folder, row=lambda body: phone_gateway.Reply(200, "application/json", ROW),
                          forget=forget)
    assert await listener.start() == phone_gateway.ControlListening()
    try:
        async with daemon_at(short_folder, gateway=True) as env:
            proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=short_folder)
            assert await asyncio.to_thread(proxy.forward, "GET", "/phone", b"") \
                == sidebar.Reply(200, "application/json", ROW)
            assert await asyncio.to_thread(proxy.forward, "POST", "/phone/forget", b'{"pairing":"p7"}') \
                == sidebar.Reply(409, "application/json", b'{"error": "no such phone"}')
            assert env.logs == []
    finally:
        await listener.stop()
    assert forgotten == [b'{"pairing":"p7"}']


@pytest.mark.asyncio
@pytest.mark.parametrize("method, path", [("GET", "/phone/rows"), ("GET", "/switch"), ("POST", "/phone"),
                                          ("GET", "/hello/again"), ("POST", "/uninstall")])
async def test_anything_else_is_not_found_and_runs_nothing(short_folder, method, path):
    rereads = []
    listener = control_at(short_folder, reread_fn=lambda: rereads.append("reread"),
                          switch_fn=lambda: rereads.append("switch"))
    assert await listener.start() == phone_gateway.ControlListening()
    try:
        with connected(str(short_folder / "gateway.sock")) as client:
            client.sendall(asked(method, path))
            assert await read_to_end(client) == answered(404, "Not Found", b'{"error": "not found"}')
    finally:
        await listener.stop()
    assert rereads == []


@pytest.mark.asyncio
async def test_stop_ends_a_connection_still_waiting_on_its_request(short_folder):
    listener = control_at(short_folder)
    assert await listener.start() == phone_gateway.ControlListening()
    with connected(str(short_folder / "gateway.sock")) as client:
        client.sendall(b"GET /hel")
        await asyncio.sleep(0.1)
        await asyncio.wait_for(listener.stop(), 2)
        assert await read_to_end(client) == b""
    assert not (short_folder / "gateway.sock").exists()
