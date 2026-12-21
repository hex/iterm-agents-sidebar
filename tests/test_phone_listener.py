# ABOUTME: Exercises the gateway's panel and pairing ports through real loopback TLS connections, each panel request
# ABOUTME: forwarded on a lease to a real daemon. Checks exact wire replies, admission, bounded connections, revocation.
import asyncio
import errno
import gc
import ipaddress
import json
import os
import shutil
import socket
import ssl
import struct
import tempfile
import time
from contextlib import asynccontextmanager
from http import HTTPStatus
from types import SimpleNamespace

import pytest

import http_wire
import phone
import phone_gateway
import phone_identity
import phone_pairing
import phone_ports
import phone_records
import sidebar
from gateway_peer import StandInLaunchd
from gateway_process import free_port
from pathlib import Path
from test_integration import SAMPLE_KEY, client_frame, server_message
from test_lease_listener import Dispatched, WaitingAccounts, without_networks
from test_phone import POLL_SECRET, pairing_certificate, request_head
from test_phone_pairing import DiskGate, until

FOCUS = b'{"verb":"focus","session_id":"abc"}'
TOKEN = "panel-token-placeholder"
JSON = [("Content-Type", "application/json")]
LOOPBACK = ipaddress.IPv4Address("127.0.0.1")


def loopback(env):
    """The ports' listener at 127.0.0.1, where these tests bind them."""
    return env.ports.listeners[LOOPBACK]


def make_phone(env):
    folder = env.root / f"phone-{len(env.phones)}"
    folder.mkdir()
    cert = pairing_certificate(folder, ["basicConstraints=critical,CA:FALSE"])
    certificate = phone.check_certificate(cert.read_text())
    assert isinstance(certificate, phone.PhoneCertificate)
    result = SimpleNamespace(cert=cert, key=folder / "key.pem", certificate=certificate)
    env.phones.append(result)
    return result


@asynccontextmanager
async def running_ports(tmp_path, capsys, paired=1, write_fn=phone_records.write_records, panel_port=None,
                        pairing_port=None):
    env = SimpleNamespace(root=tmp_path, phones=[], writers=[], calls=[], askers=[], logs=[], lives=0, ports=None)
    lock = phone_records.take_lock(tmp_path / "phones.lock")
    assert isinstance(lock, phone_records.HeldLock)
    env.identity = phone_identity.open_identity(lock, tmp_path / "identity")
    assert isinstance(env.identity, phone_identity.Identity)
    env.path = tmp_path / "phones.json"
    records = []
    for index in range(paired):
        identity = make_phone(env)
        records.append(phone_records.Record(f"pairing-{index}", identity.certificate, "phone", index + 1,
                                             int(time.time())))
    assert phone_records.write_records(env.path, records) == phone_records.Landed()
    opened = phone_records.open_records(lock, env.path, int(time.time()))
    assert isinstance(opened, phone_records.OpenedRecords)
    env.access = phone_pairing.PhoneAccess(opened, env.logs.append, write_fn)
    page = tmp_path / "page.html"
    page.write_text("<h1>agents</h1>")
    def action(session, verb, text, asker):
        env.calls.append((session, verb, text))
        env.askers.append(asker)
    env.app = sidebar.Sidebar(TOKEN, page, lambda: {"groups": []}, action,
                              settings_path=tmp_path / "settings.json")
    env.server = sidebar.Server(env.app)
    # The daemon's end of the link, in a folder short enough for a socket path, and the gateway's link to it.
    env.folder = Path(tempfile.mkdtemp(prefix="link-", dir="/tmp"))
    env.presence = sidebar.Presence(lambda: None, env.logs.append)
    env.app.phone_on.value = True
    # This process's DaemonLink is the gateway, so launchd names this process.
    env.listener = sidebar.LeaseListener(env.server, env.presence, env.app.phone_on, env.logs.append,
                                         StandInLaunchd(os.getpid()).job_pid, folder=env.folder)
    env.link = phone_gateway.DaemonLink(env.folder, env.logs.append)
    present = None
    loop = asyncio.get_running_loop()
    failures = []
    handler = loop.get_exception_handler()
    loop.set_exception_handler(lambda loop, context: failures.append(context))
    try:
        env.local_port = await env.server.start()
        env.server.heartbeat_task.cancel()
        await asyncio.gather(env.server.heartbeat_task, return_exceptions=True)
        assert isinstance(await env.listener.start(), sidebar.LinkListening)
        present = asyncio.ensure_future(env.link.presence(lambda: phone_gateway.GatewayState("2026.11.10", 1, None)))
        await until(lambda: env.presence.current() is not None)
        env.ports = phone_ports.PhonePorts(env.link, env.access, env.identity,
                                          panel_port=free_port() if panel_port is None else panel_port,
                                          pairing_port=free_port() if pairing_port is None else pairing_port)
        env.bound = (await env.ports.listen([LOOPBACK]))[LOOPBACK]
        env.failures = failures
        yield env
    finally:
        if isinstance(write_fn, DiskGate):
            write_fn.release.set()
        for writer in env.writers:
            writer.close()
        if env.ports is not None:
            ports = [server.sockets[0].getsockname()[1] for listener in env.ports.listeners.values()
                     for server in (listener.panel_server, listener.pairing_server) if server is not None]
            # Read before the stop, which lets every listener go: each keeps its own count of the slots it holds.
            listeners = list(env.ports.listeners.values())
            await asyncio.wait_for(env.ports.stop(), 2)
            assert [(listener.pending, dict(listener.sources)) for listener in listeners] == [(0, {})] * len(listeners)
            assert env.ports.connections == set()
            for port in ports:
                with pytest.raises(ConnectionRefusedError):
                    await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 1)
        for writer in env.writers:
            try:
                await asyncio.wait_for(writer.wait_closed(), 1)
            except (ConnectionResetError, ssl.SSLError):
                assert writer.is_closing() is True
        if present is not None:
            present.cancel()
            await asyncio.gather(present, return_exceptions=True)
        await asyncio.wait_for(env.listener.stop(), 5)
        shutil.rmtree(env.folder)
        if hasattr(env.server, "listener"):
            env.server.listener.close()
            await env.server.listener.wait_closed()
        if hasattr(env.server, "heartbeat_task"):
            env.server.heartbeat_task.cancel()
            await asyncio.gather(env.server.heartbeat_task, return_exceptions=True)
        await asyncio.wait_for(env.access.close(), 2)
        lock.release()
        loop.set_exception_handler(handler)
        assert failures == []
        captured = capsys.readouterr()
        assert (captured.out, captured.err) == ("sidebar: page connected\n" * env.lives, "")


def daemon_gone(env):
    """The daemon's end of the link gone, as when the daemon has exited: nothing listens on daemon.sock and the
    socket is removed. The listener's own stop is left for the fixture's end: on Python 3.12 it waits for the
    presence connection the gateway still holds."""
    env.listener.listener.close()
    (env.folder / "daemon.sock").unlink()


def client_context(env, identity=None, tls12=False):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(cafile=env.identity.cert_path)
    if identity is not None:
        context.load_cert_chain(identity.cert, identity.key)
    if tls12:
        context.minimum_version = context.maximum_version = ssl.TLSVersion.TLSv1_2
    return context


async def connect(env, identity=None, pairing=False, tls12=False, plain=False, address="127.0.0.1", source=None):
    """A connection to the panel or the pairing port at `address`, from `source` when one is named."""
    port = env.ports.pairing_port if pairing else env.ports.panel_port
    context = None if plain else client_context(env, identity, tls12)
    reader, writer = await asyncio.wait_for(asyncio.open_connection(
        address, port, ssl=context, server_hostname="" if context else None,
        local_addr=None if source is None else (source, 0)), 2)
    env.writers.append(writer)
    return reader, writer


def wire(method, path, body=b"", headers=(), declared=None):
    return request_head([*headers, ("Content-Length", str(len(body) if declared is None else declared))], method, path) + body


def json_answer(status, payload, compact=True):
    body = json.dumps(payload, separators=(",", ":") if compact else None).encode()
    phrase = HTTPStatus(status).phrase
    return (f"HTTP/1.1 {status} {phrase}\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n".encode()
            + b"Cache-Control: no-store\r\nConnection: close\r\n\r\n" + body)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["no-certificate", "unpinned", "tls12", "stalled"])
async def test_panel_tls_refuses_missing_unpinned_old_and_stalled_handshakes(tmp_path, capsys, monkeypatch, mode):
    async with running_ports(tmp_path, capsys) as env:
        assert isinstance(env.bound, phone_ports.PortsBound)
        assert env.ports.panel_context.minimum_version == ssl.TLSVersion.TLSv1_3
        assert env.ports.pairing_context.minimum_version == ssl.TLSVersion.TLSv1_3
        assert env.ports.panel_context.verify_mode == ssl.CERT_REQUIRED
        assert env.ports.pairing_context.verify_mode == ssl.CERT_NONE
        assert env.ports.panel_context.num_tickets == env.ports.pairing_context.num_tickets == 0
        if mode == "stalled":
            monkeypatch.setattr(phone_ports, "PHONE_HANDSHAKE_SECONDS", 0.05)
            reader, writer = await connect(env, plain=True)
        else:
            identity = None if mode == "no-certificate" else make_phone(env) if mode == "unpinned" else env.phones[0]
            try:
                reader, writer = await connect(env, identity, tls12=mode == "tls12")
            except ConnectionResetError:
                assert mode == "tls12"
                return
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await until(lambda: env.ports.pending == 0)


def exchange_withholding_close_notify(port, context, request, seconds):
    """A TLS client over memory BIOs, so the TCP socket stays in view: it reads the answer and the
    server's close_notify and never sends its own -> (answer, whether the server closed TCP within seconds)."""
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing)
    with socket.create_connection(("127.0.0.1", port), timeout=seconds) as raw:
        while True:
            try:
                tls.do_handshake()
                break
            except ssl.SSLWantReadError:
                raw.sendall(outgoing.read())
                received = raw.recv(65536)
                assert received != b"", "the server closed during the handshake"
                incoming.write(received)
        raw.sendall(outgoing.read())
        tls.write(request)
        raw.sendall(outgoing.read())
        answer = b""
        while True:
            try:
                received = raw.recv(65536)
            except socket.timeout:
                return answer, False
            if received == b"":
                return answer, True
            incoming.write(received)
            while True:
                try:
                    decrypted = tls.read(65536)
                except ssl.SSLWantReadError:
                    break
                if decrypted == b"":
                    break
                answer += decrypted


@pytest.mark.asyncio
@pytest.mark.parametrize("pairing", [True, False])
async def test_a_peer_withholding_close_notify_loses_its_socket_after_the_close_deadline(tmp_path, capsys, monkeypatch, pairing):
    monkeypatch.setattr(phone_ports, "PHONE_CLOSE_SECONDS", 0.05)
    async with running_ports(tmp_path, capsys) as env:
        if pairing:
            await open_pairing(env)
        expected = (json_answer(404, {"error": "not found"}) if pairing
                    else json_answer(200, without_networks(sidebar.load_settings(env.app.settings_path)), compact=False))
        port = env.ports.pairing_port if pairing else env.ports.panel_port
        context = client_context(env, None if pairing else env.phones[0])
        answer = await asyncio.to_thread(exchange_withholding_close_notify, port, context, wire("GET", "/settings"), 1)
        assert answer == (expected, True)
        assert env.ports.pending == 0
        assert env.ports.connections == set()
        assert await exchange(env, "GET", "/settings", b"", pairing=pairing) == expected
        await asyncio.sleep(0.2)
        assert env.failures == []


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["address-leaves", "stop"])
async def test_a_listener_closes_at_once_past_a_connection_whose_peer_withholds_close_notify(
        tmp_path, capsys, monkeypatch, ending):
    # A close deadline past the second the listener's close is given: only that close can end the connection in time.
    monkeypatch.setattr(phone_ports, "PHONE_CLOSE_SECONDS", 5)
    async with running_ports(tmp_path, capsys) as env:
        listener = loopback(env)
        expected = json_answer(200, without_networks(sidebar.load_settings(env.app.settings_path)), compact=False)
        exchanged = asyncio.ensure_future(asyncio.to_thread(
            exchange_withholding_close_notify, env.ports.panel_port, client_context(env, env.phones[0]),
            wire("GET", "/settings"), 3))
        # Answered, its task ended, its TLS close waiting on the peer: the transport is not yet lost.
        await until(lambda: [connection.listener for connection in env.ports.closing] == [listener])
        assert env.ports.connections == set()
        if ending == "address-leaves":
            assert await asyncio.wait_for(env.ports.listen([]), 1) == {}
        else:
            await asyncio.wait_for(env.ports.stop(), 1)
        # The peer's socket ends with the close, not at the close deadline.
        assert await asyncio.wait_for(exchanged, 1) == (expected, True)
        assert env.failures == []


def handshakes_completed(port, context, attempts, seconds):
    completed = 0
    for _ in range(attempts):
        with socket.create_connection(("127.0.0.1", port), timeout=seconds) as raw:
            try:
                with context.wrap_socket(raw):
                    completed += 1
            except socket.timeout:
                pass
    return completed


@pytest.mark.asyncio
async def test_a_client_hello_arriving_before_tls_starts_is_not_lost(tmp_path, capsys):
    async def blocking_each_turn():
        while True:
            time.sleep(0.002)
            await asyncio.sleep(0)
    async with running_ports(tmp_path, capsys) as env:
        blocker = asyncio.create_task(blocking_each_turn())
        try:
            completed = await asyncio.to_thread(handshakes_completed, env.ports.panel_port,
                                                client_context(env, env.phones[0]), 30, 2)
        finally:
            blocker.cancel()
            await asyncio.gather(blocker, return_exceptions=True)
        assert completed == 30
        await until(lambda: env.ports.pending == 0)


@pytest.mark.asyncio
async def test_seventeenth_plain_connection_is_closed_and_a_slot_reopens(tmp_path, capsys, monkeypatch):
    # One source on this Mac stands in for the several sixteen connections come from.
    monkeypatch.setattr(phone_ports, "PHONE_SOURCE_LIMIT", 16)
    async with running_ports(tmp_path, capsys) as env:
        opened = [await connect(env, plain=True) for _ in range(16)]
        await until(lambda: env.ports.pending == 16)
        reader, writer = await connect(env, plain=True)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert env.ports.pending == 16
        opened[0][1].close()
        await until(lambda: env.ports.pending == 15)
        await connect(env, plain=True)
        await until(lambda: env.ports.pending == 16)
        assert len(env.ports.connections) == 16


@pytest.mark.asyncio
async def test_a_refusal_keeps_its_slot_while_it_reads_the_declared_body(tmp_path, capsys, monkeypatch):
    awaiting = []
    read_body = phone_ports.read_body
    async def recorded_read_body(reader, length):
        awaiting.append(length)
        return await read_body(reader, length)
    monkeypatch.setattr(phone_ports, "read_body", recorded_read_body)
    monkeypatch.setattr(phone_ports, "PHONE_SOURCE_LIMIT", 16)
    async with running_ports(tmp_path, capsys) as env:
        for _ in range(16):
            reader, writer = await connect(env, env.phones[0])
            writer.write(wire("POST", "/action", b"", declared=65536))
            await writer.drain()
        await until(lambda: awaiting == [65536] * 16)
        reader, writer = await connect(env, plain=True)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert env.ports.pending == 16


@pytest.mark.asyncio
async def test_held_panel_port_is_an_exact_refusal(tmp_path, capsys):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        port = held.getsockname()[1]
        async with running_ports(tmp_path, capsys, panel_port=port) as env:
            assert env.bound == phone_ports.PortsRefused(LOOPBACK, port, f"port {port} at 127.0.0.1 is held by another process", None)
            assert env.ports.listeners == {}


async def exchange(env, method="POST", path="/action", body=FOCUS, identity=None, pairing=False, headers=(), declared=None):
    identity = (env.phones[0] if env.phones else None) if identity is None and not pairing else identity
    reader, writer = await connect(env, identity, pairing)
    writer.write(wire(method, path, body, headers, declared))
    await writer.drain()
    return await asyncio.wait_for(reader.read(), 2)


@pytest.mark.asyncio
async def test_a_phone_reads_the_macs_settings_but_the_networks_turned_on_and_acts_as_the_phone(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        network = {"hardware": "02:00:5e:10:00:01", "router": "192.0.2.30", "since": 1796126400}
        sidebar.save_settings({"phone_networks": [network]}, env.app.settings_path)
        reader, writer = await asyncio.open_connection("127.0.0.1", env.local_port)
        env.writers.append(writer)
        writer.write(wire("GET", "/settings?token=" + TOKEN, headers=[("Host", f"127.0.0.1:{env.local_port}")]))
        await writer.drain()
        local = await asyncio.wait_for(reader.read(), 2)
        settings = sidebar.load_settings(env.app.settings_path)
        assert settings["phone_networks"] == [network]
        assert local == json_answer(200, settings, compact=False)
        # Every setting the Mac's page reads, but the networks turned on, which stay on the Mac.
        assert await exchange(env, "GET", "/settings", b"") == json_answer(200, without_networks(settings), compact=False)
        assert await exchange(env, headers=[("Content-Type", "application/json")]) == json_answer(200, {"ok": True}, compact=False)
        assert env.calls == [("abc", "focus", None)]
        assert [type(asker) for asker in env.askers] == [sidebar.FromGateway]
        await until(lambda: env.ports.pending == 0)


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "status", "reason"), [
    ("GET", "/", 404, "not found"), ("GET", "/pair", 404, "not found"),
    ("POST", "/pair", 404, "not found"), ("GET", "/phone", 404, "not found"),
    ("OPTIONS", "/settings", 404, "not found"), ("POST", "/uninstall", 403, "uninstall stays on the Mac"),
    ("POST", "/action", 415, "expected application/json"),
])
async def test_panel_refusals_have_exact_json_and_headers(tmp_path, capsys, method, path, status, reason):
    async with running_ports(tmp_path, capsys) as env:
        assert await exchange(env, method, path, b"") == json_answer(status, {"error": reason})
        assert env.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("declared", "status", "reason"), [("bad", 400, "malformed content length"),
    ("65537", 413, "body too large")])
async def test_length_refusals_follow_admission(tmp_path, capsys, declared, status, reason):
    async with running_ports(tmp_path, capsys) as env:
        assert await exchange(env, headers=[("Content-Type", "application/json")], declared=declared, body=b"") == json_answer(status, {"error": reason})
        assert env.calls == []


@pytest.mark.asyncio
async def test_a_refused_large_body_gets_its_whole_answer(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        assert await exchange(env, "POST", "/missing", b"x" * 60000) == json_answer(404, {"error": "not found"})
        assert env.calls == []


@pytest.mark.asyncio
async def test_an_admitted_body_timeout_closes_without_an_answer(tmp_path, capsys, monkeypatch):
    async with running_ports(tmp_path, capsys) as env:
        monkeypatch.setattr(http_wire, "REQUEST_SECONDS", 0.05)
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/action", b"", [("Content-Type", "application/json")], declared=10))
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert env.calls == []
        await until(lambda: env.ports.pending == 0)


@pytest.mark.asyncio
async def test_only_the_first_request_on_a_connection_runs(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/action", FOCUS, [("Content-Type", "application/json")]) * 2)
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(200, {"ok": True}, compact=False)
        assert env.calls == [("abc", "focus", None)]


@pytest.mark.asyncio
async def test_pairing_binds_only_for_the_window_and_shares_the_pending_limit(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_ports, "PHONE_SOURCE_LIMIT", 16)
    with socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        pairing_port = unused.getsockname()[1]
    async with running_ports(tmp_path, capsys, paired=0, pairing_port=pairing_port) as env:
        assert loopback(env).pairing_server is None
        with pytest.raises(ConnectionRefusedError):
            await connect(env, pairing=True)
        env.access.open_window()
        await until(lambda: loopback(env).pairing_server is not None)
        assert loopback(env).pairing_server.sockets[0].getsockname()[0] == "127.0.0.1"
        for method, path in [("GET", "/settings"), ("POST", "/action"), ("GET", "/live"), ("POST", "/phone/allow")]:
            assert await exchange(env, method, path, b"", pairing=True) == json_answer(404, {"error": "not found"})
        opened = [await connect(env, plain=True, pairing=index % 2 == 0) for index in range(16)]
        await until(lambda: env.ports.pending == 16)
        reader, writer = await connect(env, pairing=True, plain=True)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        env.access.close_window()
        for reader, writer in opened[::2]:
            assert await asyncio.wait_for(reader.read(), 1) == b""
        await until(lambda: env.ports.pending == 8)
        assert loopback(env).pairing_server is None
        with pytest.raises(ConnectionRefusedError):
            await connect(env, pairing=True)


@pytest.mark.asyncio
async def test_held_pairing_port_closes_the_window_with_an_exact_refusal(tmp_path, capsys):
    with socket.socket() as held:
        held.bind(("127.0.0.1", 0))
        held.listen()
        port = held.getsockname()[1]
        async with running_ports(tmp_path, capsys, pairing_port=port) as env:
            env.access.open_window()
            await until(lambda: env.ports.pairing_refusal is not None)
            assert env.ports.pairing_refusal == phone_ports.PortsRefused(
                LOOPBACK, port, f"port {port} at 127.0.0.1 is held by another process", None)
            assert env.access.state()["window"] is None
            assert loopback(env).pairing_server is None


@pytest.mark.asyncio
async def test_forget_rebuilds_trust_and_closes_connections_on_the_previous_context(tmp_path, capsys):
    gate = DiskGate()
    async with running_ports(tmp_path, capsys, paired=2, write_fn=gate) as env:
        before = env.ports.panel_context
        reader, writer = await connect(env, plain=True)
        await until(lambda: env.ports.pending == 1)
        gate.armed = True
        assert env.access.forget("pairing-0") is True
        await until(gate.started.is_set)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert env.ports.panel_context is not before
        assert env.ports.panel_context.cert_store_stats() == {"x509": 1, "crl": 0, "x509_ca": 0}
        reader, writer = await connect(env, env.phones[0])
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert await exchange(env, "GET", "/settings", b"", identity=env.phones[1]) == json_answer(
            200, without_networks(sidebar.load_settings(env.app.settings_path)), compact=False)
        assert env.access.state()["phones"][1]["forgetting"] is True
        assert env.calls == []


@pytest.mark.asyncio
async def test_forget_closes_unadmitted_panel_connections_when_the_trust_rebuild_fails(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        reader, writer = await connect(env, plain=True)
        await until(lambda: env.ports.pending == 1)
        env.identity.key_path.unlink()
        assert env.access.forget("pairing-0") is True
        assert await asyncio.wait_for(reader.read(), 1) == b""
        await until(lambda: env.ports.pending == 0)
        assert [type(failure["exception"]) for failure in env.failures] == [FileNotFoundError]
        env.failures.clear()


def pair_body(window_code, identity, **changes):
    return json.dumps({"code": window_code, "secret": POLL_SECRET, "certificate": identity.certificate.pem,
                       "label": "phone", **changes}).encode()


async def open_pairing(env):
    window = env.access.open_window()
    assert window is not None
    await until(lambda: loopback(env).pairing_server is not None)
    return window["code"]


@pytest.mark.asyncio
async def test_a_pairing_bind_whose_announcement_raises_is_said_and_leaves_the_ports_working(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=0) as env:
        def broken():
            raise RuntimeError("the row broke")
        env.ports.on_pairing_bound = broken
        await open_pairing(env)
        assert await asyncio.gather(env.ports.pairing_settled(), return_exceptions=True) == [None]
        assert env.logs == ["phone pairing bind not announced: RuntimeError('the row broke')"]
        # The bind holds, and the ports go on: a later listen and the stop wait on no stored failure.
        assert await asyncio.gather(env.ports.listen([LOOPBACK]), return_exceptions=True) == [{}]
        reader, writer = await connect(env, pairing=True, plain=True)
        assert loopback(env).pairing_server is not None
        env.logs.clear()


@pytest.mark.asyncio
async def test_an_answer_write_that_fails_with_any_os_error_is_said_and_leaves_the_work_dispatched_running(
        tmp_path, capsys, monkeypatch):
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched

        async def timed_out(self, writer, status, body, content_type="application/json"):
            raise TimeoutError(errno.ETIMEDOUT, "Operation timed out")
        monkeypatch.setattr(phone_ports.PhonePorts, "_reply", timed_out)
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/action", FOCUS, JSON))
        await writer.drain()
        await until(lambda: dispatched.ended or env.logs or env.failures)
        # An early end of the lease would end the daemon's work for the request with it.
        assert (dispatched.ended, env.logs, [failure["message"] for failure in env.failures]) == (
            [], [f"phone answer not written: TimeoutError({errno.ETIMEDOUT}, 'Operation timed out')"], [])
        dispatched.release.set()
        await until(lambda: dispatched.ended == ["finished"])
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_live_write_that_fails_with_any_os_error_ends_the_stream_and_its_lease(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await start_live(env, env.phones[0])
        (connection,) = env.ports.connections

        async def unreachable():
            raise OSError(errno.EHOSTUNREACH, "No route to host")
        connection.writer.drain = unreachable
        env.server.broadcast(http_wire.sse_frame({"groups": [], "sequence": 9}))
        await until(lambda: not env.server.subscribers or env.failures)
        assert ([failure["message"] for failure in env.failures], env.server.subscribers, env.logs) == ([], set(), [])
        await until(lambda: env.ports.connections == set())


@pytest.mark.asyncio
async def test_a_pairing_request_holds_its_slot_until_its_body_is_read(tmp_path, capsys, monkeypatch):
    awaiting = []
    read_body = phone_ports.read_body
    async def recorded_read_body(reader, length):
        awaiting.append(length)
        return await read_body(reader, length)
    monkeypatch.setattr(phone_ports, "read_body", recorded_read_body)
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        body = pair_body(code, make_phone(env))
        reader, writer = await connect(env, pairing=True)
        writer.write(wire("POST", "/pair", b"", JSON, declared=len(body)))
        await writer.drain()
        # Routed and waiting for its body: nothing on this port is admitted by a certificate, so it keeps its slot.
        await until(lambda: awaiting == [len(body)])
        assert env.ports.pending == 1
        writer.write(body)
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), 2)
        [request] = env.access.state()["requests"]
        assert answer == json_answer(200, {"pending": request["pending"], "number": request["number"]})
        assert env.ports.pending == 0


async def offer_from_wire(env, code, identity):
    response = await exchange(env, "POST", "/pair", pair_body(code, identity), pairing=True,
                              headers=[("Content-Type", "application/json")])
    requests = env.access.state()["requests"]
    assert len(requests) == 1
    offer = requests[0]
    assert response == json_answer(200, {"pending": offer["pending"], "number": offer["number"]})
    return offer


async def start_poll(env, pending, secret=POLL_SECRET):
    reader, writer = await connect(env, pairing=True)
    writer.write(wire("GET", "/pair/" + pending, headers=[("X-Pair-Poll", secret)]))
    await writer.drain()
    await until(lambda: any(connection.polling for connection in env.ports.connections))
    return reader, writer


@pytest.mark.asyncio
async def test_pair_allow_and_poll_land_before_new_panel_certificate_is_admitted(tmp_path, capsys):
    gate = DiskGate()
    async with running_ports(tmp_path, capsys, paired=0, write_fn=gate) as env:
        before = env.ports.panel_context
        code = await open_pairing(env)
        identity = make_phone(env)
        offer = await offer_from_wire(env, code, identity)
        reader, writer = await start_poll(env, offer["pending"])
        gate.armed = True
        assert env.access.allow(offer["pending"]) is True
        await until(gate.started.is_set)
        rejected, rejected_writer = await connect(env, identity)
        assert await asyncio.wait_for(rejected.read(), 1) == b""
        assert env.ports.panel_context is before
        assert env.access.certificates() == []
        gate.release.set()
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(200, {"state": "paired"})
        await until(lambda: loopback(env).pairing_server is None)
        assert env.ports.panel_context is not before
        assert env.ports.panel_context.cert_store_stats() == {"x509": 1, "crl": 0, "x509_ca": 0}
        with pytest.raises(ConnectionRefusedError):
            await connect(env, pairing=True)
        assert await exchange(env, "GET", "/settings", b"", identity=identity) == json_answer(
            200, without_networks(sidebar.load_settings(env.app.settings_path)), compact=False)
        assert env.access.state()["phones"][0]["forgetting"] is False
        assert env.logs == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("changes", "reason"), [
    ({"certificate": "garbage"}, "expected exactly one certificate"),
    ({"label": "\t\n "}, "label must be 1 to 80 printable characters"),
])
async def test_malformed_pair_bodies_cost_no_attempt_and_five_validation_refusals_end_their_sources_turn(
        tmp_path, capsys, changes, reason):
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        identity = make_phone(env)
        valid = json.loads(pair_body(code, identity))
        malformed = [b"{", b"[]", b"{}", b"[" * 65000, json.dumps({**valid, "extra": "value"}).encode(),
                     pair_body(code, identity, code=3), pair_body(code, identity, secret="short"),
                     pair_body(code, identity, secret="!" * 22), pair_body(code, identity, secret="a" * 129)]
        for body in malformed:
            assert await exchange(env, "POST", "/pair", body, pairing=True,
                                  headers=[("Content-Type", "application/json")]) == json_answer(400, {"error": "malformed body"})
            assert env.access.state()["window"]["used"] is False
        for index in range(5):
            assert await exchange(env, "POST", "/pair", pair_body(code, identity, **changes), pairing=True,
                                  headers=[("Content-Type", "application/json")]) == json_answer(400, {"error": reason})
        # 127.0.0.1's turn in this window is over, its right code included; the window and its port stay for others.
        assert await exchange(env, "POST", "/pair", pair_body(code, identity), pairing=True,
                              headers=[("Content-Type", "application/json")]) == json_answer(
            403, {"error": "too many failed attempts from this address"})
        assert env.access.state()["window"]["used"] is False
        assert loopback(env).pairing_server is not None
        assert env.access.state()["requests"] == []
        assert env.logs == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "declared", "status", "reason"), [
    ("/action", "bad", 503, "phone access is suspended"),
    ("/action", "0", 503, "phone access is suspended"),
    ("/missing", "0", 404, "not found"),
])
async def test_suspended_requests_are_refused_after_the_route_before_length(tmp_path, capsys, path, declared, status, reason):
    async with running_ports(tmp_path, capsys) as env:
        port = env.ports.panel_port
        env.access.suspend("test suspension")
        assert await exchange(env, path=path, body=b"", declared=declared,
                              headers=[("Content-Type", "application/json")]) == json_answer(status, {"error": reason})
        assert env.ports.panel_port == port
        assert loopback(env).panel_server.is_serving() is True
        assert env.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["forget-own", "forget-other", "suspend"])
async def test_revocation_between_head_and_body_answers_changed_without_action(tmp_path, capsys, revocation):
    gate = DiskGate()
    async with running_ports(tmp_path, capsys, paired=2, write_fn=gate) as env:
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/action", b"", [("Content-Type", "application/json")], declared=len(FOCUS)))
        await writer.drain()
        await until(lambda: env.ports.pending == 0)
        if revocation == "suspend":
            env.access.suspend("test suspension")
        else:
            gate.armed = True
            assert env.access.forget("pairing-1" if revocation == "forget-other" else "pairing-0") is True
            await until(gate.started.is_set)
        if revocation == "forget-other":
            writer.write(FOCUS)
            await writer.drain()
        assert await asyncio.wait_for(reader.read(), 1) == json_answer(503, {"error": "phone access changed"})
        assert env.calls == []
        assert env.askers == []


async def start_live(env, identity):
    reader, writer = await connect(env, identity)
    writer.write(wire("GET", "/live", headers=LIVE_HEADERS))
    await writer.drain()
    assert await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2) == (
        b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\nCache-Control: no-store\r\n\r\n")
    assert await server_message(reader) == (0x81, b'data: {"groups": []}\n\n')
    first, health = await server_message(reader)
    assert first == 0x81
    assert health == b'event: heartbeat\ndata: {"fresh": true}\n\n'
    env.lives += 1
    await until(lambda: env.ports.pending == 0)
    return reader, writer


LIVE_HEADERS = [("Sec-WebSocket-Key", SAMPLE_KEY), ("Upgrade", "websocket"), ("Connection", "Upgrade")]


@pytest.mark.asyncio
async def test_a_live_whose_addresses_cannot_be_named_goes_on_without_them_and_says_why(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        def broken():
            raise RuntimeError("no reading")
        env.ports.live_addresses = broken
        # The stream starts as one with no addresses to name: the daemon's snapshot, then its heartbeat.
        await start_live(env, env.phones[0])
        assert env.logs == ["phone live stream carried no addresses: RuntimeError('no reading')"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_live_requires_a_websocket_and_a_second_live_from_one_phone_is_refused(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        assert await exchange(env, "GET", "/live", b"") == json_answer(400, {"error": "not a WebSocket request"})
        first, first_writer = await start_live(env, env.phones[0])
        other, other_writer = await start_live(env, env.phones[1])
        assert await exchange(env, "GET", "/live", b"", env.phones[0], headers=LIVE_HEADERS) == json_answer(
            409, {"error": "this phone already has a live stream"})
        assert env.ports.pending == 0
        assert len(env.server.subscribers) == 2
        env.server.broadcast(http_wire.sse_frame({"groups": [], "sequence": 7}))
        expected = (0x81, b'data: {"groups": [], "sequence": 7}\n\n')
        assert await server_message(other) == expected
        assert await server_message(first) == expected
        first_writer.close()
        await until(lambda: len(env.server.subscribers) == 1)
        await start_live(env, env.phones[0])


@pytest.mark.asyncio
@pytest.mark.parametrize("revocation", ["forget", "suspend"])
async def test_revocation_closes_live_before_the_forget_write_lands(tmp_path, capsys, revocation):
    gate = DiskGate()
    async with running_ports(tmp_path, capsys, paired=2, write_fn=gate) as env:
        first, first_writer = await start_live(env, env.phones[0])
        other, other_writer = await start_live(env, env.phones[1])
        if revocation == "forget":
            gate.armed = True
            assert env.access.forget("pairing-0") is True
            await until(gate.started.is_set)
        else:
            env.access.suspend("test suspension")
        assert gate.release.is_set() is False
        assert await asyncio.wait_for(first.read(), 1) == b""
        if revocation == "forget":
            env.server.broadcast(http_wire.sse_frame({"groups": [], "sequence": 8}))
            assert await server_message(other) == (0x81, b'data: {"groups": [], "sequence": 8}\n\n')
        else:
            assert await asyncio.wait_for(other.read(), 1) == b""
        assert env.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["close", "deny", "expire", "suspend"])
async def test_closing_a_window_answers_its_poll_and_cancels_other_pairing_connections(tmp_path, capsys, monkeypatch, ending):
    if ending == "expire":
        monkeypatch.setattr(phone_pairing, "PAIR_DEADLINE_SECONDS", 0.3)
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        identity = make_phone(env)
        offer = await offer_from_wire(env, code, identity)
        polling, poll_writer = await start_poll(env, offer["pending"])
        plain, plain_writer = await connect(env, pairing=True, plain=True)
        partial, partial_writer = await connect(env, pairing=True)
        partial_writer.write(wire("POST", "/pair", declared=1000, headers=[("Content-Type", "application/json")]))
        await partial_writer.drain()
        await until(lambda: sum(connection.admitted for connection in env.ports.connections) == 2)
        if ending == "close":
            env.access.close_window()
        elif ending == "deny":
            assert env.access.deny(offer["pending"]) is True
        elif ending == "suspend":
            env.access.suspend("test suspension")
        expected = "denied" if ending == "deny" else "expired"
        assert await asyncio.wait_for(polling.read(), 2) == json_answer(200, {"state": expected})
        assert await asyncio.wait_for(plain.read(), 1) == b""
        assert await asyncio.wait_for(partial.read(), 1) == b""
        await until(lambda: loopback(env).pairing_server is None and env.ports.pending == 0)
        assert env.access.state()["window"] is None


@pytest.mark.asyncio
async def test_unused_window_expires_without_another_request(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_pairing, "PAIR_WINDOW_SECONDS", 0.2)
    async with running_ports(tmp_path, capsys, paired=0) as env:
        await open_pairing(env)
        plain, writer = await connect(env, pairing=True, plain=True)
        assert await asyncio.wait_for(plain.read(), 1) == b""
        assert env.access.state()["window"] is None
        assert loopback(env).pairing_server is None


@pytest.mark.asyncio
async def test_stop_unbinds_both_ports_and_cancels_plain_and_poll_connections(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        offer = await offer_from_wire(env, code, make_phone(env))
        polling, poll_writer = await start_poll(env, offer["pending"])
        plain, plain_writer = await connect(env, plain=True)
        ports = (env.ports.panel_port, env.ports.pairing_port)
        await until(lambda: env.ports.pending == 1)
        listener = loopback(env)
        await asyncio.wait_for(env.ports.stop(), 1)
        assert await asyncio.wait_for(plain.read(), 1) == b""
        assert await asyncio.wait_for(polling.read(), 1) == b""
        assert env.ports.connections == set()
        assert (listener.pending, listener.sources) == (0, {})
        for port in ports:
            with pytest.raises(ConnectionRefusedError):
                await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 1)


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "status", "payload"), [
    ("GET", "/past", 200, {"rows": []}),
    ("GET", "/activity", 400, {"error": "this daemon cannot read activity"}),
    ("POST", "/action", 400, {"error": "unknown verb"}),
    ("POST", "/accounts", 400, {"error": "unknown account op"}),
    ("POST", "/update", 400, {"error": "this daemon cannot update itself"}),
    ("POST", "/statusline", 400, {"error": "this daemon cannot install the statusline bridge"}),
    ("POST", "/tab-status", 400, {"error": "this daemon cannot hand the tab status over"}),
    ("POST", "/context", 400, {"error": "a context read needs a session_id"}),
    ("POST", "/reopen", 400, {"error": "unknown row"}),
    ("POST", "/link", 400, {"error": "a link needs from and to"}),
    ("POST", "/untie", 400, {"error": "an untie needs a pane"}),
    ("POST", "/review", 400, {"error": "a review needs a pane"}),
    ("POST", "/stop-port", 400, {"error": "unknown listener"}),
    ("POST", "/open-port", 400, {"error": "unknown listener"}),
    ("POST", "/github", 400, {"error": "a GitHub page is repository or releases"}),
    ("POST", "/rebuild", 400, {"error": "this daemon cannot rebuild the panel"}),
    ("POST", "/page-error", 400, {"error": "a page error needs an error string"}),
])
async def test_panel_matrix_reaches_each_mac_route(tmp_path, capsys, method, path, status, payload):
    async with running_ports(tmp_path, capsys) as env:
        assert await exchange(env, method, path, b"{}", headers=[("Content-Type", "application/json")]) == json_answer(
            status, payload, compact=False)
        assert env.calls == []


@pytest.mark.asyncio
async def test_panel_settings_post_uses_the_mac_settings_store(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        changes = b'{"ui_scale":1.3}'
        expected = sidebar.load_settings(env.app.settings_path)
        expected["ui_scale"] = 1.3
        assert await exchange(env, "POST", "/settings", changes, headers=[("Content-Type", "application/json")]) == json_answer(
            200, without_networks(expected), compact=False)
        assert sidebar.load_settings(env.app.settings_path) == expected
        assert await exchange(env, "GET", "/settings", b"") == json_answer(200, without_networks(expected), compact=False)


@pytest.mark.asyncio
async def test_pairing_retries_keep_the_offer_and_wrong_requests_do_not_close_it(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        identity = make_phone(env)
        assert await exchange(env, "POST", "/pair", pair_body("wrong-code-placeholder", identity), pairing=True,
                              headers=[("Content-Type", "application/json")]) == json_answer(403, {"error": "wrong code"})
        offer = await offer_from_wire(env, code, identity)
        assert await offer_from_wire(env, code, identity) == offer
        for _ in range(5):
            assert await exchange(env, "POST", "/pair", pair_body(code, identity, secret="different-secret-placeholder"),
                                  pairing=True, headers=[("Content-Type", "application/json")]) == json_answer(
                                      403, {"error": "code already used"})
        assert env.access.state()["window"]["used"] is True
        assert env.access.state()["requests"] == [offer]
        assert await exchange(env, "GET", "/pair/" + offer["pending"], b"", pairing=True,
                              headers=[("X-Pair-Poll", "different-secret-placeholder")]) == json_answer(403, {"error": "not this request"})
        assert await exchange(env, "GET", "/pair/" + "x" * 22, b"", pairing=True,
                              headers=[("X-Pair-Poll", POLL_SECRET)]) == json_answer(403, {"error": "not this request"})
        assert await exchange(env, "GET", "/pair/" + offer["pending"], b"", pairing=True) == json_answer(403, {"error": "missing X-Pair-Poll"})
        assert env.access.state()["window"]["used"] is True
        assert env.calls == []


@pytest.mark.asyncio
async def test_request_deadline_closes_the_port_without_a_poll(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_pairing, "PAIR_DEADLINE_SECONDS", 0.3)
    async with running_ports(tmp_path, capsys, paired=0) as env:
        code = await open_pairing(env)
        await offer_from_wire(env, code, make_phone(env))
        plain, writer = await connect(env, pairing=True, plain=True)
        assert await asyncio.wait_for(plain.read(), 1) == b""
        assert env.access.state()["window"] is None
        assert loopback(env).pairing_server is None


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["oversized", "timeout"])
async def test_unfinished_or_oversized_head_closes_without_a_reply(tmp_path, capsys, monkeypatch, mode):
    async with running_ports(tmp_path, capsys) as env:
        if mode == "timeout":
            monkeypatch.setattr(http_wire, "REQUEST_SECONDS", 0.05)
        reader, writer = await connect(env, env.phones[0])
        if mode == "timeout":
            writer.write(b"GET /settings HTTP/1.1\r\n")
        else:
            writer.write(wire("GET", "/settings", headers=[("X-Padding", "x" * 17000)]))
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 1) == b""
        await until(lambda: env.ports.pending == 0 and env.ports.connections == set())
        assert env.calls == []


@pytest.mark.asyncio
async def test_replacing_a_window_in_one_loop_turn_closes_its_accepted_connections(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=0) as env:
        original = await open_pairing(env)
        plain, plain_writer = await connect(env, pairing=True, plain=True)
        partial, partial_writer = await connect(env, pairing=True)
        partial_writer.write(wire("POST", "/pair", declared=1000, headers=[("Content-Type", "application/json")]))
        await partial_writer.drain()
        await until(lambda: any(connection.admitted for connection in env.ports.connections))
        env.access.close_window()
        replacement = env.access.open_window()
        assert replacement["code"] != original
        assert await asyncio.wait_for(plain.read(), 1) == b""
        assert await asyncio.wait_for(partial.read(), 1) == b""
        await until(lambda: loopback(env).pairing_server is not None)
        assert await exchange(env, "GET", "/settings", b"", pairing=True) == json_answer(404, {"error": "not found"})
        assert env.access.state()["window"]["code"] == replacement["code"]


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/settings", "/action"])
async def test_a_deeply_nested_body_is_answered_as_malformed(tmp_path, capsys, path):
    async with running_ports(tmp_path, capsys) as env:
        assert await exchange(env, "POST", path, b"[" * 2000, headers=[("Content-Type", "application/json")]) == json_answer(
            400, {"error": "malformed body"}, compact=False)
        assert env.calls == []


MALFORMED_SETTINGS = [b"[1]", b"1", b'"x"', b"true", b"1.5", b"Infinity"]
GITHUB_REFUSAL = "a GitHub page is repository or releases"


@pytest.mark.asyncio
@pytest.mark.parametrize("body", MALFORMED_SETTINGS)
async def test_a_settings_body_that_is_no_object_is_answered_400(tmp_path, capsys, body):
    async with running_ports(tmp_path, capsys) as env:
        answer = await exchange(env, "POST", "/settings", body, headers=JSON)
        assert answer == json_answer(400, {"error": "malformed body"}, compact=False)
        assert env.app.settings_path.exists() is False


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    b'{"context_threshold":1e400,"ui_scale":1.3}',
    b'{"context_threshold":Infinity,"ui_scale":1.3}',
    b'{"volume":' + b"1" + b"0" * 400 + b',"ui_scale":1.3}',
])
async def test_a_setting_too_large_to_coerce_is_dropped_like_any_value_it_rejects(tmp_path, capsys, body):
    async with running_ports(tmp_path, capsys) as env:
        answer = await exchange(env, "POST", "/settings", body, headers=JSON)
        assert answer == json_answer(200, without_networks({**sidebar.DEFAULT_SETTINGS, "ui_scale": 1.3}), compact=False)


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [b'{"page":[1]}', b'{"page":{}}'])
async def test_a_github_page_that_is_no_string_is_answered_400(tmp_path, capsys, body):
    async with running_ports(tmp_path, capsys) as env:
        opened = []
        env.app.github_fn = lambda page, check: opened.append(page)
        answer = await exchange(env, "POST", "/github", body, headers=JSON)
        assert answer == json_answer(400, {"error": GITHUB_REFUSAL}, compact=False)
        assert opened == []


@pytest.mark.asyncio
async def test_a_page_error_with_a_lone_surrogate_is_answered_400(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        answer = await exchange(env, "POST", "/page-error", b'{"error":"\\ud800"}', headers=JSON)
        assert answer == json_answer(400, {"error": "a page error needs an error string"}, compact=False)


@pytest.mark.asyncio
async def test_the_daemons_refusal_reaches_the_phone_with_its_real_reason_phrase_for_a_request_and_a_live(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        env.app.phone_on.value = False
        refused = json_answer(503, {"error": "phone access changed"}, compact=False)
        assert await exchange(env, headers=JSON) == refused
        assert await exchange(env, "GET", "/live", b"", headers=LIVE_HEADERS) == refused
        assert env.calls == []
        assert env.ports._live == {}


@pytest.mark.asyncio
async def test_the_gateway_answers_a_phones_ping_and_close_itself_and_relays_a_large_frame_whole(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await start_live(env, env.phones[0])
        writer.write(client_frame(http_wire.LIVE_PING, b"still there"))
        await writer.drain()
        assert await server_message(reader) == (0x80 | http_wire.LIVE_PONG, b"still there")
        # A byte sent on to the daemon would have ended its stream as a protocol error: it still broadcasts.
        large = http_wire.sse_frame({"groups": [], "pad": "x" * 200000})
        env.server.broadcast(large)
        assert await server_message(reader) == (0x81, large)
        assert len(env.server.subscribers) == 1
        writer.write(client_frame(http_wire.LIVE_CLOSE, b""))
        await writer.drain()
        assert await server_message(reader) == (0x80 | http_wire.LIVE_CLOSE, b"")
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await until(lambda: env.server.subscribers == set() and env.ports._live == {})
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_pong_never_lands_inside_a_frame_the_gateway_is_relaying(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await start_live(env, env.phones[0])
        large = http_wire.sse_frame({"groups": [], "pad": "x" * 200000})
        relayed = asyncio.Event()

        async def pinging():
            sent = 0
            while not relayed.is_set():
                writer.write(client_frame(http_wire.LIVE_PING, b"%d" % sent))
                await writer.drain()
                sent += 1
                await asyncio.sleep(0.001)
            return sent

        pings = asyncio.ensure_future(pinging())
        try:
            for _ in range(5):
                env.server.broadcast(large)
            frames, pongs = 0, []
            while frames < 5:
                first, payload = await server_message(reader)
                if first == 0x80 | http_wire.LIVE_PONG:
                    pongs.append(payload)
                else:
                    # Each of the daemon's frames whole, with no pong's bytes inside it.
                    assert (first, len(payload), payload == large) == (0x81, len(large), True)
                    frames += 1
        finally:
            relayed.set()
            sent = await pings
        while len(pongs) < sent:
            first, payload = await server_message(reader)
            assert first == 0x80 | http_wire.LIVE_PONG
            pongs.append(payload)
        assert sent >= 1 and pongs == [b"%d" % number for number in range(sent)]
        assert env.logs == []


@pytest.mark.asyncio
async def test_the_daemons_end_of_a_live_lease_ends_the_phones_stream_with_one_close_frame(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await start_live(env, env.phones[0])
        env.app.phone_on.value = False
        assert await server_message(reader) == (0x80 | http_wire.LIVE_CLOSE, b"")
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await until(lambda: env.ports._live == {})


@pytest.mark.asyncio
async def test_with_the_daemon_gone_a_request_and_a_live_are_answered_503_and_nothing_is_held(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        daemon_gone(env)
        gone = json_answer(503, {"error": "the panel is not running"})
        assert await exchange(env, headers=JSON) == gone
        assert await exchange(env, "GET", "/live", b"", headers=LIVE_HEADERS) == gone
        assert env.calls == []
        assert env.ports._live == {}
        assert env.access._leases == set()


@pytest.mark.asyncio
async def test_another_phones_forget_mid_request_answers_this_phone_503_changed(tmp_path, capsys):
    accounts = WaitingAccounts()
    async with running_ports(tmp_path, capsys, paired=2) as env:
        env.app.accounts_fn = accounts
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/accounts", b'{"op":"read"}', JSON))
        await writer.drain()
        assert await asyncio.to_thread(accounts.inside.wait, 10)
        assert env.access.forget("pairing-1") is True
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(503, {"error": "phone access changed"},
                                                                       compact=False)
        accounts.release.set()
        assert await asyncio.to_thread(accounts.checked.wait, 10)
        assert accounts.outcomes == ["admitted", "refused"]
        await until(lambda: env.access._leases == set() and env.ports.connections == set())


@pytest.mark.asyncio
async def test_a_daemon_that_ends_a_lease_with_no_reply_answers_an_admitted_phone_503_and_is_logged(tmp_path, capsys):
    async def dying(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.close()

    async with running_ports(tmp_path, capsys) as env:
        daemon_gone(env)
        stand_in = await asyncio.start_unix_server(dying, str(env.folder / "daemon.sock"))
        try:
            assert await exchange(env, headers=JSON) == json_answer(503, {"error": "the panel stopped answering"})
            assert await exchange(env, "GET", "/live", b"", headers=LIVE_HEADERS) == json_answer(
                503, {"error": "the panel stopped answering"})
        finally:
            stand_in.close()
            await stand_in.wait_closed()
        assert env.logs == ["phone request not answered: the daemon ended the lease before its reply"] * 2
        assert env.calls == []


@asynccontextmanager
async def daemon_answering(env, reply):
    """The daemon's end of the link answering every lease with the bytes `reply`, whatever was asked."""
    async def answering(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(reply)
        await writer.drain()
        writer.close()

    daemon_gone(env)
    stand_in = await asyncio.start_unix_server(answering, str(env.folder / "daemon.sock"))
    try:
        yield
    finally:
        stand_in.close()
        await stand_in.wait_closed()


@pytest.mark.asyncio
@pytest.mark.parametrize("status, why", [(b"299", "a status of 299"), (b"199", "a status of 199"),
                                         (b"600", "a status of 600"), (b"2000", "a status of 2000")])
async def test_a_daemon_status_the_phones_head_cannot_carry_is_answered_as_a_panel_that_stopped_answering(
        tmp_path, capsys, status, why):
    async with running_ports(tmp_path, capsys) as env:
        reply = b"HTTP/1.1 " + status + b" OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}"
        async with daemon_answering(env, reply):
            assert await exchange(env, headers=JSON) == json_answer(503, {"error": "the panel stopped answering"})
        assert env.logs == [f"phone request not answered: {why}"]
        assert env.failures == []


@pytest.mark.asyncio
@pytest.mark.parametrize("head", [
    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\nSet-Cookie: x=1\r\nContent-Length: 2\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\rSet-Cookie: x=1\r\nContent-Length: 2\r\n\r\n",
    b"HTTP/1.1 200 OK\nSet-Cookie: x=1\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n",
    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nX: a\nSet-Cookie: x=1\r\n\r\n",
], ids=["LF in the content type", "CR in the content type", "LF in the status line", "LF in another header"])
async def test_a_bare_cr_or_lf_in_the_daemons_reply_head_is_answered_as_a_panel_that_stopped_answering(
        tmp_path, capsys, head):
    async with running_ports(tmp_path, capsys) as env:
        async with daemon_answering(env, head + b"{}"):
            assert await exchange(env, headers=JSON) == json_answer(503, {"error": "the panel stopped answering"})
        assert env.logs == ["phone request not answered: a bare CR or LF in the reply's head"]
        assert env.failures == []


@pytest.mark.asyncio
async def test_a_target_no_request_head_can_carry_is_answered_400_and_nothing_is_forwarded(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await connect(env, env.phones[0])
        writer.write(b"GET /settings?x=\xff HTTP/1.1\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(400, {"error": "malformed target"})
        assert env.access._leases == set()


@pytest.mark.asyncio
async def test_a_request_the_daemon_never_answers_is_answered_504_at_the_deadline_and_its_lease_ends(
        tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_ports, "PHONE_FORWARD_SECONDS", 0.2)
    accounts = WaitingAccounts()
    async with running_ports(tmp_path, capsys) as env:
        env.app.accounts_fn = accounts
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/accounts", b'{"op":"read"}', JSON))
        await writer.drain()
        assert await asyncio.to_thread(accounts.inside.wait, 10)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(504, {"error": "the panel did not answer"})
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        accounts.release.set()
        assert await asyncio.to_thread(accounts.checked.wait, 10)
        # The lease's end is the phone's revocation as the daemon reads it: the effect still to come refuses.
        assert accounts.outcomes == ["admitted", "refused"]


@pytest.mark.asyncio
async def test_work_the_daemon_holds_past_the_deadline_after_its_reply_ends_with_the_lease(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_ports, "PHONE_FORWARD_SECONDS", 0.2)
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched
        assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
        await until(lambda: dispatched.ended == ["cancelled"])
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        assert env.logs == ["phone lease ended: the daemon held it 0.2 s past its reply"]


@pytest.mark.asyncio
async def test_a_live_the_daemon_never_opens_is_answered_504_at_the_deadline(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_ports, "PHONE_FORWARD_SECONDS", 0.2)
    silent = asyncio.Event()

    async def never_answering(reader, writer):
        await silent.wait()
        writer.close()

    async with running_ports(tmp_path, capsys) as env:
        daemon_gone(env)
        stand_in = await asyncio.start_unix_server(never_answering, str(env.folder / "daemon.sock"))
        try:
            assert await exchange(env, "GET", "/live", b"", headers=LIVE_HEADERS) == json_answer(
                504, {"error": "the panel did not answer"})
            await until(lambda: env.ports._live == {} and env.access._leases == set())
        finally:
            silent.set()
            stand_in.close()
            await stand_in.wait_closed()


@pytest.mark.asyncio
async def test_the_phones_connection_ends_with_its_answer_while_the_lease_stays_held_for_the_daemons_work(tmp_path, capsys):
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched
        # Read to the connection's end, within the wait an exchange allows: the answer does not wait on the work.
        assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
        assert dispatched.ended == []
        assert len(env.access._leases) == 1 and len(env.ports.connections) == 1
        # The work is still the phone's: its Forget ends it.
        assert env.access.forget("pairing-0") is True
        await until(lambda: dispatched.ended == ["cancelled"])
        await until(lambda: env.access._leases == set() and env.ports.connections == set())


@pytest.mark.asyncio
async def test_a_peer_withholding_close_notify_loses_its_socket_at_the_close_deadline_while_its_lease_is_still_held(
        tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_ports, "PHONE_CLOSE_SECONDS", 0.05)
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched
        answer = await asyncio.to_thread(exchange_withholding_close_notify, env.ports.panel_port,
                                         client_context(env, env.phones[0]), wire("POST", "/action", FOCUS, JSON), 1)
        assert answer == (json_answer(200, {"ok": True}, compact=False), True)
        assert dispatched.ended == [] and len(env.access._leases) == 1
        dispatched.release.set()
        await until(lambda: dispatched.ended == ["finished"])
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        await asyncio.sleep(0.2)
        assert env.failures == []


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["close", "abort"])
async def test_a_phone_that_hangs_up_before_its_answer_leaves_the_work_dispatched_for_it_running(tmp_path, capsys, how):
    dispatched = Dispatched()
    async with running_ports(tmp_path, capsys) as env:
        env.app.action_fn = dispatched
        reader, writer = await connect(env, env.phones[0])
        writer.write(wire("POST", "/action", FOCUS, JSON))
        await writer.drain()
        if how == "close":
            writer.close()
        else:
            writer.transport.abort()
        # The gateway's write of the answer fails, and is logged; the work is ended by nothing but its own end.
        await until(lambda: dispatched.ended or env.logs)
        assert dispatched.ended == []
        assert len(env.logs) == 1 and env.logs[0].startswith("phone answer not written: "), env.logs
        assert len(env.access._leases) == 1
        dispatched.release.set()
        await until(lambda: dispatched.ended == ["finished"])
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        assert env.failures == []


@pytest.mark.asyncio
async def test_a_phone_reset_while_a_write_to_it_waits_raises_in_that_wait_and_in_its_reads(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        reader, writer = await start_live(env, env.phones[0])
        (connection,) = env.ports.connections
        # Frames far larger than the sockets buffer, to a phone that never reads: the gateway's writes wait on it.
        for sequence in range(3):
            env.server.broadcast(http_wire.sse_frame({"groups": [], "sequence": sequence, "pad": "x" * (2 << 20)}))
        # At its high-water mark the transport pauses the writes of its protocol.
        transport = connection.writer.transport
        await until(lambda: transport.get_write_buffer_size() >= transport.get_write_buffer_limits()[1])
        waiting = asyncio.ensure_future(connection.writer.drain())
        # One loop turn runs the drain to its wait.
        await asyncio.sleep(0)
        assert not waiting.done()
        writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        writer.transport.abort()
        with pytest.raises((ConnectionResetError, BrokenPipeError)):
            await asyncio.wait_for(waiting, 1)
        with pytest.raises((ConnectionResetError, BrokenPipeError)):
            await asyncio.wait_for(connection.reader.read(1), 1)
        # The stream's own close holds no exception that nobody retrieves.
        assert await asyncio.wait_for(connection.writer.wait_closed(), 1) is None
        await until(lambda: env.ports.connections == set() and not env.server.subscribers)
        assert env.logs == []


class HeldEach:
    """An action route that dispatches one task under its asker per call; each waits on a release of its own."""

    def __init__(self):
        self.releases = []

    def __call__(self, session_id, verb, text, asker):
        release = asyncio.Event()
        self.releases.append(release)
        asker.dispatch(release.wait())


@pytest.mark.asyncio
async def test_a_phones_ninth_request_in_flight_is_refused_until_one_of_its_eight_ends(tmp_path, capsys):
    held = HeldEach()
    async with running_ports(tmp_path, capsys, paired=2) as env:
        env.app.action_fn = held
        try:
            for _ in range(8):
                assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
            assert (len(held.releases), len(env.access._leases)) == (8, 8)
            assert await exchange(env, headers=JSON) == json_answer(503, {"error": "too many requests from this phone"})
            # Nothing of the ninth was forwarded, and no lease was opened for it.
            assert (len(held.releases), len(env.access._leases)) == (8, 8)
            # The count is each phone's own.
            assert await exchange(env, identity=env.phones[1], headers=JSON) == json_answer(200, {"ok": True}, compact=False)
            assert (len(held.releases), len(env.access._leases)) == (9, 9)
            held.releases[0].set()
            await until(lambda: len(env.access._leases) == 8)
            assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
            assert (len(held.releases), len(env.access._leases)) == (10, 9)
        finally:
            for release in held.releases:
                release.set()
        await until(lambda: env.access._leases == set() and env.ports.connections == set())
        assert env.logs == [] and env.failures == []
