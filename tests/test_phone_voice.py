# ABOUTME: Exercises the three certificate roles on the panel port over real TLS.
# ABOUTME: Checks voice enrollment, suspension, restart and removal with the pairing.
import asyncio
import base64
import json
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

import phone_link
import phone_records
import sidebar
from gateway_peer import daemon_at, until
from gateway_process import free_port, launched_gateway, link_folder, spare_home
from test_phone import PANEL_ROUTES, PENDING
from test_phone_listener import JSON, connect, exchange, json_answer, make_phone, open_pairing, pair_body, running_ports
from test_phone_push_routes import wait_for_row
from test_phone_push_sender import stand_in
from test_phone_switch import mac_status
from test_phone_tailnet import status_script


async def register(env, identity, certificate, path="/voice"):
    body = dict(on=True, certificate=certificate.certificate.pem)
    if path == "/notices":
        body.update(device_token="ab" * 32, environment="sandbox", topic="test.example.sidebar",
                    seal_to=base64.b64encode(b"\x04" + bytes(64)).decode())
    return await exchange(env, path=path, body=json.dumps(body).encode(), identity=identity, headers=JSON)


def enable_push(env):
    keys = env.root / "push"
    keys.mkdir()
    (keys / "AuthKey_TEST000001.p8").touch(mode=0o600)
    (keys / "keys.json").write_text(json.dumps({"sandbox": {
        "file": "AuthKey_TEST000001.p8", "key_id": "TEST000001", "team_id": "TEAM000001"}}))
    env.access.sender.executable = stand_in(env.root)


@pytest.mark.asyncio
async def test_every_route_admits_only_its_role(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        enable_push(env)
        first, answer, voice = env.phones[0], make_phone(env), make_phone(env)
        assert await register(env, first, answer, "/notices") == json_answer(200, {"on": True})
        assert await register(env, first, voice) == json_answer(200, {"on": True})
        # A bad length stops other first-certificate routes before any effect, even on /live.
        env.app.keyboard_log_fn = env.logs.append
        bodies = {
            ("GET", "/waiting"): b"",
            ("POST", "/waiting"): b'{"question":"1234567890abcdef1234567890abcdef","answer":"deny"}',
            ("POST", "/notice-answer"): b'{"notice":"1234567890abcdef1234567890abcdef","pick":1}',
        }
        routes = [*PANEL_ROUTES, ("POST", "/notices"), ("POST", "/voice"), ("POST", "/term"),
                  ("GET", "/term/" + PENDING + "/ws"), ("POST", "/photo"), ("GET", "/shot")]
        table = {route: (400, 403, 403) for route in routes}
        table["POST", "/notice-answer"] = (403, 409, 403)
        table["GET", "/waiting"] = (403, 403, 200)
        table["POST", "/waiting"] = (403, 403, 409)
        table["POST", "/uninstall"] = (403, 403, 403)
        for (method, path), statuses in table.items():
            headers = [("Content-Type", "image/jpeg")] if path == "/photo" else JSON
            for peer, status in zip((first, answer, voice), statuses):
                body = bodies.get((method, path))
                reply = await exchange(env, method, path, body or b"", peer, headers=headers,
                                       declared="bad" if body is None else None)
                assert int(reply.split()[1]) == status, (method, path, statuses)


@pytest.mark.asyncio
async def test_certificates_cannot_cross_roles_or_pairings(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        enable_push(env)
        first, other = env.phones
        answer, voice = make_phone(env), make_phone(env)
        assert await register(env, first, answer, "/notices") == json_answer(200, {"on": True})
        assert await register(env, first, voice) == json_answer(200, {"on": True})
        used = json_answer(409, {"error": "certificate already used", "code": "certificate_used"})
        for certificate in (first, answer, voice):
            assert await register(env, other, certificate) == used
        assert await register(env, first, voice, "/notices") == used
        code = await open_pairing(env)
        assert await exchange(env, path="/pair", body=pair_body(code, voice), pairing=True, headers=JSON) == used


@pytest.mark.asyncio
async def test_suspension_refuses_voice_until_resume(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        voice = make_phone(env)
        assert await register(env, env.phones[0], voice) == json_answer(200, {"on": True})
        env.access.suspend("test suspension")
        assert await exchange(env, "GET", "/waiting", b"", voice) == json_answer(
            503, {"error": "phone access is suspended"})
        env.access.resume("test suspension")
        assert await exchange(env, "GET", "/waiting", b"", voice) == json_answer(200, {"waiting": []}, compact=False)


@asynccontextmanager
async def paired_home():
    with spare_home() as home:
        folder = phone_link.checked_link_dir(link_folder(home))
        settings = home / ".claude/agents-sidebar-settings.json"
        settings.parent.mkdir()
        settings.write_text('{"phone_access":true}')
        bin_folder = home / "bin"
        bin_folder.mkdir()
        status_script(bin_folder).output.write_text(json.dumps(mac_status()))
        config = home / ".config/agents-sidebar"
        config.mkdir(parents=True)
        env = SimpleNamespace(root=home, phones=[], writers=[], ports=SimpleNamespace(panel_port=free_port()),
                              identity=SimpleNamespace(cert_path=config / "phone-identity/cert.pem"))
        first, other = make_phone(env), make_phone(env)
        now = int(time.time())
        assert phone_records.write_records(config / "phones.json", [
            phone_records.Record("A", first.certificate, "one", now, now),
            phone_records.Record("B", other.certificate, "two", now, now)]) == phone_records.Landed()
        async with daemon_at(folder) as daemon:
            env.daemon = daemon
            env.proxy = sidebar.GatewayProxy(daemon.presence, daemon.listener, daemon.logs.append, folder=folder)
            yield env


@asynccontextmanager
async def running(env):
    gateway = launched_gateway(env.root, env.root / "bin", env.ports.panel_port, free_port())
    env.daemon.launchd.pid = gateway.process.pid
    try:
        await until(lambda: env.daemon.presence.current() is not None)
        await wait_for_row(env.proxy, "ready")
        yield
        gateway.signal()
        assert gateway.ended() == 0
        await until(lambda: env.daemon.presence.current() is None)
    finally:
        gateway.kill()
        for writer in env.writers:
            writer.close()


@pytest.mark.asyncio
async def test_voice_survives_gateway_restart():
    async with paired_home() as env:
        voice = make_phone(env)
        async with running(env):
            assert await register(env, env.phones[0], voice) == json_answer(200, {"on": True})
            saved = env.root / ".config/agents-sidebar/phone-voice.json"
            assert saved.stat().st_mode & 0o777 == 0o600
        async with running(env):
            assert await exchange(env, "GET", "/waiting", b"", voice) == json_answer(200, {"waiting": []}, compact=False)
            assert await register(env, env.phones[0], voice) == json_answer(200, {"on": True})
            assert await exchange(env, path="/voice", body=b'{"on":false}', headers=JSON) == json_answer(
                200, {"on": False})


@pytest.mark.asyncio
async def test_forget_and_reset_end_voice():
    async with paired_home() as env, running(env):
        first, other = env.phones
        for phone, action, body in [(first, "/phone/forget", b'{"pairing":"A"}'), (other, "/phone/reset", b"{}")]:
            voice = make_phone(env)
            assert await register(env, phone, voice) == json_answer(200, {"on": True})
            assert await exchange(env, "GET", "/waiting", b"", voice) == json_answer(200, {"waiting": []}, compact=False)
            reply = await asyncio.to_thread(env.proxy.forward, "POST", action, body)
            assert reply.status == 200
            await wait_for_row(env.proxy, "ready")
            reader, _ = await connect(env, voice)
            assert await asyncio.wait_for(reader.read(), 2) == b""


@pytest.mark.asyncio
async def test_failed_voice_removal_keeps_the_certificate_reserved_until_retry(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        enable_push(env)
        first, voice = env.phones[0], make_phone(env)
        assert await register(env, first, voice) == json_answer(200, {"on": True})
        await env.access.settle()
        mode = tmp_path.stat().st_mode & 0o777
        tmp_path.chmod(0o500)
        try:
            assert await exchange(env, path="/voice", body=b'{"on":false}', headers=JSON) == json_answer(
                503, {"error": "Cannot save phone-voice.json"})
            used = json_answer(409, {"error": "certificate already used", "code": "certificate_used"})
            assert await register(env, first, voice, "/notices") == used
            code = await open_pairing(env)
            assert await exchange(env, path="/pair", body=pair_body(code, voice), pairing=True, headers=JSON) == used
        finally:
            tmp_path.chmod(mode)
        assert await exchange(env, path="/voice", body=b'{"on":false}', headers=JSON) == json_answer(200, {"on": False})


@pytest.mark.asyncio
async def test_voice_off_removes_the_certificate_from_tls_and_disk(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        voice = make_phone(env)
        assert await register(env, env.phones[0], voice) == json_answer(200, {"on": True})
        assert await exchange(env, "GET", "/waiting", b"", voice) == json_answer(200, {"waiting": []}, compact=False)
        assert await exchange(env, path="/voice", body=b'{"on":false}', headers=JSON) == json_answer(200, {"on": False})
        reader, _ = await connect(env, voice)
        assert await asyncio.wait_for(reader.read(), 2) == b""
        assert json.loads((tmp_path / "phone-voice.json").read_bytes()) == {"version": 1, "records": {}}


@pytest.mark.asyncio
async def test_a_first_certificate_in_the_voice_file_blocks_all_voice_admission():
    async with paired_home() as env:
        voice = make_phone(env)
        path = env.root / ".config/agents-sidebar/phone-voice.json"
        path.write_text(json.dumps({"version": 1, "records": {
            "A": voice.certificate.pem, "B": env.phones[0].certificate.pem}}))
        path.chmod(0o600)
        async with running(env):
            reader, _ = await connect(env, voice)
            assert await asyncio.wait_for(reader.read(), 2) == b""
            assert await exchange(env, "GET", "/waiting", b"", env.phones[0]) == json_answer(
                403, {"error": "wrong certificate role"})
            assert await register(env, env.phones[0], voice, "/notices") == json_answer(
                409, {"error": "certificate already used", "code": "certificate_used"})


@pytest.mark.asyncio
async def test_replacing_a_voice_certificate_ends_its_open_lease(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        first, voice, replacement = env.phones[0], make_phone(env), make_phone(env)
        assert await register(env, first, voice) == json_answer(200, {"on": True})
        gate = {"tool": "Bash", "summary": "git status", "id": "a" * 32}
        row = {"session_id": "shell", "state": "blocked", "question": gate}
        env.app.snapshot_fn = lambda: {"groups": [{"name": "AGENTS", "rows": [row]}]}
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def hold():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

        env.app.action_fn = lambda sid, verb, click, asker: asker.dispatch(hold())
        reply = await exchange(env, "GET", "/waiting", b"", voice)
        [item] = json.loads(reply.split(b"\r\n\r\n", 1)[1])["waiting"]
        body = json.dumps({"question": item["question"], "answer": "deny"}).encode()
        pending = asyncio.create_task(exchange(env, "POST", "/waiting", body, voice, headers=JSON))
        await asyncio.wait_for(started.wait(), 2)
        assert await register(env, first, replacement) == json_answer(200, {"on": True})
        await asyncio.wait_for(stopped.wait(), 2)
        assert await pending == json_answer(503, {"error": "phone access changed"}, compact=False)
