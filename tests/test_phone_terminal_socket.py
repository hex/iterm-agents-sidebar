# ABOUTME: Serves phone terminals through the gateway's real panel port over loopback TLS, on a scratch tmux server:
# ABOUTME: POST /term and its refusals, the terminal's WebSocket both ways, its closes, revocation and the caps.
import asyncio
import json
import os
import secrets
import shutil
import struct
import tempfile
import time
from contextlib import asynccontextmanager

import pytest

import http_wire
import phone_ports
import phone_terminal
from test_integration import client_frame, server_message
from test_phone_listener import JSON, LIVE_HEADERS, connect, exchange, json_answer, running_ports, wire
from test_phone_pairing import DiskGate, until
from test_phone_terminal import (CLEAN_ENV, TMUX, MacClient, Server, layout, print_in_pane, process_gone, processes_naming,
                                 settle)

BINARY = 0x80 | http_wire.LIVE_BINARY
CLOSE = 0x80 | http_wire.LIVE_CLOSE


def frame_with(socket, *panes):
    """A daemon snapshot whose rows name these tmux panes of the server at `socket`, and one row that names none."""
    rows = [{"session_id": f"s{index}", "tmux_pane": pane, "tmux_socket": socket} for index, pane in enumerate(panes)]
    return {"groups": [{"name": "AGENTS", "rows": [*rows, {"session_id": "plain"}]}]}


def closing(code, reason):
    return (CLOSE, struct.pack("!H", code) + reason)


@pytest.fixture
def scratch_tmux(monkeypatch, process_with_non_utf8_argv):
    """A tmux server of the test's own at a socket only the daemon's frame names: session main, window 0 holding %0
    and %1, sized 120x40. The gateway's default server, under a TMUX_TMPDIR nothing else uses, does not run, so a
    terminal that missed the frame's socket reaches no pane, and never this Mac's own."""
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    for name in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(name, raising=False)
    tmux = Server([TMUX, "-S", os.path.join(folder, "scratch"), "-f", "/dev/null"])
    tmux.socket = os.path.join(folder, "scratch")
    tmux.run("new-session", "-d", "-s", "main", "-x", "120", "-y", "40", "cat")
    tmux.start_no_login_shells()
    tmux.run("split-window", "-t", "main:0", "cat")
    tmux.run("select-pane", "-t", "%0")
    server_pid = int(tmux.run("display-message", "-p", "#{pid}"))
    yield tmux
    tmux.run("kill-server", check=False)
    deadline = time.monotonic() + 3
    while not process_gone(server_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert process_gone(server_pid)
    shutil.rmtree(folder)


@pytest.fixture
def ports_with_tmux(tmp_path, capsys, scratch_tmux):
    """running_ports, with the daemon's snapshot naming %0 and %1 of the scratch server."""
    @asynccontextmanager
    async def started(**kwargs):
        async with running_ports(tmp_path, capsys, **kwargs) as env:
            env.tmux = scratch_tmux
            env.app.snapshot_fn = lambda: frame_with(scratch_tmux.socket, "%0", "%1")
            yield env
    return started


async def live(env, identity, frame=None):
    """A phone's /live, read through the daemon's first snapshot and heartbeat."""
    reader, writer = await connect(env, identity)
    writer.write(wire("GET", "/live", headers=LIVE_HEADERS))
    await writer.drain()
    assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)).startswith(b"HTTP/1.1 101 ")
    first, snapshot = await server_message(reader)
    assert (first, json.loads(snapshot.removeprefix(b"data: "))) == (0x81, frame or frame_with(env.tmux.socket, "%0", "%1"))
    assert (await server_message(reader))[1].startswith(b"event: heartbeat\n")
    env.lives += 1
    return reader, writer


async def term(env, identity, body):
    return await exchange(env, "POST", "/term", body, identity, headers=JSON)


async def new_terminal(env, identity, pane="%1"):
    answer = await term(env, identity, json.dumps({"pane": pane}).encode())
    head, _, body = answer.partition(b"\r\n\r\n")
    assert head.startswith(b"HTTP/1.1 200 OK\r\n"), answer
    terminal_id = json.loads(body)["id"]
    assert len(terminal_id) == 22
    return terminal_id


async def ask_socket(env, identity, terminal_id, headers=LIVE_HEADERS):
    reader, writer = await connect(env, identity)
    writer.write(wire("GET", f"/term/{terminal_id}/ws", headers=headers))
    await writer.drain()
    return reader, writer


async def open_socket(env, identity, terminal_id):
    """The terminal's WebSocket, once its tmux client is a client of the scratch server."""
    reader, writer = await ask_socket(env, identity, terminal_id)
    assert await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5) == (
        b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        b"Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\nCache-Control: no-store\r\n\r\n")
    await settle(lambda: len(phone_clients(env)) >= 1)
    return reader, writer


def phone_clients(env):
    """{client pid: (session, window, pane, width, height)} of the scratch server's clients the phone sessions hold."""
    return {pid: client for pid, client in env.tmux.clients().items() if client[0].startswith("phone-")}


async def output_until(reader, needle, seconds=5):
    """The terminal's binary messages up to the one that completes `needle`; every one of them binary."""
    seen = bytearray()
    deadline = time.monotonic() + seconds
    while needle not in seen:
        first, payload = await asyncio.wait_for(server_message(reader), max(deadline - time.monotonic(), 0.01))
        assert first == BINARY, (first, payload)
        seen.extend(payload)
    return bytes(seen)


async def output_then_close(reader, seconds=5):
    """Reads the terminal's output through to its close frame, then the connection's end -> (output, that frame)."""
    deadline = time.monotonic() + seconds
    output = b""
    while True:
        first, payload = await asyncio.wait_for(server_message(reader), max(deadline - time.monotonic(), 0.01))
        if first != BINARY:
            assert await asyncio.wait_for(reader.read(), 2) == b""
            return output, (first, payload)
        output += payload


async def close_after_output(reader, seconds=5):
    """Reads the terminal's output through to its close frame -> that frame, then the connection's end."""
    return (await output_then_close(reader, seconds))[1]


@pytest.mark.asyncio
async def test_a_phone_types_into_a_pane_its_frame_lists_reads_it_back_and_resizes_its_client(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        terminal_id = await new_terminal(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], terminal_id)
        [(session, window, pane, width, height)] = phone_clients(env).values()
        assert (window, pane, width, height) == (0, "%1", 80, 24)
        word = "typed-" + secrets.token_hex(4)
        writer.write(client_frame(http_wire.LIVE_BINARY, word.encode() + b"\r"))
        await writer.drain()
        await settle(lambda: env.tmux.screen("%1") == [word, word])
        await output_until(reader, print_in_pane(env.tmux, "%1", "printed-").encode())
        assert env.tmux.screen("%0") == []
        writer.write(client_frame(http_wire.LIVE_TEXT, b'{"resize": [61, 33]}'))
        await writer.drain()
        await settle(lambda: [client[3:] for client in phone_clients(env).values()] == [(61, 33)])
        writer.write(client_frame(http_wire.LIVE_PING, b"still there"))
        await writer.drain()
        await output_until_pong(reader, b"still there")


async def output_until_pong(reader, payload):
    while True:
        first, received = await server_message(reader)
        if first == 0x80 | http_wire.LIVE_PONG:
            assert received == payload
            return
        assert first == BINARY


@pytest.mark.asyncio
async def test_a_pane_is_opened_only_from_the_last_snapshot_relayed_to_that_phone(ports_with_tmux):
    async with ports_with_tmux(paired=2) as env:
        # No stream yet: no frame lists any pane.
        assert await term(env, env.phones[0], b'{"pane": "%1"}') == json_answer(404, {"error": "no such pane"})
        reader, writer = await live(env, env.phones[0])
        assert await term(env, env.phones[1], b'{"pane": "%1"}') == json_answer(404, {"error": "no such pane"})
        assert await term(env, env.phones[0], b'{"pane": "%7"}') == json_answer(404, {"error": "no such pane"})
        await new_terminal(env, env.phones[0], "%0")
        env.server.broadcast(http_wire.sse_frame(frame_with(env.tmux.socket, "%0")))
        snapshot = (await server_message(reader))[1]
        assert json.loads(snapshot.removeprefix(b"data: ")) == frame_with(env.tmux.socket, "%0")
        assert await term(env, env.phones[0], b'{"pane": "%1"}') == json_answer(404, {"error": "no such pane"})
        # The stream's end keeps its last snapshot.
        writer.close()
        await until(lambda: env.ports._live == {})
        await new_terminal(env, env.phones[0], "%0")


@pytest.mark.asyncio
@pytest.mark.parametrize("body, status, reason", [
    (b'{"pane": "1"}', 400, "malformed pane"),
    (b'{"pane": "%1;kill-server"}', 400, "malformed pane"),
    (b'{"pane": "%1 "}', 400, "malformed pane"),
    (b'{"pane": 1}', 400, "malformed pane"),
    (b'{"pane": "%1", "cols": 80}', 400, "malformed body"),
    # The phone names a pane alone; the server it is on comes from the frame the gateway relayed.
    (b'{"pane": "%1", "socket": "/private/tmp/elsewhere"}', 400, "malformed body"),
    (b'{}', 400, "malformed body"),
    (b'["%1"]', 400, "malformed body"),
    (b'not json', 400, "malformed body"),
])
async def test_a_term_body_that_names_no_pane_id_is_refused_and_starts_nothing(ports_with_tmux, body, status, reason):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        assert await term(env, env.phones[0], body) == json_answer(status, {"error": reason})
        assert env.tmux.sessions() == ["main"]


@pytest.mark.asyncio
async def test_a_term_without_a_json_content_type_is_refused(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        assert await exchange(env, "POST", "/term", b'{"pane": "%1"}', env.phones[0]) == json_answer(
            415, {"error": "expected application/json"})


@pytest.mark.asyncio
async def test_a_phone_holds_four_terminals_and_another_phone_its_own_four(ports_with_tmux):
    async with ports_with_tmux(paired=2) as env:
        await live(env, env.phones[0])
        await live(env, env.phones[1])
        unopened = await new_terminal(env, env.phones[0])
        held = [await new_terminal(env, env.phones[0]) for _ in range(4)]
        assert len({unopened, *held}) == 5
        # The fifth took the place of the one this phone had not opened.
        reader, _ = await ask_socket(env, env.phones[0], unopened)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})
        opened = [await open_socket(env, env.phones[0], terminal_id) for terminal_id in held]
        assert await term(env, env.phones[0], b'{"pane": "%1"}') == json_answer(
            409, {"error": "this phone already has four terminals"})
        await new_terminal(env, env.phones[1])
        # A terminal whose socket ended gives its place back.
        reader, writer = opened[0]
        writer.write(client_frame(http_wire.LIVE_CLOSE, b""))
        await writer.drain()
        assert await close_after_output(reader) == (CLOSE, b"")
        await new_terminal(env, env.phones[0])


@pytest.mark.asyncio
async def test_a_terminal_socket_is_refused_to_another_phone_to_an_unknown_id_twice_and_without_a_key(ports_with_tmux):
    async with ports_with_tmux(paired=2) as env:
        await live(env, env.phones[0])
        terminal_id = await new_terminal(env, env.phones[0])
        reader, _ = await ask_socket(env, env.phones[0], terminal_id, headers=[])
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(400, {"error": "not a WebSocket request"})
        reader, _ = await ask_socket(env, env.phones[1], terminal_id)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})
        reader, _ = await ask_socket(env, env.phones[0], "A" * 22)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})
        assert phone_clients(env) == {}
        first, first_writer = await open_socket(env, env.phones[0], terminal_id)
        reader, _ = await ask_socket(env, env.phones[0], terminal_id)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(409, {"error": "this terminal is already open"})
        assert len(phone_clients(env)) == 1
        first_writer.close()
        await settle(lambda: phone_clients(env) == {})
        reader, _ = await ask_socket(env, env.phones[0], terminal_id)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})


@pytest.mark.asyncio
@pytest.mark.parametrize("message, reason", [
    (client_frame(http_wire.LIVE_TEXT, b'{"resize": [19, 24]}'), b"size out of range"),
    (client_frame(http_wire.LIVE_TEXT, b'{"resize": [80, 201]}'), b"size out of range"),
    (client_frame(http_wire.LIVE_TEXT, b'{"resize": [true, 24]}'), b"size out of range"),
    (client_frame(http_wire.LIVE_TEXT, b'{"resize": [80, 24], "x": 1}'), b"not a resize"),
    (client_frame(http_wire.LIVE_TEXT, b'{"resize": [80]}'), b"not a resize"),
    (client_frame(http_wire.LIVE_TEXT, b'ls'), b"not a resize"),
    # A first fragment of a binary message, its FIN bit clear.
    (bytes([http_wire.LIVE_BINARY]) + client_frame(http_wire.LIVE_BINARY, b"ls")[1:], b"message refused"),
    (client_frame(0x0, b"ls"), b"message refused"),
    (b"\x82\xff" + (65537).to_bytes(8, "big") + b"\x00\x00\x00\x00", b"message refused"),
])
async def test_a_message_other_than_keys_or_a_resize_closes_the_socket_and_ends_the_client(ports_with_tmux, message,
                                                                                         reason):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        [pid] = phone_clients(env)
        writer.write(message)
        await writer.drain()
        assert await close_after_output(reader) == closing(1008, reason)
        await settle(lambda: process_gone(pid))
        await settle(lambda: env.tmux.sessions() == ["main"])
        assert env.tmux.screen("%1") == []


PING = 0x80 | http_wire.LIVE_PING


@pytest.mark.asyncio
async def test_a_phone_that_answers_no_ping_is_closed_and_its_client_ended(ports_with_tmux, monkeypatch):
    monkeypatch.setattr(phone_ports, "TERMINAL_PING_SECONDS", 0.3)
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        terminal_id = await new_terminal(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], terminal_id)
        [pid] = phone_clients(env)
        # A phone gone from the network sends nothing: one ping, then, a period later, the close.
        heard = []
        deadline = time.monotonic() + 3
        while not heard or heard[-1][0] != CLOSE:
            assert time.monotonic() < deadline, heard
            first, payload = await asyncio.wait_for(server_message(reader), 2)
            if first != BINARY:
                heard.append((first, payload))
        assert heard == [(PING, b""), closing(1001, b"no answer")]
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await settle(lambda: process_gone(pid))
        assert env.ports.terminals.get(terminal_id, "pairing-0") is None
        await settle(lambda: env.tmux.sessions() == ["main"])


@pytest.mark.asyncio
async def test_a_phone_that_stops_reading_while_its_pane_prints_is_closed_and_its_client_ended(ports_with_tmux,
                                                                                               monkeypatch):
    monkeypatch.setattr(phone_ports, "TERMINAL_PING_SECONDS", 0.3)
    monkeypatch.setattr(phone_ports, "PHONE_CLOSE_SECONDS", 0.5)
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        terminal_id = await new_terminal(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], terminal_id)
        [pid] = phone_clients(env)
        # Off the network: nothing more is read, while the pane prints far more than the connection holds.
        writer.transport.pause_reading()
        line = "x" * 4000
        for _ in range(300):
            await asyncio.to_thread(env.tmux.run, "send-keys", "-t", "%1", "-l", line)
            await asyncio.to_thread(env.tmux.run, "send-keys", "-t", "%1", "Enter")
            if process_gone(pid):
                break
        await settle(lambda: process_gone(pid), 5)
        assert env.ports.terminals.get(terminal_id, "pairing-0") is None
        await settle(lambda: env.tmux.sessions() == ["main"])
        writer.transport.abort()


@pytest.mark.asyncio
async def test_a_phone_that_answers_each_ping_keeps_its_terminal(ports_with_tmux, monkeypatch):
    monkeypatch.setattr(phone_ports, "TERMINAL_PING_SECONDS", 0.3)
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        pings = 0
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline:
            first, payload = await asyncio.wait_for(server_message(reader), 2)
            assert first in (BINARY, PING), (first, payload)
            if first == PING:
                pings += 1
                writer.write(client_frame(http_wire.LIVE_PONG, payload))
                await writer.drain()
        assert pings >= 3
        word = "answered-" + secrets.token_hex(4)
        writer.write(client_frame(http_wire.LIVE_BINARY, word.encode() + b"\r"))
        await writer.drain()
        await settle(lambda: env.tmux.screen("%1") == [word, word])
        assert len(phone_clients(env)) == 1

@pytest.mark.asyncio
@pytest.mark.parametrize("ending", [["kill-pane", "-t", "%1"], ["send-keys", "-t", "%1", "C-d"]],
                         ids=["killed", "its-program-exits"])
async def test_the_panes_end_closes_the_socket_with_exited_and_frees_the_place(ports_with_tmux, ending):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        [pid] = phone_clients(env)
        env.tmux.run(*ending)
        await settle(lambda: env.tmux.panes() == ["%0"])
        # The window keeps %0, so the client would stay on it: the pane's end is the gateway's to see.
        assert await close_after_output(reader, phone_terminal.PANE_CHECK_SECONDS + 2) == closing(1000, b"exited")
        await settle(lambda: process_gone(pid))
        await settle(lambda: env.tmux.sessions() == ["main"])
        held = [await new_terminal(env, env.phones[0], "%0") for _ in range(4)]
        assert len(held) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("pick", [["select-pane", "-t", "%1"], ["select-pane", "-Z", "-t", "%1"]], ids=["split-shown", "still-zoomed"])
async def test_another_pane_picked_on_the_mac_ends_the_terminal_and_gives_the_split_back(ports_with_tmux, pick):
    async with ports_with_tmux() as env:
        async with MacClient(env.tmux):
            await settle(lambda: layout(env.tmux)[0][0][1] == 120)
            env.tmux.run("resize-pane", "-t", "%1", "-y", "9")
            before = layout(env.tmux)
            assert before == ([("%0", 120, 29), ("%1", 120, 9)], False)
            await live(env, env.phones[0])
            reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0], "%0"))
            writer.write(client_frame(http_wire.LIVE_TEXT, b'{"resize": [46, 25]}'))
            await writer.drain()
            await settle(lambda: layout(env.tmux)[1] and layout(env.tmux)[0][0][1] == 46)
            [pid] = phone_clients(env)
            env.tmux.run(*pick)
            assert await close_after_output(reader, phone_terminal.PANE_CHECK_SECONDS + 2) == closing(
                1000, b"another pane picked")
            await settle(lambda: process_gone(pid))
            await settle(lambda: layout(env.tmux) == before)
            assert env.tmux.run("display-message", "-p", "-t", "main:0", "#{pane_id}") == "%1\n"
            assert env.tmux.run("show-options", "-w", "-t", "main:0") == ""


@pytest.mark.asyncio
async def test_the_macs_tab_change_leaves_the_terminal_open_and_the_phones_own_ends_it(ports_with_tmux):
    async with ports_with_tmux() as env:
        env.tmux.run("new-window", "-d", "-t", "main:1", "cat")
        async with MacClient(env.tmux):
            await live(env, env.phones[0])
            reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
            env.tmux.run("select-window", "-t", "main:1")
            await asyncio.sleep(phone_terminal.PANE_CHECK_SECONDS + 0.5)
            word = "still-here-" + secrets.token_hex(4)
            writer.write(client_frame(http_wire.LIVE_BINARY, word.encode() + b"\r"))
            await writer.drain()
            await settle(lambda: env.tmux.screen("%1") == [word, word])
            writer.write(client_frame(http_wire.LIVE_BINARY, b"\x02n"))  # tmux's own keys for the next window
            await writer.drain()
            assert await close_after_output(reader, phone_terminal.PANE_CHECK_SECONDS + 2) == closing(
                1000, b"another pane picked")


@pytest.mark.asyncio
async def test_the_macs_pane_returns_to_full_width_when_the_phone_leaves(ports_with_tmux):
    async with ports_with_tmux() as env:
        def window_size():
            return env.tmux.run("display-message", "-p", "-t", "main:0", "#{window_width}x#{window_height}").strip()
        async with MacClient(env.tmux):
            # A 120x40 client and its status line.
            await settle(lambda: window_size() == "120x39")
            await live(env, env.phones[0])
            reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
            writer.write(client_frame(http_wire.LIVE_TEXT, b'{"resize": [60, 30]}'))
            await writer.drain()
            await settle(lambda: window_size() == "60x29")
            writer.write(client_frame(http_wire.LIVE_CLOSE, b""))
            await writer.drain()
            assert await close_after_output(reader) == (CLOSE, b"")
            await settle(lambda: window_size() == "120x39")
            assert phone_clients(env) == {}


@pytest.mark.asyncio
async def test_a_terminal_nobody_opens_in_time_is_ended_and_gives_its_place_back(ports_with_tmux, monkeypatch):
    monkeypatch.setattr(phone_terminal, "UNATTACHED_LIMIT", 0.3)
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        idle = [await new_terminal(env, env.phones[0]) for _ in range(4)]
        await asyncio.sleep(0.5)
        reader, _ = await ask_socket(env, env.phones[0], idle[0])
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})
        assert len([await new_terminal(env, env.phones[0]) for _ in range(4)]) == 4


@pytest.mark.asyncio
async def test_forget_closes_its_phones_terminal_while_the_records_write_is_held_and_leaves_another_phone_typing(
        ports_with_tmux):
    gate = DiskGate()
    async with ports_with_tmux(paired=2, write_fn=gate) as env:
        await live(env, env.phones[0])
        await live(env, env.phones[1])
        forgotten, forgotten_writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        unattached = await new_terminal(env, env.phones[0])
        await settle(lambda: len(phone_clients(env)) == 1)
        [forgotten_pid] = phone_clients(env)
        kept, kept_writer = await open_socket(env, env.phones[1], await new_terminal(env, env.phones[1], "%0"))
        await settle(lambda: len(phone_clients(env)) == 2)
        gate.armed = True
        assert env.access.forget("pairing-0") is True
        await until(gate.started.is_set)
        assert gate.release.is_set() is False
        assert await close_after_output(forgotten, 1) == closing(1008, b"phone access changed")
        await settle(lambda: process_gone(forgotten_pid), 1)
        assert env.ports.terminals.get(unattached, "pairing-0") is None
        # The other phone's terminal stays open, and its keys still reach its pane after the shared generation moved.
        word = "kept-" + secrets.token_hex(4)
        kept_writer.write(client_frame(http_wire.LIVE_BINARY, word.encode() + b"\r"))
        await kept_writer.drain()
        await settle(lambda: env.tmux.screen("%0") == [word, word])
        assert env.tmux.screen("%1") == []
        gate.release.set()


@pytest.mark.asyncio
async def test_a_key_read_after_its_phones_forget_never_reaches_the_pane(ports_with_tmux, monkeypatch):
    async with ports_with_tmux() as env:
        read = phone_ports.read_live_frame

        async def forgotten_once_read(stream, *args):
            """The phone's Forget lands after the gateway has read the key and before it goes on to the PTY."""
            opcode, payload = await read(stream, *args)
            if payload == b"after-forget\r":
                assert env.access.forget("pairing-0") is True
            return opcode, payload
        # Before the socket opens: its first read takes the function as it starts.
        monkeypatch.setattr(phone_ports, "read_live_frame", forgotten_once_read)
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        writer.write(client_frame(http_wire.LIVE_BINARY, b"after-forget\r"))
        await writer.drain()
        assert await close_after_output(reader, 2) == closing(1008, b"phone access changed")
        await settle(lambda: phone_clients(env) == {})
        assert env.tmux.screen("%1") == []


@pytest.mark.asyncio
async def test_a_suspension_closes_every_phones_terminal_and_ends_the_unattached_ones(ports_with_tmux):
    async with ports_with_tmux(paired=2) as env:
        await live(env, env.phones[0])
        await live(env, env.phones[1])
        first, _ = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        second, _ = await open_socket(env, env.phones[1], await new_terminal(env, env.phones[1], "%0"))
        unattached = await new_terminal(env, env.phones[0])
        await settle(lambda: len(phone_clients(env)) == 2)
        env.access.suspend("test suspension")
        assert await close_after_output(first, 1) == closing(1008, b"phone access changed")
        assert await close_after_output(second, 1) == closing(1008, b"phone access changed")
        await settle(lambda: phone_clients(env) == {}, 2)
        env.access.resume("test suspension")
        reader, _ = await ask_socket(env, env.phones[0], unattached)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(404, {"error": "no such terminal"})
        await settle(lambda: env.tmux.sessions() == ["main"])
        assert env.tmux.panes() == ["%0", "%1"]


@pytest.mark.asyncio
async def test_a_suspension_that_lands_before_a_new_terminals_hold_first_runs_still_ends_it(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        create = env.ports.terminals.create

        def create_with_a_suspension_next(*args):
            # Runs in the loop turn that makes the terminal's hold, so the hold is cancelled before its first step.
            asyncio.get_running_loop().call_soon(env.access.suspend, "test suspension")
            return create(*args)
        env.ports.terminals.create = create_with_a_suspension_next
        terminal_id = await new_terminal(env, env.phones[0])
        await asyncio.sleep(0.2)
        held = env.ports.terminals.get(terminal_id, "pairing-0")
        env.access.resume("test suspension")
        reader, _ = await ask_socket(env, env.phones[0], terminal_id)
        answer = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)
        assert (held, answer.split(b"\r\n")[0]) == (None, b"HTTP/1.1 404 Not Found")


@pytest.mark.asyncio
async def test_the_stop_ends_every_terminal_and_leaves_the_panes(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        unattached = await new_terminal(env, env.phones[0])
        [pid] = phone_clients(env)
        await asyncio.wait_for(env.ports.stop(), 3)
        assert process_gone(pid)
        assert env.ports.terminals.get(unattached, "pairing-0") is None
        await settle(lambda: env.tmux.sessions() == ["main"])
        assert env.tmux.panes() == ["%0", "%1"]


@pytest.mark.asyncio
async def test_an_unsolicited_pong_is_ignored_and_the_keys_after_it_reach_the_pane(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        word = "after-pong-" + secrets.token_hex(4)
        # RFC 6455 §5.5.3: a pong may come unasked, as a one-way heartbeat.
        writer.write(client_frame(http_wire.LIVE_PONG, b"beat") + client_frame(http_wire.LIVE_BINARY, word.encode() + b"\r"))
        await writer.drain()
        await settle(lambda: env.tmux.screen("%1") == [word, word])
        assert len(phone_clients(env)) == 1


@pytest.mark.asyncio
async def test_a_message_of_exactly_64_kib_reaches_the_pane_and_the_socket_stays_open(ports_with_tmux):
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        reader, writer = await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        keys = b"a\r" * 32768
        assert len(keys) == 64 * 1024
        writer.write(b"\x82\xff" + len(keys).to_bytes(8, "big") + b"\x00\x00\x00\x00" + keys)
        writer.write(client_frame(http_wire.LIVE_BINARY, b"end-marker\r"))
        await writer.drain()
        await output_until(reader, b"end-marker", 20)
        # The message after it reaches the pane: the gateway read the whole 64 KiB as one message.
        await settle(lambda: "end-marker" in env.tmux.screen("%1"), 5)
        assert len(phone_clients(env)) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("frame", [
    {"reload": True},
    {"groups": "AGENTS"},
    {"groups": [{"name": "AGENTS"}]},
    {"groups": [{"name": "AGENTS", "rows": [{"session_id": "s0", "tmux_pane": "%1"}]}]},
    *({"groups": [{"name": "AGENTS", "rows": [{"session_id": "s0", "tmux_pane": "%1", "tmux_socket": socket}]}]}
      for socket in ("scratch", 7, "/private/tmp/a\u0000b")),
    {"groups": [{"name": "AGENTS", "rows": [{"session_id": "s0", "tmux_pane": "%1", "tmux_socket": "/private/tmp/a"},
                                             {"session_id": "s1", "tmux_pane": "%1", "tmux_socket": "/private/tmp/b"}]}]},
], ids=["no-groups", "groups-not-a-list", "a-group-without-rows", "a-pane-without-its-socket", "a-relative-socket",
        "a-socket-not-a-string", "a-socket-with-a-nul", "one-pane-on-two-sockets"])
async def test_a_last_snapshot_of_another_shape_lists_no_pane(ports_with_tmux, frame):
    async with ports_with_tmux() as env:
        env.app.snapshot_fn = lambda: frame
        await live(env, env.phones[0], frame)
        assert await term(env, env.phones[0], b'{"pane": "%1"}') == json_answer(404, {"error": "no such pane"})
        assert env.logs[-1] == ("phone terminal: the last snapshot relayed to pairing-0 lists no panes: it is not "
                                "a list of groups of rows, each pane on one absolute socket")
        assert env.tmux.sessions() == ["main"]


@pytest.mark.asyncio
async def test_a_mac_with_no_tmux_answers_503_tmux_not_found(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(phone_terminal, "TMUX_PATHS", ("/nonexistent/tmux",))
    async with running_ports(tmp_path, capsys) as env:
        env.app.snapshot_fn = lambda: frame_with("/private/tmp/no-such-server", "%1")
        await live(env, env.phones[0], frame_with("/private/tmp/no-such-server", "%1"))
        assert await term(env, env.phones[0], b'{"pane": "%1"}') == json_answer(503, {"error": "tmux not found"})


@pytest.mark.asyncio
async def test_a_tmux_client_that_cannot_start_answers_503_and_frees_its_place(ports_with_tmux, monkeypatch, tmp_path):
    # Found when the ports open, unrunnable by the time the socket starts its client.
    tmux = tmp_path / "tmux"
    tmux.write_text(f'#!/bin/sh\nexec {TMUX} "$@"\n')
    tmux.chmod(0o755)
    monkeypatch.setattr(phone_terminal, "TMUX_PATHS", (str(tmux),))
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        terminal_id = await new_terminal(env, env.phones[0])
        tmux.chmod(0o000)
        reader, _ = await ask_socket(env, env.phones[0], terminal_id)
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(503, {"error": "the terminal could not start"})
        assert env.logs[-1] == "phone terminal not started: PermissionError(13, 'Permission denied')"
        assert env.ports.terminals.get(terminal_id, "pairing-0") is None
        assert env.tmux.sessions() == ["main"]


@pytest.mark.asyncio
async def test_open_terminal_sockets_leave_the_sixteen_request_slots_free(ports_with_tmux, monkeypatch):
    # One source on this Mac stands in for the several sixteen connections come from.
    monkeypatch.setattr(phone_ports, "PHONE_SOURCE_LIMIT", 16)
    async with ports_with_tmux() as env:
        await live(env, env.phones[0])
        for _ in range(4):
            await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
        await settle(lambda: len(phone_clients(env)) == 4)
        # The /live and four terminal sockets are admitted: none holds a slot.
        assert (env.ports.pending, len(env.ports.connections)) == (0, 5)
        for _ in range(16):
            await connect(env, plain=True)
        await until(lambda: env.ports.pending == 16)
        reader, _ = await connect(env, plain=True)
        assert await asyncio.wait_for(reader.read(), 1) == b""
        assert (env.ports.pending, len(env.ports.connections), len(phone_clients(env))) == (16, 21, 4)


@pytest.mark.asyncio
async def test_the_terminal_reaches_the_server_the_frame_names_never_the_gateways_default(ports_with_tmux):
    async with ports_with_tmux() as env:
        # The gateway's own default server, which a plain `tmux` would reach, holds panes of the same ids.
        default = Server([TMUX, "-f", "/dev/null"], dict(CLEAN_ENV, TMUX_TMPDIR=os.environ["TMUX_TMPDIR"]))
        default.run("new-session", "-d", "-s", "other", "cat")
        default.run("split-window", "-t", "other:0", "cat")
        default_pid = int(default.run("display-message", "-p", "#{pid}"))
        try:
            await live(env, env.phones[0])
            await open_socket(env, env.phones[0], await new_terminal(env, env.phones[0]))
            assert [client[2] for client in phone_clients(env).values()] == ["%1"]
            assert default.run("list-clients") == ""
        finally:
            default.run("kill-server", check=False)
        await settle(lambda: process_gone(default_pid))


@pytest.mark.asyncio
@pytest.mark.parametrize("socket_left", [False, True], ids=["no-socket-file", "a-stale-socket-file"])
async def test_a_pane_whose_server_has_gone_closes_its_terminal_and_starts_no_server(
        tmp_path, capsys, monkeypatch, process_with_non_utf8_argv, socket_left):
    """A server that starts runs the user's tmux config, its run-shell lines and plugins, from the gateway."""
    home = tmp_path / "home"
    home.mkdir()
    marker = home / "config-ran"
    (home / ".tmux.conf").write_text(f"run-shell 'touch {marker}'\n")
    monkeypatch.setenv("HOME", str(home))
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    monkeypatch.setenv("TMUX_TMPDIR", folder)
    gone = os.path.join(folder, "gone")
    if socket_left:  # what kill-server leaves behind
        server = Server([TMUX, "-S", gone, "-f", "/dev/null"])
        server.run("new-session", "-d", "-s", "main", "cat")
        server.run("kill-server")
        await settle(lambda: processes_naming(gone) == [])
        assert os.path.exists(gone)
    try:
        async with running_ports(tmp_path, capsys) as env:
            env.app.snapshot_fn = lambda: frame_with(gone, "%0")
            await live(env, env.phones[0], frame_with(gone, "%0"))
            terminal_id = await new_terminal(env, env.phones[0], "%0")
            reader, _ = await ask_socket(env, env.phones[0], terminal_id)
            assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
            output, close = await output_then_close(reader)
            said = (f"no server running on {gone}" if socket_left
                    else f"error connecting to {gone} (No such file or directory)")
            assert (output.strip(), close) == (said.encode(), closing(1000, b"exited"))
            assert env.ports.terminals.get(terminal_id, "pairing-0") is None
        await asyncio.sleep(0.5)
        assert (marker.exists(), processes_naming(folder)) == (False, [])
        assert os.listdir(folder) == (["gone"] if socket_left else [])
    finally:
        shutil.rmtree(folder)
