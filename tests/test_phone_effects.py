# ABOUTME: Checks that every phone route's effect runs only while the asking phone is still admitted.
# ABOUTME: Drives the real phone access, real phone askers and real sockets; a route's effect is a recording function.
import asyncio
import json
import os
import signal
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

import accounts
import phone
import phone_pairing
import sidebar
import update
from test_lease_listener import without_networks
from test_phone_listener import TOKEN, connect, exchange, json_answer, running_ports, wire
from test_phone_pairing import access_at, confirmed_phone, until
from test_ports_bridge import Quiet, log
from test_prompt_guard import App, Pane, bridge_over
from test_update import Mirror, fake_git, head, template  # noqa: F401  (template is a pytest fixture)

JSON = [("Content-Type", "application/json")]
CHANGED = (503, "application/json", b'{"error": "phone access changed"}')
PID, PORT, START = 4242, 5173, 1789646400
OFFER = "a" * 64
WINDOWS_BODY = json.dumps({"offer": OFFER}).encode()
LISTENER_BODY = json.dumps({"pid": PID, "port": PORT, "started_at": START}).encode()

# Route -> (a body that reaches its effect, the effect's recorded call for an asker, its success answer).
# /settings has no effect function: its effect is the settings file, checked by file. So is /taskmaster's, which then
# tells the taskmaster.
EFFECTS = {
    "/settings": (b'{"ui_scale":1.3}', None, None),
    "/taskmaster": (b'{"op":"leave","session":"abc","on":true}', lambda asker: ("/taskmaster",), {"ok": True}),
    "/closed-windows/restore": (WINDOWS_BODY, lambda asker: ("/closed-windows/restore", asker, OFFER), {"ok": True}),
    "/closed-windows/dismiss": (WINDOWS_BODY, lambda asker: ("/closed-windows/dismiss", OFFER), {"ok": True}),
    "/action": (b'{"verb":"focus","session_id":"abc"}', lambda asker: ("/action", "abc", "focus", None, asker), {"ok": True}),
    "/accounts": (b'{"op":"read"}', lambda asker: ("/accounts", "read", {"op": "read"}, sidebar.AdmissionCheck(asker)), {"ok": True, "account": None}),
    "/update": (b"{}", lambda asker: ("/update", sidebar.AdmissionCheck(asker)), {"ok": True}),
    "/statusline": (b"{}", lambda asker: ("/statusline",), {"ok": True}),
    "/tab-status": (b"{}", lambda asker: ("/tab-status",), {"ok": True, "removed": 3}),
    "/context": (b'{"session_id":"abc"}', lambda asker: ("/context", "abc"), {"ok": True, "context": None}),
    "/reopen": (b'{"kind":"cs","path":"/tmp/project"}', lambda asker: ("/reopen", "cs", "/tmp/project", None, asker), {"ok": True}),
    "/link": (b'{"from":"pane-a","to":"pane-b"}', lambda asker: ("/link", "pane-a", "pane-b"), {"ok": True, "link": None}),
    "/untie": (b'{"pane":"pane-a"}', lambda asker: ("/untie", "pane-a"), {"ok": True}),
    "/review": (b'{"pane":"pane-a"}', lambda asker: ("/review", "pane-a"), {"ok": True}),
    "/stop-port": (LISTENER_BODY, lambda asker: ("/stop-port", PID, PORT, START, asker), {"ok": True}),
    "/open-port": (LISTENER_BODY, lambda asker: ("/open-port", PID, PORT, START, asker), {"ok": True}),
    "/github": (b'{"page":"repository"}', lambda asker: ("/github", "repository", sidebar.AdmissionCheck(asker)), {"ok": True}),
    "/rebuild": (b"{}", lambda asker: ("/rebuild",), {"ok": True}),
    "/page-error": (b'{"error":"boom"}', lambda asker: ("/page-error", "boom"), {"ok": True}),
}
PATHS = sorted(EFFECTS)

# Route -> a body its own validation refuses, and the refusal.
MALFORMED = {
    "/settings": (b"[", "malformed body"),
    "/taskmaster": (b"{}", "malformed body"),
    "/action": (b"[]", "malformed body"),
    "/accounts": (b"[]", "malformed body"),
    "/context": (b"{}", "a context read needs a session_id"),
    "/reopen": (b"{}", "unknown row"),
    "/link": (b"{}", "a link needs from and to"),
    "/untie": (b"{}", "an untie needs a pane"),
    "/review": (b"{}", "a review needs a pane"),
    "/stop-port": (b"{}", "unknown listener"),
    "/open-port": (b"{}", "unknown listener"),
    "/github": (b"{}", "a GitHub page is repository or releases"),
    "/page-error": (b"{}", "a page error needs an error string"),
}


@asynccontextmanager
async def two_phones(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        env.first = await confirmed_phone(env)
        env.second = await confirmed_phone(env)
        env.calls = []

        def recording(path, result=None):
            def effect(*args):
                env.calls.append((path, *args))
                return result
            return effect

        env.settings = tmp_path / "settings.json"
        env.app = sidebar.Sidebar(
            "panel-token-placeholder", tmp_path / "page.html", lambda: {"groups": []}, recording("/action"),
            settings_path=env.settings, accounts_fn=recording("/accounts"), update_fn=recording("/update", (True, "")),
            statusline_fn=recording("/statusline"), hand_over_fn=recording("/tab-status", 3),
            restore_fn=recording("/closed-windows/restore"), dismiss_fn=recording("/closed-windows/dismiss"),
            context_fn=recording("/context"), link_fn=recording("/link"), github_fn=recording("/github"),
            untie_fn=recording("/untie"), review_fn=recording("/review"), reopen_fn=recording("/reopen"),
            stop_port_fn=recording("/stop-port"), open_port_fn=recording("/open-port"),
            rebuild_fn=recording("/rebuild"), log_fn=recording("/page-error"))
        env.app.duty = SimpleNamespace(folder={"abc": "/tmp/project"}.get, changed=recording("/taskmaster"))
        yield env


def lose_admission(env, how):
    if how == "forget":
        assert env.access.forget(env.second) is True
    else:
        env.access.suspend("identity unavailable")


def assert_effect_ran(env, path, asker, answer):
    body, call, success = EFFECTS[path]
    if path == "/settings":
        expected = sidebar.load_settings(env.settings)
        assert expected["ui_scale"] == 1.3
        # The networks turned on are the Mac's alone to see.
        shown = expected if asker is sidebar.FROM_MAC else without_networks(expected)
        assert answer == (200, "application/json", json.dumps(shown).encode())
        assert env.calls == []
    else:
        assert answer == (200, "application/json", json.dumps(success).encode())
        assert env.calls == [call(asker)]
        if path == "/taskmaster":
            assert sidebar.load_settings(env.settings)["taskmaster_left"] == ["/tmp/project"]


def test_every_post_route_of_the_phone_matrix_has_its_effect_listed():
    assert set(EFFECTS) == {path for method, path in phone.ROUTES if method == "POST"}


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["forget", "suspend"])
@pytest.mark.parametrize("path", PATHS)
async def test_a_phone_that_lost_admission_reaches_no_effect(tmp_path, monkeypatch, path, how):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        lose_admission(env, how)
        assert env.app.route("POST", path, EFFECTS[path][0], asker) == CHANGED
        assert env.calls == []
        assert env.settings.exists() is False


@pytest.mark.asyncio
@pytest.mark.parametrize("path", PATHS)
async def test_a_current_phone_reaches_the_effect_once(tmp_path, monkeypatch, path):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        assert_effect_ran(env, path, asker, env.app.route("POST", path, EFFECTS[path][0], asker))


@pytest.mark.asyncio
@pytest.mark.parametrize("path", PATHS)
async def test_the_mac_reaches_every_effect_with_phone_access_suspended(tmp_path, monkeypatch, path):
    async with two_phones(tmp_path, monkeypatch) as env:
        lose_admission(env, "forget")
        lose_admission(env, "suspend")
        asker = sidebar.FROM_MAC
        assert_effect_ran(env, path, asker, env.app.route("POST", path, EFFECTS[path][0], asker))


@pytest.mark.asyncio
@pytest.mark.parametrize("path", sorted(MALFORMED))
async def test_a_malformed_body_is_refused_before_the_admission_check(tmp_path, monkeypatch, path):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        lose_admission(env, "forget")
        body, reason = MALFORMED[path]
        assert env.app.route("POST", path, body, asker) == (400, "application/json", json.dumps({"error": reason}).encode())
        assert env.calls == []


@pytest.mark.asyncio
async def test_uninstall_is_refused_to_a_phone_at_the_route(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        assert env.app.route("POST", "/uninstall", b"{}", asker) == (
            403, "application/json", b'{"error": "uninstall stays on the Mac"}')
        assert env.app.uninstall_job is None


LISTENING_CHILD = """
import socket, time
server = socket.socket()
server.bind(("127.0.0.1", 0))
server.listen(1)
print(server.getsockname()[1], flush=True)
time.sleep(60)
"""


class StartAtLastCheck(int):
    """A process start. Bridge.stop_port compares it last among its checks,
    so its comparison runs `land` on the loop, between the checks and the kill."""

    def __new__(cls, value, loop, land):
        self = super().__new__(cls, value)
        self.loop, self.land = loop, land
        return self

    def __ne__(self, other):
        asyncio.run_coroutine_threadsafe(self.land(), self.loop).result(5)
        return int.__ne__(self, other)


@asynccontextmanager
async def bridge_over_a_real_listener():
    child = subprocess.Popen([sys.executable, "-c", LISTENING_CHILD], stdout=subprocess.PIPE, text=True)
    try:
        port = int(child.stdout.readline())
        lstart = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(child.pid)], capture_output=True, text=True,
                                timeout=5, env={**os.environ, "LC_ALL": "C"}).stdout
        bridge = sidebar.Bridge(None, Quiet())
        bridge.loop = asyncio.get_running_loop()
        bridge.rows = []
        bridge.latest = {"groups": []}
        bridge.ports = {(child.pid, port, sidebar.process_start(lstart)): {"program": "listener"}}
        yield bridge, child, port, sidebar.process_start(lstart)
    finally:
        child.kill()
        child.wait()
        child.stdout.close()


@pytest.mark.asyncio
async def test_a_forget_between_the_checks_and_the_kill_sends_no_signal(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env, bridge_over_a_real_listener() as (bridge, child, port, start):
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)

        async def forget():
            lose_admission(env, "forget")

        with pytest.raises(sidebar.PhoneAccessChanged):
            await asyncio.to_thread(bridge.stop_port, child.pid, port,
                                    StartAtLastCheck(start, asyncio.get_running_loop(), forget), asker)
        assert bridge.stopped == set()
        with pytest.raises(subprocess.TimeoutExpired):
            await asyncio.to_thread(child.wait, 0.3)


@pytest.mark.asyncio
async def test_a_stop_for_a_phone_still_admitted_at_the_kill_terminates_the_listener(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env, bridge_over_a_real_listener() as (bridge, child, port, start):
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)

        async def nothing():
            pass

        await asyncio.to_thread(bridge.stop_port, child.pid, port,
                                StartAtLastCheck(start, asyncio.get_running_loop(), nothing), asker)
        assert await asyncio.to_thread(child.wait, 5) == -signal.SIGTERM
        assert bridge.stopped == {(child.pid, port, start)}
        assert log() == [f"stop-port {child.pid} :{port} listener"]


@pytest.mark.asyncio
@pytest.mark.parametrize("forgets", [True, False])
async def test_an_installed_update_answers_and_restarts_whether_or_not_its_phone_is_still_admitted(tmp_path, capsys, forgets):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        loop = asyncio.get_running_loop()

        async def forget_the_other():
            assert env.access.forget("pairing-1") is True

        def take(check):
            if forgets:
                asyncio.run_coroutine_threadsafe(forget_the_other(), loop).result(2)
            return True, ""

        restarted = []
        env.app.update_fn = take
        env.server.restart_fn = lambda: restarted.append("restart")
        # A Forget of any phone shuts every request lease, this phone's among them: its update installed and the
        # daemon restarts all the same, and its answer is the lease's end.
        answer = (json_answer(503, {"error": "phone access changed"}, compact=False) if forgets
                  else json_answer(200, {"ok": True}, compact=False))
        assert await exchange(env, "POST", "/update", b"{}", headers=JSON) == answer
        await until(lambda: env.ports.connections == set())
        await until(lambda: restarted != [])
        assert restarted == ["restart"]


@pytest.mark.asyncio
async def test_the_macs_update_restarts_with_phone_access_suspended(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=1) as env:
        restarted = []
        env.app.update_fn = lambda check: (True, "")
        env.server.restart_fn = lambda: restarted.append("restart")
        env.access.suspend("identity unavailable")
        reader, writer = await asyncio.open_connection("127.0.0.1", env.local_port)
        env.writers.append(writer)
        writer.write(wire("POST", "/update?token=" + TOKEN, b"{}", [("Host", f"127.0.0.1:{env.local_port}")]))
        await writer.drain()
        assert await asyncio.wait_for(reader.read(), 2) == json_answer(200, {"ok": True}, compact=False)
        await until(lambda: restarted == ["restart"])


@pytest.mark.asyncio
@pytest.mark.parametrize("loses", ["its own Forget", "a suspension"])
async def test_an_installed_update_restarts_when_the_phone_that_asked_loses_its_own_admission_during_the_install(
        tmp_path, capsys, loses):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        loop = asyncio.get_running_loop()
        installed, restarted = [], []

        async def lose():
            if loses == "its own Forget":
                assert env.access.forget("pairing-0") is True
            else:
                env.access.suspend(phone_pairing.SuspendCause.RESETTING)

        def take(check):
            asyncio.run_coroutine_threadsafe(lose(), loop).result(2)
            # The connection's task is cancelled by now; the install goes on in this thread.
            time.sleep(0.1)
            installed.append("installed")
            return True, ""

        env.app.update_fn = take
        env.server.restart_fn = lambda: restarted.append("restart")
        assert await exchange(env, "POST", "/update", b"{}", headers=JSON) == b""
        await until(lambda: restarted == ["restart"])
        assert installed == ["installed"]
        await asyncio.sleep(0.2)
        assert restarted == ["restart"]


@pytest.mark.asyncio
async def test_a_pull_that_did_not_install_does_not_restart_when_the_phone_that_asked_loses_its_admission(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        loop = asyncio.get_running_loop()
        answered, restarted = [], []

        async def forget_the_asker():
            assert env.access.forget("pairing-0") is True

        def take(check):
            asyncio.run_coroutine_threadsafe(forget_the_asker(), loop).result(2)
            answered.append("refused")
            return False, "the release could not be verified\n"

        env.app.update_fn = take
        env.server.restart_fn = lambda: restarted.append("restart")
        assert await exchange(env, "POST", "/update", b"{}", headers=JSON) == b""
        await until(lambda: answered == ["refused"])
        await asyncio.sleep(0.2)
        assert restarted == []
        assert capsys.readouterr().out == "sidebar: update refused:\nthe release could not be verified\n\n"


@pytest.mark.asyncio
async def test_an_installed_update_restarts_when_the_connection_that_asked_is_gone_before_the_answer(tmp_path, capsys):
    async with running_ports(tmp_path, capsys, paired=1) as env:
        loop = asyncio.get_running_loop()
        restarted = []
        reader, writer = await connect(env, env.phones[0])

        def take(check):
            loop.call_soon_threadsafe(writer.transport.abort)
            # Long enough for the server's side to see the connection lost before its answer is written.
            time.sleep(0.3)
            return True, ""

        env.app.update_fn = take
        env.server.restart_fn = lambda: restarted.append("restart")
        writer.write(wire("POST", "/update", b"{}", JSON))
        await writer.drain()
        await until(lambda: restarted == ["restart"])


SWITCH = b'{"op":"switch","account_id":"acct-1"}'
SWITCHED = {"id": "acct-1", "name": "home"}


def lose_admission_from_a_thread(env, how, loop):
    async def lose():
        lose_admission(env, how)
    asyncio.run_coroutine_threadsafe(lose(), loop).result(2)


def real_meters(env, root):
    """Real meters with their real lock; the Keychain and network behind the lock record instead."""
    meters = accounts.AccountMeters(root / "accounts.json", "test-service", ("test-service", "live"),
                                    root / "claude.json", claude_dir=str(root / ".claude"))
    env.switched, env.ticked, env.read = [], [], []

    def switch_locked(account_id, now, why, auto):
        env.switched.append((account_id, why, auto))
        return SWITCHED

    meters._switch_locked = switch_locked
    meters.tick = lambda now, auto=False, models=None, recent=None: env.ticked.append(models)
    meters._tick = lambda now: env.read.append(now)
    entered = threading.Event()

    def signals_entry(method):
        def entering(*args):
            entered.set()
            return method(*args)
        return entering

    meters.switch, meters.read_now = signals_entry(meters.switch), signals_entry(meters.read_now)
    env.entered = entered
    bridge = sidebar.Bridge(None, Quiet(), meters)
    bridge.models_for_switching = lambda: (None, None)
    bridge.check_release = lambda: None
    env.app.accounts_fn = bridge.account_op
    return meters, bridge


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["forget", "suspend"])
@pytest.mark.parametrize("body", [SWITCH, b'{"op":"read"}'])
async def test_an_account_op_waiting_for_the_meter_lock_stops_when_the_phone_loses_admission(tmp_path, monkeypatch, how, body):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        meters, _ = real_meters(env, tmp_path)
        with meters._one_at_a_time:
            worker = asyncio.create_task(asyncio.to_thread(env.app.route, "POST", "/accounts", body, asker))
            await until(env.entered.is_set)
            lose_admission(env, how)
        assert await worker == CHANGED
        assert (env.switched, env.read, env.ticked) == ([], [], [])


@pytest.mark.asyncio
async def test_a_switch_behind_the_lock_still_runs_for_a_phone_that_stays_admitted(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        meters, _ = real_meters(env, tmp_path)
        with meters._one_at_a_time:
            worker = asyncio.create_task(asyncio.to_thread(env.app.route, "POST", "/accounts", SWITCH, asker))
            await until(env.entered.is_set)
        assert await worker == (200, "application/json", json.dumps({"ok": True, "account": SWITCHED}).encode())
        assert env.switched == [("acct-1", None, False)]
        assert env.ticked == [None]


@pytest.mark.asyncio
async def test_a_read_stops_when_the_phone_loses_admission_during_the_release_check(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        _, bridge = real_meters(env, tmp_path)
        loop = asyncio.get_running_loop()
        bridge.check_release = lambda: lose_admission_from_a_thread(env, "forget", loop)
        assert await asyncio.to_thread(env.app.route, "POST", "/accounts", b'{"op":"read"}', asker) == CHANGED
        assert env.read == []


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["forget", "suspend"])
async def test_a_switch_that_happened_is_answered_and_its_tick_is_skipped_once_the_phone_is_out(tmp_path, monkeypatch, how):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        meters, _ = real_meters(env, tmp_path)
        loop = asyncio.get_running_loop()
        record_switch = meters._switch_locked

        def switch_then_lose(*args, **kwargs):
            result = record_switch(*args, **kwargs)
            lose_admission_from_a_thread(env, how, loop)
            return result

        meters._switch_locked = switch_then_lose
        answer = await asyncio.to_thread(env.app.route, "POST", "/accounts", SWITCH, asker)
        assert answer == (200, "application/json", json.dumps({"ok": True, "account": SWITCHED}).encode())
        assert env.switched == [("acct-1", None, False)]
        assert env.ticked == []


async def reached(flag):
    """A shim's git commands can take seconds each under an endpoint agent."""
    async def wait():
        while not flag.exists():
            await asyncio.sleep(0.01)
    await asyncio.wait_for(wait(), 60)


def pausing_git(root, on, then):
    """A git shim that, on the command `on`, says so and waits for the test before `then`."""
    reached_flag, go = root / "shim-reached", root / "shim-go"
    return fake_git(root, f"""case " $* " in
  *" {on} "*) touch "{reached_flag}"; while [ ! -f "{go}" ]; do sleep 0.02; done ;;
esac
{then}
"""), reached_flag, go


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["forget", "suspend"])
@pytest.mark.parametrize("history", ["continues", "rewritten"])
async def test_an_update_stops_before_the_checkout_moves_when_the_phone_loses_admission(tmp_path, monkeypatch, template, how, history):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        root = tmp_path / "mirror"
        root.mkdir()
        mirror = Mirror(root, template)
        if history == "continues":
            mirror.publish("2026.9.20")
        else:
            mirror.rewrite("2026.9.20")
        before = head(mirror.here)
        git, flag, go = pausing_git(root, "fetch", 'exec /usr/bin/env git "$@"')
        env.app.update_fn = lambda check: update.take(mirror.here, "2026.9.20", check, git=str(git))
        worker = asyncio.create_task(asyncio.to_thread(env.app.route, "POST", "/update", b"{}", asker))
        try:
            await reached(flag)
            lose_admission(env, how)
        finally:
            go.touch()
        assert await worker == CHANGED
        assert head(mirror.here) == before
        assert (mirror.here / "VERSION").read_text() == "2026.9.19\n"
        assert (mirror.here / "marker").exists() is False
        assert update.RUNNING.locked() is False


GITHUB_PAGE = b'{"page":"repository"}'


@pytest.mark.asyncio
@pytest.mark.parametrize(("how", "answer", "opened"), [
    ("forget", CHANGED, []),
    ("suspend", CHANGED, []),
    (None, (200, "application/json", b'{"ok": true}'), [["open", "https://github.com/example/repo"]]),
])
async def test_a_github_page_opens_only_for_a_phone_admitted_after_the_origin_read(tmp_path, monkeypatch, how, answer, opened):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        git, flag, go = pausing_git(tmp_path, "get-url", "echo https://github.com/example/repo.git")
        ran = []

        def run(argv, **kwargs):
            ran.append(argv)

        env.app.github_fn = lambda page, check: update.open_github(update.origin(tmp_path, git=str(git)), page, check, run=run)
        worker = asyncio.create_task(asyncio.to_thread(env.app.route, "POST", "/github", GITHUB_PAGE, asker))
        try:
            await reached(flag)
            if how is not None:
                lose_admission(env, how)
        finally:
            go.touch()
        assert await worker == answer
        assert ran == opened


def typing_pane(during_typing):
    class TypingPane(Pane):
        session_id = "abc"

        def __init__(self):
            super().__init__()
            self.activated = []

        async def async_send_text(self, text, suppress_broadcast=False):
            await super().async_send_text(text)
            during_typing()

        async def async_activate(self, **kwargs):
            self.activated.append(kwargs)

        async def async_get_variable(self, name):
            return "zsh"

    return TypingPane()


IN_FRONT = {"select_tab": True, "order_window_front": True}
CONVERSATION = "11111111-2222-3333-4444-555555555555"


async def rebuilt_nothing():
    pass


@pytest.mark.asyncio
@pytest.mark.parametrize(("forgets", "activated"), [(True, []), (False, [IN_FRONT])])
async def test_a_resume_is_brought_forward_only_while_its_phone_is_still_admitted(tmp_path, monkeypatch, forgets, activated):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        bridge = bridge_over(monkeypatch, tmp_path, "idle")
        pane = typing_pane(lambda: lose_admission(env, "forget") if forgets else None)
        bridge.app = App(pane)
        bridge.rebuild = rebuilt_nothing
        bridge.rows = resume_row(str(tmp_path))
        command = sidebar.resume_command(str(tmp_path), "claude", CONVERSATION)
        await bridge.act("abc", "resume", None, asker)
        assert pane.typed == [command + "\n"]
        assert pane.activated == activated
        assert list(bridge.resuming) == ["abc"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("forgets", "activated"), [(True, []), (False, [IN_FRONT])])
async def test_a_reopened_tab_is_brought_forward_only_while_its_phone_is_still_admitted(tmp_path, monkeypatch, forgets, activated):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        bridge = bridge_over(monkeypatch, tmp_path, "idle")
        pane = typing_pane(lambda: lose_admission(env, "forget") if forgets else None)

        class Window:
            async def async_create_tab(self, profile_customizations):
                assert profile_customizations.values == {
                    "Custom Command": '"No"', "Custom Directory": '"Yes"', "Working Directory": json.dumps(str(tmp_path))}
                return SimpleNamespace(current_session=pane)

        class Terminal(App):
            current_terminal_window = Window()

        bridge.app = Terminal(pane)
        await bridge.open_tab_and_type(str(tmp_path), "cs .", asker)
        assert pane.typed == ["cs .\n"]
        assert pane.activated == activated


@pytest.mark.asyncio
async def test_a_stop_refused_at_the_kill_answers_503_and_sends_no_signal(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env, bridge_over_a_real_listener() as (bridge, child, port, start):
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        loop = asyncio.get_running_loop()

        async def forget():
            lose_admission(env, "forget")

        env.app.stop_port_fn = lambda pid, port_, started_at, asker_: bridge.stop_port(
            pid, port_, StartAtLastCheck(started_at, loop, forget), asker_)
        body = json.dumps({"pid": child.pid, "port": port, "started_at": start}).encode()
        assert await asyncio.to_thread(env.app.route, "POST", "/stop-port", body, asker) == CHANGED
        assert bridge.stopped == set()
        with pytest.raises(subprocess.TimeoutExpired):
            await asyncio.to_thread(child.wait, 0.3)


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["forget", "suspend"])
async def test_a_phone_asker_built_after_the_loss_is_refused(tmp_path, monkeypatch, how):
    async with two_phones(tmp_path, monkeypatch) as env:
        if how == "forget":
            assert env.access.forget(env.first) is True
        else:
            env.access.suspend("identity unavailable")
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        assert asker.admits() is False
        assert env.app.route("POST", "/action", EFFECTS["/action"][0], asker) == CHANGED
        assert env.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("how", "answer"), [
    ("own-forget", b""),
    ("suspend", b""),
    ("other-forget", json_answer(503, {"error": "phone access changed"}, compact=False)),
])
async def test_what_a_request_in_flight_is_answered_when_its_phone_loses_admission(tmp_path, capsys, how, answer):
    async with running_ports(tmp_path, capsys, paired=2) as env:
        started, release = threading.Event(), threading.Event()
        ran = []

        def blocking(op, request, check):
            started.set()
            release.wait(5)
            ran.append(op)
            check()
            ran.append("write")

        env.app.accounts_fn = blocking

        async def lose_while_it_runs():
            while not started.is_set():
                await asyncio.sleep(0.01)
            if how == "own-forget":
                assert env.access.forget("pairing-0") is True
            elif how == "other-forget":
                assert env.access.forget("pairing-1") is True
            else:
                env.access.suspend("identity unavailable")
            await asyncio.sleep(0.05)
            release.set()

        losing = asyncio.create_task(lose_while_it_runs())
        try:
            assert await exchange(env, "POST", "/accounts", b'{"op":"read"}', headers=JSON) == answer
            await losing
            await until(lambda: ran == ["read"])
        finally:
            release.set()


def resume_row(path):
    return [{"session_id": "abc", "path": path, "provider": "claude", "conversation": CONVERSATION,
             "job_name": "zsh", "agent_state": "exited", "saved": True}]


@pytest.mark.asyncio
async def test_a_resume_cancelled_while_typing_gives_the_cards_resume_back(tmp_path, monkeypatch):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        bridge = bridge_over(monkeypatch, tmp_path, "idle")
        typing = asyncio.Event()

        class HungPane(Pane):
            async def async_send_text(self, text, suppress_broadcast=False):
                typing.set()
                await asyncio.sleep(5)

        bridge.app = App(HungPane())
        bridge.rows = resume_row(str(tmp_path))
        task = asker.dispatch(bridge.act("abc", "resume", None, asker))
        await asyncio.wait_for(typing.wait(), 1)
        assert env.access.forget(env.first) is True
        await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled() is True
        assert bridge.app.pane.typed == []
        assert bridge.resuming == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("rebuilt_during_typing", [False, True])
async def test_a_resume_whose_typing_raises_gives_the_cards_resume_back(tmp_path, monkeypatch, rebuilt_during_typing):
    async with two_phones(tmp_path, monkeypatch) as env:
        asker = phone_pairing.FromPhone(env.access, env.first, env.access.generation)
        bridge = bridge_over(monkeypatch, tmp_path, "idle")

        class DeadPane(Pane):
            async def async_send_text(self, text, suppress_broadcast=False):
                if rebuilt_during_typing:
                    bridge.resuming = {}
                raise ConnectionError("the pane closed")

        bridge.app = App(DeadPane())
        bridge.rows = resume_row(str(tmp_path))
        with pytest.raises(ConnectionError) as raised:
            await bridge.act("abc", "resume", None, asker)
        assert str(raised.value) == "the pane closed"
        assert bridge.resuming == {}


