# ABOUTME: Guards the foot's offers about the panel's own setup: the tab status hand-over shows while
# ABOUTME: iTerm2's hooks hold Claude tabs and until declined, posts to the daemon, and the setting says when iTerm2 is too old.
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from page_source import function  # noqa: E402

PAGE = (Path(__file__).resolve().parent.parent / "page.html").read_text(encoding="utf-8")
OFFERS = PAGE[PAGE.index("const OFFERS = ["):PAGE.index("// Per offer box:")]

#: Just enough of the DOM for an offer: nodes that keep their children, text,
#: title and click handler, and a box found by its id.
DOM = """
class Node {
  constructor(tag) { this.tag = tag; this.children = []; this.dataset = {}; this.classList = {add() {}};
                     this.hidden = false; this.textContent = ""; this.title = ""; this.disabled = false; }
  append(...kids) { this.children.push(...kids); }
  replaceChildren() { this.children = []; }
  setAttribute() {}
  addEventListener(kind, fn) { this.click = fn; }
  text() { return [this.textContent, ...this.children.map(c => c.text())].filter(Boolean).join(" | "); }
  find(text) { return this.textContent === text ? this : this.children.map(c => c.find(text)).find(Boolean); }
}
const boxes = {"sl-offer": new Node("section"), "ts-offer": new Node("section"), "cw-offer": new Node("section")};
const document = {getElementById: id => boxes[id] || null, createElement: tag => new Node(tag),
                  createElementNS: (ns, tag) => new Node(tag)};
const META_ICONS = {plug: "", computer: "", again: ""};
const TOKEN = "t0k";
let SETTINGS = {offer_statusline: true, offer_tab_status: true};
let LATEST = {};
const posted = [];
let answer = {ok: true, status: 200, json: async () => ({ok: true, removed: 10})};
const fetch = (url, init) => {
  posted.push(init.body === undefined ? [url, init.method] : [url, init.method, JSON.parse(init.body)]);
  return Promise.resolve(answer);
};
const pushed = [];
const push = change => { pushed.push(change); SETTINGS = {...SETTINGS, ...change}; };
const ts = () => boxes["ts-offer"];
const cw = () => boxes["cw-offer"];
const tick = () => new Promise(r => setTimeout(r, 0));
"""


def run(body):
    """Runs `body` under node after page.html's offer functions; -> what it logs, parsed."""
    script = "\n".join([DOM, function(PAGE, "metaIcon"), OFFERS, "const offerState = {};", "const offerAnswer = {};",
                        function(PAGE, "paintOffers"), function(PAGE, "paintOffer"), function(PAGE, "takeOffer"),
                        function(PAGE, "dismissOffer"), function(PAGE, "settleOffer"),
                        function(PAGE, "tabStatusNote"), body])
    out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_the_hand_over_is_offered_only_while_iterm2_holds_claude_tabs_and_until_declined():
    assert run("""
        const seen = [];
        paintOffers({tab_status: "contested"}); seen.push([ts().hidden, ts().text()]);
        ts().find("Not now").click(); paintOffers({tab_status: "contested"}); seen.push(ts().hidden);
        SETTINGS.offer_tab_status = true; paintOffers({}); seen.push(ts().hidden);
        paintOffers({tab_status: "unavailable"}); seen.push(ts().hidden);
        console.log(JSON.stringify([seen, pushed]));
    """) == [[[False, "iTerm2 writes the Claude tabs | Remove iTerm2 hooks | Not now | iTerm2's Claude Code integration "
                      "writes the status under Claude tabs from its cc-status hooks in ~/.claude/settings.json, so the "
                      "panel leaves those tabs alone. Removing the hooks lets the panel write every agent's tab, with the "
                      "question and done-while-away. A copy of the file is kept first."],
              True, True, True],
             [{"offer_tab_status": False}]]


def test_hand_over_posts_to_the_daemon_and_says_what_came_of_it():
    assert run("""
        (async () => {
          LATEST = {tab_status: "contested"};
          paintOffers(LATEST);
          ts().find("Remove iTerm2 hooks").click();
          const during = ts().text();
          await new Promise(r => setTimeout(r, 0));
          const after = ts().text();
          answer = {ok: false, status: 409, json: async () => ({error: "settings.json is not valid JSON; left unchanged"})};
          offerState["ts-offer"] = null;
          paintOffers(LATEST);
          ts().find("Remove iTerm2 hooks").click();
          await new Promise(r => setTimeout(r, 0));
          console.log(JSON.stringify([posted, during.split(" | ")[1], after, ts().text().split(" | ").pop()]));
          process.exit(0);
        })();
    """) == [[["/tab-status?token=t0k", "POST"], ["/tab-status?token=t0k", "POST"]], "Removing…",
             "iTerm2 hooks removed | A copy is in ~/.claude/settings.json.before-tab-status. Claude sessions open "
             "now keep the hooks until they restart.",
             "settings.json is not valid JSON; left unchanged"]


CLOSED_WHY = ("Restore opens each again with its tabs, splits and pane sizes, each pane in its folder, and resumes "
              "the Claude Code, Codex and cs sessions in them. Dismiss forgets them.")


def test_the_closed_windows_are_offered_while_the_daemon_holds_them_and_restore_says_what_it_did():
    assert run("""
        (async () => {
          LATEST = {closed_windows: {windows: 2, panes: 6, offer: "c0ffee"}};
          paintOffers(LATEST);
          const offered = cw().text();
          answer = {ok: true, status: 200, json: async () => ({ok: true, windows: 2, panes: 6, resumed: 3, stopped: null,
                    shells: [{path: "/work/api", reason: "its conversation saved no transcript"}]})};
          cw().find("Restore").click();
          const during = cw().text();
          // The daemon's next frame no longer offers them while the windows open.
          LATEST = {};
          paintOffers(LATEST);
          const stillShown = !cw().hidden;
          await tick();
          console.log(JSON.stringify([offered, during.split(" | ")[1], stillShown, cw().text(), posted]));
          process.exit(0);
        })();
    """) == [f"6 sessions in 2 windows were open when iTerm2 closed | Restore | Dismiss | {CLOSED_WHY}",
             "Restoring…", True,
             "Windows restored | 2 windows and 6 panes opened, 3 agents resumed. "
             "/work/api stayed a shell: its conversation saved no transcript.",
             [["/closed-windows/restore?token=t0k", "POST", {"offer": "c0ffee"}]]]


def test_dismiss_drops_the_offer_and_a_refusal_says_why_once_the_offer_is_gone():
    assert run("""
        (async () => {
          LATEST = {closed_windows: {windows: 1, panes: 1, offer: "a7"}};
          paintOffers(LATEST);
          const title = cw().text().split(" | ")[0];
          cw().find("Dismiss").click();
          const dismissed = cw().hidden;
          await tick();
          answer = {ok: false, status: 409, json: async () => ({error: "nothing to restore: the windows were restored or dismissed"})};
          offerState["cw-offer"] = null;
          paintOffers(LATEST);
          cw().find("Restore").click();
          LATEST = {};
          await tick();
          paintOffers(LATEST);
          console.log(JSON.stringify([title, dismissed, cw().text(), posted, pushed]));
          process.exit(0);
        })();
    """) == ["1 session in 1 window was open when iTerm2 closed", True,
             "The windows iTerm2 closed | nothing to restore: the windows were restored or dismissed",
             [["/closed-windows/dismiss?token=t0k", "POST", {"offer": "a7"}],
              ["/closed-windows/restore?token=t0k", "POST", {"offer": "a7"}]], []]


def test_a_click_names_the_offer_it_showed_and_a_changed_offer_is_refused_then_shown():
    assert run("""
        (async () => {
          LATEST = {closed_windows: {windows: 1, panes: 2, offer: "a7"}};
          paintOffers(LATEST);
          // A newer offer reaches the panel: the buttons now name it.
          LATEST = {closed_windows: {windows: 2, panes: 3, offer: "b9"}};
          paintOffers(LATEST);
          answer = {ok: false, status: 409, json: async () => ({error: "the offer changed since the panel showed it"})};
          cw().find("Restore").click();
          await tick();
          const refused = cw().text();
          console.log(JSON.stringify([posted, refused]));
          process.exit(0);
        })();
    """) == [[["/closed-windows/restore?token=t0k", "POST", {"offer": "b9"}]],
             f"3 sessions in 2 windows were open when iTerm2 closed | Restore | Dismiss | {CLOSED_WHY} | "
             "the offer changed since the panel showed it"]


def test_a_refusal_of_the_offer_that_still_stands_shows_its_error_and_both_buttons_still_post():
    assert run("""
        (async () => {
          LATEST = {closed_windows: {windows: 1, panes: 2, offer: "a7"}};
          paintOffers(LATEST);
          answer = {ok: false, status: 409, json: async () => ({error: "layout: layout.json not written, the offer stands"})};
          cw().find("Dismiss").click();
          await tick();
          paintOffers(LATEST);
          const refused = cw().text();
          cw().find("Restore").click();
          await tick();
          paintOffers(LATEST);
          console.log(JSON.stringify([posted, refused, cw().text()]));
          process.exit(0);
        })();
    """) == [[["/closed-windows/dismiss?token=t0k", "POST", {"offer": "a7"}],
              ["/closed-windows/restore?token=t0k", "POST", {"offer": "a7"}]],
             f"2 sessions in 1 window were open when iTerm2 closed | Restore | Dismiss | {CLOSED_WHY} | "
             "layout: layout.json not written, the offer stands",
             f"2 sessions in 1 window were open when iTerm2 closed | Restore | Dismiss | {CLOSED_WHY} | "
             "layout: layout.json not written, the offer stands"]


def test_the_setting_says_when_iterm2_is_too_old_and_nothing_otherwise():
    assert run("""
        const note = {};
        const seen = [];
        tabStatusNote(note, {tab_status: "unavailable"}); seen.push([note.hidden, note.textContent]);
        tabStatusNote(note, {tab_status: "contested"}); seen.push(note.hidden);
        tabStatusNote(note, {}); seen.push(note.hidden);
        console.log(JSON.stringify(seen));
    """) == [[False, "Needs iTerm2 3.7.6"], True, True]
