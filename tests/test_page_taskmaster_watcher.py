# ABOUTME: Drives the taskmaster's figure on the list in the real panel: WebKit loads page.html from a real daemon, as a
# ABOUTME: Toolbelt does, and the page paints one frame after another.
"""Ways the figure can go wrong, and the test for each:
- it shows while the taskmaster is off, or on a list with no session;
- it sits on another card than the one that asks, or on one whose questions the owner keeps;
- the list's edge cuts it off, it moves the cards by more than the room it lacks or again as it changes cards, or it
  takes a click or a hover meant for what is under it;
- it looks away from the pointer, or never back at its card;
- it never blinks, or blinks while nobody sees it or with Reduce motion on;
- its visor says nothing while the taskmaster decides, or goes on saying it after."""
import json

import pytest

from test_page_port_chip import drive, probe_path  # noqa: F401

ON = {"on": True, "wait": 10, "deciding": None}


def row(key, **more):
    return {"session_id": key, "label": key, "provider": "claude", "state": "idle", **more}


def frame(rows, taskmaster):
    return {"groups": [{"name": "AGENTS", "rows": rows}], "taskmaster": taskmaster}


def question(key):
    return {"state": "blocked", "question": {"id": key, "text": "Which one?", "options": ["One", "Two"]}}


@pytest.mark.parametrize("mark", ["groups", "corner"])
def test_the_figure_sits_whole_on_the_card_that_matters_and_takes_no_more_room_than_it_lacks(probe_path, tmp_path, mark):
    """Grouped by agent, a heading stands over the first card; with the mark in the corner, nothing does."""
    other = row("d1", provider="openai")
    calm = [row("a1"), row("b1"), row("c1"), other]
    asking = [row("a1"), row("b1", taskmaster_left=True, **question("q1")), row("c1", **question("q2")), other]
    frames = {
        "off": frame(calm, {**ON, "on": False}), "on": frame(calm, ON), "asks": frame(asking, ON),
        "deciding": frame([row("a1"), row("b1", **question("q1")), row("c1", **question("q2")), other], {**ON, "deciding": "c1"}),
        "nobody": frame([], ON), "again": frame(calm, ON)}
    seen, _ = drive(probe_path, tmp_path, """
    const seen = {};
    const cards = () => [...document.querySelectorAll("#groups li.line.card")];
    SETTINGS = {...SETTINGS, provider_mark: MARK};
    const edge = q("#groups").getBoundingClientRect().top;
    for (const [name, snapshot] of Object.entries(FRAMES)) {
      LATEST = snapshot;
      render(LATEST, false, true);
      for (const motion of document.getAnimations()) if (motion.effect.getComputedTiming().iterations !== Infinity) motion.finish();
      const figure = q("#tm-watch .tm-figure"), at = figure?.getBoundingClientRect();
      const sat = at?.height ? cards().find(card => Math.abs(card.getBoundingClientRect().top - (at.bottom - 5)) < 1.5) : null;
      seen[name] = {on: sat?.dataset.key ?? null, tops: cards().map(card => Math.round(card.getBoundingClientRect().top)),
                    room: at?.height ? Math.round(at.top - edge) : null,
                    under: at?.height ? !document.elementFromPoint(at.left + 14, at.top + 16)?.closest("#tm-watch") : null};
    }
    post(JSON.stringify(seen));
    """.replace("FRAMES", json.dumps(frames)).replace("MARK", json.dumps(mark)), 0, payload=frame([row("a1")], ON))
    assert {name: at["on"] for name, at in seen.items()} == {
        "off": None, "on": "a1", "asks": "c1", "deciding": "c1", "nobody": None, "again": "a1"}
    assert {name: at["under"] for name, at in seen.items() if at["on"]} == {
        "on": True, "asks": True, "deciding": True, "again": True}
    # Its place depends on the card; the list's does not, and gives only what the first card lacks over it.
    [moved] = {on - off for on, off in zip(seen["on"]["tops"], seen["off"]["tops"], strict=True)}
    assert moved == {"groups": 3, "corner": 19}[mark] and seen["on"]["room"] == 0
    assert {seen[name]["tops"][0] for name in ("on", "asks", "deciding", "again")} == {seen["on"]["tops"][0]}


def test_the_figure_turns_to_the_pointer_and_back_to_its_card_once_the_pointer_leaves(probe_path, tmp_path):
    seen, _ = drive(probe_path, tmp_path, """
    const figure = q("#tm-watch .tm-figure"), box = figure.getBoundingClientRect();
    const facing = () => { const m = new DOMMatrix(getComputedStyle(figure.querySelector(".front")).transform);
                           return [Math.sign(Math.round(m.e * 10)), Math.sign(Math.round(m.f * 10))]; };
    const settle = () => pause(400);
    const seen = {};
    await settle();
    seen.rest = facing();
    for (const [name, x, y] of [["left", box.left - 120, box.top + 13], ["right", box.right + 120, box.top + 13],
                                ["above", box.left + 14, box.top - 120]]) {
      document.body.dispatchEvent(new MouseEvent("mousemove", {bubbles: true, clientX: x, clientY: y}));
      await settle();
      seen[name] = facing();
    }
    document.documentElement.dispatchEvent(new MouseEvent("mouseleave"));
    await settle();
    seen.left_panel = facing();
    post(JSON.stringify({seen, moves: MOTION.matches}));
    """, 0, payload=frame([row("a1"), row("b1")], ON))
    rest = [-1, 1]
    if not seen["moves"]:
        assert seen["seen"] == dict.fromkeys(("rest", "left", "right", "above", "left_panel"), rest)
        return
    assert seen["seen"] == {"rest": rest, "left": [-1, 0], "right": [1, 0], "above": [0, -1], "left_panel": rest}


def test_the_figure_blinks_only_while_seen_and_carries_the_light_while_it_decides(probe_path, tmp_path):
    rows = [row("a1")] + [row(f"s{i}") for i in range(20)]
    seen, _ = drive(probe_path, tmp_path, """
    const visor = q("#tm-watch .visor"), light = q("#tm-watch .light");
    const blinks = () => visor.getAnimations().length > 0;
    const lit = () => getComputedStyle(light).display !== "none" && getComputedStyle(visor).fillOpacity === "0.38";
    const tried = async () => { for (const old of visor.getAnimations()) old.finish(); blink(); return blinks(); };
    const paint = taskmaster => { LATEST = {...LATEST, taskmaster}; render(LATEST, false, true); };
    const seen = {rest: lit()};
    const limit = performance.now() + 7000;
    while (!blinks() && performance.now() < limit) await pause(50);
    seen.byItself = blinks();
    paint({on: true, wait: 10, deciding: "a1"});
    seen.deciding = [lit(), await tried()];
    paint({on: true, wait: 10, deciding: null});
    seen.after = [lit(), await tried()];
    q("#groups").scrollTop = 99999;
    await pause(400);
    seen.scrolledAway = await tried();
    q("#groups").scrollTop = 0;
    await pause(400);
    seen.back = await tried();
    paint({on: false, wait: 10, deciding: null});
    await pause(400);
    seen.off = await tried();
    post(JSON.stringify({seen, moves: MOTION.matches}));
    """, 0, payload=frame(rows, ON))
    moves = seen["moves"]
    assert seen["seen"] == {"rest": False, "byItself": moves, "deciding": [True, False], "after": [False, moves],
                            "scrolledAway": False, "back": moves, "off": False}
