# ABOUTME: Drives the taskmaster's figure on the list in the real panel: WebKit loads page.html from a real daemon, as a
# ABOUTME: Toolbelt does, and the page paints one frame after another.
"""Ways the figure can go wrong, and the test for each:
- it shows while the taskmaster is off, or on a list with no session;
- it sits on another card than the one that asks, itself or through a teammate, or on one whose questions the owner keeps;
- a card's subagent, task, scheduled prompt or shell line, or a teammate a Serenity card does not draw, stops the repaint
  or hides whose card it is;
- the list's edge cuts it off, it moves the cards by more than the room it lacks or again as it changes cards, or it
  takes a click or a hover meant for what is under it;
- it looks away from the pointer, or never back at its card;
- it never blinks, or blinks while nobody sees it or with Reduce motion on;
- its visor says nothing while the taskmaster decides, or goes on saying it after;
- the option it chose does not show, or stays lit once the choice is taken back;
- the ring of a choice is cut off by the question closing, or holds the list for longer than it runs, or for no ring;
- a list that holds still for the pointer hides the choice, or lets go of its cards or moves them to show it;
- on such a list, an answered question turns back to plain options once another session's choice comes, or a choice whose
  question is not drawn yet loses its ring."""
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


#: Paints each of FRAMES in turn and reads which card the figure sits on, how much room it has and what it covers.
SEATS = """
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
    """


def seats(frames, mark):
    return SEATS.replace("FRAMES", json.dumps(frames)).replace("MARK", json.dumps(mark))


@pytest.mark.parametrize("style", ["cards", "serenity"])
def test_the_figure_finds_its_card_whatever_other_lines_the_cards_hold(probe_path, tmp_path, style):
    """Serenity draws none of a card's lists, and a teammate only while it waits on you."""
    busy = row("a1", state="working", subagents=[{"id": "x1", "type": "Explore", "name": "finder", "since": 1}],
               tasks=[{"id": "1", "subject": "Write the test", "status": "in_progress"}],
               crons=[{"id": "k1", "prompt": "check the build", "when": "every 5 m", "recurring": True, "next": 1}],
               shells=[{"command": "npm run dev", "label": "npm run dev"}])
    mate = row("m1", depth=1, state="working")
    frames = {"rests": frame([busy, row("b1")], ON), "asks": frame([busy, row("b1", **question("q1"))], ON),
              "mate_deciding": frame([busy, row("b1", state="working"), mate, row("c1")], {**ON, "deciding": "m1"})}
    seen, _ = drive(probe_path, tmp_path, seats(frames, "groups"), 0, style=style, payload=frame([row("a1")], ON))
    assert {name: at["on"] for name, at in seen.items()} == {"rests": "a1", "asks": "b1", "mate_deciding": "b1"}


@pytest.mark.parametrize("mark", ["groups", "corner"])
def test_the_figure_sits_whole_on_the_card_that_matters_and_takes_no_more_room_than_it_lacks(probe_path, tmp_path, mark):
    """Grouped by agent, a heading stands over the first card; with the mark in the corner, nothing does."""
    other = row("d1", provider="openai")
    calm = [row("a1"), row("b1"), row("c1"), other]
    asking = [row("a1"), row("b1", taskmaster_left=True, **question("q1")), row("c1", **question("q2")), other]
    frames = {
        "off": frame(calm, {**ON, "on": False}), "on": frame(calm, ON), "asks": frame(asking, ON),
        "deciding": frame([row("a1"), row("b1", **question("q1")), row("c1", **question("q2")), other], {**ON, "deciding": "c1"}),
        "mate_asks": frame([row("a1"), row("b1", state="working"), row("m1", depth=1, **question("q1")), row("c1"), other], ON),
        "mate_deciding": frame([row("a1", **question("q1")), row("b1", state="working"), row("m1", depth=1, **question("q2")),
                                row("c1"), other], {**ON, "deciding": "m1"}),
        "mate_left": frame([row("a1"), row("b1", taskmaster_left=True), row("m1", depth=1, taskmaster_left=True, **question("q1")),
                            row("c1"), other], ON),
        "nobody": frame([], ON), "again": frame(calm, ON)}
    seen, _ = drive(probe_path, tmp_path, seats(frames, mark), 0, payload=frame([row("a1")], ON))
    assert {name: at["on"] for name, at in seen.items()} == {
        "off": None, "on": "a1", "asks": "c1", "deciding": "c1", "mate_asks": "b1", "mate_deciding": "b1", "mate_left": "a1",
        "nobody": None, "again": "a1"}
    assert {name: at["under"] for name, at in seen.items() if at["on"]} == {
        "on": True, "asks": True, "deciding": True, "mate_asks": True, "mate_deciding": True, "mate_left": True, "again": True}
    # Its place depends on the card; the list's does not, and gives only what the first card lacks over it.
    [moved] = {on - off for on, off in zip(seen["on"]["tops"], seen["off"]["tops"], strict=True)}
    assert moved == {"groups": 3, "corner": 19}[mark] and seen["on"]["room"] == 0
    assert {seen[name]["tops"][0] for name in ("on", "asks", "deciding", "again")} == {seen["on"]["tops"][0]}


def test_the_option_it_chose_lights_up_under_the_figure_and_its_ring_outlasts_the_question(probe_path, tmp_path):
    """The pointer rests on another option of the card all the while."""
    def chosen(**choice):
        return {**ON, "choice": {"session": "b1", "question": "q1", "pick": 2, **choice}}

    asking = [row("a1", state="working"), row("b1", **question("q1"))]
    frames = {"asks": frame(asking, ON), "choosing": frame(asking, chosen(typed=False)), "taken_back": frame(asking, ON),
              "again": frame(asking, chosen(typed=False)), "typed": frame(asking, chosen(typed=True)),
              "closed": frame([row("a1", state="working"), row("b1", state="working")], ON)}
    seen, _ = drive(probe_path, tmp_path, """
    const seen = {};
    const read = () => {
      const card = q('#groups li.line.card[data-key="b1"]'), figure = q("#tm-watch .tm-figure");
      const feet = figure.getBoundingClientRect().bottom - 5;
      const on = [...document.querySelectorAll("#groups li.line.card, #groups .answer")]
        .find(el => Math.abs(el.getBoundingClientRect().top - feet) < 1.5);
      return {options: [...card.querySelectorAll(".answer")].map(el => [el.className, el.disabled]),
              on: on?.dataset.key ?? on?.className ?? null};
    };
    const show = async (name, snapshot) => {
      LATEST = snapshot;
      render(LATEST, true);
      for (const motion of q("#tm-watch .tm-figure").getAnimations()) motion.finish();
      seen[name] = read();
    };
    for (const [name, snapshot] of Object.entries(FRAMES)) {
      await show(name, snapshot);
      const box = q("#groups .answer")?.getBoundingClientRect();
      if (box) lastPointer = {x: box.left + 9, y: box.top + 9, at: performance.now()};
    }
    await pause(700);
    for (const motion of q("#tm-watch .tm-figure").getAnimations()) motion.finish();
    seen.after = read();
    post(JSON.stringify({seen, moves: MOTION.matches}));
    """.replace("FRAMES", json.dumps(frames)), 0, payload=frame([row("a1")], ON))
    moves, seen = seen["moves"], seen["seen"]
    plain = {"options": [["answer", False], ["answer", False]], "on": "b1"}
    lit = {"options": [["answer", False], ["answer choosing", False]], "on": "answer choosing" if moves else "b1"}
    solid = {"options": [["answer", True], ["answer picked chosen", True]], "on": "answer picked chosen" if moves else "b1"}
    gone = {"options": [], "on": "a1"}
    assert seen == {"asks": plain, "choosing": lit, "taken_back": plain, "again": lit, "typed": solid,
                    "closed": solid if moves else gone, "after": gone}


@pytest.mark.parametrize("was_on", [True, False])
def test_a_list_held_by_the_pointer_shows_the_choice_and_moves_no_card(probe_path, tmp_path, was_on):
    """The pointer rests on another card's question, then moves over the list, while a card comes in above. The taskmaster
    can come on in the meantime, and its figure takes room over the first card."""
    def chosen(typed):
        return {**ON, "choice": {"session": "b1", "question": "q1", "pick": 2, "typed": typed}}

    before = [row("a1", state="working"), row("b1", **question("q1")), row("c1", **question("q9"))]
    after = [row("n1", state="working"), *before]
    closed = [row("n1", state="working"), row("a1", state="working"), row("b1", state="working"), before[2]]
    seen, _ = drive(probe_path, tmp_path, """
    const seen = {};
    const over = type => q('#groups li.line.card[data-key="c1"] .answer').dispatchEvent(
      new MouseEvent(type, {bubbles: true, clientX: at.x, clientY: at.y}));
    const show = (name, snapshot) => {
      LATEST = snapshot;
      render(LATEST, true);
      const cards = [...document.querySelectorAll("#groups li.line.card")];
      const options = key => [...document.querySelectorAll(`#groups li.line.card[data-key="${key}"] .answer`)].map(el => el.className);
      seen[name] = {cards: cards.map(card => card.dataset.key), tops: cards.map(card => card.offsetTop), b1: options("b1"), c1: options("c1")};
    };
    show("asks", FRAMES.asks);
    const box = q('#groups li.line.card[data-key="c1"] .answer').getBoundingClientRect();
    const at = {x: box.left + 9, y: box.top + 9};
    over("mouseover");
    show("resting", FRAMES.choosing);
    over("mousemove");
    show("moving", FRAMES.typed);
    show("answered", FRAMES.closed);
    show("another", FRAMES.another);
    lastPointer = null;
    listHoldUntil = 0;
    show("let_go", FRAMES.closed);
    show("late", FRAMES.late);
    show("next", FRAMES.asks);
    post(JSON.stringify(seen));
    """.replace("FRAMES", json.dumps({
        "asks": frame(before, {**ON, "on": was_on}), "choosing": frame(after, chosen(False)), "typed": frame(after, chosen(True)),
        "closed": frame(closed, ON), "late": frame(closed, chosen(True)),
        "another": frame(closed, {**ON, "choice": {"session": "c1", "question": "q9", "pick": 1, "typed": False}})})), 0,
        payload=frame([row("a1")], ON))
    held = {name: seen[name].pop("tops") for name in ("asks", "resting", "moving", "answered", "another")}
    assert held == dict.fromkeys(held, held["asks"])
    for name in ("let_go", "late", "next"):
        seen[name].pop("tops")
    drawn, all_four = ["a1", "b1", "c1"], ["n1", "a1", "b1", "c1"]
    plain, solid = ["answer", "answer"], ["answer", "answer picked chosen"]
    assert seen == {"asks": {"cards": drawn, "b1": plain, "c1": plain},
                    "resting": {"cards": drawn, "b1": ["answer", "answer choosing"], "c1": plain},
                    "moving": {"cards": drawn, "b1": solid, "c1": plain},
                    "answered": {"cards": drawn, "b1": solid, "c1": plain},
                    "another": {"cards": drawn, "b1": solid, "c1": ["answer choosing", "answer"]},
                    "let_go": {"cards": all_four, "b1": [], "c1": plain}, "late": {"cards": all_four, "b1": [], "c1": plain},
                    "next": {"cards": drawn, "b1": plain, "c1": plain}}


def test_a_choice_whose_question_the_held_list_does_not_draw_rings_once_the_list_lets_go(probe_path, tmp_path):
    working = [row("b1", state="working"), row("c1", **question("q9"))]
    asking = [row("b1", **question("q1")), working[1]]
    typed = {**ON, "choice": {"session": "b1", "question": "q1", "pick": 2, "typed": True}}
    seen, _ = drive(probe_path, tmp_path, """
    const seen = {moves: MOTION.matches};
    const show = (name, snapshot) => {
      LATEST = snapshot;
      render(LATEST, true);
      seen[name] = [...document.querySelectorAll('#groups li.line.card[data-key="b1"] .answer')].map(el => el.className);
    };
    show("works", FRAMES.working);
    const option = q('#groups li.line.card[data-key="c1"] .answer'), box = option.getBoundingClientRect();
    option.dispatchEvent(new MouseEvent("mouseover", {bubbles: true, clientX: box.left + 9, clientY: box.top + 9}));
    show("held", FRAMES.typed);
    lastPointer = null;
    show("let_go", FRAMES.typed);
    show("closed", FRAMES.working);
    post(JSON.stringify(seen));
    """.replace("FRAMES", json.dumps({"working": frame(working, ON), "typed": frame(asking, typed)})), 0,
        payload=frame([row("a1")], ON))
    solid = ["answer", "answer picked chosen"]
    assert seen == {"moves": seen["moves"], "works": [], "held": [], "let_go": solid, "closed": solid if seen["moves"] else []}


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
