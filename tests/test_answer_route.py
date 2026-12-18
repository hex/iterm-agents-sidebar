# ABOUTME: Drives POST /action's answer verb over loopback into a real Bridge typing into stand-in panes: 200 once
# ABOUTME: every key has landed, 409 with the daemon's reason and the keys it typed, 504 when the typing outlasts its bound.
"""Ways an answer's reply can mislead its client, and the test for each:
- a refused answer (no question, a question replaced, one already answered from the card, the wrong step of a set,
  a pick that is no option, an omp card, a gate the button was not drawn for, a malformed click, a remote pane's
  own rule, a session gone) answers 200, so the phone or Minimon says it was sent;
- a landed answer answers before its keys are in the pane, so the client reads success for keys still to come;
- the route waits on the loop that types the keys and holds it, so nothing is ever typed;
- typing that stalls holds the reply past what a phone waits, or a bound that cancels it leaves half an answer;
- a Claude Code prompt that holds unsent text takes the keys into that text and leaves the question open, so the
  answer reads as sent; or the check for it stops an answer where no session reports its prompt, reads a report
  that is not whole as an empty prompt, or reads another agent's folder;
- iTerm2 refuses a key part way, so the reply never comes, or says nothing of the keys already in the pane;
- iTerm2 answers a write with a status other than OK (a pane it no longer has), and the key counts as typed;
- the reply's status or words change on the way through the phone gateway (tests/test_phone_answer.py).
"""
import asyncio
import json
import os
import time
from unittest.mock import AsyncMock, Mock

import iterm2
import pytest

import sidebar
from iterm_fakes import OK, SESSION_NOT_FOUND, TakesKeys
from test_uninstall_route import request

TOKEN = "test-token"
ASKED = {"question": "Which icon?", "options": ["Meerkat", "Otter", "Badger"], "multi": False, "more": 0}
A_SET = {"question": "Pick a colour", "options": ["Red", "Blue"], "multi": False, "more": 1,
         "set": [{"question": "Pick a colour", "options": ["Red", "Blue"], "multi": False},
                 {"question": "Pick a size", "options": ["Small", "Large"], "multi": False}]}
GATE = {"tool": "Bash", "summary": "git push", "id": "toolu_01"}


def row(session_id, state="blocked", **more):
    return {"session_id": session_id, "state": state, **more}


def frame():
    """The panel's last rebuild: one card for each way an answer can go."""
    return {"groups": [{"name": "AGENTS", "rows": [
        row("asking", question=ASKED),
        row("in-set", question=A_SET),
        row("gated", question=GATE, provider="openai"),
        row("omp", question=ASKED, provider="omp"),
        row("idle", "idle"),
        row("remote", host="build-box", question=ASKED, remote_refusal="the agent's title has gone from the pane"),
        row("closed", question=ASKED),
    ]}]}


class Pane(TakesKeys):
    """An iTerm2 session that records each write, once the gate opens when it has one."""

    def __init__(self, session_id, typed, gate=None):
        self.session_id, self.typed, self.gate = session_id, typed, gate

    async def async_send_text(self, text, suppress_broadcast=False):
        if self.gate is not None:
            await self.gate.wait()
        self.typed.append((self.session_id, text))


class Panes:
    """Every card's pane but closed's, whose session iTerm2 no longer has."""

    def __init__(self, rows, typed, gate=None):
        self.panes = {r["session_id"]: Pane(r["session_id"], typed, gate) for r in rows if r["session_id"] != "closed"}

    def get_session_by_id(self, session_id):
        return self.panes.get(session_id)


class Quiet:
    def broadcast(self, frame):
        pass


def daemon(tmp_path, gate=None, latest=None):
    """The daemon's request handling over a real Bridge, wired as main() wires them."""
    typed = []
    latest = latest or frame()
    bridge = sidebar.Bridge(None, Quiet())
    bridge.app = Panes(latest["groups"][0]["rows"], typed, gate)
    bridge.latest = latest
    page = tmp_path / "page.html"
    page.write_text("panel")
    app = sidebar.Sidebar(TOKEN, page, lambda: latest,
                          lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text, asker)))
    return app, bridge, typed


def claude_session(bridge, session_id, ready_age=0, report=None):
    """The pane runs a Claude session whose folder holds what its mod left: `ready` written `ready_age` seconds ago
    (None: never), and draft.json with `report` as its text (None: no file) -> the folder."""
    conversation = f"conversation-{session_id}"
    bridge.rows = [{"session_id": session_id, "conversation": conversation}]
    folder = bridge.links.root / conversation
    folder.mkdir(parents=True)
    if ready_age is not None:
        (folder / "ready").write_text(conversation)
        written = time.time() - ready_age
        os.utime(folder / "ready", (written, written))
    if report is not None:
        (folder / "draft.json").write_text(report)
    return folder


DRAFT_HELD = (409, {"error": "Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)",
                    "code": "draft", "typed": 0})


async def answer(app, session_id, click):
    body = json.dumps({"session_id": session_id, "verb": "answer", "text": click}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    return status, json.loads(reply)


async def send(app, session_id, keys):
    body = json.dumps({"session_id": session_id, "verb": "send", "text": keys}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    return status, json.loads(reply)


def pick(number, question=ASKED["question"], **more):
    return json.dumps({"pick": number, "question": question, **more})


@pytest.mark.asyncio
async def test_an_answer_is_answered_200_once_every_key_is_in_the_pane(tmp_path):
    """The set's first step is three writes 50 ms apart: Left, Left, then the pick."""
    app, _, typed = daemon(tmp_path)
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (200, {"ok": True})
    assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT), ("in-set", "2")]


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, click, reason, code", [
    ("idle", pick(1), "no question is waiting", "no_question"),
    ("asking", pick(1, "Which colour?"), "another question stands now", "replaced"),
    ("asking", pick(4), "not one of the question's options", "not_an_option"),
    ("asking", pick([1]), "not one of the question's options", "not_an_option"),
    ("omp", pick(1), "omp draws its own prompts: answer in its pane", "not_on_card"),
    ("gated", json.dumps({"gate": "yes", "id": "toolu_02"}), "another permission prompt stands now", "replaced"),
    ("gated", json.dumps({"gate": "always", "id": "toolu_01"}), "a permission prompt takes yes or no", "not_yes_or_no"),
    ("asking", json.dumps({"gate": "yes", "id": "toolu_01"}), "no permission prompt is waiting", "no_gate"),
    ("gated", pick(1, None), "no question is waiting", "no_question"),
    ("asking", "2", "malformed answer", "malformed"),
    ("gated", json.dumps({"gate": ["yes"], "id": "toolu_01"}), "malformed answer", "malformed"),
    ("gated", json.dumps({"gate": {"yes": 1}, "id": "toolu_01"}), "malformed answer", "malformed"),
    ("remote", pick(1), "the agent's title has gone from the pane", "remote_pane"),
    ("closed", pick(1), "the session has gone", "session_gone"),
], ids=["no question", "replaced", "past the options", "ticks on a pick-one", "omp", "another gate",
        "neither yes nor no", "gate on a question", "pick on a gate", "malformed", "gate as a list", "gate as an object",
        "remote rule", "session gone"])
async def test_a_refused_answer_is_answered_409_with_the_daemons_reason_and_types_nothing(
        tmp_path, session_id, click, reason, code):
    app, _, typed = daemon(tmp_path)
    assert await answer(app, session_id, click) == (409, {"error": reason, "code": code, "typed": 0})
    assert typed == []


@pytest.mark.asyncio
async def test_a_second_answer_to_a_question_the_card_answered_is_refused(tmp_path):
    app, _, typed = daemon(tmp_path)
    assert await answer(app, "asking", pick(2)) == (200, {"ok": True})
    assert await answer(app, "asking", pick(3)) == (
        409, {"error": "already answered from the card", "code": "answered", "typed": 0})
    assert typed == [("asking", "2")]


@pytest.mark.asyncio
async def test_a_gate_without_an_id_says_so(tmp_path):
    latest = frame()
    latest["groups"][0]["rows"][2]["question"] = {key: value for key, value in GATE.items() if key != "id"}
    app, _, typed = daemon(tmp_path, latest=latest)
    assert await answer(app, "gated", json.dumps({"gate": "yes", "id": None})) == (
        409, {"error": "the permission prompt carries no id", "code": "no_gate_id", "typed": 0})
    assert typed == []


@pytest.mark.parametrize("verb, session_id, noun", [("prompt", "idle", "prompt"), ("send", "asking", "answer")])
@pytest.mark.asyncio
async def test_prompt_and_send_timeout_and_failure_words(tmp_path, monkeypatch, verb, session_id, noun):
    app, _, _ = daemon(tmp_path)
    logs = []
    app.log_fn = logs.append
    body = json.dumps({"session_id": session_id, "verb": verb, "text": "next\n"}).encode()
    typing = asyncio.get_running_loop().create_future()
    app.action_fn = lambda *_: typing
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 0.2)
    status, reply = await request(app, f"/action?token={TOKEN}", body=body)
    assert not typing.done()
    typing.set_result(None)
    timeout = (status, json.loads(reply))

    typing = asyncio.get_running_loop().create_future()
    typing.set_exception(ConnectionError("pane closed"))
    status, reply = await request(app, f"/action?token={TOKEN}", body=body)
    assert (timeout, status, json.loads(reply), logs) == (
        (504, {"error": f"the {noun} was still being typed after 0.2 s"}),
        500, {"error": f"typing the {noun} failed: pane closed; look at the pane"},
        [f"{noun} failed: ConnectionError('pane closed')"])


@pytest.mark.asyncio
async def test_typing_that_outlasts_the_bound_is_answered_504_and_lands_whole_after(tmp_path, monkeypatch):
    """The reply says the answer may still land; the typing is never cut, so no half answer is left in the pane."""
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 0.2, raising=False)
    gate = asyncio.Event()
    app, bridge, typed = daemon(tmp_path, gate)
    assert await answer(app, "in-set", pick(1, "Pick a colour", step=0)) == (
        504, {"error": "the answer was still being typed after 0.2 s"})
    assert typed == []
    gate.set()
    for _ in range(100):
        if len(typed) == 3:
            break
        await asyncio.sleep(0.02)
    assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT), ("in-set", "1")]
    assert bridge.answered["in-set"]["typed"] == 1

@pytest.mark.asyncio
async def test_a_key_iterm2_refuses_part_way_is_answered_409_with_the_keys_that_landed(tmp_path):
    """iTerm2 answers the second write with an error, which iterm2.rpc raises: the key in the pane stays the set's
    answer, so a second click types nothing over it."""
    app, bridge, typed = daemon(tmp_path)
    bridge.app.panes["in-set"].connection.statuses = [OK, "SESSION_NOT_FOUND"]
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (
        409, {"error": "only 1 of 3 keys were typed: iTerm2 refused one: SESSION_NOT_FOUND", "code": "iterm2_refused",
              "typed": 1})
    assert typed == [("in-set", sidebar.LEFT)]
    assert bridge.answered["in-set"]["typed"] == 1

@pytest.mark.asyncio
async def test_a_first_key_iterm2_answers_session_not_found_is_answered_409_and_leaves_the_question_open(tmp_path):
    """iTerm2 replies to a write for a pane it no longer has without typing it: nothing is in the pane, so the
    question stays open to the card."""
    app, bridge, typed = daemon(tmp_path)
    bridge.app.panes["in-set"].connection.statuses = [SESSION_NOT_FOUND]
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (
        409, {"error": "no key was typed: iTerm2 answered SESSION_NOT_FOUND", "code": "iterm2_refused", "typed": 0})
    assert typed == []
    assert "in-set" not in bridge.answered


@pytest.mark.asyncio
async def test_a_later_key_iterm2_answers_session_not_found_is_answered_409_with_the_keys_that_landed(tmp_path):
    app, bridge, typed = daemon(tmp_path)
    bridge.app.panes["in-set"].connection.statuses = [OK, OK, SESSION_NOT_FOUND]
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (
        409, {"error": "only 2 of 3 keys were typed: iTerm2 answered SESSION_NOT_FOUND", "code": "iterm2_refused",
              "typed": 2})
    assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT)]
    assert bridge.answered["in-set"]["typed"] == 1


@pytest.mark.asyncio
async def test_an_answer_types_into_its_own_pane_alone_while_iterm2_broadcasts_input(tmp_path):
    """With broadcast input on, a write that does not suppress it goes to every pane of the group."""
    app, bridge, typed = daemon(tmp_path)
    bridge.app.panes["in-set"].connection.broadcast = [bridge.app.panes["idle"]]
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (200, {"ok": True})
    assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT), ("in-set", "2")]


@pytest.mark.asyncio
async def test_a_sets_next_step_clicked_while_the_first_types_waits_and_types_its_own_keys_whole(tmp_path):
    """Two clients on one set, one on step 0 and one already on step 1: step 1's keys never land among step 0's."""
    app, bridge, typed = daemon(tmp_path)
    pane = bridge.app.panes["in-set"]
    recorded, first = pane.async_send_text, asyncio.Event()

    async def signalling(text):
        await recorded(text)
        first.set()

    pane.async_send_text = signalling
    step0 = asyncio.ensure_future(answer(app, "in-set", pick(2, "Pick a colour", step=0)))
    await asyncio.wait_for(first.wait(), 2)
    step1 = await answer(app, "in-set", pick(1, "Pick a colour", step=1))
    assert (await step0, step1) == ((200, {"ok": True}), (200, {"ok": True}))
    assert [key for _, key in typed] == [sidebar.LEFT, sidebar.LEFT, "2", sidebar.LEFT, sidebar.LEFT, sidebar.RIGHT, "1"]


async def until(done):
    for _ in range(200):
        if done():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("never happened")


@pytest.mark.asyncio
async def test_an_answer_cancelled_while_its_key_awaits_iterm2s_reply_stays_answered(tmp_path):
    """A phone's Forget cancels the answer between the write and iTerm2's reply: the key may be in the pane, so the
    same click types nothing again."""
    app, bridge, typed = daemon(tmp_path)
    connection = bridge.app.panes["gated"].connection
    connection.held = asyncio.Event()
    click = json.dumps({"gate": "yes", "id": "toolu_01"})
    answering = asyncio.ensure_future(bridge.act("gated", "answer", click, sidebar.FROM_MAC))
    await until(lambda: typed)
    answering.cancel()
    await asyncio.gather(answering, return_exceptions=True)
    connection.held = None
    assert await bridge.act("gated", "answer", click, sidebar.FROM_MAC) == sidebar.ANSWERED_FROM_CARD
    assert typed == [("gated", "y")]


@pytest.mark.asyncio
async def test_a_key_iterm2_never_answers_frees_the_session_for_the_next_question(tmp_path, monkeypatch):
    """The click stays spent, since its key may be in the pane, and the next question's answer types."""
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 0.2)
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.4, raising=False)
    app, bridge, typed = daemon(tmp_path)
    connection = bridge.app.panes["gated"].connection
    connection.held = asyncio.Event()
    first = json.dumps({"gate": "yes", "id": "toolu_01"})
    assert await answer(app, "gated", first) == (504, {"error": "the answer was still being typed after 0.2 s"})
    await until(lambda: not bridge.answer_locks["gated"].locked())
    connection.held = None
    assert await answer(app, "gated", first) == (
        409, {"error": "already answered from the card", "code": "answered", "typed": 0})
    bridge.latest["groups"][0]["rows"][2]["question"] = dict(GATE, id="toolu_02")
    assert await answer(app, "gated", json.dumps({"gate": "no", "id": "toolu_02"})) == (200, {"ok": True})
    assert typed == [("gated", "y"), ("gated", sidebar.GATE_KEYS["openai"]["no"])]


@pytest.mark.asyncio
@pytest.mark.parametrize("cut", ["cancelled", "timed out"])
async def test_an_answer_cut_while_its_key_is_still_being_sent_stays_answered(tmp_path, monkeypatch, cut):
    """The key may have gone out before the send returned: the same click types nothing again, and the session's
    next question still answers."""
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.3)
    app, bridge, typed = daemon(tmp_path)
    connection = bridge.app.panes["gated"].connection
    connection.stalled = asyncio.Event()
    click = json.dumps({"gate": "yes", "id": "toolu_01"})
    answering = asyncio.ensure_future(bridge.act("gated", "answer", click, sidebar.FROM_MAC))
    await until(lambda: typed)
    if cut == "cancelled":
        answering.cancel()
    ended = (await asyncio.gather(answering, return_exceptions=True))[0]
    if cut == "timed out":
        assert ended == sidebar.AnswerRefused(
            "unanswered", "iTerm2 did not answer key 1 of 1 within 0.3 s: it may be in the pane", 1)
    connection.stalled = None
    assert await bridge.act("gated", "answer", click, sidebar.FROM_MAC) == sidebar.ANSWERED_FROM_CARD
    bridge.latest["groups"][0]["rows"][2]["question"] = dict(GATE, id="toolu_02")
    assert await answer(app, "gated", json.dumps({"gate": "no", "id": "toolu_02"})) == (200, {"ok": True})
    assert typed == [("gated", "y"), ("gated", sidebar.GATE_KEYS["openai"]["no"])]


@pytest.mark.asyncio
async def test_a_step_another_client_already_answered_is_refused_with_the_step_the_set_waits_on(tmp_path):
    """Two cards on one set: the second still offers step 0 once the first has answered it."""
    app, _, typed = daemon(tmp_path)
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (200, {"ok": True})
    assert await answer(app, "in-set", pick(1, "Pick a colour", step=0)) == (
        409, {"error": "wrong step: the set waits on step 1", "code": "wrong_step", "typed": 0, "step": 1})
    assert await answer(app, "in-set", pick(1, "Pick a colour", step=1)) == (200, {"ok": True})
    assert await answer(app, "in-set", pick(1, "Pick a colour", step=0)) == (
        409, {"error": "wrong step: the set waits on step submit", "code": "wrong_step", "typed": 0,
              "step": 2})
    assert len(typed) == 7


@pytest.mark.asyncio
async def test_a_send_that_raises_once_it_started_is_answered_500_and_keeps_the_click_spent(tmp_path, capsys):
    """Only iTerm2's reply says a key was not typed: a send that fails after it started may have typed it."""
    app, bridge, typed = daemon(tmp_path)
    connection = bridge.app.panes["gated"].connection
    connection.failing = ConnectionError("iTerm2 closed the connection")
    click = json.dumps({"gate": "yes", "id": "toolu_01"})
    assert await answer(app, "gated", click) == (
        500, {"error": "typing the answer failed: iTerm2 closed the connection; look at the pane"})
    connection.failing = None
    assert await answer(app, "gated", click) == (
        409, {"error": "already answered from the card", "code": "answered", "typed": 0})
    assert typed == [("gated", "y")]
    assert capsys.readouterr().out.splitlines() == [
        "sidebar: answer failed: ConnectionError('iTerm2 closed the connection')",
        f"sidebar: answer refused gated {click!r}"]


def record_focus(bridge):
    """Record the daemon's handoff requests without asking iTerm2 to move the keyboard."""
    bridge.reveal_hotkey_window = AsyncMock()
    bridge.activate = AsyncMock()
    bridge.rebuild = AsyncMock()


def assert_draft_focus(bridge, session_id):
    session = bridge.app.get_session_by_id(session_id)
    bridge.activate.assert_awaited_once()
    for request in (bridge.reveal_hotkey_window, bridge.activate):
        request.assert_awaited_once_with(session, sidebar.Handoff.DRAFT, sidebar.FROM_MAC)
    bridge.rebuild.assert_awaited_once_with()
    assert sidebar.handoff_line("activate " + session_id, sidebar.Handoff.DRAFT, sidebar.FROM_MAC) == (
        f"keyboard: activate {session_id} for draft")


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, verb, text", [
    ("asking", "answer", pick(1)), ("asking", "send", "\n"),
    ("idle", "prompt", "continue\n"), ("idle", "prompt", "/compact\n")])
async def test_a_held_phone_answer_never_requests_focus(tmp_path, session_id, verb, text):
    _, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    claude_session(bridge, session_id, report='{"draft": true}')
    phone = Mock(spec=sidebar.FromGateway)
    phone.admits.return_value = True
    assert await bridge.act(session_id, verb, text, phone) is sidebar.DRAFT_HELD
    await asyncio.sleep(0)
    bridge.reveal_hotkey_window.assert_not_called()
    bridge.activate.assert_not_called()
    assert typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("state", ["idle", "working"])
async def test_a_prompt_waits_for_the_draft_to_clear(tmp_path, state):
    latest = frame()
    sidebar.find_row(latest, "idle")["state"] = state
    app, bridge, typed = daemon(tmp_path, latest=latest)
    record_focus(bridge)
    folder = claude_session(bridge, "idle", report='{"draft": true}')
    body = json.dumps({"session_id": "idle", "verb": "prompt", "text": "/compact\n"}).encode()
    status, reply = await request(app, f"/action?token={TOKEN}", body=body)
    assert (status, json.loads(reply)) == DRAFT_HELD
    assert typed == []
    assert_draft_focus(bridge, "idle")
    (folder / "draft.json").write_text('{"draft": false}')
    status, reply = await request(app, f"/action?token={TOKEN}", body=body)
    assert (status, json.loads(reply)) == (200, {"ok": True})
    assert typed == [("idle", "/compact"), ("idle", "\r")]


@pytest.mark.asyncio
async def test_an_answer_is_refused_while_the_prompt_holds_unsent_text_and_typed_once_it_is_gone(tmp_path, capsys):
    """The refused click is not spent: the same step of the set takes the same click after the text is sent."""
    app, bridge, typed = daemon(tmp_path)
    folder = claude_session(bridge, "in-set", report='{"draft": true}')
    record_focus(bridge)
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == DRAFT_HELD
    assert typed == []
    (folder / "draft.json").write_text('{"draft": false}')
    assert await answer(app, "in-set", pick(2, "Pick a colour", step=0)) == (200, {"ok": True})
    assert typed == [("in-set", sidebar.LEFT), ("in-set", sidebar.LEFT), ("in-set", "2")]
    assert_draft_focus(bridge, "in-set")
    assert capsys.readouterr().out.splitlines() == [
        "sidebar: answer refused in-set draft", f"sidebar: answer in-set {sidebar.LEFT * 2 + '2'!r}"]


@pytest.mark.asyncio
async def test_a_permission_prompts_yes_is_refused_while_the_prompt_holds_unsent_text(tmp_path):
    latest = frame()
    latest["groups"][0]["rows"].append(row("permit", question=GATE))
    app, bridge, typed = daemon(tmp_path, latest=latest)
    claude_session(bridge, "permit", report='{"draft": true}')
    record_focus(bridge)
    assert await answer(app, "permit", json.dumps({"gate": "yes", "id": "toolu_01"})) == DRAFT_HELD
    assert_draft_focus(bridge, "permit")
    assert typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("ready_age, report, reported", [
    (0, '{"draft": false}', True),
    (0, None, False),
    (None, '{"draft": true}', False),
    (120, '{"draft": true}', False),
    (0, '{"draft": tr', False),
    (0, '{"draft": 1}', False),
    (0, '[true]', False),
    (0, '{"draft": true, "other": 1}', False),
], ids=["an empty box", "no report yet", "no mod running", "the mod stopped", "a cut-off report", "a number", "a list",
        "another key"])
async def test_an_answer_is_typed_unless_a_running_mod_reports_unsent_text(tmp_path, capsys, ready_age, report, reported):
    """Without a whole report from a mod still running, nothing says what the prompt holds: the log names the gap."""
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, "asking", ready_age, report)
    assert await answer(app, "asking", pick(2)) == (200, {"ok": True})
    assert typed == [("asking", "2")]
    gap = [] if reported else ["sidebar: answer asking: no draft report"]
    assert capsys.readouterr().out.splitlines() == gap + ["sidebar: answer asking '2'"]


@pytest.mark.asyncio
async def test_a_codex_answer_never_reads_a_draft_report(tmp_path, capsys):
    """The report is Claude Code's alone: the same files in a Codex session's folder change nothing."""
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, "gated", report='{"draft": true}')
    assert await answer(app, "gated", json.dumps({"gate": "yes", "id": "toolu_01"})) == (200, {"ok": True})
    assert typed == [("gated", "y")]
    assert capsys.readouterr().out.splitlines() == ["sidebar: answer gated 'y'"]


@pytest.mark.asyncio
async def test_keys_sent_to_a_waiting_claude_card_are_refused_while_its_prompt_holds_unsent_text(tmp_path, capsys):
    """Cmd+Enter on a card sends a newline, which would submit the unsent text and leave the question open."""
    app, bridge, typed = daemon(tmp_path)
    folder = claude_session(bridge, "asking", report='{"draft": true}')
    record_focus(bridge)
    assert await send(app, "asking", "\n") == DRAFT_HELD
    assert typed == []
    (folder / "draft.json").write_text('{"draft": false}')
    assert await send(app, "asking", "\n") == (200, {"ok": True})
    assert typed == [("asking", "\r")]
    assert_draft_focus(bridge, "asking")
    assert capsys.readouterr().out.splitlines() == ["sidebar: answer refused asking draft",
                                                    "sidebar: send on asking: ok"]


@pytest.mark.asyncio
async def test_keys_sent_to_a_waiting_claude_card_with_no_draft_report_are_typed_and_the_log_names_the_gap(
        tmp_path, capsys):
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, "asking", ready_age=None)
    assert await send(app, "asking", "\n") == (200, {"ok": True})
    assert typed == [("asking", "\r")]
    assert capsys.readouterr().out.splitlines() == ["sidebar: answer asking: no draft report",
                                                    "sidebar: send on asking: ok"]


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id", ["idle", "gated"], ids=["a Claude card that is not waiting", "a Codex card"])
async def test_keys_sent_to_a_card_claude_code_holds_no_prompt_on_never_read_a_draft_report(
        tmp_path, capsys, session_id):
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, session_id, report='{"draft": true}')
    assert await send(app, session_id, "\n") == (200, {"ok": True})
    logged = []
    await until(lambda: logged.extend(capsys.readouterr().out.splitlines()) or logged[-1:] == [f"sidebar: send on {session_id}: ok"])
    assert (typed, logged) == ([(session_id, "\r")], [f"sidebar: send on {session_id}: ok"])
