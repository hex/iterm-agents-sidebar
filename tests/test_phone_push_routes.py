# ABOUTME: Exercises notification registration and answer-only admission over real panel TLS.
# ABOUTME: Checks the lease at the daemon and the records across Off, On, restart and Forget.
import asyncio
import base64
import json
import time
from types import SimpleNamespace

import pytest

import phone_link
import phone_records
import sidebar
from gateway_peer import daemon_at, until
from gateway_process import free_port, launched_gateway, link_folder, spare_home
from test_phone import PANEL_ROUTES, PENDING
from test_phone_listener import JSON, connect, exchange, json_answer, make_phone
from test_phone_push_sender import stand_in
from test_phone_switch import mac_status
from test_phone_tailnet import status_script


class Answers:
    def __init__(self):
        self.requests = []

    async def serve_lease(self, request, reader, writer, asker):
        self.requests.append((request.method, request.target, json.loads(request.body)))
        body = b'{"error":"gone","code":"unknown_notice"}'
        writer.write(b"HTTP/1.1 409 Conflict\r\nContent-Type: application/json\r\nContent-Length: "
                     + str(len(body)).encode() + b"\r\n\r\n" + body)
        await writer.drain()
        writer.close()


async def wait_for_row(proxy, status):
    async def read():
        while True:
            reply = await asyncio.to_thread(proxy.forward, "GET", "/phone", b"")
            row = json.loads(reply.body)
            if row["status"] == status:
                return row
            await asyncio.sleep(0.05)
    return await asyncio.wait_for(read(), 15)


async def check_routes(env, answers):
    first, other, answer = env.phones
    registration = dict(on=True, device_token="ab" * 32, environment="sandbox", topic="test.example.sidebar",
                        certificate=answer.certificate.pem, seal_to=base64.b64encode(b"\x04" + bytes(64)).decode())
    for _ in range(2):
        assert await exchange(env, path="/notices", body=json.dumps(registration).encode(),
                              identity=first, headers=JSON) == json_answer(200, {"on": True})
    for identity, certificate in [(other, answer), (first, other)]:
        refusal = await exchange(env, path="/notices", body=json.dumps(dict(
            registration, certificate=certificate.certificate.pem)).encode(), identity=identity, headers=JSON)
        assert refusal == json_answer(409, {"error": "certificate already used", "code": "certificate_used"})

    denied = json_answer(403, {"error": "wrong certificate role"})
    for method, path in [*PANEL_ROUTES, ("POST", "/notices"), ("POST", "/term"),
                         ("GET", "/term/" + PENDING + "/ws"), ("POST", "/photo"), ("GET", "/shot"),
                         ("POST", "/pair"), ("GET", "/pair/" + PENDING), ("POST", "/uninstall")]:
        assert await exchange(env, method, path, b"", answer, headers=JSON) == denied, (method, path)
    body = {"notice": "cd" * 16, "pick": 2}
    encoded = json.dumps(body).encode()
    assert await exchange(env, path="/notice-answer", body=encoded, identity=first, headers=JSON) == denied
    for target, payload in [("/notice-answer?pairing=B", body), ("/notice-answer", dict(body, pairing="B")),
                            ("/notice-answer", dict(body, pick=True))]:
        assert await exchange(env, path=target, body=json.dumps(payload).encode(),
                              identity=answer, headers=JSON) == json_answer(400, {"error": "malformed body"})
    assert await exchange(env, path="/notice-answer", body=encoded, identity=answer, headers=JSON) == json_answer(
        409, {"error": "gone", "code": "unknown_notice"})
    assert answers.requests == [("POST", "/notice-answer?pairing=A", body)]


@pytest.mark.asyncio
async def test_answer_authority_tracks_the_live_pairing_across_switches_and_restart():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        settings = home / ".claude/agents-sidebar-settings.json"
        settings.parent.mkdir()
        settings.write_text('{"phone_access":true}')
        bin_folder = home / "bin"
        bin_folder.mkdir()
        status_script(bin_folder).output.write_text(json.dumps(mac_status()))
        config = home / ".config/agents-sidebar"
        keys = config / "push"
        keys.mkdir(parents=True)
        (keys / "AuthKey_TEST000001.p8").touch(mode=0o600)
        (keys / "keys.json").write_text(json.dumps({"sandbox": {
            "file": "AuthKey_TEST000001.p8", "key_id": "TEST000001", "team_id": "TEAM000001"}}))
        stand_in(folder.parent)
        env = SimpleNamespace(root=home, phones=[], writers=[], ports=SimpleNamespace(panel_port=free_port()),
                              identity=SimpleNamespace(cert_path=config / "phone-identity/cert.pem"))
        first, other, answer = [make_phone(env) for _ in range(3)]
        now = int(time.time())
        assert phone_records.write_records(config / "phones.json", [
            phone_records.Record("A", first.certificate, "one", now, now),
            phone_records.Record("B", other.certificate, "two", now, now)]) == phone_records.Landed()
        async with daemon_at(folder) as daemon:
            answers = Answers()
            daemon.listener.server = answers
            proxy = sidebar.GatewayProxy(daemon.presence, daemon.listener, daemon.logs.append, folder=folder)
            for run in range(2):
                gateway = launched_gateway(home, bin_folder, env.ports.panel_port, free_port())
                daemon.launchd.pid = gateway.process.pid
                try:
                    await until(lambda: daemon.presence.current() is not None)
                    await wait_for_row(proxy, "ready")
                    if run == 0:
                        await check_routes(env, answers)
                        for on, state in [(False, "off"), (True, "ready")]:
                            settings.write_text(json.dumps({"phone_access": on}))
                            assert (await asyncio.to_thread(proxy.switch)).status == 200
                            await wait_for_row(proxy, state)
                    row = await wait_for_row(proxy, "ready")
                    assert row["push"] == {"phones": 1, "keys": ["sandbox"], "sender": True, "error": None}
                    assert await exchange(env, "GET", "/settings", b"", answer) == json_answer(
                        403, {"error": "wrong certificate role"})
                    if run == 1:
                        reply = await asyncio.to_thread(proxy.forward, "POST", "/phone/forget", b'{"pairing":"A"}')
                        assert reply.status == 200
                        assert (await wait_for_row(proxy, "ready"))["push"]["phones"] == 0
                        for identity in (first, answer):
                            reader, _ = await connect(env, identity)
                            assert await asyncio.wait_for(reader.read(), 2) == b""
                    gateway.signal()
                    assert gateway.ended() == 0
                    await until(lambda: daemon.presence.current() is None)
                finally:
                    gateway.kill()
                    for writer in env.writers:
                        writer.close()
