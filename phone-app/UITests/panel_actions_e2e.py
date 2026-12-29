# ABOUTME: Runs PanelActionUITests on one Simulator against a test Mac: the daemon's real classes in this process over
# ABOUTME: stand-in iTerm2 panes, the gateway as a real process at this Mac's LAN address, and checks what reached them.
"""Usage: python phone-app/UITests/panel_actions_e2e.py <derived data> <log folder>

The app and its UI tests must be built for testing into <derived data> first. Everything the run makes (a spare HOME,
the daemon's folders, one Simulator) goes when it ends; <log folder> keeps the listeners' starts and stops, the
xcodebuild log, the gateway's output and the Mac's load every 15 s. The Simulator boots first, and the daemon and the
gateway start, and the app pairs, only once the 1-minute load has read under 20 for a minute; a load that has not
settled 25 minutes after the boot fails the run. Assertions name what differed; the exit status is 0 only when all
held."""
import asyncio
import base64
import copy
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pytest  # noqa: E402

import phone_photo  # noqa: E402
import sidebar  # noqa: E402
import taskmaster  # noqa: E402
from e2e_teardown import attempted, ran  # noqa: E402
from gateway_peer import TOKEN, StandInLaunchd, until  # noqa: E402
from gateway_process import free_port, launched_gateway, link_folder, spare_home  # noqa: E402
from iterm_fakes import TakesKeys  # noqa: E402
from stand_in_agent import agent_on_a_terminal  # noqa: E402
from test_gateway_e2e import row, row_until, turned_on  # noqa: E402
from test_phone_forwarding import page_request  # noqa: E402
from test_phone_qr import read_back  # noqa: E402
from test_phone_switch import mac_status  # noqa: E402

FRAME = ROOT / "phone-app" / "Tests" / "Fixtures" / "daemon-frame.json"
#: The photo the Simulator's library gets, a location added: 96 by 64 pixels, a size no photo of the library has.
PHOTO = ROOT / "phone-app" / "Tests" / "Fixtures" / "photos" / "baseline.jpg"
PHOTO_SIZE = (96, 64)
PHOTO_TAKEN = b"2031:07:15 09:41:00"
#: The conversation the exited card resumes, and the one its History row opens again.
RESUMED = "0c4d1e2f-0000-4000-8000-000000000001"
REOPENED = "0c4d1e2f-0000-4000-8000-000000000002"
#: The two offers of closed windows, one restored and one dismissed, as layout.identity names an offer.
OFFERS = ("1" * 64, "2" * 64)
#: The conversation on the api-review card, in which the taskmaster answered the question of one tool call.
ANSWERED = "0c4d1e2f-0000-4000-8000-000000000003"
ANSWER = "toolu_answered"
#: What its Go back types there, from the snapshot the record keeps with the answer.
WENT_BACK = ("The owner disagrees with the taskmaster's answer to “Which client goes first?” (The web client (Recommended)). "
             "Before that answer, /work/api was on branch feat/clients at 1111111. The snapshot is refs/agents-sidebar/one "
             "(2222222). Local main stood at 3333333. Go back to that state and ask again. Explain any work done since "
             "before discarding it.")
#: The listener the api card shows, as its Open and Stop name it.
LISTENER = {"pid": 4242, "port": 5173, "started_at": 1789479000}
#: A question the api-review card asks and then no longer does.
ASKED = {"question": "Ship the review?", "options": ["Now", "Later"]}
#: The login Claude Code uses once no stored account is active, which Add stores.
LOGIN = "jane.roe@example.com"
#: A multi-select question and a set of two, as tests/test_pick_any.py and tests/test_question_set.py ask them.
TICKED = {"header": "Colours", "question": "Which colours?", "options": ["Red", "Green", "Blue"], "multi": True,
          "more": 0}
SET = [{"header": "Colour", "question": "Pick a colour", "options": ["Red", "Green", "Blue"], "multi": False},
       {"header": "Size", "question": "Pick a size", "options": ["Small", "Large"], "multi": False}]
CONTEXT = {"used": 3100, "window": 200000,
           "categories": [{"name": "Messages", "tokens": 2100}, {"name": "Skills", "tokens": 1000}],
           "items": {"Skills": [{"name": "review", "detail": "User", "tokens": 100},
                                {"name": "write-docs", "detail": "User", "tokens": 900}]}}
#: How long the first Rebuild holds the daemon's loop: past the 12 s the app waits for an answer on a loop route.
REBUILD_HELD_SECONDS = 15
#: The 1-minute load every sample must read under, for a minute, before the daemon and the gateway start: a fresh iOS 27
#: Simulator's boot held this Mac's load near 480 for minutes, and pairing and gateway reads timed out under it. A level
#: rather than a plateau, since the load once sat flat near 190 for minutes while the run failed.
SETTLED_LOAD = 20
#: How long after the boot the run waits for that before it fails rather than start under load: one boot's load peaked
#: near 290, hovered at 28 to 44 for five minutes after the peak and settled 799 s after the boot.
SETTLE_LIMIT_SECONDS = 25 * 60
LOAD_SAMPLE_SECONDS = 15


def isolated(patch, folder):
    """Points every file and command the daemon's classes reach at `folder`, as tests/conftest.py's autouse fixtures
    do for the suite, without its session fixtures, which read the login keychain's items."""
    import codex
    import links
    import partners
    import phone_bonjour
    import phone_network
    import tabunderline
    from bonjour_standin import StandinDnsSd

    def sub(name):
        path = folder / name
        path.mkdir()
        return path

    patch.setattr(links, "LINKS_DIR", sub("links"))
    patch.setattr(partners, "PARTNERS_FILE", sub("partners") / "partners.json")
    codex_folder = sub("codex")
    patch.setattr(codex, "CONFIG", str(codex_folder / "config.toml"))
    patch.setattr(codex, "MODELS_CACHE", str(codex_folder / "models_cache.json"))
    patch.setattr(sidebar, "STATUS_DIR", str(sub("status")))
    patch.setattr(sidebar, "HOOK_STATE_DIR", str(sub("hook-state")))
    # Claude Code's settings decide a photo's vim check when no statusline payload names the mode: this Mac's own
    # must not.
    patch.setattr(sidebar, "CLAUDE_SETTINGS", str(sub("claude") / "settings.json"))
    domain = str(sub("iterm-prefs") / "com.googlecode.iterm2")
    patch.setattr(tabunderline, "DOMAIN", domain)
    patch.setenv("AGENTS_SIDEBAR_ITERM_PREFS", domain)

    def refused(argv, seconds, stdin):
        raise AssertionError(f"the run reached this Mac's {argv}")

    patch.setattr(phone_network, "run_command", refused)
    patch.setattr(phone_bonjour, "BACKEND", StandinDnsSd())


class Pane(TakesKeys):
    """One iTerm2 session that records what the daemon did to it, and answers its claudeState with its row's state and
    `pid`, a stand-in agent's on a terminal of its own, which no statusline payload names. An answer's keys reach it
    through iterm2.rpc."""

    #: No tab, so a focus finds no hotkey window to reveal.
    tab = None

    def __init__(self, session_id, done, state, pid):
        self.session_id, self.done, self.state, self.pid = session_id, done, state, pid

    async def async_get_variable(self, name):
        assert name == "user.claudeState", f"the daemon read {name} of {self.session_id}"
        return json.dumps({"state": self.state, "pid": self.pid})

    async def async_activate(self, select_tab, order_window_front):
        self.done.append((self.session_id, "activate", select_tab, order_window_front))

    async def async_send_text(self, text, suppress_broadcast=False):
        self.done.append((self.session_id, "typed", text))

    async def async_close(self, force):
        self.done.append((self.session_id, "close", force))


class Panes:
    """iTerm2's app as the daemon asks it for a session: one pane for each row of the frame."""

    def __init__(self, frame, done, pid):
        self.panes = {row["session_id"]: Pane(row["session_id"], done, row.get("state") or "idle", pid)
                      for group in frame["groups"] for row in group["rows"]}

    def get_session_by_id(self, session_id):
        return self.panes.get(session_id)


class Listeners:
    """Each listener the run opens and closes, with its time and address, written as it happens."""

    def __init__(self, path):
        self.path = path

    def say(self, what):
        line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {what}"
        print(line, flush=True)
        with self.path.open("a") as stream:
            stream.write(line + "\n")


def lan_address():
    """This Mac's address on en0, where the gateway listens for the Simulator, which dials from it."""
    out = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", "en0"], capture_output=True, text=True, timeout=5)
    assert out.returncode == 0, f"ipconfig getifaddr en0 exited {out.returncode}: {out.stdout}{out.stderr}"
    address = ipaddress.IPv4Address(out.stdout.strip())
    assert address.is_private, f"en0's address {address} is not a private one"
    return address


def stand_in_mac(patch, home, folder):
    """The Mac a run's daemon and gateway read: its settings file and its Tailscale, which names this Mac's LAN address,
    both under the spare HOME, with a page and two free ports -> the run's env, with nothing started yet."""
    env = SimpleNamespace(home=home, tmp=folder, logs=[], taken=[], address=lan_address(), last_qr=None, udid=None,
                          gateway=None, listener=None, port=None)
    env.settings = home / ".claude" / "agents-sidebar-settings.json"
    patch.setattr(sidebar, "SETTINGS_FILE", env.settings)
    env.bin = home / "bin"
    env.bin.mkdir()
    env.status = env.bin / "status.json"
    env.status.write_text(json.dumps(mac_status(str(env.address))))
    # A tailscale for the gateway to find, which it never runs: it reads the status from the file in its own
    # process, since a busy Mac can hold any process past the gateway's 5 s read, and a failed read takes the
    # address away, ends the phone's connections and closes the pairing window.
    tailscale = env.bin / "tailscale"
    tailscale.write_text(f"#!/bin/sh\nexec /bin/cat '{env.status}'\n")
    tailscale.chmod(0o700)
    env.panel, env.pairing = free_port(), free_port()
    env.page = folder / "page.html"
    env.page.write_text("<h1>agents</h1>")
    return env


async def mac_up(env, listeners):
    """Starts the daemon's page server and its end of the link, then the gateway, which listens once turned on."""
    env.port = await env.server.start()
    env.server.heartbeat_task.cancel()
    listeners.say(f"daemon page server listening at 127.0.0.1:{env.port}")
    # launchd names the gateway's process once it is spawned, for every link_up after.
    env.launchd = StandInLaunchd(None)
    await link_up(env)
    env.gateway = launched_gateway(env.home, env.bin, env.panel, env.pairing, tailscale_status_file=env.status)
    env.launchd.pid = env.gateway.process.pid
    listeners.say(f"gateway started, to listen at {env.address}:{env.panel} (panel) and "
                  f"{env.address}:{env.pairing} (pairing) once turned on")


def record_requests(app, received):
    """Writes each request a phone makes of `app` into `received` as it is answered: its method, its target, its body
    and the answer's status."""
    route = app.route

    def recorded(method, target, body, asker):
        answered = route(method, target, body, asker)

        def record(status):
            if asker is not sidebar.FROM_MAC:
                parts = urlsplit(target)
                asked = parts.path + (f"?{parts.query}" if parts.query else "")
                received.append((method, asked, json.loads(body) if body else None, status))

        if not asyncio.iscoroutine(answered):
            record(answered[0])
            return answered

        async def once_typed():
            # An answer's reply comes once its keys are typed (Sidebar._answered).
            reply = await answered
            record(reply[0])
            return reply
        return once_typed()

    app.route = recorded


async def pairing_link(env):
    """The open window's QR, read as the camera reads it -> the link the UI test pastes."""
    async def scan():
        while True:
            shown = await row(env)
            env.last_qr = (shown["window"] or {}).get("qr")
            if shown["status"] == "ready" and env.last_qr is not None and "png" in env.last_qr:
                try:
                    return read_back(env.tmp, base64.b64decode(shown["window"]["qr"]["png"])).split("\n")[1]
                except subprocess.TimeoutExpired:
                    # The QR reader is held to 5 s, which a busy Mac can outlast; the next try reads it again.
                    pass
            await asyncio.sleep(0.1)
    try:
        link = await asyncio.wait_for(scan(), 30)
    except TimeoutError:
        raise AssertionError(f"no QR to read within 30 s; the window's QR last read {env.last_qr}") from None
    assert f"t={env.address}" in urlsplit(link).query, f"the QR names no tailnet address {env.address}: {link}"
    return link


async def allow(env, number):
    """Allows the waiting request once the Mac shows the same six digits the phone printed."""
    shown = await row_until(env, lambda shown: (shown["window"] or {}).get("request") is not None, 60)
    request = shown["window"]["request"]
    assert (request["number"], request["state"]) == (number, "pending"), f"the Mac shows {request}, the phone {number}"
    allowed = await page_request(env, "POST", "/phone/allow", json.dumps({"pending": request["pending"]}).encode())
    assert allowed.startswith(b"HTTP/1.1 200 OK\r\n"), allowed


async def link_up(env):
    """Starts the daemon's link to the gateway's socket; it connects once the gateway runs."""
    env.listener = await sidebar.start_phone_link(env.server, env.bridge._phone_changed, env.logs.append,
                                                  env.launchd.job_pid, folder=link_folder(env.home))
    env.presence = env.listener.presence


async def panel_down(env):
    """The daemon's end of the link as its process ending leaves it: daemon.sock accepts nothing, and the presence
    connection and any phone's live stream are gone, which stop() alone lets run on."""
    env.listener.listener.close()
    env.listener._end_live_streams()
    if env.presence._writer is not None:
        env.presence._writer.close()
    await env.listener.stop()


#: The steps the UI test asks the host for, in its order: the panel goes down for the held update, then for Rebuild.
STEPS = ("link", "windows-closed", "windows-closed-again", "question-asked", "question-gone", "accounts-off", "taskmaster-on", "taskmaster-off-on-the-mac", "taskmaster-on-again", "panel-off", "panel-on", "panel-off-again", "panel-on-again")


def windows_offered(env, offer):
    """An offer of windows iTerm2 closed put on the frame, or with None taken off it, and pushed as a rebuild does."""
    if offer is None:
        del env.bridge.latest["closed_windows"]
    else:
        env.bridge.latest["closed_windows"] = {"windows": 1, "panes": 3, "offer": offer}
    env.server.broadcast(sidebar.sse_frame(env.bridge.latest))


def review_asks(env, question):
    """The api-review card at rest, or with a `question` asked now, pushed as a rebuild pushes a frame."""
    row = next(row for row in env.bridge.latest["groups"][0]["rows"] if row["session_id"] == "s-review")
    if question is None:
        del row["blocked_since"], row["question"]
        row["state"] = "idle"
    else:
        row.update(state="blocked", blocked_since=int(time.time()), question=question)
    env.server.broadcast(sidebar.sse_frame(env.bridge.latest))


def no_account_active(env):
    """Claude Code logged in to a login no stored account holds: every account inactive and the login live, pushed to
    the phone as a rebuild pushes a frame, so Limits offers to add it."""
    store = env.bridge.latest["accounts"]
    for account in store["accounts"]:
        account["active"] = False
    store["active"], store["live"] = None, LOGIN
    env.server.broadcast(sidebar.sse_frame(env.bridge.latest))


def with_taskmaster(env, folder):
    """The daemon's own taskmaster over a record of the run's: one question it answered on the api-review card, whose
    session sits in a folder of its own, and one it left to the owner there."""
    project, transcript = folder / "api-review", folder / "api-review.jsonl"
    project.mkdir()
    transcript.touch()
    duty = env.app.duty = env.bridge.duty
    duty.record = taskmaster.Record(folder / "taskmaster.jsonl")
    duty.changed = lambda: asyncio.ensure_future(taskmaster_framed(env))
    kept = dict(session=ANSWERED, transcript=str(transcript), folder=str(project))
    duty.record.append(taskmaster.Entry(
        id="toolu_left", at=time.time() - 900, outcome="left", code="owner", reason="It deletes data.", snapshot=None,
        questions=[{"question": "Drop the old table?"}], **kept))
    duty.record.append(taskmaster.Entry(
        id=ANSWER, at=time.time() - 600, outcome="answered",
        questions=[{"question": "Which client goes first?", "option": "The web client (Recommended)", "sure": 91,
                    "effect": "undoable", "reason": "It has the tests."}],
        snapshot=taskmaster.Snapshot(ref="refs/agents-sidebar/one", commit="2222222", root="/work/api",
                                     branch="feat/clients", head="1111111", main="main", main_at="3333333"), **kept))
    env.reviewer = {"session_id": "s-review", "provider": "claude", "conversation": ANSWERED, "path": str(project),
                    "transcript": str(transcript)}


async def taskmaster_framed(env):
    """Puts the taskmaster on the frame as a rebuild does, from the settings and its record, and pushes the frame."""
    rows = env.bridge.latest["groups"][0]["rows"]
    for row in rows:
        row.pop("taskmaster", None)
        row.pop("taskmaster_left", None)
    await env.app.duty.step(env.bridge.latest, rows, [env.reviewer], sidebar.load_settings(env.settings))
    env.server.broadcast(sidebar.sse_frame(env.bridge.latest))


async def take_steps(env, steps, listeners):
    """Takes each step the UI test asks for: the pairing link once the app can take it, two offers of closed windows, a
    question asked by a card and gone again, every stored account made inactive, the taskmaster's setting on the frame, as the phone saves it and once as the Mac does, then the daemon's link to the gateway down, then up again, twice."""
    for name in STEPS:
        while not (steps / name).exists():
            await asyncio.sleep(0.1)
        if name == "link":
            await turned_on(env)
            link = await pairing_link(env)
            listeners.say(f"gateway listening at {env.address}:{env.panel} and {env.address}:{env.pairing}: its QR read")
            (steps / "link.done").write_text(link)
            env.taken.append(name)
            continue
        if name == "windows-closed":
            windows_offered(env, OFFERS[0])
        elif name == "windows-closed-again":
            windows_offered(env, OFFERS[1])
        elif name == "question-asked":
            review_asks(env, ASKED)
        elif name == "question-gone":
            review_asks(env, None)
        elif name == "accounts-off":
            no_account_active(env)
        elif name in ("taskmaster-on", "taskmaster-on-again"):
            await taskmaster_framed(env)
        elif name == "taskmaster-off-on-the-mac":
            sidebar.save_settings({"taskmaster": False, "taskmaster_sureness": 90}, env.settings)
            env.bridge.latest["settings_rev"] += 1
            await taskmaster_framed(env)
        elif name in ("panel-off", "panel-off-again"):
            await panel_down(env)
            await until(lambda: env.presence.current() is None, 20)
        else:
            await link_up(env)
            await until(lambda: env.presence.current() is not None, 20)
        env.taken.append(name)
        (steps / f"{name}.done").touch()


def located_photo(folder):
    """PHOTO with an Exif APP1 after its JFIF APP0, as a camera writes one: taken on 15 July 2031 (PHOTO_TAKEN), which
    no photo the Simulator ships with is, so the UI test finds it by that date, and at 45 30' N -> its path."""
    tiff = (b"MM\x00\x2a\x00\x00\x00\x08"
            # IFD0: the Exif IFD at 38 and the GPS IFD at 76.
            + b"\x00\x02" + b"\x87\x69\x00\x04\x00\x00\x00\x01\x00\x00\x00\x26"
            + b"\x88\x25\x00\x04\x00\x00\x00\x01\x00\x00\x00\x4c" + b"\x00\x00\x00\x00"
            # The Exif IFD: DateTimeOriginal's 20 characters at 56.
            + b"\x00\x01" + b"\x90\x03\x00\x02\x00\x00\x00\x14\x00\x00\x00\x38" + b"\x00\x00\x00\x00"
            + PHOTO_TAKEN + b"\x00"
            # The GPS IFD: GPSLatitudeRef "N", and GPSLatitude's three rationals at 106.
            + b"\x00\x02" + b"\x00\x01\x00\x02\x00\x00\x00\x02N\x00\x00\x00"
            + b"\x00\x02\x00\x05\x00\x00\x00\x03\x00\x00\x00\x6a" + b"\x00\x00\x00\x00"
            + b"".join(number.to_bytes(4, "big") for number in (45, 1, 30, 1, 0, 1)))
    assert len(tiff) == 130, len(tiff)
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + (len(payload) + 2).to_bytes(2, "big") + payload
    plain = PHOTO.read_bytes()
    after_jfif = 4 + int.from_bytes(plain[4:6], "big")
    located = plain[:after_jfif] + app1 + plain[after_jfif:]
    assert phone_photo.check_jpeg(located) == "the photo carries metadata (APP1)", phone_photo.check_jpeg(located)
    path = folder / "located.jpg"
    path.write_bytes(located)
    return path


def jpeg_size(body):
    """A baseline JPEG's (width, height), from its SOF0."""
    at = 2
    while body[at + 1] != 0xC0:
        at += 2 + int.from_bytes(body[at + 2:at + 4], "big")
    return int.from_bytes(body[at + 7:at + 9], "big"), int.from_bytes(body[at + 5:at + 7], "big")


def photo_typed(done, session_id):
    """The one stroke a photo typed into `session_id`'s pane, checked: @, the photo's quoted path in the folder and a
    space, a file that holds the library's photo at its own size with its location gone and passes the Mac's check
    -> the stroke, as `done` records it."""
    strokes = [entry for entry in done if entry[1] == "typed" and entry[2].startswith("@")]
    assert [entry[0] for entry in strokes] == [session_id], f"the photo strokes were {strokes}"
    [stroke] = strokes
    folder = phone_photo.photo_folder()
    match = re.fullmatch(f'@"{re.escape(str(folder))}/([a-z]{{20}}\\.jpg)" ', stroke[2])
    assert match, f"the stroke {stroke[2]!r} names no photo of {folder}"
    body = (folder / match[1]).read_bytes()
    assert phone_photo.check_jpeg(body) is None, phone_photo.check_jpeg(body)
    assert b"Exif" not in body and jpeg_size(body) == PHOTO_SIZE, (len(body), jpeg_size(body))
    return stroke


def photo_folders(patch, home):
    """The daemon's photo folder under the spare HOME the gateway runs with, as the gateway reaches it, and the parts of
    it that macOS makes in a real home, so the gateway makes only its own."""
    patch.setattr(phone_photo, "HOME", home)
    folder = home
    for part in phone_photo.FOLDER_PARTS[:-phone_photo.MADE_PARTS]:
        folder = folder / part
        folder.mkdir(mode=0o700)


async def photo_in_library(udid, folder, listeners):
    """Adds located_photo to the Simulator's library, for the test to choose."""
    await ran(["xcrun", "simctl", "addmedia", udid, str(located_photo(folder))], 120)
    listeners.say(f"simulator {udid}: the located photo added to its library")


def new_simulator(listeners, name="actions-ui-e2e"):
    """A new iPhone Simulator named `name`, on the newest iOS runtime this Mac's Xcode has for it -> its udid."""
    udid = subprocess.run(["xcrun", "simctl", "create", name, "iPhone 17"],
                          capture_output=True, text=True, check=True, timeout=120).stdout.strip()
    listeners.say(f"simulator {udid} created")
    return udid


async def booted(udid):
    """Boots the Simulator and enrolls Face ID. Each simctl runs in this task, so a run cancelled during the boot (a
    Ctrl-C) has ended it before the teardown shuts the Simulator down and deletes it."""
    await ran(["xcrun", "simctl", "boot", udid], 300)
    await ran(["xcrun", "simctl", "bootstatus", udid, "-b"], 600)
    for argv in (["-s", "com.apple.BiometricKit.enrollmentChanged", "1"],
                 ["-p", "com.apple.BiometricKit.enrollmentChanged"]):
        await ran(["xcrun", "simctl", "spawn", udid, "notifyutil", *argv], 180)


async def taken_down(env, logs, listeners, own=()):
    """Takes down what a run started, whichever parts it reached: the gateway first, so nothing listens at the LAN
    address while the rest goes, then the Simulator, the daemon's link and page server, the driver's `own` steps, the
    load sampling, the logs to keep and the run's folder. Every step is attempted whatever the one before it did, and
    the ones that failed are raised together at the end, each by its name (e2e_teardown.attempted)."""
    def stop_gateway():
        if env.gateway is not None:
            env.gateway.kill()
            listeners.say(f"gateway stopped: {env.address}:{env.panel} and {env.address}:{env.pairing} closed")

    def keep_gateway_log():
        if env.gateway is not None:
            (logs / "gateway.log").write_text("\n".join(env.gateway.lines) + "\n")

    def shut_simulator_down():
        if env.udid is not None:
            # A Simulator that never booted answers non-zero, and the delete below takes it either way.
            subprocess.run(["xcrun", "simctl", "shutdown", env.udid], capture_output=True, timeout=120)

    def delete_simulator():
        if env.udid is not None:
            subprocess.run(["xcrun", "simctl", "delete", env.udid], check=True, timeout=120)
            listeners.say(f"simulator {env.udid} deleted")

    async def stop_link():
        if env.listener is not None:
            await env.listener.stop()

    async def close_page_server():
        if env.port is not None:
            env.server.listener.close()
            await env.server.listener.wait_closed()
            listeners.say(f"daemon page server at 127.0.0.1:{env.port} closed")

    def keep_logs():
        for kept in ("failed.png", "failed.txt"):
            if (env.tmp / "steps" / kept).exists():
                shutil.copy(env.tmp / "steps" / kept, logs / kept)
        (logs / "link.log").write_text("".join(f"{line}\n" for line in env.logs))
        daemon_log = Path(sidebar.STATUS_DIR) / "daemon.log"
        if daemon_log.exists():
            shutil.copy(daemon_log, logs / "daemon.log")

    await attempted([("stop the gateway", stop_gateway), ("keep the gateway's log", keep_gateway_log),
                     ("shut the Simulator down", shut_simulator_down), ("delete the Simulator", delete_simulator),
                     ("stop the daemon's link", stop_link), ("close the daemon's page server", close_page_server),
                     *own,
                     ("stop sampling the load", env.sampling.cancel), ("keep the run's logs", keep_logs),
                     ("remove the run's folder", lambda: shutil.rmtree(env.tmp))], listeners.say)


async def sample_load(path):
    """Writes the Mac's 1-, 5- and 15-minute load every 15 s, for a run that fails to say how busy the Mac was."""
    with path.open("w") as stream:
        while True:
            stream.write(f"{time.strftime('%H:%M:%S')} {' '.join(f'{load:.2f}' for load in os.getloadavg())}\n")
            stream.flush()
            await asyncio.sleep(LOAD_SAMPLE_SECONDS)


async def load_settled(listeners):
    """Waits until every 15 s sample of the 1-minute load has read under SETTLED_LOAD for a minute, so the daemon, the
    gateway and the pairing start on a Mac the Simulator's boot no longer holds; fails once SETTLE_LIMIT_SECONDS pass."""
    started = time.monotonic()
    low_since = None
    while True:
        load, now = os.getloadavg()[0], time.monotonic()
        if load >= SETTLED_LOAD:
            low_since = None
        elif low_since is None:
            low_since = now
        if low_since is not None and now - low_since >= 60:
            listeners.say(f"load settled {now - started:.0f} s after the boot: the 1-minute load read under "
                          f"{SETTLED_LOAD} for a minute, last {load:.2f}")
            return
        if now - started >= SETTLE_LIMIT_SECONDS:
            raise AssertionError(f"the Mac's load had not settled {now - started:.0f} s after the Simulator booted: the "
                                 f"1-minute load last read {load:.2f}, and it must read under {SETTLED_LOAD} for a "
                                 f"minute; the run did not start the daemon and the gateway under load (see load.log)")
        await asyncio.sleep(LOAD_SAMPLE_SECONDS)


async def run_ui_test(env, derived, udid, steps, log, only="AgentsSidebarUITests/PanelActionUITests"):
    """xcodebuild test-without-building for the UI test class `only`, allowing the pairing as the test prints its
    number -> its exit status."""
    test_env = {**os.environ, "TEST_RUNNER_E2E_STEPS": str(steps)}
    process = await asyncio.create_subprocess_exec(
        "xcodebuild", "test-without-building", "-project", str(ROOT / "phone-app" / "AgentsSidebar.xcodeproj"),
        "-scheme", "AgentsSidebar", "-destination", f"id={udid}", "-derivedDataPath", str(derived),
        f"-only-testing:{only}", "-parallel-testing-enabled", "NO",
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, env=test_env)
    allowing = None
    with log.open("w") as stream:
        async for raw in process.stdout:
            line = raw.decode(errors="replace")
            stream.write(line)
            stream.flush()
            if line.startswith("PAIRING-NUMBER: ") and allowing is None:
                allowing = asyncio.ensure_future(allow(env, line.split(": ", 1)[1].strip()))
    status = await process.wait()
    assert allowing is not None, "the UI test never printed its pairing number"
    await allowing
    return status


async def watch_row(env, path):
    """Writes the Mobile access row each time it changes, for a run that fails to say what the Mac showed."""
    last = None
    with path.open("w") as stream:
        while True:
            try:
                shown = await row(env)
            except (OSError, AssertionError) as error:
                shown = {"unread": repr(error)}
            if shown != last:
                stream.write(f"{time.strftime('%H:%M:%S')} {json.dumps(shown, sort_keys=True)}\n")
                stream.flush()
                last = shown
            await asyncio.sleep(1)


def staged(fixture, folder, tty):
    """The fixture frame with the cards and offers the tray's other requests need: a partnered pair whose api card has a
    listener and sits on the terminal `tty`, where the photo's stroke finds its agent and whose project has four commands, an exited agent to resume, a second gate to refuse, a multi-select question, a set of two, the cache card
    and the gate card free to link, an update and a contested tab status -> (frame, the rows the daemon resumes from).
    The fixture stays as tests/test_rebuild.py pins it."""
    frame = copy.deepcopy(fixture)
    agents = frame["groups"][0]
    assert agents["name"] == "AGENTS", agents["name"]
    cache = next(row for row in agents["rows"] if row["session_id"] == "s-luna")
    del cache["link_refusal"]
    # A Codex multi-select shows options on the lead's card but takes its answer in the pane.
    mate = next(row for row in agents["rows"] if row["session_id"] == "s-mate")
    mate.pop("working_since")
    mate.update(state="blocked", blocked_since=1789480900, provider="openai",
                question={"question": "Which checks?", "options": ["Lint", "Build"], "multi": True})
    off = "linking is off in Settings"

    def card(session_id, label, tab, **fields):
        return {"depth": 0, "label": label, "position": tab, "remote": None, "session_id": session_id, "tab_id": tab,
                "window_id": "w1", **fields}

    agents["rows"] += [
        card("s-api", "api", "t5", state="idle", idle_since=1789479600, model="Opus 5", link_refusal=off,
             partner={"side": "upper", "with": "s-review"}, tty=tty,
             ports=[{**LISTENER, "program": "node", "addresses": ["127.0.0.1"], "kind": "js"}], effort="high",
             details={"cost": 4.206, "lines_added": 1204, "lines_removed": 340, "thinking": True},
             context_readable=True, commands=[{"name": name, "description": None} for name in ("test", "lint", "docs", "seed")]),
        card("s-review", "api-review", "t6", state="idle", idle_since=1789479600, model="Opus 5", link_refusal=off,
             partner={"side": "lower", "with": "s-api"}),
        card("s-old", "old-run", "t7", state="exited", resumable=True, link_refusal=off),
        card("s-gate", "deploy", "t8", state="blocked", blocked_since=1789480900,
             question={"id": "gate-2", "summary": "git push", "tool": "Bash"}),
        card("s-draft", "notes", "t11", state="blocked", blocked_since=1789480900, tty=tty, tmux_pane="%17",
             question={"question": "Which format?", "options": ["Markdown", "Plain text"]}, link_refusal=off),
        card("s-ticks", "palette", "t9", state="blocked", blocked_since=1789480900, question=TICKED, link_refusal=off),
        card("s-set", "sizer", "t10", state="blocked", blocked_since=1789480900, question={**SET[0], "more": 1, "set": SET},
             link_refusal=off),
    ]
    frame["partners"] = [{"id": "p-api", "upper": "s-api", "lower": "s-review", "open": None}]
    frame["update"] = "2026.12.9"
    frame["tab_status"] = "contested"
    ran_in = folder / "old-run"
    ran_in.mkdir()
    resumable = [{"session_id": "s-old", "agent_state": "exited", "job_name": "-zsh", "path": str(ran_in),
                  "provider": "claude", "conversation": RESUMED, "saved": True}]
    return frame, resumable


def standing_in(calls, windows_gone):
    """What the daemon's routes past /action call to take effect, each recording what it was asked into `calls` and
    answering as the daemon's own does: none of them reaches this Mac's Keychain, git, Claude Code or processes.
    `windows_gone` takes the offer of closed windows off the frame -> Sidebar's keyword arguments."""
    def restore_fn(asker, offer):
        calls.append(("restore", offer))
        windows_gone()
        return {"windows": 1, "panes": 3, "resumed": 2, "shells": [], "stopped": None, "window_ids": ["w9"]}

    def dismiss_fn(offer):
        calls.append(("dismiss", offer))
        windows_gone()

    def accounts_fn(op, request, check):
        calls.append(("accounts", request))
        return {"switch": {"id": "acct-2", "name": "spare"}, "rename": {"id": "acct-2", "name": "laptop"},
                "read": {"id": None, "name": "accounts"}, "add": {"id": "acct-4", "name": LOGIN}}[op]

    def update_fn(check):
        calls.append(("update",))
        return True, ""

    def statusline_fn():
        calls.append(("statusline",))

    def hand_over_fn():
        calls.append(("tab-status",))
        return 3

    def context_fn(session_id):
        calls.append(("context", session_id))
        return CONTEXT

    def link_fn(source, target):
        calls.append(("link", source, target))
        return {"id": "link-1"}

    def untie_fn(pane):
        calls.append(("untie", pane))

    def review_fn(pane):
        calls.append(("review", pane))

    def github_fn(page, check):
        calls.append(("github", page))

    def past_fn():
        calls.append(("past",))
        return [{"kind": "claude", "name": "notes", "path": "/Users/example/notes", "conversation": REOPENED,
                 "title": "Fix the flaky test", "at": int(time.time()) - 3600}]

    def reopen_fn(kind, path, conversation, asker):
        calls.append(("reopen", kind, path, conversation))

    def stop_port_fn(pid, port, started_at, asker):
        calls.append(("stop-port", pid, port, started_at))

    def open_port_fn(pid, port, started_at, asker):
        calls.append(("open-port", pid, port, started_at))

    def activity_fn(days):
        calls.append(("activity", days))
        return {"generated_at": int(time.time()),
                "days": [{"date": "2026-12-04", "codex": [],
                          "claude": [{"project": "/Users/example/api", "scratch": False, "conversations": 2, "prompts": 5,
                                      "lines": {"added": 40, "removed": 3}, "prs": 1,
                                      "tokens": {"input": 400, "output": 800, "cache_write": 0, "cache_read": 9000}}]},
                         {"date": "2026-12-03", "claude": [],
                          "codex": [{"project": "/Users/example/api", "scratch": False, "turns": 3, "rollouts": 1,
                                     "tokens": {"total": 900, "cached_input": 0}}]}],
                "projects": [{"project": "/Users/example/api", "sessions": 3, "prs": 1}],
                "commits": [{"project": "/Users/example/api", "days": {"2026-12-03": 2, "2026-12-04": 7}}],
                "unread": []}

    return dict(accounts_fn=accounts_fn, update_fn=update_fn, statusline_fn=statusline_fn, hand_over_fn=hand_over_fn,
                context_fn=context_fn, link_fn=link_fn, untie_fn=untie_fn, review_fn=review_fn, github_fn=github_fn,
                past_fn=past_fn, reopen_fn=reopen_fn, stop_port_fn=stop_port_fn, open_port_fn=open_port_fn,
                activity_fn=activity_fn, restore_fn=restore_fn, dismiss_fn=dismiss_fn)


def held_rebuild(env):
    """The panel's Rebuild: the first holds the daemon's loop past the app's wait, the next returns at once."""
    def rebuild():
        env.rebuilds += 1
        if env.rebuilds == 1:
            time.sleep(REBUILD_HELD_SECONDS)
    return rebuild


def report_draft(patch, bridge):
    prompt_box = bridge.prompt_box

    def reported_box(row, conversation, verb, checks):
        if row and row["session_id"] == "s-draft" and "s-draft" not in bridge.stashed:
            return "draft"
        return prompt_box(row, conversation, verb, checks)

    patch.setattr(bridge, "prompt_box", reported_box)


async def main(derived, logs):
    logs.mkdir(parents=True, exist_ok=True)
    listeners = Listeners(logs / "listeners.log")
    done, received, calls = [], [], []
    with (pytest.MonkeyPatch.context() as patch, spare_home() as home,
          agent_on_a_terminal(False) as (agent_pid, agent_tty)):
        folder = Path(tempfile.mkdtemp(prefix="actions-e2e-"))
        isolated(patch, folder)
        photo_folders(patch, home)
        frame, resumable = staged(json.loads(FRAME.read_text()), folder, agent_tty)
        env = stand_in_mac(patch, home, folder)
        env.rebuilds = 0
        # A Restore runs in a worker thread; the frame it changes goes out on the loop.
        loop = asyncio.get_running_loop()
        app = sidebar.Sidebar(TOKEN, env.page, lambda: bridge.frame(),
                              lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text,
                                                                                              asker)),
                              settings_path=env.settings, rebuild_fn=held_rebuild(env),
                              photo_fn=lambda session_id, name, asker, **options: bridge.type_photo(session_id, name, asker, **options),
                              **standing_in(calls, lambda: loop.call_soon_threadsafe(windows_offered, env, None)))
        record_requests(app, received)
        env.app, env.server = app, sidebar.Server(app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        bridge.app = Panes(frame, done, agent_pid)
        bridge.latest = frame
        bridge.rows = resumable
        report_draft(patch, bridge)

        async def no_rebuild():
            done.append(("panel", "rebuilt"))

        bridge.rebuild = no_rebuild
        with_taskmaster(env, folder)
        await taskmaster_framed(env)
        env.sampling = asyncio.ensure_future(sample_load(logs / "load.log"))
        try:
            env.udid = new_simulator(listeners)
            await booted(env.udid)
            listeners.say(f"simulator {env.udid} booted")
            await load_settled(listeners)
            await photo_in_library(env.udid, folder, listeners)
            await mac_up(env, listeners)
            watching = asyncio.ensure_future(watch_row(env, logs / "phone-row.log"))
            steps = folder / "steps"
            steps.mkdir()
            stepping = asyncio.ensure_future(take_steps(env, steps, listeners))
            status = await run_ui_test(env, derived, env.udid, steps, logs / "xcodebuild.log")
            assert status == 0, f"PanelActionUITests exited {status}; see {logs / 'xcodebuild.log'}"
            await asyncio.wait_for(stepping, 5)
            watching.cancel()
            check(env, done, received, calls)
            print("PANEL-ACTIONS-E2E: passed", flush=True)
        finally:
            await taken_down(env, logs, listeners, own=[
                ("keep what reached the daemon", lambda: (logs / "reached.json").write_text(
                    json.dumps({"received": received, "done": done, "calls": calls}, indent=1)))])


def check(env, done, received, calls):
    """What reached the daemon from the phone, in order, what the daemon did to each pane, and what each route past
    /action was asked to do. An /action answers before its effect runs, and a refused one only logs: `done` is what
    shows that each took effect."""
    posts = [(path, body, status) for method, path, body, status in received if method == "POST"]
    left, right = "\x1b[D", "\x1b[C"
    expected = [
        ("/closed-windows/restore", {"offer": OFFERS[0]}, 200),
        ("/closed-windows/dismiss", {"offer": OFFERS[1]}, 200),
        # api-review dragged onto api, the card it is linked with: untied from it, then in its place. The three cards the
        # frame lifts were never remembered.
        ("/untie", {"pane": "s-review"}, 200),
        ("/settings", {"order": "hand", "hand_order": ["api-review", "api", "old-run", "deploy", "notes", "palette", "sizer",
                                                       "web-shop", "atlas", "cache"]}, 200),
        ("/action", {"session_id": "s-luna", "verb": "focus"}, 200),
        ("/action", {"session_id": "s-luna", "verb": "prompt", "text": "/compact\n"}, 200),
        ("/action", {"session_id": "s-luna", "verb": "prompt", "text": "run the tests\n"}, 200),
        ("/link", {"from": "s-luna", "to": "s-gate"}, 200),
        ("/action", {"session_id": "s9", "verb": "prompt", "text": "/compact\n"}, 409),
        ("/action", {"session_id": "s9", "verb": "answer", "text": json.dumps({"gate": "yes", "id": "gate-1"})}, 200),
        ("/action", {"session_id": "s9", "verb": "close"}, 200),
        # A chip on the api card, then the command the list's filter left.
        ("/action", {"session_id": "s-api", "verb": "prompt", "text": "/test\n"}, 200),
        ("/action", {"session_id": "s-api", "verb": "prompt", "text": "/seed\n"}, 200),
        ("/review", {"pane": "s-api"}, 200),
        ("/untie", {"pane": "s-api"}, 200),
        ("/context", {"session_id": "s-api"}, 200),
        ("/action", {"session_id": "s-api", "verb": "prompt", "text": "/rotate\n"}, 200),
        ("/action", {"session_id": "s-api", "verb": "prompt", "text": "/clear\n"}, 200),
        ("/open-port", LISTENER, 200),
        ("/stop-port", LISTENER, 200),
        ("/action", {"session_id": "s-old", "verb": "resume"}, 200),
        ("/action", {"session_id": "s-gate", "verb": "answer", "text": json.dumps({"gate": "no", "id": "gate-2"})}, 200),
        ("/action", {"session_id": "s-mate", "verb": "focus"}, 200),
        ("/action", {"session_id": "s-ask", "verb": "answer",
                     "text": json.dumps({"pick": 2, "question": "Redis or SQLite?"})}, 200),
        ("/action", {"session_id": "s-draft", "verb": "answer",
                     "text": json.dumps({"pick": 1, "question": "Which format?"})}, 409),
        ("/action", {"session_id": "s-draft", "verb": "answer",
                     "text": json.dumps({"pick": 1, "question": "Which format?"})}, 409),
        ("/action", {"session_id": "s-draft", "verb": "stash"}, 200),
        ("/action", {"session_id": "s-ticks", "verb": "answer",
                     "text": json.dumps({"pick": [1, 3], "question": "Which colours?"})}, 200),
        ("/action", {"session_id": "s-set", "verb": "answer",
                     "text": json.dumps({"pick": 2, "question": "Pick a colour", "step": 0})}, 200),
        ("/action", {"session_id": "s-set", "verb": "answer",
                     "text": json.dumps({"pick": 1, "question": "Pick a colour", "step": 1})}, 200),
        ("/action", {"session_id": "s-set", "verb": "answer",
                     "text": json.dumps({"pick": 1, "question": "Pick a colour", "step": "submit"})}, 200),
        ("/accounts", {"op": "switch", "account_id": "acct-2"}, 200),
        ("/accounts", {"op": "rename", "account_id": "acct-2", "alias": "laptop"}, 200),
        ("/accounts", {"op": "read"}, 200),
        ("/settings", {"auto_switch": True}, 200),
        ("/accounts", {"op": "add"}, 200),
        ("/settings", {"taskmaster": True}, 200),
        ("/settings", {"taskmaster_wait": 30}, 200),
        # The words typed before their page closed were sent by the Save that followed, once.
        ("/settings", {"taskmaster_prompt": "Leave main to me."}, 200),
        ("/taskmaster", {"op": "go_back", "session": "s-review", "id": ANSWER}, 200),
        # On again after the Mac switched it off under the open page.
        ("/settings", {"taskmaster": True}, 200),
        ("/taskmaster", {"op": "leave", "session": "s-review", "on": True}, 200),
        ("/taskmaster", {"op": "leave", "session": "s-review", "on": False}, 200),
        # The update held while the panel was down never reached it, and a tap on its toast sent nothing: the hold once
        # the panel was back sent it, once.
        ("/update", None, 200),
        ("/statusline", None, 200),
        ("/tab-status", None, 200),
        ("/settings", {"sound": False}, 200),
        # The stepper's step, and the rail's drag and flick; the vertical drags after them saved nothing.
        ("/settings", {"ui_scale": 1.1}, 200),
        ("/settings", {"context_threshold": 60}, 200),
        ("/settings", {"context_threshold": 80}, 200),
        ("/settings", {"order": "name"}, 200),
        ("/settings", {"project_commands": "off"}, 200),
        ("/reopen", {"kind": "claude", "path": "/Users/example/notes", "conversation": REOPENED}, 200),
        ("/settings", {"activity_cache": True}, 200),
        ("/github", {"page": "repository"}, 200),
        ("/rebuild", None, 200),
        ("/rebuild", None, 200),
    ]
    # An answer's text is JSON the daemon parses: compared parsed, whatever its key order.
    got = [(path, {**body, "text": json.loads(body["text"])} if body and body.get("verb") == "answer" else body, status)
           for path, body, status in posts]
    want = [(path, {**body, "text": json.loads(body["text"])} if body and body.get("verb") == "answer" else body, status)
            for path, body, status in expected]
    assert got == want, f"the daemon received\n{json.dumps(got, indent=1)}\nnot\n{json.dumps(want, indent=1)}"
    # The settings are read each time the sheet opens, and the taskmaster's days again while its page is open; the
    # other reads once each.
    reads = [(path, status) for method, path, body, status in received if method == "GET"]
    repeated = [("/settings", 200), ("/taskmaster", 200)]
    assert all(read in reads for read in repeated), reads
    assert [read for read in reads if read not in repeated] == [("/past", 200), ("/activity?days=7", 200)], reads
    # The keys are tests/test_answer.py's, test_pick_any.py's and test_question_set.py's for the same clicks; the photo
    # chosen from the api card's tray is typed after its context read, as one stroke.
    photo = photo_typed(done, "s-api")
    assert done == [
        ("s-luna", "activate", True, True), ("panel", "rebuilt"),
        ("s-luna", "typed", "/compact"), ("s-luna", "typed", "\r"),
        ("s-luna", "typed", "run the tests"), ("s-luna", "typed", "\r"),
        ("s9", "typed", "1"),
        ("s9", "close", True),
        ("s-api", "typed", "/test"), ("s-api", "typed", "\r"),
        ("s-api", "typed", "/seed"), ("s-api", "typed", "\r"),
        photo,
        ("s-api", "typed", "/rotate"), ("s-api", "typed", "\r"),
        ("s-api", "typed", "/clear"), ("s-api", "typed", "\r"),
        ("s-old", "typed", f"claude --resume {RESUMED}\n"), ("s-old", "activate", True, True), ("panel", "rebuilt"),
        ("s-gate", "typed", "\x1b"),
        ("s-mate", "activate", True, True), ("panel", "rebuilt"),
        ("s-ask", "typed", "2"),
        ("s-draft", "typed", "\x13"),
        *[("s-ticks", "typed", key) for key in (left, "1", "3", "\t", "\r")],
        *[("s-set", "typed", key) for key in (left, left, "2", left, left, right, "1", right, right, "1")],
        ("s-review", "typed", WENT_BACK), ("s-review", "typed", "\r"),
    ], f"the daemon did {done}"
    assert calls == [
        ("restore", OFFERS[0]), ("dismiss", OFFERS[1]), ("untie", "s-review"),
        ("link", "s-luna", "s-gate"),
        ("review", "s-api"), ("untie", "s-api"), ("context", "s-api"),
        ("open-port", 4242, 5173, 1789479000), ("stop-port", 4242, 5173, 1789479000),
        ("accounts", {"op": "switch", "account_id": "acct-2"}),
        ("accounts", {"op": "rename", "account_id": "acct-2", "alias": "laptop"}),
        ("accounts", {"op": "read"}), ("accounts", {"op": "add"}),
        ("update",), ("statusline",), ("tab-status",),
        ("past",), ("reopen", "claude", "/Users/example/notes", REOPENED), ("activity", 7),
        ("github", "repository"),
    ], f"the routes were asked {calls}"
    assert env.rebuilds == 2, f"Rebuild ran {env.rebuilds} times"
    saved = json.loads(env.settings.read_text())
    assert (saved["sound"], saved["order"]) == (False, "name"), env.settings.read_text()
    assert (saved["ui_scale"], saved["sheet_folds"], saved["context_threshold"]) == (1.1, ["on_card"], 80), \
        env.settings.read_text()
    assert saved["project_commands"] == "off", env.settings.read_text()
    assert (saved["auto_switch"], saved["activity_cache"]) == (True, True), env.settings.read_text()
    assert (saved["taskmaster"], saved["taskmaster_wait"], saved["taskmaster_sureness"], saved["taskmaster_left"]) == \
        (True, 30, 90, []), env.settings.read_text()
    assert saved["taskmaster_prompt"] == "Leave main to me.", env.settings.read_text()
    assert env.taken == list(STEPS), env.taken


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2])))
