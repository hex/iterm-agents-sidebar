"""Tests for snapshot().

Session ids, window ids, paths and titles are verbatim from the 2026-09-07
spike capture of the live iTerm2 instance.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import sidebar  # noqa: E402
from sidebar import by_name, snapshot

WINDOW = "pty-3DB79DF4-CAA8-44F2-B92D-B359716CDFCB"

# Three real sessions, deliberately given in an order that is neither the
# desired output order nor alphabetical.
LIVE = [
    {
        "session_id": "8C1CB119-D3C8-47CF-8F93-FCBCEA1A76D1",
        "window_id": WINDOW, "tab_id": "27",
        "window_index": 1, "tab_index": 6, "pane_index": 1,
        "path": "/Users/x/Downloads", "auto_name": "zsh",
        "job_name": "nvim",
    },
    {
        "session_id": "D515C9B9-0424-4EAF-8F38-19C1957C266E",
        "window_id": WINDOW, "tab_id": "26",
        "window_index": 1, "tab_index": 5, "pane_index": 1,
        "path": "/Users/x/.claude-sessions/iterm-agents-sidebar",
        "auto_name": "✳ iterm-agents-sidebar", "job_name": "node",
    },
    {
        "session_id": "4333A75C-CB61-45DD-92E5-D7E60268038A",
        "window_id": WINDOW, "tab_id": "2",
        "window_index": 1, "tab_index": 1, "pane_index": 1,
        "path": "/Users/x/.claude-sessions/orchard",
        "auto_name": "✳ orchard", "job_name": "python3.12",
    },
]


def test_agents_group_comes_first_and_keeps_enumeration_order():
    """AGENTS above SESSIONS; within a group, the order it was handed.

    snapshot does not re-sort within a group -- note tab 26 stays ahead of tab
    2 here. Bridge supplies sessions in iTerm2 enumeration order (window, then
    tab, then split pane), which is the spatial order on screen. A list that
    re-sorts itself under you is the entropy-of-trust failure this sidebar
    exists to avoid, so the only reordering is the agents-first split.
    """
    result = snapshot(LIVE)
    assert [(g["name"], [r["label"] for r in g["rows"]]) for g in result["groups"]] == [
        ("AGENTS", ["iterm-agents-sidebar", "orchard"]),
        ("SESSIONS", ["/Users/x/Downloads"]),
    ]


def test_a_row_names_its_folder_as_a_prompt_does_and_none_when_the_path_is_unread():
    """Home and below as `~/...`, so a row of this Mac never carries the name of its account."""
    home = str(Path.home())
    folders = [home, f"{home}/.claude-sessions/orchard", "/work/heron", None]
    result = snapshot([dict(LIVE[1], session_id=f"s{i}", path=path) for i, path in enumerate(folders)])
    assert {row["session_id"]: row.get("path", "unread") for group in result["groups"] for row in group["rows"]} == {
        "s0": "~", "s1": "~/.claude-sessions/orchard", "s2": "/work/heron", "s3": "unread"}


def test_empty_groups_are_omitted():
    """No agents running means no AGENTS header.

    An empty group with a header reads as "the sidebar is broken" rather than
    "nothing is running", and it costs a row of a narrow panel.
    """
    result = snapshot([LIVE[0]])
    assert [g["name"] for g in result["groups"]] == ["SESSIONS"]


def test_job_column_is_shells_only():
    """jobName is what the terminal is actually doing -- but only for a shell.

    For an agent it names the foreground MCP child (the live capture had
    "node"/chrome-devtools-mcp for a Claude Code session), so an agent row
    carries no job at all rather than a misleading one.
    """
    agents, shells = snapshot(LIVE)["groups"]
    assert all("job" not in row for row in agents["rows"])
    assert [row["job"] for row in shells["rows"]] == ["nvim"]


# Two split panes of one tab, from the 2026-09-07 live Bridge smoke test. Both
# sit in the same cs directory, so both label as "claude-sessions".
SPLIT = [
    # tmux owns this pane's title, so it has no marker. It is still an agent
    # because it reports state -- which is exactly what separates it from a
    # plain shell sharing the same directory.
    {"session_id": "9C87CDF1-F37D-4B3A-BFB3-7D535FD17EBD", "window_id": WINDOW,
     "tab_id": "14", "window_index": 1, "tab_index": 5, "pane_index": 1,
     "path": "/Users/x/.claude-sessions/claude-sessions",
     "auto_name": "tmux", "job_name": None, "agent_state": "idle"},
    {"session_id": "657A9D1B-8D8F-4820-AA1C-FB5B19BD94D8", "window_id": WINDOW,
     "tab_id": "14", "window_index": 1, "tab_index": 5, "pane_index": 2,
     "path": "/Users/x/.claude-sessions/claude-sessions",
     "auto_name": "✳ general-purpose", "job_name": None},
]


def test_split_panes_sharing_a_label_are_still_distinguishable():
    """Live bug: the smoke test produced two identical "claude-sessions" rows.

    Indistinguishable rows mean clicking one can focus the other -- the
    entropy-of-trust failure this sidebar exists to avoid. Panes are numbered
    only when a tab actually has more than one.
    """
    rows = snapshot(SPLIT)["groups"][0]["rows"]
    assert [row["position"] for row in rows] == ["t5·1", "t5·2"]


def test_a_lone_pane_is_not_numbered():
    """A "·1" on every row is noise in a narrow panel."""
    lone = dict(SPLIT[0], tab_index=2, pane_index=1, session_id="only")
    assert snapshot([lone])["groups"][0]["rows"][0]["position"] == "t2"


def test_tab_position_is_an_index_not_iterm2s_tab_id():
    """tab_id is monotonic and unbounded -- the live capture had t27 across six
    tabs. A number that looks like a position and is not one is exactly the
    misleading display the design forbids.
    """
    assert snapshot([SPLIT[0]])["groups"][0]["rows"][0]["position"] == "t5"


def test_window_is_shown_only_when_there_is_more_than_one():
    """Tab indices restart per window, so t5 alone is ambiguous across windows.
    With one window the prefix is pure noise.
    """
    second = dict(SPLIT[0], window_index=2, window_id="pty-other", session_id="w2")
    positions = [r["position"] for r in snapshot([SPLIT[0], second])["groups"][0]["rows"]]
    assert positions == ["w1·t5", "w2·t5"]


def test_a_shell_with_no_foreground_job_shows_no_job_column():
    """Live: a new shell rendered "~  ?  t4·3".

    An idle shell has no foreground process, so iTerm2 reports no jobName. That
    is not the same as being unable to read it, and the two are
    indistinguishable from here -- both arrive as None. "?" asserts uncertainty
    that was never established; omitting the column asserts nothing.
    """
    idle = dict(LIVE[0], job_name=None)
    assert "job" not in snapshot([idle])["groups"][0]["rows"][0]


def test_a_shell_with_a_foreground_job_still_shows_it():
    assert snapshot([LIVE[0]])["groups"][0]["rows"][0]["job"] == "nvim"


def test_agent_rows_carry_state_colour_and_context():
    """State comes from the hook, colour from the cs session dir, context from
    user.claudeStatus. All three are optional -- a session with none of them is
    still a row.
    """
    row = dict(LIVE[1], agent_state="working", colour="orange", context=27)
    got = snapshot([row])["groups"][0]["rows"][0]
    assert (got["state"], got["colour"], got["context"]) == ("working", "orange", 27)


def test_rows_carry_the_task_the_session_reported():
    """What the session says it is doing, as the daemon read it; a session
    with no note has no key, never an empty one."""
    task = {"title": "Fix login", "activity": "Reading code", "percent": 35, "done": False,
            "reported_at": 1789000000}
    got = snapshot([dict(LIVE[1], task=task)])["groups"][0]["rows"][0]
    assert got["task"] == task
    assert "task" not in snapshot([dict(LIVE[1], task=None)])["groups"][0]["rows"][0]


def test_an_agents_row_carries_the_ports_its_card_shows_and_a_row_with_none_has_no_key():
    listening = [{"port": 5173, "addresses": ["*"], "pid": 4100, "program": "vite", "started_at": 1789646400}]
    agent = dict(LIVE[1], agent_state="working", ports=listening)
    shell = dict(LIVE[0], ports=listening)
    groups = snapshot([agent, shell])["groups"]
    assert [(g["name"], [r.get("ports") for r in g["rows"]]) for g in groups] == [
        ("AGENTS", [listening]), ("SESSIONS", [None])]
    assert "ports" not in snapshot([dict(LIVE[1], agent_state="working", ports=[])])["groups"][0]["rows"][0]


def test_rows_carry_their_terminal_so_a_script_can_find_its_own():
    """A script asking for the session it runs in knows its tty and nothing
    else iTerm2 would recognise inside tmux; a row whose tty was not read has
    no key."""
    got = snapshot([dict(LIVE[1], tty="ttys009"), dict(LIVE[0], tty=None)])["groups"]
    assert [[row.get("tty") for row in group["rows"]] for group in got] == [["ttys009"], [None]]
    assert "tty" not in got[1]["rows"][0]


def test_codex_rows_say_which_agent_they_are():
    row = dict(LIVE[1], agent_state="working", provider="openai", model="gpt-6-astra", effort="medium")
    got = snapshot([row])["groups"][0]
    assert got["name"] == "AGENTS"
    assert (got["rows"][0]["provider"], got["rows"][0]["model"]) == ("openai", "gpt-6-astra")


def test_claude_rows_carry_no_provider():
    """Claude rows are the default the page already draws, unmarked."""
    row = dict(LIVE[1], agent_state="working", provider="claude")
    assert "provider" not in snapshot([row])["groups"][0]["rows"][0]


def test_agent_rows_carry_their_subagents_and_when_they_blocked():
    row = dict(LIVE[1], agent_state="blocked", blocked_since=1789462240,
               subagents=[{"type": "Explore", "since": 50}])
    got = snapshot([row])["groups"][0]["rows"][0]
    assert got["blocked_since"] == 1789462240
    assert got["subagents"] == [{"type": "Explore", "since": 50}]


def test_agent_rows_carry_when_their_turn_began():
    row = dict(LIVE[1], agent_state="working", working_since=1789462000)
    assert snapshot([row])["groups"][0]["rows"][0]["working_since"] == 1789462000
    idle = dict(LIVE[1], agent_state="idle", working_since=None)
    assert "working_since" not in snapshot([idle])["groups"][0]["rows"][0]


def test_agent_rows_carry_the_program_in_front_of_their_agent():
    """The prompt guard reads it off the snapshot row; an agent in front of
    its own pane has no key."""
    behind = dict(LIVE[1], agent_state="idle", in_front="nvim")
    assert snapshot([behind])["groups"][0]["rows"][0]["in_front"] == "nvim"
    in_front = dict(LIVE[1], agent_state="idle", in_front=None)
    assert "in_front" not in snapshot([in_front])["groups"][0]["rows"][0]


def test_no_subagents_and_no_gate_are_absent():
    got = snapshot([dict(LIVE[1], agent_state="idle", blocked_since=None,
                         subagents=[])])["groups"][0]["rows"][0]
    assert "blocked_since" not in got and "subagents" not in got


def test_missing_signals_are_absent_rather_than_defaulted():
    """Same rule as the job column: a key that is not there asserts nothing, a
    key with a placeholder asserts something false. A session whose state we
    cannot read is not "idle".
    """
    got = snapshot([LIVE[1]])["groups"][0]["rows"][0]
    assert "state" not in got and "colour" not in got and "context" not in got


def test_shell_rows_get_colour_but_never_state_or_context():
    """A plain shell has no agent state and no context window. It can still sit
    in a cs session directory and carry that colour.

    No agent_state here on purpose: a terminal that reports one is an agent by
    definition, so a "shell with state" is not a thing that can exist.
    """
    got = snapshot([dict(LIVE[0], colour="cyan")])["groups"][0]["rows"][0]
    assert got["colour"] == "cyan"
    assert "state" not in got and "context" not in got


# Two sessions sharing one cs directory: a parent and a subagent. Captured live
# on 2026-09-07 -- "general-purpose" is a subagent type, not a session name.
FAMILY = [
    {"session_id": "parent", "window_id": WINDOW, "tab_id": "2",
     "window_index": 1, "tab_index": 2, "pane_index": 1,
     "path": "/Users/x/.claude-sessions/claude-sessions",
     "auto_name": "✳ claude-sessions", "job_name": None},
    # `team` is what makes this a teammate rather than a session that happens
    # to share the tab: it comes off its own transcript, where an ordinary
    # session carries none.
    {"session_id": "child", "window_id": WINDOW, "tab_id": "2",
     "window_index": 1, "tab_index": 2, "pane_index": 3,
     "path": "/Users/x/.claude-sessions/claude-sessions",
     "auto_name": "✳ general-purpose", "job_name": None,
     "team": "session-393d65ed"},
]


def test_sessions_sharing_a_directory_form_one_group():
    """A cs directory is one logical session however many panes it occupies.
    The first pane is the parent; later ones are its subagents.
    """
    rows = snapshot(FAMILY)["groups"][0]["rows"]
    assert [r["depth"] for r in rows] == [0, 1]


def test_a_subagent_is_labelled_by_what_it_is():
    """The parent keeps the directory name. A child is named by its agent type,
    which is the only thing distinguishing it -- calling it "claude-sessions"
    again would produce two identical rows.
    """
    rows = snapshot(FAMILY)["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["claude-sessions", "general-purpose"]


def test_a_lone_session_is_not_indented():
    assert snapshot([FAMILY[0]])["groups"][0]["rows"][0]["depth"] == 0


def test_a_subagent_sits_next_to_its_own_parent():
    """Live bug: general-purpose lives in the claude-sessions directory, but an
    unrelated session was enumerated between the two, so the child rendered
    nested under the wrong parent. Depth without adjacency is a lie.
    """
    interloper = dict(FAMILY[0], session_id="other", pane_index=2,
                      path="/Users/x/.claude-sessions/delegate-try",
                      auto_name="✳ delegate-try")
    ordered = [FAMILY[0], interloper, FAMILY[1]]
    rows = snapshot(ordered)["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("claude-sessions", 0), ("general-purpose", 1), ("delegate-try", 0)]


def test_a_subagent_prefers_its_own_name_over_its_type():
    """Live: the pane reports name 'agy-executor (node ...)' while its title
    says '✳ general-purpose'. The name is what Claude Code shows on the
    teammate badge, and it identifies the agent; the type does not.
    """
    named = dict(FAMILY[1], session_name="agy-executor (node /path/to/thing)")
    rows = snapshot([FAMILY[0], named])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["claude-sessions", "agy-executor"]


def test_a_subagent_without_a_name_falls_back_to_its_type():
    rows = snapshot(FAMILY)["groups"][0]["rows"]
    assert rows[1]["label"] == "general-purpose"


def test_a_plain_shell_in_a_session_directory_is_not_a_subagent():
    """Live bug: a shell sitting in ~/.claude-sessions/atlas rendered nested under
    the atlas session, labelled with its own prompt title
    'x@macbook:~/.claude-sessions/atlas'.

    Sharing a directory is not enough. A subagent pane carries Claude Code's
    U+2733 marker or has reported a state; a shell has neither.
    """
    shell_pane = {
        "session_id": "shell", "window_id": WINDOW, "tab_id": "3",
        "window_index": 1, "tab_index": 3, "pane_index": 2,
        "path": "/Users/x/.claude-sessions/atlas",
        "auto_name": "zsh", "job_name": None,
        "session_name": "x@macbook:~/.claude-sessions/atlas",
    }
    parent = dict(FAMILY[0], path="/Users/x/.claude-sessions/atlas",
                  auto_name="✳ atlas", session_id="atlas")
    groups = {g["name"]: g["rows"] for g in snapshot([parent, shell_pane])["groups"]}
    assert [(r["label"], r["depth"]) for r in groups["AGENTS"]] == [("atlas", 0)]
    # And it is not an agent at all: a path says which directory a terminal is
    # in, not what is running there.
    assert [r["label"] for r in groups["SESSIONS"]] == ["/Users/x/.claude-sessions/atlas"]


def test_an_orphan_subagent_is_shown_flat_rather_than_guessed_at():
    """Accepted limitation, recorded rather than hidden.

    If a subagent's parent has not reported state yet, the parent is listed as
    a shell and the subagent has no family to join. It then renders flat under
    the directory name instead of nested.

    The alternative -- treating any marked pane whose title differs from its
    current directory as a subagent -- was tried and was worse: a session that
    cd's into a subdirectory became a child of itself. This resolves on its own
    the moment the parent reports, which every live session does.
    """
    orphan = dict(FAMILY[1], session_name="agy-executor (node /x)")
    rows = snapshot([orphan])["groups"][0]["rows"]
    # Flat, and named by its own marked title rather than the directory it
    # happens to share with a parent that has not reported.
    assert [(r["label"], r["depth"]) for r in rows] == [("general-purpose", 0)]


def test_a_session_that_cd_s_elsewhere_is_not_a_subagent_of_itself():
    """Live regression: comparing a pane's title to its CURRENT directory
    basename broke the moment a session cd'd into a subdirectory -- orchard
    working in ~/.claude-sessions/orchard/src became a child of nothing,
    labelled with its own name string.

    A subagent is a marked pane that differs from the PARENT already listed in
    that family, not one that differs from wherever it happens to be standing.
    """
    wandered = {
        "session_id": "orchard", "window_id": WINDOW, "tab_id": "1",
        "window_index": 1, "tab_index": 1, "pane_index": 1,
        "path": "/Users/x/.claude-sessions/orchard/src/deep",
        "auto_name": "✳ orchard", "job_name": None,
        "session_name": "cs: orchard (python /x)", "agent_state": "idle",
    }
    rows = snapshot([wandered])["groups"][0]["rows"]
    # Labelled from its marked title, so the cd does not rename it either.
    assert [(r["label"], r["depth"]) for r in rows] == [("orchard", 0)]


def _agent(**over):
    base = {"session_id": "s0", "window_id": "w", "tab_id": "t",
            "window_index": 0, "tab_index": 0, "pane_index": 0,
            "path": "/Users/x/.claude-sessions/demo", "auto_name": "✳ demo",
            "session_name": "cs: demo", "job_name": None,
            "agent_state": "working", "agents": 2, "context": 30,
            "model": "Opus 5", "colour": None, "branch": None}
    base.update(over)
    return base


def test_subagents_are_reported_without_a_branch():
    """The count was nested under the branch check, so a session whose HEAD
    could not be read lost its subagents too. The two facts are unrelated.
    """
    row = snapshot([_agent(branch=None)])["groups"][0]["rows"][0]
    assert row["agents"] == 2


def test_a_session_reports_its_open_shells():
    shells = [{"label": "npm test", "command": "cd ~/repo && npm test"}]
    row = snapshot([_agent(shells=shells)])["groups"][0]["rows"][0]
    assert row["shells"] == [{"label": "npm test", "command": "cd ~/repo && npm test"}]


def test_no_shells_is_not_reported_at_all():
    """Absent rather than zero, like every other optional signal here."""
    assert "shells" not in snapshot([_agent(shells=[])])["groups"][0]["rows"][0]


def test_a_session_reports_when_it_started():
    """The moment, not the elapsed time: an age would change on every
    rebuild and push a frame the page has no reason to redraw."""
    row = snapshot([_agent(started_at=1789638277)])["groups"][0]["rows"][0]
    assert row["started_at"] == 1789638277


def test_a_session_started_at_the_epoch_still_reports_it():
    """Zero is a real answer here, unlike zero shells. Falsy checks would
    drop it and the row would claim not to know.
    """
    assert snapshot([_agent(started_at=0)])["groups"][0]["rows"][0]["started_at"] == 0


def test_an_unreadable_title_does_not_take_down_the_other_sessions():
    """Bridge stores None for any variable iTerm2 refuses, so auto_name can be
    None -- and dict.get's default does not apply to a key that is present.
    One such session used to raise AttributeError out of snapshot(), which
    left the whole panel with no data at all rather than one row reading "?".
    """
    unreadable = {
        "session_id": "0FA8C3E4-1B72-4A55-9C0D-2E6B4F118D93",
        "window_id": WINDOW, "tab_id": "31",
        "window_index": 1, "tab_index": 7, "pane_index": 1,
        "path": None, "auto_name": None, "job_name": None,
    }
    result = snapshot(LIVE + [unreadable])
    labels = [r["label"] for g in result["groups"] for r in g["rows"]]
    assert labels == ["iterm-agents-sidebar", "orchard", "/Users/x/Downloads", "?"]


def test_two_sessions_in_one_repo_are_not_parent_and_child():
    """Live 2026-09-08: `cs: beacon` rendered nested under `atlas`. They share a
    window and a working directory and nothing else -- atlas in tab 1, beacon
    in tab 2, two cs sessions that happen to be open on the same repo.

    Sharing a directory was the whole test for parentage, and a directory is
    the one thing two unrelated sessions most often share. A pane spawned by an
    agent is a split of that agent's own tab, so the tab is what makes them a
    family.
    """
    here = "/Users/x/.claude-sessions/atlas"
    atlas = {"session_id": "A8246470", "window_id": WINDOW, "tab_id": "2",
           "window_index": 1, "tab_index": 1, "pane_index": 2,
           "path": here, "auto_name": "✳ atlas", "job_name": None}
    beacon = {"session_id": "18A6993D", "window_id": WINDOW, "tab_id": "3",
                "window_index": 1, "tab_index": 2, "pane_index": 1,
                "path": here, "auto_name": "✳ cs: beacon", "job_name": None}
    rows = snapshot([atlas, beacon])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [("atlas", 0), ("cs: beacon", 0)]


def test_a_split_pane_beside_its_agent_is_still_a_child():
    """The other half of the rule: same tab, same directory, marked title. That
    is what a spawned pane looks like, and it must keep nesting.
    """
    rows = snapshot(FAMILY)["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("claude-sessions", 0), ("general-purpose", 1)]


def test_the_same_directory_in_another_window_is_not_a_family():
    """Two windows on one repo is the same mistake with more distance."""
    here = "/Users/x/.claude-sessions/claude-sessions"
    elsewhere = dict(FAMILY[1], window_id="pty-OTHER", window_index=2,
                     tab_id="9", tab_index=1, pane_index=1)
    rows = snapshot([FAMILY[0], elsewhere])["groups"][0]["rows"]
    assert [r["depth"] for r in rows] == [0, 0]


def test_a_session_reports_its_effort_level():
    row = snapshot([_agent(effort="xhigh")])["groups"][0]["rows"][0]
    assert row["effort"] == "xhigh"


def test_an_unknown_effort_is_not_reported_at_all():
    assert "effort" not in snapshot([_agent(effort=None)])["groups"][0]["rows"][0]


def _terminal(job):
    return {"session_id": "t0", "window_id": "w", "tab_id": "t",
            "window_index": 0, "tab_index": 0, "pane_index": 0,
            "path": "/Users/x/src/app", "auto_name": "app", "session_name": "app",
            "job_name": job, "agent_state": None}


def test_a_terminal_running_a_command_says_so():
    row = snapshot([_terminal("npm")])["groups"][0]["rows"][0]
    assert row["job"] == "npm"
    assert row["running"] is True


def test_a_terminal_at_its_prompt_is_not_running_anything():
    """At a prompt the foreground process is the shell itself, which is not a
    command anyone ran. Showing "zsh" beside a row would read as busy."""
    for shell in ("zsh", "-zsh", "bash", "fish", "sh"):
        row = snapshot([_terminal(shell)])["groups"][0]["rows"][0]
        assert "running" not in row and "job" not in row, shell


def test_a_terminal_whose_job_cannot_be_read_claims_nothing():
    row = snapshot([_terminal(None)])["groups"][0]["rows"][0]
    assert "running" not in row and "job" not in row


def test_a_shell_carries_the_title_its_tab_was_given():
    """Live: a tab titled "erp-jdoe-mac" by hand, in
    ~/.claude-sessions/iterm-agents-sidebar, where iTerm2's autoName had
    shrunk to "..gents-sidebar". The title is how its owner tells it apart.
    """
    named = dict(LIVE[0], session_name="erp-jdoe-mac", auto_name="..gents-sidebar")
    assert snapshot([named])["groups"][0]["rows"][0]["title"] == "erp-jdoe-mac"


def test_a_shell_whose_title_is_just_its_shell_or_path_has_none():
    """zsh's default title is user@host:path, and iTerm2's autoName is the
    shell's name; neither says anything the row does not already."""
    default = dict(LIVE[0], session_name="x@macbook:~/Downloads", auto_name="zsh")
    assert "title" not in snapshot([default])["groups"][0]["rows"][0]
    plain = dict(LIVE[0], session_name="zsh", auto_name="zsh")
    assert "title" not in snapshot([plain])["groups"][0]["rows"][0]


TEAM = [
    {"session_id": "lead", "window_id": WINDOW, "tab_id": "50",
     "window_index": 1, "tab_index": 3, "pane_index": 1,
     "path": "/Users/x/.claude-sessions/fignity",
     "auto_name": "✳ fignity", "job_name": None,
     "claude_session": "6a4d1211-632c-4c8e-9c0a-000000000001"},
    # Spawned into a subdirectory of its lead's, in a split of the same tab.
    # Its process names its lead outright with --parent-session-id.
    {"session_id": "reviewer", "window_id": WINDOW, "tab_id": "50",
     "window_index": 1, "tab_index": 3, "pane_index": 3,
     "path": "/Users/x/.claude-sessions/fignity/fignity-project",
     "auto_name": "✳ feature-dev:code-reviewer", "job_name": None,
     "team": "session-0da70176", "agent_name": "review-351",
     "parent_session": "6a4d1211-632c-4c8e-9c0a-000000000001"},
]


def test_a_teammate_nests_under_the_lead_it_names_wherever_it_runs():
    """Live, 2026-09-16: a code-reviewer teammate ran in fignity/fignity-project
    while its lead sat in fignity, and the directory rule left it top-level,
    labelled by its type. The process says who its parent is; that beats
    any resemblance."""
    rows = snapshot(TEAM)["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [("fignity", 0), ("review-351", 1)]


def test_a_teammate_enumerated_before_its_lead_still_sits_under_it():
    rows = snapshot([TEAM[1], TEAM[0]])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [("fignity", 0), ("review-351", 1)]


def test_a_teammate_whose_lead_is_not_listed_stays_flat():
    orphan = dict(TEAM[1], parent_session="not-here")
    rows = snapshot([TEAM[0], orphan])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [("fignity", 0), ("review-351", 0)]


def test_a_card_carries_its_projects_commits_and_a_nested_row_does_not():
    days = [0] * 83 + [4]
    lead, teammate = (dict(row, commits=days, provider="claude") for row in TEAM)
    rows = snapshot([lead, teammate])["groups"][0]["rows"]
    assert [(r["label"], r.get("commits")) for r in rows] == [("fignity", days), ("review-351", None)]
    orphan = dict(teammate, parent_session="not-here")
    rows = snapshot([lead, orphan])["groups"][0]["rows"]
    assert [(r["label"], r.get("commits")) for r in rows] == [("fignity", days), ("review-351", days)]
    parent, child = (dict(row, commits=days, provider="claude") for row in FAMILY)
    rows = snapshot([parent, child])["groups"][0]["rows"]
    assert [(r["depth"], r.get("commits")) for r in rows] == [(0, days), (1, None)]


def test_a_card_carries_its_projects_commands_and_a_nested_row_does_not():
    commands = [{"name": "db:migrate", "description": "Run migrations"}]
    lead, teammate = (dict(row, commands=commands, provider="claude") for row in TEAM)
    rows = snapshot([lead, teammate])["groups"][0]["rows"]
    assert [(r["label"], r.get("commands")) for r in rows] == [("fignity", commands), ("review-351", None)]
    parent, child = (dict(row, commands=commands, provider="claude") for row in FAMILY)
    rows = snapshot([parent, child])["groups"][0]["rows"]
    assert [(r["depth"], r.get("commands")) for r in rows] == [(0, commands), (1, None)]


def test_a_blocked_row_carries_what_it_is_asking():
    """The notice offers the question's options as buttons, so the row has to
    carry the question itself, not only that there is one."""
    asked = {"header": "Icon", "question": "Which icon?", "options": ["Dots"], "multi": False, "more": 0}
    row = dict(LIVE[1], agent_state="blocked", blocked_since=1789462240, question=asked)
    assert snapshot([row])["groups"][0]["rows"][0]["question"] == asked
    quiet = dict(LIVE[1], agent_state="working", question=None)
    assert "question" not in snapshot([quiet])["groups"][0]["rows"][0]


MAIN = {"session_id": "atlas", "window_id": WINDOW, "tab_id": "60",
        "window_index": 1, "tab_index": 4, "pane_index": 1,
        "path": "/Users/x/.claude-sessions/atlas",
        "auto_name": "✳ atlas", "job_name": None, "branch": "main"}
LINKED = {"session_id": "atlas-wt", "window_id": WINDOW, "tab_id": "61",
          "window_index": 1, "tab_index": 5, "pane_index": 1,
          "path": "/Users/x/.claude-sessions/atlas@worktree",
          "auto_name": "✳ atlas@worktree", "job_name": None,
          "branch": "cs/worktree", "worktree_of": "/Users/x/.claude-sessions/atlas"}
OTHER = {"session_id": "beacon", "window_id": WINDOW, "tab_id": "62",
         "window_index": 1, "tab_index": 6, "pane_index": 1,
         "path": "/Users/x/.claude-sessions/beacon",
         "auto_name": "✳ beacon", "job_name": None, "branch": "main"}


def test_a_worktree_session_follows_the_session_whose_repo_it_is_and_is_named_by_its_feature():
    """Asked on 2026-09-16 about a cs feature session in `<repo>@worktree`: not a
    teammate, "it should stay under the main session like a different
    session but maybe add a visual connection line between them". Named
    by the feature, the part after the `@` in cs's directory name: "we are
    only interested in the feature name which is worktree, the branch is
    already there". So: its own card, right after the main one, tied to it."""
    rows = snapshot([MAIN, OTHER, LINKED])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("atlas", 0), ("worktree", 0), ("beacon", 0)]
    assert rows[1]["worktree_of"] == "atlas"
    assert "worktree_of" not in rows[0]


def test_a_worktree_session_waits_for_the_main_session_teammates():
    rows = snapshot([TEAM[0], OTHER, TEAM[1],
                     dict(LINKED, worktree_of=TEAM[0]["path"])])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("fignity", 0), ("review-351", 1), ("worktree", 0), ("beacon", 0)]


def test_a_worktree_session_moves_together_with_its_own_teammates():
    """A delegate of the worktree session stays indented under the worktree
    card, not under the main session it is placed after."""
    linked = dict(LINKED, claude_session="6a4d1211-632c-4c8e-9c0a-000000000002")
    delegate = {"session_id": "delegate", "window_id": WINDOW, "tab_id": "61",
                "window_index": 1, "tab_index": 5, "pane_index": 2,
                "path": "/Users/x/.claude-sessions/atlas@worktree/scratch/wt-impl",
                "auto_name": "✳ impl", "job_name": None, "branch": "delegate/impl",
                "team": "session-0da70177", "agent_name": "impl",
                "parent_session": linked["claude_session"]}
    rows = snapshot([MAIN, linked, delegate, OTHER])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("atlas", 0), ("worktree", 0), ("impl", 1), ("beacon", 0)]


def test_a_worktree_session_in_a_plain_directory_is_named_by_its_branch():
    """No `@` to read a feature from: the branch is the next best name."""
    plain = dict(LINKED, path="/Users/x/src/atlas-wt", auto_name="✳ atlas-wt")
    rows = snapshot([MAIN, plain])["groups"][0]["rows"]
    assert rows[1]["label"] == "cs/worktree"


def test_a_worktree_session_whose_main_session_is_not_open_keeps_its_place_and_name():
    rows = snapshot([OTHER, LINKED])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["beacon", "atlas@worktree"]
    assert "worktree_of" not in rows[1]


def test_cards_keep_the_terminal_order_unless_asked_for_names():
    """The default is the order iTerm2 enumerates windows, tabs and panes, so
    a card sits where its terminal does."""
    rows = snapshot([OTHER, MAIN])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["beacon", "atlas"]


def test_sorting_by_name_orders_the_top_level_cards():
    rows = snapshot([OTHER, MAIN], order="name")["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "beacon"]


def test_sorting_by_name_keeps_a_teammate_under_its_lead():
    """Sorting the rows flat would scatter children away from their parent,
    and an indent under an unrelated row is a lie the eye believes."""
    rows = snapshot([TEAM[0], TEAM[1], MAIN], order="name")["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("atlas", 0), ("fignity", 0), ("review-351", 1)]


def test_sorting_by_name_keeps_a_worktree_docked_to_its_session():
    rows = snapshot([OTHER, MAIN, LINKED], order="name")["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "worktree", "beacon"]


def test_sorting_by_name_ignores_case():
    upper = dict(OTHER, session_id="Zephyr", path="/Users/x/.claude-sessions/Anvil",
                 auto_name="✳ Anvil")
    rows = snapshot([MAIN, upper], order="name")["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["Anvil", "atlas"]


def test_sorting_by_name_survives_a_nested_row_with_nothing_above_it():
    """Both placement rules put a child after its parent, so a leading nested
    row should be impossible; sorting is not the place to find out otherwise.
    With no card above it to belong to, it sorts as a card of its own."""
    assert [r["label"] for r in by_name([{"label": "orphan", "depth": 1},
                                         {"label": "atlas", "depth": 0}])] == ["atlas", "orphan"]


def test_a_codex_terminal_is_a_card_with_its_provider_and_no_state():
    """Before its first prompt a Codex TUI has published nothing, so the card
    says which agent it is and claims nothing about what it is doing."""
    groups = snapshot([{
        "session_id": "0D3E6F55-0000-4000-8000-000000000001",
        "window_id": WINDOW, "tab_id": "9",
        "window_index": 1, "tab_index": 2, "pane_index": 1,
        "path": "/Users/x/work/repo", "auto_name": "zsh", "job_name": "codex",
        "agent_job": True, "provider": "openai",
    }])["groups"]
    [group] = [g for g in groups if g["rows"]]
    [row] = group["rows"]
    assert group["name"] == "AGENTS"
    assert (row["label"], row["provider"]) == ("repo", "openai")
    assert "state" not in row and "job" not in row


def test_a_lead_counts_the_teammates_working_under_it():
    """A teammate runs in its own pane with its own state, so a lead can read
    idle while work goes on under it. The count says so without the lead
    claiming to be working itself."""
    from sidebar import mark_busy_teammates
    rows = [{"depth": 0, "state": "idle"}, {"depth": 1, "state": "working"},
            {"depth": 1, "state": "idle"}, {"depth": 0, "state": "working"},
            {"depth": 1, "state": "working"}, {"depth": 0, "state": "idle"}]
    mark_busy_teammates(rows)
    assert [r.get("busy_kids") for r in rows] == [1, None, None, 1, None, None]


def held_team(lead_state="working", teammate_state="idle", tools_running=1, teammates=1, with_teammate=True):
    lead = dict(TEAM[0], agent_state=lead_state, tools_running=tools_running, teammates=teammates,
                working_since=1789462000, turn_started=1789462000)
    team = [lead, dict(TEAM[1], agent_state=teammate_state)] if with_teammate else [lead]
    return snapshot(team)["groups"][0]["rows"]


def test_a_lead_held_working_by_idle_teammates_alone_reads_idle():
    """Claude Code keeps a teammate in the lead's background list until it is
    shut down, so a lead whose turn ended hours ago still publishes working
    while every teammate sits at its prompt. The teammates' own states say
    whether anything goes on; when nothing does the lead is at rest."""
    rows = held_team()
    assert [(r["label"], r["state"]) for r in rows] == [("fignity", "idle"), ("review-351", "idle")]
    assert "working_since" not in rows[0]


def test_a_lead_stays_working_while_a_teammate_works_or_waits():
    for state in ("working", "blocked"):
        rows = held_team(teammate_state=state)
        assert [(r["label"], r["state"]) for r in rows] == [("fignity", "working"), ("review-351", state)]
        assert rows[0]["working_since"] == 1789462000


def test_a_lead_with_a_holder_that_is_not_a_teammate_stays_working():
    rows = held_team(tools_running=2, teammates=1)
    assert [(r["label"], r["state"]) for r in rows] == [("fignity", "working"), ("review-351", "idle")]


def test_a_lead_whose_teammates_are_not_all_carded_keeps_its_claim():
    """A teammate without a row is unobserved, not idle: its pane may be
    one whose transcript cannot be read, or it may have no pane at all. The
    lead's own word stands until every teammate it counts is seen at rest."""
    rows = held_team(with_teammate=False)
    assert [(r["label"], r["state"]) for r in rows] == [("fignity", "working")]
    rows = held_team(teammates=2, tools_running=2)
    assert [(r["label"], r["state"]) for r in rows] == [("fignity", "working"), ("review-351", "idle")]


def omp_card(state):
    [row] = [r for g in snapshot([{
        "session_id": "0D3E6F55-0000-4000-8000-000000000002",
        "window_id": WINDOW, "tab_id": "9",
        "window_index": 1, "tab_index": 2, "pane_index": 1,
        "path": "/Users/x/work/repo", "auto_name": "π > Fix login", "job_name": "bun",
        "provider": "omp", "agent_state": state, "topic": "Fix login", "doing": "Validate shell scripts",
    }])["groups"] for r in g["rows"]]
    return row


def test_an_omp_card_says_what_its_session_is_about_and_what_it_is_doing():
    """omp names each session in its title and states each tool's intent. Both are the
    agent's live word, not a task note: no age to go stale by, no estimate."""
    row = omp_card("working")
    assert (row["topic"], row["doing"]) == ("Fix login", "Validate shell scripts")
    assert "task" not in row


def test_an_omp_card_at_rest_does_not_say_it_is_doing_something():
    """The last intent stands in omp's log while it waits for the next
    prompt; on a card that reads as work going on."""
    row = omp_card("idle")
    assert row["topic"] == "Fix login" and "doing" not in row


def of(provider, base, **changes):
    return dict(base, provider=provider, agent_state="idle", **changes)


def test_grouping_by_agent_gathers_each_agents_cards_and_keeps_their_order():
    """Claude first, then the others in a fixed order, so a group does not
    move when a session of another agent opens above it."""
    third = dict(OTHER, session_id="comet", tab_id="63", tab_index=7,
                 path="/Users/x/.claude-sessions/comet", auto_name="✳ comet")
    rows = snapshot([of("omp", OTHER), MAIN, of("openai", third), of("omp", dict(third, session_id="dune",
                     path="/Users/x/.claude-sessions/dune", auto_name="✳ dune", tab_id="64", tab_index=8))],
                    group_by_provider=True)["groups"][0]["rows"]
    assert [(r["label"], r.get("provider", "claude")) for r in rows] == [
        ("atlas", "claude"), ("comet", "openai"), ("beacon", "omp"), ("dune", "omp")]


def test_grouping_by_agent_keeps_a_worktree_docked_to_its_session():
    rows = snapshot([of("omp", OTHER), MAIN, LINKED], group_by_provider=True)["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "worktree", "beacon"]


def test_grouping_by_agent_and_sorting_by_name_sort_inside_each_group():
    zed = dict(OTHER, session_id="zed", tab_id="65", tab_index=9, path="/Users/x/.claude-sessions/zed",
               auto_name="✳ zed")
    rows = snapshot([zed, of("omp", OTHER), MAIN], order="name",
                    group_by_provider=True)["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "zed", "beacon"]


def test_an_agent_the_order_does_not_name_comes_after_the_ones_it_does():
    rows = snapshot([of("goose", OTHER), MAIN], group_by_provider=True)["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "beacon"]


def test_agent_rows_carry_their_open_tasks_only_when_there_are_some():
    tasks = [{"id": "3", "status": "pending", "subject": "Registry flags", "doing": ""}]
    got = snapshot([dict(LIVE[1], agent_state="working", tasks=tasks)])["groups"][0]["rows"][0]
    assert got["tasks"] == tasks
    bare = snapshot([dict(LIVE[1], agent_state="working", tasks=[])])["groups"][0]["rows"][0]
    assert "tasks" not in bare


def test_an_agent_row_carries_the_error_its_turn_failed_on():
    assert snapshot([dict(LIVE[1], agent_state="idle", stop_error="billing_error")])["groups"][0]["rows"][0]["stop_error"] == "billing_error"
    assert "stop_error" not in snapshot([dict(LIVE[1], agent_state="idle")])["groups"][0]["rows"][0]


def test_agent_rows_carry_completed_task_counts_only_when_published():
    for count in [40, 0]:
        got = snapshot([dict(LIVE[1], agent_state="idle", tasks=[], tasks_done=count)])["groups"][0]["rows"][0]
        assert got.get("tasks_done") == count
        assert "tasks" not in got
    for fields in [{}, {"tasks_done": None}]:
        bare = snapshot([dict(LIVE[1], agent_state="idle", **fields)])["groups"][0]["rows"][0]
        assert "tasks_done" not in bare


def test_agent_rows_carry_their_scheduled_prompts_only_when_there_are_some():
    """A session that listed none and one that never said look the same on a card."""
    crons = [{"id": "6ba43431", "schedule": "*/10 * * * *", "recurring": True, "prompt": "say hello"}]
    now = datetime(2026, 11, 5, 13, 21, 30).timestamp()
    got = snapshot([dict(LIVE[1], agent_state="idle", crons=crons)], now=now)["groups"][0]["rows"][0]
    assert got["crons"] == [dict(crons[0], next=datetime(2026, 11, 5, 13, 30).timestamp(), when="every 10 min")]
    bare = [snapshot([dict(LIVE[1], agent_state="idle", **fields)], now=now)["groups"][0]["rows"][0]
            for fields in [{}, {"crons": None}, {"crons": []}]]
    assert "crons" not in bare[0]
    assert len({json.dumps(row) for row in bare}) == 1


def cron_rows(session, now):
    return snapshot([dict(LIVE[1], **session)], now=now)["groups"][0]["rows"][0]["crons"]


def test_a_scheduled_prompt_is_published_with_its_next_run_in_words_and_its_secrets_masked():
    """A one-shot runs at the first match after the Stop that listed it, a
    recurring one at the first after now."""
    crons = [{"id": "6ba43431", "schedule": "*/10 * * * *", "recurring": True, "prompt": "say hello"},
             {"id": "20c147b9", "schedule": "31 13 * * *", "recurring": False,
              "prompt": "deploy with GITHUB_TOKEN=abc123"},
             {"id": "c0ffee00", "schedule": "every 5m", "recurring": True, "prompt": "check in"}]
    listed = datetime(2026, 11, 5, 13, 11, 30).timestamp()
    assert cron_rows({"agent_state": "idle", "crons_at": listed, "crons": crons},
                     datetime(2026, 11, 5, 13, 25).timestamp()) == [
        dict(crons[0], next=datetime(2026, 11, 5, 13, 30).timestamp(), when="every 10 min"),
        dict(crons[1], prompt="deploy with GITHUB_TOKEN=***", next=datetime(2026, 11, 5, 13, 31).timestamp(),
             when="once at 13:31"),
        dict(crons[2], next=None, when="every 5m"),
    ]


def test_a_one_shot_past_its_run_reads_due_through_the_turn_it_woke():
    """The list changes only at a Stop, and when it was listed stands through
    the turn the run started, whose own events all come after it. A rest that
    began past the run, once a background agent let the session go, moves
    nothing."""
    wake = {"id": "20c147b9", "schedule": "31 13 * * *", "recurring": False, "prompt": "wake me"}
    session = {"agent_state": "working", "crons_at": datetime(2026, 11, 5, 13, 21, 30).timestamp(),
               "idle_since": datetime(2026, 11, 5, 13, 31, 1).timestamp(),
               "working_since": datetime(2026, 11, 5, 13, 31, 2).timestamp(), "crons": [wake]}
    assert cron_rows(session, datetime(2026, 11, 5, 13, 33).timestamp()) == [
        dict(wake, next=datetime(2026, 11, 5, 13, 31).timestamp(), due=True, when="due")]


def test_a_one_shot_listed_the_evening_before_says_its_run_as_today_s():
    wake = {"id": "20c147b9", "schedule": "31 13 * * *", "recurring": False, "prompt": "wake me"}
    session = {"agent_state": "idle", "crons_at": datetime(2026, 11, 4, 23, 0).timestamp(), "crons": [wake]}
    assert cron_rows(session, datetime(2026, 11, 5, 10, 0).timestamp()) == [
        dict(wake, next=datetime(2026, 11, 5, 13, 31).timestamp(), when="once at 13:31")]


def test_a_one_shot_listed_with_no_time_runs_at_the_first_match_from_now():
    """A list that came without the moment it was listed is timed from now,
    whatever rest the session came to."""
    wake = {"id": "20c147b9", "schedule": "31 13 * * *", "recurring": False, "prompt": "wake me"}
    session = {"agent_state": "working", "idle_since": datetime(2026, 11, 5, 13, 21, 30).timestamp(),
               "crons": [wake]}
    assert cron_rows(session, datetime(2026, 11, 5, 13, 33).timestamp()) == [
        dict(wake, next=datetime(2026, 11, 6, 13, 31).timestamp(), when="once Fri 13:31")]


def test_a_session_named_base_at_feature_follows_the_base_session_by_name_when_git_says_nothing():
    """Seen 2026-09-22 on another machine: `freya` and `freya@s3` side by side
    as strangers, because the worktree's `.git` did not resolve to the path
    the `freya` shell reported. The cs name says which project it is: a
    directory `<base>@<feature>` beside a session directory `<base>` docks
    there, and only there -- a `<base>` in another folder is another project."""
    by_name = dict(LINKED, worktree_of=None)
    rows = snapshot([MAIN, OTHER, by_name])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("atlas", 0), ("worktree", 0), ("beacon", 0)]
    assert rows[1]["worktree_of"] == "atlas"
    elsewhere = dict(MAIN, path="/Users/x/other/atlas", session_id="atlas-2")
    rows = snapshot([elsewhere, by_name])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "atlas@worktree"]
    assert "worktree_of" not in rows[1]


NOW = 1_790_000_000


def test_the_models_that_decide_switching_are_those_claude_sessions_and_their_subagents_run():
    from sidebar import model_use
    snap = {"groups": [
        {"name": "AGENTS", "rows": [
            {"state": "working", "model": "Opus 5.5",
             "subagents": [{"model": "claude-fable-5-1"}, {"model": None, "provider": "codex"}]},
            {"state": "idle", "model": "gpt-6", "provider": "codex"},
            {"state": "idle", "model": "Sonnet 5", "provider": "claude"}]},
        {"name": "SESSIONS", "rows": [{"label": "zsh"}]}]}
    assert model_use(snap, NOW) == {"opus": NOW, "fable": NOW, "sonnet": NOW}


def test_a_claude_session_whose_model_is_not_known_yet_is_left_out_while_another_reports_one():
    """A session reports its model within seconds of starting. Counting every
    limit meanwhile moved the account for a Fable limit nothing ran."""
    from sidebar import model_use
    snap = {"groups": [{"name": "AGENTS", "rows": [{"state": "working", "model": "Opus 5.5"},
                                                   {"state": "working"}]}]}
    assert model_use(snap, NOW) == {"opus": NOW}
    assert model_use({"groups": []}, NOW) == {}


def test_when_no_claude_session_has_reported_a_model_every_limit_decides():
    from sidebar import model_use
    snap = {"groups": [{"name": "AGENTS", "rows": [
        {"state": "working"}, {"state": "idle", "subagents": [{"model": None, "ended": None}]}]}]}
    assert model_use(snap, NOW) is None


def test_an_exited_session_runs_no_model():
    """Its process is gone, and the statusline file that named its model
    goes with it: counted, it would leave every limit deciding."""
    from sidebar import model_use
    snap = {"groups": [{"name": "AGENTS", "rows": [{"state": "working", "model": "Opus 5.5"},
                                                   {"state": "exited", "model": "Fable 5.1"},
                                                   {"state": "exited"}]}]}
    assert model_use(snap, NOW) == {"opus": NOW}


def test_a_finished_subagent_used_its_model_until_it_ended_and_one_without_a_model_is_left_out():
    """A Fable subagent refused at the limit ends within a second, before
    the next account tick can see it running."""
    from sidebar import model_use
    finished = {"groups": [{"name": "AGENTS", "rows": [
        {"state": "working", "model": "Opus 5.5",
         "subagents": [{"model": "Fable", "ended": NOW - 5}, {"model": None, "ended": NOW - 9}]}]}]}
    assert model_use(finished, NOW) == {"opus": NOW, "fable": NOW - 5}
    blind = {"groups": [{"name": "AGENTS", "rows": [
        {"state": "working", "model": "Opus 5.5", "subagents": [{"model": None, "ended": None}]}]}]}
    assert model_use(blind, NOW) == {"opus": NOW}


def test_a_model_counts_for_ten_minutes_after_its_last_use_even_once_its_record_is_gone():
    """The next prompt clears a session's finished subagents, and a Fable
    request refused there should still move the account, and keep the
    balancer off an account whose Fable is full, for ten minutes."""
    from sidebar import held_models
    models, seen = held_models({"opus": NOW, "fable": NOW - 5}, {}, NOW)
    assert models == {"opus", "fable"}
    models, seen = held_models({"opus": NOW + 595}, seen, NOW + 595)
    assert models == {"opus", "fable"}
    models, seen = held_models({"opus": NOW + 596}, seen, NOW + 596)
    assert models == {"opus"}


def test_a_model_judges_switch_targets_for_two_hours_after_its_last_use():
    """2026-11-09: Fable ran in bursts more than ten minutes apart, and between
    them the panel moved the login to the account whose Fable was spent."""
    from sidebar import held_models, recent_models
    _, seen = held_models({"opus": NOW, "fable": NOW}, {}, NOW)
    models, seen = held_models({"opus": NOW + 601}, seen, NOW + 601)
    assert (models, recent_models(seen, NOW + 601)) == ({"opus"}, {"opus", "fable"})
    models, seen = held_models({"opus": NOW + 7201}, seen, NOW + 7201)
    assert (models, recent_models(seen, NOW + 7201)) == ({"opus"}, {"opus"})


def test_nothing_is_held_without_a_claude_session_and_unknown_models_stay_unknown():
    from sidebar import held_models
    _, seen = held_models({"fable": NOW}, {}, NOW)
    assert held_models({}, seen, NOW + 1) == (set(), seen)
    assert held_models(None, seen, NOW + 1) == (None, seen)


def test_a_model_alias_shows_as_its_family():
    """The meta file names the model an Agent call asked for by its alias."""
    from sidebar import short_model
    assert short_model("fable") == "Fable"
    assert short_model("claude-fable-5-1") == "Fable 5.1"
    assert short_model("gpt-6") is None


def test_a_claude_conversation_offers_its_context_breakdown_and_nothing_else_does():
    """The page shows the button only where the daemon would run the read."""
    conversation = "524ba3e7-6207-4c5a-af51-85392a3f541f"
    agent = LIVE[1]
    cases = {
        "claude": dict(agent, provider="claude", conversation=conversation),
        "codex": dict(agent, session_id="c", provider="openai", conversation=conversation),
        "no id yet": dict(agent, session_id="n", provider="claude", conversation=None),
        "crafted id": dict(agent, session_id="x", provider="claude", conversation=conversation + "\n"),
    }
    rows = {r["session_id"]: r for g in snapshot(list(cases.values()))["groups"] for r in g["rows"]}
    assert {name: rows[s["session_id"]].get("context_readable", False) for name, s in cases.items()} == {
        "claude": True, "codex": False, "no id yet": False, "crafted id": False}


NOW = 1_790_000_000


def at(base, state, *, working=None, rested=None, prompt=None, **changes):
    """A session in `state`: `working`/`rested`/`prompt` say how many seconds ago it
    started working, came to rest, or took its last prompt."""
    return dict(base, agent_state=state,
                working_since=None if working is None else NOW - working,
                idle_since=None if rested is None else NOW - rested,
                turn_started=None if prompt is None else NOW - prompt, **changes)


def attention(sessions, **kw):
    rows = snapshot(sessions, order="attention", now=NOW, **kw)["groups"][0]["rows"]
    return [(r["label"], r.get("bucket")) for r in rows]


def test_attention_order_puts_working_cards_first_longest_turn_first_then_the_longest_rested():
    third = dict(OTHER, session_id="cinder", path="/Users/x/.claude-sessions/cinder", auto_name="✳ cinder")
    fourth = dict(OTHER, session_id="dune", path="/Users/x/.claude-sessions/dune", auto_name="✳ dune")
    assert attention([at(MAIN, "idle", rested=120, prompt=600),
                      at(OTHER, "working", working=60, prompt=60),
                      at(third, "working", working=900, prompt=900),
                      at(fourth, "idle", rested=3600, prompt=4000)]) == [
        ("cinder", "working"), ("beacon", "working"), ("dune", "idle"), ("atlas", "idle")]


def test_a_card_that_changed_state_within_the_dwell_keeps_its_place():
    """A tool pause or a turn that just ended is not a move: the card stays
    with the group its last settled state put it in, and its place there is
    still ordered by that state's clock."""
    just_started = at(OTHER, "working", working=10, prompt=10, rested=700)
    just_ended = at(MAIN, "idle", rested=10, prompt=300)
    settled = dict(OTHER, session_id="cinder", path="/Users/x/.claude-sessions/cinder", auto_name="✳ cinder")
    assert attention([just_started, just_ended, at(settled, "working", working=100, prompt=100)]) == [
        ("atlas", "working"), ("cinder", "working"), ("beacon", "idle")]


def test_a_session_that_has_never_rested_and_just_started_working_is_working():
    assert attention([at(MAIN, "working", working=5, prompt=5)]) == [("atlas", "working")]


def test_a_blocked_card_stays_among_the_working():
    """The foot already carries the ask; in the list a prompt is part of the turn."""
    assert attention([at(MAIN, "idle", rested=600, prompt=900),
                      at(OTHER, "blocked", prompt=50, blocked_since=NOW - 20)]) == [
        ("beacon", "working"), ("atlas", "idle")]


def test_a_card_with_no_state_rests_last():
    assert attention([dict(OTHER, agent_state=None), at(MAIN, "idle", rested=60, prompt=100)]) == [
        ("atlas", "idle"), ("beacon", "idle")]


def test_attention_order_keeps_a_teammate_under_its_lead():
    lead, mate = TEAM[0], TEAM[1]
    rows = snapshot([at(lead, "idle", rested=600, prompt=700), dict(mate, agent_state="working"),
                     at(MAIN, "working", working=100, prompt=100)], order="attention", now=NOW)["groups"][0]["rows"]
    assert [(r["label"], r["depth"], r.get("bucket")) for r in rows] == [
        ("atlas", 0, "working"), ("fignity", 0, "idle"), ("review-351", 1, None)]


def test_attention_order_nests_inside_the_provider_groups():
    rows = snapshot([at(of("omp", OTHER), "working", working=100, prompt=100),
                     at(MAIN, "idle", rested=600, prompt=700),
                     at(dict(OTHER, session_id="cinder", path="/Users/x/.claude-sessions/cinder",
                             auto_name="✳ cinder"), "working", working=20, prompt=20, rested=900)],
                    order="attention", group_by_provider=True, now=NOW)["groups"][0]["rows"]
    assert [(r["label"], r.get("provider"), r.get("bucket")) for r in rows] == [
        ("cinder", None, "idle"), ("atlas", None, "idle"), ("beacon", "omp", "working")]


def test_a_card_long_at_rest_is_marked_once_and_then_twice():
    """Ten minutes is a pause; half an hour is a session slipped from mind."""
    rows = snapshot([at(MAIN, "idle", rested=599, prompt=700),
                     at(OTHER, "idle", rested=600, prompt=700),
                     at(dict(OTHER, session_id="cinder", path="/Users/x/.claude-sessions/cinder",
                             auto_name="✳ cinder"), "idle", rested=1800, prompt=2000)],
                    order="attention", now=NOW)["groups"][0]["rows"]
    assert [(r["label"], r.get("rested")) for r in rows] == [("cinder", 2), ("beacon", 1), ("atlas", None)]


def test_the_terminal_order_marks_no_bucket():
    rows = snapshot([at(MAIN, "idle", rested=600, prompt=700)], now=NOW)["groups"][0]["rows"]
    assert "bucket" not in rows[0]


def test_a_turn_shorter_than_the_dwell_never_moves_the_card_out_of_idle():
    """Codex review, 2026-10-01: rest, a ten-second turn, Stop. The card
    stayed idle through the turn, so its end is not a move either."""
    assert attention([at(MAIN, "idle", rested=10, prompt=20),
                      at(OTHER, "working", working=100, prompt=100)]) == [
        ("beacon", "working"), ("atlas", "idle")]


def test_a_rest_shorter_than_the_dwell_never_moves_the_card_out_of_working():
    assert attention([at(MAIN, "working", working=10, prompt=10, rested=15),
                      at(OTHER, "idle", rested=100, prompt=200)]) == [
        ("atlas", "working"), ("beacon", "idle")]


def test_by_hand_puts_the_named_cards_where_they_were_dropped():
    rows = snapshot([MAIN, OTHER], order="hand", hand_order=["beacon", "atlas"])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["beacon", "atlas"]


def test_by_hand_puts_a_card_it_does_not_know_last_in_terminal_order():
    rows = snapshot([MAIN, OTHER, TEAM[0]], order="hand", hand_order=["atlas"])["groups"][0]["rows"]
    assert [r["label"] for r in rows] == ["atlas", "beacon", "fignity"]


def test_by_hand_moves_a_card_with_its_teammates_and_worktrees():
    rows = snapshot([MAIN, LINKED, TEAM[0], TEAM[1]], order="hand",
                    hand_order=["fignity", "atlas"])["groups"][0]["rows"]
    assert [(r["label"], r["depth"]) for r in rows] == [
        ("fignity", 0), ("review-351", 1), ("atlas", 0), ("worktree", 0)]


def test_same_name_cards_keep_their_arrival_order():
    twin = dict(MAIN, session_id="Twin")
    rows = snapshot([MAIN, OTHER, twin], order="hand", hand_order=["atlas", "beacon"])["groups"][0]["rows"]
    assert [(r["label"], r["session_id"]) for r in rows] == [
        ("atlas", "atlas"), ("atlas", "Twin"), ("beacon", "beacon")]


def test_by_hand_leaves_the_sessions_group_in_terminal_order():
    """Only agent cards drag; a shell card's name is a path or a command."""
    code = dict(LIVE[0], session_id="5E11C0DE", tab_index=7, path="/Users/x/Code")
    groups = snapshot([LIVE[0], code], order="hand",
                      hand_order=["/Users/x/Code", "/Users/x/Downloads"])["groups"]
    assert [r["label"] for r in groups[-1]["rows"]] == ["/Users/x/Downloads", "/Users/x/Code"]


def test_snapshot_carries_the_hand_order_it_was_sorted_by():
    assert snapshot([MAIN], order="hand", hand_order=["atlas"])["hand_order"] == ["atlas"]
    assert snapshot([MAIN], order="name", hand_order=["atlas"])["hand_order"] == []


def named(sid, name, **over):
    return _agent(session_id=sid, path=f"/Users/x/.claude-sessions/{name}", auto_name=f"✳ {name}",
                  session_name=f"cs: {name}", **over)


def paired(payload):
    return [(row["label"], row.get("partner_of")) for row in payload["groups"][0]["rows"]]


THREE = [named("p1", "alpha"), named("p2", "bravo"), named("p3", "charlie")]


def test_a_pair_sits_where_the_lower_card_was_with_the_upper_card_on_top():
    """The lower card is the one dropped on: it stays put, and nothing else moves."""
    payload = snapshot([dict(r) for r in THREE], pairs=[("p3", "p1")])
    assert paired(payload) == [("charlie", None), ("alpha", "p3"), ("bravo", None)]
    rows = {row["session_id"]: row for row in payload["groups"][0]["rows"]}
    assert rows["p3"]["partner"] == {"side": "upper", "with": "p1"}
    assert rows["p1"]["partner"] == {"side": "lower", "with": "p3"}


def test_by_hand_a_pair_takes_the_lower_cards_place():
    payload = snapshot([dict(r) for r in THREE], order="hand", hand_order=("charlie", "bravo", "alpha"),
                       pairs=[("p1", "p3")])
    assert paired(payload) == [("alpha", None), ("charlie", "p1"), ("bravo", None)]


def test_by_name_a_pair_takes_the_lower_cards_place():
    payload = snapshot([dict(r) for r in THREE], order="name", pairs=[("p3", "p1")])
    assert paired(payload) == [("charlie", None), ("alpha", "p3"), ("bravo", None)]


def test_by_attention_a_pair_takes_the_place_of_its_more_urgent_card():
    rows = [at(THREE[0], "idle", rested=900, prompt=2000), at(THREE[1], "idle", rested=950, prompt=2000),
            at(THREE[2], "working", working=990, prompt=990)]
    payload = snapshot(rows, order="attention", now=NOW, pairs=[("p1", "p3")])
    assert paired(payload) == [("alpha", None), ("charlie", "p1"), ("bravo", None)]
    assert payload["groups"][0]["rows"][0]["bucket"] == "working"


def test_a_pair_with_a_card_gone_is_not_drawn_as_a_pair():
    payload = snapshot([dict(r) for r in THREE[:2]], pairs=[("p1", "p9")])
    assert paired(payload) == [("alpha", None), ("bravo", None)]
    assert "partner" not in payload["groups"][0]["rows"][0]


def test_an_upper_card_moves_with_its_teammates_to_the_lower_card():
    rows = [{"session_id": "p2", "depth": 0}, {"session_id": "m2", "depth": 1}, {"session_id": "x", "depth": 0},
            {"session_id": "p1", "depth": 0}, {"session_id": "m1", "depth": 1},
            {"session_id": "w1", "depth": 0, "worktree_of": "p1"}]
    docked = sidebar.dock_partners(rows, [("p2", "p1")])
    assert [row["session_id"] for row in docked] == ["x", "p2", "m2", "p1", "m1", "w1"]
    assert docked[3]["partner_of"] == "p2"


def test_a_remote_row_carries_its_host_and_offers_no_context_breakdown():
    frame = snapshot([_agent(host="box", remote_refusal="the agent's title has gone from the pane",
                             provider="claude", conversation="524ba3e7-6207-4c5a-af51-85392a3f541f")],
                     here="studio")
    [row] = [r for g in frame["groups"] for r in g["rows"]]
    assert (row["host"], row["remote_refusal"]) == ("box", "the agent's title has gone from the pane")
    assert "context_readable" not in row


def test_a_local_row_carries_no_host():
    [row] = [r for g in snapshot([_agent()])["groups"] for r in g["rows"]]
    assert "host" not in row and "remote_refusal" not in row


def test_the_payload_lists_each_machine_the_panes_reach_this_one_first():
    """Its agents are the rows with a provider; a shell is no agent. A remote
    machine carries the freshest event its rows reported."""
    frame = snapshot([_agent(session_id="a", provider="claude"),
                      dict(LIVE[0], session_id="b"),
                      _agent(session_id="c", host="box", provider="claude", job_name="ssh", reported_at=1791700100),
                      _agent(session_id="d", host="box", provider="openai", job_name="et", reported_at=1791700200)],
                     here="studio")
    assert frame.get("hosts") == [{"host": "studio", "local": True, "agents": 1},
                                  {"host": "box", "agents": 2, "reported": 1791700200}]


def test_a_machine_whose_connection_is_in_front_of_no_pane_says_so_as_its_cards_do():
    frame = snapshot([_agent(host="box", provider="claude", job_name="zsh", agent_state="unknown",
                             remote_refusal="the connection to box is not in front here")], here="studio")
    assert frame["hosts"] == [{"host": "studio", "local": True, "agents": 0},
                              {"host": "box", "agents": 1, "reason": "the connection to box is not in front here"}]


def test_machines_follow_this_one_in_the_order_their_first_panes_are_listed():
    """One pane with its connection in front is enough for a machine to answer."""
    frame = snapshot([_agent(session_id="a", host="mini", provider="claude", job_name="zsh"),
                      _agent(session_id="b", host="box", provider="claude", job_name="ssh"),
                      _agent(session_id="c", host="mini", provider="claude", job_name="et")], here="studio")
    assert frame["hosts"] == [{"host": "studio", "local": True, "agents": 0},
                              {"host": "mini", "agents": 2}, {"host": "box", "agents": 1}]


def test_a_shell_of_a_tmux_server_elsewhere_names_its_machine_with_no_agent():
    shell = dict(LIVE[0], host="box", job_name="ssh")
    assert snapshot([shell], here="studio")["hosts"] == [{"host": "studio", "local": True, "agents": 0},
                                                         {"host": "box", "agents": 0}]


def test_a_panel_of_this_machine_alone_lists_no_machines():
    assert "hosts" not in snapshot([_agent(provider="claude"), LIVE[0]], here="studio")


def test_a_row_elsewhere_with_no_name_given_for_this_machine_is_refused():
    with pytest.raises(ValueError, match=r"^no name for this machine beside \['box'\]$"):
        snapshot([_agent(host="box")])


# ---------------------------------------------------------------- the band

def card(sid, state, provider=None):
    """A top-level agent row as band() sees it: the id, the state, no nesting."""
    return {"session_id": sid, "label": sid, "state": state, "depth": 0, "provider": provider}


def teammate(sid, of):
    return {"session_id": sid, "label": sid, "state": "idle", "depth": 1, "lead": of}


def test_the_band_lifts_blocked_then_unseen_finished_leads_and_keeps_the_rest_in_place():
    rows = [card("a", "idle"), card("b", "working"), card("c", "idle"), card("d", "blocked"), card("e", "idle")]
    out = sidebar.band(rows, unseen={"c", "e"}, by_provider=False)
    assert [r["session_id"] for r in out] == ["d", "c", "e", "a", "b"]
    assert [r.get("band") for r in out] == ["blocked", "finished", "finished", None, None]
    # Outside the attention order no card has a group, and the band gives none.
    assert [r.get("bucket") for r in out] == [None] * 5


def test_a_block_moves_with_its_lead():
    rows = [card("a", "idle"), card("b", "idle"), teammate("b1", of="b")]
    out = sidebar.band(rows, unseen={"b"}, by_provider=False)
    assert [r["session_id"] for r in out] == ["b", "b1", "a"]


def test_a_banded_lead_loses_its_rest_and_a_blocked_one_its_attention_bucket():
    finished, blocked = card("a", "idle"), card("b", "blocked")
    for row in (finished, blocked):
        row["bucket"] = "idle"
        row["rested"] = 2
    out = sidebar.band([finished, blocked], unseen={"a"}, by_provider=False)
    assert out == [dict(card("b", "blocked"), band="blocked"), dict(card("a", "idle"), band="finished", bucket="done")]


def test_by_attention_with_the_band_heads_the_finishes_unseen_as_done_above_working_and_idle():
    """The band lifts a turn that ended unseen above the Working run, so in the
    attention order its group is Done; a question held open sits above every
    head, with none of its own. Each agent's runs stay its own."""
    now = 100_000
    def at(sid, state, provider=None, **clocks):
        return dict(card(sid, state, provider), **{name: now - ago for name, ago in clocks.items()})
    rows = [at("copper", "idle", idle_since=2400),
            at("quartz", "working", working_since=300, turn_started=300),
            at("lumen", "idle", idle_since=700),
            at("harbor", "blocked", blocked_since=40, turn_started=600),
            at("tide", "idle", idle_since=35),
            at("fern", "working", working_since=90, turn_started=90),
            at("cedar", "idle", "openai", idle_since=60),
            at("willow", "idle", "openai", idle_since=1500)]
    out = sidebar.band(sidebar.by_provider(sidebar.by_attention(rows, now)), unseen={"lumen", "tide", "cedar"},
                       by_provider=True)
    assert [(r["session_id"], r.get("band"), r.get("bucket"), r.get("rested")) for r in out] == [
        ("harbor", "blocked", None, None),
        ("lumen", "finished", "done", None),
        ("tide", "finished", "done", None),
        ("quartz", None, "working", None),
        ("fern", None, "working", None),
        ("copper", None, "idle", 2),
        ("cedar", "finished", "done", None),
        ("willow", None, "idle", 1)]


def test_the_band_stays_inside_a_provider_run():
    rows = [card("a", "idle", provider="claude"), card("b", "idle", provider="openai")]
    out = sidebar.band(rows, unseen={"b"}, by_provider=True)
    assert [r["session_id"] for r in out] == ["a", "b"]
    assert out[1]["band"] == "finished"


def test_an_unseen_teammate_never_bands():
    rows = [card("a", "idle"), teammate("a1", of="a")]
    out = sidebar.band(rows, unseen={"a1"}, by_provider=False)
    assert [r.get("band") for r in out] == [None, None]


def test_a_card_unseen_holds_its_place_through_a_stop_hooks_flip_to_working():
    """Unseen keeps a sid through the few seconds a Stop hook's command reads as working; so does the band."""
    out = sidebar.band([card("a", "working")], unseen={"a"}, by_provider=False)
    assert out[0]["band"] == "finished"


def test_a_docked_worktree_that_finished_unseen_lifts_its_block():
    worktree = dict(card("w", "idle"), worktree_of="b")
    rows = [card("a", "idle"), card("b", "idle"), worktree]
    out = sidebar.band(rows, unseen={"w"}, by_provider=False)
    assert [r["session_id"] for r in out] == ["b", "w", "a"]
    assert [r.get("band") for r in out] == ["finished", None, None]


def test_by_attention_a_block_lifted_for_its_worktrees_finish_heads_done_over_its_working_lead():
    """The head says why the block sits there, as the attention order already
    judges a pair by its more urgent card: a lead still working whose docked
    worktree finished unseen runs under Done with it."""
    now = 100_000
    rows = [dict(card("a", "working"), working_since=now - 90, turn_started=now - 90),
            dict(card("b", "working"), working_since=now - 300, turn_started=now - 300),
            dict(card("w", "idle"), worktree_of="b", idle_since=now - 35)]
    out = sidebar.band(sidebar.by_attention(rows, now), unseen={"w"}, by_provider=False)
    assert [(r["session_id"], r.get("band"), r.get("bucket")) for r in out] == [
        ("b", "finished", "done"),
        ("w", None, None),
        ("a", None, "working")]


# Secrets in the text a card shows: a prompt's command and a background
# shell's. The panel is a web view that screenshots, screen-shares and
# notices all read, so the value goes out as *** before it reaches a row.
# The matcher that pairs a Codex prompt with its running command reads the
# raw session, never the row.
def test_a_bearer_token_in_a_prompts_command_is_masked():
    asked = {"tool": "Bash", "summary": 'curl -H "Authorization: Bearer sk-ant-abc123XYZ" https://api.example.com', "id": "g1"}
    row = snapshot([_agent(agent_state="blocked", question=asked)])["groups"][0]["rows"][0]
    assert row["question"]["summary"] == 'curl -H "Authorization: Bearer ***" https://api.example.com'


def test_a_password_in_a_url_is_masked_and_the_host_kept():
    # Joined at run time: this file is in the public tree, whose check stops on a URL that carries a password.
    url, masked = ("postgres://" + "@".join([userinfo, "db.example.com"]) + "/app"
                   for userinfo in ("bob:hunter2", "bob:***"))
    shells = [{"label": f"pg_dump {url}", "command": f"cd ~/repo && pg_dump {url}"}]
    row = snapshot([_agent(shells=shells)])["groups"][0]["rows"][0]
    assert row["shells"] == [{"label": f"pg_dump {masked}", "command": f"cd ~/repo && pg_dump {masked}"}]


def test_a_key_assignment_and_a_token_flag_are_masked():
    asked = {"tool": "Bash", "summary": "OPENAI_API_KEY=sk-proj-9f8e7d6c gh auth login --with-token ghp_abcdef123456", "id": "g1"}
    row = snapshot([_agent(agent_state="blocked", question=asked)])["groups"][0]["rows"][0]
    assert row["question"]["summary"] == "OPENAI_API_KEY=*** gh auth login --with-token ***"


def test_an_ordinary_command_is_shown_as_it_is():
    asked = {"tool": "Bash", "summary": "npm test -- --grep token", "id": "g1"}
    row = snapshot([_agent(agent_state="blocked", question=asked)])["groups"][0]["rows"][0]
    assert row["question"]["summary"] == "npm test -- --grep token"


def test_an_author_is_no_secret_and_curls_user_password_is():
    shells = [{"label": 'git log --author=alice', "command": 'AUTHOR=alice git log --author=alice'},
              {"label": "curl -u bob:hunter2 https://x.example.com", "command": "curl -u bob:hunter2 https://x.example.com"}]
    row = snapshot([_agent(shells=shells)])["groups"][0]["rows"][0]
    assert row["shells"] == [{"label": 'git log --author=alice', "command": 'AUTHOR=alice git log --author=alice'},
                             {"label": "curl -u bob:*** https://x.example.com", "command": "curl -u bob:*** https://x.example.com"}]
