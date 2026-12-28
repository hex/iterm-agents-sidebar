# ABOUTME: Tests for the daemon's Restore of closed windows against an iTerm2 stand-in: what opened is reported and
# ABOUTME: typed into even when iTerm2 fails later in the window, and one pane's failed typing costs only that pane.
import asyncio
import json
import warnings
from pathlib import Path
from types import SimpleNamespace

with warnings.catch_warnings():
    # The SDK's enums warn under Python 3.12; iTerm2 runs the daemon on its own Python 3.10.
    warnings.simplefilter("ignore", DeprecationWarning)
    import iterm2

import layout
import sidebar
from layout import Layout, Pane, Split, Window
from sidebar import Sidebar, write_private

FIRST_ID = "0c4b1f8e-2d3a-4e5f-8a9b-1c2d3e4f5a6b"
FRAME = (0.0, 25.0, 1200.0, 800.0)
SECOND_ID = "9f8e7d6c-5b4a-4c3d-8e2f-1a0b9c8d7e6f"


class Session:
    """A new pane: its job is a shell at once, and what is typed into it lands, unless it is one that fails."""

    def __init__(self, iterm, tab):
        self.session_id = f"new-{len(iterm.sessions)}"
        self.iterm, self.tab, self.typed = iterm, tab, []
        iterm.sessions.append(self)
        tab.root.sessions.append(self)

    async def async_split_pane(self, vertical, profile_customizations):
        self.iterm.profiles.append(profile_customizations.values)
        return Session(self.iterm, self.tab)

    async def async_get_variable(self, name):
        assert name == "jobName", name
        return "-zsh"

    async def async_send_text(self, text, suppress_broadcast=False):
        if self.session_id in self.iterm.untypable:
            raise RuntimeError("pane closed")
        self.typed.append(text)


class Tab:
    def __init__(self, iterm):
        self.tab_id = f"tab-{len(iterm.tabs)}"
        self.root = type("Root", (), {"sessions": []})()
        iterm.tabs[self.tab_id] = self
        self.current_session = Session(iterm, self)

    async def async_update_layout(self):
        pass


class Created:
    """A window iTerm2 opened, which refuses its frame."""

    def __init__(self, iterm):
        self.iterm = iterm
        self.window_id = f"window-{len(iterm.tabs)}"
        self.current_tab = Tab(iterm)

    async def async_create_tab(self, profile_customizations):
        self.iterm.profiles.append(profile_customizations.values)
        return Tab(self.iterm)

    async def async_set_frame(self, frame):
        raise RuntimeError("frame refused")


class Iterm:
    """The app the daemon holds, and the window maker iterm2.Window.async_create stands for."""

    def __init__(self, untypable):
        self.profiles = []
        self.sessions, self.tabs, self.untypable = [], {}, untypable

    async def create(self, connection, profile_customizations):
        self.profiles.append(profile_customizations.values)
        return Created(self)

    async def async_refresh(self):
        pass

    def get_tab_by_id(self, tab_id):
        return self.tabs[tab_id]


def started(windows):
    """A daemon start over a layout.json that holds `windows`, none of them open now -> the Bridge, holding the
    offer of them."""
    status = Path(sidebar.STATUS_DIR)
    write_private(status / layout.LAYOUT_FILE, layout.serialise(Layout(5.0, windows)))
    bridge = sidebar.Bridge(None, None)
    bridge.start_offer(set())
    assert (bridge.offer, bridge.unfiled) == (Layout(5.0, windows), None)
    return bridge


def test_a_restart_after_dismiss_offers_the_dismissed_windows_no_more():
    one, two = Window(FRAME, (Pane("a", None, None, None, 80, 24),)), Window(FRAME, (Pane("b", None, None, None, 80, 24),))
    started((one, two)).dismiss_windows(layout.identity(Layout(5.0, (one, two))))
    assert layout.offer_at_start(Path(sidebar.STATUS_DIR), set(), write_private) == (None, None, [])


def test_a_restart_after_restore_offers_the_restored_windows_no_more(monkeypatch):
    window = Window(FRAME, (Pane("a", None, None, None, 80, 24),))
    bridge = started((window,))
    fake = Iterm(untypable=set())
    monkeypatch.setattr(iterm2.Window, "async_create", staticmethod(fake.create))
    bridge.app = fake

    async def screens():
        return []

    bridge.read_screens = screens
    assert asyncio.run(bridge.restore_windows(sidebar.FROM_MAC, layout.identity(Layout(5.0, (window,)))))["panes"] == 1
    assert layout.offer_at_start(Path(sidebar.STATUS_DIR), set(), write_private) == (None, None, [])


def test_closed_windows_the_start_could_not_file_are_filed_at_a_later_rebuild_and_said_once(monkeypatch):
    one, two = Window(FRAME, (Pane("a", None, None, None, 80, 24),)), Window(FRAME, (Pane("b", None, None, None, 80, 24),))
    status = Path(sidebar.STATUS_DIR)
    write_private(status / layout.LAYOUT_FILE, layout.serialise(Layout(5.0, (one, two))))
    refusing = [True]

    def write(path, payload):
        if refusing[0] and path.name == layout.OFFER_FILE:
            raise PermissionError(13, "Permission denied", str(path))
        write_private(path, payload)

    monkeypatch.setattr(sidebar, "write_private", write)
    bridge = sidebar.Bridge(None, None)
    logs = []
    bridge.log = lambda *words: logs.append(" ".join(str(word) for word in words))
    bridge.start_offer({"b"})
    bridge.file_unfiled()
    bridge.file_unfiled()
    assert (bridge.offer, bridge.unfiled, logs) == (None, Layout(5.0, (one,)), [
        f"layout: {status / layout.OFFER_FILE} not written, 1 closed windows wait in {status / layout.LAYOUT_FILE} "
        f"until it is: [Errno 13] Permission denied: '{status / layout.OFFER_FILE}'"])
    refusing[0] = False
    bridge.file_unfiled()
    assert (bridge.offer, bridge.unfiled, logs[1:]) == (Layout(5.0, (one,)), None,
                                                        ["layout: 1 closed windows filed as the offer"])
    assert layout.parse((status / layout.OFFER_FILE).read_bytes()) == Layout(5.0, (one,))


def test_dismiss_acts_only_on_the_offer_the_page_showed(tmp_path):
    window = Window(FRAME, (Pane("a", None, None, None, 80, 24),))
    bridge = started((window,))
    (tmp_path / "page.html").write_text("x")
    server = Sidebar(token="t0k", page_path=tmp_path / "page.html", snapshot_fn=lambda: {"groups": []},
                     action_fn=lambda *a: None, dismiss_fn=bridge.dismiss_windows)
    offer = Path(sidebar.STATUS_DIR) / layout.OFFER_FILE

    def dismiss(body):
        status, _, answer = server.handle("POST", "/closed-windows/dismiss?token=t0k", body)
        return status, json.loads(answer), offer.exists()

    unnamed = (400, {"error": "a Restore or Dismiss names the offer it acts on"}, True)
    assert [dismiss(b""), dismiss(b'{"offer": 5}'), dismiss(b'{"offer": "../x"}')] == [unnamed] * 3
    other = layout.identity(Layout(5.0, (Window(FRAME, (Pane("z", None, None, None, 80, 24),)),)))
    assert dismiss(json.dumps({"offer": other}).encode()) == (
        409, {"error": "the offer changed since the panel showed it"}, True)
    assert bridge.offer == Layout(5.0, (window,))
    assert dismiss(json.dumps({"offer": layout.identity(Layout(5.0, (window,)))}).encode()) == (200, {"ok": True}, False)


def test_a_take_whose_layout_write_fails_keeps_the_offer_and_opens_nothing(tmp_path, monkeypatch):
    window = Window(FRAME, (Pane("a", None, None, None, 80, 24),))
    bridge = started((window,))
    status = Path(sidebar.STATUS_DIR)
    filed = (status / layout.OFFER_FILE).read_bytes()

    def refuse(path, payload):
        raise PermissionError(13, "Permission denied", str(path))

    bridge.layout_keeper.write = refuse
    fake = Iterm(untypable=set())
    monkeypatch.setattr(iterm2.Window, "async_create", staticmethod(fake.create))
    bridge.app = fake
    (tmp_path / "page.html").write_text("x")
    server = Sidebar(token="t0k", page_path=tmp_path / "page.html", snapshot_fn=lambda: {"groups": []},
                     action_fn=lambda *a: None, dismiss_fn=bridge.dismiss_windows,
                     restore_fn=lambda asker, named: asyncio.run(bridge.restore_windows(asker, named)))
    named = json.dumps({"offer": layout.identity(Layout(5.0, (window,)))}).encode()
    said = (409, {"error": f"layout: {status / layout.LAYOUT_FILE} not written, the offer stands: "
                           f"[Errno 13] Permission denied: '{status / layout.LAYOUT_FILE}'"})
    for route in ("/closed-windows/dismiss", "/closed-windows/restore"):
        status_code, _, answer = server.handle("POST", f"{route}?token=t0k", named)
        assert (status_code, json.loads(answer)) == said
        assert (status / layout.OFFER_FILE).read_bytes() == filed
        assert bridge.offer == Layout(5.0, (window,))
    assert fake.sessions == []


def test_a_take_that_can_neither_forget_nor_file_the_offer_again_keeps_its_windows_until_filed(monkeypatch):
    window = Window(FRAME, (Pane("a", None, None, None, 80, 24),))
    other = Window(FRAME, (Pane("b", None, None, None, 80, 24),))
    bridge = started((window,))
    status = Path(sidebar.STATUS_DIR)
    refused = {layout.LAYOUT_FILE, layout.OFFER_FILE, f"{layout.OFFER_FILE}.back"}

    def write(path, payload):
        if path.name in refused:
            raise PermissionError(13, "Permission denied", str(path))
        write_private(path, payload)

    bridge.layout_keeper.write = write
    monkeypatch.setattr(sidebar, "write_private", write)
    try:
        bridge.dismiss_windows(layout.identity(Layout(5.0, (window,))))
    except layout.Refused as refusal:
        said = str(refusal)
    assert (said, bridge.offer, bridge.unfiled) == (
        f"layout: {status / layout.LAYOUT_FILE} not written, the offer stands: [Errno 13] Permission denied: "
        f"'{status / layout.LAYOUT_FILE}'; it was not filed again, and each rebuild tries: [Errno 13] Permission "
        f"denied: '{status / layout.OFFER_FILE}.back'", None, Layout(5.0, (window,)))
    # layout.json writes again while the offer file still refuses: the read without the window keeps it.
    refused.discard(layout.LAYOUT_FILE)
    bridge.file_unfiled()
    bridge.layout_keeper.keep((other,), 100.0, 100.0)
    bridge.layout_keeper.keep((other,), 120.0, 120.0)
    assert layout.parse((status / layout.LAYOUT_FILE).read_bytes()) == Layout(100.0, (other, window))
    refused.clear()
    bridge.file_unfiled()
    assert (bridge.offer, bridge.unfiled) == (Layout(5.0, (window,)), None)
    assert layout.parse((status / layout.OFFER_FILE).read_bytes()) == Layout(5.0, (window,))


def test_a_phone_losing_access_between_windows_gets_only_what_opened(tmp_path, monkeypatch):
    first = Window(FRAME, (Pane("a", str(tmp_path), "claude", FIRST_ID, 80, 24),))
    second = Window(FRAME, (Pane("b", None, None, None, 80, 24),))
    bridge = started((first, second))
    fake = Iterm(untypable=set())
    monkeypatch.setattr(iterm2.Window, "async_create", staticmethod(fake.create))
    monkeypatch.setattr(sidebar, "transcript_saved", lambda provider, conversation: True)
    bridge.app = fake
    bridge.read_screens = lambda: asyncio.sleep(0, result=[])
    admitted = True

    async def finish_window(tab):
        nonlocal admitted
        admitted = False

    monkeypatch.setattr(Tab, "async_update_layout", finish_window)
    server = Sidebar("token", tmp_path / "page.html", lambda: {}, lambda *args: None,
                     restore_fn=lambda asker, named: asyncio.run(bridge.restore_windows(asker, named)))
    body = json.dumps({"offer": layout.identity(bridge.offer)}).encode()
    status, _, answer = server.route("POST", "/closed-windows/restore", body, SimpleNamespace(admits=lambda: admitted))
    assert [session.typed for session in fake.sessions] == [[]]
    assert (status, json.loads(answer)) == (200, {
        "ok": True, "windows": 1, "panes": 1, "resumed": 0,
        "shells": [{"path": str(tmp_path), "reason": "typing refused"}], "stopped": "phone access changed"})


def test_a_phone_cannot_restore_an_offer_another_device_dismissed(tmp_path):
    bridge = started((Window(FRAME, (Pane("a", None, None, None, 80, 24),)),))
    server = Sidebar("token", tmp_path / "page.html", lambda: {}, lambda *args: None,
                     dismiss_fn=bridge.dismiss_windows,
                     restore_fn=lambda asker, named: asyncio.run(bridge.restore_windows(asker, named)))
    body = json.dumps({"offer": layout.identity(bridge.offer)}).encode()
    assert server.route("POST", "/closed-windows/dismiss", body, sidebar.FROM_MAC)[0] == 200
    status, _, answer = server.route("POST", "/closed-windows/restore", body, SimpleNamespace(admits=lambda: True))
    assert (status, json.loads(answer)) == (409, {"error": "nothing to restore: the windows were restored or dismissed"})


def test_a_late_failure_still_reports_and_types_into_every_pane_that_opened(tmp_path, monkeypatch):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    offer = Layout(1.0, (Window((0.0, 0.0, 800.0, 600.0), (
        Split(True, (Pane("s1", str(first), "claude", FIRST_ID, 80, 24),
                     Pane("s2", str(second), "claude", SECOND_ID, 80, 24))),)),))
    write_private(Path(sidebar.STATUS_DIR) / layout.OFFER_FILE, layout.serialise(offer))
    fake = Iterm(untypable={"new-1"})
    monkeypatch.setattr(iterm2.Window, "async_create", staticmethod(fake.create))
    monkeypatch.setattr(sidebar, "transcript_saved", lambda provider, conversation: True)
    bridge = sidebar.Bridge(None, None)
    bridge.app = fake

    async def screens():
        return [(-10000.0, -10000.0, 20000.0, 20000.0)]

    bridge.read_screens = screens
    done = asyncio.run(bridge.restore_windows(sidebar.FROM_MAC, layout.identity(offer)))
    assert done == {"windows": 1, "window_ids": ["window-0"], "panes": 2, "resumed": 1,
                    "shells": [{"path": str(second), "reason": "typing failed: RuntimeError('pane closed')"}],
                    "stopped": "RuntimeError('frame refused')"}
    assert [session.typed for session in fake.sessions] == [[f"claude --resume {FIRST_ID}\n"], []]
    assert fake.profiles == [
        {"Custom Command": '"No"', "Custom Directory": '"Yes"', "Working Directory": json.dumps(str(path))}
        for path in (first, second)]
