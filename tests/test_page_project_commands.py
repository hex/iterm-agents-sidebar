# ABOUTME: Drives a card's project commands in the real panel: WebKit loads page.html from a real daemon, as a Toolbelt
# ABOUTME: does, and the test reads what reaches the daemon's /action when a command in the menu or on the card is clicked.
"""What a click types is the daemon's to receive, so these run the page itself in a WKWebView, the probe
tests/test_panel_webkit.py builds, against a Sidebar serving one frame; its action_fn records each verb and text
the page posts, and its own prompt check refuses a prompt to a card with a program in front."""
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sidebar import PhoneAccessChanged, Server, Sidebar  # noqa: E402
from test_page_serenity import probe_path  # noqa: E402,F401
from test_panel_webkit import skip_if_hidden  # noqa: E402

TOKEN = "project-commands-token-not-a-real-secret"

MIGRATE = {"name": "db:migrate", "description": "Run the migrations", "takes_argument": True}
NOTES = {"name": "release-notes", "description": "Draft the release notes", "takes_argument": False}
PREVIEW = {"name": "deploy-preview", "description": None, "takes_argument": False}
MANY = [{"name": f"task-{n}", "description": f"Task {n}", "takes_argument": False} for n in range(1, 9)]


def frame(**rows):
    """alpha is idle with three commands, bravo idle with none, charlie works with two, delta is idle with eight;
    a keyword names a row's fields to change."""
    base = {"alpha": {"session_id": "a1", "label": "alpha", "state": "idle", "commands": [MIGRATE, NOTES, PREVIEW]},
            "bravo": {"session_id": "b1", "label": "bravo", "state": "idle"},
            "charlie": {"session_id": "c1", "label": "charlie", "state": "working", "commands": [NOTES, PREVIEW]},
            "delta": {"session_id": "d1", "label": "delta", "state": "idle", "commands": MANY}}
    for name, changes in rows.items():
        base[name] = dict(base[name], **changes)
    return {"groups": [{"name": "AGENTS", "rows": list(base.values())}]}


SCRIPT = """(async () => {
  const post = line => window.webkit.messageHandlers.result.postMessage(line);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async (what, done) => {
    for (let i = 0; !done(); i++) {
      if (i > 150) throw new Error(`${what} never came`);
      await pause(20);
    }
  };
  const li = sid => document.querySelector(`#groups li.line.card[data-key="${sid}"]`);
  const chips = sid => [...(li(sid).querySelector(":scope > .cmd-chips")?.children ?? [])].map(c => c.textContent);
  const chip = (sid, text) => [...li(sid).querySelectorAll(":scope > .cmd-chips > button")].find(c => c.textContent === text);
  const openMenu = sid => {
    const row = li(sid).querySelector(":scope > button.row");
    const r = row.getBoundingClientRect();
    row.dispatchEvent(new MouseEvent("contextmenu", {bubbles: true, cancelable: true, clientX: r.left + 20, clientY: r.top + 10}));
    return document.querySelector(".menu.floating");
  };
  const words = menu => [...menu.querySelectorAll(":scope > *, :scope > .cmd-scroll > *")]
    .filter(el => !el.classList.contains("cmd-scroll")).map(el => el.classList.contains("sep") ? "---" : el.textContent);
  const item = (menu, text) => [...menu.querySelectorAll("button")].find(b => b.textContent === text);
  const refusal = sid => li(sid).querySelector(":scope > .refusal")?.textContent ?? null;
  try {
    await until("the first paint", () => SETTINGS && li("a1"));
    BODY
  } catch (err) {
    post("ERROR " + err.message);
  }
  post("DONE");
})(); undefined;"""


def drive(probe_path, folder, body, settings=None, payload=None, failing=(), renewing=()):
    """Loads the panel on `payload`, frame() by default, with `settings`, and runs body, which posts one JSON
    reading -> it and the (session, verb, text) of every action the page posted. An action whose verb is in
    `failing` is answered 503, as the daemon answers a request whose phone access changed under it. One whose
    verb is in `renewing` is taken, and then the daemon holds a token the page never had, as a daemon started
    again holds a new one, so it answers every later request 403 `forbidden` in plain text."""
    (folder / "settings.json").write_text(json.dumps(settings or {}))
    payload, acted, daemon = payload or frame(), [], []

    def act(session_id, verb, text, *_):
        acted.append([session_id, verb, text])
        if verb in failing:
            raise PhoneAccessChanged()
        if verb in renewing:
            daemon[0].token = "a-token-the-page-never-had"

    async def run():
        sidebar = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: payload,
                          action_fn=act, settings_path=folder / "settings.json")
        daemon.append(sidebar)
        port = await Server(sidebar).start()
        probe = await asyncio.create_subprocess_exec(
            str(probe_path), f"http://127.0.0.1:{port}/?token={TOKEN}", "1", SCRIPT.replace("BODY", body),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(probe.communicate(), timeout=30)
        finally:
            if probe.returncode is None:
                probe.kill()
                await probe.wait()
        return probe.returncode, out.decode().splitlines(), err.decode()

    code, lines, err = asyncio.run(run())
    assert code == 0, (lines, err[-2000:])
    skip_if_hidden(lines)
    readings = [line for line in lines if line.startswith(("{", "["))]
    assert len(readings) == 1, lines
    return json.loads(readings[0]), acted


ONE_CLICK = {"project_commands_confirm": False}


def test_the_menu_lists_the_projects_commands_under_rotate_above_the_hairline_and_a_click_types_one(probe_path,
                                                                                                    tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("a1");
    const seen = {menu: words(menu), tip: item(menu, "/release-notes").dataset.tip};
    item(menu, "/release-notes").click();
    await pause(300);
    seen.closed = !document.querySelector(".menu.floating");
    post(JSON.stringify(seen));
    """, ONE_CLICK)
    assert seen == {"menu": ["Details", "/compact", "/rotate", "---", "alpha", "/db:migrate\u2026", "/release-notes",
                             "/deploy-preview", "---", "/clear", "Close"],
                    "tip": "Draft the release notes. Runs /release-notes in alpha.",
                    "closed": True}
    assert acted == [["a1", "prompt", "/release-notes\n"]]


def test_a_command_that_takes_an_argument_is_typed_without_return_and_its_pane_brought_forward(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    item(openMenu("a1"), "/db:migrate\u2026").click();
    await pause(300);
    post(JSON.stringify({}));
    """, ONE_CLICK)
    assert acted == [["a1", "prompt", "/db:migrate "], ["a1", "focus", None]]


def test_past_six_commands_one_item_opens_them_as_a_list_in_the_menus_place(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    const seen = {menu: words(menu)};
    item(menu, "Commands8\u203a").click();
    seen.list = words(menu);
    seen.focused = document.activeElement.textContent;
    item(menu, "\u2039 delta commands").click();
    seen.back = words(menu);
    item(menu, "Commands8\u203a").click();
    item(menu, "/task-7").click();
    await pause(300);
    post(JSON.stringify(seen));
    """, ONE_CLICK)
    assert seen == {"menu": ["Details", "/compact", "/rotate", "---", "Commands8\u203a", "---", "/clear", "Close"],
                    "list": ["\u2039 delta commands", *[f"/task-{n}" for n in range(1, 9)]],
                    "focused": "\u2039 delta commands",
                    "back": ["Details", "/compact", "/rotate", "---", "Commands8\u203a", "---", "/clear", "Close"]}
    assert acted == [["d1", "prompt", "/task-7\n"]]


def test_a_refused_command_says_why_on_its_card_and_brings_no_pane_forward(probe_path, tmp_path):
    """The daemon's own check refuses a prompt to a card with a program in front of its agent."""
    seen, acted = drive(probe_path, tmp_path, """
    item(openMenu("a1"), "/db:migrate\u2026").click();
    await until("the refusal", () => refusal("a1"));
    post(JSON.stringify({refusal: refusal("a1")}));
    """, ONE_CLICK, frame(alpha={"in_front": "vim"}))
    assert seen == {"refusal": "not sent: vim is in front"}
    assert acted == []


def test_a_command_the_daemon_does_not_take_brings_no_pane_forward(probe_path, tmp_path):
    """Any reply but ok typed nothing, here a 503: the card says why in the daemon's words, as for a refusal, the pane
    stays where it is, and the reply is logged. A reply with no words of the daemon's, here a 403 in plain text, says
    the status instead."""
    seen, acted = drive(probe_path, tmp_path, """
    const logged = [];
    console.log = (...args) => logged.push(args.join(" "));
    item(openMenu("a1"), "/db:migrate\u2026").click();
    await pause(300);
    post(JSON.stringify({logged, refusal: refusal("a1")}));
    """, ONE_CLICK, failing={"prompt"})
    assert acted == [["a1", "prompt", "/db:migrate "]]
    assert seen == {"logged": ["sidebar: prompt failed Error: phone access changed"],
                    "refusal": "not sent: phone access changed"}
    seen, acted = drive(probe_path, tmp_path, """
    const logged = [];
    console.log = (...args) => logged.push(args.join(" "));
    item(openMenu("a1"), "/release-notes").click();
    await pause(300);
    item(openMenu("a1"), "/db:migrate\u2026").click();
    await until("the refusal", () => refusal("a1"));
    await pause(300);
    post(JSON.stringify({logged, refusal: refusal("a1")}));
    """, ONE_CLICK, renewing={"prompt"})
    assert acted == [["a1", "prompt", "/release-notes\n"]]
    assert seen == {"logged": ["sidebar: prompt failed Error: the daemon answered 403"],
                    "refusal": "not sent: the daemon answered 403"}


def test_an_idle_card_shows_its_commands_as_chips_and_past_three_two_and_a_count(probe_path, tmp_path):
    """bravo has none and charlie is working, so neither shows a row."""
    seen, _ = drive(probe_path, tmp_path, """
    post(JSON.stringify(Object.fromEntries(["a1", "b1", "c1", "d1"].map(sid => [sid, chips(sid)]))));
    """)
    assert seen == {"a1": ["/db:migrate\u2026", "/release-notes", "/deploy-preview"], "b1": [], "c1": [],
                    "d1": ["/task-1", "/task-2", "+6"]}


def test_a_chip_types_its_command_and_the_count_opens_the_rest_as_the_menus_list(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    chip("a1", "/release-notes").click();
    chip("a1", "/db:migrate\u2026").click();
    await pause(300);
    chip("d1", "+6").click();
    const menu = document.querySelector(".menu.floating");
    post(JSON.stringify({list: words(menu), focused: document.activeElement.textContent}));
    """, ONE_CLICK)
    assert seen == {"list": ["\u2039 delta commands", *[f"/task-{n}" for n in range(1, 9)]],
                    "focused": "\u2039 delta commands"}
    assert acted == [["a1", "prompt", "/release-notes\n"], ["a1", "prompt", "/db:migrate "], ["a1", "focus", None]]


PLACES = """
const menu = openMenu("a1");
post(JSON.stringify({chips: chips("a1"), menu: words(menu)}));
"""


def test_the_setting_puts_the_commands_in_the_menu_on_the_card_both_or_neither(probe_path, tmp_path):
    housekeeping = ["Details", "/compact", "/rotate", "---", "/clear", "Close"]
    section = ["Details", "/compact", "/rotate", "---", "alpha", "/db:migrate\u2026", "/release-notes",
               "/deploy-preview", "---", "/clear", "Close"]
    on_card = ["/db:migrate\u2026", "/release-notes", "/deploy-preview"]
    seen = {place: drive(probe_path, tmp_path, PLACES, {"project_commands": place})[0]
            for place in ("off", "menu", "card", "both")}
    assert seen == {"off": {"chips": [], "menu": housekeeping}, "menu": {"chips": [], "menu": section},
                    "card": {"chips": on_card, "menu": housekeeping}, "both": {"chips": on_card, "menu": section}}


def test_a_chip_arms_on_its_first_click_types_on_its_second_and_disarms_after_four_seconds(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    chip("a1", "/release-notes").click();
    await pause(100);
    const seen = {armed: chips("a1")};
    chip("a1", "/db:migrate\u2026").click();
    await pause(100);
    seen.moved = chips("a1");
    await pause(4100);
    seen.lapsed = chips("a1");
    chip("a1", "/release-notes").click();
    await pause(100);
    chip("a1", "Run /release-notes").click();
    await pause(300);
    seen.sent = chips("a1");
    post(JSON.stringify(seen));
    """)
    assert seen == {"armed": ["/db:migrate\u2026", "Run /release-notes", "/deploy-preview"],
                    "moved": ["Type /db:migrate\u2026", "/release-notes", "/deploy-preview"],
                    "lapsed": ["/db:migrate\u2026", "/release-notes", "/deploy-preview"],
                    "sent": ["/db:migrate\u2026", "/release-notes", "/deploy-preview"]}
    assert acted == [["a1", "prompt", "/release-notes\n"]]


def test_a_menu_item_arms_on_its_first_click_and_types_on_its_second(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("a1");
    item(menu, "/db:migrate\u2026").click();
    const seen = {armed: words(menu).slice(4, 8), open: menu.isConnected};
    item(menu, "Type /db:migrate\u2026").click();
    await pause(300);
    seen.closed = !menu.isConnected;
    post(JSON.stringify(seen));
    """)
    assert seen == {"armed": ["alpha", "Type /db:migrate\u2026", "/release-notes", "/deploy-preview"], "open": True,
                    "closed": True}
    assert acted == [["a1", "prompt", "/db:migrate "], ["a1", "focus", None]]


CONFIRM_ROW = """
settingsBody();
const row = [...document.querySelectorAll("#settings label.set")].find(l => l.firstChild.textContent === "Confirm before sending");
post(JSON.stringify({folded: row.closest(".set-kids").classList.contains("off"), disabled: row.querySelector(".sw").disabled}));
"""


def test_the_confirm_switch_folds_away_while_project_commands_are_off(probe_path, tmp_path):
    seen = {place: drive(probe_path, tmp_path, CONFIRM_ROW, {"project_commands": place})[0] for place in ("off", "menu")}
    assert seen == {"off": {"folded": True, "disabled": True}, "menu": {"folded": False, "disabled": False}}
