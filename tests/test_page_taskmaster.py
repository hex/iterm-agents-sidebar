# ABOUTME: Checks what the page shows of the taskmaster: the footer's switch and its three states, the card's line with
# ABOUTME: each answer and its Go back, the menu item that keeps a folder's questions. Runs page.html's code under Node.
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from page_source import function  # noqa: E402

PAGE = (ROOT / "page.html").read_text(encoding="utf-8")
#: Two answers in one set and one alone, in words an agent or a model could write.
ANSWERS = [
    {"id": "toolu_01", "at": 1798372800, "reason": "The tests passed on <b>this</b> code.",
     "questions": [{"question": "Merge <img src=x onerror=alert(1)> now?", "option": "Merge (Recommended)", "sure": 86},
                   {"question": "Keep the branch?", "option": "Keep it", "sure": 91}]},
    {"id": "repl_02", "at": 1798373400, "reason": "It can be undone.",
     "questions": [{"question": "Which name?", "option": "alpha (recommended)", "sure": 88}]},
]
SETTING_ROWS = re.search(r"\nconst SETTING_ROWS = \[\n.*?\n\];\n", PAGE, re.S).group(0)

#: Nodes that keep their children, text and attributes, an icon that says which one it is, and a daemon that records
#: each request and answers with the next of `replies`.
DOM = """
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.attrs = {}; this.className = "";
                     this.textContent = ""; this.title = ""; this.id = ""; this.disabled = false; this.hidden = false; this.listeners = {};
                     this.style = {setProperty() {}};
                     this.classList = {add: (...names) => { this.className = [this.className, ...names].filter(Boolean).join(" "); },
                                       toggle: (name, on) => { this[name] = on; }}; }
  get firstChild() { return this.children[0]; }
  get lastChild() { return this.children[this.children.length - 1]; }
  querySelector(selector) { return all(this).find(n => n !== this && selector.split(", ").includes(n.tag)) ?? new Node("none"); }
  append(...kids) { this.children.push(...kids); }
  replaceChildren(...kids) { this.children = kids; }
  setAttribute(name, value) { this.attrs[name] = value; }
  addEventListener(kind, fn) { this.listeners[kind] = fn; if (kind === "click") this.click = () => fn({stopPropagation() {}}); }
}
const byId = {};
const document = {createElement: tag => new Node(tag), getElementById: id => byId[id] ||= new Node(id)};
function metaIcon(kind) { return Object.assign(new Node("svg"), {className: "mi", icon: kind}); }
const dump = n => typeof n === "string" ? n : {
  tag: n.tag, ...(n.className && {class: n.className}), ...(n.icon && {icon: n.icon}), ...(n.id && {id: n.id}),
  ...(n.textContent && {text: n.textContent}), ...(n.title && {title: n.title}), ...(n.disabled && {disabled: true}),
  ...(Object.keys(n.dataset).length && {data: n.dataset}), ...(Object.keys(n.attrs).length && {attrs: n.attrs}),
  ...(n.children.length && {kids: n.children.map(dump)})};
const all = n => typeof n === "string" ? [] : [n, ...n.children.flatMap(all)];
const TOKEN = "t0k";
const REFUSAL_SHOWN_MS = 4000;
const refusedPrompts = new Map();
let LATEST = {groups: []};
let SETTINGS = {};
const requests = [], replies = [], painted = [];
const render = (...args) => painted.push(args);
const answer = (status, body) => replies.push({ok: status < 400, status, json: async () => body});
const fetch = async (url, options = {}) => {
  requests.push([options.method || "GET", url, options.body ? JSON.parse(options.body) : null]);
  if (!replies.length) throw new TypeError("Load failed");
  return replies.shift();
};
const settled = () => new Promise(resolve => setTimeout(resolve, 5));
const logged = [];
console.log = (...args) => logged.push(args.map(String));
"""


def run(names, body, state=""):
    """Runs `body` under Node after `state`, the page's own variables, and its functions `names` -> what it puts in out."""
    script = "\n".join([DOM, state, *(function(PAGE, name) for name in names), "const out = [];",
                        "(async () => {", body, "process.stdout.write(JSON.stringify(out)); process.exit(0); })();"])
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=30)
    assert result.stderr == ""
    return json.loads(result.stdout)


def test_the_footers_icon_takes_its_state_from_the_frame_and_stays_grey_until_one_says():
    assert run(["paintTaskmaster"], """
const rows = [{name: "AGENTS", rows: [{session_id: "p1", label: "alpha"}]}];
for (const taskmaster of [undefined, {on: false, wait: 10, deciding: null}, {on: true, wait: 10, deciding: null},
                          {on: true, wait: 0, deciding: null}, {on: true, wait: 45, deciding: "p1"}, {on: false, wait: 10, deciding: "p1"}]) {
  LATEST = {groups: rows, taskmaster};
  paintTaskmaster();
  const {dataset, attrs, disabled} = byId.taskmaster;
  out.push([dataset.state, attrs["aria-checked"], disabled, dataset.tip]);
}
""") == [
        ["off", "false", True, "Taskmaster: no word from the daemon yet"],
        ["off", "false", False, "Taskmaster off. Right-click for what it did."],
        ["on", "true", False, "Taskmaster on: while you're away, answers a question that has waited 10 minutes. Right-click for what it did."],
        ["on", "true", False, "Taskmaster on: answers a question at once, also while you're at the Mac. Right-click for what it did."],
        ["deciding", "true", False, "Taskmaster on: deciding on a question from alpha. Right-click for what it did."],
        ["off", "false", False, "Taskmaster off. Right-click for what it did."],
    ]


def test_a_click_saves_the_opposite_of_the_frame_and_a_refused_save_says_why_beside_the_version():
    assert run(["switchTaskmaster", "push", "adoptSettings", "followSettings", "syncSettings", "paintVersion"], """
for (const [on, status, body] of [[false, 200, {taskmaster: true}], [true, 500, {error: "could not save settings"}],
                                  [true, 200, {taskmaster: false}]]) {
  LATEST = {groups: [], version: "2027.1.1", taskmaster: {on, wait: 10, deciding: null}};
  answer(status, body);
  if (status !== 200) answer(200, {taskmaster: on});
  switchTaskmaster();
  await settled();
  out.push([requests.splice(0), SETTINGS.taskmaster, byId.release.children.map(part => part.textContent ?? part), logged.splice(0)]);
}
""", """
const applyScale = () => {}, SETTING_SYNC = [], tiny = false;
let settingsSaves = 0, settingsAnswered = 0, settingsRevSeen;
let settingsNotice = "", releaseShown = null, releaseState = null, barRefusal = null;
""") == [
        [[["POST", "/settings?token=t0k", {"taskmaster": True}]], True, ["2027.1.1"], []],
        [[["POST", "/settings?token=t0k", {"taskmaster": False}], ["GET", "/settings?token=t0k", None]], True,
         ["2027.1.1", " · ", "taskmaster not switched: could not save settings"],
         [["sidebar: settings save failed", "could not save settings"]]],
        [[["POST", "/settings?token=t0k", {"taskmaster": False}]], False, ["2027.1.1"], []],
    ]


def test_the_settings_card_says_what_the_taskmaster_does_and_folds_its_options_while_it_is_off():
    assert run(["settingCard", "settingKids", "settingSwitch", "settingRow", "wordsRow", "settingOn", "settingsBody", "syncSettings"], """
SETTINGS = {taskmaster: false, taskmaster_model: "opus", taskmaster_sureness: 80, taskmaster_wait: 10, taskmaster_prompt: ""};
settingsBody();
const card = all(byId.settings).find(n => n.className === "set-card" && n.children[0].children[0].textContent === "Taskmaster");
const master = all(card).find(n => n.attrs.role === "switch"), note = all(card).find(n => n.id === master.attrs["aria-describedby"]);
const kids = all(card).find(n => n.className === "set-kids"), rows = all(kids).filter(n => n.className.startsWith("set child"));
const words = rows.pop();
out.push(note.textContent, [master.attrs["aria-label"], master.attrs["aria-checked"], kids.off]);
for (const row of rows) {
  const slider = all(row).find(n => n.type === "range"), value = all(row).find(n => n.className === "val");
  const stops = all(row).find(n => n.className === "stops");
  out.push([row.children[0].textContent, slider ? [value.textContent, stops.children.map(stop => stop.textContent)]
    : all(row).find(n => n.tag === "select").children.map(option => [option.value, option.text])]);
}
out.push(words.children[0].children.map(n => n.textContent));
SETTINGS.taskmaster = true;
syncSettings();
out.push([master.attrs["aria-checked"], kids.off]);
""", SETTING_ROWS + """
let SETTING_SYNC = [], settingsNotice = "", promptDraft = null;
const CLOSE_MARK = "";
const Option = function (text, value) { return Object.assign(new Node("option"), {text, value}); };
const settingFoldOpen = () => true, phoneRow = () => new Node("label"), repositoryCard = phoneRow, uninstallRow = phoneRow;
const terminalBackgroundNote = () => {}, tabStatusNote = terminalBackgroundNote;
""") == [
        "While you are away, a model picks the recommended option for a question that has waited. On Instant it "
        "answers at once, also while you are at the Mac. Before each answer, the panel saves a snapshot in the "
        "project's git repository.",
        ["Taskmaster", "false", True],
        ["Model", [["opus", "Opus"], ["fable", "Fable"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]]],
        ["How sure it must be", ["80%", ["60", "65", "70", "75", "80", "85", "90", "95"]]],
        ["How long a question waits first", ["10 min", ["Instant", "5m", "10m", "15m", "30m", "1h", "2h"]]],
        ["Extra prompt", "Add", "Your own words, read before every answer"],
        ["true", False],
    ]


def test_only_save_saves_the_extra_prompt_and_a_save_that_fails_keeps_the_text_in_the_box():
    """Half a sentence can allow what the whole one does not, and a refused text would be typed again from memory."""
    assert run(["wordsRow", "push", "adoptSettings", "followSettings", "syncSettings"], """
SETTINGS = {taskmaster: true, taskmaster_prompt: "Ask me.\\nPrefer the smaller change."};
const row = wordsRow(SETTING_ROWS.find(row => row.k === "taskmaster_prompt"), "child");
syncSettings();
const [shut, box] = row.children, area = all(box).find(n => n.tag === "textarea");
const [cancel, save] = all(box).filter(n => n.tag === "button"), count = all(box).find(n => n.className === "words-count");
const said = () => [box.hidden, shut.children[2].textContent, area.value, count.textContent, save.disabled, requests.splice(0).map(sent => sent[2])];
const type = text => { area.value = text; area.listeners.input(); };
shut.click();
out.push(said());
type("  You may push");
syncSettings();
out.push(said());
type("x".repeat(2001));
out.push(said().slice(3));
type("  You may push feature branches. \\n");
answer(500, {error: "could not save settings"});
answer(200, {taskmaster: true, taskmaster_prompt: "Ask me."});
save.click();
await settled();
out.push(said());
save.click();
await settled();
out.push(said());
// Another row's save, taken while this refusal waits for its reload.
answer(500, {error: "could not save settings"});
answer(200, {taskmaster: false, taskmaster_prompt: "Ask me."});
answer(200, {taskmaster: false, taskmaster_prompt: "Ask me."});
save.click();
push({taskmaster: false});
await settled();
out.push(said());
answer(200, {taskmaster: true, taskmaster_prompt: "You may push feature branches."});
save.click();
await settled();
out.push([box.hidden, shut.children[2].textContent, requests.splice(0).map(sent => sent[2])]);
shut.click(); type("gone"); cancel.click();
out.push([box.hidden, SETTINGS.taskmaster_prompt, requests.length]);
""", SETTING_ROWS + """
const applyScale = () => {}, SETTING_SYNC = [], paintTaskmaster = () => {};
Node.prototype.focus = Node.prototype.scrollIntoView = () => {};
let settingsSaves = 0, settingsAnswered = 0, settingsRevSeen, settingsNotice = "", promptDraft = null;
""") == [
        [False, "Ask me. Prefer the smaller change.", "Ask me.\nPrefer the smaller change.", "34 of 2,000", True, []],
        [False, "Ask me. Prefer the smaller change.", "  You may push", "12 of 2,000", False, []],
        ["2,001 of 2,000", True, []],
        [False, "Ask me.", "  You may push feature branches. \n", "Not saved: could not save settings", False,
         [{"taskmaster_prompt": "You may push feature branches."}, None]],
        [False, "Ask me.", "  You may push feature branches. \n", "Not saved: the panel did not answer", False,
         [{"taskmaster_prompt": "You may push feature branches."}]],
        [False, "Ask me.", "  You may push feature branches. \n", "Not saved: could not save settings", False,
         [{"taskmaster_prompt": "You may push feature branches."}, {"taskmaster": False}, None]],
        [True, "You may push feature branches.", [{"taskmaster_prompt": "You may push feature branches."}]],
        [True, "You may push feature branches.", 0],
    ]


def test_a_slider_says_what_it_is_moved_to_and_saves_it_once_it_is_let_go():
    assert run(["settingRow"], """
SETTINGS = {taskmaster: true, taskmaster_wait: 10, volume: 0.4, low_disk_threshold: 30};
const moved = (key, to) => {
  SETTING_SYNC.length = 0;
  const row = settingRow(SETTING_ROWS.find(row => row.k === key), "child");
  SETTING_SYNC.forEach(sync => sync());
  const slider = all(row).find(n => n.type === "range"), value = all(row).find(n => n.className === "val");
  const names = all(row).find(n => ["stops", "ends"].includes(n.className)).children;
  const said = () => [value.textContent, slider.attrs["aria-valuetext"], names.filter(n => n.className === "at").map(n => n.textContent)];
  out.push([slider.value, ...said()]);
  slider.value = String(to);
  slider.listeners.input();
  out.push([...said(), saved.length]);
  slider.listeners.change();
  out.push([names.map(n => n.textContent), saved.splice(0)]);
};
moved("taskmaster_wait", 0);
moved("taskmaster_wait", 5);
moved("volume", 0.35);
moved("low_disk_threshold", 200);
SETTINGS.taskmaster_wait = 45;
moved("taskmaster_wait", 6);
""", SETTING_ROWS + """
let SETTING_SYNC = [];
const saved = [], push = change => saved.push(change), settingOn = () => true;
""") == [
        [2, "10 min", "10 min", ["10m"]], ["Instant", "Instant", ["Instant"], 0],
        [["Instant", "5m", "10m", "15m", "30m", "1h", "2h"], [{"taskmaster_wait": 0}]],
        [2, "10 min", "10 min", ["10m"]], ["1 h", "1 h", ["1h"], 0],
        [["Instant", "5m", "10m", "15m", "30m", "1h", "2h"], [{"taskmaster_wait": 60}]],
        [0.4, "40%", "40%", []], ["35%", "35%", [], 0], [["0%", "100%"], [{"volume": 0.35}]],
        [30, "30 GB", "30 GB", []], ["200 GB", "200 GB", [], 0], [["10 GB", "200 GB"], [{"low_disk_threshold": 200}]],
        # A wait set by hand between two stops keeps its own words until the slider is moved.
        [4, "45 min", "45 min", []], ["2 h", "2 h", ["2h"], 0],
        [["Instant", "5m", "10m", "15m", "30m", "1h", "2h"], [{"taskmaster_wait": 120}]],
    ]


FOLD = "const openTaskmaster = new Set(), goingBack = new Set(), wentBack = new Set(); let backRefused = null;"


def picked(question, option, sure):
    return [{"tag": "p", "class": "tm-ask", "text": question},
            {"tag": "p", "class": "tm-pick", "kids": [{"tag": "span", "text": option},
                                                      {"tag": "span", "class": "tm-sure", "text": sure}]}]


def entry(key, kids, reason, asked):
    return {"tag": "div", "class": "tm-entry", "data": {"childKey": f"taskmaster\n{key}"}, "kids": [
        *kids, {"tag": "p", "class": "tm-why", "text": reason},
        {"tag": "button", "class": "tm-back", "text": "Go back", "attrs": {"aria-label": f"Go back: {asked}"},
         "data": {"tip": "Tells the session you disagree and where its work stood before this answer, and has it ask again"}}]}


def test_the_cards_line_counts_the_questions_and_opens_to_each_answer_as_plain_text():
    """A set of two and one alone are three questions; an open fold keeps a Go back for each answer, not each question."""
    head = {"tag": "button", "class": "shell-sum tm-sum",
            "data": {"childKey": "taskmaster\np1", "tip": "The questions it answered for you since your last prompt here"},
            "kids": [{"tag": "svg", "class": "mi", "icon": "taskmaster"},
                     {"tag": "span", "kids": ["Taskmaster answered ", {"tag": "span", "class": "n", "text": "3"}]},
                     {"tag": "span", "class": "chev", "text": "\u203a"}]}
    said = {"aria-controls": "taskmaster-p1", "aria-label": "Taskmaster answered 3 questions in alpha"}
    assert run(["on", "taskmasterFold", "optionName"], f"""
const row = {{session_id: "p1", label: "alpha", taskmaster: {{answers: {json.dumps(ANSWERS)}}}}};
const closed = new Node("li"), open = new Node("li"), mate = new Node("li");
taskmasterFold(closed, row);
closed.children[0]._on.click();
taskmasterFold(open, row);
taskmasterFold(mate, {{...row, session_id: "p2", label: "bravo", depth: 1, taskmaster: {{answers: row.taskmaster.answers.slice(1)}}}});
out.push(closed.children.map(dump), open.children.map(dump), mate.children[0].children[1].children.map(dump), painted.length);
""", FOLD) == [
        [dict(head, attrs={"aria-expanded": "false", **said})],
        [dict(head, attrs={"aria-expanded": "true", **said}),
         {"tag": "div", "class": "children shell-rows tm-rows", "id": "taskmaster-p1", "kids": [
             entry("toolu_01", picked("Merge <img src=x onerror=alert(1)> now?", "Merge", "86% sure")
                   + picked("Keep the branch?", "Keep it", "91% sure"),
                   "The tests passed on <b>this</b> code.", "Merge <img src=x onerror=alert(1)> now?"),
             entry("repl_02", picked("Which name?", "alpha", "88% sure"), "It can be undone.", "Which name?")]}],
        ["Taskmaster answered ", {"tag": "span", "class": "n", "text": "1"}, " in bravo"],
        1,
    ]


def test_go_back_is_sent_once_and_a_refusal_is_said_on_the_card_and_gives_the_button_back():
    assert run(["on", "taskmasterFold", "optionName", "goBack", "postTaskmaster", "refusalLine", "statusLine"], f"""
const row = {{session_id: "p1", label: "alpha", taskmaster: {{answers: {json.dumps(ANSWERS)}}}}};
openTaskmaster.add("p1");
const drawn = () => {{ const li = new Node("li"); taskmasterFold(li, row); return all(li).filter(n => n.className === "tm-back"); }};
const words = () => [drawn().map(back => [back.textContent, back.disabled]), refusalLine("p1")?.textContent ?? null, requests.splice(0)];
answer(200, {{ok: true}});
const [first] = drawn();
first._on.click(); first._on.click();
out.push(words());
await settled();
out.push(words());
for (const [status, body] of [[409, {{error: "there is unsent text in the prompt box"}}], [503, {{}}], [null]]) {{
  if (status) answer(status, body);
  drawn()[1]._on.click();
  await settled();
  out.push(words());
}}
""", FOLD) == [
        [[["Going back…", True], ["Go back", False]], None,
         [["POST", "/taskmaster?token=t0k", {"op": "go_back", "session": "p1", "id": "toolu_01"}]]],
        [[["Going back…", True], ["Go back", False]], None, []],
        *[[[["Going back…", True], ["Go back", False]], said,
           [["POST", "/taskmaster?token=t0k", {"op": "go_back", "session": "p1", "id": "repl_02"}]]]
          for said in ("not sent: there is unsent text in the prompt box", "unconfirmed: the daemon answered 503",
                       "unconfirmed: Load failed")],
    ]


def test_the_menu_offers_to_leave_a_local_claude_cards_questions_to_you_and_ticks_it_when_set():
    assert run(["menuFor", "projectCommands", "postTaskmaster"], """
const claude = {session_id: "p1", label: "alpha", state: "idle"};
const shown = row => menuFor(row, {name: "AGENTS", rows: [row]}).children.filter(n => n.textContent === "Leave its questions to me")
  .map(n => [n.attrs, n.dataset.tip, n.title, n.children.map(mark => mark.icon)]);
for (const taskmaster of [undefined, {on: false, wait: 10, deciding: null}, {on: true, wait: 10, deciding: null}]) {
  LATEST = {groups: [], taskmaster};
  out.push([claude, {...claude, taskmaster_left: true}, {...claude, provider: "openai"}, {...claude, host: "far"}].map(shown));
}
for (const row of [claude, {...claude, taskmaster_left: true}]) {
  answer(200, {ok: true});
  menuFor(row, {name: "AGENTS", rows: [row]}).children.find(n => n.textContent === "Leave its questions to me").click();
}
await settled();
out.push(requests);
""", """
const DETAILS = {label: "Details", run() {}}, CLOSE = {label: "Close", destructive: true, run() {}}, HOUSEKEEPING = [];
const MENU_COMMANDS_MAX = 6, closeMenu = () => {};
""") == [
        [[], [ticked := [{"role": "menuitemcheckbox", "aria-checked": "true"},
                         "Keeps the taskmaster out of every session in this folder", "", ["check"]]], [], []],
        [[], [ticked], [], []],
        [[[{"role": "menuitemcheckbox", "aria-checked": "false"},
           "Keeps the taskmaster out of every session in this folder", "", []]], [ticked], [], []],
        [["POST", "/taskmaster?token=t0k", {"op": "leave", "session": "p1", "on": True}],
         ["POST", "/taskmaster?token=t0k", {"op": "leave", "session": "p1", "on": False}]],
    ]
