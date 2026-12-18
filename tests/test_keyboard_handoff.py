# ABOUTME: Checks that every keyboard hand-off reaches daemon.log: the daemon's own moves with their cause, iTerm2's focus
# ABOUTME: notifications, and the panel page's focus reports, refused unless they are the page's exact, closed-vocabulary facts.
import asyncio
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import iterm2.api_pb2
import sidebar
from page_source import function
from test_rebuild import Frames, OmpPaneRetitled, bridge, one_session, quiet_finishes
# The copy of sidebar.py test_rebuild's bridge is built from, which keeps a FROM_MAC and a STATUS_DIR of its own.
from test_rebuild import sidebar as bridged

ROOT = Path(__file__).resolve().parent.parent
TOKEN = "lQuxAh5DplagEnuB_cy5XepFMk2v6-7m"  # shape of a real secrets.token_urlsafe(24)
WINDOW = iterm2.api_pb2.FocusChangedNotification.Window.WindowStatus


class AdmittedPhone:
    """A phone's asker that is still admitted."""

    def admits(self):
        return True

    def dispatch(self, coro):
        return asyncio.ensure_future(coro)


class PaneTakingKeyboard(OmpPaneRetitled):
    """An omp pane that records each time it is given the keyboard."""
    tab = None

    def __init__(self):
        self.activated = []

    async def async_activate(self, select_tab, order_window_front):
        self.activated.append((select_tab, order_window_front))


def keyboard_lines():
    """The keyboard: lines of daemon.log, without their timestamps."""
    log = Path(bridged.STATUS_DIR) / "daemon.log"
    lines = log.read_text().splitlines() if log.exists() else []
    return [line.split(" ", 2)[2] for line in lines if line.split(" ", 2)[2].startswith("keyboard:")]


@pytest.mark.parametrize(("verb", "asker", "line"), [
    ("focus", bridged.FROM_MAC, "keyboard: activate s3 for focus"),
    ("focus", AdmittedPhone(), "keyboard: activate s3 for focus from a phone"),
    ("bring", bridged.FROM_MAC, "keyboard: activate s3 for bring"),
])
def test_a_pane_given_the_keyboard_is_activated_once_after_a_line_naming_why(monkeypatch, verb, asker, line):
    quiet_finishes()
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = PaneTakingKeyboard()
    b.app = one_session(pane)
    b.app.get_session_by_id = lambda sid: pane if sid == "s3" else None
    asyncio.run(b.act("s3", verb, None, asker))
    assert (pane.activated, keyboard_lines()) == ([(True, True)], [line])


def test_a_closed_pane_is_closed_after_a_line_naming_why(monkeypatch):
    """iTerm2 gives the keyboard to a pane beside the one a card's Close takes away."""
    closed = []

    class PaneClosing(PaneTakingKeyboard):
        async def async_close(self, force):
            closed.append(force)

    b = bridge(monkeypatch, [])
    pane = PaneClosing()
    b.app = one_session(pane)
    b.app.get_session_by_id = lambda sid: pane if sid == "s3" else None
    asyncio.run(b.act("s3", "close", None, bridged.FROM_MAC))
    assert (closed, keyboard_lines()) == ([True], ["keyboard: close pane s3 for close"])


def test_a_cause_outside_handoff_is_refused_before_anything_moves():
    with pytest.raises(TypeError) as refused:
        sidebar.handoff_line("activate s3", "focus", sidebar.FROM_MAC)
    assert str(refused.value) == "a keyboard hand-off needs a Handoff, not 'focus'"


def notification(**event):
    change = iterm2.api_pb2.FocusChangedNotification()
    for name, value in event.items():
        if name == "window":
            change.window.window_id, change.window.window_status = value
        else:
            setattr(change, name, value)
    return change


def window_event(status, window="w1"):
    return notification(window=(window, WINDOW.Value("TERMINAL_WINDOW_" + status)))


@pytest.mark.asyncio
async def test_window_focus_is_known_only_from_each_windows_own_notifications(monkeypatch):
    b = bridge(monkeypatch, [])
    assert b.window_focus == {}
    await b.focus_changed(None, window_event("BECAME_KEY"))
    assert b.window_focus == {"w1": "key"}
    await b.focus_changed(None, window_event("RESIGNED_KEY"))
    assert b.window_focus == {"w1": "resigned"}
    await b.focus_changed(None, window_event("IS_CURRENT", "w2"))
    await b.focus_changed(None, notification(application_active=True))
    assert b.window_focus == {"w1": "resigned", "w2": "key"}


SUMMON = ("osascript", "-e", 'tell application "System Events" to key code 53 using {control down}')


def hotkey_panes(monkeypatch, *, hotkey=True, hides=True, exit_code=0, during_query=None):
    quiet_finishes()
    b = bridge(monkeypatch, [])
    b.server = Frames()
    pane = PaneTakingKeyboard()
    b.app = one_session(pane)
    b.app.app_active = True
    [window] = b.app.terminal_windows
    [pane.tab] = window.tabs
    pane.tab.window = window
    other = PaneTakingKeyboard()
    other.session_id, other.tab = "s4", pane.tab
    pane.tab.sessions = (pane, other)
    b.app.get_session_by_id = {"s3": pane, "s4": other}.get
    presses = []

    async def variable(name):
        assert name == "isHotkeyWindow"
        return hotkey

    async def profiles(connection, properties):
        if during_query:
            await b.focus_changed(None, window_event(during_query))
        profile = {"Has Hotkey": 1, "HotKey Key Code": 53, "HotKey Modifier Flags": 262144,
                   "HotKey Window AutoHides": hides}
        return [SimpleNamespace(all_properties={k: v for k, v in profile.items() if k in properties})]

    async def communicate():
        await asyncio.sleep(0)
        return None, b"denied" if exit_code else b""

    async def spawn(*argv, **kwargs):
        presses.append(argv)
        return SimpleNamespace(communicate=communicate, returncode=exit_code)

    window.async_get_variable = variable
    monkeypatch.setattr(iterm2.PartialProfile, "async_query", profiles)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", spawn)
    return b, pane, presses


@pytest.mark.asyncio
@pytest.mark.parametrize("verb,asker,cause", [
    ("focus", bridged.FROM_MAC, "focus"),
    ("focus", AdmittedPhone(), "focus from a phone"),
    ("bring", bridged.FROM_MAC, "bring"),
])
async def test_a_resigned_hotkey_window_is_shown_before_activation(monkeypatch, verb, asker, cause):
    b, pane, presses = hotkey_panes(monkeypatch)
    await b.focus_changed(None, window_event("RESIGNED_KEY"))
    await b.act("s3", verb, None, asker)
    assert presses == [SUMMON]
    assert keyboard_lines()[1:] == [f"keyboard: hotkey press for {cause}", f"keyboard: activate s3 for {cause}"]
    assert pane.activated == [(True, True)]
    assert b.window_focus["w1"] == "key"


@pytest.mark.asyncio
@pytest.mark.parametrize("status,hotkey,hides,reason", [
    ("BECAME_KEY", True, True, "key"),
    (None, True, True, "unknown"),
    ("RESIGNED_KEY", True, False, "profile does not auto-hide"),
    ("RESIGNED_KEY", None, True, "not a hotkey window"),
])
async def test_focus_skips_the_toggle_and_logs_why(monkeypatch, status, hotkey, hides, reason):
    b, pane, presses = hotkey_panes(monkeypatch, hotkey=hotkey, hides=hides)
    b.app.app_active = False
    if status:
        await b.focus_changed(None, window_event(status))
    await b.act("s3", "focus", None, bridged.FROM_MAC)
    assert presses == []
    assert pane.activated == [(True, True)]
    lines = (Path(bridged.STATUS_DIR) / "daemon.log").read_text().splitlines()
    assert [line.split(" ", 2)[2] for line in lines if "hotkey skipped" in line] == [f"hotkey skipped w1 {reason}"]


@pytest.mark.asyncio
async def test_a_window_that_becomes_key_during_the_profile_query_is_left_shown(monkeypatch):
    b, pane, presses = hotkey_panes(monkeypatch, during_query="BECAME_KEY")
    await b.focus_changed(None, window_event("RESIGNED_KEY"))
    await b.act("s3", "focus", None, bridged.FROM_MAC)
    assert presses == []
    assert keyboard_lines()[1:] == ["keyboard: iTerm2 window-key w1", "keyboard: activate s3 for focus"]
    assert pane.activated == [(True, True)]


@pytest.mark.asyncio
async def test_two_focuses_share_one_press_in_the_same_window(monkeypatch):
    b, pane, presses = hotkey_panes(monkeypatch)
    await b.focus_changed(None, window_event("RESIGNED_KEY"))
    await asyncio.gather(*(b.act(sid, "focus", None, bridged.FROM_MAC) for sid in ("s3", "s4")))
    assert presses == [SUMMON]
    assert pane.activated == b.app.get_session_by_id("s4").activated == [(True, True)]


@pytest.mark.asyncio
async def test_a_refused_press_leaves_the_window_resigned(monkeypatch):
    b, pane, presses = hotkey_panes(monkeypatch, exit_code=1)
    await b.focus_changed(None, window_event("RESIGNED_KEY"))
    await b.act("s3", "focus", None, bridged.FROM_MAC)
    assert presses == [SUMMON]
    assert b.window_focus["w1"] == "resigned"
    assert pane.activated == [(True, True)]


@pytest.mark.parametrize(("change", "line"), [
    (notification(application_active=True), "keyboard: iTerm2 app active"),
    (notification(application_active=False), "keyboard: iTerm2 app inactive"),
    (notification(window=("pty-7A0C", WINDOW.Value("TERMINAL_WINDOW_BECAME_KEY"))), "keyboard: iTerm2 window-key pty-7A0C"),
    (notification(window=("pty-7A0C", WINDOW.Value("TERMINAL_WINDOW_IS_CURRENT"))),
     "keyboard: iTerm2 window-current pty-7A0C"),
    (notification(window=("pty-7A0C", WINDOW.Value("TERMINAL_WINDOW_RESIGNED_KEY"))),
     "keyboard: iTerm2 window-resigned pty-7A0C"),
    (notification(selected_tab="12"), "keyboard: iTerm2 tab 12"),
    (notification(session="0B6E5C1D-8E2A-4F7B-9C3D-2A1B0C9D8E7F"), "keyboard: iTerm2 session 0B6E5C1D"),
    (iterm2.api_pb2.FocusChangedNotification(), "keyboard: iTerm2 event unknown"),
])
def test_each_focus_change_iterm2_reports_is_one_line_of_where_the_keyboard_went(change, line):
    assert sidebar.focus_line(change) == line


def page_server(logged):
    page = ROOT / "page.html"
    return sidebar.Sidebar(token=TOKEN, page_path=page, snapshot_fn=lambda: {"groups": []},
                           action_fn=lambda *a: None, keyboard_log_fn=logged.append)


REPORT = {"event": "blur", "since_pointer_ms": 412, "since_key_ms": None, "target": "card-row", "has_focus": False}


def test_a_page_focus_report_is_one_line_of_its_facts():
    logged = []
    status, _, payload = page_server(logged).handle("POST", f"/page-focus?token={TOKEN}", json.dumps(REPORT).encode())
    assert (status, json.loads(payload), logged) == (
        200, {"ok": True}, ["keyboard: page blur target=card-row pointer=412 key=none hasFocus=false"])


@pytest.mark.parametrize("body", [
    b"not json",
    json.dumps({**REPORT, "extra": 1}).encode(),
    json.dumps({key: value for key, value in REPORT.items() if key != "has_focus"}).encode(),
    json.dumps({**REPORT, "event": "focusin"}).encode(),
    json.dumps({**REPORT, "target": "the reply field said: rm -rf"}).encode(),
    json.dumps({**REPORT, "target": ["card-row"]}).encode(),
    json.dumps({**REPORT, "since_pointer_ms": 412.5}).encode(),
    json.dumps({**REPORT, "since_pointer_ms": True}).encode(),
    json.dumps({**REPORT, "since_key_ms": -1}).encode(),
    json.dumps({**REPORT, "since_key_ms": 10 ** 13}).encode(),
    json.dumps({**REPORT, "has_focus": "false"}).encode(),
])
def test_a_page_focus_report_that_is_not_exactly_the_pages_facts_is_refused_and_not_logged(body):
    logged = []
    status, _, payload = page_server(logged).handle("POST", f"/page-focus?token={TOKEN}", body)
    assert (status, json.loads(payload), logged) == (400, {"error": (
        "a focus report is exactly event, since_pointer_ms, since_key_ms, target and has_focus, "
        "with the page's own values")}, [])


def test_a_phone_cannot_report_the_panels_focus():
    logged = []
    status, _, payload = page_server(logged).route("POST", "/page-focus", json.dumps(REPORT).encode(), AdmittedPhone())
    assert (status, json.loads(payload), logged) == (403, {"error": "the panel's focus is the Mac's to report"}, [])


def test_every_target_the_page_can_name_is_one_the_daemon_takes():
    """A kind the daemon does not know is a report it refuses, and the page says so only in its own console."""
    page = (ROOT / "page.html").read_text(encoding="utf-8")
    table = page[page.index("const FOCUS_TARGETS = ["):]
    table = table[:table.index("];")]
    named = set(re.findall(r'\["([a-z-]+)", ', table))
    body = page[page.index("function focusTarget("):]
    body = body[:body.index("\n}\n")]
    assert named | set(re.findall(r'return "([a-z-]+)";', body)) == sidebar.PAGE_FOCUS_TARGETS


def test_the_report_the_page_sends_on_a_blur_is_one_the_daemon_logs():
    """page.html's own reportFocus, run in node over a stand-in document, posts a body the daemon takes: the gaps
    are whole ms however performance.now() falls, and the target is the kind of the element holding the focus."""
    page = (ROOT / "page.html").read_text(encoding="utf-8")
    table = page[page.index("const FOCUS_TARGETS = ["):]
    table = table[:table.index("];") + 2]
    script = "\n".join([
        'const TOKEN = "panel-token-placeholder";',
        "const performance = {now: () => 1000.4};",
        "let lastPointerAt = 587.9, lastKeyAt = null;",
        'const document = {body: {}, documentElement: {}, hasFocus: () => false,',
        '                  activeElement: {closest: selector => selector === "button.row" ? {} : null}};',
        "let sent = null;",
        "const fetch = (url, init) => { sent = {url, body: init.body}; return {then: () => ({catch: () => {}})}; };",
        table, function(page, "focusTarget"), function(page, "reportFocus"),
        'reportFocus({type: "blur"});',
        "console.log(JSON.stringify(sent));",
    ])
    sent = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True,
                                     timeout=10).stdout)
    logged = []
    server = sidebar.Sidebar(token="panel-token-placeholder", page_path=ROOT / "page.html",
                             snapshot_fn=lambda: {"groups": []}, action_fn=lambda *a: None,
                             keyboard_log_fn=logged.append)
    status, _, _ = server.handle("POST", sent["url"], sent["body"].encode())
    assert (status, logged) == (200, ["keyboard: page blur target=card-row pointer=413 key=none hasFocus=false"])
