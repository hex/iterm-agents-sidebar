# ABOUTME: Guards what reaches a pane: a notice's response, a card's click, and the prompt verb, whose text
# ABOUTME: meant as an agent's next input is refused where it cannot land.
# ABOUTME: A waiting prompt would take the text as its answer, a gone or exited agent leaves a shell, and a
# ABOUTME: program in front of the agent (outside its tty's foreground group) would take the text instead.
import ast
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sidebar
import phone_pairing
from sidebar import prompt_refusal
from test_phone_pairing import access_at, confirmed_phone
from iterm_fakes import TakesKeys
from test_answer_route import (KEPT_FRESH, PHOTO_BOX_DROPPED, QUEUED_ENTER, CheckingPane, assert_draft_focus,
                               check_marker, claude_session, record_focus)


def test_a_session_the_panel_no_longer_lists_is_refused():
    assert prompt_refusal(None) == "the session has gone"


def test_a_session_waiting_on_you_is_refused():
    """A waiting prompt would take the text as its answer."""
    assert prompt_refusal({"session_id": "abc", "state": "blocked"}) == "it is waiting on you"


def test_a_session_whose_agent_has_exited_is_refused():
    """The pane is back at a shell, which would run the text as a command."""
    assert prompt_refusal({"session_id": "abc", "state": "exited"}) == "the agent has exited"


@pytest.mark.parametrize("state", ["working", "idle", "unknown", None])
def test_a_session_at_its_own_prompt_or_mid_turn_takes_the_text(state):
    """Mid-turn the agent queues it. A Codex pane that has published no state
    yet has no state key at all, and is still the agent's own prompt."""
    row = {"session_id": "abc"} if state is None else {"session_id": "abc", "state": state}
    assert prompt_refusal(row) is None


def test_a_session_with_another_program_in_front_of_its_agent_is_refused():
    """The text would go to that program, not the agent."""
    assert prompt_refusal({"session_id": "abc", "state": "idle", "in_front": "nvim"}) == "nvim is in front"


@pytest.mark.parametrize("state,reason", [("blocked", "it is waiting on you"),
                                          ("exited", "the agent has exited")])
def test_a_waiting_or_exited_agent_is_refused_for_that_whatever_is_in_front(state, reason):
    """The agent's own state is what the person can act on."""
    assert prompt_refusal({"session_id": "abc", "state": state, "in_front": "zsh"}) == reason


class Pane(TakesKeys):
    """An iTerm2 session that records what is typed into it."""
    session_id = "abc"

    def __init__(self):
        self.typed = []

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)


class App:
    def __init__(self, pane):
        self.pane = pane

    def get_session_by_id(self, session_id):
        return self.pane if session_id == "abc" else None


class Quiet:
    def broadcast(self, frame):
        pass


def bridge_over(monkeypatch, tmp_path, state):
    """A Bridge whose last rebuild lists "abc" in that state, over one pane."""
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    b = sidebar.Bridge(None, Quiet())
    b.app = App(Pane())
    b.latest = {"groups": [{"name": "AGENTS", "rows": [{"session_id": "abc", "state": state}]}]}
    return b


def test_a_prompt_that_reaches_the_daemon_after_the_agent_began_waiting_types_nothing(monkeypatch, tmp_path):
    """The server checked a rebuild ago, and a notice's Reply is not checked
    there at all; the daemon checks again before typing, and says why."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    asyncio.run(b.act("abc", "prompt", "run the tests\n", sidebar.FROM_MAC))
    assert b.app.pane.typed == []
    assert (tmp_path / "daemon.log").read_text().split(" ", 2)[2] == "prompt refused abc it is waiting on you\n"


def test_a_prompt_to_an_idle_agent_is_typed_with_enter_on_its_own(monkeypatch, tmp_path):
    b = bridge_over(monkeypatch, tmp_path, "idle")
    asyncio.run(b.act("abc", "prompt", "/compact\n", sidebar.FROM_MAC))
    assert b.app.pane.typed == ["/compact", "\r"]


def test_a_prompt_to_a_closed_pane_is_logged_as_refused(monkeypatch, tmp_path):
    """A notice's Reply can outlive its pane; the refusal reaches daemon.log,
    not only the Script Console, which a shell cannot read."""
    b = bridge_over(monkeypatch, tmp_path, "idle")
    b.latest = {"groups": [{"name": "AGENTS", "rows": []}]}
    asyncio.run(b.act("gone1234", "prompt", "run the tests\n", sidebar.FROM_MAC))
    assert (tmp_path / "daemon.log").read_text().split(" ", 2)[2] == "prompt refused gone1234 the session has gone\n"


def test_a_prompt_to_a_pane_whose_agent_has_left_types_nothing(monkeypatch, tmp_path):
    """A notice's Reply to a finished turn can arrive after the agent exited
    and its pane became a plain shell row, which would run the text."""
    b = bridge_over(monkeypatch, tmp_path, "idle")
    b.latest = {"groups": [{"name": "AGENTS", "rows": []},
                           {"name": "SESSIONS", "rows": [{"session_id": "abc", "label": "zsh"}]}]}
    asyncio.run(b.act("abc", "prompt", "run the tests\n", sidebar.FROM_MAC))
    assert b.app.pane.typed == []
    assert (tmp_path / "daemon.log").read_text().split(" ", 2)[2] == "prompt refused abc no agent runs there\n"


#: `ps -ww -eo pid=,ppid=,pgid=,tpgid=,tty=,lstart=,%cpu=,rss=,args=` in the
#: shapes measured 2026-10-05: a Claude under a `cs` bash wrapper (bash leads
#: the foreground group, Claude is a member), and a Claude whose pane has an
#: editor in front of it.
GROUPS_PS = """\
 8000     1  8000  8001 ttys006 Mon Oct  5 09:00:00 2026 0.0 0 -zsh
 8001  8000  8001  8001 ttys006 Mon Oct  5 09:00:01 2026 0.0 0 bash /Users/x/.local/bin/cs atlas
 8002  8001  8001  8001 ttys006 Mon Oct  5 09:00:02 2026 0.0 0 /Users/x/.local/bin/claude
 9000     1  9000  9200 ttys007 Mon Oct  5 09:00:00 2026 0.0 0 -zsh
 9100  9000  9100  9200 ttys007 Mon Oct  5 09:00:01 2026 0.0 0 /Users/x/.local/bin/claude
 9200  9100  9200  9200 ttys007 Mon Oct  5 09:00:02 2026 0.0 0 nvim /tmp/claude-prompt.md
 7000     1  7000  7000 ttys008 Mon Oct  5 09:00:00 2026 0.0 0 -zsh
 7100  7000  7100  7000 ttys008 Mon Oct  5 09:00:01 2026 0.0 0 /Users/x/.local/bin/claude
 6000     1  6000  6500 ttys009 Mon Oct  5 09:00:00 2026 0.0 0 -zsh
 6100  6000  6100  6500 ttys009 Mon Oct  5 09:00:01 2026 0.0 0 /Users/x/.local/bin/claude
 6600  6000  6500  6500 ttys009 Mon Oct  5 09:00:02 2026 0.0 0 less
"""


def in_front(listing, pid, tty):
    return sidebar.program_in_front(pid, tty, sidebar.parse_process_groups(listing),
                                    sidebar.parse_args(listing))


def test_an_agent_behind_another_program_names_that_program():
    """Text typed into the pane would reach the editor, not the agent."""
    assert in_front(GROUPS_PS, 9100, "ttys007") == "nvim"


def test_an_agent_in_the_foreground_group_it_does_not_lead_is_in_front():
    """Under `cs`, bash leads the group and Claude is a member: text typed
    into the pane reaches Claude."""
    assert in_front(GROUPS_PS, 8002, "ttys006") is None


def test_a_suspended_agent_has_its_shell_in_front_named_without_the_login_dash():
    """Ctrl-Z hands the pane back to the shell, which would run the text."""
    assert in_front(GROUPS_PS, 7100, "ttys008") == "zsh"


def test_a_row_with_no_agent_pid_makes_no_claim_about_the_front():
    """A Codex TUI that has published nothing names no process; the guard
    then asks only whether it waits or has exited."""
    assert in_front(GROUPS_PS, None, "ttys007") is None


def test_an_agent_pid_the_listing_does_not_hold_makes_no_claim_about_the_front():
    """A gone agent is the exited clause's to say."""
    assert in_front(GROUPS_PS, 4242, "ttys007") is None


def test_an_agent_on_another_terminal_than_its_pane_makes_no_claim_about_the_front():
    """The front of the agent's own terminal says nothing about where text
    typed into this pane goes."""
    assert in_front(GROUPS_PS, 7100, "ttys006") is None


def test_a_foreground_group_whose_leader_has_gone_is_another_program():
    """`cat log | less` keeps the pane after cat exits; the group outlives
    the leader that would have named it."""
    assert in_front(GROUPS_PS, 6100, "ttys009") == "another program"


from sidebar_rules import typing_refusal

REMOTE = {"session_id": "abc", "state": "blocked", "host": "box"}


def test_a_reply_to_a_remote_session_is_refused():
    assert prompt_refusal(dict(REMOTE, state="idle")) == "replies do not reach a remote session yet"
    assert prompt_refusal(REMOTE) == "replies do not reach a remote session yet"


def test_a_local_row_is_typed_into_as_before():
    assert typing_refusal({"session_id": "abc", "state": "idle"}, ["fix it", "\r"]) is None
    assert typing_refusal(None, ["1"]) is None


def test_a_remote_row_takes_one_key_while_it_waits_on_you():
    assert typing_refusal(REMOTE, ["2"]) is None
    assert typing_refusal(REMOTE, ["\x1b"]) is None


@pytest.mark.parametrize("strokes", [["2\n"], ["2", "\r"], ["\r"], ["\n"], ["3 use the other one\n"], ["yes"], []])
def test_a_remote_row_takes_no_line_and_no_text(strokes):
    assert typing_refusal(REMOTE, strokes) == "replies do not reach a remote session yet"


def test_a_remote_row_that_is_not_waiting_takes_no_key():
    assert typing_refusal(dict(REMOTE, state="working"), ["2"]) == "it is not waiting on you"
    assert typing_refusal(dict(REMOTE, state="unknown"), ["2"]) == "it is not waiting on you"


def test_a_remote_row_says_why_its_own_checks_refuse():
    row = dict(REMOTE, remote_refusal="the agent's title has gone from the pane")
    assert typing_refusal(row, ["2"]) == "the agent's title has gone from the pane"


def remote_bridge(monkeypatch, tmp_path, **changes):
    """A Bridge whose last frame lists "abc" as a remote card with one question standing."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    row = {"session_id": "abc", "state": "blocked", "host": "box",
           "question": {"question": "Which one?", "options": ["This", "That"], "multi": False, "more": 0}}
    b.latest = {"groups": [{"name": "AGENTS", "rows": [dict(row, **changes)]}]}
    return b


def test_an_answer_types_its_digit_into_a_remote_pane_that_passes_its_checks(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    asyncio.run(b.act("abc", "answer", json.dumps({"pick": 2, "question": "Which one?"}), sidebar.FROM_MAC))
    assert b.app.pane.typed == ["2"]


PICK_ANY = {"question": "Which ones?", "options": ["This", "That", "Other"], "multi": True, "more": 0}


@pytest.mark.asyncio
@pytest.mark.parametrize("dispatched", [False, True], ids=["awaited", "dispatched"])
async def test_an_answer_cut_short_by_a_lost_phone_is_remembered_so_no_click_types_over_it(
        tmp_path, monkeypatch, dispatched):
    """The phone loses admission after the first of the answer's keys: that key is in the pane, so the answer
    stays remembered and a second click, from the Mac, types nothing more. Awaited, the typing sees the lost
    admission before the next key; dispatched as a phone's action runs, the forget cancels the task in its pause."""
    async with access_at(tmp_path, monkeypatch) as env:
        phone = await confirmed_phone(env)
        b = bridge_over(monkeypatch, tmp_path, "blocked")
        b.latest["groups"][0]["rows"][0]["question"] = PICK_ANY
        sent = asyncio.Event()
        class SignallingPane(Pane):
            async def async_send_text(self, text, suppress_broadcast=False):
                await super().async_send_text(text)
                sent.set()
        b.app = App(SignallingPane())
        async def forget_the_phone():
            await asyncio.wait_for(sent.wait(), 1)
            assert env.access.forget(phone) is True
        forgetting = asyncio.create_task(forget_the_phone())
        click = json.dumps({"pick": [3, 1], "question": "Which ones?"})
        try:
            asker = phone_pairing.FromPhone(env.access, phone, env.access.generation)
            if dispatched:
                answering = asker.dispatch(b.act("abc", "answer", click, asker))
                await asyncio.wait_for(asyncio.gather(answering, return_exceptions=True), 2)
                assert answering.cancelled()
            else:
                await asyncio.wait_for(b.act("abc", "answer", click, asker), 2)
            await asyncio.wait_for(forgetting, 1)
            assert b.app.pane.typed == ["\x1b[D"]
            assert "abc" in b.answered
            await asyncio.wait_for(b.act("abc", "answer", click, sidebar.FROM_MAC), 2)
            assert b.app.pane.typed == ["\x1b[D"]
        finally:
            forgetting.cancel()
            await asyncio.wait_for(asyncio.gather(forgetting, return_exceptions=True), 1)


def test_a_pick_any_submit_types_each_key_on_its_own(monkeypatch, tmp_path):
    """Measured on Claude Code 2.1.296: "13\\t1" sent as one write left the
    question unanswered, so each key lands as its own write, an arrow whole."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0]["question"] = PICK_ANY
    asyncio.run(b.act("abc", "answer", json.dumps({"pick": [3, 1], "question": "Which ones?"}), sidebar.FROM_MAC))
    assert b.app.pane.typed == ["\x1b[D", "1", "3", "\t", "\r"]


def test_a_pick_any_submit_is_not_typed_into_a_remote_pane(monkeypatch, tmp_path):
    """A remote pane takes one key at a time, so a burst of ticks is refused whole."""
    b = remote_bridge(monkeypatch, tmp_path, question=PICK_ANY)
    asyncio.run(b.act("abc", "answer", json.dumps({"pick": [1], "question": "Which ones?"}), sidebar.FROM_MAC))
    assert b.app.pane.typed == [] and b.answered == {}


def test_an_answer_is_not_typed_into_a_remote_pane_that_fails_its_checks(monkeypatch, tmp_path):
    """Nothing is typed, and the click is not remembered as an answer: the next one can still land."""
    b = remote_bridge(monkeypatch, tmp_path, remote_refusal="the agent's title has gone from the pane")
    asyncio.run(b.act("abc", "answer", json.dumps({"pick": 1, "question": "Which one?"}), sidebar.FROM_MAC))
    assert b.app.pane.typed == [] and b.answered == {}
    assert (tmp_path / "daemon.log").read_text().split(" ", 2)[2] == (
        "answer refused abc the agent's title has gone from the pane\n")


def test_a_notices_reply_is_not_typed_into_a_remote_pane(monkeypatch, tmp_path):
    """Other, then the text, then Enter: a line a shell there could run."""
    b = remote_bridge(monkeypatch, tmp_path)
    asyncio.run(b.act("abc", "send", "3use the other one\n", sidebar.FROM_MAC))
    assert b.app.pane.typed == []
    assert log_lines(tmp_path) == ["answer abc: no draft report",
                                   "typing refused abc replies do not reach a remote session yet"]


def test_a_notices_button_types_its_one_key_into_a_remote_pane_that_passes(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    asyncio.run(b.act("abc", "send", "1", sidebar.FROM_MAC))
    assert b.app.pane.typed == ["1"]


def test_a_local_pane_is_typed_into_as_before(monkeypatch, tmp_path):
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    asyncio.run(b.act("abc", "send", "3use the other one\n", sidebar.FROM_MAC))
    assert b.app.pane.typed == ["3use the other one", "\r"]


def test_the_daemon_types_in_one_place():
    """Every write to a pane, through iTerm2's Session or through the rpc call whose reply an answer reads, is in
    type_keys, where each stroke asks the caller's admission and the remote pane's rule."""
    source = (Path(__file__).resolve().parent.parent / "sidebar.py").read_text()
    [type_keys] = [node for node in ast.walk(ast.parse(source))
                   if isinstance(node, ast.AsyncFunctionDef) and node.name == "type_keys"]
    writes = ast.get_source_segment(source, type_keys).count("async_send_text(")
    assert source.count("async_send_text(") == writes >= 1


@pytest.mark.asyncio
@pytest.mark.parametrize("event", ["forget", "suspend", "forget-other", "mac"])
async def test_each_stroke_checks_the_callers_phone_authority(tmp_path, monkeypatch, event):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        other = await confirmed_phone(env)
        b = bridge_over(monkeypatch, tmp_path, "idle")
        logs = []
        b.log = lambda *parts: logs.append(" ".join(str(part) for part in parts))
        sent = asyncio.Event()
        class SignallingPane(Pane):
            async def async_send_text(self, text, suppress_broadcast=False):
                await super().async_send_text(text)
                sent.set()
        b.app = App(SignallingPane())
        asker = phone_pairing.FromPhone(env.access, first, env.access.generation)
        if event == "mac":
            asker = sidebar.FROM_MAC
            env.access.suspend("identity unavailable")
        async def revoke():
            await asyncio.wait_for(sent.wait(), 1)
            if event in ("suspend", "mac"):
                env.access.suspend("identity unavailable")
            else:
                assert env.access.forget(other if event == "forget-other" else first) is True
        revoking = asyncio.create_task(revoke())
        try:
            result = await asyncio.wait_for(b.type_keys(b.app.pane, "abc", ["1", "2", "3"], asker, pause=0.05), 1)
            await asyncio.wait_for(revoking, 1)
            assert result == (3 if event == "mac" else 1)
            assert b.app.pane.typed == (["1", "2", "3"] if event == "mac" else ["1"])
            assert logs == ([] if event == "mac" else ["phone typing stopped abc after 1 of 3 keys"])
        finally:
            revoking.cancel()
            await asyncio.wait_for(asyncio.gather(revoking, return_exceptions=True), 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("verb", ["focus", "answer", "resume"])
async def test_revoked_phone_actions_stop_before_session_lookup(tmp_path, monkeypatch, verb):
    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        asker = phone_pairing.FromPhone(env.access, first, env.access.generation)
        b = bridge_over(monkeypatch, tmp_path, "idle")
        looked_up, logs = [], []
        class RecordingApp(App):
            def get_session_by_id(self, session_id):
                looked_up.append(session_id)
                return super().get_session_by_id(session_id)
        b.app = RecordingApp(Pane())
        b.log = lambda *parts: logs.append(" ".join(str(part) for part in parts))
        env.access.suspend("identity unavailable")
        await asyncio.wait_for(b.act("abc", verb, "1", asker), 1)
        assert looked_up == []
        assert b.app.pane.typed == []
        assert logs == [f"phone action dropped abc {verb}"]


@pytest.mark.asyncio
async def test_revoked_phone_reopen_creates_no_tab_or_window(tmp_path, monkeypatch):
    from types import SimpleNamespace

    async with access_at(tmp_path, monkeypatch) as env:
        first = await confirmed_phone(env)
        asker = phone_pairing.FromPhone(env.access, first, env.access.generation)
        calls, logs = [], []
        class Window:
            async def async_create_tab(self, **kwargs):
                calls.append("tab")
            @staticmethod
            async def async_create(*args, **kwargs):
                calls.append("window")
        class ReopenApp(App):
            @property
            def current_terminal_window(self):
                calls.append("current window")
                return Window()
        profile = SimpleNamespace(set_initial_directory_mode=lambda value: None, set_custom_directory=lambda value: None)
        monkeypatch.setitem(sys.modules, "iterm2", SimpleNamespace(Window=Window, LocalWriteOnlyProfile=lambda: profile,
            profile=SimpleNamespace(InitialWorkingDirectory=SimpleNamespace(INITIAL_WORKING_DIRECTORY_CUSTOM=1))))
        b = bridge_over(monkeypatch, tmp_path, "idle")
        b.app = ReopenApp(Pane())
        b.log = lambda *parts: logs.append(" ".join(str(part) for part in parts))
        assert env.access.forget(first) is True
        await asyncio.wait_for(b.open_tab_and_type(str(tmp_path), "cs .", asker), 1)
        assert calls == []
        assert logs == [f"phone reopen dropped {tmp_path}"]


def test_a_remote_row_out_of_reach_says_so_before_saying_it_is_not_waiting():
    """With the link gone the state reads unknown; the reason worth giving is the link."""
    row = dict(REMOTE, state="unknown", remote_refusal="the connection to box is not in front here")
    assert typing_refusal(row, ["2"]) == "the connection to box is not in front here"


@pytest.mark.parametrize("key", ["\x03", "\x04", "\x1a", "a", "Y", " ", "0x"])
def test_a_remote_row_takes_only_a_digit_y_or_escape(key):
    """Every key the panel types as an answer is one of those; anything else has no business in a remote pane."""
    assert typing_refusal(REMOTE, [key]) == "replies do not reach a remote session yet"


@pytest.mark.parametrize("key", ["1", "9", "0", "y", "\x1b"])
def test_a_remote_row_takes_each_answer_key(key):
    assert typing_refusal(REMOTE, [key]) is None


# --- a notice's response, read after its sender has exited -------------------

ASKED = {"header": "Icon", "question": "Which icon?", "options": ["Dots", "Square"], "multi": False, "more": 0}


def asking_bridge(monkeypatch, tmp_path):
    """A Bridge whose last frame shows "abc" waiting on ASKED."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    return b


async def exited_sender(line):
    """A real process that printed `line` and exited, its exit already seen when the line is read."""
    sender = await asyncio.create_subprocess_exec(
        "/bin/sh", "-c", 'printf "%s\\n" "$1"', "sender", line, stdout=asyncio.subprocess.PIPE)
    await sender.wait()
    return sender


async def waiting_sender():
    """A real process standing behind a notice, as a sender does until the notice is acted on."""
    return await asyncio.create_subprocess_exec("/bin/sleep", "30", stdout=asyncio.subprocess.PIPE)


def log_lines(tmp_path):
    return [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]


async def test_a_response_read_after_its_sender_exited_still_acts(monkeypatch, tmp_path):
    """The sender prints the response and exits at once, so its exit can be seen first."""
    b = asking_bridge(monkeypatch, tmp_path)
    sender = await exited_sender('{"action": "2"}')
    b.notices.replace("abc", sender, "blocked", ASKED)
    await b.answer("abc", sender)
    assert b.app.pane.typed == ["2"]
    assert log_lines(tmp_path) == ["""notice answered abc {"action": "2"} -> send '2'""", "answer abc: no draft report"]
    assert b.notices.standing("abc") is None


async def test_a_response_from_a_sender_that_was_replaced_answers_nothing(monkeypatch, tmp_path):
    """Its buttons were built for the notice it posted, not for the one standing now."""
    b = asking_bridge(monkeypatch, tmp_path)
    old = await exited_sender('{"action": "2"}')
    b.notices.replace("abc", old, "blocked", ASKED)
    standing = await waiting_sender()
    b.notices.replace("abc", standing, "blocked", ASKED)
    try:
        await b.answer("abc", old)
        assert b.app.pane.typed == []
        assert log_lines(tmp_path) == ["""notice answered abc {"action": "2"} but nothing stands for it"""]
        assert b.notices.standing("abc") is standing
    finally:
        standing.terminate()
        await standing.wait()


async def test_a_response_another_sender_carries_answers_the_notice_it_names(monkeypatch, tmp_path):
    """macOS hands every response to one running sender, so the line arrives through another session's process."""
    b = asking_bridge(monkeypatch, tmp_path)
    owner = await waiting_sender()
    b.notices.replace("abc", owner, "blocked", ASKED)
    carrier = await exited_sender('{"action": "2", "id": "abc"}')
    b.notices.replace("carrier", carrier, "done", None)
    await b.answer("carrier", carrier)
    assert b.app.pane.typed == ["2"]
    assert await owner.wait() == -15
    assert b.notices.standing("abc") is None


def recording_notifier():
    """A notifier in the test's own app folder that writes its arguments, one a line, and exits -> the file."""
    exe = sidebar.NOTIFIER_APP / "Contents" / "MacOS" / "agents-notifier"
    exe.parent.mkdir(parents=True)
    posted = exe.with_name("posted")
    exe.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{posted}'\n")
    exe.chmod(0o700)
    return posted


async def answered_by_button(b, line, kind="blocked"):
    """The standing notice of "abc" answered with `line`, and every notice posted for it since acted out."""
    b.app.current_terminal_window, b.app.app_active = None, False
    sender = await exited_sender(line)
    b.notices.replace("abc", sender, kind, b.latest["groups"][0]["rows"][0].get("question"))
    await b.answer("abc", sender)
    await asyncio.gather(*(asyncio.all_tasks() - {asyncio.current_task()}))


@pytest.mark.parametrize("state", ["working", "idle", "unknown", "exited"])
async def test_a_banner_button_ignores_a_question_left_on_a_row_no_longer_waiting(monkeypatch, tmp_path, state):
    b = bridge_over(monkeypatch, tmp_path, state)
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    await answered_by_button(b, '{"action": "2"}')
    assert b.app.pane.typed == []
    assert log_lines(tmp_path) == [
        "notice answered abc but its question has gone",
        'notice answered abc {"action": "2"} -> None None']


async def test_a_finished_turns_reply_leaves_a_draft_alone_and_posts_why(monkeypatch, tmp_path):
    b = bridge_over(monkeypatch, tmp_path, "idle")
    b.latest["groups"][0]["rows"][0]["label"] = "atlas"
    claude_session(b, "abc", report='{"draft": true}')
    record_focus(b)
    posted = recording_notifier()
    await answered_by_button(b, '{"action": "reply", "text": "continue"}', "done")
    assert b.app.pane.typed == []
    assert_draft_focus(b, "abc")
    assert posted.read_text().splitlines() == [
        "post", "--id", "abc", "--title", "atlas", "--body",
        "not answered: Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)"]


async def test_a_finished_turns_reply_the_mod_drops_after_phone_photos_posts_why(monkeypatch, tmp_path):
    """After phone photos alone the Reply is typed and its Enter checked; when the session's mod drops it, the prompt
    holding more than the Reply, the banner says why as it does for a draft."""
    b = bridge_over(monkeypatch, tmp_path, "idle")
    b.latest["groups"][0]["rows"][0]["label"] = "atlas"
    folder = claude_session(b, "abc", report='{"draft": true}')
    check_marker(folder, KEPT_FRESH)
    (folder / "photo-box.json").write_text('{"photos": true}')
    typed = []
    b.app.pane = CheckingPane("abc", typed, folder, PHOTO_BOX_DROPPED)
    record_focus(b)
    posted = recording_notifier()
    await answered_by_button(b, '{"action": "reply", "text": "continue"}', "done")
    assert typed == [("abc", "continue"), ("abc", QUEUED_ENTER)]
    assert_draft_focus(b, "abc")
    assert posted.read_text().splitlines() == [
        "post", "--id", "abc", "--title", "atlas", "--body",
        "not answered: Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)"]


@pytest.mark.parametrize("question, line, keys", [
    (ASKED, '{"action": "2"}', "2"),
    (ASKED, '{"action": "reply", "text": "neither"}', "3neither\n"),
    ({"tool": "Bash", "summary": "git push"}, '{"action": "allow"}', "1"),
], ids=["an option", "a reply", "Allow"])
async def test_a_button_pressed_while_the_prompt_holds_unsent_text_types_nothing_and_a_notice_says_why(
        monkeypatch, tmp_path, question, line, keys):
    """Claude Code holds the question then, and the keys would join the unsent text."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0].update(question=question, label="atlas")
    claude_session(b, "abc", report='{"draft": true}')
    record_focus(b)
    posted = recording_notifier()
    await answered_by_button(b, line)
    assert_draft_focus(b, "abc")
    assert b.app.pane.typed == []
    assert log_lines(tmp_path) == [f"notice answered abc {line} -> send {keys!r}", "answer refused abc draft",
                                   "notice up abc blocked not answered"]
    assert posted.read_text().splitlines() == [
        "post", "--id", "abc", "--title", "atlas", "--body",
        "not answered: Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)"]


async def test_a_button_on_a_codex_notice_never_reads_a_draft_report(monkeypatch, tmp_path):
    """The report is Claude Code's alone: the same files in a Codex session's folder change nothing."""
    b = asking_bridge(monkeypatch, tmp_path)
    b.latest["groups"][0]["rows"][0]["provider"] = "openai"
    claude_session(b, "abc", report='{"draft": true}')
    await answered_by_button(b, '{"action": "2"}')
    assert b.app.pane.typed == ["2"]
    assert log_lines(tmp_path) == ["""notice answered abc {"action": "2"} -> send '2'"""]


# --- a card's click, once the row has stopped waiting -------------------------

@pytest.mark.parametrize("state", ["working", "idle", "unknown", "exited"])
def test_a_card_click_types_nothing_into_a_row_no_longer_waiting(monkeypatch, tmp_path, state):
    """The row can keep its question after the wait is over: an agent that exited while
    asking leaves a shell in the pane, where the digit would be typed at a prompt."""
    b = bridge_over(monkeypatch, tmp_path, state)
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    click = json.dumps({"pick": 2, "question": "Which icon?"})
    asyncio.run(b.act("abc", "answer", click, sidebar.FROM_MAC))
    assert b.app.pane.typed == [] and b.answered == {}
    assert log_lines(tmp_path) == [f"answer refused abc {click!r}"]


def test_a_card_click_types_its_digit_into_a_row_waiting_on_that_question(monkeypatch, tmp_path):
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    asyncio.run(b.act("abc", "answer", json.dumps({"pick": 2, "question": "Which icon?"}), sidebar.FROM_MAC))
    assert b.app.pane.typed == ["2"]


# --- what the card remembers typing -------------------------------------------

class DroppedLinkPane(Pane):
    """A pane whose first write fails, as iTerm2's API does when it loses the session."""
    def __init__(self):
        super().__init__()
        self.dropped = False

    async def async_send_text(self, text, suppress_broadcast=False):
        if not self.dropped:
            self.dropped = True
            raise ConnectionError("iTerm2 closed the connection")
        await super().async_send_text(text)


def test_a_click_whose_typing_failed_is_not_typed_again(monkeypatch, tmp_path):
    """The write failed after it started out, so its key may be in the pane: only iTerm2's reply says it is not."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    b.app.pane = DroppedLinkPane()
    click = json.dumps({"pick": 2, "question": "Which icon?"})
    with pytest.raises(ConnectionError):
        asyncio.run(b.act("abc", "answer", click, sidebar.FROM_MAC))
    assert asyncio.run(b.act("abc", "answer", click, sidebar.FROM_MAC)) == sidebar.ANSWERED_FROM_CARD
    assert b.app.pane.typed == []


async def test_a_double_click_types_once_though_the_first_is_still_typing(monkeypatch, tmp_path):
    """Each click is its own task and typing pauses between strokes, so the second arrives mid-typing."""
    b = bridge_over(monkeypatch, tmp_path, "blocked")
    b.latest["groups"][0]["rows"][0]["question"] = ASKED
    click = json.dumps({"pick": 2, "question": "Which icon?"})
    await asyncio.gather(b.act("abc", "answer", click, sidebar.FROM_MAC),
                         b.act("abc", "answer", click, sidebar.FROM_MAC))
    assert b.app.pane.typed == ["2"]
    # The second waits for the first's typing to end, then finds the question answered.
    assert log_lines(tmp_path) == ["answer abc: no draft report", "answer abc '2'", f"answer refused abc {click!r}"]


# --- broadcast input --------------------------------------------------------

class Keyboard:
    """One pane's own input, as iTerm2 types an iterm2.rpc write into it."""
    def __init__(self, pane):
        self.pane = pane

    async def async_send_text(self, text):
        self.pane.typed.append(text)


class BroadcastPane(Pane):
    """A pane in an iTerm2 broadcast group: text sent to it reaches every pane of the group, unless the sender
    suppresses the broadcast, as iTerm2's Session.async_send_text does and as it does for an iterm2.rpc write."""
    def __init__(self, group):
        super().__init__()
        self.group = group
        group.append(self)

    @property
    def connection(self):
        connection = super().connection
        connection.pane = Keyboard(self)
        connection.broadcast = [Keyboard(pane) for pane in self.group if pane is not self]
        return connection

    async def async_send_text(self, text, suppress_broadcast=False):
        for pane in ([self] if suppress_broadcast else self.group):
            pane.typed.append(text)


@pytest.mark.parametrize("verb, state, text, keys", [
    ("prompt", "idle", "run the tests\n", ["run the tests", "\r"]),
    ("send", "idle", "3\n", ["3", "\r"]),
    ("answer", "blocked", json.dumps({"pick": 2, "question": "Which icon?"}), ["2"]),
])
def test_keys_typed_into_a_pane_of_a_broadcast_group_reach_that_pane_alone(monkeypatch, tmp_path, verb, state,
                                                                             text, keys):
    """With broadcast input on, a key sent without suppressing it lands in every pane of the group: a prompt meant
    for one agent would run in the others' shells."""
    b = bridge_over(monkeypatch, tmp_path, state)
    if verb == "answer":
        b.latest["groups"][0]["rows"][0]["question"] = ASKED
    group = []
    b.app = App(BroadcastPane(group))
    mate = BroadcastPane(group)
    asyncio.run(b.act("abc", verb, text, sidebar.FROM_MAC))
    assert b.app.pane.typed == keys
    assert mate.typed == []
