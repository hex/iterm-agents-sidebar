# ABOUTME: Guards what a card does with an answer its button posted: one click in flight, its buttons disabled until the
# ABOUTME: daemon replies, and the reply's status, code and step, never its words, settle what the card offers next.
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from page_source import function  # noqa: E402

PAGE = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")
CONSTS = re.findall(r"^const (?:answering|cardTicks|TICKED_ON_CARD|GATE_YES_KEY) = .*;$", PAGE, re.M)

#: A card's surroundings: nodes that keep their children, classes and click handlers, the refusal lines and the counts
#: the card keeps, a render that counts its calls, and a fetch that records each post and answers it when the test
#: says: reply(status, body) answers the oldest post still waiting, fail(message) fails it.
STAGE = """
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.classes = []; this.textContent = ""; this.disabled = false;
                     this.classList = {add: name => this.classes.push(name)}; }
  append(...kids) { this.children.push(...kids); }
  setAttribute() {}
  closest() { return null; }
  text() { return [this.textContent, ...this.children.map(c => c.text())].filter(Boolean).join(" "); }
  buttons() { return [...(this.tag === "button" ? [this] : []), ...this.children.flatMap(c => c.buttons())]; }
}
const document = {createElement: tag => new Node(tag)};
const TOKEN = "t0k";
const REFUSAL_SHOWN_MS = 4000;
const refusedPrompts = new Map();
const pickedAnswers = new Map();
let renders = 0;
const render = () => { renders += 1; };
let LATEST = {groups: []};
const posted = [];
const waiting = [];
// A refusal line's repaint once it is due is not waited for.
const setTimeout = (fn, ms) => ms > 1000 ? 0 : globalThis.setTimeout(fn, ms);
const fetch = (url, init) => {
  posted.push([url, init.method, JSON.parse(init.body)]);
  return new Promise((resolve, reject) => waiting.push({resolve, reject}));
};
const settled = () => new Promise(r => setTimeout(r, 0));
const reply = async (status, body) => {
  waiting.shift().resolve({status, ok: status === 200, json: async () => body});
  await settled();
};
const fail = async message => { waiting.shift().reject(new TypeError(message)); await settled(); };
//: The card under `row` as the page draws it now -> {asks, buttons: [{label, disabled, picked}], line}.
const card = row => {
  const asked = cardQuestion(row);
  const rows = row.question.tool ? gateRows(row) : answerRows(row);
  return {asks: asked.question, buttons: rows.buttons().map(b => ({label: b.text(), disabled: b.disabled,
                                                                    picked: b.classes.includes("picked")})),
          line: refusedPrompts.has(row.session_id) ? refusedPrompts.get(row.session_id).text : null};
};
//: A click on the card's button with this label, as drawn now.
const click = (row, label) => {
  const button = (row.question.tool ? gateRows(row) : answerRows(row)).buttons().find(b => b.text() === label);
  button._on.click({}, button);
};
"""
FUNCTIONS = ("act", "prompt", "settleAnswer", "questionOf", "forgetQuestionsGone", "cardQuestion", "answerParts", "on", "cardSettled",
             "choiceFor", "answerRows", "tickRows", "gateRows", "refusalLine", "statusLine")


def run(body):
    """Runs body, an async function's statements, under node beside page.html's card code -> what it logs, parsed."""
    script = "\n".join([STAGE, *CONSTS, *(function(PAGE, name) for name in FUNCTIONS),
                        f"(async () => {{ {body} }})().catch(e => {{ console.error(e); process.exit(1); }});"])
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


#: A pick-one question, and a set of two, as the daemon's frame draws them.
ONE = {"session_id": "s1", "provider": "claude", "state": "blocked",
       "question": {"question": "Which icon?", "options": ["Round", "Square"], "multi": False, "more": 0}}
SET = {"session_id": "s1", "provider": "claude", "state": "blocked",
       "question": {"question": "Pick a colour", "options": ["Red", "Blue"], "multi": False, "more": 1,
                    "set": [{"question": "Pick a colour", "options": ["Red", "Blue"], "multi": False},
                            {"question": "Pick a size", "options": ["Small", "Large"], "multi": False}]}}


def test_a_second_click_while_the_first_is_in_flight_posts_nothing():
    """The card's buttons stay disabled, a set's next step unoffered, until the daemon answers the click."""
    assert run(f"""
        const row = {json.dumps(SET)};
        click(row, "1 Red");
        const inFlight = card(row);
        click(row, "2 Blue");
        await reply(200, {{ok: true}});
        const after = card(row);
        console.log(JSON.stringify([posted.map(([, , body]) => JSON.parse(body.text)), inFlight, after]));
    """) == [[{"pick": 1, "question": "Pick a colour", "step": 0}],
             {"asks": "Pick a colour", "buttons": [{"label": "1 Red", "disabled": True, "picked": False},
                                                   {"label": "2 Blue", "disabled": True, "picked": False}],
              "line": None},
             {"asks": "Pick a size", "buttons": [{"label": "1 Small", "disabled": False, "picked": False},
                                                 {"label": "2 Large", "disabled": False, "picked": False}],
              "line": None}]


SPENT = [{"label": "1 Round", "disabled": True, "picked": False}, {"label": "2 Square", "disabled": True, "picked": True}]
LIVE = [{"label": "1 Round", "disabled": False, "picked": False}, {"label": "2 Square", "disabled": False, "picked": False}]


@pytest.mark.parametrize("settle, buttons, line", [
    ("reply(200, {ok: true})", SPENT, None),
    ('reply(409, {error: "another question stands now", code: "replaced", typed: 0})', LIVE,
     "not answered: another question stands now"),
    ('reply(409, {error: "no key was typed: iTerm2 answered SESSION_NOT_FOUND", code: "iterm2_refused", typed: 0})',
     LIVE, "not answered: no key was typed: iTerm2 answered SESSION_NOT_FOUND"),
    ('reply(409, {error: "already answered from the card", code: "answered", typed: 0})',
     [dict(button, picked=False) for button in SPENT], "not answered: already answered from the card"),
    ('reply(409, {error: "only 1 of 2 keys were typed: iTerm2 answered SESSION_NOT_FOUND", code: "iterm2_refused", '
     'typed: 1})', SPENT, "not answered: only 1 of 2 keys were typed: iTerm2 answered SESSION_NOT_FOUND"),
    ('reply(503, {error: "phone access changed"})', SPENT, "answer unconfirmed: phone access changed"),
    ('reply(504, {error: "the answer was still being typed after 5 s"})', SPENT,
     "answer unconfirmed: the answer was still being typed after 5 s"),
    ('reply(500, {error: "typing the answer failed: iTerm2 closed the connection; look at the pane"})', SPENT,
     "answer unconfirmed: typing the answer failed: iTerm2 closed the connection; look at the pane"),
    ('fail("Load failed")', SPENT, "answer unconfirmed: Load failed; look at the pane"),
], ids=["landed", "refused", "iTerm2 refused the first key", "answered elsewhere", "some keys typed", "503", "504",
        "500", "fetch failed"])
def test_each_reply_leaves_the_card_spent_or_offers_the_question_again(settle, buttons, line):
    assert run(f"""
        const row = {json.dumps(ONE)};
        click(row, "2 Square");
        await {settle};
        console.log(JSON.stringify(card(row)));
    """) == {"asks": "Which icon?", "buttons": buttons, "line": line}


def second_client(reply_body):
    """Card B on SET clicks step 0 after another client moved the set on, and the daemon refuses it -> what B's
    card asks now and whether its buttons are disabled."""
    return run(f"""
        const row = {json.dumps(SET)};
        click(row, "1 Red");
        await reply(409, {json.dumps(reply_body)});
        const now = card(row);
        console.log(JSON.stringify([now.asks, now.buttons.map(b => b.disabled)]));
    """)


def test_a_step_another_client_answered_moves_the_card_to_the_step_the_daemon_waits_on():
    assert second_client({"error": "wrong step: the set waits on step 1", "code": "wrong_step", "typed": 0,
                          "step": 1}) == ["Pick a size", [False, False]]


def test_a_set_another_client_answered_whole_keeps_the_card_spent():
    assert second_client({"error": "already answered from the card", "code": "answered", "typed": 0}) == [
        "Ready to submit your answers?", [True]]


#: The question the session asks once ONE closed, with its own refusal line up.
NEXT = dict(ONE, question={"question": "Which colour?", "options": ["Red", "Blue"], "multi": False, "more": 0})


@pytest.mark.parametrize("late", [
    'reply(409, {error: "another question stands now", code: "replaced", typed: 0})',
    'reply(409, {error: "only 1 of 2 keys were typed: iTerm2 answered SESSION_NOT_FOUND", code: "iterm2_refused", '
    'typed: 1})',
    'reply(504, {error: "the answer was still being typed after 5 s"})',
    'fail("Load failed")',
], ids=["refused", "some keys typed", "504", "fetch failed"])
def test_a_reply_after_its_question_closed_leaves_the_next_question_and_the_same_words_asked_again_alone(late):
    """The question closed while the click was in flight: its late reply settles nothing and says nothing."""
    assert run(f"""
        const row = {json.dumps(ONE)};
        const next = {json.dumps(NEXT)};
        click(row, "2 Square");
        forgetQuestionsGone({{session_id: "s1"}});
        refusedPrompts.set("s1", {{text: "not answered: the next question's own", until: Date.now() + 4000}});
        await {late};
        console.log(JSON.stringify([card(next), card(row).buttons]));
    """) == [{"asks": "Which colour?", "line": "not answered: the next question's own",
              "buttons": [{"label": "1 Red", "disabled": False, "picked": False},
                          {"label": "2 Blue", "disabled": False, "picked": False}]}, LIVE]


def test_a_pick_any_questions_submit_posts_once_and_its_reply_settles_the_card():
    """Ticks typed nothing; Submit posts them once, the card disabled until the daemon answers."""
    ticks = dict(ONE, question={"question": "Which ones?", "options": ["Red", "Blue", "Green"], "multi": True,
                                "more": 0})
    labels = ["1 Red", "2 Blue", "3 Green", "Submit"]
    assert run(f"""
        const row = {json.dumps(ticks)};
        click(row, "1 Red");
        click(row, "3 Green");
        click(row, "Submit");
        const inFlight = card(row).buttons;
        click(row, "Submit");
        await reply(200, {{ok: true}});
        console.log(JSON.stringify([posted.map(([, , body]) => JSON.parse(body.text)), inFlight, card(row).buttons]));
    """) == [[{"pick": [1, 3], "question": "Which ones?"}],
             [{"label": label, "disabled": True, "picked": False} for label in labels],
             [{"label": label, "disabled": True, "picked": label == "Submit"} for label in labels]]


def test_a_sets_pick_any_step_moves_the_card_to_the_next_step_once_its_ticks_land():
    first = {"question": "Pick colours", "options": ["Red", "Blue"], "multi": True}
    ticked = dict(SET, question=dict(SET["question"], question="Pick colours", multi=True,
                                     set=[first, SET["question"]["set"][1]]))
    assert run(f"""
        const row = {json.dumps(ticked)};
        click(row, "2 Blue");
        click(row, "Next");
        const inFlight = card(row).buttons.map(b => b.disabled);
        await reply(200, {{ok: true}});
        const now = card(row);
        console.log(JSON.stringify([posted.map(([, , body]) => JSON.parse(body.text)), inFlight, now.asks,
                                    now.buttons.map(b => b.disabled)]));
    """) == [[{"pick": [2], "question": "Pick colours", "step": 0}], [True, True, True], "Pick a size", [False, False]]


def test_a_permission_prompt_answered_from_its_card_stays_spent_on_the_button_clicked():
    gate = {"session_id": "s1", "provider": "claude", "state": "blocked",
            "question": {"question": "Run ls?", "tool": "Bash", "id": "toolu_01"}}
    assert run(f"""
        const row = {json.dumps(gate)};
        click(row, "1 Yes");
        await reply(200, {{ok: true}});
        console.log(JSON.stringify(card(row).buttons));
    """) == [{"label": "1 Yes", "disabled": True, "picked": True}, {"label": "esc No", "disabled": True, "picked": False}]


@pytest.mark.parametrize("action", ['click(row, "1 Round")', 'act("s1", "send", "\\n")', 'prompt("s1", "hello")'])
@pytest.mark.parametrize("status, result", [
    (200, "Stashed. Your text comes back after your next message."),
    (409, "nothing to stash"),
])
def test_only_a_draft_offers_stash_and_it_never_replays_the_click(action, status, result):
    assert run(f"""
        const row = {json.dumps(ONE)};
        const buttons = () => refusalLine("s1").buttons();
        {action};
        await reply(409, {{code: "remote_pane", error: "held", typed: 0}});
        const other = buttons().length;
        {action};
        await reply(409, {{code: "draft", error: "held", typed: 0}});
        const [stash] = buttons();
        stash._on.click({{stopPropagation() {{}}}}, stash);
        const pending = buttons()[0].disabled;
        await reply({status}, {status} === 200 ? {{ok: true}} : {{error: "nothing to stash"}});
        console.log(JSON.stringify([other, stash.text(), pending, posted.slice(2), buttons().length, card(row)]));
    """) == [0, "Stash", True, [["/action?token=t0k", "POST", {"session_id": "s1", "verb": "stash"}]],
             0, {"asks": "Which icon?", "buttons": LIVE, "line": result}]


@pytest.mark.parametrize("action, prefix, question_bound", [
    ('click(row, "1 Round")', "not answered", True),
    ('act("s1", "send", "\\n")', "not answered", False),
    ('prompt("s1", "hello")', "not sent", False),
])
def test_stash_outlives_the_timer_but_not_its_question_or_state(action, prefix, question_bound):
    line = f"{prefix}: held Stash"
    assert run(f"""
        const row = {json.dumps(ONE)};
        const draw = current => {{
            forgetQuestionsGone(current);
            return refusalLine("s1")?.text() ?? null;
        }};
        const offer = async () => {{
            {action};
            await reply(409, {{code: "draft", error: "held", typed: 0}});
            draw(row);
        }};
        let now = Date.now();
        Date.now = () => now;
        await offer();
        now += REFUSAL_SHOWN_MS + 1;
        const later = draw(row);
        const changed = draw({json.dumps(NEXT)});
        await offer();
        const idle = draw({{...row, state: "idle"}});
        console.log(JSON.stringify([later, changed, idle]));
    """) == [line, None if question_bound else line, None]


@pytest.mark.parametrize("settle, line", [
    ('reply(409, {error: "Claude Code holds this until its prompt\'s unsent text is sent", code: "draft", typed: 0})',
     "not answered: Claude Code holds this until its prompt's unsent text is sent"),
    ('reply(504, {error: "the answer was still being typed after 5 s"})',
     "answer unconfirmed: the answer was still being typed after 5 s"),
    ('reply(500, {error: "typing the answer failed: iTerm2 closed the connection; look at the pane"})',
     "answer unconfirmed: typing the answer failed: iTerm2 closed the connection; look at the pane"),
    ("reply(200, {ok: true})", None),
], ids=["refused", "504", "500", "typed"])
def test_keys_sent_from_a_card_say_why_the_daemon_typed_none_or_that_they_may_be_in_the_pane(settle, line):
    """Cmd+Enter on a card: its newline has no click, so its reply settles no button and only says what went wrong."""
    assert run(f"""
        const row = {json.dumps(ONE)};
        act("s1", "send", "\\n");
        await {settle};
        console.log(JSON.stringify([posted.map(([, , body]) => body), card(row)]));
    """) == [[{"session_id": "s1", "verb": "send", "text": "\n"}],
             {"asks": "Which icon?", "buttons": LIVE, "line": line}]


@pytest.mark.parametrize("settle, line", [
    ('reply(409, {error: "the agent has exited"})', "not sent: the agent has exited"),
    ('reply(504, {error: "the prompt was still being typed after 5 s"})',
     "prompt unconfirmed: the prompt was still being typed after 5 s"),
    ('reply(500, {error: "typing the prompt failed: iTerm2 closed the connection; look at the pane"})',
     "prompt unconfirmed: typing the prompt failed: iTerm2 closed the connection; look at the pane"),
    ('reply(409, {error: "the session\'s mod did not say", code: "unanswered", typed: 2})',
     "prompt unconfirmed: the session's mod did not say"),
    ('reply(409, {error: "only 1 of 2 keys were typed", code: "iterm2_refused", typed: 1})',
     "not sent: only 1 of 2 keys were typed"),
], ids=["refused", "504", "500", "no verdict", "cut short"])
def test_a_prompt_that_may_be_in_the_pane_never_reads_as_not_sent(settle, line):
    """The daemon goes on typing past a 504, and a 500 may come after the first keys: a card that said "not sent" would
    have you send the command twice."""
    assert run(f"""
        const row = {json.dumps(ONE)};
        console.log = () => {{}};
        const sent = prompt("s1", "/compact\\n");
        await {settle};
        process.stdout.write(JSON.stringify([await sent, card(row).line]));
    """) == [False, line]


@pytest.mark.parametrize("verb", ["focus", "close"])
def test_another_verb_adds_no_line_whatever_its_reply(verb):
    assert run(f"""
        act("s1", {json.dumps(verb)});
        await reply(400, {{error: "unknown verb"}});
        console.log(JSON.stringify([posted.length, [...refusedPrompts]]));
    """) == [1, []]
