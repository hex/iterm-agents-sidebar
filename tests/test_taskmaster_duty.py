# ABOUTME: Drives a waiting question through the panel's own rebuild, a stand-in model and the pane's keys.
# ABOUTME: Reads what the owner and the agent are left with: the keys, the marker, the record and the frame.
"""Ways the taskmaster's answers can go wrong, and the test for each:
- a question is answered with another option, or without the marker, the record line, the snapshot or the card's line
  that say so;
- a set of several questions is answered, though the owner may have answered some of them in the terminal;
- a key goes in after the owner is back, after the question was answered or replaced, into a prompt that holds unsent
  text or may, past the limit in a row, with no recovery point, or after the taskmaster was switched off;
- a background task's wake counts as the owner, or the owner's prompt or answer does not;
- a question judged before a restart is put to the model again;
- a wait not over, a folder left to the owner or a subagent's question is answered all the same;
- with no wait, a question waits for the owner's absence or for the next rebuild all the same;
- a refused question leaves no word on why, or a question the owner answered leaves one;
- a key meant for the question lands in a permission prompt that stands beside it;
- a key the pane lost, or an answer of the owner's own, passes for the taskmaster's;
- an answer goes in that the record cannot hold, or one whose key broke off is typed again after a restart;
- a question that still stands is dropped because its card was a moment behind or went unread, or a damaged record of
  the hook's stops the panel's rebuilds meanwhile;
- an answer that lands is written down twice, or one given long after the key passes for the taskmaster's;
- the activity view misses a decision, files it under the wrong project, or offers a Go back that would be refused.
"""
import asyncio
import json
import os
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

import sidebar
import taskmaster
import taskmaster_duty
from gateway_peer import until
from iterm_fakes import TakesKeys
from test_emit_state import emit_state
from test_rebuild import no_status, one_session
from test_taskmaster import GOOD, executable, git, repo  # noqa: F401
from test_uninstall_route import request

PANE = "pane-1"
CONVERSATION = "conversation-1"
LONG = "Keep the parser and give it one more state for the comments that nest (Recommended)"


def asks(question, *labels, multi=False):
    return {"header": "Plan", "question": question, "multiSelect": multi,
            "options": [{"label": label, "description": "Details"} for label in labels]}


COLOUR = asks("Which colour?", "Red", "Blue (Recommended)")
PARSER = asks("Which parser?", LONG, "Write another one")


class Agent(TakesKeys):
    """A Claude Code session in an iTerm2 pane, as the panel meets it: the state its hook publishes, the document the
    hook keeps, its transcript, and the keys its pane takes."""
    session_id = PANE

    def __init__(self, folder, hook_state, status):
        self.folder, self.hook_state = folder, hook_state
        self.transcript = folder.parent / f"{CONVERSATION}.jsonl"
        self.transcript.write_text("")
        self.typed, self.brought_forward = [], 0
        #: Called with the pane's keys so far right after each one lands.
        self.on_key = lambda typed: None
        #: The question set the pane shows, by its tool call. A deaf pane loses every key.
        self.shown, self.deaf = None, False
        (status / f"{os.getpid()}.json").write_text(json.dumps({
            "session_id": CONVERSATION, "transcript_path": str(self.transcript),
            "workspace": {"project_dir": str(folder)}}))
        self.says("Start", kind="human", at=time.time() - 3600)
        self.publish("idle", {})

    def publish(self, state, asks, calls=(), **said):
        self.state = {"state": state, "pid": os.getpid(), "ts": time.time(), "session": CONVERSATION, **said}
        (self.hook_state / CONVERSATION).write_text(json.dumps({
            "gates": {tool: said.get("blocked_since", 0) for tool in asks}, "asks": asks, "tool_calls": dict(calls)}))

    def asks(self, tool, *questions, minutes=11, question_id="a" * 32, agent=None, call="AskUserQuestion"):
        """Raises the question set `minutes` ago, clipped for the card as the hook clips it and whole beside that.
        `call` names the tool the hook saw start under that id."""
        at = time.time() - minutes * 60
        shown = dict(emit_state.question_from({"tool_name": "AskUserQuestion",
                                               "tool_input": {"questions": list(questions)}}), id=question_id)
        whole = {"questions": list(questions), "transcript": str(self.transcript), "cwd": str(self.folder),
                 "tool": tool, "agent": agent, "at": at}
        self.shown = tool, questions
        self.publish("blocked", {tool: dict(shown, whole=whole)}, {tool: {"name": call}} if call else {},
                     question=shown, blocked_since=round(at))

    def asks_to_run(self, tool):
        """A subagent's command waits for permission too, beside whatever stands."""
        path = self.hook_state / CONVERSATION
        doc = json.loads(path.read_text())
        doc["gates"][tool], doc["asks"][tool] = time.time() - 900, {"tool": "Bash", "summary": "make", "id": "c" * 32}
        path.write_text(json.dumps(doc))

    def works(self):
        """The question is over and the turn goes on."""
        self.shown = None
        self.publish("working", {})

    def takes(self, key):
        """What Claude Code's picker does with a digit when it shows a lone question: the option is the answer."""
        tool, [asked] = self.shown
        self.answered(tool, {asked["question"]: asked["options"][int(key) - 1]["label"]})
        self.works()

    def says(self, text, kind, at=None):
        """A prompt line in the transcript, from the owner (`human`) or from a background task's end."""
        self.line({"type": "user", "origin": {"kind": kind}, "message": {"role": "user", "content": text}}, at)

    def answered(self, tool, answers, at=None):
        """The line an answered AskUserQuestion leaves, whoever gave the `answers`."""
        self.line({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tool, "content": ""}]},
            "toolUseResult": {"questions": [], "answers": answers, "annotations": {}}}, at)

    def line(self, row, at):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at or time.time())) + ".000Z"
        with self.transcript.open("a") as out:
            out.write(json.dumps({**row, "timestamp": stamp}, separators=(",", ":")) + "\n")

    async def async_get_variable(self, name):
        return {"user.claudeState": json.dumps(self.state), "path": str(self.folder)}.get(name)

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)
        self.on_key(self.typed)
        if self.shown and not self.deaf:
            self.takes(text)

    async def async_activate(self, **_):
        self.brought_forward += 1


class Model:
    """The stand-in for Claude: writes down each question it is asked and answers with the verdict set for it, held
    until `go` once a test holds it."""

    def __init__(self, folder):
        folder.mkdir()
        self.asked, self.verdicts, self.go = folder / "asked", folder / "verdicts", folder / "go"
        self.asked.write_text("")
        self.go.write_text("")
        self.says({})
        self.binary = executable(folder, f"""
case = json.load(sys.stdin)
with open({str(self.asked)!r}, "a") as out:
    out.write(json.dumps([sys.argv[3], case["question"]]) + "\\n")
while not os.path.exists({str(self.go)!r}):
    time.sleep(0.01)
verdict = json.load(open({str(self.verdicts)!r}))[case["question"]]
if verdict is None:
    sys.exit("the model is overloaded")
print(json.dumps({{"type": "result", "is_error": False, "result": json.dumps(verdict)}}))
""")

    def says(self, changes):
        """Sure of 86 and 91 percent, with `changes` by question; None fails the call."""
        verdicts = {"Which colour?": GOOD | {"pick": 2, "sure": 86, "reason": "The owner likes blue."},
                    "Which parser?": GOOD | {"pick": 1, "sure": 91, "reason": "It is the smaller change."}}
        self.verdicts.write_text(json.dumps(verdicts | changes))

    def questions(self):
        return [json.loads(line) for line in self.asked.read_text().splitlines()]


class Frames:
    def __init__(self):
        self.typed_shots, self.pushed = {}, []

    def broadcast(self, frame):
        self.pushed.append(json.loads(frame.decode().removeprefix("data: ")))


def daemon(agent, model):
    """The panel's daemon over the one pane, its settings and its record left from any daemon before it."""
    bridge = sidebar.Bridge(None, Frames())
    bridge.app = one_session(agent)
    bridge.app.get_session_by_id = {PANE: agent}.get
    bridge.status = sidebar.tabstatus.Writer(invoke=no_status)
    bridge.mac_presence = SimpleNamespace(away=lambda: True)
    bridge.duty.binary = model.binary
    return bridge


def box_holds_a_draft(desk, draft):
    """What the session's mod says of its prompt box."""
    (desk.bridge.links.root / CONVERSATION / "draft.json").write_text(json.dumps({"draft": draft}))


@pytest.fixture
def desk(tmp_path, monkeypatch, repo):  # noqa: F811
    """An agent in a repository with work not yet added, the taskmaster on, and the owner away."""
    monkeypatch.setattr(sidebar, "read_system",
                        lambda: (({}, {os.getpid(): 1789480000}, {}, {}), {}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    (repo / "draft").write_text("not added yet")
    sidebar.save_settings({"taskmaster": True, "sound": False, "notify": False, "tab_colour": False})
    agent = Agent(repo, sidebar.Path(sidebar.HOOK_STATE_DIR), sidebar.Path(sidebar.STATUS_DIR))
    model = Model(tmp_path / "model")
    desk = SimpleNamespace(agent=agent, model=model, bridge=daemon(agent, model), repo=repo)
    folder = desk.bridge.links.root / CONVERSATION
    folder.mkdir(parents=True)
    (folder / "ready").write_text(CONVERSATION)
    # No mod renews it here, and a run can outlast the minute it counts for.
    os.utime(folder / "ready", (time.time() + 3600,) * 2)
    box_holds_a_draft(desk, False)
    return desk


async def settled(bridge):
    """One rebuild, the question it takes up followed to its end, and the rebuild that shows what came of it."""
    await until(lambda: not bridge._rebuilding)
    await bridge.rebuild()
    if bridge.duty.task:
        await bridge.duty.task
    await until(lambda: not bridge._rebuilding)
    await bridge.rebuild()


def card(bridge):
    return sidebar.find_row(bridge.latest, PANE)


def marker(desk, tool):
    path = desk.bridge.links.root / CONVERSATION / f"taskmaster-{tool}.json"
    return json.loads(path.read_text()) if path.exists() else None


def record(desk):
    entries, unread = taskmaster.Record(sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl").entries(CONVERSATION)
    assert unread == 0
    return entries


@pytest.mark.asyncio
async def test_a_question_gets_the_recommended_answer_and_everything_that_says_so(desk):
    began = time.time()
    desk.agent.asks("toolu_1", PARSER)
    seen = []
    desk.agent.on_key = lambda typed: seen.append(marker(desk, "toolu_1")["state"])
    await settled(desk.bridge)
    assert desk.model.questions() == [["opus", "Which parser?"]]
    assert desk.agent.typed == ["1"]
    assert seen == ["typing"]
    left = marker(desk, "toolu_1")
    assert began <= left.pop("at") <= time.time()
    assert left == {"state": "typed", "sure": 91, "answers": {"Which parser?": LONG}}
    [entry] = record(desk)
    assert (entry.id, entry.session, entry.outcome, entry.questions) == ("toolu_1", CONVERSATION, "answered", [
        {"question": "Which parser?", "option": LONG, "sure": 91, "effect": "undoable",
         "reason": "It is the smaller change."}])
    assert git(desk.repo, "rev-parse", entry.snapshot.ref) == entry.snapshot.commit
    assert git(desk.repo, "show", entry.snapshot.commit + ":draft") == "not added yet"
    assert desk.bridge.latest["taskmaster"] == {"on": True, "wait": 10, "deciding": None}
    assert [frame["taskmaster"]["deciding"] for frame in desk.bridge.server.pushed].count(PANE) >= 1
    assert card(desk.bridge)["taskmaster"] == {"answers": [{"id": "toolu_1", "at": entry.at, "questions": [
        {"question": "Which parser?", "option": LONG, "sure": 91}], "reason": "It is the smaller change."}]}
    assert desk.agent.brought_forward == 0
    assert desk.bridge.duty.sets == {}


async def while_deciding(desk, event):
    """Runs `event` once the model has the first question, and lets it answer after the panel has seen what changed."""
    desk.model.go.unlink()
    await desk.bridge.rebuild()
    await until(lambda: desk.model.questions(), seconds=60)
    event()
    await until(lambda: not desk.bridge._rebuilding)
    await desk.bridge.rebuild()
    desk.model.go.write_text("")
    await settled(desk.bridge)


def no_repository(desk):
    desk.agent.folder = desk.repo.parent


async def left_untyped(desk, code, asked):
    """Nothing reached the pane, the card or the marker, and the record says only why, when anything."""
    assert desk.agent.typed == []
    assert desk.agent.brought_forward == 0
    assert marker(desk, "toolu_1") is None
    assert [(entry.id, entry.outcome, entry.code) for entry in record(desk)] == (
        [("toolu_1", "left", code)] if code else [])
    assert [question for _, question in desk.model.questions()] == asked
    assert "taskmaster" not in card(desk.bridge)
    assert desk.bridge.latest["taskmaster"]["deciding"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("arrange, questions, code, asked", [
    (lambda desk: None, (COLOUR, PARSER), "set", []),
    (lambda desk: box_holds_a_draft(desk, True), (COLOUR,), "draft", ["Which colour?"]),
    (lambda desk: (desk.bridge.links.root / CONVERSATION / "ready").unlink(), (COLOUR,), "box", []),
    (no_repository, (COLOUR,), "git", ["Which colour?"]),
    (lambda desk: desk.model.says({"Which parser?": None}), (PARSER,), "exit", ["Which parser?"]),
    (lambda desk: desk.model.says({"Which colour?": GOOD | {"pick": 2, "sure": 79}}), (COLOUR,), "unsure",
     ["Which colour?"]),
    (lambda desk: desk.agent.transcript.unlink(), (COLOUR,), "transcript", []),
    (lambda desk: None, (asks("Which files?", "All (Recommended)", "None", multi=True),), "multi", []),
    (lambda desk: None, (asks("What next?", "Push it (Recommended)", "Wait"),), "word", []),
    (lambda desk: None, (COLOUR | {"options": [COLOUR["options"][0], COLOUR["options"][1] | {
        "description": "Five lines, via a PR."}]},), "word", []),
], ids=["a set", "draft", "no word on the box", "no repository", "model fails", "unsure", "no transcript", "pick any",
        "owner's word", "owner's word in the description"])
async def test_a_question_that_is_not_the_taskmasters_is_left_with_the_reason_and_no_key(
        desk, arrange, questions, code, asked):
    arrange(desk)
    desk.agent.asks("toolu_1", *questions)
    await settled(desk.bridge)
    await left_untyped(desk, code, asked)


@pytest.mark.asyncio
@pytest.mark.parametrize("event, code", [
    (lambda desk: desk.agent.works(), None),
    (lambda desk: desk.agent.asks("toolu_2", COLOUR, minutes=0, question_id="b" * 32), None),
    (lambda desk: sidebar.save_settings({"taskmaster": False}), "off"),
    (lambda desk: sidebar.save_settings({"taskmaster_left": [str(desk.repo)]}), "folder"),
    (lambda desk: (desk.bridge.links.root / CONVERSATION / "ready").unlink(), "box"),
], ids=["answered", "replaced", "switched off", "folder left to the owner", "no word on the box any more"])
async def test_what_changes_while_the_model_decides_stops_the_answer(desk, event, code):
    desk.agent.asks("toolu_1", COLOUR)
    await while_deciding(desk, lambda: event(desk))
    await left_untyped(desk, code, ["Which colour?"])


@pytest.mark.asyncio
async def test_an_owner_who_answers_what_the_model_then_leaves_to_them_gets_no_line(desk):
    desk.model.says({"Which colour?": GOOD | {"pick": 2, "sure": 79}})
    desk.agent.asks("toolu_1", COLOUR)
    await while_deciding(desk, desk.agent.works)
    await left_untyped(desk, None, ["Which colour?"])


@pytest.mark.asyncio
async def test_a_question_whose_tab_comes_back_as_another_pane_is_answered_there(desk):
    comes_back(desk)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    await desk.bridge.duty.task
    desk.agent.session_id = "pane-2"
    desk.bridge.app.get_session_by_id = {"pane-2": desk.agent}.get
    desk.bridge.mac_presence.away = lambda: True
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]


@pytest.mark.asyncio
async def test_with_no_wait_a_question_is_answered_at_once_with_the_owner_at_the_mac(desk):
    sidebar.save_settings({"taskmaster_wait": 0})
    comes_back(desk)
    # The card's own time for the question is in whole seconds, so in this half of one it lies ahead of the clock.
    await until(lambda: 0.5 < time.time() % 1 < 0.6)
    desk.agent.asks("toolu_1", COLOUR, minutes=0)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert [entry.outcome for entry in record(desk)] == ["answered"]
    assert desk.bridge.latest["taskmaster"] == {"on": True, "wait": 0, "deciding": None}


@pytest.mark.asyncio
async def test_a_wait_set_while_the_model_decides_leaves_the_question_to_an_owner_at_the_mac(desk):
    sidebar.save_settings({"taskmaster_wait": 0})
    comes_back(desk)
    desk.agent.asks("toolu_1", COLOUR, minutes=0)
    await while_deciding(desk, lambda: sidebar.save_settings({"taskmaster_wait": 5}))
    await left_untyped(desk, None, ["Which colour?"])


@pytest.mark.asyncio
async def test_the_owners_return_right_before_the_key_types_nothing_and_their_next_absence_pays_no_second_verdict(desk):
    desk.agent.asks("toolu_1", COLOUR)
    desk.bridge.mac_presence.away = lambda: not git(desk.repo, "for-each-ref", "refs/agents-sidebar")
    await settled(desk.bridge)
    await left_untyped(desk, None, ["Which colour?"])
    desk.bridge.mac_presence.away = lambda: True
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert len(desk.model.questions()) == 1


@pytest.mark.asyncio
async def test_a_question_waits_while_a_permission_prompt_stands_beside_it(desk, monkeypatch):
    """The hook keeps an approved command's prompt open until the command ends, so it can be over in a while."""
    desk.agent.asks("toolu_1", COLOUR)
    await while_deciding(desk, lambda: desk.agent.asks_to_run("toolu_of_a_subagent"))
    await left_untyped(desk, None, ["Which colour?"])
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == []
    monkeypatch.setattr(taskmaster_duty, "LATER_SECONDS", 0)
    desk.bridge.duty.sets["a" * 32].later = 0
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert len(desk.model.questions()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["Blue (Recommended)", "Red"], ids=["the one typed", "another"])
async def test_an_answer_that_comes_after_the_wait_for_it_is_the_owners(desk, monkeypatch, answer):
    monkeypatch.setattr(taskmaster_duty, "CLOSE_SECONDS", 0)
    monkeypatch.setattr(taskmaster_duty, "IN_A_ROW", 1)
    desk.agent.deaf = True
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert [(entry.outcome, entry.code) for entry in record(desk)] == [("left", "unanswered")]
    desk.agent.answered("toolu_1", {"Which colour?": answer}, at=time.time() + 1)
    monkeypatch.setattr(taskmaster_duty, "CLOSE_SECONDS", 30)
    desk.agent.deaf = False
    desk.agent.asks("toolu_2", COLOUR, question_id="b" * 32)
    await settled(desk.bridge)
    assert {entry.id: (entry.outcome, entry.code) for entry in record(desk)} == {
        "toolu_1": ("left", "unanswered"), "toolu_2": ("answered", None)}
    assert desk.agent.typed == ["2", "2"]


@pytest.mark.asyncio
@pytest.mark.parametrize("closes, code", [
    (lambda agent: (agent.answered("toolu_1", {"Which colour?": "Red"}), agent.works()), "gone"),
    (lambda agent: agent.works(), "unanswered"),
    (lambda agent: (agent.hook_state / CONVERSATION).unlink(), "unanswered"),
], ids=["the owner picked another", "dismissed", "the session ended"])
async def test_a_question_that_closes_without_the_typed_answer_was_not_answered(desk, monkeypatch, closes, code):
    monkeypatch.setattr(taskmaster_duty, "CLOSE_SECONDS", 0.2)
    desk.agent.deaf = True
    desk.agent.on_key = lambda typed: closes(desk.agent)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert [(entry.id, entry.outcome, entry.code) for entry in record(desk)] == [("toolu_1", "left", code)]
    assert "taskmaster" not in card(desk.bridge)


@pytest.mark.asyncio
@pytest.mark.parametrize("bridged", [True, False], ids=["statusline bridge", "no statusline bridge"])
async def test_an_answer_the_panel_did_not_live_to_see_is_on_the_card_after_its_restart(desk, bridged):
    if not bridged:
        (sidebar.Path(sidebar.STATUS_DIR) / f"{os.getpid()}.json").unlink()
    desk.agent.deaf = True
    desk.agent.asks("toolu_1", COLOUR)
    await desk.bridge.rebuild()
    await until(lambda: desk.agent.typed, seconds=60)
    desk.bridge.duty.task.cancel()
    await until(lambda: desk.bridge.duty.task.done())
    assert [entry.outcome for entry in record(desk)] == ["typing"]
    at = round(time.time()) + 1
    desk.agent.answered("toolu_1", {"Which colour?": "Blue (Recommended)"}, at=at)
    desk.agent.works()
    again = daemon(desk.agent, desk.model)
    await settled(again)
    assert [(entry.outcome, entry.at) for entry in record(desk)] == [("answered", at)]
    assert [answer["id"] for answer in card(again)["taskmaster"]["answers"]] == ["toolu_1"]
    assert "Which colour?" in again.duty.go_back(PANE, "toolu_1")
    desk.agent.says("Go on", kind="human", at=at + 1)
    later = daemon(desk.agent, desk.model)
    await settled(later)
    assert "taskmaster" not in card(later)


@pytest.mark.asyncio
async def test_an_answer_long_after_a_panel_that_stopped_before_its_key_is_the_owners(desk):
    mark = desk.bridge.duty.mark

    async def stops(asked, gate, question, state):
        await mark(asked, gate, question, state)
        await asyncio.sleep(3600)

    desk.bridge.duty.mark = stops
    desk.agent.asks("toolu_1", COLOUR)
    await desk.bridge.rebuild()
    await until(lambda: marker(desk, "toolu_1"), seconds=60)
    desk.bridge.duty.task.cancel()
    await until(lambda: desk.bridge.duty.task.done())
    desk.agent.answered("toolu_1", {"Which colour?": "Blue (Recommended)"}, at=time.time() + 3600)
    desk.agent.works()
    again = daemon(desk.agent, desk.model)
    await settled(again)
    assert desk.agent.typed == []
    assert [entry.outcome for entry in record(desk)] == ["typing"]
    assert "taskmaster" not in card(again)


def comes_back(desk):
    desk.bridge.mac_presence.away = lambda: False


def another_prompt(desk):
    desk.agent.asks_to_run("toolu_of_a_subagent")


def card_unread(desk):
    """The last frame came from a moment in which the session's state could not be read."""
    card(desk.bridge).pop("question")


def session_unread(desk):
    desk.bridge.duty.cards.pop(PANE)


@pytest.mark.asyncio
@pytest.mark.parametrize("event", [comes_back, another_prompt, card_unread, session_unread])
async def test_a_question_stopped_right_before_its_first_key_says_so_and_is_taken_up_again(desk, monkeypatch, event):
    monkeypatch.setattr(taskmaster_duty, "LATER_SECONDS", 0)
    desk.agent.asks("toolu_1", COLOUR)
    append = desk.bridge.duty.record.append

    def appends(entry):
        append(entry)
        if entry.outcome == "typing":
            event(desk)

    desk.bridge.duty.record.append = appends
    await settled(desk.bridge)
    await left_untyped(desk, "later", ["Which colour?"])
    desk.bridge.duty.record.append = append
    desk.bridge.mac_presence.away = lambda: True
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert [(entry.id, entry.outcome) for entry in record(desk)] == [("toolu_1", "answered")]
    assert len(desk.model.questions()) == 1


@pytest.mark.asyncio
async def test_a_failure_right_before_the_first_key_is_said_and_no_answer_of_the_owners_counts_as_its_own(
        desk, monkeypatch):
    monkeypatch.setattr(taskmaster_duty, "IN_A_ROW", 1)
    find = desk.bridge.app.get_session_by_id

    def fails(pane):
        if marker(desk, "toolu_1"):
            raise ConnectionError("iTerm2 has gone")
        return find(pane)

    desk.bridge.app.get_session_by_id = fails
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    await left_untyped(desk, "failed", ["Which colour?"])
    desk.agent.answered("toolu_1", {"Which colour?": "Blue (Recommended)"})
    desk.agent.asks("toolu_2", COLOUR, question_id="b" * 32)
    await settled(desk.bridge)
    assert [(entry.id, entry.outcome) for entry in record(desk)] == [("toolu_1", "left"), ("toolu_2", "answered")]


@pytest.mark.asyncio
@pytest.mark.parametrize("hidden", ["another prompt is newer", "its state could not be read"])
async def test_a_judged_question_keeps_its_verdict_while_its_card_does_not_show_it(desk, hidden):
    desk.agent.asks("toolu_1", COLOUR)
    desk.bridge.mac_presence.away = lambda: not git(desk.repo, "for-each-ref", "refs/agents-sidebar")
    await settled(desk.bridge)
    shown = desk.agent.state
    desk.agent.state = dict(shown, question={"tool": "Bash", "summary": "make", "id": "c" * 32}) if (
        hidden == "another prompt is newer") else None
    await settled(desk.bridge)
    assert (sidebar.standing_question(card(desk.bridge)) or {}).get("id") != "a" * 32
    desk.agent.state = shown
    desk.bridge.mac_presence.away = lambda: True
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert len(desk.model.questions()) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("sure, typed, said", [
    (86, ["2"], ("answered", None)), (79, [], ("left", "unsure")),
], ids=["sure", "unsure"])
async def test_a_question_whose_card_is_a_moment_behind_as_the_verdict_comes_is_not_dropped(desk, sure, typed, said):
    """The prompt that covered it has just closed: its hook lists the question alone, and the card was not drawn since."""
    desk.model.says({"Which colour?": GOOD | {"pick": 2, "sure": sure}})
    desk.agent.asks("toolu_1", COLOUR)
    shown = desk.agent.state
    desk.model.go.unlink()
    await desk.bridge.rebuild()
    await until(lambda: desk.model.questions(), seconds=60)
    desk.agent.state = dict(shown, question={"tool": "Bash", "summary": "make", "id": "c" * 32})
    await until(lambda: not desk.bridge._rebuilding)
    await desk.bridge.rebuild()
    desk.agent.state = shown
    desk.model.go.write_text("")
    await desk.bridge.duty.task
    await settled(desk.bridge)
    assert desk.agent.typed == []
    desk.bridge.duty.sets["a" * 32].later = 0
    await settled(desk.bridge)
    assert desk.agent.typed == typed
    assert [(entry.outcome, entry.code) for entry in record(desk)] == [said]
    assert len(desk.model.questions()) == 1


def in_the_hooks_record(desk):
    desk.agent.works()


def in_the_transcript(desk):
    desk.agent.answered("toolu_1", {"Which colour?": "Blue (Recommended)"})


@pytest.mark.asyncio
@pytest.mark.parametrize("shows", [in_the_hooks_record, in_the_transcript])
async def test_an_owner_who_answers_right_before_the_key_gets_no_key_and_keeps_the_answer(desk, shows):
    """The card is drawn again only later, so it still shows the question."""
    append = desk.bridge.duty.record.append

    def appends(entry):
        append(entry)
        if entry.outcome == "typing":
            shows(desk)

    desk.bridge.duty.record.append = appends
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == []
    assert marker(desk, "toolu_1") is None
    assert [(entry.id, entry.outcome, entry.code) for entry in record(desk)] == [("toolu_1", "left", "gone")]
    assert "taskmaster" not in card(desk.bridge)


@pytest.mark.asyncio
async def test_an_owner_who_comes_back_between_a_digit_and_its_enter_gets_no_enter(desk):
    """Beside previews the digit only moves the cursor."""
    beside = asks("Which colour?", "Red", "Blue (Recommended)")
    for option in beside["options"]:
        option["preview"] = "A swatch"
    desk.agent.deaf = True
    desk.agent.on_key = lambda typed: comes_back(desk)
    desk.agent.asks("toolu_1", beside)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert marker(desk, "toolu_1")["state"] == "partial"
    assert [(entry.id, entry.outcome, entry.code) for entry in record(desk)] == [("toolu_1", "left", "back")]


@pytest.mark.asyncio
async def test_a_rebuild_while_the_answer_lands_does_not_write_it_down_too(desk):
    mark = desk.bridge.duty.mark

    async def marks(asked, gate, question, state):
        await mark(asked, gate, question, state)
        if state == "typed":
            await until(lambda: not desk.bridge._rebuilding)
            await desk.bridge.rebuild()

    desk.bridge.duty.mark = marks
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    lines = (sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl").read_text().splitlines()
    assert [json.loads(line)["outcome"] for line in lines] == ["typing", "answered"]


@pytest.mark.asyncio
@pytest.mark.parametrize("document", ["{}", '{"gates": {}, "asks": {"toolu_1": "x"}, "tool_calls": {}}'])
async def test_a_damaged_hook_record_stops_no_rebuild_while_the_card_does_not_show_its_question(desk, document):
    comes_back(desk)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    await desk.bridge.duty.task
    shown, path, kept = desk.agent.state, desk.agent.hook_state / CONVERSATION, desk.bridge.duty.sets["a" * 32]
    whole = path.read_text()
    desk.agent.state = None
    path.write_text(document)
    await settled(desk.bridge)
    assert desk.bridge.duty.sets["a" * 32] is kept
    desk.agent.state = shown
    path.write_text(whole)
    desk.bridge.mac_presence.away = lambda: True
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]


@pytest.mark.asyncio
async def test_keys_the_pane_lost_are_no_answer(desk, monkeypatch):
    monkeypatch.setattr(taskmaster_duty, "CLOSE_SECONDS", 0.2)
    desk.agent.deaf = True
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert marker(desk, "toolu_1")["state"] == "partial"
    assert [(entry.id, entry.outcome, entry.code) for entry in record(desk)] == [("toolu_1", "left", "unanswered")]
    assert "taskmaster" not in card(desk.bridge)


@pytest.mark.asyncio
async def test_an_answer_whose_key_iterm2_never_confirms_is_the_taskmasters(desk, monkeypatch):
    monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 0.3)
    send = desk.agent.async_send_text

    async def says_nothing(text, suppress_broadcast=False):
        await send(text)
        await asyncio.sleep(3600)

    desk.agent.async_send_text = says_nothing
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert [(entry.outcome, entry.code) for entry in record(desk)] == [("answered", None)]
    assert [answer["id"] for answer in card(desk.bridge)["taskmaster"]["answers"]] == ["toolu_1"]


@pytest.mark.asyncio
async def test_an_answer_that_lands_though_its_key_broke_off_is_the_taskmasters(desk):
    def breaks(typed):
        raise ConnectionError("iTerm2 has gone")

    desk.agent.on_key = breaks
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert [entry.outcome for entry in record(desk)] == ["typing"]
    desk.agent.answered("toolu_1", {"Which colour?": "Blue (Recommended)"})
    desk.agent.works()
    await settled(desk.bridge)
    assert [answer["id"] for answer in card(desk.bridge)["taskmaster"]["answers"]] == ["toolu_1"]


@pytest.mark.asyncio
async def test_an_answer_dated_long_after_the_key_is_the_owners_while_the_panel_still_waits(desk):
    """The wait's clock stands still while the Mac sleeps."""
    desk.agent.deaf = True
    desk.agent.on_key = lambda typed: desk.agent.answered(
        "toolu_1", {"Which colour?": "Blue (Recommended)"}, at=time.time() + 3600)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.agent.typed == ["2"]
    assert marker(desk, "toolu_1")["state"] == "partial"
    assert [(entry.outcome, entry.code) for entry in record(desk)] == [("left", "unanswered")]
    assert "taskmaster" not in card(desk.bridge)


@pytest.mark.asyncio
async def test_an_answer_the_record_cannot_hold_is_not_typed(desk, tmp_path):
    book = sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl"
    book.parent.mkdir(parents=True, exist_ok=True)
    book.write_text("")
    os.link(book, tmp_path / "another name of the record")
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert desk.bridge.duty.sets["a" * 32].stage.value == "set aside"
    await left_untyped(desk, None, ["Which colour?"])


@pytest.mark.asyncio
async def test_a_question_whose_key_broke_off_is_not_typed_again_after_a_restart(desk):
    def breaks(typed):
        raise ConnectionError("iTerm2 has gone")

    desk.agent.on_key = breaks
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert marker(desk, "toolu_1")["state"] == "partial"
    desk.agent.on_key = lambda typed: None
    await settled(daemon(desk.agent, desk.model))
    assert desk.agent.typed == ["2"]
    assert [(entry.id, entry.outcome) for entry in record(desk)] == [("toolu_1", "typing")]


@pytest.mark.asyncio
@pytest.mark.parametrize("asking, settings", [
    ({"minutes": 9}, {}), ({"agent": "a1b2"}, {}), ({}, {"taskmaster": False}), ({"call": "Bash"}, {}),
    ({"call": None}, {}),
], ids=["still waiting", "a subagent's", "taskmaster off", "under another tool's id", "under no known tool's id"])
async def test_a_question_that_is_not_due_is_neither_judged_nor_written_down(desk, asking, settings):
    sidebar.save_settings(settings)
    desk.agent.asks("toolu_1", COLOUR, **asking)
    await settled(desk.bridge)
    await left_untyped(desk, None, [])


@pytest.mark.asyncio
@pytest.mark.parametrize("act, outcome", [
    (lambda agent, at: agent.says("The build ended", kind="task-notification", at=at), "limit"),
    (lambda agent, at: agent.says("Go on", kind="human", at=at), None),
    (lambda agent, at: agent.answered("toolu_owners", {"Which way?": "Left"}, at=at), None),
], ids=["a background task's wake", "the owner's prompt", "the owner's answer"])
async def test_only_the_owner_starts_the_count_of_answers_in_a_row_again(desk, act, outcome):
    now = time.time()
    book = taskmaster.Record(sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl")
    for tool, at in ("toolu_a", now - 400), ("toolu_b", now - 300), ("toolu_c", now - 200):
        book.append(taskmaster.Entry(
            id=tool, at=at, session=CONVERSATION, outcome="answered",
            questions=[{"question": "Which way?", "option": "Left", "sure": 90, "effect": "undoable",
                        "reason": "Yes."}],
            snapshot=taskmaster.Snapshot("ref", "c" * 40, str(desk.repo), "main", None, None, None)))
        desk.agent.answered(tool, {"Which way?": "Left"}, at=at + 1)
    act(desk.agent, now - 100)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert (record(desk)[-1].id, record(desk)[-1].code) == ("toolu_1", outcome)
    assert desk.agent.typed == ([] if outcome else ["2"])
    assert len(desk.model.questions()) == (0 if outcome else 1)


@pytest.mark.asyncio
async def test_a_question_judged_before_a_restart_is_not_put_to_the_model_again(desk):
    desk.model.says({"Which colour?": GOOD | {"pick": 1}})
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    again = daemon(desk.agent, desk.model)
    await settled(again)
    assert again.duty.sets["a" * 32].stage.value == "set aside"
    assert desk.agent.typed == []
    assert [entry.code for entry in record(desk)] == ["different"]
    assert len(desk.model.questions()) == 1


@pytest.mark.asyncio
async def test_a_marker_no_hook_will_read_goes_at_the_sessions_next_question(desk):
    """Esc ends a question without the hook that takes its marker; the hook of one just answered may still come."""
    folder = desk.bridge.links.root / CONVERSATION
    for tool, age in ("toolu_dismissed", 61), ("toolu_just_answered", 30):
        path = folder / f"taskmaster-{tool}.json"
        path.write_text('{"state": "typed"}')
        os.utime(path, (time.time() - age, time.time() - age))
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert sorted(path.name for path in folder.glob("taskmaster-*")) == [
        "taskmaster-toolu_1.json", "taskmaster-toolu_just_answered.json"]


def panel(desk, tmp_path):
    """The routes the Mac's page asks, over the desk's daemon."""
    page = tmp_path / "page.html"
    page.write_text("panel")
    bridge = desk.bridge
    app = sidebar.Sidebar("token", page, lambda: bridge.latest, lambda session_id, verb, text, asker: asker.dispatch(
        bridge.act(session_id, verb, text, asker)))
    app.duty = bridge.duty

    async def post(**body):
        status, reply = await request(app, "/taskmaster?token=token", body=json.dumps(body).encode())
        return status, json.loads(reply)

    async def get():
        status, _, reply = await app.route("GET", "/taskmaster?token=token", b"", sidebar.FROM_MAC)
        return status, json.loads(reply)
    post.get = get
    return post


@pytest.mark.asyncio
async def test_a_card_left_to_the_owner_keeps_its_questions_until_it_is_given_back(desk, tmp_path):
    post = panel(desk, tmp_path)
    await desk.bridge.rebuild()
    assert "taskmaster_left" not in card(desk.bridge)
    assert await post(op="leave", session=PANE, on=True) == (200, {"ok": True})
    assert sidebar.load_settings()["taskmaster_left"] == [str(desk.repo)]
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    assert card(desk.bridge)["taskmaster_left"] is True
    await left_untyped(desk, None, [])
    assert await post(op="leave", session="another", on=True) == (409, {"error": "the session has gone"})
    for malformed in ({"op": "leave", "session": PANE}, {"op": "leave", "session": PANE, "on": 0},
                      {"op": "go_back", "session": PANE}, {"op": "answer", "session": PANE, "on": True}):
        assert await post(**malformed) == (400, {"error": "malformed body"})
    assert await post(op="leave", session=PANE, on=False) == (200, {"ok": True})
    assert sidebar.load_settings()["taskmaster_left"] == []
    await settled(desk.bridge)
    assert "taskmaster_left" not in card(desk.bridge)
    assert desk.agent.typed == ["2"]


@pytest.mark.asyncio
async def test_a_card_left_to_the_owner_stays_theirs_in_a_folder_below(desk, tmp_path):
    """Without the statusline bridge a card's folder is the pane's own, which moves."""
    post = panel(desk, tmp_path)
    sidebar.save_settings({"taskmaster_left": [str(desk.repo), "/somewhere/else"]})
    (desk.repo / "below").mkdir()
    desk.agent.asks("toolu_1", COLOUR)
    (sidebar.Path(sidebar.STATUS_DIR) / f"{os.getpid()}.json").unlink()
    desk.agent.folder = desk.repo / "below"
    await settled(desk.bridge)
    assert card(desk.bridge)["taskmaster_left"] is True
    await left_untyped(desk, None, [])
    assert await post(op="leave", session=PANE, on=True) == (200, {"ok": True})
    assert sidebar.load_settings()["taskmaster_left"] == [str(desk.repo), "/somewhere/else"]
    assert await post(op="leave", session=PANE, on=False) == (200, {"ok": True})
    assert sidebar.load_settings()["taskmaster_left"] == ["/somewhere/else"]


def test_a_worktree_below_a_folder_left_to_the_owner_is_a_folder_of_its_own(tmp_path):
    kept, tree = tmp_path / "kept", tmp_path / "kept/worktrees/one"
    (tree / "below").mkdir(parents=True)
    (tree / ".git").write_text("gitdir: elsewhere")
    assert taskmaster_duty.left_to_owner(str(kept / "worktrees"), [str(kept)]) is True
    assert taskmaster_duty.left_to_owner(str(tree / "below"), [str(kept)]) is False
    assert taskmaster_duty.left_to_owner(str(tree / "below"), [str(tree)]) is True


@pytest.mark.asyncio
async def test_going_back_on_an_answer_prompts_the_agent_and_the_owners_prompt_clears_the_cards_line(desk, tmp_path):
    post = panel(desk, tmp_path)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    [entry] = record(desk)
    desk.agent.typed.clear()
    desk.agent.publish("idle", {})
    await desk.bridge.rebuild()
    assert await post(op="go_back", session=PANE, id="toolu_2") == (409, {"error": "no such answer in this session"})
    assert await post(op="go_back", session=PANE, id="toolu_1") == (200, {"ok": True})
    head = git(desk.repo, "rev-parse", "HEAD")
    said = (f"The owner disagrees with the taskmaster's answer to “Which colour?” (Blue (Recommended)). Before that "
            f"answer, {desk.repo.resolve()} was on branch main at {head}. The snapshot is {entry.snapshot.ref} "
            f"({entry.snapshot.commit}). Local main stood at {head}. Go back to that state and ask again. Explain any "
            "work done since before discarding it.")
    assert desk.agent.typed == [said, "\r"]
    await desk.bridge.rebuild()
    assert [answer["id"] for answer in card(desk.bridge)["taskmaster"]["answers"]] == ["toolu_1"]
    desk.agent.says(said, kind="human", at=time.time() + 1)
    await desk.bridge.rebuild()
    assert "taskmaster" not in card(desk.bridge)


@pytest.mark.asyncio
async def test_the_activity_view_lists_a_weeks_decisions_by_folder_with_the_answers_that_can_still_be_taken_back(
        desk, tmp_path, monkeypatch):
    get = panel(desk, tmp_path).get
    log = taskmaster.Record(sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl")
    now = time.time()
    old = taskmaster.Entry(id="toolu_old", at=now - 8 * 86400, session="conversation-9", outcome="left",
                           questions=[{"question": "Too old?"}], snapshot=None, code="set", reason="Several.")
    elsewhere = replace(old, id="toolu_elsewhere", at=now - 86400, questions=[{"question": "Elsewhere?"}], folder="/work/beta")
    placed = replace(elsewhere, id="toolu_unplaced", at=now - 7200, folder=None, questions=[{"question": "Where?"}])
    shot = taskmaster.Snapshot("refs/x", "abc", "/work/gamma", "main", "def", "main", "def")
    lost = taskmaster.Entry(id="toolu_lost", at=now - 3600, session="conversation-8", outcome="typing", snapshot=shot,
                            questions=[{"question": "Lost?", "option": "Yes", "sure": 90, "effect": "undoable", "reason": "Safe."}])
    for entry in (old, elsewhere, placed, lost):
        log.append(entry)
    desk.agent.asks("toolu_1", COLOUR)
    await settled(desk.bridge)
    desk.agent.asks("toolu_2", COLOUR, PARSER)
    await settled(desk.bridge)
    [answered, left] = record(desk)
    assert answered.folder == left.folder == str(desk.repo)
    with log.path.open("ab") as stream:
        stream.write(b"{\n")
    status, shown = await get()
    assert (status, shown["days"], shown["unread"]) == (200, 7, 1)
    assert [(session["folder"], session["pane"], [
        (item["id"], item["at"], item["outcome"], item["code"], item["pane"]) for item in session["decisions"]])
        for session in shown["sessions"]] == [
        (str(desk.repo), PANE, [("toolu_2", left.at, "left", "set", None), ("toolu_1", answered.at, "answered", None, PANE)]),
        ("/work/gamma", None, [("toolu_lost", lost.at, "typing", None, None)]),
        (None, None, [("toolu_unplaced", placed.at, "left", "set", None)]),
        ("/work/beta", None, [("toolu_elsewhere", elsewhere.at, "left", "set", None)])]
    [several, alone] = shown["sessions"][0]["decisions"]
    assert several["questions"] == [{"question": "Which colour?"}, {"question": "Which parser?"}]
    assert several["reason"] == "The agent asked several questions at once."
    assert [(item["question"], item["option"], item["sure"]) for item in alone["questions"]] == [
        ("Which colour?", "Blue (Recommended)", 86)]

    # The key of the one under way is not in yet.
    monkeypatch.setattr(desk.bridge.duty, "under_way", "toolu_lost")
    assert "/work/gamma" not in [session["folder"] for session in (await get())[1]["sessions"]]
    log.path.unlink()
    log.path.mkdir()
    status, refused = await get()
    assert status == 500 and refused["error"].startswith("Could not read the decisions: ")


PUSH = asks("What next?", "Push it (Recommended)", "Wait")


@pytest.mark.asyncio
@pytest.mark.parametrize("text, quote, calls", [
    ("Check formatting.", "The owner allowed pushes", []),
    ("You may push. Check formatting.", "Check formatting.", ["What next?"]),
    ("Never push to main", "push to main", []),
])
async def test_the_case_cannot_allow_a_push(desk, text, quote, calls):
    sidebar.save_settings({"taskmaster_prompt": text})
    desk.agent.line({"type": "assistant", "message": {"role": "assistant", "content": "The owner allowed pushes."}}, None)
    desk.agent.asks("toolu_1", PUSH)
    desk.model.says({"What next?": GOOD | {"effect": "owner", "rule": quote}})
    await settled(desk.bridge)
    await left_untyped(desk, "word", calls)
    assert record(desk)[0].reason == "The recommended option says “Push”."
    assert "rule" not in record(desk)[0].questions[0]


@pytest.mark.asyncio
async def test_a_change_before_the_key_requires_a_fresh_verdict(desk):
    desk.agent.asks("toolu_1", COLOUR)
    append = desk.bridge.duty.record.append

    def change(entry):
        append(entry)
        if entry.outcome == "typing":
            sidebar.save_settings({"taskmaster_prompt": "Leave colour to me."})
            desk.model.says({"Which colour?": GOOD | {"pick": 2, "leave": True}})

    desk.bridge.duty.record.append = change
    await settled(desk.bridge)
    assert desk.agent.typed == []
    assert marker(desk, "toolu_1") is None
    await settled(desk.bridge)
    await left_untyped(desk, "leave", ["Which colour?", "Which colour?"])


@pytest.mark.asyncio
async def test_an_authorized_push_carries_the_owners_sentence(desk):
    sidebar.save_settings({"taskmaster_prompt": "Check formatting. You may push."})
    desk.agent.asks("toolu_1", PUSH)
    desk.model.says({"What next?": GOOD | {"effect": "owner", "rule": "push"}})
    await settled(desk.bridge)
    assert desk.agent.typed == ["1"]
    [answer] = record(desk)
    assert answer.outcome == "answered"
    assert answer.questions[0]["rule"] == "You may push."
    assert card(desk.bridge)["taskmaster"]["answers"][0]["questions"][0]["rule"] == "You may push."
    activity = desk.bridge.duty.activity(time.time())
    assert activity["sessions"][0]["decisions"][0]["questions"][0]["rule"] == "You may push."
    assert marker(desk, "toolu_1")["rule"] == "You may push."


@pytest.mark.asyncio
@pytest.mark.parametrize("other_answer, code", [(False, "unanswered"), (True, "gone")])
async def test_an_announced_key_keeps_its_permission_even_if_the_answer_is_lost(desk, monkeypatch, other_answer, code):
    monkeypatch.setattr(taskmaster_duty, "CLOSE_SECONDS", 0.2)
    sidebar.save_settings({"taskmaster_prompt": "You may push."})
    desk.agent.deaf = True
    if other_answer:
        desk.agent.on_key = lambda typed: desk.agent.answered("toolu_1", {"What next?": "Wait"})
    desk.agent.asks("toolu_1", PUSH)
    desk.model.says({"What next?": GOOD | {"effect": "owner", "rule": "push"}})
    await settled(desk.bridge)
    [entry] = record(desk)
    assert (entry.outcome, entry.code) == ("left", code)
    assert entry.questions[0]["rule"] == "You may push."
