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
- the reply's status or words change on the way through the phone gateway (tests/test_phone_answer.py);
- a prompt typed into a box whose mod checks the submit (send.json) reads as sent when the mod dropped it, or as
  typing nothing though its keys are in the pane, waits with no bound for a verdict that never comes, types before send.json is in place, two prompts' keys interleave, a
  verdict that lands past its bound stays in the folder, or send.json goes while an Enter of the prompt may still
  reach the mod;
- a tab or carriage return in a Claude prompt goes in other than send.json holds it: Claude Code drops a typed tab,
  and a typed carriage return is an Enter that submits the text before it unchecked;
- a prompt that waited for its pane behind another is typed into a session that one left waiting on you;
- a prompt or keys typed past the submit check, or into a Codex or omp card, read as sent when tmux refused them, or
  when a phone's lost admission or a pane iTerm2 no longer has cut them short;
- a prompt iTerm2 never answers keeps its pane's turn, so nothing after it is typed there;
- a prompt or keys cut off before their Enter leave their text in the box, which no mod reports, or not yet, and the
  next prompt's Enter submits both; or the refusal that says so stands for good, comes for a cut that left nothing in
  the box, or is spent by an Enter that answers a question, or on a phone that is gone or a route that gave up;
- a checked prompt whose Enter iTerm2 did not answer takes send.json back, though that Enter may still reach the mod;
- photos alone let a prompt in where the mod has stopped saying it checks (checks-sends stale or gone), as after a
  rollback that leaves photo-box.json behind.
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


PHOTO_BOX_DROPPED = {"sent": False, "reason": "Not sent: the prompt holds text the panel did not type"}


#: The route's answer to a prompt of one line that the mod dropped: held as unsent text, its text and its Enter in the
#: pane.
DROPPED_HELD = (409, {**DRAFT_HELD[1], "typed": 2})


QUEUED_ENTER = "\x18\r"


TOO_LATE = {"sent": False, "reason": "Not sent: the panel's prompt came too late"}


class CheckingPane(Pane):
    """A pane whose Claude Code mod checks each queued Enter (ctrl+x enter in one write, whose submit says wait) against
    send.json, as the link mod does, and files `verdict` on it (None: files none), or TOO_LATE past send.json's
    expiry; a plain Enter it never checks. `seen` holds each stroke with the text send.json expected as the stroke
    arrived."""

    def __init__(self, session_id, typed, folder, verdict):
        super().__init__(session_id, typed)
        self.folder, self.verdict, self.seen = folder, verdict, []

    async def async_send_text(self, text, suppress_broadcast=False):
        send = self.folder / "send.json"
        expected = json.loads(send.read_text()) if send.exists() else None
        self.seen.append((text, expected and expected["typed"]))
        await super().async_send_text(text, suppress_broadcast)
        if text == QUEUED_ENTER and expected is not None and self.verdict is not None:
            verdict = {"nonce": expected["nonce"], **(TOO_LATE if expected["expires"] < time.time() else self.verdict)}
            (self.folder / f"sent-{expected['nonce']}.json").write_text(json.dumps(verdict))


def check_marker(folder, age):
    """The mod's word that it checks the panel's prompts, `checks-sends`, written `age` seconds ago (None: never). A
    marker the mod's tick keeps fresh is dated ahead (KEPT_FRESH), so it stays fresh however slowly the test runs."""
    marker = folder / "checks-sends"
    marker.unlink(missing_ok=True)
    if age is not None:
        marker.write_text(folder.name)
        written = time.time() - age
        os.utime(marker, (written, written))


KEPT_FRESH = -60


def checking_session(bridge, session_id, draft, photos, verdict):
    """A Claude session whose mod checks the panel's prompts, its draft.json and photo-box.json as given -> its folder
    and its pane."""
    folder = claude_session(bridge, session_id, report=json.dumps({"draft": draft}))
    check_marker(folder, KEPT_FRESH)
    (folder / "photo-box.json").write_text(json.dumps({"photos": photos}))
    pane = CheckingPane(session_id, bridge.app.panes[session_id].typed, folder, verdict)
    bridge.app.panes[session_id] = pane
    return folder, pane


async def prompt(app, session_id, text):
    body = json.dumps({"session_id": session_id, "verb": "prompt", "text": text}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    return status, json.loads(reply)


def names(folder):
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.asyncio
@pytest.mark.parametrize("draft, photos, text, seen", [
    (True, True, "what is\nthis?\n", [("what is\nthis?", "what is\nthis?"), (QUEUED_ENTER, "what is\nthis?")]),
    (True, True, "\n", [(QUEUED_ENTER, "")]),
    (False, False, "continue\n", [("continue", "continue"), (QUEUED_ENTER, "continue")]),
    (True, True, "!look\n", [("!look", "!look"), (QUEUED_ENTER, "!look")]),
], ids=["a reply after a photo", "the camera's Send after a photo", "a prompt into an empty box",
        "a reply that starts with ! after a photo"])
async def test_a_prompt_the_mod_checks_is_typed_once_send_json_holds_it_and_answered_by_its_verdict(
        tmp_path, draft, photos, text, seen):
    app, bridge, _ = daemon(tmp_path)
    folder, pane = checking_session(bridge, "idle", draft, photos, {"sent": True})
    assert await prompt(app, "idle", text) == (200, {"ok": True})
    assert pane.seen == seen
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready"]


@pytest.mark.asyncio
async def test_a_prompt_the_mod_drops_is_held_as_unsent_text_and_brings_the_pane_forward(tmp_path, capsys):
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    folder, _ = checking_session(bridge, "idle", True, True, PHOTO_BOX_DROPPED)
    assert await prompt(app, "idle", "what is this?\n") == DROPPED_HELD
    assert typed == [("idle", "what is this?"), ("idle", QUEUED_ENTER)]
    assert_draft_focus(bridge, "idle")
    nonce = json.loads((folder / "send.json").read_text())["nonce"]
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready", "send.json", f"sent-{nonce}.json"]
    assert capsys.readouterr().out.splitlines() == [
        "sidebar: prompt dropped idle Not sent: the prompt holds text the panel did not type"]


@pytest.mark.asyncio
async def test_a_dropped_checked_prompt_says_how_many_strokes_went_in(tmp_path):
    _, bridge, typed = daemon(tmp_path)
    checking_session(bridge, "idle", True, True, PHOTO_BOX_DROPPED)
    refusal = await bridge.act("idle", "prompt", "what is this?\n", sidebar.FROM_MAC)
    assert (refusal.code, refusal.typed) == ("draft", 2)


@pytest.mark.asyncio
async def test_a_prompt_whose_verdict_never_lands_is_unanswered_at_its_bound_and_send_json_left_to_expire(
        tmp_path, monkeypatch):
    monkeypatch.setattr(sidebar, "SEND_SECONDS", 0.3)
    app, bridge, typed = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", True, True, None)
    assert await prompt(app, "idle", "what is this?\n") == (409, {
        "error": "the session's mod did not say within 0.3 s whether Claude Code took the prompt; look at the pane",
        "code": "unanswered", "typed": 2})
    assert typed == [("idle", "what is this?"), ("idle", QUEUED_ENTER)]
    send = json.loads((folder / "send.json").read_text())
    assert (send["typed"], time.time() < send["expires"]) == ("what is this?", True)
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready", "send.json"]


@pytest.mark.asyncio
async def test_a_verdict_that_lands_past_its_bound_is_gone_once_the_next_prompt_writes_send_json(tmp_path, monkeypatch):
    monkeypatch.setattr(sidebar, "SEND_SECONDS", 0.3)
    app, bridge, _ = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", True, True, None)
    unanswered = (409, {
        "error": "the session's mod did not say within 0.3 s whether Claude Code took the prompt; look at the pane",
        "code": "unanswered", "typed": 2})
    assert await prompt(app, "idle", "first\n") == unanswered
    late = json.loads((folder / "send.json").read_text())["nonce"]
    (folder / f"sent-{late}.json").write_text(json.dumps({"nonce": late, "sent": True}))
    assert await prompt(app, "idle", "second\n") == unanswered
    assert json.loads((folder / "send.json").read_text())["typed"] == "second"
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready", "send.json"]


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, draft, photos, verb, text", [
    ("idle", True, False, "prompt", "what is this?\n"),
    ("asking", True, True, "answer", pick(2)),
    ("asking", True, True, "send", "\n"),
    ("idle", True, True, "prompt", "/compact\n"),
], ids=["a prompt into unsent text", "an answer into a box of photos", "raw keys into a box of photos",
        "a slash command into a box of photos"])
async def test_keys_the_mod_cannot_check_are_held_before_any_is_typed(tmp_path, session_id, draft, photos, verb, text):
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    folder, _ = checking_session(bridge, session_id, draft, photos, {"sent": True})
    body = json.dumps({"session_id": session_id, "verb": verb, "text": text}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    assert (status, json.loads(reply)) == DRAFT_HELD
    assert typed == []
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text, seen", [
    ("\n", [("\r", None)]),
    ("/compact\n", [("/compact", None), ("\r", None)]),
    ("!echo hi\n", [("!echo hi", None), ("\r", None)]),
], ids=["a lone Enter into an empty box", "a slash command into an empty box", "a shell command into an empty box"])
async def test_a_prompt_no_submit_check_can_follow_is_typed_with_no_send_json(tmp_path, text, seen):
    app, bridge, _ = daemon(tmp_path)
    folder, pane = checking_session(bridge, "idle", False, False, None)
    assert await prompt(app, "idle", text) == (200, {"ok": True})
    assert pane.seen == seen
    assert "send.json" not in names(folder)


@pytest.mark.asyncio
@pytest.mark.parametrize("text, seen", [
    ("a\tb\n", [("a b", "a b"), (QUEUED_ENTER, "a b")]),
    ("x\ry\n", [("x\ny", "x\ny"), (QUEUED_ENTER, "x\ny")]),
    ("text\r\n", [("text", "text"), (QUEUED_ENTER, "text")]),
], ids=["a tab", "a carriage return inside", "a carriage return before the last newline"])
async def test_a_claude_prompt_types_a_tab_as_a_space_and_a_carriage_return_as_a_line_break(tmp_path, text, seen):
    """Claude Code drops a typed tab and takes a typed carriage return for Enter, which would submit the text before it
    unchecked: send.json and the pane get the same text, a tab a space and a carriage return a line break, and one
    Enter ends it."""
    app, bridge, _ = daemon(tmp_path)
    _, pane = checking_session(bridge, "idle", False, False, {"sent": True})
    assert await prompt(app, "idle", text) == (200, {"ok": True})
    assert pane.seen == seen


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, verb, text, keys", [
    ("codex", "prompt", "a\tb\rc\n", ["a\tb\rc", "\r"]),
    ("asking", "send", "\t", ["\t"]),
], ids=["a prompt into a Codex row", "keys sent to a Claude prompt"])
async def test_keys_typed_anywhere_but_into_a_claude_prompt_keep_their_tabs_and_carriage_returns(
        tmp_path, session_id, verb, text, keys):
    latest = frame()
    latest["groups"][0]["rows"].append(row("codex", "idle", provider="openai"))
    app, bridge, typed = daemon(tmp_path, latest=latest)
    body = json.dumps({"session_id": session_id, "verb": verb, "text": text}).encode()
    status, _ = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    await until(lambda: len(typed) == len(keys))
    assert (status, typed) == (200, [(session_id, key) for key in keys])


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, verb", [("idle", "prompt"), ("codex", "prompt"), ("asking", "send"), ("gated", "send")],
                         ids=["a prompt into a Claude card whose mod checks none", "a prompt into a Codex card",
                              "keys sent to a waiting Claude card", "keys sent to a Codex card"])
async def test_keys_tmux_refuses_are_answered_409_with_its_reason(tmp_path, monkeypatch, session_id, verb):
    """A tmux client in front that no tmux server of this user's lists, so nothing says what its synchronize-panes is."""
    monkeypatch.setattr(sidebar, "TMUX_PATHS", ("/bin/sh",))  # never run: the folder holds no socket to ask at
    monkeypatch.setenv("TMUX_TMPDIR", str(tmp_path))
    os.mkdir(sidebar.tmux_socket_folder())
    latest = frame()
    latest["groups"][0]["rows"].append(row("codex", "idle", provider="openai"))
    app, bridge, typed = daemon(tmp_path, latest=latest)
    bridge.rows = [{"session_id": session_id, "tmux_seat": sidebar.TmuxClient("/dev/ttys999")}]
    body = json.dumps({"session_id": session_id, "verb": verb, "text": "next\n"}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    assert (status, json.loads(reply)) == (409, {
        "error": "tmux's synchronize-panes could not be read: no tmux server of yours lists a client on /dev/ttys999",
        "code": "tmux_unread", "typed": 0})
    assert typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, verb", [("idle", "prompt"), ("asking", "send")])
async def test_keys_cut_short_by_a_phones_lost_admission_are_refused_with_the_keys_that_landed(tmp_path, session_id, verb):
    _, bridge, typed = daemon(tmp_path)
    phone = Mock(spec=sidebar.FromGateway)
    phone.admits.side_effect = lambda: typed == []
    assert await bridge.act(session_id, verb, "next\n", phone) == sidebar.AnswerRefused(
        "access_changed", "phone access changed", 1)
    assert typed == [(session_id, "next")]


@pytest.mark.asyncio
@pytest.mark.parametrize("session_id, verb", [("idle", "prompt"), ("codex", "prompt"), ("asking", "send"), ("gated", "send")],
                         ids=["a prompt into a Claude card whose mod checks none", "a prompt into a Codex card",
                              "keys sent to a waiting Claude card", "keys sent to a Codex card"])
async def test_a_pane_iterm2_loses_before_the_enter_is_answered_409_with_the_keys_that_landed(tmp_path, session_id, verb):
    latest = frame()
    latest["groups"][0]["rows"].append(row("codex", "idle", provider="openai"))
    app, bridge, typed = daemon(tmp_path, latest=latest)
    bridge.app.panes[session_id].connection.statuses = [OK, SESSION_NOT_FOUND]
    body = json.dumps({"session_id": session_id, "verb": verb, "text": "next\n"}).encode()
    status, reply = await asyncio.wait_for(request(app, f"/action?token={TOKEN}", body=body), 10)
    assert (status, json.loads(reply)) == (409, {
        "error": "only 1 of 2 keys were typed: iTerm2 answered SESSION_NOT_FOUND", "code": "iterm2_refused", "typed": 1})
    assert typed == [(session_id, "next")]


@pytest.mark.asyncio
async def test_a_prompt_iterm2_never_answers_frees_the_pane_for_the_next(tmp_path, monkeypatch):
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 0.2)
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.4)
    app, bridge, typed = daemon(tmp_path)
    connection = bridge.app.panes["idle"].connection
    connection.held = asyncio.Event()
    assert await prompt(app, "idle", "\n") == (504, {"error": "the prompt was still being typed after 0.2 s"})
    connection.held = None
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 5)
    assert await prompt(app, "idle", "next\n") == (200, {"ok": True})
    assert typed == [("idle", "\r"), ("idle", "next"), ("idle", "\r")]


LEFT_HELD = (409, {"error": "an earlier prompt was cut off and may still be in the box: look at the pane, then send again",
                   "code": "draft", "typed": 0})


def with_unreported_row(provider="openai"):
    """The frame with a card at its prompt of an agent no mod reports for, "unreported"."""
    latest = frame()
    latest["groups"][0]["rows"].append(row("unreported", "idle", provider=provider))
    return latest


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openai", "omp", "claude"])
async def test_the_prompt_after_one_cut_off_before_its_enter_is_refused_once(tmp_path, provider):
    """The first prompt's text stays in a box nothing reports: the refusal brings the pane forward for you to look, and
    the prompt sent again after it goes in."""
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row(provider))
    record_focus(bridge)
    await cut_off(app, bridge, "unreported")
    assert await prompt(app, "unreported", "second\n") == LEFT_HELD
    assert typed == [("unreported", "first")]
    await asyncio.sleep(0)
    assert_draft_focus(bridge, "unreported")
    assert await prompt(app, "unreported", "second\n") == (200, {"ok": True})
    assert await prompt(app, "unreported", "third\n") == (200, {"ok": True})
    assert [key for _, key in typed] == ["first", "second", "\r", "third", "\r"]


@pytest.mark.asyncio
@pytest.mark.parametrize("cut", ["its text unanswered", "its Enter unanswered", "cancelled before its Enter"])
async def test_a_prompt_whose_text_may_be_in_the_box_holds_the_next(tmp_path, monkeypatch, cut):
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.2)
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    pane = bridge.app.panes["unreported"]
    recorded, silent = pane.async_send_text, "\r" if cut == "its Enter unanswered" else "first"

    async def silent_from(text):
        await recorded(text)
        if text == silent:
            pane.connection.held = asyncio.Event()

    pane.async_send_text = silent_from
    typing = asyncio.ensure_future(bridge.act("unreported", "prompt", "first\n", sidebar.FROM_MAC))
    if cut == "cancelled before its Enter":
        await until(lambda: typed)
        typing.cancel()
    await asyncio.gather(typing, return_exceptions=True)
    pane.connection.held, pane.async_send_text = None, recorded
    assert await prompt(app, "unreported", "second\n") == LEFT_HELD
    assert [key for _, key in typed] == ["first"] + (["\r"] if cut == "its Enter unanswered" else [])


async def cut_off(app, bridge, session_id):
    """Types "first" into the card's box and loses its Enter."""
    bridge.app.panes[session_id].connection.statuses = [OK, SESSION_NOT_FOUND]
    assert (await prompt(app, session_id, "first\n"))[0] == 409


@pytest.mark.asyncio
async def test_a_prompt_cut_off_with_no_key_typed_holds_nothing(tmp_path):
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    bridge.app.panes["unreported"].connection.statuses = [SESSION_NOT_FOUND]
    assert (await prompt(app, "unreported", "first\n"))[0] == 409
    assert await prompt(app, "unreported", "second\n") == (200, {"ok": True})
    assert [key for _, key in typed] == ["second", "\r"]


@pytest.mark.asyncio
async def test_a_lone_enter_sends_the_text_a_cut_prompt_left_and_frees_the_box(tmp_path):
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    await cut_off(app, bridge, "unreported")
    assert await prompt(app, "unreported", "\n") == (200, {"ok": True})
    assert await prompt(app, "unreported", "second\n") == (200, {"ok": True})
    assert [key for _, key in typed] == ["first", "\r", "second", "\r"]


@pytest.mark.asyncio
async def test_an_enter_that_answers_a_question_leaves_the_text_of_a_cut_off_prompt_held(tmp_path):
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    await cut_off(app, bridge, "unreported")
    card = sidebar.find_row(bridge.latest, "unreported")
    card["state"] = "blocked"
    assert await send(app, "unreported", "\n") == (200, {"ok": True})
    card["state"] = "idle"
    assert await prompt(app, "unreported", "second\n") == LEFT_HELD
    assert [key for _, key in typed] == ["first", "\r"]


@pytest.mark.asyncio
async def test_a_phone_that_is_gone_does_not_spend_the_refusal(tmp_path):
    """It loses its admission while its prompt waits for the pane, so it never hears why; the next to ask does."""
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    await cut_off(app, bridge, "unreported")
    phone = Mock(spec=sidebar.FromGateway)
    phone.admits.side_effect = [True, False]
    assert await bridge.act("unreported", "prompt", "second\n", phone) is sidebar.LEFT_HELD
    assert await prompt(app, "unreported", "second\n") == LEFT_HELD
    assert typed == [("unreported", "first")]


@pytest.mark.asyncio
async def test_a_report_older_than_the_cut_does_not_let_the_next_prompt_join_it(tmp_path):
    """The mod files draft.json a moment after the box changes, so right after the cut it still says empty."""
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    claude_session(bridge, "idle", report='{"draft": false}')
    await cut_off(app, bridge, "idle")
    assert await prompt(app, "idle", "second\n") == LEFT_HELD
    assert await prompt(app, "idle", "second\n") == (200, {"ok": True})
    assert [key for _, key in typed] == ["first", "second", "\r"]


@pytest.mark.asyncio
async def test_a_prompt_whose_reply_came_too_late_does_not_spend_the_refusal(tmp_path, monkeypatch):
    """It waited for the pane behind the one iTerm2 never answered, and its route said 504 before its turn came."""
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 0.2)
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.6)
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    connection = bridge.app.panes["unreported"].connection
    connection.held = asyncio.Event()
    late = (504, {"error": "the prompt was still being typed after 0.2 s"})
    assert await asyncio.gather(prompt(app, "unreported", "first\n"), prompt(app, "unreported", "second\n")) == [late, late]
    await until(lambda: bridge.activate.await_count)  # the second was refused, and brought the pane forward
    connection.held = None
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 5)
    assert await prompt(app, "unreported", "third\n") == LEFT_HELD
    assert typed == [("unreported", "first")]


@pytest.mark.asyncio
async def test_a_refusal_just_before_the_routes_bound_is_not_spent(tmp_path, monkeypatch):
    """The route's wait starts before the daemon's own clock for the prompt, so near its bound the reply may be a 504."""
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 1.5)
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 1)
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    connection = bridge.app.panes["unreported"].connection
    connection.held = asyncio.Event()
    await asyncio.gather(prompt(app, "unreported", "first\n"), prompt(app, "unreported", "second\n"))
    await until(lambda: bridge.activate.await_count)  # the second was refused, and brought the pane forward
    connection.held = None
    monkeypatch.setattr(sidebar, "ANSWER_SECONDS", 5)
    assert await prompt(app, "unreported", "third\n") == LEFT_HELD
    assert typed == [("unreported", "first")]


@pytest.mark.asyncio
async def test_keys_sent_to_a_question_that_closes_before_they_are_typed_hold_the_next_prompt(tmp_path, monkeypatch):
    """You answer it while the daemon asks tmux, so the keys go into the box and are cut off there."""
    app, bridge, typed = daemon(tmp_path, latest=with_unreported_row())
    record_focus(bridge)
    card = sidebar.find_row(bridge.latest, "unreported")
    card["state"] = "blocked"

    async def answered_meanwhile(session_id):
        card["state"] = "idle"

    monkeypatch.setattr(bridge, "tmux_refusal", answered_meanwhile)
    bridge.app.panes["unreported"].connection.statuses = [OK, SESSION_NOT_FOUND]
    assert (await send(app, "unreported", "4blue\n"))[0] == 409
    assert await prompt(app, "unreported", "second\n") == LEFT_HELD
    assert typed == [("unreported", "4blue")]


@pytest.mark.asyncio
async def test_a_prompt_the_mod_says_went_in_holds_nothing_though_iterm2_never_answered_its_enter(tmp_path, monkeypatch):
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.3)
    app, bridge, typed = daemon(tmp_path)
    folder, pane = checking_session(bridge, "idle", False, False, {"sent": True})
    recorded = pane.async_send_text

    async def unanswered_enter(text):
        await recorded(text)
        if text == QUEUED_ENTER:
            pane.connection.held = asyncio.Event()

    pane.async_send_text = unanswered_enter
    assert await prompt(app, "idle", "first\n") == (200, {"ok": True})
    pane.async_send_text, pane.connection.held = recorded, None
    (folder / "ready").unlink()
    assert await prompt(app, "idle", "second\n") == (200, {"ok": True})
    assert [key for _, key in typed] == ["first", QUEUED_ENTER, "second", "\r"]


@pytest.mark.asyncio
@pytest.mark.parametrize("marker_age", [None, 4], ids=["no check marker", "a check marker 4 s old"])
async def test_a_mod_that_no_longer_says_it_checks_is_read_by_draft_json_alone(tmp_path, marker_age):
    """photo-box.json still says photos alone, as a mod rolled back to one without the check leaves it; only a fresh
    marker lets a prompt in after the photos."""
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    folder, pane = checking_session(bridge, "idle", True, True, {"sent": True})
    check_marker(folder, marker_age)
    assert await prompt(app, "idle", "what is this?\n") == DRAFT_HELD
    assert typed == []
    (folder / "draft.json").write_text('{"draft": false}')
    assert await prompt(app, "idle", "continue\n") == (200, {"ok": True})
    (folder / "draft.json").write_text('{"draft": true}')
    check_marker(folder, KEPT_FRESH)
    assert await prompt(app, "idle", "what is this?\n") == (200, {"ok": True})
    assert pane.seen == [("continue", None), ("\r", None), ("what is this?", "what is this?"), (QUEUED_ENTER, "what is this?")]


@pytest.mark.asyncio
@pytest.mark.parametrize("part", [0, 8], ids=["an empty check marker", "a check marker holding part of the session id"])
async def test_a_check_marker_read_part_written_holds_a_box_of_photos(tmp_path, part):
    """The mod rewrites checks-sends in place each second, so a read can find it empty or part written: it then names
    no session, and the box is read by draft.json alone, phone photos held as unsent text with nothing typed."""
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    folder, _ = checking_session(bridge, "idle", True, True, {"sent": True})
    (folder / "checks-sends").write_text(folder.name[:part])
    assert await prompt(app, "idle", "what is this?\n") == DRAFT_HELD
    assert typed == []


@pytest.mark.asyncio
@pytest.mark.parametrize("verb, text, seen", [
    ("prompt", "second\n", [("second", "second"), (QUEUED_ENTER, "second")]),
    ("send", "y", [("y", None)]),
], ids=["a second prompt", "keys sent to the prompt"])
async def test_a_prompt_and_what_follows_it_into_one_pane_are_typed_one_after_the_other(tmp_path, verb, text, seen):
    """What follows a prompt waits for the verdict on it, so it reads the box the prompt left."""
    _, bridge, typed = daemon(tmp_path)
    _, pane = checking_session(bridge, "idle", True, True, {"sent": True})
    replies = await asyncio.wait_for(asyncio.gather(
        bridge.act("idle", "prompt", "first\n", sidebar.FROM_MAC),
        bridge.act("idle", verb, text, sidebar.FROM_MAC)), 10)
    assert replies == [None, None]
    assert pane.seen == [("first", "first"), (QUEUED_ENTER, "first"), *seen]

class AsksAfterEnter(CheckingPane):
    """A checking pane whose session starts waiting on you once a prompt's Enter is in. The Enter goes out once
    `before_enter`, when set, returns."""

    def __init__(self, session_id, typed, folder, bridge):
        super().__init__(session_id, typed, folder, {"sent": True})
        self.bridge = bridge
        self.before_enter = None

    async def async_send_text(self, text, suppress_broadcast=False):
        if text == QUEUED_ENTER and self.before_enter is not None:
            await self.before_enter()
        await super().async_send_text(text, suppress_broadcast)
        if text == QUEUED_ENTER:
            row = sidebar.find_row(self.bridge.latest, self.session_id)
            row.update(state="blocked", question=ASKED)


@pytest.mark.asyncio
async def test_a_prompt_queued_behind_another_is_checked_against_the_session_as_it_stands_when_typed(tmp_path):
    """The second prompt reaches the daemon while the first types, and waits for the pane; the first leaves the session
    waiting on you, so the second types nothing and its reply says why."""
    app, bridge, typed = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", False, False, {"sent": True})
    pane = AsksAfterEnter("idle", typed, folder, bridge)
    bridge.app.panes["idle"] = pane
    acting, asked = app.action_fn, []

    def recording(session_id, verb, text, asker):
        asked.append(text)
        return acting(session_id, verb, text, asker)

    app.action_fn = recording
    pane.before_enter = lambda: until(lambda: asked == ["first\n", "second\n"])
    first = asyncio.ensure_future(prompt(app, "idle", "first\n"))
    await until(lambda: typed)
    second = await prompt(app, "idle", "second\n")
    assert (await first, second) == (
        (200, {"ok": True}), (409, {"error": "it is waiting on you", "code": "takes_no_prompt", "typed": 0}))
    assert typed == [("idle", "first"), ("idle", QUEUED_ENTER)]


@pytest.mark.asyncio
async def test_a_prompt_whose_session_starts_waiting_on_you_before_the_daemon_acts_on_it_types_nothing_and_says_why(
        tmp_path, capsys):
    """The route's check passes, then the session starts waiting on you before the daemon acts on the prompt, as when
    a rebuild lands in between: the daemon checks again, types nothing, and the reply says why."""
    app, bridge, typed = daemon(tmp_path)
    acting = app.action_fn

    def asking_first(session_id, verb, text, asker):
        sidebar.find_row(bridge.latest, session_id).update(state="blocked", question=ASKED)
        return acting(session_id, verb, text, asker)

    app.action_fn = asking_first
    assert await prompt(app, "idle", "continue\n") == (
        409, {"error": "it is waiting on you", "code": "takes_no_prompt", "typed": 0})
    assert typed == []
    assert capsys.readouterr() == ("sidebar: prompt refused idle it is waiting on you\n", "")


class LateEnterPane(CheckingPane):
    """A checking pane in which your own ctrl+x enter submits the box between the prompt's text and the panel's Enter:
    the mod drops it, the box holding your text too, and files not sent, and Claude Code passes the panel's Enter to
    the mod only once the daemon has read that verdict (take_enter)."""

    def __init__(self, session_id, typed, folder):
        super().__init__(session_id, typed, folder, PHOTO_BOX_DROPPED)
        self.enter = None

    async def async_send_text(self, text, suppress_broadcast=False):
        if text == QUEUED_ENTER:
            self.enter = text
            return
        await super().async_send_text(text, suppress_broadcast)
        nonce = json.loads((self.folder / "send.json").read_text())["nonce"]
        (self.folder / f"sent-{nonce}.json").write_text(json.dumps({"nonce": nonce, **PHOTO_BOX_DROPPED}))

    async def take_enter(self):
        await super().async_send_text(self.enter)


@pytest.mark.asyncio
async def test_a_not_sent_verdict_before_the_panels_enter_leaves_send_json_to_check_that_enter(tmp_path):
    """A verdict that says not sent may be on your own ctrl+x enter while the panel's is still on its way, so the
    prompt is held and send.json stays: the panel's Enter that reaches the mod after it is checked, not let in with
    your text."""
    app, bridge, typed = daemon(tmp_path)
    record_focus(bridge)
    folder, _ = checking_session(bridge, "idle", True, True, PHOTO_BOX_DROPPED)
    pane = LateEnterPane("idle", typed, folder)
    bridge.app.panes["idle"] = pane
    assert await prompt(app, "idle", "what is this?\n") == DROPPED_HELD
    await pane.take_enter()
    assert pane.seen == [("what is this?", "what is this?"), (QUEUED_ENTER, "what is this?")]


@pytest.mark.asyncio
async def test_a_prompt_stopped_before_its_enter_takes_send_json_back(tmp_path):
    """No Enter of the prompt is in the pane, so none can reach the mod unjudged: send.json goes."""
    _, bridge, typed = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", True, True, {"sent": True})
    phone = Mock(spec=sidebar.FromGateway)
    phone.admits.side_effect = lambda: typed == []
    assert await bridge.act("idle", "prompt", "what is this?\n", phone) == sidebar.AnswerRefused(
        "access_changed", "phone access changed", 1)
    assert typed == [("idle", "what is this?")]
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready"]


class FailingPane(CheckingPane):
    """A checking pane whose connection to iTerm2 drops as the Enter goes out, so typing raises."""

    async def async_send_text(self, text, suppress_broadcast=False):
        if text == QUEUED_ENTER:
            raise ConnectionError("iTerm2's connection closed")
        await super().async_send_text(text, suppress_broadcast)


@pytest.mark.asyncio
async def test_send_json_is_left_when_typing_the_prompt_raises(tmp_path, capsys):
    app, bridge, typed = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", True, True, {"sent": True})
    bridge.app.panes["idle"] = FailingPane("idle", typed, folder, {"sent": True})
    assert await prompt(app, "idle", "what is this?\n") == (
        500, {"error": "typing the prompt failed: iTerm2's connection closed; look at the pane"})
    assert typed == [("idle", "what is this?")]
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready", "send.json"]
    assert capsys.readouterr().out.splitlines() == ["sidebar: prompt failed: ConnectionError(\"iTerm2's connection closed\")"]


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict, answered, left", [
    ({"sent": True}, (200, {"ok": True}), []),
    (None, (409, {"error": "the session's mod did not say within 0.3 s whether Claude Code took the prompt; look at the pane",
                  "code": "unanswered", "typed": 2}), ["send.json"]),
], ids=["the mod takes the Enter", "no verdict lands"])
async def test_an_enter_iterm2_does_not_answer_is_judged_by_the_mods_verdict(tmp_path, monkeypatch, verdict, answered, left):
    """The Enter may be in the pane, so send.json stays for the mod to check it by, and the mod says what became of it."""
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.3)
    monkeypatch.setattr(sidebar, "SEND_SECONDS", 0.3)
    app, bridge, typed = daemon(tmp_path)
    folder, pane = checking_session(bridge, "idle", True, True, verdict)
    recorded = pane.async_send_text

    async def unanswered_enter(text):
        await recorded(text)
        if text == QUEUED_ENTER:
            pane.connection.held = asyncio.Event()

    pane.async_send_text = unanswered_enter
    assert await prompt(app, "idle", "what is this?\n") == answered
    assert typed == [("idle", "what is this?"), ("idle", QUEUED_ENTER)]
    assert names(folder) == ["checks-sends", "draft.json", "photo-box.json", "ready", *left]


class SlowPane(CheckingPane):
    """A checking pane that takes half a second over each write before the Enter, as a busy Mac may."""

    async def async_send_text(self, text, suppress_broadcast=False):
        if text != QUEUED_ENTER:
            await asyncio.sleep(0.5)
        await super().async_send_text(text, suppress_broadcast)


@pytest.mark.asyncio
async def test_a_prompt_typed_slower_than_its_verdict_wait_still_goes_in(tmp_path, monkeypatch):
    """The wait for the verdict starts at the Enter, and the mod takes the Enter until the route has answered, so slow
    typing makes the prompt neither unanswered nor too late."""
    monkeypatch.setattr(sidebar, "SEND_SECONDS", 0.3)
    app, bridge, typed = daemon(tmp_path)
    folder, _ = checking_session(bridge, "idle", True, True, {"sent": True})
    bridge.app.panes["idle"] = SlowPane("idle", typed, folder, {"sent": True})
    assert await prompt(app, "idle", "what is this?\n") == (200, {"ok": True})
    assert typed == [("idle", "what is this?"), ("idle", QUEUED_ENTER)]
