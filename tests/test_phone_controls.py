# ABOUTME: Checks the Mac panel's pairing controls and their refusal of phone callers.
# ABOUTME: Exercises local HTTP responses and direct routing with real phone records.
import asyncio
import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

import phone
import phone_pairing
import phone_records
import sidebar
from test_phone import pairing_certificate, request_head
from test_phone_pairing import access_at

PANEL_TOKEN = "panel-token-not-a-secret"


@asynccontextmanager
async def running_panel(tmp_path):
    page = tmp_path / "page.html"
    page.write_bytes(b"<h1>agents</h1>")
    env = SimpleNamespace(calls=[], writers=[])
    lock = phone_records.take_lock(tmp_path / "phones.lock")
    assert isinstance(lock, phone_records.HeldLock)
    cert_folder = tmp_path / "certificate"
    cert_folder.mkdir()
    certificate = phone.check_certificate(pairing_certificate(cert_folder, ["basicConstraints=CA:FALSE"]).read_text())
    assert isinstance(certificate, phone.PhoneCertificate)
    now = int(time.time())
    record = phone_records.Record("test-pairing", certificate, "fixture phone", now, now)
    path = tmp_path / "phones.json"
    assert phone_records.write_records(path, [record]) == phone_records.Landed()
    opened = phone_records.open_records(lock, path, now)
    env.access = phone_pairing.PhoneAccess(opened, env.calls.append)
    env.initial_state = {"window": None, "requests": [], "phones": [{"pairing": "test-pairing",
        "label": "fixture phone", "created": now, "last_seen": now, "forgetting": False}], "suspended": []}
    app = sidebar.Sidebar(token=PANEL_TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                          action_fn=lambda *args: env.calls.append(args),
                          settings_path=tmp_path / "settings.json")
    env.server = sidebar.Server(app)
    try:
        env.local_port = await env.server.start()
        yield env
    finally:
        if hasattr(env.server, "listener"):
            env.server.listener.close()
            await env.server.listener.wait_closed()
        if hasattr(env.server, "heartbeat_task"):
            env.server.heartbeat_task.cancel()
            await asyncio.wait_for(asyncio.gather(env.server.heartbeat_task, return_exceptions=True), 1)
        for writer in env.writers:
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionResetError:
                pass
        await asyncio.wait_for(env.access.close(), 1)
        lock.release()


async def local_exchange(env, method, path, payload=None):
    reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", env.local_port), 2)
    env.writers.append(writer)
    body = b"" if payload is None else json.dumps(payload).encode()
    writer.write(request_head([("Host", f"127.0.0.1:{env.local_port}"), ("Content-Length", str(len(body)))],
                              method, path + "?token=" + PANEL_TOKEN) + body)
    await writer.drain()
    return await asyncio.wait_for(reader.read(), 2)


def local_answer(status, payload):
    body = json.dumps(payload).encode()
    return (f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n".encode()
            + b"Cache-Control: no-store\r\nConnection: close\r\n\r\n" + body)


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [("GET", "/phone"), ("POST", "/phone/pair"),
    ("POST", "/phone/allow"), ("POST", "/phone/deny"), ("POST", "/phone/forget")])
async def test_local_controls_without_phone_access(tmp_path, method, path):
    async with running_panel(tmp_path) as env:
        env.server.sidebar.phone_access = None
        assert await local_exchange(env, method, path) == local_answer(503, {"error": "phone access is not ready"})
        assert env.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path"), [("GET", "/phone"), ("POST", "/phone/pair"),
    ("POST", "/phone/allow"), ("POST", "/phone/deny"), ("POST", "/phone/forget"), ("POST", "/phone/other")])
async def test_phone_callers_cannot_manage_pairing_on_the_mac(tmp_path, monkeypatch, method, path):
    async with access_at(tmp_path, monkeypatch) as env:
        app = sidebar.Sidebar(token=PANEL_TOKEN, page_path=tmp_path / "page.html", snapshot_fn=lambda: {"groups": []},
                              action_fn=lambda *args: None, settings_path=tmp_path / "settings.json")
        app.page_path.write_bytes(b"<h1>agents</h1>")
        asker = phone_pairing.FromPhone(env.access, None, env.access.generation)
        assert app.route(method, path, b"{}", asker) == (
            403, "application/json", b'{"error": "pairing is managed on the Mac"}')
