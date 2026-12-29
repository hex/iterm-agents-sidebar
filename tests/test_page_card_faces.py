# ABOUTME: Reads full-width agent cards in the real panel: WebKit loads page.html from a real daemon serving one frame.
# ABOUTME: Covers the attention order's Done head, the session name on a task card's top line, a gate's command and a long title.
"""What a card shows and where is the page's layout to say, so these run the
page itself in a WKWebView, the probe tests/test_panel_webkit.py builds,
against a Sidebar serving one frame. Each body posts one JSON reading."""
import asyncio
import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import sidebar  # noqa: E402
from sidebar import Server, Sidebar  # noqa: E402
from test_page_serenity import probe_path  # noqa: E402,F401

TOKEN = "card-faces-token-not-a-real-secret"

SCRIPT = """(async () => {
  const post = line => window.webkit.messageHandlers.result.postMessage(line);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const li = sid => document.querySelector(`#groups li.line.card[data-key="${sid}"]`);
  const lines = el => Math.round(el.getBoundingClientRect().height / parseFloat(getComputedStyle(el).lineHeight));
  try {
    for (let i = 0; !(SETTINGS && document.querySelector("#groups li.line.card")); i++) {
      if (i > 200) throw new Error("the panel never painted");
      await pause(50);
    }
    for (const ease of document.getAnimations()) if (ease instanceof CSSTransition) ease.finish();
    BODY
  } catch (err) {
    post("ERROR " + err.message);
  }
  post("DONE");
})(); undefined;"""


def look(probe, folder, payload, settings, body):
    """Loads the panel on `payload` under `settings` and runs body, which posts one JSON reading."""
    (folder / "settings.json").write_text(json.dumps(settings))

    async def run():
        panel = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: payload,
                        action_fn=lambda *a: None, settings_path=folder / "settings.json")
        port = await Server(panel).start()
        shown = await asyncio.create_subprocess_exec(
            str(probe), f"http://127.0.0.1:{port}/?token={TOKEN}", "1", SCRIPT.replace("BODY", body),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(shown.communicate(), timeout=30)
        finally:
            if shown.returncode is None:
                shown.kill()
                await shown.wait()
        return shown.returncode, out.decode().splitlines(), err.decode()

    code, out, err = asyncio.run(run())
    assert code == 0, (out, err[-2000:])
    readings = [line for line in out if line.startswith(("{", "["))]
    assert len(readings) == 1, out
    return json.loads(readings[0])


def agent(sid, label, state, now, **fields):
    return {"session_id": sid, "label": label, "state": state, "depth": 0, "path": f"/work/{label}",
            "branch": "main", "model": "Opus 5.5", **fields}


# ------------------------------------------------------------- the Done head

HEADS = """
await pause(300);
post(JSON.stringify({
  heads: [...document.querySelectorAll("#groups li.phead")].map(h => [h.querySelector("h3").innerText, h.querySelector(".n").textContent,
                                                                     Math.round(h.getBoundingClientRect().height)]),
  cards: [...document.querySelectorAll("#groups > ul > li")].map(li => li.classList.contains("phead") ? "|" : li.dataset.key)}));
"""


def test_by_attention_heads_the_finishes_you_have_not_seen_done_above_working_and_idle(probe_path, tmp_path):
    """The daemon orders the cards by attention and lifts them as Lift its card
    first does; the page heads each run, Done as the other heads read."""
    now = int(time.time())
    rows = [agent("copper", "copper-cli", "idle", now, idle_since=now - 2400),
            agent("quartz", "quartz-relay", "working", now, working_since=now - 300, turn_started=now - 300),
            agent("lumen", "lumen-api", "idle", now, idle_since=now - 240, unseen=True),
            agent("harbor", "harbor-lint", "blocked", now, blocked_since=now - 40, turn_started=now - 600,
                  question={"tool": "Bash", "summary": "npm run lint -- --fix", "id": "gate-1"}),
            agent("tide", "tidepool", "idle", now, idle_since=now - 35, unseen=True),
            agent("fern", "fern-docs", "working", now, working_since=now - 90, turn_started=now - 90),
            agent("orbit", "orbit-ci", "idle", now, idle_since=now - 120)]
    rows = sidebar.band(sidebar.by_attention(rows, now), {"lumen", "tide"}, by_provider=False)
    seen = look(probe_path, tmp_path, {"groups": [{"name": "AGENTS", "rows": rows}]},
                {"order": "attention", "finished_first": True}, HEADS)
    height = seen["heads"][0][2]
    assert seen == {"heads": [["DONE", "2", height], ["WORKING", "2", height], ["IDLE", "2", height]],
                    "cards": ["harbor", "|", "lumen", "tide", "|", "quartz", "fern", "|", "copper", "orbit"]}


def test_with_lift_off_the_idle_head_counts_only_the_cards_the_idle_chip_counts(probe_path, tmp_path):
    """With Lift its card first off, the Idle head counts only the cards the
    Idle chip counts: a finish you have not seen, whose pill reads Done, an
    exited card and one that reported no state all sit in the Idle run but
    leave its count."""
    now = int(time.time())
    rows = [agent("copper", "copper-cli", "idle", now, idle_since=now - 2400),
            agent("quartz", "quartz-relay", "working", now, working_since=now - 300, turn_started=now - 300),
            agent("lumen", "lumen-api", "idle", now, idle_since=now - 900, unseen=True),
            agent("fern", "fern-docs", "working", now, working_since=now - 90, turn_started=now - 90),
            agent("orbit", "orbit-ci", "idle", now, idle_since=now - 120),
            agent("slate", "slate-ops", "exited", now),
            agent("mist", "mist-run", "unknown", now)]
    rows = sidebar.by_attention(rows, now)
    seen = look(probe_path, tmp_path, {"groups": [{"name": "AGENTS", "rows": rows}]},
                {"order": "attention", "finished_first": False}, HEADS.replace(
                    "cards:", 'idleChip: document.querySelector(\'#find-states .find-chip[data-key="idle"] .n\').textContent,\n  cards:'))
    height = seen["heads"][0][2]
    assert seen == {"heads": [["WORKING", "2", height], ["IDLE", "2", height]], "idleChip": "2",
                    "cards": ["|", "quartz", "fern", "|", "copper", "lumen", "orbit", "slate", "mist"]}


# ------------------------------------------------------------- a long title

LONG_TITLE = ("Reconcile offline edits with the server copy when both sides renamed the same folder"
              " while the laptop slept through the sync")

# The cut title, read at each text size: whether it reads as cut, whether its
# glide still runs on two equal halves, where its fade ends and where the text
# of its last line in view ends, read one character at a time in the run's own
# box, so a glide under way does not move the reading.
CUT = """
const read = () => {
  const label = li("h1").querySelector(".label"), run = label.querySelector(":scope > .run");
  const own = [...run.childNodes].find(n => n.nodeType === 3), copy = run.querySelector(":scope > .copy");
  const box = run.getBoundingClientRect(), scale = box.width / run.offsetWidth;
  const room = label.clientHeight * scale, one = document.createRange();
  let lastTop = -1, end = 0;
  for (let i = 0; i < own.length; i++) {
    one.setStart(own, i); one.setEnd(own, i + 1);
    for (const r of one.getClientRects()) {
      if (!r.width || r.bottom - box.top > room + 1) continue;
      if (r.top - box.top > lastTop + 1) { lastTop = r.top - box.top; end = 0; }
      end = Math.max(end, (r.right - box.left) / scale);
    }
  }
  const stops = getComputedStyle(copy ?? run).webkitMaskImage.match(/-?[0-9.]+px/g) || [];
  const short = li("h2").querySelector(".label");
  return {cut: label.classList.contains("clipped"),
          gliding: run.getAnimations().some(a => a.id === "glide"),
          halves: !!copy && Math.abs(copy.offsetTop + parseFloat(copy.style.paddingTop) - run.offsetHeight / 2) <= 1,
          fadeEndsAtText: !!stops.length && Math.abs(parseFloat(stops.at(-1)) - end) <= 1,
          shortCut: short.classList.contains("clipped"),
          shortMask: [short, short.querySelector(":scope > .run")].map(el => getComputedStyle(el).webkitMaskImage).join(" "),
          numbers: [stops.join(" "), Math.round(end)]};
};
await pause(300);
const seen = [read()];
applyScale(1.25);
render(LATEST, false, true);
await pause(300);
seen.push(read());
post(JSON.stringify(seen));
"""


# Which lines of a cut title in view lose their end to a fade, at points
# across its glide: at rest the fade falls on its second line, and while it
# moves no other line loses its end, nor does the second line above its rest
# slot. Read off the masks WebKit computes for the label, the run and the
# copy, each in its own box, so a mask that rides the run is read where the
# run is at that moment.
GLIDING = """
const split = list => {
  const parts = [];
  let depth = 0, part = "";
  for (const ch of list) {
    if (ch === "(") depth++;
    if (ch === ")") depth--;
    if (ch === "," && !depth) { parts.push(part.trim()); part = ""; } else part += ch;
  }
  return [...parts, part.trim()];
};
const length = (value, whole) => {
  if (value === "auto") return whole;
  let total = 0, sign = 1;
  for (const term of value.replace(/^calc\\((.*)\\)$/, "$1").split(/\\s+/)) {
    if (term === "+" || term === "-") { sign = term === "-" ? -1 : 1; continue; }
    total += sign * (term.endsWith("%") ? parseFloat(term) / 100 * whole : parseFloat(term));
    sign = 1;
  }
  return total;
};
const pair = value => value.split(/\\s+(?![^()]*\\))/);
// Whether el's mask draws the point (x, y) of the viewport whole.
const drawn = (el, x, y) => {
  const style = getComputedStyle(el);
  if (style.webkitMaskImage === "none") return true;
  if (!style.webkitMaskRepeat.split(",").every(r => r.trim() === "no-repeat")) throw new Error("a repeating mask");
  const origins = new Set(split(style.webkitMaskOrigin));
  if (origins.size !== 1) throw new Error("mask layers of more than one origin: " + style.webkitMaskOrigin);
  const origin = [...origins][0];
  if (!["border-box", "border", "content-box", "content"].includes(origin)) throw new Error("a mask origin this test cannot read: " + origin);
  const box = el.getBoundingClientRect(), scale = box.width / el.offsetWidth;
  const inset = origin.startsWith("content") ? ["Left", "Top", "Right", "Bottom"].map(side => parseFloat(style["padding" + side])) : [0, 0, 0, 0];
  const [w, h] = [el.offsetWidth - inset[0] - inset[2], el.offsetHeight - inset[1] - inset[3]];
  const [px, py] = [(x - box.left) / scale - inset[0], (y - box.top) / scale - inset[1]];
  const sizes = split(style.webkitMaskSize), places = split(style.webkitMaskPosition);
  return split(style.webkitMaskImage).some((image, i) => {
    const [sw, sh = "auto"] = pair(sizes[i % sizes.length]), [lx, ly = "0%"] = pair(places[i % places.length]);
    const [lw, lh] = [length(sw, w), length(sh, h)];
    const left = lx.endsWith("%") ? (w - lw) * parseFloat(lx) / 100 : length(lx, w);
    const top = ly.endsWith("%") ? (h - lh) * parseFloat(ly) / 100 : length(ly, h);
    if (px < left || px > left + lw || py < top || py > top + lh) return false;
    if (image === "linear-gradient(rgb(0, 0, 0), rgb(0, 0, 0))") return true;
    const fade = image.match(/^linear-gradient\\(90deg, rgb\\(0, 0, 0\\) (-?[0-9.]+)px, rgba\\(0, 0, 0, 0\\) -?[0-9.]+px\\)$/);
    if (!fade) throw new Error("a mask layer this test cannot read: " + image);
    return px - left <= parseFloat(fade[1]) + 0.5;
  });
};
// The lines of the title in view whose end a mask does not draw whole, each
// as [its place in the title, where its top sits under the label's top in lines].
const hidden = () => {
  const label = li("h1").querySelector(".label"), run = label.querySelector(":scope > .run");
  const copy = run.querySelector(":scope > .copy");
  const view = label.getBoundingClientRect(), range = document.createRange(), cut = [];
  const line = parseFloat(getComputedStyle(label).lineHeight) * view.height / label.offsetHeight;
  for (const el of copy ? [run, copy] : [run]) {
    range.selectNodeContents([...el.childNodes].find(n => n.nodeType === 3));
    [...range.getClientRects()].filter(r => r.width).forEach((r, place) => {
      const y = (r.top + r.bottom) / 2, x = r.right - 1;
      if (y < view.top || y > view.bottom) return;
      if (![label, run, el].every(masked => drawn(masked, x, y))) {
        cut.push([place, Math.round((r.top - view.top) / line * 10) / 10]);
      }
    });
  }
  return cut;
};
// The glide's rest: the span between two keyframes that hold one place.
const cycle = () => {
  const motion = li("h1").querySelector(".label > .run").getAnimations().find(a => a.id === "glide");
  const total = motion.effect.getComputedTiming().duration, frames = motion.effect.getKeyframes();
  const held = frames.slice(1).findIndex((f, i) => f.transform === frames[i].transform && f.computedOffset > frames[i].computedOffset);
  const [from, to] = [frames[held].computedOffset, frames[held + 1].computedOffset];
  const at = offset => { motion.currentTime = offset * total; return hidden(); };
  const atRest = at((from + to) / 2), wrong = [];
  for (let i = 1; i < 120; i++) {
    const offset = i / 120;
    if (offset >= from && offset <= to) continue;
    // Only the second line may wear its fade in motion, arriving at its rest slot.
    const lost = at(offset).filter(([place, top]) => place !== 1 || top < 0.95);
    if (lost.length) wrong.push([offset, lost]);
  }
  return {atRest, wrong};
};
await pause(300);
const seen = [cycle()];
applyScale(1.25);
render(LATEST, false, true);
await pause(300);
seen.push(cycle());
// Under reduced motion no glide runs, and the run wears the fade itself.
glide(li("h1").querySelector(".label > .run"), 0);
seen.push({still: hidden()});
post(JSON.stringify(seen));
"""


def test_a_cut_titles_fade_rides_its_second_line_and_hides_no_other_line_end_while_it_glides(probe_path, tmp_path):
    now = int(time.time())
    payload = {"groups": [{"name": "AGENTS", "rows": [
        agent("h1", "heron-sync", "working", now, working_since=now - 200, turn_started=now - 200,
              task={"title": LONG_TITLE, "activity": "Reading code", "percent": 25, "reported_at": now - 30})]}]}
    seen = look(probe_path, tmp_path, payload, {"card_anatomy": "task"}, GLIDING)
    assert seen == [{"atRest": [[1, 1]], "wrong": []}] * 2 + [{"still": [[1, 1]]}]


def test_a_title_cut_after_two_lines_fades_where_its_last_line_in_view_ends_and_still_glides(probe_path, tmp_path):
    now = int(time.time())
    payload = {"groups": [{"name": "AGENTS", "rows": [
        agent("h1", "heron-sync", "working", now, working_since=now - 200, turn_started=now - 200,
              task={"title": LONG_TITLE, "activity": "Reading code", "percent": 25, "reported_at": now - 30}),
        agent("h2", "lark", "working", now, working_since=now - 100, turn_started=now - 100,
              task={"title": "Add paging to the search endpoint", "percent": 40, "reported_at": now - 30})]}]}
    seen = look(probe_path, tmp_path, payload, {"card_anatomy": "task"}, CUT)
    for size in seen:
        assert {key: value for key, value in size.items() if key != "numbers"} == {
            "cut": True, "gliding": True, "halves": True, "fadeEndsAtText": True,
            "shortCut": False, "shortMask": "none none"}, size


OTHER_TITLE = ("Move every scheduled export onto the shared queue and retire the nightly cron job"
               " that the old reporting box ran for the finance dashboards")

# Where a cut title's fade ends is written on the label only when it moves:
# once for a frame that changes the title, never for frames that keep it.
WRITES = """
await pause(300);
let writes = 0;
const set = CSSStyleDeclaration.prototype.setProperty;
CSSStyleDeclaration.prototype.setProperty = function (name, ...rest) {
  if (name === "--cut-end") writes++;
  return set.call(this, name, ...rest);
};
const end = () => li("h1").querySelector(".label").style.getPropertyValue("--cut-end");
const before = end();
const frame = structuredClone(LATEST);
frame.groups[0].rows.find(row => row.session_id === "h1").task.title = OTHER;
render(frame, false, true);
await pause(200);
const changed = {moved: end() !== before, writes};
writes = 0;
for (let i = 0; i < 20; i++) render(frame, false, true);
post(JSON.stringify({changed, steady: writes, cut: li("h1").querySelector(".label").classList.contains("clipped")}));
"""


def test_a_cut_titles_fade_end_is_written_only_when_it_moves(probe_path, tmp_path):
    now = int(time.time())
    payload = {"groups": [{"name": "AGENTS", "rows": [
        agent("h1", "heron-sync", "working", now, working_since=now - 200, turn_started=now - 200,
              task={"title": LONG_TITLE, "activity": "Reading code", "percent": 25, "reported_at": now - 30})]}]}
    seen = look(probe_path, tmp_path, payload, {"card_anatomy": "task"},
                WRITES.replace("OTHER", json.dumps(OTHER_TITLE)))
    assert seen == {"changed": {"moved": True, "writes": 1}, "steady": 0, "cut": True}


# ------------------------------------------------------------- the top line

# What each card's top line says, how tall that line stands and how tall the
# card is; whether a worktree's stem ends on its top line, over its fork.
TOP = """
await pause(300);
const out = {};
for (const card of document.querySelectorAll("#groups li.line.card")) {
  const identity = card.querySelector(":scope > button.row .card-identity");
  out[card.dataset.key] = [identity.querySelector(".card-folder").textContent,
                           Math.round(identity.getBoundingClientRect().height * 100) / 100,
                           Math.round(card.querySelector(":scope > button.row").getBoundingClientRect().height)];
}
const stem = document.querySelector("#groups li.line.card.worktree > .stem");
const fork = document.querySelector("#groups li.line.card.worktree .card-folder .mi");
const [s, f, line] = [stem, fork, fork.closest(".card-folder")].map(el => el.getBoundingClientRect());
out.stemMeetsFork = Math.abs(s.bottom - line.top) <= 1 && s.left >= f.left && s.right <= f.right;
post(JSON.stringify(out));
"""


def test_a_task_card_names_its_session_on_the_top_line_and_never_shows_the_name_twice(probe_path, tmp_path):
    """Over a task title the top line names the session, then its folder when
    that is another word. Over the name itself it keeps only a folder that
    differs, and the line keeps its height when it says nothing."""
    now = int(time.time())
    report = {"activity": "Testing changes", "percent": 60, "reported_at": now - 20}
    working = {"working_since": now - 300, "turn_started": now - 300}
    rows = [
        agent("q1", "quartz-relay", "working", now, **working, task={"title": "Move the retry queue", **report}),
        agent("h1", "heron-sync", "working", now, **working, path="/work/heron", task={"title": "Merge edits", **report}),
        agent("l1", "lark", "working", now, **working),
        agent("w1", "wren", "working", now, **working, path="/work/wren-repo"),
        agent("a1", "~", "working", now, **working, path="~"),
        agent("d1", "dove", "idle", now, idle_since=now - 40, unseen=True,
              task={"title": "Ship it", "done": True, "reported_at": now - 50}),
        agent("f1", "finch", "idle", now, idle_since=now - 40, unseen=True, path="/work/finch-repo",
              task={"title": "Ship it", "done": True, "reported_at": now - 50}),
        agent("m1", "maple-site", "working", now, **working, task={"title": "Draft the notes", **report}),
        agent("m2", "search", "idle", now, idle_since=now - 400, worktree_of="m1",
              path="/work/maple-site/.claude/worktrees/search", task={"title": "Add a search box", **report}),
    ]
    seen = look(probe_path, tmp_path, {"groups": [{"name": "AGENTS", "rows": rows}]}, {"card_anatomy": "task"}, TOP)
    stem = seen.pop("stemMeetsFork")
    said = {key: text for key, (text, _, _) in seen.items()}
    assert said == {"q1": "quartz-relay", "h1": "heron-sync · heron", "l1": "", "w1": "wren-repo", "a1": "",
                    "d1": "", "f1": "finch-repo", "m1": "maple-site", "m2": "search"}
    # A line that says nothing stands as tall as one that says something, so the card keeps its height.
    assert seen["l1"][1:] == seen["w1"][1:]
    assert seen["d1"][1:] == seen["f1"][1:]
    assert stem is True


# ------------------------------------------------------------- the ask

LONG_COMMAND = ("cd /work/quartz-relay && PYTHONPATH=. pytest tests/integration -k 'retry and not slow' --maxfail=1 -q"
                " --durations=20 --junitxml=reports/integration.xml && python scripts/summarise.py reports/integration.xml"
                " --format markdown --out reports/summary.md")
MEDIUM_COMMAND = "PYTHONPATH=. pytest tests/integration -k 'retry and not slow' --maxfail=1"

# Each blocked card's gate: the lines of its command in view, whether more is
# cut, and whether it spans the ask's whole width; and the question's lines.
ASK = """
await pause(300);
const inView = el => {
  const box = el.closest(".asks-gate, .asks-text").getBoundingClientRect(), range = document.createRange();
  range.selectNodeContents(el);
  return new Set([...range.getClientRects()].filter(r => r.width && r.bottom <= box.bottom + 1).map(r => Math.round(r.top))).size;
};
const out = {};
for (const sid of ["g1", "g2"]) {
  const gate = li(sid).querySelector(":scope > button.row .asks .asks-gate");
  out[sid] = [inView(gate.querySelector(".asks-cmd")), gate.scrollHeight > gate.clientHeight + 1,
              Math.abs(gate.getBoundingClientRect().width - gate.parentElement.getBoundingClientRect().width) <= 1];
}
const question = li("g3").querySelector(":scope > button.row .asks .asks-text");
out.g3 = [inView(question), question.scrollHeight > question.clientHeight + 1];
post(JSON.stringify(out));
"""


@pytest.mark.parametrize("anatomy", ["task", "name"])
def test_a_blocked_cards_command_wraps_to_three_lines_at_most_and_a_question_is_unchanged(probe_path, tmp_path,
                                                                                         anatomy):
    now = int(time.time())

    def asking(sid, label, question):
        return agent(sid, label, "blocked", now, blocked_since=now - 25, turn_started=now - 400, question=question,
                     task={"title": "Move the retry queue", "percent": 60, "reported_at": now - 30})
    rows = [asking("g1", "quartz-relay", {"tool": "Bash", "id": "gate-1", "summary": LONG_COMMAND,
                                          "reason": "Run the integration suite against the staging fixture"}),
            asking("g2", "fern-docs", {"tool": "Bash", "id": "gate-2", "summary": MEDIUM_COMMAND}),
            asking("g3", "lumen-api", {"header": "Order", "options": ["Now", "Later"], "multi": False, "more": 0,
                                       "question": "The retry queue can move onto the shared scheduler now, or after"
                                                   " the cache work lands, or in a change of its own after both of"
                                                   " those, once the scheduler has settled and the cache work has"
                                                   " shipped to every region. Which order do you want?"})]
    seen = look(probe_path, tmp_path, {"groups": [{"name": "AGENTS", "rows": rows}]}, {"card_anatomy": anatomy}, ASK)
    assert seen == {"g1": [3, True, True], "g2": [2, False, True], "g3": [3, True]}
