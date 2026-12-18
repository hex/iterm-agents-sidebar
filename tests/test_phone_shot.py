# ABOUTME: Camera shots cross the real TLS panel port and daemon lease, and live apart from Send photo.
# ABOUTME: Only a reply that keeps the shot names it, including a reply unsure whether the path landed.
import asyncio
import os
import re
import stat
import time

import pytest

import phone_photo
import phone_ports
from test_phone_listener import daemon_gone, json_answer
from test_phone_photo import CLAUDE, PHOTO, kept, photo_ports, send, shown

pytestmark = pytest.mark.asyncio
SHOT = f"session={CLAUDE}&kind=shot"


def shots():
    return phone_photo.HOME / "Library/Application Support/agents-sidebar/phone-shots"


def only_shot():
    path, = shots().iterdir()
    assert re.fullmatch(r"[a-z]{20}\.jpg", path.name)
    assert path.read_bytes() == PHOTO
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    return path


@pytest.mark.parametrize("query", [SHOT, f"kind=shot&session={CLAUDE}"])
async def test_a_shot_and_a_photo_have_separate_paths_limits_and_replies(photo_ports, monkeypatch, query):
    monkeypatch.setattr(phone_photo, "FOLDER_FILES", 1)
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env) == json_answer(200, {"ok": True})
        (name, body), = kept().items()
        assert body == PHOTO
        reply = await send(env, query=query)
        path = only_shot()
        assert stat.S_IMODE(shots().stat().st_mode) == 0o700
        assert reply == json_answer(200, {"ok": True, "photo": path.name})
        assert await send(env, query=query) == json_answer(507, {"error": "the Mac's photo folder is full"})
        assert kept() == {name: PHOTO}
        assert env.typed == [(CLAUDE, f'@"{shots().parent}/phone-photos/{name}" '), (CLAUDE, f'@"{path}" ')]


@pytest.mark.parametrize("query", [
    f"session={CLAUDE}&kind=photo", f"session={CLAUDE}&kind=", f"session={CLAUDE}&shot=shot",
    SHOT + "&kind=shot", SHOT + "&session=other", "kind=shot",
])
async def test_only_kind_shot_can_accompany_the_session(photo_ports, query):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env, query=query) == json_answer(400, {"error": "malformed session"})
        assert not shots().exists() and kept() == {} and env.typed == []


async def test_a_refused_shot_deletes_only_the_shot_and_names_nothing(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        assert await send(env) == json_answer(200, {"ok": True})
        (name, body), = kept().items()
        assert await send(env, query="session=w0t0p6:asking&kind=shot") == json_answer(
            409, {"error": "it is waiting on you"})
        assert list(shots().iterdir()) == []
        assert kept() == {name: body}
        assert env.typed == [(CLAUDE, f'@"{shots().parent}/phone-photos/{name}" ')]


@pytest.mark.parametrize("outcome, status, error", [
    ("timeout", 504, "the panel did not answer"),
    ("lease ended", 503, "the panel stopped answering"),
    ("daemon 504", 504, "the panel did not answer"),
    ("unexpected", 503, "the panel stopped answering"),
    ("unexpected status", 503, "the panel stopped answering"),
])
async def test_an_uncertain_stroke_keeps_and_names_the_shot(photo_ports, monkeypatch, outcome, status, error):
    """The replacement daemon reads the request on its real lease, then delays, closes or writes its reply."""
    async def daemon(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            length = int(re.search(rb"Content-Length: (\d+)", head)[1])
            await reader.readexactly(length)
            if outcome == "timeout":
                await reader.read()
            elif outcome == "daemon 504":
                writer.write(json_answer(504, {"error": "iTerm2 did not answer the stroke"}))
                await writer.drain()
            elif outcome == "unexpected":
                writer.write(json_answer(200, {"ok": True}))
                await writer.drain()
            elif outcome == "unexpected status":
                writer.write(json_answer(502, {"error": "unexpected"}))
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        daemon_gone(env)
        if outcome == "timeout":
            monkeypatch.setattr(phone_ports, "PHOTO_TYPE_SECONDS", 0.2)
        async with await asyncio.start_unix_server(daemon, str(env.folder / "daemon.sock")):
            reply = await send(env, query=SHOT)
        assert reply == json_answer(status, {"error": error, "photo": only_shot().name})
        assert kept() == {} and env.typed == []


async def test_the_hourly_sweep_removes_expired_files_from_both_folders():
    with phone_photo.PhotoFolder():
        pass
    shots().mkdir(mode=0o700)
    expired = time.time() - 8 * 86400
    for folder in (phone_photo.photo_folder(), shots()):
        old = folder / ("a" * 20 + ".jpg")
        old.write_bytes(PHOTO)
        os.utime(old, (expired, expired))
        (folder / ("b" * 20 + ".jpg")).write_bytes(PHOTO)
    stop = asyncio.Event()
    stop.set()
    logs = []
    await asyncio.wait_for(phone_ports.photo_sweeps(logs.append, stop), 2)
    assert logs == []
    for folder in (phone_photo.photo_folder(), shots()):
        assert os.listdir(folder) == ["bbbbbbbbbbbbbbbbbbbb.jpg"]


@pytest.mark.parametrize("limit, value", [("FOLDER_LIMIT", len(PHOTO)), ("FOLDER_FILES", 1)])
async def test_each_folder_gets_its_own_allowance(monkeypatch, limit, value):
    monkeypatch.setattr(phone_photo, limit, value)
    photo = await phone_ports.on_folder_worker(phone_ports.keep_photo, PHOTO)
    assert photo.name is not None
    shot = await phone_ports.on_folder_worker(phone_ports.keep_photo, PHOTO, phone_photo.SHOT_PARTS)
    assert only_shot().name == shot.name
    for parts in (phone_photo.FOLDER_PARTS, phone_photo.SHOT_PARTS):
        refused = await phone_ports.on_folder_worker(phone_ports.keep_photo, PHOTO, parts)
        assert refused.why == "full"
    await phone_ports.on_folder_worker(phone_ports.drop_photo, shot.name, phone_photo.SHOT_PARTS)
    assert list(shots().iterdir()) == []
    assert kept() == {photo.name: PHOTO}


async def uploaded(env):
    import json

    response = await send(env, query=SHOT)
    name = json.loads(response.split(b"\r\n\r\n")[1])["photo"]
    assert response == json_answer(200, {"ok": True, "photo": name})
    return name


async def get_shot(env, query, identity=None):
    from test_phone_listener import exchange

    return await exchange(env, "GET", "/shot?" + query, body=b"", identity=identity)


async def test_the_apps_shot_fixtures_are_the_macs_reply_bodies(photo_ports, monkeypatch):
    from pathlib import Path

    import sidebar

    fixtures = Path(__file__).resolve().parents[1] / "phone-app/Tests/Fixtures/shots"
    bodies = {}

    def record(file, status, response):
        head, body = response.split(b"\r\n\r\n", 1)
        assert head.split(b" ", 2)[1] == str(status).encode()
        bodies[file] = body

    async def timeout(session_id, name, asker, parts):
        return 504, {"error": "iTerm2 did not answer the stroke"}

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        name = await uploaded(env)
        query = f"session={CLAUDE}&photo={name}"
        env.bridge.rows = [dict(session_id=CLAUDE, conversation="first")]
        env.app.shot_reply_fn = env.bridge.shot_reply
        root = env.bridge.links.root
        record("no-such-shot.json", 404, await get_shot(env, query))
        sidebar.links.write_file(root, "first", "shots.json", {"shots": [
            {"photo": name, "turn": "t", "state": "answered", "at": 1, "reason": None}]})
        record("no-answer-yet.json", 404, await get_shot(env, query))
        for file, text, cut in [("reply.json", "Look here:\n**left**", False), ("reply-cut.json", "First part", True)]:
            marks = [] if cut else [{"kind": "label", "x": 0.25, "y": 0.5, "text": "Left"}]
            sidebar.links.write_file(root, "first", f"shot-{name[:-4]}.json",
                                     dict(photo=name, turn="t", text=text, cut=cut, marks=marks))
            record(file, 200, await get_shot(env, query))
        monkeypatch.setattr(phone_photo, "make_name", lambda: "abcdefghijklmnopqrst.jpg")
        env.app.photo_fn = timeout
        record("retained.json", 504, await send(env, query=SHOT))

    assert {file.name: file.read_bytes() for file in fixtures.glob("*.json")} == bodies


async def test_get_shot_requires_protocol_three_and_valid_query():
    import phone_link

    assert phone_link.PROTOCOL == 3
    assert phone_ports.SHOT_REPLY_SECONDS == 10
    name = "a" * 20 + ".jpg"
    good = f"session=w0%2Bt&photo={name}"
    for query in (good, f"photo={name}&session=w0%2Bt"):
        assert phone_ports.shot_query("/shot?" + query) == ("w0+t", name)
    for query in ("", "session=s", f"photo={name}", f"session=&photo={name}", f"session=%00&photo={name}",
                  good + "&session=s", good + "&photo=a", good + "&other=x", good.replace(name, "A" + name[1:]),
                  good.replace(name, "../" + name), good.replace("w0%2Bt", "a" * 257)):
        assert phone_ports.shot_query("/shot?" + query) is None


async def test_get_shot_forgets_on_restart(photo_ports):
    from test_phone_listener import LOOPBACK
    from test_phone_pairing import until

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        name = await uploaded(env)
        query = f"session={CLAUDE}&photo={name}"
        await until(lambda: not env.ports._photos)
        await env.ports.stop()
        env.ports = phone_ports.PhonePorts(env.link, env.access, env.identity, panel_port=0, pairing_port=0)
        env.bound = (await env.ports.listen([LOOPBACK]))[LOOPBACK]
        await until(lambda: not env.server.subscribers)
        await shown(env, env.phones[0])
        daemon_gone(env)
        assert await get_shot(env, query) == json_answer(404, {"error": "no such shot"})


async def test_get_shot_relays_the_daemon_and_refuses_a_second_phone_before_its_lease(photo_ports):
    import sidebar

    async with photo_ports(paired=2) as env:
        await shown(env, env.phones[0])
        name = await uploaded(env)
        query = f"photo={name}&session={CLAUDE}"
        env.bridge.rows = [dict(session_id=CLAUDE, conversation="first")]
        env.app.shot_reply_fn = env.bridge.shot_reply
        sidebar.links.write_file(env.bridge.links.root, "first", "shots.json", {"shots": [
            {"photo": name, "turn": "t", "state": "answered", "at": 1, "reason": None}]})
        assert await get_shot(env, query) == json_answer(404, {"error": "the shot has no answer yet"}, compact=False)
        answer = {"text": "a reply", "cut": False, "marks": []}
        sidebar.links.write_file(env.bridge.links.root, "first", f"shot-{name[:-4]}.json",
                                 dict(answer, photo=name, turn="t"))
        assert await get_shot(env, query) == json_answer(200, answer, compact=False)
        await shown(env, env.phones[1])
        daemon_gone(env)
        assert await get_shot(env, "session=s") == json_answer(400, {"error": "malformed query"})
        assert await get_shot(env, query.replace(CLAUDE, "missing")) == json_answer(404, {"error": "no such session"})
        assert await get_shot(env, query, env.phones[1]) == json_answer(404, {"error": "no such shot"})
        assert await get_shot(env, query) == json_answer(503, {"error": "the panel is not running"})


async def test_get_shot_keeps_only_the_last_16_until_forget(photo_ports):
    from test_phone_pairing import until

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        names = []
        for _ in range(17):
            names.append(await uploaded(env))
            await until(lambda: not env.ports._photos)
        assert list(env.ports._shots["pairing-0"]) == names[1:]
        daemon_gone(env)
        assert await get_shot(env, f"session={CLAUDE}&photo={names[0]}") == json_answer(404, {"error": "no such shot"})
        assert env.access.forget("pairing-0")
        await until(lambda: "pairing-0" not in env.ports._shots)
        assert env.ports._shots == {}


async def test_get_shot_counts_against_the_eight_forwards(photo_ports):
    from test_phone_listener import HeldEach, JSON, exchange
    from test_phone_pairing import until

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        name = await uploaded(env)
        held = HeldEach()
        env.app.action_fn = held
        try:
            for _ in range(8):
                assert await exchange(env, headers=JSON) == json_answer(200, {"ok": True}, compact=False)
            assert await get_shot(env, f"session={CLAUDE}&photo={name}") == json_answer(
                503, {"error": "too many requests from this phone"})
            assert len(held.releases) == 8
        finally:
            for release in held.releases:
                release.set()
        await until(lambda: not env.ports._forwarding)


@pytest.mark.parametrize("ended", [False, True])
async def test_get_shot_waits_for_a_reply_only_until_the_deadline_or_lease_end(photo_ports, monkeypatch, ended):
    import json

    received = []

    async def daemon(reader, writer):
        try:
            head = await reader.readuntil(b"\r\n\r\n")
            body = await reader.readexactly(int(re.search(rb"Content-Length: (\d+)", head)[1]))
            received.append((head.split(b"\r\n")[0], json.loads(body)))
            if not ended:
                await reader.read()
        finally:
            writer.close()
            await writer.wait_closed()

    async with photo_ports() as env:
        await shown(env, env.phones[0])
        name = await uploaded(env)
        daemon_gone(env)
        monkeypatch.setattr(phone_ports, "SHOT_REPLY_SECONDS", .2)
        async with await asyncio.start_unix_server(daemon, str(env.folder / "daemon.sock")):
            reply = await get_shot(env, f"session={CLAUDE}&photo={name}")
        assert received == [(b"POST /shot-reply HTTP/1.1", {"session_id": CLAUDE, "photo": name})]
        assert reply == (json_answer(503, {"error": "the panel stopped answering"}) if ended else
                         json_answer(504, {"error": "the panel did not answer"}))


async def test_get_shot_remembers_a_name_even_when_the_lease_ended_before_the_stroke_reply(photo_ports):
    async with photo_ports() as env:
        await shown(env, env.phones[0])
        daemon_gone(env)

        async def ending(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            writer.close()

        async with await asyncio.start_unix_server(ending, str(env.folder / "daemon.sock")):
            reply = await send(env, query=SHOT)
        name = only_shot().name
        assert reply == json_answer(503, {"error": "the panel stopped answering", "photo": name})
        assert await get_shot(env, f"session={CLAUDE}&photo={name}") == json_answer(
            503, {"error": "the panel is not running"})
