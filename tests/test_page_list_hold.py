# ABOUTME: Exercises the Mac list's pointer listeners, hold and render together under a controlled Node clock, and in
# ABOUTME: WebKit the clicks that repaint the list while it holds.
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from page_source import function  # noqa: E402
from test_page_port_chip import drive, probe_path  # noqa: E402,F401

PAGE = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")
HOLD = PAGE[PAGE.index("let heldFrame = null;"):PAGE.index("const cardMovedAt =")]

STUBS = """
let now = 0, dragging = null, paintFailure = null;
const performance = {now: () => now};
const timers = new Map();
let serial = 0;
function schedule(fn, ms, repeat) {
  timers.set(++serial, {fn, at: now + ms, repeat});
  return serial;
}
const setTimeout = (fn, ms) => schedule(fn, ms, 0);
const clearTimeout = id => timers.delete(id);
const setInterval = (fn, ms) => schedule(fn, ms, ms);
function advance(to) {
  while (timers.size) {
    const [id, timer] = [...timers].sort((a, b) => a[1].at - b[1].at)[0];
    if (timer.at > to) break;
    now = timer.at;
    if (timer.repeat) timer.at += timer.repeat;
    else timers.delete(id);
    timer.fn();
  }
  now = to;
}
const listeners = {};
const card = {closest: selector => selector === "#groups" ? groups : null};
const groups = {closest: selector => selector === "#groups" ? groups : null};
const outside = {closest: () => null};
const row = {session_id: "s1", state: "blocked", question: {question: "Which?"}};
const asking = {querySelectorAll: () => [{_row: row}]};
let hovered = null;
const document = {
  documentElement: {addEventListener() {}},
  addEventListener(type, fn) { (listeners[type] ??= []).push(fn); },
  querySelector: () => hovered,
  elementFromPoint: () => card,
};
function fire(type, target, buttons = 0) {
  for (const fn of listeners[type] || []) fn({type, target, button: 0, buttons, clientX: 4, clientY: 2});
}
const painted = [];
const paintAll = frame => painted.push(frame.id);
const announce = () => {};
const frameIsStale = () => false;
const arrive = id => render({id, groups: [{rows: [row]}]}, true);
const observations = [];
const check = () => observations.push([...painted]);
"""


def run(body):
    script = "\n".join([STUBS, HOLD, function(PAGE, "render"), body, "console.log(JSON.stringify(observations));"])
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("target", ["card", "groups"])
def test_moving_over_a_card_or_gap_holds_until_a_second_after_the_last_move(target):
    assert run(f"""
        fire("mousemove", card);
        advance(350); fire("mousemove", {target});
        advance(1250); arrive(1); check();
        advance(1349); arrive(2); check();
        advance(1450); check();
    """) == [[], [], [2]]


def test_a_redraws_mouseover_neither_starts_nor_extends_a_list_hold():
    assert run("""
        fire("mouseover", card); arrive(1); check();
        advance(350); fire("mousemove", card); arrive(2); check();
        advance(1200); fire("mouseover", card);
        advance(1450); check();
    """) == [[1], [1], [1, 2]]


def test_movement_outside_the_list_does_not_hold_a_frame():
    assert run("""
        fire("mousemove", outside); arrive(1); check();
    """) == [[1]]


def test_a_press_holds_until_a_second_after_release_even_outside_the_list():
    assert run("""
        fire("mousedown", card, 1);
        advance(2500); arrive(1); check();
        advance(3350); fire("mouseup", outside);
        advance(4349); check();
        advance(4450); check();
    """) == [[], [], [1]]


def test_a_press_without_a_release_expires_after_the_last_pointer_activity():
    assert run("""
        advance(350); fire("mousedown", card, 1);
        advance(850); arrive(1);
        advance(350 + HOLD_MAX_MS - 1); check();
        advance(350 + HOLD_MAX_MS + 100); check();
    """) == [[], [1]]


def test_a_held_move_outside_renews_the_press_but_mouseover_does_not():
    assert run("""
        fire("mousedown", card, 1); arrive(1);
        advance(2350); fire("mousemove", outside, 1);
        advance(3000); fire("mouseover", card, 1);
        advance(2350 + HOLD_MAX_MS - 1); check();
        advance(2350 + HOLD_MAX_MS + 100); check();
    """) == [[], [1]]


def test_moving_outside_does_not_extend_the_wait_or_leave_a_missed_release_stuck():
    assert run("""
        fire("mousemove", card); arrive(1);
        advance(850); fire("mousemove", outside); check();
        advance(1100); check();
        fire("mousedown", card, 1); arrive(2);
        advance(2500); fire("mousemove", outside); check();
    """) == [[], [1], [1, 2]]


def test_a_resting_pointer_keeps_the_asking_card_hold_past_the_list_hold():
    assert run("""
        hovered = asking;
        fire("mousemove", card); arrive(1);
        advance(22000); check();
        render({id: 2, groups: []}, true); check();
    """) == [[], [2]]


def test_a_click_that_changes_the_list_shows_at_once_while_the_pointer_holds_it(probe_path, tmp_path):
    """A click always follows a move, so a repaint of its own that waited would come a second late, and a second
    click meanwhile would undo the first unseen."""
    now = int(time.time())
    alpha = {"session_id": "a1", "label": "alpha", "state": "working", "working_since": now - 120,
             "subagents": [{"type": "Explore", "name": name, "since": now - 300, "ended": now - 200}
                           for name in ("finder", "reader", "tracer", "writer")],
             "tasks": [{"id": "1", "subject": "Write the test", "status": "in_progress"}],
             "crons": [{"id": "c1", "prompt": "check the build", "when": "every 5 m", "recurring": True, "next": now + 300}],
             "shells": [{"command": "npm run dev", "label": "npm run dev"}]}
    bravo = {"session_id": "b1", "label": "bravo", "state": "idle", "idle_since": now - 60}
    seen, _ = drive(probe_path, tmp_path, """
    const move = () => q("#groups").dispatchEvent(new MouseEvent("mousemove", {bubbles: true, clientX: 40, clientY: 200}));
    const press = selector => { move(); q(selector).click(); };
    const cards = () => [...document.querySelectorAll("#groups li.line.card")].map(card => card.dataset.key);
    const seen = {};
    for (const key of ["finished", "tasks", "crons", "shells"]) {
      const line = `#groups [data-child-key="${key}"]`;
      press(line);
      seen[key] = [q(line).getAttribute("aria-expanded"), !!q(`#${key}-a1`)];
    }
    press('.find-chip[data-key="idle"]');
    seen.chip = cards();
    press('.find-chip[data-key="all"]');
    seen.all = cards();
    move();
    q("#find-text").value = "bravo";
    q("#find-text").dispatchEvent(new Event("input", {bubbles: true}));
    seen.typed = cards();
    press("#find-clear");
    seen.cleared = cards();
    post(JSON.stringify(seen));
    """, now, payload={"groups": [{"name": "AGENTS", "rows": [alpha, bravo]}]})
    assert seen == {"finished": ["true", True], "tasks": ["true", True], "crons": ["true", True], "shells": ["true", True],
                    "chip": ["b1"], "all": ["a1", "b1"], "typed": ["b1"], "cleared": ["a1", "b1"]}
