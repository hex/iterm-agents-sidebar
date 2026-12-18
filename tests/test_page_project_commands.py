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
#: Eight commands for the list's filter, in the order a frame gives them: most used first, as the daemon orders them.
FILTERED = [{"name": "lint", "description": "Check the style", "takes_argument": False},
            {"name": "deploy", "description": "Ship a PREVIEW build", "takes_argument": False},
            {"name": "test", "description": None, "takes_argument": False},
            {"name": "preview-docs", "description": "Serve the docs", "takes_argument": False},
            {"name": "db:seed", "description": "Fill the database", "takes_argument": True},
            {"name": "bump", "description": "Raise the version", "takes_argument": False},
            {"name": "Preview", "description": "Open the app", "takes_argument": False},
            {"name": "audit", "description": "Read the logs", "takes_argument": False}]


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
    .filter(el => !el.classList.contains("cmd-scroll"))
    .map(el => el.classList.contains("sep") ? "---" : el.tagName === "INPUT" ? `[${el.placeholder}]` : el.textContent);
  const item = (menu, text) => [...menu.querySelectorAll("button")].find(b => b.textContent === text);
  const field = menu => menu.querySelector("input");
  const typeInto = (menu, text) => {
    field(menu).value = text;
    field(menu).dispatchEvent(new Event("input", {bubbles: true}));
  };
  const press = (el, key) => el.dispatchEvent(new KeyboardEvent("keydown", {key, bubbles: true, cancelable: true}));
  const focusName = () => document.activeElement.tagName === "INPUT"
    ? document.activeElement.getAttribute("aria-label") : document.activeElement.textContent;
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

    async def typed():
        """The typing an act starts, which here refuses nothing."""

    def act(session_id, verb, text, *_):
        acted.append([session_id, verb, text])
        if verb in failing:
            raise PhoneAccessChanged()
        if verb in renewing:
            daemon[0].token = "a-token-the-page-never-had"
        # As the daemon's own action_fn hands its act to the loop: a prompt to a Claude card waits on it.
        return asyncio.ensure_future(typed())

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


def test_the_menu_lists_the_projects_commands_under_rotate_above_the_hairline_and_a_click_types_one(probe_path,
                                                                                                    tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("a1");
    const seen = {menu: words(menu), tip: item(menu, "/release-notes").dataset.tip};
    item(menu, "/release-notes").click();
    await pause(300);
    seen.closed = !document.querySelector(".menu.floating");
    post(JSON.stringify(seen));
    """)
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
    """)
    assert acted == [["a1", "prompt", "/db:migrate "], ["a1", "focus", None]]


def test_past_six_commands_one_item_opens_them_as_a_list_in_the_menus_place(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    const seen = {menu: words(menu)};
    item(menu, "Commands8\u203a").click();
    seen.list = words(menu);
    seen.focused = focusName();
    item(menu, "\u2039 delta commands").click();
    seen.back = words(menu);
    item(menu, "Commands8\u203a").click();
    item(menu, "/task-7").click();
    await pause(300);
    post(JSON.stringify(seen));
    """)
    assert seen == {"menu": ["Details", "/compact", "/rotate", "---", "Commands8\u203a", "---", "/clear", "Close"],
                    "list": ["\u2039 delta commands", "[Filter]", *[f"/task-{n}" for n in range(1, 9)]],
                    "focused": "Filter delta's commands",
                    "back": ["Details", "/compact", "/rotate", "---", "Commands8\u203a", "---", "/clear", "Close"]}
    assert acted == [["d1", "prompt", "/task-7\n"]]


def test_a_refused_command_says_why_on_its_card_and_brings_no_pane_forward(probe_path, tmp_path):
    """The daemon's own check refuses a prompt to a card with a program in front of its agent."""
    seen, acted = drive(probe_path, tmp_path, """
    item(openMenu("a1"), "/db:migrate\u2026").click();
    await until("the refusal", () => refusal("a1"));
    post(JSON.stringify({refusal: refusal("a1")}));
    """, payload=frame(alpha={"in_front": "vim"}))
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
    """, failing={"prompt"})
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
    """, renewing={"prompt"})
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
    post(JSON.stringify({list: words(menu), focused: focusName()}));
    """)
    assert seen == {"list": ["\u2039 delta commands", "[Filter]", *[f"/task-{n}" for n in range(1, 9)]],
                    "focused": "Filter delta's commands"}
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


def test_a_chip_types_its_command_at_each_click_and_keeps_its_words(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    chip("a1", "/release-notes").click();
    await pause(100);
    const seen = {after: chips("a1")};
    chip("a1", "/release-notes").click();
    await pause(300);
    post(JSON.stringify(seen));
    """)
    assert seen == {"after": ["/db:migrate\u2026", "/release-notes", "/deploy-preview"]}
    assert acted == [["a1", "prompt", "/release-notes\n"], ["a1", "prompt", "/release-notes\n"]]


def test_a_menu_item_types_its_command_at_its_first_click_and_closes_the_menu(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("a1");
    item(menu, "/db:migrate\u2026").click();
    await pause(300);
    post(JSON.stringify({closed: !menu.isConnected}));
    """)
    assert seen == {"closed": True}
    assert acted == [["a1", "prompt", "/db:migrate "], ["a1", "focus", None]]


def test_the_chips_are_the_frames_first_commands_in_the_frames_order(probe_path, tmp_path):
    """The daemon gives a card's commands most used first; the card shows them as the frame lists them."""
    seen, _ = drive(probe_path, tmp_path, """
    post(JSON.stringify(chips("d1")));
    """, payload=frame(delta={"commands": [MANY[n] for n in (4, 0, 7, 1, 2, 3, 5, 6)]}))
    assert seen == ["/task-5", "/task-1", "+6"]


def test_the_lists_filter_keeps_the_commands_whose_name_or_description_holds_its_text_in_the_frames_order(
        probe_path, tmp_path):
    """In any letter case; ArrowDown in the field goes to the first command it keeps."""
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    item(menu, "Commands8\u203a").click();
    const seen = {focused: focusName()};
    typeInto(menu, "preVIEW");
    seen.list = words(menu);
    press(field(menu), "ArrowDown");
    seen.down = focusName();
    post(JSON.stringify(seen));
    """, payload=frame(delta={"commands": FILTERED}))
    assert seen == {"focused": "Filter delta's commands",
                    "list": ["\u2039 delta commands", "[Filter]", "/deploy", "/preview-docs", "/Preview"],
                    "down": "/deploy"}
    assert acted == []


def test_return_in_the_filter_types_the_first_command_it_keeps_and_closes_the_menu(probe_path, tmp_path):
    """Return in the empty field types nothing and leaves the menu open."""
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    item(menu, "Commands8\u203a").click();
    press(field(menu), "Enter");
    await pause(300);
    const seen = {open: menu.isConnected};
    typeInto(menu, "e");
    press(field(menu), "Enter");
    await pause(300);
    seen.closed = !menu.isConnected;
    post(JSON.stringify(seen));
    """, payload=frame(delta={"commands": FILTERED}))
    assert seen == {"open": True, "closed": True}
    assert acted == [["d1", "prompt", "/lint\n"]]


def test_a_filter_that_keeps_no_command_says_so_and_return_types_nothing(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    item(menu, "Commands8\u203a").click();
    typeInto(menu, "zzz");
    const seen = {list: words(menu)};
    press(field(menu), "Enter");
    await pause(300);
    seen.open = menu.isConnected;
    post(JSON.stringify(seen));
    """, payload=frame(delta={"commands": FILTERED}))
    assert seen == {"list": ["\u2039 delta commands", "[Filter]", "No command matches"], "open": True}
    assert acted == []


def test_escape_in_the_filter_empties_it_first_and_closes_the_menu_only_once_it_is_empty(probe_path, tmp_path):
    seen, acted = drive(probe_path, tmp_path, """
    const menu = openMenu("d1");
    item(menu, "Commands8\u203a").click();
    typeInto(menu, "lint");
    const seen = {narrowed: words(menu)};
    press(field(menu), "Escape");
    seen.emptied = {text: field(menu).value, list: words(menu), open: menu.isConnected};
    press(field(menu), "Escape");
    seen.closed = !menu.isConnected;
    post(JSON.stringify(seen));
    """, payload=frame(delta={"commands": FILTERED}))
    every = ["\u2039 delta commands", "[Filter]", *[f"/{command['name']}" for command in FILTERED]]
    every[every.index("/db:seed")] = "/db:seed\u2026"
    assert seen == {"narrowed": ["\u2039 delta commands", "[Filter]", "/lint"],
                    "emptied": {"text": "", "list": every, "open": True},
                    "closed": True}
    assert acted == []
