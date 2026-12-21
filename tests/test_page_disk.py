# ABOUTME: The disk chip, its list of paths and the foot's low-disk warning: what each says, and which sessions the foot names.
# ABOUTME: Runs page.html's own functions under node on a small DOM, with literal expected words.
import json
import subprocess
from pathlib import Path

from page_source import function

PAGE = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")
HEAVY = PAGE[PAGE.index("const HEAVY = {"):PAGE.index("\n};\n", PAGE.index("const HEAVY = {")) + 4]

#: Just enough of the DOM for a chip and a section: nodes that keep their children, words, tips and click handler.
DOM = """
class Node {
  constructor(tag) { this.tag = tag; this.nodeType = 1; this.children = []; this.dataset = {}; this.attributes = {};
                     this.textContent = ""; this.title = ""; this.className = ""; }
  append(...kids) { this.children.push(...kids.map(k => typeof k === "string" ? document.createTextNode(k) : k)); }
  setAttribute(name, value) { this.attributes[name] = value; }
  text() { return this.textContent + this.children.map(c => c.text()).join(""); }
  all(tag) { return this.children.flatMap(c => [...(c.tag === tag ? [c] : []), ...c.all(tag)]); }
}
const document = {createElement: tag => new Node(tag), createElementNS: (_, tag) => new Node(tag),
                  createTextNode: text => Object.assign(new Node("#text"), {textContent: text})};
const metaIcon = kind => Object.assign(new Node("svg"), {kind});
const SESSION_COLOURS = {cyan: "c", purple: "p"};
let SETTINGS = {cpu_threshold: 100, memory_threshold: 2, disk_threshold: 5};
let compact = false;
const COMPACT_CONTEXT_ALARM = 85;
const did = [];
const on = (node, kind, fn) => { node[kind] = fn; };
const revealAfterPaint = sid => did.push(["reveal", sid]);
const act = (sid, verb) => did.push([verb, sid]);
const ROW = {usage: {disk: {gb: 3, top: ".git"}}};
"""

WROTE = "Its folders hold 3.0 GB written in the last 24 hours"

#: A card whose space sits in an old conversation's scratchpad and in its project, with 2.0 GB spread thin.
LISTED = {"session_id": "s1", "label": "atlas", "usage": {"disk": {"gb": 6.2, "top": "perf", "rest_gb": 2.0, "paths": [
    {"path": "/private/tmp/base/talk/scratchpad/perf", "where": "/private/tmp/base/talk/scratchpad", "gb": 4.0, "at": 978400},
    {"path": "/Users/jo/src/atlas/.build", "where": "~/src/atlas", "gb": 0.2, "at": 997540}]}}}

FRAME = {"groups": [{"name": "AGENTS", "rows": [
    {"session_id": "s1", "label": "atlas", "colour": "cyan"}, {"session_id": "s2", "label": "harbor"}]}],
    "disk": {"free_gb": 43, "by": [{"session_id": "s1", "gb": 11.0}, {"session_id": "gone", "gb": 10.0},
                                   {"session_id": "s2", "gb": 9.7}]}}


def run(names, body):
    script = "\n".join([DOM, HEAVY, *(function(PAGE, name) for name in names), body])
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=10)
    return json.loads(out.stdout)


def test_each_kind_of_heavy_has_its_own_chip():
    assert run(["explainHeavy", "heavyChip"], """
console.log(JSON.stringify(["cpu", "memory", "disk"].map(kind => heavyChip(kind, ROW)).map(chip =>
  [chip.children[0].kind, chip.text(), chip.dataset.spoken, chip.title, chip.dataset.tip ?? null])));
""") == [
        ["cpu", "CPU", "high CPU", "Its processes are using 100% CPU or more", None],
        ["memory", "Mem", "high memory", "Its processes are using 2 GB of memory or more", None],
        ["disk", "Disk", "a lot written to disk", "", WROTE]]


def test_a_compact_card_says_the_worst_of_its_alarms_in_one_word():
    assert run(["explainHeavy", "compactAlarm"], """
console.log(JSON.stringify([["cpu", "disk"], ["memory"], ["disk"], []].map(heavy =>
  compactAlarm({...ROW, heavy, context: 90})).map(alarm => [alarm.textContent, alarm.title, alarm.dataset.tip ?? null])));
""") == [["cpu", "", "Its processes are using 100% CPU or more. " + WROTE],
         ["mem", "Its processes are using 2 GB of memory or more", None],
         ["disk", "", WROTE],
         ["ctx 90%", "90% of the context used", None]]


def test_the_foot_names_the_free_space_and_the_sessions_with_a_card_that_wrote_the_most():
    assert run(["buildDisk"], f"""
const FRAME = {json.dumps(FRAME)};
const box = buildDisk(FRAME);
const rows = box.all("button");
rows[1].click();
console.log(JSON.stringify([box.children[0].text(), rows.map(b => b.text()), rows.map(b => b.attributes["aria-label"]), did]));
""") == ["43 GB free on this Maclast 24 h", ["atlas11.0 GB", "harbor9.7 GB"],
         ["atlas, 11.0 GB written in the last 24 hours", "harbor, 9.7 GB written in the last 24 hours"],
         [["reveal", "s2"], ["focus", "s2"]]]


def test_each_row_at_the_foot_is_known_by_its_session_so_a_repaint_never_hands_its_focus_to_another():
    assert run(["buildDisk", "buildQueue", "keyOf"], f"""
const QUEUE_ROWS = 3, IS_EXCEPTION = state => state === "blocked", waited = () => null;
const FRAME = {json.dumps(FRAME)};
const asking = {{groups: [{{rows: FRAME.groups[0].rows.map(row => ({{...row, state: "blocked"}}))}}]}};
console.log(JSON.stringify([buildDisk(FRAME), buildQueue(asking)].map(box => box.all("li").map(keyOf))));
""") == [["s1", "s2"], ["s1", "s2"]]


def test_the_foot_says_nothing_while_there_is_room_and_only_the_figure_at_compact_width():
    assert run(["buildDisk"], f"""
const FRAME = {json.dumps(FRAME)};
const roomy = buildDisk({{...FRAME, disk: undefined}});
compact = true;
const box = buildDisk(FRAME);
console.log(JSON.stringify([roomy, box.text(), box.all("button").length]));
""") == [None, "43 GB free", 0]


def test_a_low_disk_nobody_filled_today_is_the_figure_alone():
    assert run(["buildDisk"], f"""
console.log(JSON.stringify(buildDisk({{...{json.dumps(FRAME)}, disk: {{free_gb: 43, by: []}}}}).text()));
""") == "43 GB free on this Mac"


def test_the_list_gives_each_path_its_size_its_last_write_and_where_it_is():
    assert run(["forHumans", "popBox", "diskBar", "diskEntry", "diskList"], f"""
Date.now = () => 1000000 * 1000;
const bareActs = false, diskRefusals = new Map([["/Users/jo/src/atlas/.build", "no longer there"]]);
const entries = diskList({json.dumps(LISTED)}).children;
console.log(JSON.stringify(entries.filter(entry => entry.tag !== "svg").map(entry => [entry.className, entry.text()])));
""") == [["disk-total", "6.2 GBwritten in the last 24 hours"],
         ["disk-entry", "perf6h ago4.0 GB/private/tmp/base/talk/scratchpadFinder"],
         ["disk-entry", ".build41m ago0.2 GB~/src/atlasFinderno longer there"],
         ["disk-rest", "2.0 GB more in smaller folders and files"]]


def test_the_bar_gives_each_path_its_share_of_the_total_and_the_rest_the_last_part():
    assert run(["diskBar"], f"""
console.log(JSON.stringify(diskBar({json.dumps(LISTED)}.usage.disk).children.map(part =>
  [part.attributes["data-rank"], part.attributes.x, part.attributes.width])));
""") == [["0", "0.0%", "64.5%"], ["1", "64.5%", "3.2%"], ["rest", "67.7%", "32.3%"]]


def test_finder_asks_the_daemon_for_that_path_of_that_card_and_keeps_its_refusal():
    assert run(["forHumans", "popBox", "diskBar", "diskEntry", "diskList", "showPath"], f"""
const bareActs = false, diskRefusals = new Map(), TOKEN = "t k", LATEST = null, render = () => did.push("render");
globalThis.fetch = async (url, sent) => (did.push([url, sent.method, JSON.parse(sent.body)]),
                                         {{ok: false, status: 409, json: async () => ({{error: "no longer there"}})}});
diskList({json.dumps(LISTED)}).all("button")[1].click();
setTimeout(() => console.log(JSON.stringify([did, [...diskRefusals]])), 20);
""") == [[["/show-path?token=t%20k", "POST", {"session_id": "s1", "path": "/Users/jo/src/atlas/.build"}], "render"],
         [["/Users/jo/src/atlas/.build", "no longer there"]]]
