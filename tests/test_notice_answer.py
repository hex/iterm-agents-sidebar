# ABOUTME: Sends notices to a stand-in gateway and brings answers back on real leases.
# ABOUTME: Checks which clicks reach a pane and what a refused answer leaves in the daemon log.
import asyncio
import json
from pathlib import Path

import pytest

import sidebar
from gateway_peer import connected, daemon_at
from test_answer_route import Panes, frame
from test_gateway_proxy import gateway_answering, reply_of
from test_lease_listener import answer_bytes, read_reply, request_bytes


async def answer(env, notice, pick, pairing="A"):
    body = json.dumps({"notice": notice, "pick": pick}).encode()
    with connected(env.path) as client:
        client.sendall(request_bytes("POST", "/notice-answer?pairing=" + pairing, body))
        return await asyncio.to_thread(read_reply, client)


@pytest.mark.asyncio
async def test_only_the_receiving_phone_can_answer_each_standing_question_once(short_folder, capsys):
    async with daemon_at(short_folder, gateway=True) as env:
        env.gateway_path = str(short_folder / "gateway.sock")
        env.app.phone_proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=short_folder)
        bridge = sidebar.Bridge(None, env.server)
        bridge.latest = frame()
        asking, _, gated = bridge.latest["groups"][0]["rows"][:3]
        asking["question"] = dict(asking["question"], id="1" * 32)
        gated["question"] = dict(gated["question"], id="2" * 32)
        typed = []
        bridge.app = Panes([asking, gated], typed)
        env.app.action_fn = lambda sid, verb, text, asker: asker.dispatch(bridge.act(sid, verb, text, asker))
        env.app.push.update([asking, gated], {})
        choice, permission = env.app.push.start(True, 0)
        receipt = b'{"posted":["A"],"failed":[]}'
        async with gateway_answering(env, reply_of(len(receipt), receipt)):
            await bridge.post_notice(choice)
            await bridge.post_notice(permission)
        assert [request.split(b"\r\n")[0] for request in env.received] == [b"POST /notice HTTP/1.1"] * 2
        assert [json.loads(request.split(b"\r\n\r\n")[1]) for request in env.received] == [
            choice.payload(), permission.payload()]
        assert env.app.route("POST", "/notice-answer", b"{}", sidebar.FROM_MAC)[0] == 404
        unknown = answer_bytes(409, {"error": "this notification is out of date", "code": "unknown_notice", "typed": 0})
        assert await answer(env, "0" * 32, 3) == unknown
        assert await answer(env, choice.id, 3, "B") == unknown
        original = asking["question"]
        asking["question"] = dict(original, options=list(reversed(original["options"])))
        assert await answer(env, choice.id, 3) == unknown
        logged = [line for line in capsys.readouterr().out.splitlines() if "answer" in line]
        assert logged == ["sidebar: answer refused unknown_notice"] * 2 + ["sidebar: answer refused asking unknown_notice"]
        asking["question"] = original
        asking.update(host="remote", remote_refusal="cannot type")
        assert await answer(env, choice.id, 3) == answer_bytes(
            409, {"error": "cannot type", "code": "remote_pane", "typed": 0})
        del asking["host"], asking["remote_refusal"]
        assert typed == []
        assert await answer(env, permission.id, "yes") == answer_bytes(200, {"ok": True})
        assert await answer(env, choice.id, 3) == answer_bytes(200, {"ok": True})
        assert await answer(env, choice.id, 1) == answer_bytes(
            409, {"error": "already answered from the card", "code": "answered", "typed": 0})
        assert typed == [("gated", "y"), ("asking", "3")]


@pytest.mark.asyncio
async def test_refused_card_answer_logs_only_the_code(capsys):
    bridge = sidebar.Bridge(None, None)
    bridge.latest = frame()
    bridge.app = Panes(bridge.latest["groups"][0]["rows"], [])
    click = json.dumps({"pick": 1, "question": "private words"})
    refusal = await bridge.act("asking", "answer", click, sidebar.FROM_MAC)
    assert refusal.code == "replaced"
    assert capsys.readouterr().out == "sidebar: answer refused asking replaced\n"
    lines = Path(sidebar.STATUS_DIR, "daemon.log").read_text().splitlines()
    assert [line.split(" ", 2)[2] for line in lines] == ["answer refused asking replaced"]
