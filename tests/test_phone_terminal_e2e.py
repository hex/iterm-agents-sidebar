# ABOUTME: End to end: a phone pairs with the gateway as a real process, opens a terminal on a pane of a scratch tmux
# ABOUTME: server over mutual TLS, reads the prompt, types and sees the echo, resizes, and is closed by its Forget.
import asyncio
import json
import os
import secrets
import shutil
import struct
import tempfile
import time

import pytest

import gateway_process
import http_wire
from test_gateway_e2e import (JSON, LIVE, answered, forget, off, page_request, paired_phone, phone_asks, row_until,
                              stack, turned_on)
from test_integration import client_frame, server_message
from test_phone_terminal import CLEAN_ENV, TMUX, Server, control_client, process_gone, settle

#: Without a trailing blank, which tmux redraws as an erase rather than a space when the client attaches after the
#: shell has drawn its prompt.
PROMPT = b"term-e2e>"


@pytest.fixture
def scratch_tmux(monkeypatch, process_with_non_utf8_argv):
    """A tmux server at a socket only the daemon's rows name. The gateway is started with a TMUX_TMPDIR of the test's
    own, where its default server does not run, so a terminal that missed the rows' socket reaches no pane, and never
    this Mac's own. Its one pane runs a shell with a prompt of its own."""
    folder = tempfile.mkdtemp(prefix="pt-", dir="/private/tmp")  # a socket path has ~104 bytes at most
    tmux = Server([TMUX, "-S", os.path.join(folder, "scratch"), "-f", "/dev/null"])
    tmux.socket = os.path.join(folder, "scratch")
    tmux.run("new-session", "-d", "-s", "main", "-x", "120", "-y", "40", f"env PS1='{PROMPT.decode()}' /bin/sh -i")
    tmux.start_no_login_shells()
    server_pid = int(tmux.run("display-message", "-p", "#{pid}"))
    started = gateway_process.Gateway
    monkeypatch.setattr(gateway_process, "Gateway", lambda home, argv, env=None, stdout=None: started(
        home, argv, {**(env or {}), "TMUX_TMPDIR": folder}, stdout))
    yield tmux
    tmux.run("kill-server", check=False)
    deadline = time.monotonic() + 3
    while not process_gone(server_pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert process_gone(server_pid)
    shutil.rmtree(folder)


async def output_until(reader, needle, seconds=10):
    """The terminal's binary messages up to the one that completes `needle`."""
    seen = bytearray()
    deadline = time.monotonic() + seconds
    while needle not in seen:
        first, payload = await asyncio.wait_for(server_message(reader), max(deadline - time.monotonic(), 0.01))
        assert first == 0x80 | http_wire.LIVE_BINARY, (first, payload)
        seen.extend(payload)
    return bytes(seen)


@pytest.mark.asyncio
async def test_a_paired_phone_opens_a_pane_reads_its_prompt_types_resizes_and_is_closed_by_its_forget(
        monkeypatch, tmp_path, scratch_tmux):
    async with stack(monkeypatch, tmp_path) as env:
        env.bridge.latest = {"groups": [{"name": "AGENTS", "rows": [
            {"session_id": "abc", "state": "idle", "tmux_pane": "%0", "tmux_socket": scratch_tmux.socket}]}]}
        identity = await paired_phone(env)
        live, _ = await phone_asks(env, identity, "GET", "/live", headers=LIVE)
        assert (await asyncio.wait_for(live.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
        assert (await server_message(live))[1].startswith(b"event: addresses\n")
        first, frame = await server_message(live)
        assert json.loads(frame.removeprefix(b"data: "))["groups"][0]["rows"] == [
            {"session_id": "abc", "state": "idle", "tmux_pane": "%0", "tmux_socket": scratch_tmux.socket}]

        reader, _ = await phone_asks(env, identity, "POST", "/term", b'{"pane": "%0"}', JSON)
        status, body = await answered(reader)
        assert status == 200
        terminal_id = json.loads(body)["id"]
        reader, writer = await phone_asks(env, identity, "GET", f"/term/{terminal_id}/ws", headers=LIVE)
        assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).startswith(
            b"HTTP/1.1 101 Switching Protocols\r\n")
        # The gateway's client is one of the scratch server's, on the pane the phone asked for, before any key.
        await settle(lambda: [client[2:] for client in scratch_tmux.clients().values()] == [("%0", 80, 24)], 5)
        [pid] = scratch_tmux.clients()
        await output_until(reader, PROMPT)

        word = "hi-" + secrets.token_hex(4)
        writer.write(client_frame(http_wire.LIVE_BINARY, f"echo {word}\r".encode()))
        await writer.drain()
        await output_until(reader, word.encode())
        await settle(lambda: scratch_tmux.screen("%0")[-3:] == [
            f"{PROMPT.decode()}echo {word}", word, PROMPT.decode().rstrip()], 5)

        writer.write(client_frame(http_wire.LIVE_TEXT, b'{"resize": [70, 20]}'))
        await writer.drain()
        await settle(lambda: [client[3:] for client in scratch_tmux.clients().values()] == [(70, 20)], 5)

        await forget(env)
        while True:
            first, payload = await asyncio.wait_for(server_message(reader), 1)
            if first != 0x80 | http_wire.LIVE_BINARY:
                break
        assert (first, payload) == (0x80 | http_wire.LIVE_CLOSE, struct.pack("!H", 1008) + b"phone access changed")
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await settle(lambda: process_gone(pid), 3)
        await settle(lambda: scratch_tmux.sessions() == ["main"])
        assert scratch_tmux.panes() == ["%0"]


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["off", "reset"])
async def test_off_and_a_reset_close_the_terminal_and_end_its_client_and_the_unattached_one(
        monkeypatch, tmp_path, scratch_tmux, how):
    async with stack(monkeypatch, tmp_path) as env:
        env.bridge.latest = {"groups": [{"name": "AGENTS", "rows": [
            {"session_id": "abc", "state": "idle", "tmux_pane": "%0", "tmux_socket": scratch_tmux.socket}]}]}
        identity = await paired_phone(env)
        live, _ = await phone_asks(env, identity, "GET", "/live", headers=LIVE)
        assert (await asyncio.wait_for(live.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
        await server_message(live)
        await server_message(live)
        terminals = []
        for _ in range(2):
            reader, _ = await phone_asks(env, identity, "POST", "/term", b'{"pane": "%0"}', JSON)
            status, body = await answered(reader)
            assert status == 200
            terminals.append(json.loads(body)["id"])
        reader, writer = await phone_asks(env, identity, "GET", f"/term/{terminals[0]}/ws", headers=LIVE)
        assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
        await settle(lambda: len(scratch_tmux.clients()) == 1, 5)
        [pid] = scratch_tmux.clients()
        await output_until(reader, PROMPT)

        if how == "off":
            await off(env)
        else:
            assert (await page_request(env, "POST", "/phone/reset")).startswith(b"HTTP/1.1 200 OK\r\n")
        # The ports close under the terminal, as under /live: the connection ends with no close message.
        for stream in (reader, live):
            with pytest.raises(asyncio.IncompleteReadError) as ended:
                while True:
                    first, _ = await asyncio.wait_for(server_message(stream), 3)
                    assert first == 0x80 | http_wire.LIVE_BINARY or stream is live
            assert ended.value.partial == b""
        await settle(lambda: process_gone(pid), 3)
        await settle(lambda: scratch_tmux.sessions() == ["main"])
        assert scratch_tmux.panes() == ["%0"]
        if how == "off":
            # On again, the phone has seen no frame since the ports opened, so it lists no pane, and neither
            # terminal is left.
            await turned_on(env)
            await row_until(env, lambda shown: shown["status"] == "ready")
            reader, _ = await phone_asks(env, identity, "POST", "/term", b'{"pane": "%0"}', JSON)
            assert await answered(reader) == (404, b'{"error":"no such pane"}')
            reader, _ = await phone_asks(env, identity, "GET", f"/term/{terminals[1]}/ws", headers=LIVE)
            assert await answered(reader) == (404, b'{"error":"no such terminal"}')


async def opened_terminal(env, identity):
    """A terminal on %0 over a fresh /live, read up to its prompt."""
    live, _ = await phone_asks(env, identity, "GET", "/live", headers=LIVE)
    assert (await asyncio.wait_for(live.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
    await server_message(live)
    await server_message(live)
    reader, _ = await phone_asks(env, identity, "POST", "/term", b'{"pane": "%0"}', JSON)
    status, body = await answered(reader)
    assert status == 200
    reader, _ = await phone_asks(env, identity, "GET", f"/term/{json.loads(body)['id']}/ws", headers=LIVE)
    assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 ")
    await output_until(reader, PROMPT)


@pytest.mark.asyncio
async def test_phone_access_off_and_on_again_takes_up_the_session_kept_for_a_control_client(
        monkeypatch, tmp_path, scratch_tmux):
    async with stack(monkeypatch, tmp_path) as env, control_client(scratch_tmux) as closes:
        env.bridge.latest = {"groups": [{"name": "AGENTS", "rows": [
            {"session_id": "abc", "state": "idle", "tmux_pane": "%0", "tmux_socket": scratch_tmux.socket}]}]}
        identity = await paired_phone(env)
        kept = []
        for _ in range(2):
            await opened_terminal(env, identity)
            await off(env)
            await settle(lambda: len(scratch_tmux.clients()) == 1, 5)
            kept.append(scratch_tmux.sessions())
            await turned_on(env)
            await row_until(env, lambda shown: shown["status"] == "ready")
        assert len(kept[0]) == 2 and kept[1] == kept[0]
        assert await closes() == []
