"""Tests for reading Claude Code's statusline payload.

Field paths are taken from cs-statusline:318-334, which parses the real
payload, rather than from a shape I imagined.
"""
import importlib.util
import json
import sys
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "sidebar", Path(__file__).resolve().parent.parent / "sidebar.py")
sidebar = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sidebar)


def test_the_payload_carries_the_only_true_context_figure():
    """Claude Code publishes the context-window size nowhere else. The [1m]
    suffix is stripped from the model id before the request goes out, so a
    percentage cannot be derived from the transcript at all.
    """
    payload = json.dumps({
        "context_window": {"used_percentage": 26},
        "model": {"display_name": "Opus 5 (1M context)", "id": "claude-opus-5[1m]"},
        "effort": {"level": "high"},
    })
    got = sidebar.parse_status(payload)
    assert (got["context"], got["model"], got["effort"]) == (26, "Opus 5", "high")


def test_a_payload_missing_the_fields_reports_nothing():
    """Rendering nothing is the contract. A row shows no percentage rather
    than a stale or invented one.
    """
    assert sidebar.parse_status(json.dumps({"session_id": "x"})) == {
        "context": None, "model": None, "effort": None, "details": {},
        "transcript": None, "session": "x", "directory": None, "vim": None}


def test_unreadable_input_is_not_a_crash():
    """The bridge writes atomically, but a truncated or absent file must
    degrade to nothing, never to a guess or a traceback.
    """
    for raw in ("", None, "not json", "[1,2]", '{"context_window": "wrong"}'):
        assert sidebar.parse_status(raw) == {
            "context": None, "model": None, "effort": None, "details": {},
        "transcript": None, "session": None, "directory": None, "vim": None}


def test_no_pid_means_no_reading():
    """A session whose claude pid could not be resolved has no file to read.
    Unknown, not zero.
    """
    assert sidebar.read_status(None, None)["context"] is None
    assert sidebar.read_status(0, None)["context"] is None


def test_a_pid_with_no_file_reports_nothing():
    assert sidebar.read_status(999999, 1_790_000_000)["context"] is None


def run_bridge(tmp_path, payload, original=None):
    """Run the real bridge against a throwaway HOME."""
    import os
    import subprocess
    env = dict(os.environ, HOME=str(tmp_path))
    if original is not None:
        d = tmp_path / ".claude" / "agents-sidebar-status"
        d.mkdir(parents=True)
        (d / "original-statusline").write_text(original)
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    done = subprocess.run([str(script)], input=payload, env=env,
                          capture_output=True, text=True, timeout=10)
    return done


def test_the_bridge_renders_the_displaced_statusline(tmp_path):
    """First responsibility. A sidebar that eats the user's statusline is a
    worse tool than one that shows no context figure.
    """
    done = run_bridge(tmp_path, '{"context_window":{"used_percentage":26}}',
                      original="cat > /dev/null; printf 'the original ran'")
    assert done.stdout == "the original ran"


def test_the_bridge_publishes_the_payload_for_its_parent(tmp_path):
    """Keyed by $PPID, which is the claude process -- the same pid the hook
    already reports, so no separate correlation step exists to get wrong.
    """
    import os
    run_bridge(tmp_path, json.dumps({
        "context_window": {"used_percentage": 26},
        "model": {"display_name": "Opus 5 (1M context)"},
        "effort": {"level": "high"}}), original="cat > /dev/null")
    written = list((tmp_path / ".claude" / "agents-sidebar-status").glob("*.json"))
    assert len(written) == 1
    assert written[0].stem.isdigit()
    got = sidebar.parse_status(written[0].read_text())
    assert (got["context"], got["model"], got["effort"]) == (26, "Opus 5", "high")


def test_the_bridge_names_its_parent_for_the_statusline_it_runs(tmp_path):
    """cs-statusline keys two per-conversation caches on its parent pid,
    because Claude Code is the same parent for every render. Under the
    bridge the render's parent is a new bridge process each tick, so the
    caches would miss every render; the bridge names the pid it is itself
    the child of in CS_STATUSLINE_PARENT, set per run, never in a profile.
    """
    import os
    done = run_bridge(tmp_path, '{"context_window":{"used_percentage":26}}',
                      original="cat > /dev/null; printf '%s' \"$CS_STATUSLINE_PARENT\"")
    assert done.stdout == str(os.getpid())


def test_the_bridge_survives_a_payload_it_cannot_parse(tmp_path):
    """Claude Code changing the payload shape must not cost the user their
    statusline. Nothing is published; the original still renders.
    """
    done = run_bridge(tmp_path, "not json at all",
                      original="cat > /dev/null; printf 'still here'")
    assert done.stdout == "still here"
    leftover = [p.name for p in (tmp_path / ".claude" / "agents-sidebar-status").iterdir()
                if not p.name.endswith(".line")]
    assert leftover == ["original-statusline"]


def test_the_pid_comes_out_of_the_state_variable():
    """The hook already resolves claude's pid and publishes it. Reusing it as
    the key into the statusline files means there is no second correlation
    step that can disagree with the first.
    """
    raw = json.dumps({"state": "idle", "pid": 4321, "agents": 0, "ts": 1})
    assert sidebar.parse_pid(raw) == 4321


def test_a_state_without_a_usable_pid_yields_none():
    for raw in (None, "", "not json", "{}", json.dumps({"pid": 0}),
                json.dumps({"pid": -1}), json.dumps({"pid": "x"})):
        assert sidebar.parse_pid(raw) is None


def test_the_model_name_drops_its_parenthetical():
    """The payload's display name carries the window size -- "Opus 5 (1M
    context)". A 250px row cannot hold it, and the percentage beside it is
    already normalised against that window, so the suffix says nothing the
    row does not already show.
    """
    payload = json.dumps({"model": {"display_name": "Opus 5 (1M context)"}})
    assert sidebar.parse_status(payload)["model"] == "Opus 5"


def test_a_model_name_that_is_not_text_is_left_out():
    """A row carries its model only as text: the phone refuses a row whose model is anything else, and
    model_use reads a family from it with str methods."""
    for name in (5, 1.5, True, ["Opus 5"], {"name": "Opus 5"}):
        assert sidebar.parse_status(json.dumps({"model": {"display_name": name}}))["model"] is None


def test_a_model_name_without_a_parenthetical_is_left_alone():
    payload = json.dumps({"model": {"display_name": "Haiku 4.5"}})
    assert sidebar.parse_status(payload)["model"] == "Haiku 4.5"


def status_file(tmp_path, monkeypatch, written_at, percent=42):
    """A payload the bridge wrote for pid 4321 at `written_at` (epoch s)."""
    import os
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    path = tmp_path / "4321.json"
    path.write_text(json.dumps({"context_window": {"used_percentage": percent}}))
    os.utime(path, (written_at, written_at))


def test_an_idle_session_keeps_its_reading_however_old_the_file(tmp_path, monkeypatch):
    """Claude Code renders the statusline on events, not on a timer, so a
    session at rest leaves its file alone for as long as it rests."""
    status_file(tmp_path, monkeypatch, written_at=1_790_000_600)
    assert sidebar.read_status(4321, started_at=1_790_000_000)["context"] == 42


def test_a_file_from_before_the_process_started_describes_someone_else(tmp_path, monkeypatch):
    """macOS reuses pids, and these files outlive the process they were
    named for: one written before this process began is another session's."""
    status_file(tmp_path, monkeypatch, written_at=1_790_000_000)
    assert sidebar.read_status(4321, started_at=1_790_000_100)["context"] is None


def test_a_pid_with_no_live_process_reports_nothing(tmp_path, monkeypatch):
    """The session ended and its file stayed behind."""
    status_file(tmp_path, monkeypatch, written_at=1_790_000_600)
    assert sidebar.read_status(4321, started_at=None)["context"] is None


def test_a_file_written_in_the_second_the_process_started_is_its_own(tmp_path, monkeypatch):
    """ps gives start times in whole seconds, rounded down; the first render
    can land in that same second."""
    status_file(tmp_path, monkeypatch, written_at=1_790_000_000.4)
    assert sidebar.read_status(4321, started_at=1_790_000_000)["context"] == 42


#: The shapes below are from a payload captured off a live session on
#: 2026-09-07, not invented.
RICH = json.dumps({
    "context_window": {"used_percentage": 15},
    "model": {"id": "claude-opus-5[1m]", "display_name": "Opus 5 (1M context)"},
    "effort": {"level": "high"},
    "thinking": {"enabled": True},
    "output_style": {"name": "Concise"},
    "fast_mode": False,
    "exceeds_200k_tokens": True,
    "version": "2.1.263",
    "rate_limits": {"five_hour": {"used_percentage": 7.000000000000001},
                    "seven_day": {"used_percentage": 65}},
    "cost": {"total_cost_usd": 110.123697, "total_lines_added": 40,
             "total_lines_removed": 13},
})


def test_the_details_carry_what_the_row_has_no_room_for():
    """The row shows a branch, a model and a percentage. Everything else the
    payload knows belongs behind a hover rather than nowhere.
    """
    details = sidebar.parse_status(RICH)["details"]
    assert details["model"] == "Opus 5 (1M context)"
    assert details["effort"] == "high"
    assert details["thinking"] is True
    assert details["fast_mode"] is False
    assert details["output_style"] == "Concise"
    assert details["version"] == "2.1.263"


def test_percentages_are_rounded_for_display():
    """The payload reports 7.000000000000001. Nobody wants to read that."""
    details = sidebar.parse_status(RICH)["details"]
    assert details["five_hour"] == 7
    assert details["seven_day"] == 65


def test_cost_and_lines_come_through():
    details = sidebar.parse_status(RICH)["details"]
    assert details["cost"] == 110.12
    assert details["lines_added"] == 40
    assert details["lines_removed"] == 13


def test_details_of_a_payload_that_has_none():
    """Absent fields are absent, not zero. A row with no payload shows no
    tooltip rather than a tooltip full of nulls.
    """
    assert sidebar.parse_status("{}")["details"] == {}
    assert sidebar.parse_status(None)["details"] == {}


CACHE = json.dumps({
    "rate_limits": {"five_hour": {"used_percentage": 7, "resets_at": 1788820200},
                    "seven_day": {"used_percentage": 65, "resets_at": 1789185600}},
    "prompt_cache": {"warm": True, "ttl": "1h", "expires_at": 1788808497,
                     "hit_ratio": 0.9625687753595553, "requests": 45, "misses": 1,
                     "recache_tokens_if_cold": 589037},
})


def test_a_limit_carries_when_it_resets():
    """A percentage is trivia. A percentage with a reset time is a decision:
    wait twenty minutes, or move to another session.
    """
    details = sidebar.parse_status(CACHE)["details"]
    assert details["five_hour_at"] == 1788820200
    assert details["seven_day_at"] == 1789185600


def test_the_cache_reports_what_going_cold_would_cost():
    """The strongest act-now signal in the payload: a session whose cache has
    expired pays this many tokens to rebuild it on the next turn.
    """
    details = sidebar.parse_status(CACHE)["details"]
    assert details["cache_hit"] == 96
    assert details["cache_cold_at"] == 1788808497
    assert details["recache"] == 589037


def test_a_payload_without_a_cache_says_nothing_about_one():
    assert "cache_hit" not in sidebar.parse_status("{}")["details"]


# --------------------------------------------------- the name an agent was given

def _transcript(tmp_path, records):
    path = tmp_path / "t.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    return str(path)


def test_the_agent_name_comes_off_the_transcript(tmp_path):
    """The pane title carries the agent's TYPE -- "general-purpose" -- while
    Claude Code's own UI shows the NAME it was spawned with, "ctx-fix". That
    name never reaches iTerm2 at all. Every user, assistant and attachment
    record in the agent's own transcript is stamped with it, so this is the one
    place a row can learn what to call it.
    """
    path = _transcript(tmp_path, [
        {"type": "user", "agentName": "ctx-fix", "uuid": "1"},
        {"type": "attachment", "agentName": "ctx-fix", "uuid": "2"},
    ])
    assert sidebar.transcript_marks(path)["agent"] == "ctx-fix"


def test_a_transcript_with_no_agent_name_yields_nothing(tmp_path):
    """A parent's own transcript, or an older format. Nothing to fall back on
    is a fine answer; a guess is not.
    """
    path = _transcript(tmp_path, [{"type": "user", "uuid": "1"}])
    assert sidebar.transcript_marks(path)["agent"] is None


def test_a_missing_transcript_is_not_an_error(tmp_path):
    """This runs for every row on every rebuild. A file that has been rotated
    away must cost that row its name, not the whole snapshot.
    """
    blank = {"agent": None, "team": None}
    assert sidebar.transcript_marks(str(tmp_path / "gone.jsonl")) == blank
    assert sidebar.transcript_marks(None) == blank
    assert sidebar.transcript_marks("") == blank


def test_a_half_written_last_line_is_skipped(tmp_path):
    """Claude Code appends to this file while we read it, so the final line is
    routinely a fragment.
    """
    path = tmp_path / "t.jsonl"
    path.write_text(json.dumps({"type": "user", "agentName": "ctx-fix"}) + "\n"
                    + '{"type":"assistant","agentN', encoding="utf-8")
    assert sidebar.transcript_marks(str(path))["agent"] == "ctx-fix"


def test_only_the_tail_of_a_long_transcript_is_read(tmp_path):
    """A conversation's transcript reaches megabytes and this runs per row,
    twice a second. The name is taken from the end, where it is current.
    """
    path = tmp_path / "t.jsonl"
    filler = {"type": "user", "agentName": "stale", "pad": "x" * 4000}
    with open(path, "w", encoding="utf-8") as fh:
        for _ in range(200):
            fh.write(json.dumps(filler) + "\n")
        fh.write(json.dumps({"type": "user", "agentName": "ctx-fix"}) + "\n")
    assert path.stat().st_size > sidebar.TRANSCRIPT_TAIL_BYTES
    assert sidebar.transcript_marks(str(path))["agent"] == "ctx-fix"


def test_a_short_transcript_keeps_its_first_line(tmp_path):
    """The tail read discards a line the seek cut in half. A file smaller than
    the window was never cut, so its first line is real.
    """
    path = _transcript(tmp_path, [{"type": "user", "agentName": "only-line"}])
    assert sidebar.transcript_marks(str(path))["agent"] == "only-line"


def test_a_teammate_is_marked_by_the_team_it_belongs_to(tmp_path):
    """The one fact that separates a spawned teammate from an ordinary session
    that happens to share a tab and a directory. Measured 2026-09-08 across
    every live transcript: both teammates carried teamName
    "session-393d65ed"; all seven plain cs sessions carried none.

    isSidechain does NOT separate them -- it reads False on both -- which is
    what made this worth checking rather than assuming.
    """
    path = _transcript(tmp_path, [
        {"type": "user", "agentName": "ctx-fix", "teamName": "session-393d65ed"},
    ])
    assert sidebar.transcript_marks(path) == {"agent": "ctx-fix",
                                              "team": "session-393d65ed"}


def test_an_ordinary_session_belongs_to_no_team(tmp_path):
    """Its transcript names it, but nothing claims it as anyone's teammate."""
    path = _transcript(tmp_path, [{"type": "user", "agentName": "claude-sessions"}])
    assert sidebar.transcript_marks(path) == {"agent": "claude-sessions", "team": None}


def test_the_bridge_publishes_without_jq_and_without_forking_a_parser(tmp_path):
    """Live, 2026-09-16: with eight sessions each rendering once a second the
    bridge took 1.6 s a run, Claude Code killed the overrunning renders, and a
    new session's statusline never appeared. Publishing must cost a file
    write, not a jq process.
    """
    import os
    import subprocess
    # /bin has cat, mkdir, mv and rm; jq lives elsewhere.
    env = dict(os.environ, HOME=str(tmp_path), PATH="/bin")
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; printf 'rendered'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    assert subprocess.run(["/bin/sh", "-c", "command -v jq"], env=env, capture_output=True).returncode != 0
    payload = json.dumps({"context_window": {"used_percentage": 41}, "model": {"display_name": "Fable 5.1"}})
    done = subprocess.run([str(script)], input=payload, env=env, capture_output=True, text=True, timeout=10)
    assert done.stdout == "rendered"
    written = [p for p in d.iterdir() if p.suffix == ".json"]
    assert len(written) == 1
    assert sidebar.parse_status(written[0].read_text())["context"] == 41


def test_the_bridge_answers_from_its_last_line_while_a_slow_render_catches_up(tmp_path):
    """Live, 2026-09-16: Claude Code runs the statusline once a second and
    kills a render that is still going when the next tick comes. With eight
    sessions and a 0.9 s statusline, 349 of 349 renders in 45 s were killed,
    and a new session never showed a line. The bridge therefore prints the
    line it rendered last, at once, and renders the next one in the
    background, out of reach of the kill.
    """
    import os
    import subprocess
    import time
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; sleep 4; printf 'tick'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    payload = '{"context_window":{"used_percentage":1}}'
    first = subprocess.run([str(script)], input=payload, env=env, capture_output=True, text=True, timeout=20)
    assert first.stdout == "tick"
    # A render is in flight for this session (the lock is fresh): this tick
    # answers from the last line and does not wait the render's four seconds.
    (d / f"{os.getpid()}.rendering").mkdir()
    started = time.monotonic()
    second = subprocess.run(["/bin/sh", "-c", f'exec "{script}"'], input=payload, env=env,
                            capture_output=True, text=True, timeout=20)
    assert second.stdout == "tick"
    assert time.monotonic() - started < 4


def test_a_render_outlives_the_term_of_the_bridge_and_its_group(tmp_path):
    """Claude Code sends the bridge's process group SIGTERM when the next
    tick comes, and nothing after (probed live, 2026-09-16: bridges that
    ignored it ran on for 20 s). The bridge ignores it, so the render
    keeps its parent and the line still lands for the tick after.
    """
    import os
    import signal
    import subprocess
    import time
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; sleep 1.5; printf 'landed'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    bridge = subprocess.Popen([str(script)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, start_new_session=True)
    bridge.stdin.write(b'{"context_window":{"used_percentage":1}}')
    bridge.stdin.close()
    # The lock appears once the bridge is past its trap and rendering; a
    # fixed half-second was not enough on a loaded machine.
    deadline = time.monotonic() + 10
    while not list(d.glob("*.rendering")) and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(bridge.pid, signal.SIGTERM)
    bridge.wait(timeout=20)
    deadline = time.monotonic() + 10
    while not list(d.glob("*.line")) and time.monotonic() < deadline:
        time.sleep(0.2)
    lines = list(d.glob("*.line"))
    assert [p.read_text() for p in lines] == ["landed"]


def eventually(predicate, timeout=10):
    """The bridge answers before its render finishes, by design. A test that
    asserts what the render produced waits for it rather than assuming the
    tick was still holding it.
    """
    import time
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return False


def test_a_stale_lock_does_not_freeze_the_line(tmp_path):
    """A render that died without cleaning up leaves its lock. Once a line
    exists the fast path never looked at the lock's age, so the line stayed
    as it was for good.
    """
    import os
    import subprocess
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; printf 'fresh'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    pid = os.getpid()
    (d / f"{pid}.line").write_text("stale")
    lock = d / f"{pid}.rendering"
    lock.mkdir()
    os.utime(lock, (0, 0))
    payload = '{"context_window":{"used_percentage":1}}'
    subprocess.run([str(script)], input=payload, env=env, capture_output=True, text=True, timeout=10)
    assert eventually(lambda: (d / f"{pid}.line").read_text() == "fresh")
    assert eventually(lambda: not lock.exists())


def test_a_render_killed_outright_leaves_nothing_the_next_render_does_not_reuse(tmp_path):
    """Live, 2026-09-16: something outside the bridge SIGKILLs every session's
    in-flight render once every 30 to 60 s (traced: 20 renders started, no
    "rendered" and no EXIT trap, all within one burst). Each left a
    <pid>.line.<pid> temp file, 316 of them in an hour. The temp name must
    not carry the render's pid: the lock already grants one writer, so the
    next render overwrites the same file and nothing accumulates.
    """
    import os
    import signal
    import subprocess
    import time
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; printf 'half'; sleep 5; printf 'done'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    payload = '{"context_window":{"used_percentage":1}}'
    bridge = subprocess.Popen([str(script)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env, start_new_session=True)
    bridge.stdin.write(payload.encode())
    bridge.stdin.close()
    pid = os.getpid()
    lock = d / f"{pid}.rendering"
    # Kill once the render is under way, not after a fixed pause: at load 100
    # the bridge had not opened its temp file two seconds in.
    deadline = time.monotonic() + 10
    while not (d / f"{pid}.line.tmp").exists() and time.monotonic() < deadline:
        time.sleep(0.05)
    os.killpg(bridge.pid, signal.SIGKILL)
    bridge.wait(timeout=5)
    assert lock.is_dir(), sorted(p.name for p in d.iterdir())
    assert (d / f"{pid}.line.tmp").exists(), sorted(p.name for p in d.iterdir())
    old = time.time() - 15
    os.utime(lock, (old, old))
    (d / "original-statusline").write_text("cat > /dev/null; printf 'fresh'")
    subprocess.run(["/bin/sh", "-c", f'exec "{script}"'], input=payload, env=env,
                   capture_output=True, text=True, timeout=10)
    assert sorted(p.name for p in d.iterdir()) == [
        f"{pid}.json", f"{pid}.line", "original-statusline"]
    assert (d / f"{pid}.line").read_text() == "fresh"


DAY = 86400


def test_status_files_a_day_old_are_stale_whatever_shape_the_bridge_gave_them():
    """Counted 2026-09-16: 492 entries for 9 live sessions. Dead sessions
    leave <pid>.json, <pid>.line and a <pid>.rendering lock; earlier bridge
    designs left <pid>.json.<pid> and <pid>.line.<pid> temp files, the
    current one <pid>.line.tmp. A live session rewrites its files every
    second, so a day-old one belongs to nobody.
    """
    now = 1_800_000_000
    old = now - DAY - 1
    entries = [
        ("123.json", old), ("123.line", old), ("123.rendering", old),
        ("37314.line.15700", old), ("37314.json.15700", old), ("123.line.tmp", old),
        ("456.json", now - 1), ("456.line", now - 30), ("456.rendering", now - DAY + 60),
        ("original-statusline", 0), ("notes.json", old), ("123.txt", old),
    ]
    assert sidebar.stale_status_entries(entries, now) == [
        "123.json", "123.line", "123.rendering",
        "37314.line.15700", "37314.json.15700", "123.line.tmp"]


def test_the_sweep_removes_stale_files_and_lock_dirs_and_keeps_the_rest(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
    # Both directories, always: with a `now` set in the future and the real
    # tasks directory left in place, this test deleted every live session's
    # note on the machine each time the suite ran.
    monkeypatch.setattr(sidebar, "TASKS_DIR", str(tmp_path / "tasks"))
    now = 1_800_000_000
    old = now - DAY - 1
    (tmp_path / "123.json").write_text("{}")
    (tmp_path / "123.rendering").mkdir()
    (tmp_path / "456.json").write_text("{}")
    (tmp_path / "original-statusline").write_text("cat")
    for name in ("123.json", "123.rendering", "original-statusline"):
        os.utime(tmp_path / name, (old, old))
    os.utime(tmp_path / "456.json", (now, now))
    sidebar.sweep_status_dir(now)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["456.json", "original-statusline"]


def test_the_sweep_also_clears_day_old_task_notes(tmp_path, monkeypatch):
    import os
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path / "status"))
    monkeypatch.setattr(sidebar, "TASKS_DIR", str(tmp_path / "tasks"))
    (tmp_path / "tasks").mkdir()
    now = 1_800_000_000
    (tmp_path / "tasks" / "old.json").write_text("{}")
    (tmp_path / "tasks" / "live.json").write_text("{}")
    os.utime(tmp_path / "tasks" / "old.json", (now - DAY - 1, now - DAY - 1))
    os.utime(tmp_path / "tasks" / "live.json", (now - 60, now - 60))
    sidebar.sweep_status_dir(now)
    assert sorted(p.name for p in (tmp_path / "tasks").iterdir()) == ["live.json"]


def test_the_sweep_clears_a_note_lock_only_once_its_note_is_gone(tmp_path, monkeypatch):
    """Taking a lock never touches the file, so a live session's lock looks
    as old as the session; its note, reported every minute, does not."""
    import os
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path / "status"))
    monkeypatch.setattr(sidebar, "TASKS_DIR", str(tmp_path / "tasks"))
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    now = 1_800_000_000
    for name in ("ended.lock", "ended.json", "live.lock", "never.lock"):
        (tasks / name).write_text("")
        os.utime(tasks / name, (now - DAY - 1, now - DAY - 1))
    (tasks / "live.json").write_text("{}")
    os.utime(tasks / "live.json", (now - 60, now - 60))
    sidebar.sweep_status_dir(now)
    assert sorted(p.name for p in tasks.iterdir()) == ["live.json", "live.lock"]


def test_the_sweep_of_a_missing_directory_is_not_an_error(tmp_path, monkeypatch):
    monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path / "absent"))
    monkeypatch.setattr(sidebar, "TASKS_DIR", str(tmp_path / "absent-too"))
    sidebar.sweep_status_dir(1_800_000_000)


def test_the_payload_names_the_session_it_belongs_to():
    got = sidebar.parse_status(json.dumps({"session_id": "6a4d1211-632c-4c8e-9c0a-000000000001"}))
    assert got["session"] == "6a4d1211-632c-4c8e-9c0a-000000000001"


# ----------------------------------------------------- the bridge's forks

def _bridge_env(tmp_path, tools):
    """An environment whose PATH holds only the named tools, so a run
    proves which programs the bridge forks. Symlinks, since the tools live
    in /bin and /usr/bin and PATH cannot pick one file from a directory.
    """
    import os
    import shutil
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for tool in tools:
        target = shutil.which(tool, path="/bin:/usr/bin")
        assert target, tool
        os.symlink(target, bin_dir / tool)
    return dict(os.environ, HOME=str(tmp_path), PATH=str(bin_dir))


def test_a_tick_with_a_line_to_show_forks_only_the_lock_the_move_and_the_render(tmp_path):
    """Traced 2026-09-17 on a machine with eight sessions: the bridge's own
    forks per tick, before the user's statusline even ran, were what an
    endpoint agent inspected one by one until the machine saturated. The
    fast path is builtins: reading stdin and the last line, testing the
    directory, comparing the payload. Only the lock (mkdir, atomic), the
    move into place and the render itself may fork.
    """
    import os
    import subprocess
    env = _bridge_env(tmp_path, ["mkdir", "mv", "rmdir", "sh"])
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("printf 'fresh'")
    pid = os.getpid()
    (d / f"{pid}.line").write_text("last")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    payload = '{"context_window":{"used_percentage":1}}'
    run = subprocess.run(["/bin/sh", "-c", f'exec "{script}"'], input=payload, env=env,
                         capture_output=True, text=True, timeout=10)
    assert run.stdout == "fresh", run.stderr
    assert (d / f"{pid}.json").read_text() == payload
    assert (d / f"{pid}.line").read_text() == "fresh"


def test_an_event_shows_the_line_rendered_for_it_not_the_one_before(tmp_path):
    """Claude Code runs the statusline on events, so the line a run prints is
    the bar until the next event: one that printed the last run's line left
    a changed model on the bar unchanged until something else happened."""
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text(
        """sed -n 's/.*"display_name":"\\([^"]*\\)".*/\\1/p'""")
    before = run_bridge(tmp_path, '{"model":{"display_name":"Opus"}}')
    after = run_bridge(tmp_path, '{"model":{"display_name":"Fable"}}')
    assert (before.stdout.strip(), after.stdout.strip()) == ("Opus", "Fable")


def test_a_render_that_fails_leaves_the_last_line_on_the_bar(tmp_path):
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; printf 'good'")
    assert run_bridge(tmp_path, '{"n":1}').stdout == "good"
    (d / "original-statusline").write_text("cat > /dev/null; printf 'half'; exit 3")
    assert run_bridge(tmp_path, '{"n":2}').stdout == "good"


def test_the_render_keeps_a_living_parent(tmp_path):
    """cs-statusline chooses its light or dark palette by walking its parent
    pids up to the tmux server. A render put in a background job is orphaned
    to launchd the moment the bridge exits, fails that walk, and paints the
    dark palette against a light terminal.

    Tried on 2026-09-18 for the faster tick backgrounding buys, and reverted
    the same day when the statusline came back dark. This is the test that
    was missing: the render runs as the bridge's own work, and its parent is
    alive to be walked.
    """
    import os
    import subprocess
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    seen = d / "parent-of-render"
    # The whole chain, because one link proves nothing: a backgrounded render
    # keeps a living subshell over it, and the break is the link above that,
    # where the bridge has gone. Asked of the process table rather than of
    # $PPID, which bash fixes at startup and never updates on a reparent, and
    # asked after a pause, since the orphaning happens when the bridge exits.
    (d / "original-statusline").write_text(
        "cat > /dev/null; sleep 1; p=$$; chain=''\n"
        "while [ -n \"$p\" ] && [ \"$p\" -gt 1 ]; do\n"
        "  chain=\"$chain $p\"\n"
        "  p=$(ps -o ppid= -p \"$p\" | tr -d ' ')\n"
        "done\n"
        f"printf '%s' \"$chain\" > {seen}\n"
        "printf 'line'\n")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    payload = '{"context_window":{"used_percentage":1}}'
    # Warm: a line already exists, which is the branch that was backgrounded.
    (d / f"{os.getpid()}.line").write_text("stale")
    subprocess.run([str(script)], input=payload, env=env,
                   capture_output=True, text=True, timeout=20)
    assert eventually(lambda: seen.exists() and seen.read_text().strip())
    chain = [int(pid) for pid in seen.read_text().split()]
    # cs-statusline walks up to the tmux server. Here the test process stands
    # in for it: reach it and the walk that picks the palette succeeds.
    assert os.getpid() in chain, (
        f"the render was orphaned -- its ancestors were {chain}, which never "
        f"reach {os.getpid()}. cs-statusline will paint the dark palette.")


def test_a_render_outlives_the_kill_of_the_bridge_and_its_group(tmp_path):
    """Traced live on Claude Code 2.1.276, 2026-09-18: a statusline run still
    going about two seconds after it began is SIGKILLed, process group and
    all. The bridge ignores TERM but nothing ignores KILL, so a render slower
    than that died with the bridge, its line never landed, and the lock it
    left stopped every other render for ten seconds -- the line went 24 and
    39 seconds without a refresh on an idle machine, 4 renders of 12 lost.

    The render therefore runs in a process group of its own. The kill takes
    the bridge; the render finishes, lands its line and gives the lock back.
    """
    import os
    import signal
    import subprocess
    import time
    env = dict(os.environ, HOME=str(tmp_path))
    d = tmp_path / ".claude" / "agents-sidebar-status"
    d.mkdir(parents=True)
    (d / "original-statusline").write_text("cat > /dev/null; sleep 1.5; printf 'landed'")
    script = Path(__file__).resolve().parent.parent / "plugin" / "statusline-bridge.sh"
    bridge = subprocess.Popen([str(script)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                              stderr=subprocess.PIPE, env=env, start_new_session=True)
    bridge.stdin.write(b'{"context_window":{"used_percentage":1}}')
    bridge.stdin.close()
    assert eventually(lambda: list(d.glob("*.rendering")))
    time.sleep(0.3)
    os.killpg(bridge.pid, signal.SIGKILL)
    bridge.wait(timeout=20)
    assert eventually(lambda: [p.read_text() for p in d.glob("*.line")] == ["landed"])
    assert eventually(lambda: not list(d.glob("*.rendering")))
    assert bridge.stderr.read() == b""
