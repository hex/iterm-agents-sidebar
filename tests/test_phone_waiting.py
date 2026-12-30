# ABOUTME: Exercises the waiting list and answers through the daemon's lease listener.
# ABOUTME: Compares a voice walk with card clicks into the same kind of stand-in pane.
import asyncio
import json
import re
from contextlib import asynccontextmanager

import pytest

import sidebar
from gateway_peer import connected, daemon_at
from iterm_fakes import OK, SESSION_NOT_FOUND
from test_answer_route import Panes, row
from test_emit_state import emit_state
from test_lease_listener import answer_bytes, read_reply, request_bytes
from test_snapshot import _agent

ONE = {"question": "When?", "options": ["Now", "Later"], "multi": False}
MANY = {"question": "Where?", "options": ["East", "South", "West"], "multi": True}
SET = dict(ONE, id="5" * 32, more=1, set=[ONE, MANY])
WALK = ["\x1b[D", "\x1b[D", "2", "\x1b[D", "\x1b[D", "\x1b[C", "1", "3", "\t", "\x1b[C", "\x1b[C", "1"]
SCREEN = [{"question": None, "session": "Session", "kind": "screen"}]


@asynccontextmanager
async def waiting(folder, rows):
    async with daemon_at(folder, gateway=True) as env:
        bridge = sidebar.Bridge(None, env.server)
        bridge.latest = {"groups": [{"name": "AGENTS", "rows": rows}]}
        env.typed = []
        bridge.app = Panes(rows, env.typed)
        env.app.snapshot_fn = lambda: bridge.latest
        env.dispatched = asyncio.Event()

        def dispatch(sid, verb, text, asker):
            env.dispatched.set()
            return asker.dispatch(bridge.act(sid, verb, text, asker))

        env.app.action_fn = dispatch
        env.bridge = bridge
        yield env


async def request(env, body=None):
    with connected(env.path) as client:
        client.sendall(request_bytes("GET", "/waiting") if body is None else
                       request_bytes("POST", "/waiting", json.dumps(body).encode()))
        return await asyncio.to_thread(read_reply, client)


async def listed(env):
    reply = await request(env)
    return json.loads(reply.split(b"\r\n\r\n", 1)[1])["waiting"]


@pytest.mark.asyncio
async def test_masking_a_shortened_secret_preserves_the_warning(short_folder):
    command = "export GITHUB_TOKEN=abc\nrm -rf ~/work"
    gate = emit_state.question_from({"tool_name": "Bash", "tool_input": {"command": command}})
    assert gate == {"tool": "Bash", "summary": "export GITHUB_TOKEN=abc…"}
    session = _agent(agent_state="blocked", question=dict(gate, id="a" * 32))
    rows = sidebar.snapshot([session])["groups"][0]["rows"]
    assert rows[0]["question"]["summary"] == "export GITHUB_TOKEN=***…"
    async with waiting(short_folder, rows) as env:
        [item] = await listed(env)
        assert (item["part"], item["text"]) == (True, "export GITHUB_TOKEN=***…")


@pytest.mark.asyncio
async def test_a_secret_can_hide_the_rest_of_a_single_line(short_folder):
    gate = emit_state.question_from({"tool_name": "Bash", "tool_input": {"command": "GITHUB_TOKEN=abc;reboot"}})
    assert gate == {"tool": "Bash", "summary": "GITHUB_TOKEN=abc;reboot"}
    session = _agent(agent_state="blocked", question=dict(gate, id="a" * 32))
    rows = sidebar.snapshot([session])["groups"][0]["rows"]
    async with waiting(short_folder, rows) as env:
        [item] = await listed(env)
        assert (item["part"], item["text"]) == (True, "GITHUB_TOKEN=***")


@pytest.mark.asyncio
async def test_identical_questions_in_two_sessions_have_distinct_ids(short_folder):
    gate = dict(tool="Bash", summary="git status", id="a" * 32)
    async with waiting(short_folder, [row("one", question=gate), row("two", question=dict(gate))]) as env:
        first, second = await listed(env)
        assert first["question"] != second["question"]


@pytest.mark.asyncio
async def test_an_unshortened_file_path_is_only_part_of_the_change(short_folder):
    gate = dict(tool="Edit", summary="docs/index.md", id="a" * 32)
    async with waiting(short_folder, [row("edit", question=gate)]) as env:
        [item] = await listed(env)
        assert (item["part"], item["text"]) == (True, "docs/index.md")


@pytest.mark.asyncio
async def test_an_open_gate_cannot_carry_an_allow_to_another_command(short_folder):
    gate = dict(tool="Bash", summary="git status", id="a" * 32)
    async with waiting(short_folder, [row("shell", question=gate)]) as env:
        [before] = await listed(env)
        gate["summary"] = "git push"
        [after] = await listed(env)
        for item in (before, after):
            assert re.fullmatch("[0-9a-fA-F]{32}", item["question"])
        assert before["question"] != after["question"]
        assert await request(env, {"question": before["question"], "answer": "allow"}) == answer_bytes(
            409, {"error": "no question is waiting", "code": "no_question", "typed": 0})
        assert env.typed == []


@pytest.mark.asyncio
async def test_only_waits_are_read_oldest_first(short_folder):
    rows = [
        row("idle", "idle", label="Private", question=SET),
        row("six", label="Pane", blocked_since=6),
        row("five", label="Set", blocked_since=5, question=SET),
        row("four", label="Several", blocked_since=4, question=dict(MANY, id="4" * 32)),
        row("three", label="One", blocked_since=3, question=dict(ONE, id="3" * 32)),
        row("two", label="Cut", blocked_since=2, question=dict(tool="Bash", summary="git…", id="2" * 32)),
        row("one", label="Full", blocked_since=1,
            question=dict(tool="Bash", summary="git push", reason="Publish", id="1" * 32))]
    async with waiting(short_folder, rows) as env:
        ids = [item["question"] for item in await listed(env)]
        assert await request(env) == answer_bytes(200, {"waiting": [
            {"question": ids[0], "session": "Full", "kind": "permission", "part": False,
             "tool": "Bash", "reason": "Publish", "text": "git push"},
            {"question": ids[1], "session": "Cut", "kind": "permission", "part": True,
             "tool": "Bash", "reason": "", "text": "git…"},
            {"question": ids[2], "session": "One", "kind": "choice",
             "asked": [{"text": "When?", "options": ["Now", "Later"], "several": False}]},
            {"question": ids[3], "session": "Several", "kind": "choice",
             "asked": [{"text": "Where?", "options": ["East", "South", "West"], "several": True}]},
            {"question": ids[4], "session": "Set", "kind": "choice",
             "asked": [{"text": "When?", "options": ["Now", "Later"], "several": False},
                       {"text": "Where?", "options": ["East", "South", "West"], "several": True}]},
            {"question": None, "session": "Pane", "kind": "screen"}]})


@pytest.mark.asyncio
async def test_replaced_choices_under_the_answer_lock_type_nothing(short_folder):
    asking = row("asking", question=dict(ONE, id="3" * 32))
    async with waiting(short_folder, [asking]) as env:
        [item] = await listed(env)
        async with env.bridge.answer_locks.setdefault("asking", asyncio.Lock()):
            reply = asyncio.create_task(request(env, {"question": item["question"], "answer": [[2]]}))
            await asyncio.wait_for(env.dispatched.wait(), 2)
            asking["question"]["options"] = ["Today", "Tomorrow"]
        assert await reply == answer_bytes(409, {"error": "another question stands now", "code": "replaced", "typed": 0})
        assert env.typed == []


async def card(env, sid, step, pick):
    text = json.dumps({"question": "When?", "step": step, "pick": pick})
    assert await env.bridge.act(sid, "answer", text, sidebar.FROM_MAC) is None


@pytest.mark.asyncio
async def test_voice_types_the_card_steps_and_submit(short_folder):
    rows = [row("voice", question=SET), row("card", question=dict(SET, id="6" * 32))]
    async with waiting(short_folder, rows) as env:
        voice, _ = await listed(env)
        assert await request(env, {"question": voice["question"], "answer": [[2], [1, 3]]}) == answer_bytes(
            200, {"ok": True})
        await card(env, "card", 0, 2)
        await card(env, "card", 1, [1, 3])
        await card(env, "card", "submit", 1)
        assert env.typed == [(sid, key) for sid in ("voice", "card") for key in WALK]


@pytest.mark.asyncio
async def test_voice_leaves_a_set_started_on_the_card_alone(short_folder):
    async with waiting(short_folder, [row("asking", question=SET)]) as env:
        [item] = await listed(env)
        await card(env, "asking", 0, 2)
        assert await listed(env) == SCREEN
        assert await request(env, {"question": item["question"], "answer": [[2], [1, 3]]}) == answer_bytes(
            409, {"error": "already answered from the card", "code": "answered", "typed": 0})
        assert env.typed == [("asking", "\x1b[D"), ("asking", "\x1b[D"), ("asking", "2")]
        await card(env, "asking", 1, [1, 3])
        await card(env, "asking", "submit", 1)
        assert await listed(env) == SCREEN


@pytest.mark.asyncio
@pytest.mark.parametrize("landed, steps", [(0, 0), (3, 1), (9, 2)])
async def test_the_card_can_finish_a_walk_stopped_between_steps(short_folder, landed, steps):
    async with waiting(short_folder, [row("asking", question=SET)]) as env:
        [item] = await listed(env)
        env.bridge.app.panes["asking"].connection.statuses = [OK] * landed + [SESSION_NOT_FOUND]
        count = f"only {landed} of 12 keys were typed" if landed else "no key was typed"
        assert await request(env, {"question": item["question"], "answer": [[2], [1, 3]]}) == answer_bytes(
            409, {"error": count + ": iTerm2 answered SESSION_NOT_FOUND", "code": "iterm2_refused", "typed": landed})
        assert env.typed == [("asking", key) for key in WALK[:landed]]
        assert await listed(env) == (SCREEN if landed else [item])
        for step, pick in [(0, 2), (1, [1, 3]), ("submit", 1)][steps:]:
            await card(env, "asking", step, pick)
        assert env.typed == [("asking", key) for key in WALK]


async def banner_refused(env, question, reason):
    actions = ['{"action":"2"}']
    if not question.get("preview"):
        actions.append('{"action":"reply","text":"something else"}')
    for line in actions:
        verb, text = sidebar.notify_response(line, "blocked", question)
        assert verb == "send"
        assert await env.bridge.act("asking", verb, text, sidebar.FROM_MAC) == sidebar.AnswerRefused("cut_off", reason)


@pytest.mark.asyncio
@pytest.mark.parametrize("asked, answer, keys, landed", [
    (MANY, [[1, 3]], ["\x1b[D", "1", "3", "\t", "\r"], 3),
    (dict(ONE, preview=True), [[2]], ["2", "\r"], 1),
])
async def test_a_cut_inside_a_lone_question_leaves_it_to_the_terminal(short_folder, asked, answer, keys, landed):
    question = dict(asked, id="4" * 32)
    async with waiting(short_folder, [row("asking", question=question)]) as env:
        [item] = await listed(env)
        body = {"question": item["question"], "answer": answer}
        env.bridge.app.panes["asking"].connection.statuses = [OK] * landed + [SESSION_NOT_FOUND]
        error = f"only {landed} of {len(keys)} keys were typed: iTerm2 answered SESSION_NOT_FOUND"
        assert await request(env, body) == answer_bytes(409, {"error": error, "code": "iterm2_refused", "typed": landed})
        assert await listed(env) == SCREEN
        reason = "An answer was cut off here. Finish it in the terminal."
        assert await request(env, body) == answer_bytes(409, {"error": reason, "code": "cut_off", "typed": 0})
        pick = answer[0] if asked["multi"] else answer[0][0]
        text = json.dumps({"question": asked["question"], "pick": pick})
        assert await env.bridge.act("asking", "answer", text, sidebar.FROM_MAC) == sidebar.AnswerRefused("cut_off", reason)
        await banner_refused(env, question, reason)
        assert env.typed == [("asking", key) for key in keys[:landed]]


@pytest.mark.asyncio
@pytest.mark.parametrize("cut, count", [("refused", 1), ("refused", 7), ("refused", 10), ("card", 7),
                                         ("unanswered", 1), ("unanswered", 4), ("unanswered", 10)])
async def test_a_cut_inside_a_step_or_submit_leaves_the_set_to_the_terminal(short_folder, monkeypatch, cut, count):
    asking = row("asking", question=SET)
    async with waiting(short_folder, [asking]) as env:
        [item] = await listed(env)
        body = {"question": item["question"], "answer": [[2], [1, 3]]}
        connection = env.bridge.app.panes["asking"].connection
        if cut == "card":
            await card(env, "asking", 0, 2)
            connection.statuses = [OK] * 4 + [SESSION_NOT_FOUND]
            text = json.dumps({"question": "When?", "step": 1, "pick": [1, 3]})
            refused = await env.bridge.act("asking", "answer", text, sidebar.FROM_MAC)
            assert refused == sidebar.AnswerRefused(
                "iterm2_refused", "only 4 of 6 keys were typed: iTerm2 answered SESSION_NOT_FOUND", 4)
        elif cut == "unanswered":
            monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.3)
            pane = env.bridge.app.panes["asking"]
            record = pane.async_send_text

            async def hold_reply(text):
                await record(text)
                if len(env.typed) == count:
                    connection.held = asyncio.Event()

            pane.async_send_text = hold_reply
            expected = {"error": f"iTerm2 did not answer key {count} of 12 within 0.3 s: it may be in the pane",
                        "code": "unanswered", "typed": count}
        else:
            connection.statuses = [OK] * count + [SESSION_NOT_FOUND]
            expected = {"error": f"only {count} of 12 keys were typed: iTerm2 answered SESSION_NOT_FOUND",
                        "code": "iterm2_refused", "typed": count}
        if cut != "card":
            assert await request(env, body) == answer_bytes(409, expected)
        connection.held = None
        env.bridge.answered = sidebar.still_answered(env.bridge.answered, env.bridge.latest)
        reason = "An answer was cut off here. Finish it in the terminal."
        if cut == "refused" and count in (7, 10):
            await banner_refused(env, SET, reason)
        assert await listed(env) == SCREEN
        assert await request(env, body) == answer_bytes(409, {"error": reason, "code": "cut_off", "typed": 0})
        for step, pick in [(0, 2), (1, [1, 3]), ("submit", 1)]:
            text = json.dumps({"question": "When?", "step": step, "pick": pick})
            refused = await env.bridge.act("asking", "answer", text, sidebar.FROM_MAC)
            assert refused == sidebar.AnswerRefused("cut_off", reason)
        walk = json.dumps({"question": "When?", "picks": [2, 1]})
        hand = sidebar.taskmaster_duty.Hand(lambda: asyncio.sleep(0))
        assert await env.bridge.act("asking", "answer", walk, hand) == sidebar.AnswerRefused("cut_off", reason)
        assert env.typed == [("asking", key) for key in WALK[:count]]
        asking["question"] = dict(SET, id="6" * 32)
        await card(env, "asking", 0, 2)
        assert env.typed[count:] == [("asking", "\x1b[D"), ("asking", "\x1b[D"), ("asking", "2")]
