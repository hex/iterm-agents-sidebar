# ABOUTME: A stash must never restore an empty box, overwrite a stash, send an answer or stop a different program.
import asyncio
import json
import os
import time

import pytest

import sidebar
from test_answer_route import daemon, claude_session, check_marker, KEPT_FRESH
from test_phone_photo import Pane


@pytest.fixture
def waiting(tmp_path, monkeypatch):
    """A blocked pane. The tty listing and the live variable can change independently of the card."""
    app, bridge, typed = daemon(tmp_path)
    pid = os.getpid()
    pane = Pane("asking", typed, "blocked", pid)
    bridge.app.panes["asking"] = pane
    sidebar.find_row(bridge.latest, "asking")["tty"] = "ttys006"
    pane.foreground = 8001

    def listing(tty):
        assert tty == "ttys006"
        return (f"8000 1 8000 {pane.foreground} ttys006 Mon Oct  5 09:00:00 2026 0.0 0 -zsh\n"
                f"{pid} 8000 8001 {pane.foreground} ttys006 Mon Oct  5 09:00:01 2026 0.0 0 /bin/claude\n")

    monkeypatch.setattr(sidebar, "read_tty_listing", listing)
    return app, bridge, typed


async def stash(app, session_id="asking"):
    body = json.dumps({"session_id": session_id, "verb": "stash"}).encode()
    response = app.route("POST", "/action", body, sidebar.FROM_MAC)
    if asyncio.iscoroutine(response):
        response = await response
    status, _, payload = response
    return status, json.loads(payload)


@pytest.mark.parametrize("photos", [False, True])
async def test_stash_types_only_ctrl_s(waiting, photos):
    app, bridge, typed = waiting
    folder = claude_session(bridge, "asking", report='{"draft": true}')
    check_marker(folder, KEPT_FRESH)
    (folder / "photo-box.json").write_text(json.dumps({"photos": photos}))
    assert await stash(app) == (200, {"ok": True})
    assert typed == [("asking", "\x13")]


@pytest.mark.parametrize("sid, report, code, reason", [
    ("asking", '{"draft": false}', "nothing_to_stash", "no unsent text or photos confirmed in the prompt"),
    ("asking", None, "nothing_to_stash", "no unsent text or photos confirmed in the prompt"),
    ("gated", '{"draft": true}', "not_claude", "only Claude Code can stash a draft"),
    ("omp", '{"draft": true}', "not_claude", "only Claude Code can stash a draft"),
    ("remote", '{"draft": true}', "remote_pane", "replies do not reach a remote session yet"),
])
async def test_stash_refusal_types_nothing(tmp_path, sid, report, code, reason):
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, sid, report=report)
    assert await stash(app, sid) == (409, {"code": code, "error": reason, "typed": 0})
    assert typed == []


async def test_stash_never_stops_a_program_in_front(tmp_path):
    app, bridge, typed = daemon(tmp_path)
    claude_session(bridge, "asking", report='{"draft": true}')
    sidebar.find_row(bridge.latest, "asking")["in_front"] = "nvim"
    assert await stash(app) == (409, {"code": "takes_no_prompt", "error": "nvim is in front", "typed": 0})
    assert typed == []


async def test_two_clicks_share_one_stash_until_the_next_prompt_submit(waiting):
    app, bridge, typed = waiting
    claude_session(bridge, "asking", report='{"draft": true}')
    row = sidebar.find_row(bridge.latest, "asking")
    row["turn_started"] = 100
    held = (409, {"code": "stash_held", "typed": 0,
                  "error": "your earlier stash comes back after your next message"})
    assert await asyncio.gather(stash(app), stash(app)) == [(200, {"ok": True}), held]
    row["state"] = "idle"
    assert await stash(app) == held
    assert typed == [("asking", "\x13")]
    # Only UserPromptSubmit advances the hook's turn clock.
    row["turn_started"] = round(time.time()) + 2
    assert await stash(app) == (200, {"ok": True})
    assert typed == [("asking", "\x13"), ("asking", "\x13")]


async def test_a_late_rebuild_cannot_release_a_stash_for_an_earlier_submit(waiting, monkeypatch):
    app, bridge, typed = waiting
    claude_session(bridge, "asking", report='{"draft": true}')
    row = sidebar.find_row(bridge.latest, "asking")
    now = round(time.time())
    row["turn_started"] = now - 30
    monkeypatch.setattr(time, "time", lambda: now + 0.8)
    assert await stash(app) == (200, {"ok": True})
    # A submit before Ctrl+S reaches the daemon late. Even one at .7 rounds to the next whole second.
    for submitted in (now - 1, now + 1):
        row["turn_started"] = submitted
        assert await stash(app) == (409, {"code": "stash_held", "typed": 0,
                                        "error": "your earlier stash comes back after your next message"})
    assert typed == [("asking", "\x13")]
    monkeypatch.setattr(time, "time", lambda: now + 2)
    row["turn_started"] = now + 2
    assert await stash(app) == (200, {"ok": True})
    assert typed == [("asking", "\x13"), ("asking", "\x13")]


@pytest.mark.parametrize("change, reason", [
    ("shell", "zsh is in front"),
    ("unreadable", "the agent's state could not be read"),
])
async def test_stash_checks_the_live_pane_after_waiting_for_its_turn(waiting, change, reason):
    app, bridge, typed = waiting
    claude_session(bridge, "asking", report='{"draft": true}')
    pane = bridge.app.panes["asking"]
    async with bridge.answer_locks.setdefault("asking", asyncio.Lock()):
        request = asyncio.create_task(stash(app))
        await asyncio.sleep(0)
        if change == "shell":
            pane.foreground = 8000
        else:
            pane.claude_state = None
    assert await request == (409, {"code": "takes_no_prompt", "typed": 0, "error": reason})
    assert typed == []
