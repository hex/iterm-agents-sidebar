# ABOUTME: Sends a phone's answers through the gateway's real panel port over loopback TLS to the daemon's link and a
# ABOUTME: real Bridge typing into stand-in panes: the daemon's status and words reach the phone as the daemon wrote them.
import asyncio
import json

import pytest

import sidebar
from test_answer_route import Panes, frame, pick
from test_phone_listener import JSON, exchange, running_ports


def answering(env, gate=None):
    """running_ports' daemon, its /action dispatched to a real Bridge as main() wires it -> what the panes take."""
    typed = []
    latest = frame()
    bridge = env.bridge = sidebar.Bridge(None, env.server)
    bridge.app = Panes(latest["groups"][0]["rows"], typed, gate)
    bridge.latest = latest
    env.app.action_fn = lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text, asker))
    return typed


def body(session_id, click):
    return json.dumps({"session_id": session_id, "verb": "answer", "text": click}).encode()


def reply(raw):
    head, payload = raw.split(b"\r\n\r\n", 1)
    return int(head.split()[1]), json.loads(payload)


@pytest.mark.asyncio
async def test_a_phones_answer_is_answered_200_once_its_keys_are_in_the_pane(tmp_path, capsys):
    async with running_ports(tmp_path, capsys) as env:
        typed = answering(env)
        assert reply(await exchange(env, body=body("in-set", pick(2, "Pick a colour", step=0)), headers=JSON)) == (
            200, {"ok": True})
        assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT), ("in-set", "2")]
        assert capsys.readouterr().out == ("sidebar: answer in-set: no draft report\n"
                                           "sidebar: answer in-set '\\x1b[D\\x1b[D2'\n")


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, click, reason, code, logged", [
    ("idle", pick(1), "no question is waiting", "no_question", f"answer refused idle {pick(1)!r}"),
    ("asking", pick(1, "Which colour?"), "another question stands now", "replaced",
     f"answer refused asking {pick(1, 'Which colour?')!r}"),
    ("remote", pick(1), "the agent's title has gone from the pane", "remote_pane",
     "answer refused remote the agent's title has gone from the pane"),
    ("closed", pick(1), "the session has gone", "session_gone", "answer on closed: gone"),
], ids=["no question", "replaced", "remote rule", "session gone"])
async def test_a_refusal_reaches_the_phone_with_the_daemons_status_and_words(
        tmp_path, capsys, session_id, click, reason, code, logged):
    async with running_ports(tmp_path, capsys) as env:
        typed = answering(env)
        assert reply(await exchange(env, body=body(session_id, click), headers=JSON)) == (
            409, {"error": reason, "code": code, "typed": 0})
        assert typed == []
        assert capsys.readouterr().out == f"sidebar: {logged}\n"


@pytest.mark.asyncio
async def test_another_phones_forget_mid_answer_answers_503_and_keeps_the_keys_that_landed(tmp_path, capsys):
    """The keys that landed stay remembered as the answer, so a later click types nothing over them; the phone reads
    that access changed, which may have happened, as every route says it."""
    async with running_ports(tmp_path, capsys, paired=2) as env:
        typed = answering(env)
        first = asyncio.Event()
        pane = env.bridge.app.panes["in-set"]
        recorded = pane.async_send_text

        async def signalling(text):
            await recorded(text)
            first.set()

        pane.async_send_text = signalling

        async def forget_after_the_first_key():
            await asyncio.wait_for(first.wait(), 2)
            assert env.access.forget("pairing-1") is True

        forgetting = asyncio.ensure_future(forget_after_the_first_key())
        assert reply(await exchange(env, body=body("in-set", pick(2, "Pick a colour", step=0)), headers=JSON)) == (
            503, {"error": "phone access changed"})
        await asyncio.wait_for(forgetting, 2)
        assert typed == [("in-set", sidebar.LEFT)]
        assert env.bridge.answered["in-set"]["typed"] == 1
        assert capsys.readouterr().out == "sidebar: answer in-set: no draft report\n"
