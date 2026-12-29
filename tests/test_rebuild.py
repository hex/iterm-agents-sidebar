"""How the bridge takes its readings: off the event loop, and once per burst.

A process listing costs tens of milliseconds and every exec is inspected by
the endpoint agents, so a rebuild must not block the loop while it runs and a
burst of layout changes must not fan out into a listing each.
"""
import asyncio
import functools
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import types
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import iterm_fakes  # noqa: E402
from iterm_fakes import Api, Colour, TakesKeys  # noqa: E402

spec = importlib.util.spec_from_file_location(
    "sidebar", Path(__file__).resolve().parent.parent / "sidebar.py")
sidebar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sidebar)


@pytest.fixture(autouse=True)
def own_settings(monkeypatch, tmp_path):
    """Every rebuild reads the panel's settings, Claude's and the codex
    plugin's job store, and an omp row omp's own files: point all of them at
    this test's own directory, never at this machine's."""
    monkeypatch.setattr(sidebar, "SETTINGS_FILE", tmp_path / "agents-sidebar-settings.json")
    monkeypatch.setattr(sidebar, "CLAUDE_SETTINGS", str(tmp_path / "claude-settings.json"))
    monkeypatch.setattr(sidebar, "CODEX_JOBS_DIR", str(tmp_path / "codex-jobs"))
    monkeypatch.setattr(sidebar.omp, "TERMINALS_DIR", str(tmp_path / "omp-terminals"))
    monkeypatch.setattr(sidebar.omp, "read_session",
                        functools.partial(sidebar.omp.read_session, models_db=str(tmp_path / "omp-models.db")))


class NoWindows:
    terminal_windows = ()
    current_terminal_window = None
    app_active = None

    def get_session_by_id(self, session_id):
        return None

    async def async_refresh(self):
        pass


class Quiet:
    def __init__(self):
        self.typed_shots = {}

    def broadcast(self, frame):
        pass


def bridge(monkeypatch, readings, started=None):
    """A Bridge over no iTerm2; `started` is the process listing's start time by pid."""
    def read_system():
        readings.append(1)
        return ({}, started or {}, {}, {}), {}, {}, {}, {}, {}
    monkeypatch.setattr(sidebar, "read_system", read_system)
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()
    b.status = sidebar.tabstatus.Writer(invoke=no_status)
    return b


async def no_status(name, args):
    """iTerm2's status functions over sessions that show none."""
    return {"status": None, "dot_color": None}


class GoneAway(NoWindows):
    """iTerm2 refreshes, then cannot say whether it is the active app."""
    @property
    def app_active(self):
        raise ConnectionError("iTerm2 closed the connection")


def test_a_rebuild_that_fails_after_its_snapshot_is_not_counted_as_fresh(monkeypatch, capsys):
    """Only a rebuild that ran every step is current."""
    b = bridge(monkeypatch, [])
    b.app = GoneAway()
    asyncio.run(b.rebuild_or_report())
    assert b.healthy() is False
    assert capsys.readouterr().out == "sidebar: rebuild failed: ConnectionError('iTerm2 closed the connection')\n"


def test_the_process_listing_is_read_off_the_event_loop(monkeypatch):
    seen = []

    def read_system():
        try:
            asyncio.get_running_loop()
            seen.append("on the loop")
        except RuntimeError:
            seen.append("in a thread")
        return ({}, {}, {}, {}), {}, {}, {}, {}, {}
    monkeypatch.setattr(sidebar, "read_system", read_system)
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()
    asyncio.run(b.rebuild())
    assert seen == ["in a thread"]


def test_rebuilds_asked_for_during_a_rebuild_fold_into_one_more(monkeypatch):
    """A tab opening fires several layout events in a row. The rebuild under
    way finishes, one more runs to catch what changed, and that is all."""
    readings = []
    b = bridge(monkeypatch, readings)

    async def burst():
        await asyncio.gather(*(b.rebuild() for _ in range(5)))
    asyncio.run(burst())
    assert len(readings) == 2


class Session(TakesKeys):
    """A session whose variable reads each take a turn of the loop, so the
    test can see whether they were issued together or one after another."""
    in_flight = 0
    most_in_flight = 0
    session_id = "s1"

    async def async_get_variable(self, name):
        Session.in_flight += 1
        Session.most_in_flight = max(Session.most_in_flight, Session.in_flight)
        await asyncio.sleep(0)
        Session.in_flight -= 1
        if name == "path":
            return "/Users/x/atlas"
        return None


class Tab:
    tab_id = "t1"
    tmux_connection_id = None
    sessions = (Session(),)
    minimized_sessions = ()


class Window:
    window_id = "w1"
    tabs = (Tab(),)


class OneSession(NoWindows):
    terminal_windows = (Window(),)


def test_a_sessions_variables_are_read_together(monkeypatch):
    """Each read is a round trip to iTerm2; issued one at a time they cost
    a session's worth of latency times the variable count, every rebuild."""
    readings = []
    b = bridge(monkeypatch, readings)
    b.app = OneSession()
    rows = asyncio.run(b.read_sessions())
    assert rows[0]["path"] == "/Users/x/atlas"
    assert Session.most_in_flight == len(sidebar.SESSION_VARIABLES)


def test_a_maximized_pane_leaves_the_panes_it_hides_their_rows_and_their_places(monkeypatch):
    """The phone's terminal maximizes the pane it shows, and the next one it steps to is one of those hidden."""
    b = bridge(monkeypatch, [])
    left, middle, right = (type("Pane", (Session,), {"session_id": sid})() for sid in ("left", "middle", "right"))

    def shows(sessions, minimized):
        tab = type("Tab3", (Tab,), {"sessions": sessions, "minimized_sessions": minimized})
        window = type("W", (Window,), {"tabs": (tab(),)})
        b.app = type("A", (NoWindows,), {"terminal_windows": (window(),)})()
        b.rows = asyncio.run(b.read_sessions())
        return [(row["session_id"], row["pane_index"]) for row in b.rows]
    split = [("left", 1), ("middle", 2), ("right", 3)]
    assert shows((left, middle, right), ()) == split
    assert shows((right,), (left, middle)) == split
    assert shows((middle,), (right, left)) == split


class CodexSession(Session):
    session_id = "s2"

    async def async_get_variable(self, name):
        if name == "user.codexState":
            return json.dumps({"state": "idle", "pid": os.getpid(), "ts": 1789480900,
                               "session": "codex-1", "model": "gpt-6-astra",
                               "transcript_path": "/Users/x/.codex/sessions/rollout-x.jsonl"})
        return None


class CodexTab(Tab):
    sessions = (CodexSession(),)


class CodexWindow(Window):
    tabs = (CodexTab(),)


class OneCodexSession(NoWindows):
    terminal_windows = (CodexWindow(),)


def test_a_codex_rollout_is_read_off_the_event_loop(monkeypatch):
    """The rollout is a file on disk like the rest, and its path comes from
    the pane, so a slow one must not hold every other row."""
    seen = []

    def read_session(path):
        try:
            asyncio.get_running_loop()
            seen.append("on the loop")
        except RuntimeError:
            seen.append("in a thread")
        return {"effort": None, "context": None}
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.codex, "read_session", read_session)
    b.app = OneCodexSession()
    asyncio.run(b.read_sessions())
    assert seen == ["in a thread"]


def test_a_rebuild_that_fails_is_reported_and_the_daemon_carries_on(monkeypatch, capsys):
    """The first rebuild runs before the panel registers, so one reading that
    raises must cost that frame and nothing else."""
    def read_system():
        raise RuntimeError("ps went away")
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", read_system)
    asyncio.run(b.rebuild_or_report())
    assert capsys.readouterr().out == "sidebar: rebuild failed: RuntimeError('ps went away')\n"


class OmpSession(Session):
    session_id = "s3"

    async def async_get_variable(self, name):
        return {"autoName": "π ! Fix login", "jobName": "bun", "path": "/Users/x/atlas"}.get(name)


class OmpTab(Tab):
    sessions = (OmpSession(),)


class OmpWindow(Window):
    tabs = (OmpTab(),)


class OneOmpSession(NoWindows):
    terminal_windows = (OmpWindow(),)


def test_a_pane_titled_by_omp_is_an_omp_row_in_the_state_its_title_gives(monkeypatch):
    """omp reports through no hook, so its title is all the daemon has."""
    b = bridge(monkeypatch, [])
    b.app = OneOmpSession()
    [row] = asyncio.run(b.read_sessions())
    assert (row["provider"], row["agent_state"], row["topic"]) == ("omp", "blocked", "Fix login")


class OmpSessionWithAJob(OmpSession):
    async def async_get_variable(self, name):
        if name == "jobPid":
            return 4242
        return await super().async_get_variable(name)


def one_session(session):
    tab = type("OneTab", (Tab,), {"sessions": (session,)})
    window = type("OneWindow", (Window,), {"tabs": (tab(),)})
    return type("OnePane", (NoWindows,), {"terminal_windows": (window(),)})()


def test_an_omp_row_is_the_process_iterm2_names_as_the_panes_job(monkeypatch):
    """omp publishes no pid, and ps calls it bun; iTerm2 knows the pane's
    foreground job, which is where the row's start time comes from."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system",
                        lambda: (({}, {4242: 1789980000}, {}, {}), {}, {}, {}, {}, {}))
    b.app = one_session(OmpSessionWithAJob())
    [row] = asyncio.run(b.read_sessions())
    assert row["started_at"] == 1789980000


def test_a_job_pid_that_is_no_pid_leaves_the_omp_row_without_a_process(monkeypatch):
    class Odd(OmpSession):
        async def async_get_variable(self, name):
            return True if name == "jobPid" else await super().async_get_variable(name)
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system",
                        lambda: (({}, {1: 1789980000}, {}, {}), {}, {}, {}, {}, {}))
    b.app = one_session(Odd())
    [row] = asyncio.run(b.read_sessions())
    assert row["started_at"] is None


def test_a_light_session_never_asks_what_its_busiest_process_is_called(monkeypatch):
    """A plain login shell is `-zsh` in ps, so its args name no program;
    asking the kernel every rebuild for a row nobody is shown would cost a ps."""
    b = bridge(monkeypatch, [])
    resources = {4242: (1, 0.5, 9000, "ttys001")}
    monkeypatch.setattr(sidebar, "read_system",
                        lambda: (({}, {4242: 1789980000}, {}, {}), {}, resources, {4242: None}, {}, {}))
    asked = []
    monkeypatch.setattr(sidebar, "read_program_names", lambda pids: asked.append(pids) or {})
    b.app = one_session(OmpSessionWithAJob())
    [row] = asyncio.run(b.read_sessions())
    assert row["heavy"] == [] and row["usage"] == {}
    assert asked == []


class OmpSessionOnATerminal(OmpSession):
    async def async_get_variable(self, name):
        return "/dev/ttys008" if name == "tty" else await super().async_get_variable(name)


def test_an_omp_row_takes_its_model_and_effort_from_omps_session_off_the_loop(monkeypatch):
    seen = []

    def read_session(terminals_dir, tty):
        try:
            asyncio.get_running_loop()
            seen.append("on the loop")
        except RuntimeError:
            seen.append((terminals_dir, tty))
        return {"model": "gpt-5.6-luna", "effort": "high", "context": 16, "cost": 1.75,
                "doing": "Validate shell scripts", "jobs": ["cd /Users/x/atlas && ssh crawler ./force.sh"],
                "agents": [{"id": "DocsReview", "type": "scout", "since": 1789993123.47, "ended": None,
                            "model": "gpt-6-astra", "effort": "high", "context": 14, "cost": 0.02,
                            "doing": "Reading README"}]}
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.omp, "read_session", read_session)
    b.app = one_session(OmpSessionOnATerminal())
    [row] = asyncio.run(b.read_sessions())
    assert seen == [(sidebar.omp.TERMINALS_DIR, "/dev/ttys008")]
    assert (row["model"], row["effort"], row["context"]) == ("gpt-5.6-luna", "high", 16)
    assert row["details"] == {"cost": 1.75}
    assert row["doing"] == "Validate shell scripts"
    # As a Claude Code shell reads: the command past its setup, whole on hover.
    assert row["shells"] == [{"label": "ssh crawler ./force.sh",
                              "command": "cd /Users/x/atlas && ssh crawler ./force.sh"}]
    # Named as omp names it, its kind where a Claude subagent has its type.
    assert row["subagents"] == [{"id": "DocsReview", "name": "DocsReview", "type": "scout", "since": 1789993123.47,
                                 "ended": None, "model": "gpt-6-astra", "effort": "high", "context": 14,
                                 "cost": 0.02, "doing": "Reading README", "provider": "omp", "depth": 0}]
    assert row["agents"] == 1


def test_an_omp_row_that_has_cost_nothing_yet_reports_no_cost(monkeypatch):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.omp, "read_session", lambda *_: {
        "model": None, "effort": None, "context": None, "cost": None, "doing": None, "jobs": [], "agents": []})
    b.app = one_session(OmpSessionOnATerminal())
    [row] = asyncio.run(b.read_sessions())
    assert row["details"] == {}


def test_an_omp_pane_inside_tmux_is_on_the_terminal_tmux_gave_it(monkeypatch):
    class InTmux(OmpSession):
        async def async_get_variable(self, name):
            return 72 if name == "tmuxWindowPane" else await super().async_get_variable(name)
    seen = []
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {72: {"tty": "ttys011", "path": "/Users/x/atlas", "server": 1111,
                                "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar.omp, "read_session",
                        lambda _, tty: seen.append(tty) or {"model": None, "effort": None,
                                                            "context": None, "cost": None, "doing": None, "jobs": [], "agents": []})
    b.app = one_session(InTmux())
    asyncio.run(b.read_sessions())
    assert seen == ["ttys011"]


def test_an_omp_pane_iterm2_names_no_terminal_for_is_on_its_processs_terminal(monkeypatch):
    """The process listing knows the terminal of every pid, and the omp row
    has one, so nothing hangs on a variable iTerm2 may leave empty."""
    seen = []
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {}, {4242: (1, 0.0, 0, "ttys014")}, {}, {}, {}))
    monkeypatch.setattr(sidebar.omp, "read_session",
                        lambda _, tty: seen.append(tty) or {"model": None, "effort": None,
                                                            "context": None, "cost": None, "doing": None, "jobs": [], "agents": []})
    b.app = one_session(OmpSessionWithAJob())
    asyncio.run(b.read_sessions())
    assert seen == ["ttys014"]


class PaneOnATerminal(Session):
    """A pane iTerm2 names a terminal for, and tmux a pane of its own when
    `tmux_pane` is set."""
    tmux_pane = None

    async def async_get_variable(self, name):
        if name == "tty":
            return "/dev/ttys008"
        if name == "tmuxWindowPane":
            return self.tmux_pane
        return await super().async_get_variable(name)


class TmuxPaneOnATerminal(PaneOnATerminal):
    tmux_pane = 72


def test_each_row_is_on_the_terminal_a_script_in_its_pane_runs_on(monkeypatch):
    """`agents-sidebar wait current` finds its pane by this. A pane tmux
    drives is on tmux's terminal for it, not the one iTerm2 names."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {72: {"tty": "ttys011", "path": "/Users/x/atlas", "server": 1111,
                                "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    terminals = []
    for pane in (PaneOnATerminal(), TmuxPaneOnATerminal(), Session()):
        b.app = one_session(pane)
        [row] = asyncio.run(b.read_sessions())
        terminals.append(row["tty"])
    assert terminals == ["ttys008", "ttys011", None]


OMP_TOLD = {"model": "gpt-5.6-luna", "effort": "high", "context": 16, "cost": 1.75,
            "doing": "Validate shell scripts", "jobs": [], "agents": []}


class OmpReporting(OmpSession):
    """An omp pane whose extension published state: the title says idle,
    the extension that it waits on an approval."""
    reported = {"state": "blocked", "pid": os.getpid(), "session": "019a0c5e-7d1e-7c55-9a53-2f6f0c1d8e11",
                "blocked_since": 1789480800, "question": {"tool": "bash", "summary": "git push", "id": "ab12"}}

    async def async_get_variable(self, name):
        if name == "user.ompState":
            return json.dumps(dict(self.reported, ts=round(time.time())))
        if name == "autoName":
            return "π > Fix login"
        return await super().async_get_variable(name)


def test_an_omp_pane_its_extension_reports_on_takes_its_state_from_the_extension(monkeypatch):
    """The extension's report outranks the title, and omp's own files still
    give the card its model, effort, context and cost."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system",
                        lambda: (({}, {os.getpid(): 1789980000}, {}, {}), {}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar.omp, "read_session", lambda *_: OMP_TOLD)
    b.app = one_session(OmpReporting())
    [row] = asyncio.run(b.read_sessions())
    assert (row["provider"], row["agent_state"], row["topic"]) == ("omp", "blocked", "Fix login")
    assert row["question"] == {"tool": "bash", "summary": "git push", "id": "ab12"}
    assert row["blocked_since"] == 1789480800
    assert row["started_at"] == 1789980000
    assert (row["model"], row["effort"], row["context"], row["details"]) == ("gpt-5.6-luna", "high", 16,
                                                                           {"cost": 1.75})
    assert row["doing"] == "Validate shell scripts"


class OmpReportedThenDied(OmpReporting):
    """The omp that published this state was killed, so it never cleared it."""
    reported = dict(OmpReporting.reported, state="working", pid=999999)


def test_an_omp_started_again_in_its_pane_is_not_the_run_that_died(monkeypatch):
    """Until the new run's extension reports, its title speaks for it."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.omp, "read_session", lambda *_: OMP_TOLD)
    b.app = one_session(OmpReportedThenDied())
    [row] = asyncio.run(b.read_sessions())
    assert (row["provider"], row["agent_state"], row["question"]) == ("omp", "idle", None)


def test_a_dead_omp_whose_pane_moved_on_reads_exited(monkeypatch):
    class Gone(OmpReportedThenDied):
        async def async_get_variable(self, name):
            return "x@host:~/atlas" if name == "autoName" else await super().async_get_variable(name)
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.omp, "read_session", lambda *_: OMP_TOLD)
    b.app = one_session(Gone())
    [row] = asyncio.run(b.read_sessions())
    assert (row["provider"], row["agent_state"]) == ("omp", "exited")


class ClaudeSessionIterm2Misplaced(Session):
    """A Claude pane iTerm2 files under another directory: a pushed working
    directory sticks there, and the poller stops correcting it."""
    session_id = "s4"

    async def async_get_variable(self, name):
        if name == "user.claudeState":
            return json.dumps({"state": "idle", "pid": 4343, "ts": 1789480900,
                               "session": "c4"})
        if name == "path":
            return "/Users/x/.claude-sessions/wap@testing-infrastructure"
        return None


def test_a_claude_row_stands_in_the_directory_its_agent_reports(monkeypatch, tmp_path):
    """Two live sessions both carded as a third, idle one (a colleague's
    panel, 2026-09-26): iTerm2's path is wherever the pane was last told it
    was, and Claude Code's own statusline says where the session runs."""
    b = bridge(monkeypatch, [], started={4343: 1789480000})
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    (tmp_path / "4343.json").write_text(json.dumps({
        "session_id": "c4",
        "workspace": {"current_dir": "/Users/x/Documents/proiect-master",
                      "project_dir": "/Users/x/.claude-sessions/proiect-master"}}))
    b.app = one_session(ClaudeSessionIterm2Misplaced())
    rows = asyncio.run(b.read_sessions())
    assert rows[0]["path"] == "/Users/x/.claude-sessions/proiect-master"
    [card] = sidebar.snapshot(rows)["groups"][0]["rows"]
    assert card["label"] == "proiect-master"


def test_a_claude_row_without_a_statusline_keeps_the_path_iterm2_reports(monkeypatch, tmp_path):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    b.app = one_session(ClaudeSessionIterm2Misplaced())
    [row] = asyncio.run(b.read_sessions())
    assert row["path"] == "/Users/x/.claude-sessions/wap@testing-infrastructure"


class ClaudeBehindAnEditor(Session):
    """A live Claude whose pane has an editor in its tty's foreground group."""
    session_id = "s7"

    async def async_get_variable(self, name):
        if name == "user.claudeState":
            return json.dumps({"state": "idle", "pid": os.getpid(), "ts": time.time(),
                               "session": "c7"})
        if name == "tty":
            return "/dev/ttys007"
        return None


def test_a_claude_row_says_what_is_in_front_of_its_agent_on_its_panes_terminal(monkeypatch, tmp_path):
    """Read off the rebuild's one process listing: the agent's process group
    against its terminal's foreground group, named by that group's leader."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {}, {}, {}, {9200: "nvim /tmp/claude-prompt.md"},
        {os.getpid(): (9100, 9200, "ttys007"), 9200: (9200, 9200, "ttys007")}))
    b.app = one_session(ClaudeBehindAnEditor())
    [row] = asyncio.run(b.read_sessions())
    assert (row["agent_pid"], row["tty"], row["in_front"]) == (os.getpid(), "ttys007", "nvim")
    card = sidebar.find_row(sidebar.snapshot([row]), "s7")
    assert sidebar.prompt_refusal(card) == "nvim is in front"


class ClaudeWithItsDetailFiled(Session):
    """A live Claude whose state was over the variable's ceiling, as a Stop
    listing what it has scheduled makes it."""
    session_id = "s8"
    stamp = time.time()

    async def async_get_variable(self, name):
        if name == "user.claudeState":
            return json.dumps({"state": "idle", "pid": os.getpid(), "ts": self.stamp,
                               "session": "c8", "detail": True})
        return None


def test_a_claude_card_carries_the_prompts_its_session_has_scheduled(monkeypatch, tmp_path):
    crons = [{"id": "b63d99f2", "schedule": "26 13 5 11 *", "recurring": False, "prompt": "one shot"},
             {"id": "20c147b9", "schedule": "31 13 * * *", "recurring": False, "prompt": "wake me"}]
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    listed = datetime(2026, 11, 5, 13, 20).timestamp()
    (tmp_path / "c8.published").write_text(json.dumps(
        {"state": "idle", "pid": os.getpid(), "ts": ClaudeWithItsDetailFiled.stamp, "session": "c8",
         "agents": 0, "subagents": [], "question": None, "tasks": [], "crons": crons, "crons_at": listed}))
    b = bridge(monkeypatch, [])
    b.app = one_session(ClaudeWithItsDetailFiled())
    [row] = asyncio.run(b.read_sessions())
    assert (row["crons"], row["crons_at"]) == (crons, listed)
    now = datetime(2026, 11, 5, 13, 27).timestamp()
    assert sidebar.find_row(sidebar.snapshot([row], now=now), "s8")["crons"] == [
        dict(crons[0], next=datetime(2026, 11, 5, 13, 26).timestamp(), due=True, when="due"),
        dict(crons[1], next=datetime(2026, 11, 5, 13, 31).timestamp(), when="once at 13:31")]


class CodexReopened(Session):
    """A pane whose Codex exited and was started again: the variable still
    holds the old run's state, whose pid is gone, and the new run publishes
    nothing until its first prompt."""
    session_id = "s5"

    async def async_get_variable(self, name):
        if name == "user.codexState":
            return json.dumps({"state": "idle", "pid": 999999, "ts": 1789480900,
                               "session": "codex-old", "model": "gpt-6-astra",
                               "transcript_path": "/Users/x/.codex/sessions/rollout-old.jsonl"})
        if name == "jobName":
            return "codex"
        return None


def test_a_codex_started_again_in_its_pane_is_not_the_run_that_exited(monkeypatch):
    """Seen 2026-09-29: a Codex quit and relaunched in the same pane read
    EXITED, since the dead run's state was all the pane had published."""
    b = bridge(monkeypatch, [])
    b.app = one_session(CodexReopened())
    [row] = asyncio.run(b.read_sessions())
    assert (row["provider"], row["agent_job"], row["agent_state"]) == ("openai", True, None)
    assert row["conversation"] is None


def test_a_dead_codex_whose_pane_moved_on_still_reads_exited(monkeypatch):
    class Gone(CodexReopened):
        async def async_get_variable(self, name):
            return None if name == "jobName" else await super().async_get_variable(name)
    b = bridge(monkeypatch, [])
    b.app = one_session(Gone())
    [row] = asyncio.run(b.read_sessions())
    assert row["agent_state"] == "exited"


class CodexOnADaemon(CodexReopened):
    """A Codex whose hooks run in the app-server daemon an earlier Codex
    started: they find no terminal, so they file the state under the session
    and the pane's variable keeps the dead run's."""
    session_id = "s6"

    async def async_get_variable(self, name):
        if name == "path":
            return "/Users/x/atlas"
        if name == "tty":
            return "/dev/ttys007"
        return await super().async_get_variable(name)


def filed(directory, session, cwd, ts, state="working"):
    (directory / f"{session}.published").write_text(json.dumps(
        {"state": state, "pid": None, "session": session, "ts": ts, "cwd": cwd,
         "agents": 0, "subagents": [], "model": "gpt-6-astra",
         "transcript_path": f"/Users/x/.codex/sessions/rollout-{session}.jsonl"}))


def codex_started():
    """When the pane's Codex started: filings are placed around it, and a
    working state older than the panel's staleness window reads unknown, so
    it is read at each test's own start, never once for the whole module."""
    return int(time.time()) - 60


def codex_pane(monkeypatch, tmp_path, started=None):
    started = codex_started() if started is None else started
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {os.getpid(): started}, {}, {}), {}, {os.getpid(): (1, 0.0, 0, "ttys007")},
        {os.getpid(): "codex"}, {}, {}))
    b.app = one_session(CodexOnADaemon())
    return b


def test_a_codex_whose_hooks_find_no_terminal_is_read_from_its_filed_state(monkeypatch, tmp_path):
    """Seen 2026-09-29: a Codex started while an earlier one's app-server
    daemon was still up worked five minutes on a bare card. Its hooks ran in
    that daemon, found no terminal, and never reached the pane."""
    filed(tmp_path, "codex-new", "/Users/x/atlas", ts=codex_started() + 20)
    [row] = asyncio.run(codex_pane(monkeypatch, tmp_path).read_sessions())
    assert (row["provider"], row["agent_state"], row["conversation"]) == ("openai", "working", "codex-new")
    assert row["rollout"] == "/Users/x/.codex/sessions/rollout-codex-new.jsonl"


def test_a_codex_that_moved_into_another_folder_is_still_its_panes(monkeypatch, tmp_path):
    """Seen 2026-11-24: a Codex sent to work in a worktree filed that folder from then on, and its pane, still
    in the folder Codex started in, sat on a bare card through a working turn. Its rollout opens with where
    it started."""
    states = tmp_path / "states"
    states.mkdir()
    rollout = tmp_path / "rollout-codex-moved.jsonl"
    rollout.write_text(json.dumps({"type": "session_meta", "payload": {"id": "codex-moved", "cwd": "/Users/x/atlas"}})
                       + "\n" + json.dumps({"type": "turn_context", "payload": {"cwd": "/Users/x/atlas/worktrees/fix"}})
                       + "\n")
    (states / "codex-moved.published").write_text(json.dumps(
        {"state": "working", "pid": None, "session": "codex-moved", "ts": codex_started() + 20,
         "cwd": "/Users/x/atlas/worktrees/fix", "agents": 0, "subagents": [], "model": "gpt-6-astra",
         "transcript_path": str(rollout)}))
    [row] = asyncio.run(codex_pane(monkeypatch, states).read_sessions())
    assert (row["agent_state"], row["conversation"]) == ("working", "codex-moved")


def test_a_codex_that_started_in_another_folder_and_moved_here_is_not_this_panes(monkeypatch, tmp_path):
    states = tmp_path / "states"
    states.mkdir()
    rollout = tmp_path / "rollout-codex-visitor.jsonl"
    rollout.write_text(json.dumps({"type": "session_meta", "payload": {"id": "codex-visitor", "cwd": "/Users/x/beacon"}})
                       + "\n")
    (states / "codex-visitor.published").write_text(json.dumps(
        {"state": "working", "pid": None, "session": "codex-visitor", "ts": codex_started() + 20,
         "cwd": "/Users/x/atlas", "agents": 0, "subagents": [], "model": "gpt-6-astra",
         "transcript_path": str(rollout)}))
    [row] = asyncio.run(codex_pane(monkeypatch, states).read_sessions())
    assert (row["agent_state"], row["conversation"]) == (None, None)


def test_two_filed_codex_sessions_in_one_directory_pair_with_neither(monkeypatch, tmp_path):
    filed(tmp_path, "codex-a", "/Users/x/atlas", ts=codex_started() + 20)
    filed(tmp_path, "codex-b", "/Users/x/atlas", ts=codex_started() + 27)
    [row] = asyncio.run(codex_pane(monkeypatch, tmp_path).read_sessions())
    assert (row["agent_state"], row["conversation"]) == (None, None)


def test_a_codex_plugin_job_in_the_same_directory_does_not_hide_the_panes_codex(monkeypatch, tmp_path):
    """Seen 2026-10-05: a /codex:rescue from a Claude session in the same
    directory filed its own Codex state there, and the pane's Codex sat on a
    bare card for as long as the job ran. A job's Codex runs in the plugin's
    own app-server, never in a pane, and the plugin names it by threadId."""
    states, jobs = tmp_path / "states", tmp_path / "jobs" / "atlas-0123456789abcdef"
    states.mkdir()
    jobs.mkdir(parents=True)
    filed(states, "codex-pane", "/Users/x/atlas", ts=codex_started() + 20)
    filed(states, "codex-job", "/Users/x/atlas", ts=codex_started() + 27)
    (jobs / "state.json").write_text(json.dumps({"version": 1, "jobs": [
        {"id": "task-aaa-111", "sessionId": "claude-session", "status": "running",
         "threadId": "codex-job", "pid": None}]}))
    monkeypatch.setattr(sidebar, "CODEX_JOBS_DIR", str(tmp_path / "jobs"))
    [row] = asyncio.run(codex_pane(monkeypatch, states).read_sessions())
    assert (row["agent_state"], row["conversation"]) == ("working", "codex-pane")


def test_a_filed_codex_session_older_than_the_panes_codex_is_not_its(monkeypatch, tmp_path):
    filed(tmp_path, "codex-old", "/Users/x/atlas", ts=codex_started() - 5000)
    filed(tmp_path, "codex-elsewhere", "/Users/x/beacon", ts=codex_started() + 20)
    [row] = asyncio.run(codex_pane(monkeypatch, tmp_path).read_sessions())
    assert (row["agent_state"], row["conversation"]) == (None, None)


def test_a_codex_card_is_named_as_codex_named_its_thread(monkeypatch, tmp_path):
    import sqlite3
    db = tmp_path / "state_5.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE threads (id TEXT PRIMARY KEY, name TEXT)")
    conn.execute("INSERT INTO threads VALUES ('codex-1', 'Inspect brief and execute tasks')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(sidebar.codex, "STATE_DB", str(db))
    b = bridge(monkeypatch, [])
    b.app = OneCodexSession()
    [row] = asyncio.run(b.read_sessions())
    assert row["topic"] == "Inspect brief and execute tasks"


def test_a_newer_mirror_release_rides_every_snapshot_and_an_absent_one_leaves_no_key(monkeypatch):
    """`latest` is rebuilt from scratch each cycle, so the offer has to be
    copied in every time; and a panel that is current sees no key at all,
    rather than a null to interpret."""
    monkeypatch.setattr(sidebar, "read_system", lambda: (({}, {}, {}, {}), {}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()
    asyncio.run(b.rebuild())
    assert "update" not in b.latest
    b.update = "2026.09.20"
    asyncio.run(b.rebuild())
    assert b.latest["update"] == "2026.09.20"


def test_the_refresh_button_asks_the_mirror_for_a_release_too(monkeypatch):
    """Asked 2026-09-22: a daily check is too slow when a friend has just
    been told a release is out. The reload button's account read now also
    checks the mirror, and the reloaded page sees the offer at once."""
    class Meters:
        def read_now(self, now, check):
            return {"accounts": []}
    b = sidebar.Bridge(None, Quiet(), Meters())
    b.latest = {"groups": []}
    monkeypatch.setattr(sidebar.update, "origin", lambda here: "https://example.com/mirror.git")
    monkeypatch.setattr(sidebar.update, "check", lambda mirror: "2027.01.1")
    monkeypatch.setattr(sidebar, "version", lambda: "2026.09.28")
    b.account_op("read", {}, lambda: None)
    assert b.update == "2027.01.1"
    assert b.latest["update"] == "2027.01.1"
    monkeypatch.setattr(sidebar.update, "check", lambda mirror: None)
    b.account_op("read", {}, lambda: None)
    assert b.update is None and "update" not in b.latest


def test_each_rebuild_decides_the_alerts_and_carries_them_out(monkeypatch, tmp_path):
    """The daemon, not a page, turns a change it read into a sound and a banner,
    under the settings on disk at that moment."""
    settings = tmp_path / "settings.json"
    settings.write_text(json.dumps({"notify_done": False, "sound_blocked": False}))
    monkeypatch.setattr(sidebar, "SETTINGS_FILE", settings)
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    readings = iter([{"groups": [{"name": "AGENTS", "rows": [{"session_id": "a", "state": "working", "working_since": 100, "depth": 0},
                                           {"session_id": "b", "state": "working", "working_since": 100, "depth": 0}]}]},
                     {"groups": [{"name": "AGENTS", "rows": [{"session_id": "a", "state": "blocked", "depth": 0},
                                           {"session_id": "b", "state": "idle", "depth": 0}]}]}])
    monkeypatch.setattr(sidebar, "snapshot", lambda *_, **__: next(readings))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()
    done = []

    class Player:
        async def play(self, session_id, kind, settings):
            done.append(("sound", session_id, kind))

    async def notify(session_id, kind):
        done.append(("notify", session_id, kind))
    b.player = Player()
    b.notify = notify

    async def two_rebuilds():
        await b._rebuild_once()
        await b._rebuild_once()
        await asyncio.sleep(0)
    asyncio.run(two_rebuilds())
    assert sorted(done) == [("notify", "a", "blocked"), ("sound", "b", "done")]
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged == ["alert notify a blocked", "alert sound b done"]


#: When a Codex prompt opened, and the approved command's shell under the
#: shared daemon: `/bin/zsh -lc <command>`, as Codex 0.159 spawns it.
ASKED_AT = int(time.time()) - 30
DAEMON, SHELL = 65418, 87940
GATED = {"tool": "Bash", "summary": "bash tests/codex-watcher/run.sh"}


def approved(args=f"/bin/zsh -lc bash tests/codex-watcher/run.sh", started=ASKED_AT + 8,
             parent_program="codex", question=GATED):
    return sidebar.approved_codex_command(
        question, ASKED_AT, {SHELL: args}, {SHELL: started},
        {SHELL: (DAEMON, 0.0, 0, None), DAEMON: (1, 0.0, 0, None)}, {DAEMON: parent_program})


def test_an_approved_codex_command_is_seen_running_under_codex():
    assert approved() is True
    assert approved(question=dict(GATED, summary=GATED["summary"] + "…")) is True


def test_a_command_started_before_the_prompt_is_not_its_answer():
    assert approved(started=ASKED_AT - 60) is False


def test_the_same_command_outside_codex_is_not_its_answer():
    assert approved(parent_program="zsh") is False


def test_another_command_is_not_its_answer():
    assert approved(args="/bin/zsh -lc git status") is False


def test_a_question_that_names_no_command_is_never_answered_this_way():
    assert approved(question={"tool": "Bash", "summary": ""}) is False
    assert approved(question={"header": "Pick", "question": "Which?", "options": []}) is False


def test_a_clipped_command_still_matches_what_runs():
    long = "bash tests/" + "x" * 300
    assert approved(args=f"/bin/zsh -lc {long}",
                    question={"tool": "Bash", "summary": long[:199] + "…"}) is True


class CodexAsking(Session):
    """A live Codex pane whose hook last said blocked on a command prompt."""
    session_id = "s7"

    async def async_get_variable(self, name):
        if name == "user.codexState":
            return json.dumps({"state": "blocked", "pid": os.getpid(), "ts": ASKED_AT,
                               "session": "codex-asking", "model": "gpt-6-astra",
                               "blocked_since": ASKED_AT, "question": GATED,
                               "transcript_path": "/Users/x/.codex/sessions/rollout-asking.jsonl"})
        if name == "jobName":
            return "codex"
        return None


class CodexReview(CodexAsking):
    question = {"tool": "mcp__unity__execute_code", "summary": "Run code", "id": "a" * 32}
    reviewing = True
    open_gate = True

    async def async_get_variable(self, name):
        value = await super().async_get_variable(name)
        if name != "user.codexState":
            return value
        state = json.loads(value)
        state["question"] = self.question
        state["ts"] = ASKED_AT + 5
        if not self.open_gate:
            state.update(state="working", question=None, blocked_since=None)
        elif self.reviewing:
            state["under_review"] = True
        return json.dumps(state)


def review_card(monkeypatch):
    b = bridge(monkeypatch, [])
    pane = CodexReview()
    b.app = one_session(pane)
    b.marks.swept = True
    b.tab_colours.adopted = True
    alerts = []
    b.alert = lambda decisions, settings: alerts.extend(decisions)
    sidebar.SETTINGS_FILE.write_text(json.dumps({"sound": True, "sound_blocked": True,
                                                "notify": True, "notify_blocked": True}))

    def at(seconds):
        monkeypatch.setattr(time, "time", lambda: ASKED_AT + seconds)
        asyncio.run(b._rebuild_once())
        [row] = [row for group in b.latest["groups"] for row in group["rows"]]
        return row
    return pane, at, alerts


def test_codex_review_waits_from_the_gate_time_until_twelve_seconds(monkeypatch):
    pane, at, alerts = review_card(monkeypatch)
    held = at(11)
    assert held["state"] == "working"
    assert "question" not in held and "blocked_since" not in held
    waiting = at(12)
    assert (waiting["state"], waiting["blocked_since"], waiting["question"]) == ("blocked", ASKED_AT, pane.question)
    assert alerts == [("sound", "s7", "blocked"), ("notify", "s7", "blocked")]


def test_codex_review_stamped_ahead_of_the_daemon_clock_waits_immediately(monkeypatch):
    pane, at, alerts = review_card(monkeypatch)
    pane.open_gate = False
    at(-6)
    pane.open_gate = True
    waiting = at(-5)
    assert waiting["state"] == "blocked"
    assert (waiting["blocked_since"], waiting["question"]) == (ASKED_AT, pane.question)
    assert alerts == [("sound", "s7", "blocked"), ("notify", "s7", "blocked")]


def test_codex_review_hold_includes_the_instant_the_gate_opens(monkeypatch):
    _, at, _ = review_card(monkeypatch)
    assert at(0)["state"] == "working"


def test_codex_gate_without_review_waits_immediately(monkeypatch):
    pane, at, _ = review_card(monkeypatch)
    pane.reviewing = False
    assert at(0)["state"] == "blocked"


def test_codex_review_that_finishes_in_time_never_alerts(monkeypatch):
    pane, at, alerts = review_card(monkeypatch)
    pane.open_gate = False
    before = at(0)
    pane.open_gate = True
    during = at(8)
    pane.open_gate = False
    after = at(13)
    assert alerts == []
    assert [row["state"] for row in (before, during, after)] == ["working"] * 3


def test_a_codex_card_stops_waiting_once_its_approved_command_runs(monkeypatch):
    """Seen 2026-09-29: the card read WAITING from the approval until Codex's
    next tool, since no hook fires when a prompt is answered."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {SHELL: ASKED_AT + 8}, {}, {}), {},
        {SHELL: (DAEMON, 0.0, 0, None), DAEMON: (1, 0.0, 0, None)}, {DAEMON: "codex"},
        {SHELL: "/bin/zsh -lc bash tests/codex-watcher/run.sh"}, {}))
    b.app = one_session(CodexAsking())
    [row] = asyncio.run(b.read_sessions())
    assert row["agent_state"] == "working"


class CodexAskingAtAGate(CodexAsking):
    """That pane, typed into, with the gate id its Yes button names."""
    def __init__(self):
        self.typed = []

    async def async_get_variable(self, name):
        value = await super().async_get_variable(name)
        return json.dumps(dict(json.loads(value), question=dict(GATED, id="f" * 32))) if name == "user.codexState" else value

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)


def test_a_stale_click_on_a_codex_card_is_not_typed_once_its_approved_command_runs(monkeypatch, tmp_path):
    """The row still names the gate, and "y" would land in the running Codex."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {SHELL: ASKED_AT + 8}, {}, {}), {},
        {SHELL: (DAEMON, 0.0, 0, None), DAEMON: (1, 0.0, 0, None)}, {DAEMON: "codex"},
        {SHELL: "/bin/zsh -lc bash tests/codex-watcher/run.sh"}, {}))
    pane = CodexAskingAtAGate()
    b.app = one_session(pane)
    b.app.get_session_by_id = lambda session_id: pane if session_id == pane.session_id else None
    asyncio.run(b._rebuild_once())
    [row] = [row for group in b.latest["groups"] for row in group["rows"]]
    assert (row["state"], row["question"]["id"]) == ("working", "f" * 32)
    click = json.dumps({"gate": "yes", "id": "f" * 32})
    asyncio.run(b.act("s7", "answer", click, sidebar.FROM_MAC))
    assert pane.typed == []
    assert (tmp_path / "daemon.log").read_text().splitlines()[-1].split(" ", 2)[2] == "answer refused s7 no_question"


def file_state(directory, session, text):
    """As the hook files one: written beside its name, then renamed over it."""
    path = os.path.join(directory, session + ".published")
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(path + ".tmp", path)


async def rebuilds_after(readings, act, settle=0.3):
    """How many rebuilds `act` brought about, once the watch has had time to answer."""
    before = len(readings)
    act()
    await asyncio.sleep(settle)
    return len(readings) - before


async def watching(b, directory):
    # As main() does: the stamps, then the daemon's first rebuild, then the watch. A fresh Bridge's first
    # rebuild carries one-time costs (0.14 s alone, 0.88 s under taskpolicy -b, measured 2026-12-18), and a
    # watch that has to run it answers the next filing only after it ends.
    filed = sidebar.filed_stamps(directory)
    await b.rebuild()
    task = asyncio.ensure_future(b.watch_filed_state(directory, filed=filed))
    await asyncio.sleep(0.05)
    return task


async def test_a_state_filed_where_no_terminal_carries_it_is_read_at_once(monkeypatch, tmp_path):
    """A Codex whose hooks find no terminal writes no variable, so nothing
    else tells the daemon its state changed. The directory is the hook's to
    make, and may not be there when the daemon starts."""
    readings = []
    directory = str(tmp_path / "states")
    task = await watching(bridge(monkeypatch, readings), directory)
    try:
        assert await rebuilds_after(readings, lambda: file_state(directory, "codex-new", "1")) == 1
        assert await rebuilds_after(readings, lambda: file_state(directory, "codex-new", "22")) == 1
    finally:
        task.cancel()


async def test_a_filing_seen_by_the_watchers_first_scan_triggers_a_rebuild(monkeypatch, tmp_path):
    """The rename lands after kqueue registration but before the worker lists the directory."""
    readings = []
    directory = str(tmp_path / "states")
    stamps = sidebar.filed_stamps
    scanning = asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()

    def scan(path):
        if not release.is_set():
            loop.call_soon_threadsafe(scanning.set)
            release.wait()
        return stamps(path)

    def publish():
        file_state(directory, "codex-new", "1")
        release.set()

    monkeypatch.setattr(sidebar, "filed_stamps", scan)
    task = asyncio.create_task(bridge(monkeypatch, readings).watch_filed_state(directory))
    try:
        await asyncio.wait_for(scanning.wait(), 0.3)
        assert await rebuilds_after(readings, publish) == 1
    finally:
        release.set()
        task.cancel()


async def test_the_hooks_own_bookkeeping_in_that_directory_asks_for_nothing(monkeypatch, tmp_path):
    """Every hook event of every session rewrites its working state and its
    lock there. Those reach the panel through the pane's variable; answering
    them too would double each rebuild."""
    readings = []
    directory = str(tmp_path)

    def bookkeeping():
        for name in ("0f3c", "0f3c.lock", "0f3c.published.41.tmp"):
            with open(os.path.join(directory, name + ".new"), "w", encoding="utf-8") as fh:
                fh.write("{}")
            os.replace(os.path.join(directory, name + ".new"), os.path.join(directory, name))
    task = await watching(bridge(monkeypatch, readings), directory)
    try:
        assert await rebuilds_after(readings, bookkeeping) == 0
        assert await rebuilds_after(readings, lambda: file_state(directory, "0f3c", "1")) == 1
        assert await rebuilds_after(readings, bookkeeping) == 0
    finally:
        task.cancel()


async def test_a_filed_state_swept_away_is_read_at_once_too(monkeypatch, tmp_path):
    readings = []
    directory = str(tmp_path)
    file_state(directory, "codex-gone", "1")
    task = await watching(bridge(monkeypatch, readings), directory)
    try:
        assert await rebuilds_after(
            readings, lambda: os.remove(os.path.join(directory, "codex-gone.published"))) == 1
    finally:
        task.cancel()


async def test_a_directory_that_cannot_be_watched_is_said_and_left_to_the_poll(monkeypatch, tmp_path, capsys):
    (tmp_path / "taken").write_text("a file where the directory should be")
    directory = str(tmp_path / "taken" / "states")
    await bridge(monkeypatch, []).watch_filed_state(directory)
    assert capsys.readouterr().out == (
        f"sidebar: cannot watch {directory}, falling back to polling every 2s: "
        f"NotADirectoryError(20, 'Not a directory')\n")


async def test_a_watch_that_stops_while_watching_is_said_and_left_to_the_poll(monkeypatch, tmp_path, capsys):
    """The watch's readings of the directory can fail long after it opened;
    a task that dies then would say nothing until the daemon exits."""
    directory = str(tmp_path)

    def gone(_directory):
        raise OSError(5, "Input/output error")
    monkeypatch.setattr(sidebar, "filed_stamps", gone)
    await bridge(monkeypatch, []).watch_filed_state(directory)
    assert capsys.readouterr().out == (
        f"sidebar: {directory} watch stopped, falling back to polling every 2s: "
        f"OSError(5, 'Input/output error')\n")


async def readings_settle(readings, want, deadline=10.0, hold=0.3):
    """Waits for `want` readings, however slow the rebuilds' thread hops run
    under load, then holds a little more so a reading past it still shows."""
    loop = asyncio.get_running_loop()
    give_up = loop.time() + deadline
    while len(readings) < want and loop.time() < give_up:
        await asyncio.sleep(0.02)
    await asyncio.sleep(hold)
    return len(readings)


class QueuedMonitor:
    """iTerm2's VariableMonitor as the watch meets it: changes wait in a
    queue until asked for, however long the asker was busy."""
    def __init__(self, connection, scope, name, identifier):
        self.queue = asyncio.Queue()
        for _ in range(5):
            self.queue.put_nowait("{}")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def async_get(self):
        return await self.queue.get()


async def test_state_writes_that_land_during_a_rebuild_fold_into_one_more(monkeypatch):
    """Several agents report at once, and each tool call reports twice. The
    rebuild under way already reads every pane, so one more covers the rest."""
    import sys
    import types
    monkeypatch.setitem(sys.modules, "iterm2", types.SimpleNamespace(
        VariableMonitor=QueuedMonitor, VariableScopes=types.SimpleNamespace(SESSION="session")))
    readings = []
    task = asyncio.ensure_future(bridge(monkeypatch, readings).watch_state("user.claudeState"))
    try:
        assert await readings_settle(readings, 2) == 2
    finally:
        task.cancel()


class LayoutMonitorQueue:
    """iTerm2's LayoutChangeMonitor as the watch meets it: three changes waiting."""
    def __init__(self, connection):
        self.queue = asyncio.Queue()
        for _ in range(3):
            self.queue.put_nowait(None)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def async_get(self):
        return await self.queue.get()


async def test_a_rebuild_that_fails_leaves_the_layout_watch_running(monkeypatch, capsys):
    """Losing the watch costs instant window and tab updates for the daemon's life."""
    monkeypatch.setitem(sys.modules, "iterm2", types.SimpleNamespace(LayoutChangeMonitor=LayoutMonitorQueue))
    readings = []
    b = bridge(monkeypatch, readings)

    def fails_once():
        readings.append(1)
        if len(readings) == 1:
            raise RuntimeError("listing failed")
        return ({}, {}, {}, {}), {}, {}, {}, {}, {}
    monkeypatch.setattr(sidebar, "read_system", fails_once)
    task = asyncio.ensure_future(b.watch_layout())
    try:
        assert await readings_settle(readings, 3) == 3
        assert capsys.readouterr().out == "sidebar: rebuild failed: RuntimeError('listing failed')\n"
    finally:
        task.cancel()


def test_an_omp_rows_clocks_hold_from_one_rebuild_to_the_next(monkeypatch):
    """omp publishes no clocks, so the daemon keeps its own; a second reading
    must not restamp a state that has held."""
    b = bridge(monkeypatch, [])
    b.app = OneOmpSession()
    [first] = asyncio.run(b.read_sessions())
    [second] = asyncio.run(b.read_sessions())
    assert first["agent_state"] == "blocked" and first["turn_started"] is not None
    assert second["turn_started"] == first["turn_started"]


class OmpPaneRetitled(OmpSession):
    """An omp pane whose title the test sets between rebuilds."""
    title = "π ⠋ Fix login"

    async def async_get_variable(self, name):
        return self.title if name == "autoName" else await super().async_get_variable(name)


class Frames:
    def __init__(self):
        self.typed_shots = {}
        self.sent = []

    def broadcast(self, frame):
        self.sent.append(json.loads(frame[len(b"data: "):]))


def quiet_finishes():
    """Settings on disk that make a finish neither sound nor post a banner."""
    sidebar.SETTINGS_FILE.write_text(json.dumps({"sound_done": False, "notify_done": False}))


def test_a_turn_that_ends_out_of_sight_is_pushed_as_unseen(monkeypatch):
    quiet_finishes()
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = OmpPaneRetitled()
    b.app = one_session(pane)
    asyncio.run(b.rebuild())
    pane.title = "π > Fix login"
    asyncio.run(b.rebuild())
    [first, second] = b.server.sent
    assert sidebar.find_row(first, "s3").get("unseen") is None
    assert sidebar.find_row(second, "s3")["unseen"] is True


def in_front(app, pane):
    """iTerm2 frontmost, with `pane` the session of its key window."""
    tab = type("FrontTab", (), {"current_session": pane})()
    app.current_terminal_window = type("FrontWindow", (), {"current_tab": tab})()
    app.app_active = True
    return app


@pytest.mark.parametrize("active, expected", [(True, "s3"), (False, None), (None, None)])
def test_stream_and_rebuild_frames_report_only_frontmost_focus(monkeypatch, active, expected):
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = OmpPaneRetitled()
    b.app = in_front(one_session(pane), pane)
    b.app.app_active = active
    assert b.frame() == {"groups": [], "focused_session_id": expected}
    asyncio.run(b.rebuild())
    assert b.server.sent[-1]["focused_session_id"] == expected
    b.app.app_active = not active
    assert b.frame()["focused_session_id"] == (None if active else "s3")
    b._phone_changed()
    assert b.server.sent[-1] == b.frame()


@pytest.mark.asyncio
async def test_focus_changes_push_immediately_without_a_rebuild(monkeypatch):
    from iterm2.api_pb2 import FocusChangedNotification

    readings = []
    b = bridge(monkeypatch, readings)
    b.server = Frames()
    b.app = in_front(b.app, types.SimpleNamespace(session_id="first"))
    await b.rebuild()
    [original] = b.server.sent
    tab = b.app.current_terminal_window.current_tab
    tab.current_session = types.SimpleNamespace(session_id="second")
    await b.focus_changed(None, FocusChangedNotification(session="second"))
    assert b.server.sent[1:] == [{**original, "focused_session_id": "second"}]
    b.app.app_active = False
    await b.focus_changed(None, FocusChangedNotification(application_active=False))
    assert b.server.sent[2:] == [{**original, "focused_session_id": None}]
    b.app.app_active = True
    await b.focus_changed(None, FocusChangedNotification(application_active=True))
    assert b.server.sent[3:] == [{**original, "focused_session_id": "second"}]
    assert readings == [1]


@pytest.mark.asyncio
async def test_frontmost_change_pushes_even_without_a_current_pane(monkeypatch):
    from iterm2.api_pb2 import FocusChangedNotification

    b = bridge(monkeypatch, [])
    b.server = Frames()
    b.app.app_active = False
    await b.rebuild()
    [original] = b.server.sent
    b.app.app_active = True
    await b.focus_changed(None, FocusChangedNotification(application_active=True))
    assert b.server.sent[1:] == [{**original, "focused_session_id": None}]


@pytest.mark.asyncio
async def test_focus_during_rebuild_pushes_the_last_complete_list(monkeypatch):
    from iterm2.api_pb2 import FocusChangedNotification

    readings = []
    b = bridge(monkeypatch, readings)
    b.server = Frames()
    await b.rebuild()
    b.latest["partners"] = [{"id": "previous"}]
    complete = b.frame()

    async def move(*_):
        in_front(b.app, types.SimpleNamespace(session_id="new"))
        await b.focus_changed(None, FocusChangedNotification(selected_tab="2"))
        assert b.server.sent[1:] == [{**complete, "focused_session_id": "new"}]

    monkeypatch.setattr(b, "step_shots", move)
    await b.rebuild()
    assert b.server.sent[2:] == [{**complete, "partners": [], "focused_session_id": "new"}]
    assert readings == [1, 1]


def test_a_turn_that_ends_in_front_of_you_is_not_pushed_as_unseen(monkeypatch):
    quiet_finishes()
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = OmpPaneRetitled()
    b.app = in_front(one_session(pane), pane)
    asyncio.run(b.rebuild())
    pane.title = "π > Fix login"
    asyncio.run(b.rebuild())
    assert sidebar.find_row(b.server.sent[-1], "s3")["state"] == "idle"
    assert "unseen" not in sidebar.find_row(b.server.sent[-1], "s3")


@pytest.mark.asyncio
async def test_a_turn_in_the_front_pane_notifies_once_when_nobody_is_at_the_mac(monkeypatch, tmp_path):
    sidebar.SETTINGS_FILE.write_text(json.dumps({"phone_access": True, "sound_done": False}))
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = OmpPaneRetitled()
    b.app = in_front(one_session(pane), pane)
    posts, readings = [], []

    def post(payload):
        posts.append((payload["session"], payload["text"]))
        return types.SimpleNamespace(status=200, body=b'{"posted":["phone"],"failed":[]}')

    def presence():
        readings.append(True)
        return sidebar.mac_presence.Reading(True, 1)

    b.server.sidebar = sidebar.Sidebar("token", tmp_path / "page.html", b.frame, b.act, settings_path=sidebar.SETTINGS_FILE)
    b.server.sidebar.phone_proxy = types.SimpleNamespace(post_notice=post)
    monkeypatch.setattr(b.mac_presence, "reading", presence)
    monkeypatch.setattr(b, "alert", lambda *_: None)
    await b.rebuild()
    pane.title = "π > Fix login"
    for _ in range(2):
        await b.rebuild()
        if b.presence_read:
            await b.presence_read
        await asyncio.gather(*b.phone_posts)
    assert (posts, readings) == ([("s3", "Finished")], [True])
    assert sidebar.find_row(b.server.sent[-1], "s3")["unseen"] is True
    b.unseen.seen("s3")
    await b.rebuild()
    assert "unseen" not in sidebar.find_row(b.server.sent[-1], "s3")


def test_a_turn_that_ends_in_the_key_window_while_iterm2_is_behind_is_pushed_as_unseen(monkeypatch):
    """The pane is iTerm2's current session, but another app is in front:
    nobody was looking, whether iTerm2 says so or cannot say."""
    quiet_finishes()
    for active in (False, None):
        b = bridge(monkeypatch, [])
        b.server = Frames()
        pane = OmpPaneRetitled()
        b.app = in_front(one_session(pane), pane)
        b.app.app_active = active
        asyncio.run(b.rebuild())
        pane.title = "π > Fix login"
        asyncio.run(b.rebuild())
        assert (active, sidebar.find_row(b.server.sent[-1], "s3").get("unseen")) == (active, True)


class OmpPaneBroughtForward(OmpPaneRetitled):
    activated = 0
    tab = None

    async def async_activate(self, select_tab, order_window_front):
        self.activated += 1


def test_a_card_clicked_or_brought_forward_loses_its_mark_in_the_next_frame(monkeypatch):
    """Not two seconds later, at the next poll: the click is the look."""
    quiet_finishes()
    for verb in ("focus", "bring"):
        b = bridge(monkeypatch, [])
        b.server = Frames()
        pane = OmpPaneBroughtForward()
        b.app = one_session(pane)
        b.app.get_session_by_id = lambda sid: pane if sid == "s3" else None
        asyncio.run(b.rebuild())
        pane.title = "π > Fix login"
        asyncio.run(b.rebuild())
        assert sidebar.find_row(b.server.sent[-1], "s3")["unseen"] is True
        asyncio.run(b.act("s3", verb, None, sidebar.FROM_MAC))
        assert (verb, pane.activated, len(b.server.sent)) == (verb, 1, 3)
        assert "unseen" not in sidebar.find_row(b.server.sent[-1], "s3")


def fresh_ready(root, agent):
    folder = root / agent
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    (folder / "ready").write_text(agent)


def linking(monkeypatch, tmp_path, alpha_state="idle", ready=("a-id", "b-id"), bravo_provider="claude", links_on=True):
    """A Bridge whose rebuild reads two idle cards, alpha on Claude and bravo on `bravo_provider`, and a shell,
    with linking turned on in its settings unless `links_on` says otherwise."""
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    sidebar.save_settings({"links": links_on})
    frame = {"groups": [{"name": "AGENTS", "rows": [
        {"session_id": "p1", "label": "alpha", "state": alpha_state, "depth": 0},
        {"session_id": "p2", "label": "bravo", "state": "idle", "depth": 0, "provider": bravo_provider}]},
        {"name": "SESSIONS", "rows": [{"session_id": "p3", "label": "zsh", "depth": 0}]}]}
    inner = [{"session_id": "p1", "provider": "claude", "conversation": "a-id", "rollout": None},
             {"session_id": "p2", "provider": bravo_provider, "conversation": "b-id", "rollout": None},
             {"session_id": "p3", "provider": None, "conversation": None, "rollout": None}]
    monkeypatch.setattr(sidebar, "snapshot", lambda *_, **__: json.loads(json.dumps(frame)))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()

    async def read_sessions():
        b.rows = inner
        return inner
    b.read_sessions = read_sessions
    b.links = sidebar.links.Book(tmp_path / "links")
    for agent in ready:
        fresh_ready(tmp_path / "links", agent)
    asyncio.run(b._rebuild_once())
    return b


def test_a_link_between_two_ready_idle_cards_drops_the_ask_for_the_first(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, bravo_provider="openai")
    made = b.link("p1", "p2")
    assert (made["from"], made["to"], made["state"], made["waits"]) == ("p1", "p2", "asked", None)
    assert (tmp_path / "links" / "a-id" / f"ask-{made['id']}.json").exists()
    with pytest.raises(sidebar.links.Refused, match="^“alpha” already has a link open$"):
        b.link("p1", "p2")


def test_a_link_from_a_card_waiting_on_you_is_refused(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, alpha_state="blocked", bravo_provider="openai")
    with pytest.raises(sidebar.links.Refused, match="^“alpha”: it is waiting on you$"):
        b.link("p1", "p2")
    assert list((tmp_path / "links" / "a-id").glob("ask-*.json")) == []


def test_each_rebuild_steps_the_links_and_puts_them_in_the_frame(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, bravo_provider="openai")
    made = b.link("p1", "p2")
    (tmp_path / "links" / "a-id" / f"result-{made['id']}.json").write_text(
        json.dumps({"link": made["id"], "nonce": b.links.links[made["id"]].nonce, "text": "done"}))
    asyncio.run(b._rebuild_once())
    assert [link["state"] for link in b.latest["links"]] == ["sent"]
    assert b.latest["links"] == b.links.frames()
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged == [f"link {made['id'][:8]} asked alpha -> bravo", f"link {made['id'][:8]} sent"]


def test_each_card_says_why_it_cannot_link_whatever_the_other_card(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, ready=("a-id",))
    refusals = {row["session_id"]: row["link_refusal"] for group in b.latest["groups"] for row in group["rows"]}
    assert refusals == {"p1": None, "p2": "“bravo” can’t link yet: run /reload-plugins there",
                        "p3": "only Claude, Codex and omp sessions can link"}


def partnering(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path)
    b.partners = sidebar.partners.Partners(tmp_path / "partners.json", tmp_path / "links")
    return b


def test_a_link_between_two_claude_cards_makes_them_partners_not_a_hand_off(monkeypatch, tmp_path):
    b = partnering(monkeypatch, tmp_path)
    made = b.link("p1", "p2")
    assert (made["partnership"]["upper"], made["partnership"]["lower"]) == ("p1", "p2")
    assert list((tmp_path / "links" / "a-id").glob("ask-*.json")) == []
    with pytest.raises(sidebar.links.Refused, match="^“alpha” is linked with “bravo”: untie it first$"):
        b.link("p1", "p2")


def test_a_card_waiting_on_you_can_be_partnered(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, alpha_state="blocked")
    b.partners = sidebar.partners.Partners(tmp_path / "partners.json", tmp_path / "links")
    assert b.link("p1", "p2")["partnership"]["upper"] == "p1"


def test_each_rebuild_steps_the_partners_and_says_why_a_partnered_card_cannot_link(monkeypatch, tmp_path):
    b = partnering(monkeypatch, tmp_path)
    made = b.link("p1", "p2")["partnership"]
    asyncio.run(b._rebuild_once())
    assert b.latest["partners"] == b.partners.frames()
    refusals = {row["session_id"]: row["link_refusal"] for group in b.latest["groups"] for row in group["rows"]}
    assert (refusals["p1"], refusals["p2"]) == ("“alpha” is linked with “bravo”: untie it first",
                                                "“bravo” is linked with “alpha”: untie it first")
    assert (tmp_path / "links" / "a-id" / "partner.json").exists()
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged[0] == f"partner {made['id'][:8]} made alpha + bravo"


def test_untie_from_the_bridge_ends_the_partnership(monkeypatch, tmp_path):
    b = partnering(monkeypatch, tmp_path)
    b.link("p1", "p2")
    b.untie("p2")
    assert b.partners.pairs() == [] and b.latest["partners"] == []


def test_a_review_from_the_bridge_names_the_askers_folder_branch_and_commit(monkeypatch, tmp_path):
    repo = tmp_path / "work"
    repo.mkdir()
    git = lambda *args: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                                       cwd=repo, check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q", "-b", "wip/login")
    git("commit", "-q", "--allow-empty", "-m", "one")
    b = partnering(monkeypatch, tmp_path)
    made = b.link("p1", "p2")["partnership"]
    b.rows[0]["path"] = str(repo)
    b.review("p1")
    drop = json.loads(next((tmp_path / "links" / "b-id").glob("task-*.json")).read_text())
    assert (drop["review"], drop["task"]) == (True, "review of wip/login")
    assert drop["text"] == sidebar.partners.review_text("alpha", str(repo), "wip/login", git("rev-parse", "HEAD"),
                                                        drop["nonce"])
    assert b.latest["partners"][0]["open"] == {"from": "p1", "to": "p2", "state": "asked"}
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged[-1] == f"partner {made['id'][:8]} review {drop['link'][:8]} asked alpha -> bravo"


def test_a_review_with_linking_off_is_refused(monkeypatch, tmp_path):
    b = partnering(monkeypatch, tmp_path)
    b.link("p1", "p2")
    sidebar.save_settings({"links": False})
    with pytest.raises(sidebar.links.Refused, match="^linking is off in Settings$"):
        b.review("p1")
    assert list((tmp_path / "links" / "b-id").glob("task-*.json")) == []


def every_refusal(b):
    return {row["session_id"]: row["link_refusal"] for group in b.latest["groups"] for row in group["rows"]}


def test_with_linking_off_no_card_can_link_and_a_link_asked_for_is_refused(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, links_on=False)
    assert every_refusal(b) == {"p1": "linking is off in Settings", "p2": "linking is off in Settings",
                                "p3": "linking is off in Settings"}
    with pytest.raises(sidebar.links.Refused, match="^linking is off in Settings$"):
        b.link("p1", "p2")
    assert b.links.links == {} and b.partners.pairs() == []


def test_turning_linking_off_unties_partners_and_answers_their_open_task(monkeypatch, tmp_path):
    b = partnering(monkeypatch, tmp_path)
    made = b.link("p1", "p2")["partnership"]
    (tmp_path / "links" / "a-id" / "delegate-d1.json").write_text(json.dumps(
        {"id": "d1", "partnership": made["id"], "task": "Run the tests", "why": "it owns the repo"}))
    asyncio.run(b._rebuild_once())
    assert b.partners.of("p1").open is not None
    sidebar.save_settings({"links": False})
    asyncio.run(b._rebuild_once())
    assert b.partners.pairs() == [] and b.latest["partners"] == []
    answer = json.loads((tmp_path / "links" / "a-id" / "answer-d1.json").read_text())
    assert answer["result"] == "“bravo” could not finish the task: linking was turned off"
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged[-1] == f"partner {made['id'][:8]} untied: linking was turned off"


def test_turning_linking_off_ends_an_open_hand_off(monkeypatch, tmp_path):
    b = linking(monkeypatch, tmp_path, bravo_provider="openai")
    made = b.link("p1", "p2")
    sidebar.save_settings({"links": False})
    asyncio.run(b._rebuild_once())
    assert [(link["state"], link["reason"]) for link in b.latest["links"]] == [("refused", "linking was turned off")]
    assert not (tmp_path / "links" / "a-id" / f"ask-{made['id']}.json").exists()


def remoting(monkeypatch, tmp_path):
    """A Bridge over one Claude card (pid 4242, conversation a-id), a Codex card and a shell, its Remote Control
    state files in tmp_path / "sessions"."""
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    monkeypatch.setattr(sidebar.remote, "SESSIONS_DIR", tmp_path / "sessions")
    (tmp_path / "sessions").mkdir()
    frame = {"groups": [{"name": "AGENTS", "rows": [
        {"session_id": "p1", "label": "alpha", "state": "idle", "depth": 0},
        {"session_id": "p2", "label": "bravo", "state": "idle", "depth": 0, "provider": "openai"}]},
        {"name": "SESSIONS", "rows": [{"session_id": "p3", "label": "zsh", "depth": 0}]}]}
    inner = [{"session_id": "p1", "provider": "claude", "conversation": "a-id", "agent_pid": 4242, "rollout": None},
             {"session_id": "p2", "provider": "openai", "conversation": "b-id", "agent_pid": 5353, "rollout": None},
             {"session_id": "p3", "provider": None, "conversation": None, "agent_pid": None, "rollout": None}]
    monkeypatch.setattr(sidebar, "snapshot", lambda *_, **__: json.loads(json.dumps(frame)))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    b = sidebar.Bridge(None, Quiet())
    b.app = NoWindows()
    b.meters = types.SimpleNamespace(last_switch=None, snapshot=lambda: {})

    async def read_sessions():
        b.rows = inner
        return inner
    b.read_sessions = read_sessions
    b.links = sidebar.links.Book(tmp_path / "links")
    return b


def set_bridge(tmp_path, pid, bridge):
    (tmp_path / "sessions" / f"{pid}.json").write_text(json.dumps({"pid": pid, "bridgeSessionId": bridge}))


def remotes(b):
    return {row["session_id"]: row["remote"] for group in b.latest["groups"] for row in group["rows"]}


def test_each_claude_row_says_whether_remote_control_is_on_and_no_other_row_does(monkeypatch, tmp_path):
    b = remoting(monkeypatch, tmp_path)
    set_bridge(tmp_path, 4242, "session_01x")
    set_bridge(tmp_path, 5353, "session_01y")
    asyncio.run(b._rebuild_once())
    assert remotes(b) == {"p1": "on", "p2": None, "p3": None}
    set_bridge(tmp_path, 4242, None)
    asyncio.run(b._rebuild_once())
    assert remotes(b) == {"p1": None, "p2": None, "p3": None}


def test_the_state_files_are_read_off_the_event_loop(monkeypatch, tmp_path):
    b = remoting(monkeypatch, tmp_path)
    threads = []
    real = sidebar.remote.read_all
    monkeypatch.setattr(sidebar.remote, "read_all", lambda *a: (threads.append(threading.current_thread()), real(*a))[1])
    asyncio.run(b._rebuild_once())
    assert threads and threads[0] is not threading.main_thread()


def test_a_tmux_server_that_does_not_answer_holds_the_others_up_no_longer_than_its_limit(monkeypatch, tmp_path):
    class Connection:
        def __init__(self, connection_id, answer):
            self.connection_id, self.answer = connection_id, answer

        async def async_send_command(self, command):
            if self.answer is None:
                await asyncio.sleep(60)
            return self.answer

    async def connections(_):
        return [Connection("slow", None), Connection("here", "desk 4242 /private/tmp/scratch-tmux/default %4 /dev/ttys004 /Users/x/atlas\n")]
    b = bridge(monkeypatch, [])
    monkeypatch.setitem(sys.modules, "iterm2", types.SimpleNamespace(async_get_tmux_connections=connections))
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 0.05)
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    began = time.monotonic()
    tables = asyncio.run(b.read_tmux_tables({"slow", "here"}))
    assert time.monotonic() - began < 1
    assert tables == {"here": {"host": "desk", "server": 4242, "socket": "/private/tmp/scratch-tmux/default",
                               "panes": {4: {"tty": "ttys004", "path": "/Users/x/atlas"}}}}
    assert (tmp_path / "daemon.log").read_text().split(" ", 2)[2] == (
        "tmux connection 'slow' not read: TimeoutError()\n")

def test_a_remote_tmux_pane_does_not_wear_the_local_pane_of_its_number(monkeypatch):
    """A tmux server elsewhere numbers its panes from zero too: by number alone its pane would take a
    local pane's label, terminal and branch."""
    class RemotePane(Session):
        async def async_get_variable(self, name):
            return {"tmuxWindowPane": 4, "jobName": "ssh", "path": "/Users/x/elsewhere"}.get(name)
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({}, {}, {}, {}), {4: {"job": "claude", "path": "/Users/x/atlas", "tty": "ttys004", "server": 1111,
                               "socket": "/private/tmp/scratch-tmux/default"}}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar, "local_host", lambda: "desk")

    async def tables(ids):
        assert ids == {"there"}
        return {"there": {"host": "box", "panes": {4: {"tty": "ttys005", "path": "/srv/app"}}}}
    b.read_tmux_tables = tables
    tab = type("RemoteTab", (Tab,), {"sessions": (RemotePane(),), "tmux_connection_id": "there"})
    window = type("W", (Window,), {"tabs": (tab(),)})
    b.app = type("A", (NoWindows,), {"terminal_windows": (window(),)})()
    [row] = asyncio.run(b.read_sessions())
    assert (row["path"], row["tty"], row["host"]) == ("/srv/app", None, "box")


REMOTE_STATE = {"state": "blocked", "pid": 4242, "session": "0f0e0d0c-0b0a-4a09-8807-060504030201",
                "blocked_since": 1791700000, "ts": 1791700000, "host": "box", "front": True, "cwd": "/private/tmp",
                "detail": True}
REMOTE_ASKED = {"question": "Which one?", "options": ["This", "That"], "multi": False, "more": 0,
                "since": 1791700000}


def remote_session(job="ssh", title="✳ Claude Code", asked=REMOTE_ASKED):
    class RemoteSession(Session):
        def __init__(self):
            self.typed = []

        async def async_get_variable(self, name):
            return {"user.claudeState": json.dumps(REMOTE_STATE), "user.claudeQuestion": json.dumps(asked),
                    "jobName": job, "autoName": title, "path": "/Users/x/atlas", "tty": "/dev/ttys004"}.get(name)

        async def async_send_text(self, text, suppress_broadcast=False):
            self.typed.append(text)
    return RemoteSession()


def remote_bridge(monkeypatch, tmp_path):
    """A remote pid that is also a live local pid, with a status file, shells and a start time of its own."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "local_host", lambda: "desk")
    monkeypatch.setattr(sidebar, "read_system", lambda: (
        ({4242: [{"label": "ls", "command": "ls"}]}, {4242: 1789980000}, {4242: "blue"}, {4242: "parent"}),
        {}, {4242: (0, 12.0, 50000, "ttys004")}, {4242: "claude"}, {}, {4242: (4242, 4242, "ttys004")}))
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    (tmp_path / "4242.json").write_text(json.dumps({"model": {"display_name": "Local Model"}}))
    # A session of that very id filed its whole state on this machine: a remote row must not read it.
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    (tmp_path / (REMOTE_STATE["session"] + ".published")).write_text(json.dumps(
        {"state": "idle", "pid": 4242, "session": REMOTE_STATE["session"], "ts": REMOTE_STATE["ts"] + 60}))
    monkeypatch.setattr(sidebar, "git_branch", lambda path: pytest.fail(f"read a branch at {path}") if path else None)
    monkeypatch.setattr(sidebar, "session_colour", lambda path: pytest.fail(f"read a colour at {path}") if path else None)
    monkeypatch.setattr(sidebar, "git_main_worktree",
                        lambda path: pytest.fail(f"read a worktree at {path}") if path else None)
    return b


def test_a_remote_row_takes_nothing_from_the_local_process_of_its_pid(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    b.app = one_session(remote_session())
    [row] = asyncio.run(b.read_sessions())
    assert (row["host"], row["agent_state"], row["path"]) == ("box", "blocked", "/private/tmp")
    assert (row["agent_pid"], row["model"], row["shells"], row["started_at"], row["colour"],
            row["parent_session"], row["branch"], row["worktree_of"], row["in_front"]) == (
        None, None, [], None, None, None, None, None, None)
    assert row["question"] == {"question": "Which one?", "options": ["This", "That"], "multi": False, "more": 0}
    assert row["remote_refusal"] is None


def test_a_rebuild_over_a_pane_to_another_machine_lists_both_machines(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    b.app = one_session(remote_session())
    asyncio.run(b._rebuild_once())
    assert b.latest["hosts"] == [{"host": "desk", "local": True, "agents": 0},
                                 {"host": "box", "agents": 1, "reported": 1791700000}]


def test_a_remote_row_whose_transport_is_not_in_front_reads_unknown(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    b.app = one_session(remote_session(job="zsh"))
    [row] = asyncio.run(b.read_sessions())
    assert row["agent_state"] == "unknown"
    assert row["remote_refusal"] == "the connection to box is not in front here"


def test_a_remote_row_without_the_agents_title_takes_no_key(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    b.app = one_session(remote_session(title="user@box:~"))
    [row] = asyncio.run(b.read_sessions())
    assert row["remote_refusal"] == "the agent's title has gone from the pane"


def test_a_remote_question_whose_options_show_previews_is_answered_in_its_pane(monkeypatch, tmp_path):
    """There a number only moves the cursor and Enter picks, and a remote pane takes no Enter: the card
    shows the question with the reason in place of its buttons, and a pick that arrives anyway types nothing."""
    b = remote_bridge(monkeypatch, tmp_path)
    pane = remote_session(asked=dict(REMOTE_ASKED, preview=True))
    b.app = one_session(pane)
    b.app.get_session_by_id = lambda session_id: pane if session_id == pane.session_id else None
    asyncio.run(b._rebuild_once())
    [row] = [row for group in b.latest["groups"] for row in group["rows"]]
    assert row["question"] == {"question": "Which one?", "options": ["This", "That"], "multi": False, "more": 0,
                               "preview": True}
    assert row["remote_refusal"] == "a pick beside previews takes Enter"
    asyncio.run(b.act("s1", "answer", json.dumps({"pick": 2, "question": "Which one?"}), sidebar.FROM_MAC))
    assert pane.typed == []
    assert (tmp_path / "daemon.log").read_text().splitlines()[-1].split(" ", 2)[2] == (
        "answer refused s1 remote_pane")


def test_a_remote_codex_row_opens_nothing_this_machine_holds(monkeypatch, tmp_path):
    """Its state names a rollout file, a session id and a command: on this machine each would be a
    path opened, a database row or a task note read, and a process matched, all of them someone else's."""
    rollout = tmp_path / "rollout.jsonl"
    rollout.write_text("{}\n")
    state = {"state": "blocked", "pid": 4242, "session": "0f0e0d0c-0b0a-4a09-8807-060504030201",
             "blocked_since": 1791700000, "ts": 1791700000, "host": "box", "front": True, "cwd": "/private/tmp",
             "model": "gpt-5", "transcript_path": str(rollout),
             "question": {"tool": "shell", "summary": "ls", "id": "f" * 32}}

    class RemoteCodex(Session):
        async def async_get_variable(self, name):
            return {"user.codexState": json.dumps(state), "jobName": "ssh", "path": "/Users/x/atlas",
                    "tty": "/dev/ttys004"}.get(name)
    b = remote_bridge(monkeypatch, tmp_path)
    for name in ("read_session", "thread_name"):
        monkeypatch.setattr(sidebar.codex, name, lambda *_, name=name: pytest.fail(f"codex.{name} was called"))
    monkeypatch.setattr(sidebar, "read_task", lambda session: pytest.fail("a task note was read"))
    monkeypatch.setattr(sidebar, "approved_codex_command", lambda *_: pytest.fail("local processes were matched"))
    b.app = one_session(RemoteCodex())
    [row] = asyncio.run(b.read_sessions())
    assert (row["host"], row["provider"], row["agent_state"], row["model"]) == ("box", "openai", "blocked", "gpt-5")
    assert (row["rollout"], row["topic"], row["task"], row["context"]) == (None, None, None, None)


def test_a_remote_claude_row_reads_no_task_note_and_no_codex_job_of_its_session(monkeypatch, tmp_path):
    b = remote_bridge(monkeypatch, tmp_path)
    monkeypatch.setattr(sidebar, "read_task", lambda session: pytest.fail("a task note was read"))
    monkeypatch.setattr(sidebar, "codex_job_rows", lambda *_: pytest.fail("the codex job store was matched"))
    b.app = one_session(remote_session())
    [row] = asyncio.run(b.read_sessions())
    assert (row["task"], row["subagents"]) == (None, [])


def test_a_tmux_server_that_did_not_answer_is_left_alone_for_a_while(monkeypatch, tmp_path):
    """A link to another machine that is down would otherwise cost its limit on every rebuild,
    and every local card would wait behind it."""
    asked = []

    class Connection:
        connection_id = "slow"

        async def async_send_command(self, command):
            asked.append(command)
            await asyncio.sleep(60)

    async def connections(_):
        return [Connection()]
    b = bridge(monkeypatch, [])
    monkeypatch.setitem(sys.modules, "iterm2", types.SimpleNamespace(async_get_tmux_connections=connections))
    monkeypatch.setattr(sidebar, "TMUX_TABLE_SECONDS", 0.05)
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    assert asyncio.run(b.read_tmux_tables({"slow"})) == {}
    began = time.monotonic()
    assert asyncio.run(b.read_tmux_tables({"slow"})) == {}
    assert time.monotonic() - began < 0.04 and len(asked) == 1
    monkeypatch.setattr(sidebar, "TMUX_RETRY_SECONDS", 0)
    assert asyncio.run(b.read_tmux_tables({"slow"})) == {}
    assert len(asked) == 2
    assert (tmp_path / "daemon.log").read_text().count("not read") == 1


# ------------------------------------------------- the terminal's background

class Profile:
    def __init__(self, plain, light=None, dark=None, separate=False):
        self.background_color = plain
        self.background_color_light = light
        self.background_color_dark = dark
        self.use_separate_colors_for_light_and_dark_mode = separate


class ProfiledPane(Session):
    """A pane whose profile the test sets, or whose profile read fails with `error`."""
    def __init__(self, profile=None, error=None):
        self.profile, self.error, self.reads = profile, error, 0

    async def async_get_profile(self):
        self.reads += 1
        if self.error:
            raise self.error
        return self.profile


def themed(app, words):
    async def async_get_theme():
        return words
    app.async_get_theme = async_get_theme
    return app


def facing(monkeypatch, pane):
    """A bridge whose iTerm2 has `pane` in front, findable by its id. The marks'
    start-up sweep and the tab colours' adoption, which read every profile
    too, have already run."""
    b = bridge(monkeypatch, [])
    b.server = Frames()
    b.app = in_front(one_session(pane), pane)
    b.app.get_session_by_id = lambda sid: pane if sid == pane.session_id else None
    b.marks.swept = True
    b.tab_colours.adopted = True
    return b


DRACULA = Colour(40.0, 42.0, 54.0)
SEPARATE = Profile(DRACULA, light=Colour(253.0, 246.0, 227.0), dark=Colour(21.0, 23.0, 40.0), separate=True)


def test_the_background_is_the_profiles_colour_rounded_to_hex():
    assert sidebar.terminal_background(Profile(Colour(39.6, 42.4, 54.49)), ()) == "#282a36"
    assert sidebar.terminal_background(Profile(Colour(0.0, 0.0, 0.0)), ()) == "#000000"
    assert sidebar.terminal_background(Profile(Colour(255.0, 255.0, 255.0)), ()) == "#ffffff"


def test_a_profile_with_light_and_dark_colours_paints_the_one_for_iterm2s_theme():
    """Its plain colour is not what the terminal shows then."""
    assert sidebar.terminal_background(SEPARATE, ["dark", "minimal"]) == "#151728"
    assert sidebar.terminal_background(SEPARATE, ["light"]) == "#fdf6e3"


def test_a_rebuild_pushes_the_background_of_the_session_in_front(monkeypatch):
    b = facing(monkeypatch, ProfiledPane(Profile(DRACULA)))
    asyncio.run(b.rebuild())
    assert b.server.sent[-1]["terminal_background"] == "#282a36"


def test_a_separate_colour_profile_takes_iterm2s_theme(monkeypatch):
    b = facing(monkeypatch, ProfiledPane(SEPARATE))
    themed(b.app, ["light"])
    asyncio.run(b.rebuild())
    assert b.server.sent[-1]["terminal_background"] == "#fdf6e3"


def test_with_no_session_in_front_the_last_background_read_stands(monkeypatch):
    pane = ProfiledPane(Profile(DRACULA))
    b = facing(monkeypatch, pane)
    asyncio.run(b.rebuild())
    b.app.current_terminal_window = None
    pane.profile = Profile(Colour(255.0, 255.0, 255.0))
    asyncio.run(b.rebuild())
    assert (pane.reads, b.server.sent[-1]["terminal_background"]) == (1, "#282a36")


def test_a_background_that_could_not_be_read_is_none_and_said_once(monkeypatch, tmp_path, capsys):
    """Fail loud: the colour before it is not kept as a guess, the rebuild
    still lands, and a failure that repeats every rebuild is logged once."""
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    pane = ProfiledPane(Profile(DRACULA))
    b = facing(monkeypatch, pane)
    asyncio.run(b.rebuild())
    pane.error = ConnectionError("profile gone")
    asyncio.run(b.rebuild())
    asyncio.run(b.rebuild())
    assert b.healthy() is True
    assert b.server.sent[-1]["terminal_background"] is None
    assert capsys.readouterr().out == "sidebar: terminal background not read: ConnectionError('profile gone')\n"


def test_the_background_is_not_read_while_the_panel_does_not_follow_it(monkeypatch):
    sidebar.SETTINGS_FILE.write_text(json.dumps({"follow_terminal": False}))
    pane = ProfiledPane(Profile(DRACULA))
    b = facing(monkeypatch, pane)
    asyncio.run(b.rebuild())
    assert (pane.reads, b.server.sent[-1]["terminal_background"]) == (0, None)


def test_a_rebuild_paints_a_cards_tab_in_its_session_colour_over_the_panes_background(monkeypatch):
    """On by default: the orange card's tab, over a plain background the
    profile keeps no light or dark one of, at 35% of the colour."""
    frame = {"groups": [{"name": "AGENTS", "rows": [{"session_id": "c", "state": "idle", "depth": 0, "colour": "orange"}]}]}
    monkeypatch.setattr(sidebar, "snapshot", lambda *_, **__: json.loads(json.dumps(frame)))
    profile = Profile(Colour(253.0, 246.0, 227.0))
    for field in ("tab_color", "tab_color_light", "tab_color_dark", "use_tab_color", "use_tab_color_light", "use_tab_color_dark"):
        setattr(profile, field, None)
    pane = iterm_fakes.Session("c", profile)
    b = facing(monkeypatch, pane)
    b.tab_colours = sidebar.tabcolour.Painter(api=Api())

    async def read_sessions():
        return []
    b.read_sessions = read_sessions
    asyncio.run(b._rebuild_once())
    assert pane.writes == [{"tab_color": Colour(240, 202, 178), "use_tab_color": True}]


class TwoPanes(NoWindows):
    """iTerm2 with two sessions, which the tab status writes by id."""
    def __init__(self, *sids):
        self.panes = {sid: types.SimpleNamespace(session_id=sid) for sid in sids}
        self.terminal_windows = [types.SimpleNamespace(tabs=[types.SimpleNamespace(
            sessions=list(self.panes.values()), minimized_sessions=[])])]

    def get_session_by_id(self, session_id):
        return self.panes.get(session_id)


def test_the_rebuild_writes_owned_tabs_and_tells_the_page_while_iterm2s_hooks_hold_claude_tabs(monkeypatch):
    Path(sidebar.CLAUDE_SETTINGS).write_text(json.dumps(
        {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "/Users/someone/.config/iterm2/cc-status"}]}]}}))
    frame = {"groups": [{"name": "AGENTS", "rows": [
        {"session_id": "c", "state": "working", "depth": 0},
        {"session_id": "x", "state": "working", "depth": 0, "provider": "openai", "doing": "Reading"}]}]}
    monkeypatch.setattr(sidebar, "snapshot", lambda *_, **__: json.loads(json.dumps(frame)))
    b = bridge(monkeypatch, [])
    b.app = TwoPanes("c", "x")

    async def read_sessions():
        return []
    b.read_sessions = read_sessions
    calls = []

    async def invoke(name, args):
        calls.append((name, args))
        return {"status": None, "dot_color": None}
    b.status = sidebar.tabstatus.Writer(invoke=invoke)
    asyncio.run(b._rebuild_once())
    assert [call for call in calls if call[0] == "iterm2.set_session_status"] == [
        ("iterm2.set_session_status", {"session_id": "x", "status": "working", "detail": "Reading",
                                       "dot_color": "#ff9501", "text_color": "#ff9501", "background_tasks": 0})]
    assert b.latest["tab_status"] == "contested"


def test_stopping_takes_the_words_back_then_exits(monkeypatch):
    b = bridge(monkeypatch, [])
    taken = []

    async def clear_all(log):
        taken.append("all")
    b.status.clear_all = clear_all
    with pytest.raises(SystemExit) as stopped:
        asyncio.run(b.stop())
    assert (taken, stopped.value.code) == (["all"], 0)


def test_a_stop_that_iterm2_never_answers_still_exits_in_its_bound(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    monkeypatch.setattr(sidebar, "STOP_SECONDS", 0.05)
    b = bridge(monkeypatch, [])

    async def clear_all(log):
        await asyncio.sleep(60)
    b.status.clear_all = clear_all
    began = time.monotonic()
    with pytest.raises(SystemExit):
        asyncio.run(b.stop())
    assert time.monotonic() - began < 1
    assert capsys.readouterr().out == "sidebar: stopping: tab statuses not taken back within 0.05 s\n"


def test_concurrent_stops_share_one_status_cleanup(monkeypatch):
    b = bridge(monkeypatch, [])
    taken = []
    async def clear_all(log):
        taken.append("all")
        await asyncio.sleep(0.01)
    b.status.clear_all = clear_all
    async def run():
        await asyncio.wait_for(asyncio.gather(b.stop(), b.stop(), return_exceptions=True), 1)
    with pytest.raises(SystemExit) as stopped:
        asyncio.run(run())
    assert stopped.value.code == 0
    assert taken == ["all"]


def test_restart_executes_once_without_clearing_tab_statuses(monkeypatch, capsys):
    b = bridge(monkeypatch, [])
    taken, executed = [], []
    async def clear_all(log):
        taken.append("all")
    b.status.clear_all = clear_all
    monkeypatch.setattr(os, "execv", lambda executable, argv: executed.append((executable, argv)))
    async def run():
        await asyncio.wait_for(asyncio.gather(b.stop_and_restart(), b.stop_and_restart()), 1)
    asyncio.run(run())
    assert executed == [(sys.executable, [sys.executable, *sys.argv])]
    assert taken == []
    assert capsys.readouterr().out == "sidebar: restarting on the new release\n"


def test_failed_restart_exits_instead_of_serving_old_code(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    b = bridge(monkeypatch, [])
    def fail_exec(*args):
        raise OSError("exec format error")
    monkeypatch.setattr(os, "execv", fail_exec)
    async def run():
        await asyncio.wait_for(b.stop_and_restart(), 1)
    with pytest.raises(SystemExit) as stopped:
        asyncio.run(run())
    assert stopped.value.code == 1
    assert capsys.readouterr().out == (
        "sidebar: restarting on the new release\nsidebar: restart failed: exec format error\n")


class ClaudeWaitingOnAGate(Session):
    """A live Claude held on a Bash permission, two subagents under it, one of them finished."""
    session_id = "s9"
    stamp = time.time()

    async def async_get_variable(self, name):
        if name == "user.claudeState":
            return json.dumps({"state": "blocked", "pid": os.getpid(), "ts": self.stamp, "session": "c9",
                               "blocked_since": 1789480900,
                               "question": {"tool": "Bash", "summary": "npm run migrate", "id": "gate-1"},
                               "subagents": [{"id": "a1", "type": "Explore", "name": "explorer",
                                              "model": "claude-opus-5", "since": 1789480000},
                                             {"id": "a2", "type": "Explore", "name": "indexer",
                                              "model": "claude-opus-5", "since": 1789479000,
                                              "ended": 1789480500}]})
        if name == "path":
            return "/Users/x/web-shop"
        return None


#: The frame the phone app's decoder test reads: this test keeps it equal to what a rebuild sends.
PHONE_FRAME = Path(__file__).resolve().parent.parent / "phone-app" / "Tests" / "Fixtures" / "daemon-frame.json"


def test_the_frame_the_phone_app_decodes_is_the_one_a_rebuild_sends(monkeypatch, tmp_path):
    """The Swift decoder's test decodes phone-app/Tests/Fixtures/daemon-frame.json; this one fails when a rebuild
    no longer sends that frame, so a change on either side breaks a test. WRITE_PHONE_FRAME=1 writes it afresh."""
    import accounts
    import codex
    stored = [{"id": "acct-1", "alias": "work"}, {"id": "acct-2", "alias": "spare"},
              {"id": "acct-3", "alias": "old", "needsLogin": True}]
    readings = {
        "acct-1": {"usage": {"five_hour": {"used": 91.0, "resets_at": 1789482280},
                             "seven_day": {"used": 64.0, "resets_at": 1789739200},
                             "models": [{"name": "Fable", "used": 72.0, "resets_at": 1789739200}]},
                   "fetched_at": 1789479900, "outcome": "ok"},
        "acct-2": {"usage": {"five_hour": None, "seven_day": {"used": 34.0, "resets_at": None}, "models": []},
                   "fetched_at": 1789479000, "outcome": "ok"},
        "acct-3": {"outcome": "failed"}}
    rollout = json.dumps({"timestamp": "2026-09-15T12:03:53.951Z", "type": "event_msg", "payload": {
        "type": "token_count", "info": None, "rate_limits": {
            "limit_id": "codex", "primary": {"used_percent": 12.0, "window_minutes": 300, "resets_at": 1789500000},
            "secondary": {"used_percent": 40.0, "window_minutes": 10080, "resets_at": 1789843280}}}})
    # Then the plan's usage ran out and the newest turn ran on the reserve model, read on its own limit.
    reserve = json.dumps({"timestamp": "2026-09-15T12:04:10.000Z", "type": "event_msg", "payload": {
        "type": "token_count", "info": None, "rate_limits": {
            "limit_id": "gpt_reserve", "primary": {"used_percent": 20.0, "window_minutes": 10080,
                                                   "resets_at": 1789900000}}}})
    on_reserve = json.dumps({"timestamp": "2026-09-15T12:04:11.000Z", "type": "turn_context",
                             "payload": {"model": "gpt-reserve"}})
    pushed = []
    b = bridge(monkeypatch, [])
    b.server = type("Frames", (Quiet,), {"broadcast": lambda self, frame: pushed.append(frame)})()
    # The accounts as the meters shape them, from fixed readings: no store, no Keychain, no network.
    b.meters = type("Meters", (), {"snapshot": lambda self: accounts.meters_snapshot(stored, readings, "acct-1"),
                                   "last_switch": None})()
    b.repository = "https://github.com/example/agents-sidebar"
    monkeypatch.setattr(codex, "read_limits",
                        lambda *_: codex.limits_from_lines([rollout, reserve, on_reserve], 1789480000))
    # The panel follows the terminal in front by default, and its background reads as a colour.
    async def background():
        b.terminal_background = "#1e1e2e"
    monkeypatch.setattr(b, "read_terminal_background", background)
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    b.app = one_session(ClaudeWaitingOnAGate())
    # Beside the gate read through iTerm2, the panes as read_sessions hands them on: a Codex that finished while
    # you looked away, with its task note, model, context and branch; a Claude asking a question, whose note has
    # no title; its teammate at work under it; and a shell.
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    monkeypatch.setattr(sidebar, "TASKS_DIR", str(tasks))
    (tasks / "s-luna.json").write_text(json.dumps({"task": "t3", "title": "Add cache eviction", "activity": "Complete",
                                                   "percent": 100, "done": True, "ts": 1789479600}))
    (tasks / "s-ask.json").write_text(json.dumps({"task": "t1"}))
    asked = {"header": "Store", "question": "Redis or SQLite?", "options": ["Redis", "SQLite"], "multi": False,
             "more": 0}
    def pane(session_id, tab, pane_index, path, name, **more):
        return {"session_id": session_id, "window_id": "w1", "tab_id": f"t{tab}", "window_index": 1,
                "tab_index": tab, "pane_index": pane_index, "path": path, "auto_name": name, "job_name": None,
                **more}
    panes = [
        pane("s-luna", 2, 1, "/Users/x/cache", "codex", agent_state="idle", provider="openai", model="gpt-5.6-luna",
             context=40, branch="feat/cache", idle_since=1789479600, task=sidebar.read_task("s-luna")),
        pane("s-ask", 3, 1, "/Users/x/atlas", "\u2733 atlas", agent_state="blocked", blocked_since=1789480800,
             model="Fable 5.1", question=sidebar.parse_question(json.dumps({"question": asked})),
             task=sidebar.read_task("s-ask"), agents=2),
        pane("s-mate", 3, 2, "/Users/x/atlas", "\u2733 general-purpose", agent_state="working", team="atlas-team",
             agent_name="atlas-tests", model="Opus 5", working_since=1789479700),
        pane("s-zsh", 4, 1, "/Users/x/notes", "zsh", branch="main")]
    read_panes = b.read_sessions
    async def with_panes():
        return await read_panes() + panes
    monkeypatch.setattr(b, "read_sessions", with_panes)
    # The Codex's turn ended while you looked elsewhere.
    monkeypatch.setattr(b.unseen, "step", lambda *_: None)
    monkeypatch.setattr(b.unseen, "sids", {"s-luna"})
    async def unpainted(*_):
        pass
    monkeypatch.setattr(b.marks, "step", unpainted)
    monkeypatch.setattr(b.tab_colours, "step", unpainted)
    monkeypatch.setattr(b.status, "step", unpainted)
    asyncio.run(b.rebuild())
    frame = json.loads(pushed[-1].decode().removeprefix("data: "))
    # The two values that change from run to run: the daemon's own clock on the turn, and its version.
    for group in frame["groups"]:
        for row in group["rows"]:
            if "turn_started" in row:
                row["turn_started"] = 1789480000
    frame["version"] = "0"
    sent = json.dumps(frame, indent=1, sort_keys=True) + "\n"
    if os.environ.get("WRITE_PHONE_FRAME") == "1":
        PHONE_FRAME.write_text(sent)
    assert PHONE_FRAME.read_text() == sent


def test_the_frame_of_resting_cards_the_phone_app_decodes_is_the_one_a_rebuild_sends(monkeypatch, tmp_path):
    """phone-app/Tests/Fixtures/daemon-frame-resting.json: what a card shows past its first question and report. A
    command and why the agent wants it, a turn that failed over a failed Codex job, a project's commands, an exited
    session to resume, and the windows iTerm2 closed. WRITE_PHONE_FRAME=1 writes it afresh."""
    pushed = []
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: None)
    b.server = type("Frames", (Quiet,), {"broadcast": lambda self, frame: pushed.append(frame)})()
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    saved = [sidebar.layout.Pane(f"closed-{at}", "/Users/x/web-shop", "claude", None, 120, 40) for at in range(6)]
    b.offer = sidebar.layout.Layout(1789470000.0, tuple(
        sidebar.layout.Window((0, 0, 1200, 800), tuple(saved[at:at + 3])) for at in (0, 3)))

    def pane(session_id, tab, path, name, **more):
        return {"session_id": session_id, "window_id": "w1", "tab_id": f"t{tab}", "window_index": 1, "tab_index": tab,
                "pane_index": 1, "path": path, "auto_name": name, "job_name": None, "provider": "claude", **more}
    asked = {"tool": "Bash", "summary": "npm run migrate -- --env staging --to 20261228_add_cache_size --verbose",
             "reason": "Apply the new column to the staging database before the tests run", "id": "gate-1"}
    panes = [
        pane("s9", 1, "/Users/x/web-shop", "claude", agent_state="blocked", blocked_since=1789479760, question=asked),
        pane("s-cache", 2, "/Users/x/cache", "claude", agent_state="idle", idle_since=1789479600, model="Fable 5.1",
             context=40, branch="feat/cache", stop_error="overloaded_error",
             conversation="0f8fad5b-d9cb-469f-a165-70867728950e",
             commands=[{"name": "test", "description": "Runs the unit tests."},
                       {"name": "deploy-staging", "description": "Deploys the branch to staging"},
                       {"name": "lint", "description": None}, {"name": "seed", "description": "Fills the database"}],
             subagents=[{"id": "job-1", "parent": None, "type": "review", "since": 1789479400, "ended": 1789479580,
                         "name": None, "model": None, "provider": "codex", "phase": "failed"}]),
        pane("s-old", 3, "/Users/x/old-api", "claude", agent_state="exited", resumable=True)]

    async def only_panes():
        return panes
    monkeypatch.setattr(b, "read_sessions", only_panes)

    async def unpainted(*_):
        pass
    for painter in (b.marks, b.tab_colours, b.status):
        monkeypatch.setattr(painter, "step", unpainted)
    asyncio.run(b.rebuild())
    frame = json.loads(pushed[-1].decode().removeprefix("data: "))
    frame["version"] = "0"
    sent = json.dumps(frame, indent=1, sort_keys=True) + "\n"
    fixture = PHONE_FRAME.with_name("daemon-frame-resting.json")
    if os.environ.get("WRITE_PHONE_FRAME") == "1":
        fixture.write_text(sent)
    assert fixture.read_text() == sent


def test_the_frame_carries_what_a_phone_card_reads(monkeypatch, tmp_path):
    """A phone draws the card from the frame alone: the row's question, clocks and subagents, and the
    settings that change what a card shows, read from the settings file at this rebuild."""
    sidebar.save_settings({"context_threshold": 55, "show_branch": False, "show_task_age": False},
                          sidebar.SETTINGS_FILE)
    pushed = []
    b = bridge(monkeypatch, [])
    b.server = type("Frames", (Quiet,), {"broadcast": lambda self, frame: pushed.append(frame)})()
    monkeypatch.setattr(sidebar, "HOOK_STATE_DIR", str(tmp_path))
    b.app = one_session(ClaudeWaitingOnAGate())
    # The pane's badge and tab colour are iTerm2 profile writes this fake pane has no profile for.
    async def unpainted(*_):
        pass
    monkeypatch.setattr(b.marks, "step", unpainted)
    monkeypatch.setattr(b.tab_colours, "step", unpainted)
    asyncio.run(b.rebuild())
    frame = json.loads(pushed[-1].decode().removeprefix("data: "))
    assert frame["card_settings"] == {
        "context_threshold": 55, "show_branch": False, "show_model": True, "show_task": True,
        "show_task_activity": True, "show_task_age": False, "show_task_bar": True, "show_agents": True,
        "finished_first": True, "finished_wash": True, "project_commands": "both", "show_task_list": True,
        "show_shells": True, "auto_switch": False}
    [card] = [row for group in frame["groups"] for row in group["rows"] if row["session_id"] == "s9"]
    assert card["state"] == "blocked"
    assert card["blocked_since"] == 1789480900
    assert card["question"] == {"tool": "Bash", "summary": "npm run migrate", "id": "gate-1"}
    assert [(sub["name"], sub["since"], sub["ended"]) for sub in card["subagents"]] == [
        ("explorer", 1789480000, None), ("indexer", 1789479000, 1789480500)]


class ClaudeInAProject(Session):
    """An idle Claude whose pane iTerm2 files under PROJECT_PATH, which the test sets to a real folder."""
    session_id = "s9"
    path = None

    async def async_get_variable(self, name):
        if name == "user.claudeState":
            return json.dumps({"state": "idle", "pid": 4949, "ts": 1789480900, "session": "c9"})
        if name == "path":
            return self.path
        return None


def project_with_commands(tmp_path):
    claude = tmp_path / "project" / ".claude"
    (claude / "commands" / "db").mkdir(parents=True)
    (claude / "commands" / "db" / "migrate.md").write_text("---\ndescription: Run migrations\nargument-hint: [name]\n---\n")
    (claude / "commands" / "draft-notes.md").write_text("---\ndescription: Draft the release notes\n---\n")
    return str(tmp_path / "project")


def test_a_claude_card_carries_its_projects_own_commands(monkeypatch, tmp_path):
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    session = ClaudeInAProject()
    session.path = project_with_commands(tmp_path)
    b.app = one_session(session)
    rows = asyncio.run(b.read_sessions())
    [card] = sidebar.snapshot(rows)["groups"][0]["rows"]
    assert card["commands"] == [
        {"name": "db:migrate", "description": "Run migrations"},
        {"name": "draft-notes", "description": "Draft the release notes"}]


def test_with_project_commands_off_no_project_is_read_and_no_card_carries_any(monkeypatch, tmp_path):
    """Nor is the prompt history read."""
    sidebar.SETTINGS_FILE.write_text(json.dumps({"project_commands": "off"}))
    read = []
    monkeypatch.setattr(sidebar.project_commands, "scan", lambda path: read.append(path) or [])
    monkeypatch.setattr(sidebar.command_use.CommandUse, "read", lambda use: read.append(use.path) or 0)
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    session = ClaudeInAProject()
    session.path = project_with_commands(tmp_path)
    b.app = one_session(session)
    rows = asyncio.run(b.read_sessions())
    [card] = sidebar.snapshot(rows)["groups"][0]["rows"]
    assert (read, "commands" in card) == ([], False)


def prompted(project, display):
    """One line of Claude Code's prompt history, for a prompt typed in `project`."""
    return json.dumps({"display": display, "pastedContents": {}, "project": project, "sessionId": "c9",
                       "timestamp": 1789480900000}) + "\n"


def command_names(b):
    """The names of the commands the one card carries, in its order, after a reading."""
    [card] = sidebar.snapshot(asyncio.run(b.read_sessions()))["groups"][0]["rows"]
    return [command["name"] for command in card["commands"]]


def test_a_cards_commands_come_most_used_in_its_folder_first(monkeypatch, tmp_path, prompt_history_of_the_test):
    """Counted from Claude Code's prompt history: a use in another folder counts for nothing there, commands used as
    often keep their order by name, and a command typed since the last reading moves up at the next."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    session = ClaudeInAProject()
    session.path = project_with_commands(tmp_path)
    (tmp_path / "project" / ".claude" / "commands" / "build.md").write_text("---\ndescription: Build it\n---\n")
    b.app = one_session(session)
    prompt_history_of_the_test.write_text(prompted(session.path, "/draft-notes") * 2
                                          + prompted(str(tmp_path / "elsewhere"), "/build") * 9
                                          + prompted(session.path, "build the app"))
    [card] = sidebar.snapshot(asyncio.run(b.read_sessions()))["groups"][0]["rows"]
    assert card["commands"] == [
        {"name": "draft-notes", "description": "Draft the release notes"},
        {"name": "build", "description": "Build it"},
        {"name": "db:migrate", "description": "Run migrations"}]
    with open(prompt_history_of_the_test, "a", encoding="utf-8") as history:
        history.write(prompted(session.path, "/db:migrate add-users") * 3)
    assert command_names(b) == ["db:migrate", "draft-notes", "build"]


def test_a_history_that_cannot_be_read_is_said_once_and_the_cards_keep_their_order(monkeypatch, tmp_path,
                                                                                  prompt_history_of_the_test):
    """Its lines that are not prompts are counted in daemon.log, never quoted."""
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    session = ClaudeInAProject()
    session.path = project_with_commands(tmp_path)
    b.app = one_session(session)
    prompt_history_of_the_test.write_text(prompted(session.path, "/draft-notes") + "a secret pasted alone\n")
    assert command_names(b) == ["draft-notes", "db:migrate"]
    prompt_history_of_the_test.unlink()
    prompt_history_of_the_test.mkdir()
    assert command_names(b) == ["draft-notes", "db:migrate"]
    assert command_names(b) == ["draft-notes", "db:migrate"]
    logged = [line.split(" ", 2)[2] for line in (tmp_path / "daemon.log").read_text().splitlines()]
    assert logged == [f"1 lines of {prompt_history_of_the_test} not read",
                      f"command use not read from {prompt_history_of_the_test}: "
                      f"[Errno 21] Is a directory: '{prompt_history_of_the_test}'"]


def test_a_projects_commands_are_read_once_a_minute(monkeypatch, tmp_path):
    read = []
    scan = sidebar.project_commands.scan
    monkeypatch.setattr(sidebar.project_commands, "scan", lambda path: read.append(path) or scan(path))
    clock = [1000.0]
    monkeypatch.setattr(sidebar.time, "monotonic", lambda: clock[0])
    b = bridge(monkeypatch, [])
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    session = ClaudeInAProject()
    session.path = project_with_commands(tmp_path)
    b.app = one_session(session)
    for now in (1000.0, 1059.0, 1061.0):
        clock[0] = now
        asyncio.run(b.read_sessions())
    assert read == [session.path, session.path]


def test_the_frames_settings_rev_moves_with_a_saved_setting_and_with_nothing_else(monkeypatch):
    """The panel's page and the phone's settings read the settings again when this number moves, so a setting changed
    in one shows in the other; one that moved on every rebuild would have them read without end."""
    b = bridge(monkeypatch, [])
    asyncio.run(b.rebuild())
    asyncio.run(b.rebuild())
    assert b.latest["settings_rev"] == 0
    sidebar.save_settings({"taskmaster": True})
    asyncio.run(b.rebuild())
    asyncio.run(b.rebuild())
    assert b.latest["settings_rev"] == 1
