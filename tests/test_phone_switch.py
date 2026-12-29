# ABOUTME: Turns phone access on and off through the gateway's runtime and reads the Settings row it answers.
# ABOUTME: Real lock, identity, records, sockets, daemon link and osascript; a tailscale script on PATH prints the status.
import asyncio
import base64
import ipaddress
import json
import os
import shutil
import socket
import ssl
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from types import SimpleNamespace

import pytest

import phone
import phone_gateway
import phone_network
import phone_pairing
import phone_ports
import phone_qr
import phone_records
import phone_runtime
import phone_tailnet
import sidebar
from gateway_peer import StandInLaunchd
from gateway_process import free_port
from test_integration import server_message
from test_phone import pairing_certificate, request_head, status_data
from test_phone_qr import read_back
from test_phone_rebind import other_address
from local_network_outputs import (EN0, EN11, HOSTNAMES, LIST, NO_LOCAL_NETWORK, ON_ROUTER, RECORDED, ROUTER_HARDWARE,
                                   SHOW_HOSTNAMES, UTUN4, UTUN8, recorded, services_answers, show)
from test_phone_tailnet import status_script

TOKEN = "panel-token-placeholder"
OFF = {"status": "off", "detail": None, "window": None, "ended": None, "phones": []}
#: GET /phone while off: the row, no network, since nothing is read, and no phone, key or sender for notices.
OFF_PAGE = {**OFF, "network": None, "push": {"phones": 0, "keys": [], "sender": False, "error": None}}


async def settled(predicate, seconds=5):
    async def wait():
        while not predicate():
            await asyncio.sleep(0.01)
    await asyncio.wait_for(wait(), seconds)


async def awaited(predicate, seconds=10):
    """Waits up to `seconds` for the predicate, then leaves it to the assertions that follow to say what holds."""
    with suppress(asyncio.TimeoutError):
        await settled(predicate, seconds)


def mac_status(address="127.0.0.1"):
    status = status_data()
    status["Self"]["TailscaleIPs"] = [address]
    return status


@asynccontextmanager
async def switch_at(tmp_path, monkeypatch, status=None, tailscale=True, panel_port=None, pairing_port=None, start=True,
                    local=NO_LOCAL_NETWORK):
    env = SimpleNamespace(root=tmp_path, logs=[], revs=[], writers=[])
    # The local network as recorded output answers it, never this Mac's scutil: no Wi-Fi or Ethernet router unless
    # the test names another; a test changes env.local to move the Mac.
    env.local = dict(local)
    env.commands = []
    monkeypatch.setattr(phone_network, "run_command",
                        lambda argv, seconds, stdin: (env.commands.append((tuple(argv), stdin))
                                                      or recorded(env.local)(argv, seconds, stdin)))
    env.bin = tmp_path / "bin"
    env.bin.mkdir()
    env.script = status_script(env.bin)
    env.status = mac_status() if status is None else status
    env.script.output.write_text(json.dumps(env.status))
    if not tailscale:
        env.script.binary.rename(tmp_path / "tailscale-elsewhere")
    monkeypatch.setenv("PATH", str(env.bin))
    monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 0.05)
    monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 0.05)
    monkeypatch.setattr(phone_tailnet, "READ_SECONDS", 0)
    page = tmp_path / "page.html"
    page.write_text("<h1>agents</h1>")
    env.app = sidebar.Sidebar(TOKEN, page, lambda: {"groups": []}, lambda *args: None,
                              settings_path=tmp_path / "settings.json")
    env.server = sidebar.Server(env.app)
    await env.server.start()
    env.server.heartbeat_task.cancel()
    # The daemon's end of the link, in a folder short enough for a socket path, and the gateway's link to it.
    env.folder = Path(tempfile.mkdtemp(prefix="link-", dir="/tmp"))
    env.presence = sidebar.Presence(lambda: env.presence_changed(), env.logs.append)
    env.presence_changed = lambda: None
    env.app.phone_on.value = True
    # This process's DaemonLink is the gateway, so launchd names this process.
    env.listener = sidebar.LeaseListener(env.server, env.presence, env.app.phone_on, env.logs.append,
                                         StandInLaunchd(os.getpid()).job_pid, folder=env.folder)
    assert isinstance(await env.listener.start(), sidebar.LinkListening)
    env.link = phone_gateway.DaemonLink(env.folder, env.logs.append)
    said = env.link.changed

    def changed():
        env.revs.append(env.switch.rev)
        said()

    env.link.changed = changed
    env.switch = phone_runtime.PhoneRuntime(env.link, env.logs.append, env.app.settings_path, "2026.11.10",
                                            panel_port=free_port() if panel_port is None else panel_port,
                                            pairing_port=free_port() if pairing_port is None else pairing_port)
    present = asyncio.ensure_future(env.link.presence(env.switch.state))
    await settled(lambda: env.presence.current() is not None)
    # gateway.sock, as the gateway serves it, and the daemon's proxy to it: a saved setting reaches the runtime
    # as the daemon sends it, by /switch.
    env.control = phone_gateway.ControlListener("2026.11.10", env.switch.reread, env.switch.switched,
                                                env.switch.routes(), env.logs.append, folder=env.folder)
    assert isinstance(await env.control.start(), phone_gateway.ControlListening)
    env.app.phone_proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=env.folder)
    if start:
        env.switch.start()
    env.row = env.switch.row
    try:
        yield env
    finally:
        for writer in env.writers:
            writer.close()
        # Off in the file too: a /switch still on its way from a save reads the file when it lands.
        sidebar.save_settings({"phone_access": False}, env.app.settings_path)
        env.switch.want(False)
        try:
            await settled(lambda: env.switch.row() == OFF and env.switch.idle(), seconds=3)
        except asyncio.TimeoutError:
            raise AssertionError(f"phone access was not off 3 s after the setting said so: {env.switch.row()}") from None
        assert env.switch.access is None
        # The gateway holds the records lock for its whole run, Off included, and lets it go at its stop.
        if env.switch.lock is not None:
            assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
        await asyncio.wait_for(env.switch.stop(), 5)
        lock = phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE)
        assert isinstance(lock, phone_records.HeldLock)
        lock.release()
        present.cancel()
        await asyncio.gather(present, return_exceptions=True)
        await env.control.stop()
        await env.listener.stop()
        shutil.rmtree(env.folder)
        env.server.listener.close()
        await env.server.listener.wait_closed()
        await asyncio.gather(env.server.heartbeat_task, return_exceptions=True)


def listener(env, address="127.0.0.1"):
    """The gateway's listener at `address`, whose ports are bound there."""
    return env.switch.ports.listeners[ipaddress.IPv4Address(str(address))]


def cause_of(env):
    """Why the last reading gave no tailnet address, as the row's network part names it; None while it gave one."""
    cause = (env.switch.network() or {}).get("tailnet_cause")
    return None if cause is None else cause["status"]


def page_route(env, method, path, body=b""):
    """One of the page's phone routes, as the daemon forwards it to the gateway -> (status, content type, body)."""
    reply = env.switch.routes()[method, path](body)
    return reply.status, reply.content_type, reply.body


def presence_wait(task):
    """Whether `task` is presence's wait for the next change of the row, which it starts anew after each change:
    the same in kind and number before and after a change, never the same object."""
    return task.get_coro().__qualname__ == "Event.wait"


def census(tasks):
    """What runs: every task but presence's wait as itself, and presence's waits by their number."""
    return ({task for task in tasks if not task.done() and not presence_wait(task)},
            sum(1 for task in tasks if not task.done() and presence_wait(task)))


def write_status(env, change=None):
    status = json.loads(json.dumps(env.status))
    if change is not None:
        change(status)
    env.script.output.write_text(json.dumps(status))
    return status


def window_code(env):
    return env.switch.access.state()["window"]["code"]


async def turned_on(env, status="ready"):
    env.switch.want(True)
    await settled(lambda: env.row()["status"] == status)
    return env.row()


def record_for(env, label="Work iPhone", created=None, seen_after=None):
    """A record created now, or at `created`. `seen_after` puts its last_seen that many seconds past its
    created, so a phone seen is verified whatever the clock did while the certificate was made; with none
    the phone was never seen."""
    folder = env.root / f"phone-{label.replace(' ', '-')}"
    folder.mkdir()
    cert = pairing_certificate(folder, ["basicConstraints=critical,CA:FALSE"])
    certificate = phone.check_certificate(cert.read_text())
    assert isinstance(certificate, phone.PhoneCertificate)
    now = int(time.time()) if created is None else created
    record = phone_records.Record(f"pairing-{label.replace(' ', '-')}", certificate, label, now,
                                  now if seen_after is None else now + seen_after)
    return SimpleNamespace(record=record, cert=cert, key=folder / "key.pem")


def write_records(*records):
    phone_runtime.PHONE_RECORDS_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    assert phone_records.write_records(phone_runtime.PHONE_RECORDS_FILE, list(records)) == phone_records.Landed()


def test_phone_access_is_a_setting_that_defaults_off(tmp_path):
    assert sidebar.DEFAULT_SETTINGS["phone_access"] is False
    path = tmp_path / "settings.json"
    assert sidebar.load_settings(path)["phone_access"] is False
    assert sidebar.save_settings({"phone_access": True}, path)["phone_access"] is True
    assert sidebar.load_settings(path)["phone_access"] is True


def test_gateway_tries_the_app_then_both_homebrew_locations(tmp_path, monkeypatch):
    from runpy import run_path

    paths = run_path(phone_ports.__file__)["TAILSCALE_PATHS"]
    assert paths == (Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
                     Path("/opt/homebrew/bin/tailscale"), Path("/usr/local/bin/tailscale"))
    monkeypatch.setenv("PATH", str(tmp_path))
    candidates = [tmp_path / str(i) for i in range(len(paths))]
    monkeypatch.setattr(phone_ports, "TAILSCALE_PATHS", candidates)
    for path in candidates:
        path.touch(mode=0o600)
    assert phone_ports.tailscale_binary() is None
    for path in reversed(candidates):
        path.chmod(0o700)
        assert phone_ports.tailscale_binary() == path


def test_the_phone_paths_of_a_test_are_its_own():
    home = os.path.expanduser("~")
    for path in (phone_runtime.PHONE_LOCK_FILE, phone_runtime.PHONE_RECORDS_FILE, phone_runtime.PHONE_IDENTITY_FOLDER):
        assert not str(path).startswith(os.path.join(home, ".config")), path
    assert phone_ports.TAILSCALE_PATHS == ()


@pytest.mark.asyncio
async def test_the_row_reads_off_until_the_setting_turns_on(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        assert env.row() == OFF
        assert page_route(env, "GET", "/phone", b"") == (
            200, "application/json", json.dumps(OFF_PAGE).encode())
        assert env.revs == []


@pytest.mark.asyncio
async def test_on_with_no_pairing_opens_the_first_window_and_off_closes_everything(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        env.switch.want(True)
        await settled(lambda: env.row()["status"] != "off")
        assert env.row() == {**OFF, "status": "checking"}
        not_open_at = {"clock": time.time()}

        def window_open():
            access = env.switch.access
            if access is not None and access.pairing_window() is not None:
                return True
            not_open_at["clock"] = time.time()
            return False

        await settled(window_open)
        open_by = time.time()
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
        row = env.row()
        png = base64.b64decode(row["window"]["qr"]["png"])
        code = window_code(env)
        ports = env.switch.ports
        assert read_back(tmp_path, png) == "1\n" + phone_qr.pairing_string(
            local=None, hostname=None, tailnet=phone_tailnet.ipaddress.IPv4Address("127.0.0.1"),
            panel_port=ports.panel_port, pairing_port=ports.pairing_port, key_sha256=env.switch.identity.spki_sha256,
            code=code) + "\n"
        assert int(not_open_at["clock"]) + 300 <= row["window"]["closes_at"] <= int(open_by) + 301
        assert row == {"status": "ready", "detail": None, "window": {
            "qr": row["window"]["qr"], "closes_at": row["window"]["closes_at"], "request": None},
            "ended": None, "phones": []}
        assert (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").exists()
        assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
        assert env.switch.access is not None
        panel, pairing = ports.panel_port, ports.pairing_port
        revs = list(env.revs)
        assert revs == sorted(set(revs)) and revs[-1] == env.switch.rev
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        assert env.revs[-1] > revs[-1]
        for port in (panel, pairing):
            with pytest.raises(ConnectionRefusedError):
                await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 1)
        assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
        assert env.logs == []


@pytest.mark.asyncio
async def test_saving_the_setting_on_the_mac_switches_phone_access_at_once(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        mac = sidebar.FROM_MAC
        assert env.app.route("POST", "/settings", b'{"phone_access": true}', mac)[0] == 200
        await settled(lambda: env.row()["status"] == "ready")
        assert env.app.route("POST", "/settings", b'{"phone_access": false}', mac)[0] == 200
        await settled(lambda: env.row() == OFF and env.switch.idle())
        assert env.switch.access is None


@pytest.mark.asyncio
async def test_on_after_off_builds_phone_access_afresh(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        first = env.switch.access
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        await turned_on(env)
        assert env.switch.access is not first
        await settled(lambda: env.row()["window"] is not None)


@pytest.mark.asyncio
async def test_another_daemon_holding_the_lock_keeps_phone_access_off(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        holder = phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE)
        assert isinstance(holder, phone_records.HeldLock)
        env.switch.start()
        try:
            assert await turned_on(env, "lock_held") == {**OFF, "status": "lock_held"}
            await asyncio.sleep(0.2)
            assert env.row() == {**OFF, "status": "lock_held"}
            assert not phone_runtime.PHONE_IDENTITY_FOLDER.exists()
            assert env.script.counter.exists() is False
        finally:
            holder.release()


@pytest.mark.asyncio
async def test_an_unreadable_identity_is_reported_and_reset_makes_a_new_one(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        phone_runtime.PHONE_IDENTITY_FOLDER.mkdir(mode=0o700, parents=True)
        key = phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
        key.write_text("not a key")
        key.chmod(0o600)
        assert await turned_on(env, "identity_unreadable") == {
            **OFF, "status": "identity_unreadable", "detail": {"reason": "cert.pem missing"}}
        await asyncio.sleep(0.2)
        assert key.read_text() == "not a key"
        assert env.script.counter.exists() is False
        assert page_route(env, "POST", "/phone/reset", b"") == (
            200, "application/json", b'{"ok": true}')
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
        assert key.read_text() != "not a key"
        assert env.switch.identity.spki_sha256 != b""


@pytest.mark.asyncio
@pytest.mark.parametrize("unreadable", ["lock", "records"])
async def test_a_lock_or_records_file_that_cannot_be_opened_reads_records_unreadable(tmp_path, monkeypatch, unreadable):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        if unreadable == "lock":
            phone_runtime.PHONE_LOCK_FILE.mkdir(parents=True)
            reason = f"open lock file: [Errno 21] Is a directory: '{phone_runtime.PHONE_LOCK_FILE}'"
        else:
            phone_runtime.PHONE_RECORDS_FILE.parent.mkdir(parents=True)
            phone_runtime.PHONE_RECORDS_FILE.write_text("not json")
            reason = f"{phone_runtime.PHONE_RECORDS_FILE} is invalid: not JSON"
        env.switch.start()
        assert await turned_on(env, "records_unreadable") == {
            **OFF, "status": "records_unreadable", "detail": {"reason": reason}}
        assert env.switch.access is None
        if unreadable == "lock":
            phone_runtime.PHONE_LOCK_FILE.rmdir()
            env.switch.want(False)
            await settled(lambda: env.row() == OFF and env.switch.idle())
            await turned_on(env)
        else:
            phone_runtime.PHONE_RECORDS_FILE.unlink()
            await settled(lambda: env.row()["status"] == "ready")
        assert env.logs == [f"phone records {'lock not taken' if unreadable == 'lock' else 'not opened'}: {reason}"]
        env.logs.clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("why", ["identity_unreadable", "no_address", "port_held"])
async def test_reset_with_nothing_listening_removes_every_pairing_before_the_new_key(tmp_path, monkeypatch, why):
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    try:
        async with switch_at(tmp_path, monkeypatch,
                             panel_port=holder.getsockname()[1] if why == "port_held" else 0) as env:
            write_records(record_for(env, seen_after=1).record)
            key = phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
            if why == "identity_unreadable":
                phone_runtime.PHONE_IDENTITY_FOLDER.mkdir(mode=0o700, parents=True)
                key.write_text("not a key")
                key.chmod(0o600)
            if why == "no_address":
                write_status(env, lambda s: s.update(BackendState="Stopped"))
            await turned_on(env, why)
            # Phone access is built at the On whatever the addresses do; an identity that cannot be read builds none.
            assert env.switch.ports is None
            assert (env.switch.access is not None) == (why != "identity_unreadable")
            old = key.read_bytes()
            assert env.switch.reset() is True
            await settled(lambda: env.switch.idle())
            assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
            assert key.read_bytes() != old
            holder.close()
            write_status(env)
            await settled(lambda: env.row()["status"] == "ready")
            assert env.row()["phones"] == []
            env.logs.clear()
    finally:
        holder.close()


@pytest.mark.asyncio
async def test_reset_with_no_phone_access_built_retries_its_records_write_until_it_lands(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        phone_runtime.PHONE_IDENTITY_FOLDER.mkdir(mode=0o700, parents=True)
        key = phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
        key.write_text("not a key")
        key.chmod(0o600)
        await turned_on(env, "identity_unreadable")
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            began = int(time.time())
            assert env.switch.reset() is True
            await settled(lambda: len(env.logs) >= 2)
            row = env.row()
            assert row == {**OFF, "status": "suspended", "detail": {"cause": "resetting", "since": row["detail"]["since"]}}
            assert began <= row["detail"]["since"] <= int(time.time())
            assert key.read_text() == "not a key"
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()


def shim_open(env, exit_code=0):
    """An `open` on the test's PATH that writes down its argv instead of opening a browser."""
    argv = env.root / "open-argv"
    shim = env.bin / "open"
    shim.write_text(f"#!{sys.executable}\nimport json, sys\nfrom pathlib import Path\n"
                    f"Path({str(argv)!r}).write_text(json.dumps(sys.argv[1:]))\n"
                    f"print('no browser', file=sys.stderr)\nsys.exit({exit_code})\n")
    shim.chmod(0o700)
    return argv


@pytest.mark.asyncio
async def test_the_tailscale_download_page_opens_through_the_daemon_at_its_fixed_address(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        argv = shim_open(env)
        mac = sidebar.FROM_MAC
        assert env.app.route("POST", "/phone/tailscale", b'{"url": "https://example.com/"}', mac) == (
            200, "application/json", b'{"ok": true}')
        assert json.loads(argv.read_text()) == ["https://tailscale.com/download"]
        argv.unlink()
        phone_asker = phone_pairing.FromPhone(None, None, 0)
        assert env.app.route("POST", "/phone/tailscale", b"", phone_asker) == (
            403, "application/json", b'{"error": "pairing is managed on the Mac"}')
        assert not argv.exists()
        shim_open(env, exit_code=1)
        assert env.app.route("POST", "/phone/tailscale", b"", mac) == (
            409, "application/json", b'{"error": "could not open https://tailscale.com/download: no browser"}')


@pytest.mark.asyncio
async def test_reset_is_refused_while_phone_access_is_off(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        assert page_route(env, "POST", "/phone/reset", b"") == (
            409, "application/json", b'{"error": "phone access is not ready"}')


@pytest.mark.asyncio
async def test_a_missing_tailscale_is_reported_until_one_is_installed(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, tailscale=False) as env:
        assert await turned_on(env, "no_address") == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {"status": "tailscale_missing", "detail": None}
        shutil.copy(tmp_path / "tailscale-elsewhere", env.bin / "tailscale")
        await settled(lambda: env.row()["status"] == "ready")


@pytest.mark.asyncio
@pytest.mark.parametrize(("change", "status", "detail"), [
    ("stopped", "tailscale_unreachable", {"reason": "BackendState must be 'Running': 'Stopped'"}),
    ("no-ipv4", "no_ipv4", None)])
async def test_a_tailnet_that_cannot_carry_phone_access_binds_nothing_until_it_can(
        tmp_path, monkeypatch, change, status, detail):
    changes = {"stopped": lambda s: s.update(BackendState="Stopped"),
               "no-ipv4": lambda s: s["Self"].update(TailscaleIPs=["fd7a:115c:a1e0::1"])}
    async with switch_at(tmp_path, monkeypatch) as env:
        write_status(env, changes[change])
        assert await turned_on(env, "no_address") == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {"status": status, "detail": detail}
        assert env.switch.ports is None
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")


@pytest.mark.asyncio
async def test_a_failed_read_while_bound_closes_the_tailnet_listeners_and_suspends_nothing(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        panel = env.switch.ports.panel_port
        access = env.switch.access
        write_status(env, lambda s: s["Self"].update(TailscaleIPs=["fd7a:115c:a1e0::1"]))
        await settled(lambda: env.row()["status"] != "ready")
        assert env.row() == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {"status": "no_ipv4", "detail": None}
        # Only the listeners go: the phone access built stays. The unused window closes with its last address,
        # and no window opens while nothing listens.
        assert (env.switch.access, env.switch.ports) == (access, None)
        assert access.state()["window"] is None
        assert page_route(env, "POST", "/phone/pair") == (503, "application/json", b'{"error": "phone access is not ready"}')
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: cause_of(env) == "tailscale_unreachable")
        assert env.row() == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {
            "status": "tailscale_unreachable", "detail": {"reason": "BackendState must be 'Running': 'Stopped'"}}
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        assert env.switch.access is access and access.state()["suspended"] == []
        assert (env.row()["window"], env.row()["ended"]) == (None, {"why": "expired"})
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_held_panel_port_is_named_and_bound_once_it_is_free(tmp_path, monkeypatch):
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    port = holder.getsockname()[1]
    try:
        async with switch_at(tmp_path, monkeypatch, panel_port=port) as env:
            assert await turned_on(env, "port_held") == {**OFF, "status": "port_held",
                                                         "detail": {"port": port, "address": "127.0.0.1"}}
            assert env.switch.access is not None and env.switch.ports is None
            holder.close()
            await settled(lambda: env.row()["status"] == "ready")
            assert listener(env).panel_server.sockets[0].getsockname() == ("127.0.0.1", port)
            assert env.logs == [f"phone ports not bound: port {port} at 127.0.0.1 is held by another process"]
    finally:
        holder.close()


def unbindable(address, port):
    """The words a bind at an address that is not this Mac's gets. Python 3.11 drops the errno of an address not
    here; 3.10 keeps it in its own words."""
    return (f"could not bind on any address out of [('{address}', {port})]" if sys.version_info >= (3, 11) else
            f"[Errno 49] error while attempting to bind on address ('{address}', {port}): can't assign requested address")


@pytest.mark.asyncio
async def test_a_panel_bind_refused_for_another_reason_reads_bind_failed_with_the_os_words(tmp_path, monkeypatch):
    """192.0.2.1 is TEST-NET-1 (RFC 5737), never an address of this Mac."""
    words = unbindable("192.0.2.1", 0)
    async with switch_at(tmp_path, monkeypatch, status=mac_status("192.0.2.1"), panel_port=0) as env:
        assert await turned_on(env, "bind_failed") == {
            **OFF, "status": "bind_failed", "detail": {"port": 0, "address": "192.0.2.1", "reason": words}}
        assert env.switch.access is not None and env.switch.ports is None
        assert env.logs == [f"phone ports not bound: port 0 at 192.0.2.1: {words}"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_held_pairing_port_ends_the_window_naming_the_port_and_the_row_stays_ready(tmp_path, monkeypatch):
    holder = socket.socket()
    holder.bind(("127.0.0.1", 0))
    holder.listen()
    port = holder.getsockname()[1]
    try:
        async with switch_at(tmp_path, monkeypatch, pairing_port=port) as env:
            one = record_for(env, seen_after=1)
            write_records(one.record)
            await turned_on(env)
            assert page_route(env, "POST", "/phone/pair", b"")[0] == 200
            await settled(lambda: env.row()["ended"] is not None)
            assert env.row() == {"status": "ready", "detail": None, "window": None,
                                 "ended": {"why": "port_held", "port": port, "address": "127.0.0.1"}, "phones": [{
                                     "pairing": one.record.pairing_id, "label": "Work iPhone",
                                     "last_seen": one.record.last_seen, "verified": True, "forgetting": False}]}
            assert env.switch.access.state()["window"] is None
            assert listener(env).pairing_server is None
            holder.close()
            assert page_route(env, "POST", "/phone/pair", b"")[0] == 200
            await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
            assert listener(env).pairing_server.sockets[0].getsockname() == ("127.0.0.1", port)
    finally:
        holder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("change", [
    lambda s: s["Self"].update(UserID=2002), lambda s: s["CurrentTailnet"].update(Name="other.example.com"),
    lambda s: s["Self"].update(ID="nNEWnodeCNTRL"), lambda s: s["Self"].update(DNSName="renamed.tail1234.ts.net.")],
    ids=["account", "tailnet", "node id", "node name"])
async def test_a_change_of_account_tailnet_node_id_or_name_removes_no_pairing_and_ends_no_connection(
        tmp_path, monkeypatch, change):
    # A status as Tailscale prints it, with the account, tailnet and node the gateway no longer reads.
    status = mac_status()
    status["CurrentTailnet"] = {"Name": "jane.roe@example.com"}
    status["Self"].update(ID="nMACnodeCNTRL", DNSName="mac.tail1234.ts.net.", UserID=1001)
    async with switch_at(tmp_path, monkeypatch, status=status) as env:
        phone_one = record_for(env, seen_after=1)
        write_records(phone_one.record)
        row = await turned_on(env)
        before = phone_runtime.PHONE_RECORDS_FILE.read_bytes()
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", env.switch.ports.panel_port), 1)
        env.writers.append(writer)
        await settled(lambda: len(env.switch.ports.connections) == 1)
        runs = env.script.counter.read_text().count("run")
        write_status(env, change)
        await settled(lambda: env.script.counter.read_text().count("run") >= runs + 3)
        assert env.row() == row
        assert row["phones"] == [{"pairing": phone_one.record.pairing_id, "label": "Work iPhone",
                                  "last_seen": phone_one.record.last_seen, "verified": True, "forgetting": False}]
        assert phone_runtime.PHONE_RECORDS_FILE.read_bytes() == before
        assert len(env.switch.ports.connections) == 1
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_new_tailnet_address_moves_the_ports_and_draws_the_window_again(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        before = env.row()["window"]["qr"]
        panel = env.switch.ports.panel_port
        env.status = mac_status(str(target))
        write_status(env)
        await settled(lambda: env.switch.ports.listening() == (target,) and env.row()["window"] is not None
                      and env.row()["window"]["qr"] != before)
        assert listener(env, target).panel_server.sockets[0].getsockname() == (str(target), panel)
        assert qr_text(env) == pairing_text(env, tailnet=target)
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)


def unanswered(env):
    """Leaves the tailscale script unable to run, though still found on PATH, so a read of it gives no answer ->
    that read's words."""
    env.script.binary.write_bytes(b"\x00no program")
    return f"{env.script.binary} not run: [Errno 8] Exec format error: '{env.script.binary}'"


@pytest.mark.asyncio
async def test_a_tailnet_read_with_no_answer_keeps_the_listeners_until_the_third_in_a_row(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        started = int(time.time())
        await turned_on(env)
        kept, panel = listener(env), env.switch.ports.panel_port
        # A second between tailnet reads, so the hold is there to be read before the third read ends it.
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 1)
        await runs_settled(env)
        reason = unanswered(env)
        await settled(lambda: env.switch.network()["tailnet_held"] is not None)
        network = env.switch.network()
        since = network["tailnet_held"]["since"]
        assert started <= since <= int(time.time())
        assert (network["tailnet"], network["tailnet_cause"], network["tailnet_held"], network["listening"]) == (
            "127.0.0.1", None, {"since": since, "reason": reason}, {"local": None, "tailnet": "127.0.0.1"})
        assert env.row()["status"] == "ready" and listener(env) is kept
        _, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        env.writers.append(writer)
        await settled(lambda: env.row()["status"] == "no_address")
        network = env.switch.network()
        assert (network["tailnet"], network["tailnet_cause"], network["tailnet_held"], network["listening"]) == (
            None, {"status": "tailscale_unreachable", "detail": {"reason": reason}}, None, {"local": None, "tailnet": None})
        assert env.switch.ports is None
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert env.logs == []


@pytest.mark.asyncio
async def test_an_address_that_changed_while_a_read_went_unanswered_moves_the_listeners(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        panel = env.switch.ports.panel_port
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 1)
        await runs_settled(env)
        program = env.script.binary.read_bytes()
        unanswered(env)
        await settled(lambda: env.switch.network()["tailnet_held"] is not None)
        write_status(env, lambda s: s["Self"].update(TailscaleIPs=[str(target)]))
        env.script.binary.write_bytes(program)
        await settled(lambda: env.switch.network()["listening"]["tailnet"] == str(target))
        assert (env.switch.network()["tailnet"], env.switch.network()["tailnet_held"]) == (str(target), None)
        assert env.switch.ports.listening() == (target,)
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        _, writer = await asyncio.wait_for(asyncio.open_connection(str(target), panel), 1)
        env.writers.append(writer)
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_tailscale_put_back_that_gives_no_answer_opens_nothing_at_the_address_read_before_it_went(
        tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        env.script.binary.rename(tmp_path / "tailscale-elsewhere")
        await settled(lambda: env.row()["status"] == "no_address" and cause_of(env) == "tailscale_missing")
        # A second between tailnet reads, so the first read of the binary put back is the one looked at.
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 1)
        reason = unanswered(env)
        env.script.binary.chmod(0o700)
        await settled(lambda: cause_of(env) != "tailscale_missing")
        network = env.switch.network()
        assert (network["tailnet"], network["tailnet_cause"], network["tailnet_held"]) == (
            None, {"status": "tailscale_unreachable", "detail": {"reason": reason}}, None)
        assert env.switch.ports is None


@pytest.mark.asyncio
async def test_listeners_closed_while_an_address_is_held_do_not_open_at_it_again(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 1)
        await runs_settled(env)
        reason = unanswered(env)
        await settled(lambda: env.switch.network()["tailnet_held"] is not None)
        # No tailnet read from here on: every reading that follows reuses the held one.
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
        real = phone_runtime.read_phone_networks

        def failing(path):
            raise OSError("the settings file went mid-read")
        monkeypatch.setattr(phone_runtime, "read_phone_networks", failing)
        await settled(lambda: env.row()["status"] == "checking")
        assert env.switch.ports is None
        monkeypatch.setattr(phone_runtime, "read_phone_networks", real)
        await settled(lambda: env.row()["status"] in ("no_address", "ready"))
        assert env.row()["status"] == "no_address"
        network = env.switch.network()
        assert (network["tailnet"], network["tailnet_cause"], network["tailnet_held"]) == (
            None, {"status": "tailscale_unreachable", "detail": {"reason": reason}}, None)
        assert env.switch.ports is None
        assert env.logs == ["phone watch reading failed: OSError('the settings file went mid-read')"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_watch_started_again_by_a_reset_opens_nothing_at_an_address_read_before_it(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        # No tailnet read but the one the watch makes when the Reset starts it again.
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
        await runs_settled(env)
        reason = unanswered(env)
        assert page_route(env, "POST", "/phone/reset", b"") == (200, "application/json", b'{"ok": true}')
        await settled(lambda: env.row()["status"] in ("no_address", "ready"))
        assert env.row()["status"] == "no_address"
        network = env.switch.network()
        assert (network["tailnet"], network["tailnet_cause"], network["tailnet_held"]) == (
            None, {"status": "tailscale_unreachable", "detail": {"reason": reason}}, None)
        assert env.switch.ports is None


@pytest.mark.asyncio
async def test_a_read_that_raises_is_a_failed_read_and_closes_the_listeners_once_bound(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_status(env, lambda s: s["Self"].update(TailscaleIPs=5))
        assert await turned_on(env, "no_address") == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {
            "status": "tailscale_unreachable", "detail": {"reason": "TypeError: 'int' object is not iterable"}}
        assert env.switch.ports is None
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        write_status(env, lambda s: s["Self"].update(TailscaleIPs=5))
        await settled(lambda: env.row()["status"] != "ready")
        assert env.row() == {**OFF, "status": "no_address"}
        assert env.switch.network()["tailnet_cause"] == {
            "status": "tailscale_unreachable", "detail": {"reason": "TypeError: 'int' object is not iterable"}}
        assert env.switch.access is not None and env.switch.ports is None
        assert env.switch.reader.address() is None
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_connection_at_the_old_address_ends_with_the_move(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        panel = env.switch.ports.panel_port
        # A plain connection that never starts TLS: only the move can end it before the 10 s handshake limit.
        reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        env.writers.append(writer)
        await settled(lambda: len(env.switch.ports.connections) == 1)
        env.status = mac_status(str(target))
        write_status(env)
        assert await asyncio.wait_for(reader.read(), 2) == b""
        await settled(lambda: env.switch.ports.listening() == (target,))


@pytest.mark.asyncio
async def test_a_window_opened_while_the_panel_port_moves_gets_its_qr(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        # The real bind, held at its start for the panel port so the window opens mid-move.
        inside, release = asyncio.Event(), asyncio.Event()
        real_bind = phone_ports.PhonePorts._bind
        async def held_bind(self, listener, port, number):
            if port is phone.Port.PANEL:
                inside.set()
                await release.wait()
            return await real_bind(self, listener, port, number)
        monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
        env.status = mac_status(str(target))
        write_status(env)
        await inside.wait()
        assert page_route(env, "POST", "/phone/pair", b"")[0] == 200
        await asyncio.sleep(0.2)
        release.set()
        await settled(lambda: env.row()["window"] is not None and env.row()["window"]["qr"] is not None)
        assert env.switch.ports.listening() == (target,)


@pytest.mark.asyncio
async def test_the_watch_outlives_an_action_that_raises_and_builds_again(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await turned_on(env, "no_address")
        certificate = phone_runtime.PHONE_IDENTITY_FOLDER / "cert.pem"
        kept = certificate.read_bytes()
        certificate.unlink()
        write_status(env)
        await settled(lambda: len(env.logs) >= 2)
        assert env.logs[0].startswith("phone watch Open failed: FileNotFoundError(")
        assert env.row() == {**OFF, "status": "checking"}
        certificate.write_bytes(kept)
        certificate.chmod(0o600)
        await settled(lambda: env.row()["status"] == "ready")
        env.logs.clear()


def failing_pairing_bind(monkeypatch):
    """Injected: the pairing port's bind task raises. No real bind fails with anything but OSError, which
    the bind already answers; this stands in for a fault the tear-down must still clean up after."""
    async def raising(self):
        raise RuntimeError("pairing bind broke")
    real = phone_ports.PhonePorts._open_pairing
    monkeypatch.setattr(phone_ports.PhonePorts, "_open_pairing", raising)
    return lambda: monkeypatch.setattr(phone_ports.PhonePorts, "_open_pairing", real)


@pytest.mark.asyncio
async def test_an_off_whose_tear_down_fails_keeps_the_lock_and_the_next_on_works(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        mend = failing_pairing_bind(monkeypatch)
        await turned_on(env)
        await settled(lambda: env.logs != [])
        env.switch.want(False)
        await settled(lambda: env.switch.idle())
        assert env.switch.lock is not None
        mend()
        env.logs.clear()
        await turned_on(env)


@pytest.mark.asyncio
async def test_an_off_whose_tear_down_fails_still_unbinds_and_says_it_did_not_finish(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        mend = failing_pairing_bind(monkeypatch)
        await turned_on(env)
        access, panel = env.switch.access, env.switch.ports.panel_port
        await settled(lambda: env.logs != [])
        env.switch.want(False)
        await settled(lambda: env.switch.idle())
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert access.tasks == {}
        assert env.switch.access is None and env.switch.ports is None
        assert env.row() == {**OFF, "status": "suspended", "detail": {"cause": "stopping"}}
        assert env.logs == ["phone pairing QR not drawn: RuntimeError('pairing bind broke')",
                            "phone access not switched: RuntimeError('pairing bind broke')"]
        mend()
        env.logs.clear()
        await turned_on(env)


@pytest.mark.asyncio
async def test_a_watch_action_whose_tear_down_fails_still_unbinds_and_builds_again(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        mend = failing_pairing_bind(monkeypatch)
        await turned_on(env)
        ports, panel = env.switch.ports, env.switch.ports.panel_port
        await settled(lambda: env.logs != [])
        env.status = mac_status(str(target))
        write_status(env)
        await settled(lambda: env.switch.ports is not None and env.switch.ports is not ports
                      and env.row()["status"] == "ready")
        await settled(lambda: env.switch.ports.listening() == (target,))
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert env.logs[:3] == ["phone pairing QR not drawn: RuntimeError('pairing bind broke')",
                                "phone watch Listen failed: RuntimeError('pairing bind broke')",
                                "phone watch tick failed: RuntimeError('pairing bind broke')"]
        env.switch.want(False)
        await settled(lambda: env.switch.idle())
        mend()
        env.logs.clear()
        await turned_on(env)


@pytest.mark.asyncio
async def test_a_suspended_row_lists_the_phones_so_a_forget_that_is_retrying_shows(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        await turned_on(env)
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            began = int(time.time())
            assert page_route(env, "POST", "/phone/forget", json.dumps({"pairing": one.record.pairing_id}).encode())[0] == 200
            await settled(lambda: env.row()["status"] == "suspended")
            row = env.row()
            since, forgetting = row["detail"]["since"], row["phones"][0]["forgetting"]
            assert began <= since <= int(time.time()) and began <= forgetting <= int(time.time())
            assert row == {"status": "suspended", "detail": {"cause": "records not saved", "since": since},
                           "window": None, "ended": None, "phones": [{
                               "pairing": one.record.pairing_id, "label": "Work iPhone",
                               "last_seen": one.record.last_seen, "verified": True, "forgetting": forgetting}]}
        finally:
            folder.chmod(0o700)
        assert env.logs[0].startswith("phone records not saved: create temporary file: ")
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_forget_whose_write_never_landed_is_not_undone_by_off_and_on(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        two = record_for(env, "Spare iPhone", seen_after=1)
        write_records(one.record, two.record)
        await turned_on(env)
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            assert page_route(env, "POST", "/phone/forget", json.dumps({"pairing": one.record.pairing_id}).encode())[0] == 200
            await settled(lambda: env.row()["status"] == "suspended")
            env.switch.want(False)
            await settled(lambda: env.row() == OFF and env.switch.idle())
        finally:
            folder.chmod(0o700)
        assert [item.label for item in phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)] == ["Work iPhone", "Spare iPhone"]
        row = await turned_on(env)
        assert [item["label"] for item in row["phones"]] == ["Spare iPhone"]
        assert [item.label for item in phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)] == ["Spare iPhone"]
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()


@pytest.mark.asyncio
async def test_tailscale_removed_while_on_reads_missing(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        env.script.binary.unlink()
        # A read already under way when the binary went reads unreachable; the next finds it missing.
        await settled(lambda: cause_of(env) == "tailscale_missing")
        assert env.row() == {**OFF, "status": "no_address"}
        assert env.switch.access is not None and env.switch.ports is None


@pytest.mark.asyncio
async def test_a_used_code_takes_the_qr_off_the_row_and_shows_the_request(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        one = record_for(env)
        access = env.switch.access
        offer = access.pair(window_code(env), "s" * 22, one.record.certificate, "Work iPhone", "127.0.0.1")
        rev = env.switch.rev
        await settled(lambda: env.switch.rev > rev)
        row = env.row()
        assert row["window"] == {"qr": None, "closes_at": row["window"]["closes_at"], "request": {
            "pending": offer.pending, "label": "Work iPhone", "number": offer.number, "state": "pending"}}
        assert abs(row["window"]["closes_at"] - (time.time() + 120)) <= 2
        assert access.deny(offer.pending) is True
        await settled(lambda: env.row()["ended"] == {"why": "denied"})
        assert env.row()["window"] is None


@pytest.mark.asyncio
async def test_a_phone_cannot_turn_phone_access_on_or_off(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        asker = phone_pairing.FromPhone(env.switch.access, None, env.switch.access.generation)
        assert env.app.route("POST", "/settings", b'{"phone_access": false}', asker) == (
            403, "application/json", b'{"error": "pairing is managed on the Mac"}')
        assert sidebar.load_settings(env.app.settings_path)["phone_access"] is False
        assert env.app.route("POST", "/settings", b'{"phone_access": true}', sidebar.FROM_MAC)[0] == 200


@pytest.mark.asyncio
async def test_reset_forgets_every_phone_before_making_a_new_identity(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, "one").record, record_for(env, "two").record)
        row = await turned_on(env)
        assert [item["label"] for item in row["phones"]] == ["one", "two"]
        old = env.switch.identity.spki_sha256
        assert env.switch.reset() is True
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
        assert env.row()["phones"] == []
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert env.switch.identity.spki_sha256 != old


@pytest.mark.asyncio
async def test_a_reset_that_cannot_remove_the_old_key_reads_unreadable_and_the_page_hears_it(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        heard, told = [], env.link.changed
        env.link.changed = lambda: (heard.append(env.row()["status"]), told())
        folder, key = phone_runtime.PHONE_IDENTITY_FOLDER, phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
        folder.chmod(0o500)
        try:
            assert env.switch.reset() is True
            await settled(env.switch.idle)
        finally:
            folder.chmod(0o700)
        assert env.row() == {**OFF, "status": "identity_unreadable",
                             "detail": {"reason": f"remove key.pem: [Errno 13] Permission denied: {str(key)!r}"}}
        assert heard[-1] == "identity_unreadable"
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_reset_expires_an_allow_whose_write_is_in_flight(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        access = env.switch.access
        # The access's own write seam, held open from a thread so the Reset lands mid-write.
        started, release = threading.Event(), threading.Event()
        def held_write(path, records):
            started.set()
            release.wait(5)
            return phone_records.write_records(path, records)
        access.write_fn = held_write
        one = record_for(env)
        offer = access.pair(window_code(env), "s" * 22, one.record.certificate, "Work iPhone", "127.0.0.1")
        assert access.allow(offer.pending) is True
        await settled(started.is_set)
        old = env.switch.identity.spki_sha256
        assert env.switch.reset() is True
        await settled(lambda: env.row()["detail"] is not None and env.row()["detail"].get("cause") == "resetting")
        release.set()
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        assert env.switch.identity.spki_sha256 != old
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert env.row()["phones"] == []
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_reset_whose_records_write_fails_reads_resetting_and_finishes_once_a_retry_lands(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env)
        write_records(one.record)
        await turned_on(env)
        old = (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").read_bytes()
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            began = int(time.time())
            assert env.switch.reset() is True
            await settled(lambda: env.row()["status"] == "suspended" and env.row()["phones"] != []
                          and env.row()["phones"][0]["forgetting"] is not False)
            reads = env.script.counter.read_text()
            await asyncio.sleep(0.2)
            assert env.script.counter.read_text() == reads
            row = env.row()
            since, forgetting = row["detail"]["since"], row["phones"][0]["forgetting"]
            assert row == {**OFF, "status": "suspended", "detail": {"cause": "resetting", "since": since},
                           "phones": [{"pairing": one.record.pairing_id, "label": "Work iPhone", "last_seen": None,
                                       "verified": False, "forgetting": forgetting}]}
            assert began <= since <= int(time.time()) and began <= forgetting <= int(time.time())
            assert (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").read_bytes() == old
            assert len(phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)) == 1
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        assert env.row()["phones"] == []
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").read_bytes() != old
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()

@pytest.mark.asyncio
async def test_a_reset_waiting_on_its_records_listens_at_no_address_that_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        panel = env.switch.ports.panel_port
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            assert env.switch.reset() is True
            await settled(lambda: (env.row()["detail"] or {}).get("cause") == "resetting" and len(env.logs) >= 1)
            # The network goes, from the settings and from the read, while the Reset waits on its records.
            sidebar.save_settings({"phone_access": True, "phone_networks": []}, env.app.settings_path)
            env.local = dict(NO_LOCAL_NETWORK)
            env.switch.switched()
            await awaited(lambda: env.switch.ports is None)
            with pytest.raises(ConnectionRefusedError):
                await asyncio.wait_for(asyncio.open_connection(str(target), panel), 1)
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        assert env.switch.ports.listening() == (LOOPBACK,)
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_reset_that_raises_before_its_tear_down_leaves_the_watch_running(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))

        async def broken(self):
            raise RuntimeError("settle broke")
        monkeypatch.setattr(phone_pairing.PhoneAccess, "settle", broken)
        assert env.switch.reset() is True
        await settled(lambda: env.logs != [])
        assert env.logs == ["phone identity not reset: RuntimeError('settle broke')"]
        # The watch still follows the networks: the local address goes, the tailnet one listens.
        env.local = dict(NO_LOCAL_NETWORK)
        await awaited(lambda: env.switch.ports is not None and env.switch.ports.listening() == (LOOPBACK,))
        assert env.switch.ports is not None and env.switch.ports.listening() == (LOOPBACK,)
        env.logs.clear()


@pytest.mark.asyncio
async def test_an_open_whose_listen_raises_after_a_bind_leaves_nothing_bound(tmp_path, monkeypatch):
    built = []
    real = phone_ports.PhonePorts._end_window_bound_nowhere

    def broken(self):
        if not built:
            built.append(self)
            raise RuntimeError("listen broke")
        return real(self)
    monkeypatch.setattr(phone_ports.PhonePorts, "_end_window_bound_nowhere", broken)
    # A port the system gives each open, so the one that failed and the next are told apart.
    async with switch_at(tmp_path, monkeypatch, panel_port=0) as env:
        await turned_on(env)
        (failed,) = built
        assert failed is not env.switch.ports and failed.panel_port != 0
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", failed.panel_port), 1)
        assert env.logs == ["phone watch Open failed: RuntimeError('listen broke')"]
        env.logs.clear()



def unreadable_identity():
    phone_runtime.PHONE_IDENTITY_FOLDER.mkdir(mode=0o700, parents=True)
    key = phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
    key.write_text("not a key")
    key.chmod(0o600)


@pytest.mark.asyncio
@pytest.mark.parametrize("built", [True, False], ids=["phone access built", "none built"])
async def test_off_applies_while_a_reset_waits_on_its_records_write_and_the_next_on_finishes_the_reset(
        tmp_path, monkeypatch, built):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        if not built:
            unreadable_identity()
        await turned_on(env, "ready" if built else "identity_unreadable")
        key = phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem"
        old = key.read_bytes()
        panel = env.switch.ports.panel_port if built else None
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            began = int(time.time())
            assert env.switch.reset() is True
            await settled(lambda: (env.row()["detail"] or {}).get("cause") == "resetting" and len(env.logs) >= 1)
            answer = env.app.route("POST", "/settings", b'{"phone_access": false}', sidebar.FROM_MAC)
            assert answer[0] == 200
            await settled(lambda: env.row() == OFF and env.switch.idle(), 3)
            assert env.switch.ports is None and env.switch.lock is not None and env.switch.access is None
            if built:
                with pytest.raises(ConnectionRefusedError):
                    await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
            assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
            assert key.read_bytes() == old

            env.switch.want(True)
            await settled(lambda: (env.row()["detail"] or {}).get("cause") == "resetting")
            row = env.row()
            assert row == {**OFF, "status": "suspended", "detail": {"cause": "resetting", "since": row["detail"]["since"]}}
            assert began <= row["detail"]["since"] <= int(time.time())
            assert env.switch.ports is None and env.switch.access is None
            assert key.read_bytes() == old

            env.switch.want(False)
            await settled(lambda: env.row() == OFF and env.switch.idle(), 3)
            env.switch.want(True)
            await settled(lambda: (env.row()["detail"] or {}).get("cause") == "resetting")
            assert env.switch.ports is None and key.read_bytes() == old
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        assert env.row()["phones"] == []
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert key.read_bytes() != old
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_first_request_in_the_second_the_pairing_was_written_is_verified_after_a_restart(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        created = int(time.time())
        # The wall clock pinned inside the second the record was created: no real request can be made to land there.
        monkeypatch.setattr(phone_pairing, "time", SimpleNamespace(time=lambda: created + 0.4,
                                                                           monotonic=time.monotonic))
        one = record_for(env, created=created, seen_after=0)
        write_records(one.record)
        await turned_on(env)
        reader, _ = await phone_request(env, one, "GET", "/settings")
        assert (await asyncio.wait_for(reader.read(), 2)).startswith(b"HTTP/1.1 200 OK\r\n")
        await settled(lambda: env.row()["phones"][0]["verified"] is True)
        assert env.row()["phones"][0]["last_seen"] == created
        await env.switch.access.settle()
        on_disk = phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)[0]
        assert (on_disk.created, on_disk.last_seen) == (created, created + 1)
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        row = await turned_on(env)
        assert row["phones"] == [{"pairing": one.record.pairing_id, "label": "Work iPhone", "last_seen": created + 1,
                                  "verified": True, "forgetting": False}]


def client_context(env, phone_identity):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(cafile=env.switch.identity.cert_path)
    context.load_cert_chain(phone_identity.cert, phone_identity.key)
    return context


async def phone_request(env, phone_identity, method, path, extra=()):
    """A request from the phone, from 127.0.0.1 to the address the gateway listens on."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(
        str(env.switch.ports.listening()[0]), env.switch.ports.panel_port, ssl=client_context(env, phone_identity),
        server_hostname="", local_addr=("127.0.0.1", 0)), 2)
    env.writers.append(writer)
    writer.write(request_head([*extra, ("Content-Length", "0")], method, path))
    await writer.drain()
    return reader, writer


@pytest.mark.asyncio
async def test_a_phone_is_verified_by_its_first_request(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env)
        write_records(one.record)
        row = await turned_on(env)
        assert row["phones"] == [{"pairing": one.record.pairing_id, "label": "Work iPhone", "last_seen": None,
                                  "verified": False, "forgetting": False}]
        reader, _ = await phone_request(env, one, "GET", "/settings")
        assert (await asyncio.wait_for(reader.read(), 2)).startswith(b"HTTP/1.1 200 OK\r\n")
        await settled(lambda: env.row()["phones"][0]["verified"] is True)
        assert abs(env.row()["phones"][0]["last_seen"] - time.time()) <= 2
        reader, _ = await phone_request(env, one, "GET", "/live", [
            ("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Version", "13"),
            ("Sec-WebSocket-Key", base64.b64encode(b"k" * 16).decode())])
        assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)).startswith(b"HTTP/1.1 101 ")


@pytest.mark.asyncio
async def test_off_never_asks_tailscale_again(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        runs = env.script.counter.read_text()
        await asyncio.sleep(0.4)
        assert env.script.counter.read_text() == runs


@pytest.mark.asyncio
async def test_a_move_onto_a_held_port_reads_port_held_and_binds_once_it_is_free(tmp_path, monkeypatch):
    target = other_address()
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    panel = probe.getsockname()[1]
    probe.close()
    async with switch_at(tmp_path, monkeypatch, panel_port=panel) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        holder = socket.socket()
        holder.bind((str(target), panel))
        holder.listen()
        try:
            env.status = mac_status(str(target))
            write_status(env)
            await settled(lambda: env.row()["status"] == "port_held")
            assert env.row()["status"] == "port_held" and env.row()["detail"] == {"port": panel, "address": str(target)}
            assert env.switch.access is not None and env.switch.ports is None
        finally:
            holder.close()
        await settled(lambda: env.row()["status"] == "ready")
        assert listener(env, target).panel_server.sockets[0].getsockname() == (str(target), panel)
        assert env.logs == [f"phone ports not bound: port {panel} at {target} is held by another process"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_on_with_a_paired_phone_opens_no_window(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        await asyncio.sleep(0.3)
        assert env.switch.access.state()["window"] is None
        assert listener(env).pairing_server is None


@pytest.mark.asyncio
async def test_reset_is_refused_while_one_is_under_way_and_while_another_daemon_holds_the_lock(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        holder = phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE)
        assert isinstance(holder, phone_records.HeldLock)
        env.switch.start()
        try:
            await turned_on(env, "lock_held")
            assert page_route(env, "POST", "/phone/reset", b"")[0] == 409
            assert env.switch.lock is None
        finally:
            holder.release()
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        await turned_on(env)
        assert env.switch.reset() is True
        assert env.switch.reset() is False
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")


@pytest.mark.asyncio
async def test_off_closes_the_ports_first_holds_the_lock_until_its_records_write_is_done_and_leaves_nothing_running(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        running = asyncio.all_tasks()
        waiting = census(running)[1]
        await turned_on(env)
        panel = env.switch.ports.panel_port
        access = env.switch.access
        # The access's own write seam, held open from a thread so Off waits on it.
        started, release = threading.Event(), threading.Event()
        def held_write(path, records):
            started.set()
            release.wait(5)
            return phone_records.write_records(path, records)
        access.write_fn = held_write
        assert access.forget(one.record.pairing_id) is True
        await settled(started.is_set)
        env.switch.want(False)
        await asyncio.sleep(0.2)
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert isinstance(phone_records.take_lock(phone_runtime.PHONE_LOCK_FILE), phone_records.LockHeld)
        release.set()
        await settled(lambda: env.row() == OFF and env.switch.idle())
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []
        assert census(asyncio.all_tasks()) == (census(running)[0], waiting)


@pytest.mark.asyncio
async def test_on_after_off_reads_tailscale_afresh_even_within_the_read_limit(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        monkeypatch.setattr(phone_tailnet, "READ_SECONDS", 5)
        await turned_on(env)
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        env.status = mac_status(str(target))
        write_status(env)
        await turned_on(env)
        assert env.switch.ports.listening() == (target,)


class Quiet:
    def __init__(self, sidebar_app):
        self.sidebar = sidebar_app
        self.typed_shots = {}
        self.frames = []

    def broadcast(self, frame):
        self.frames.append(frame)


class NoWindows:
    terminal_windows = ()
    current_terminal_window = None
    app_active = None

    def get_session_by_id(self, session_id):
        return None

    async def async_refresh(self):
        pass


async def no_status(name, args):
    return {"status": None, "dot_color": None}


def rebuilt_bridge(env, monkeypatch):
    """A Bridge over no iTerm2 whose settings are the test's own, hearing the gateway's presence."""
    monkeypatch.setattr(sidebar, "SETTINGS_FILE", env.app.settings_path)
    monkeypatch.setattr(sidebar, "CLAUDE_SETTINGS", str(env.root / "claude-settings.json"))
    monkeypatch.setattr(sidebar, "CODEX_JOBS_DIR", str(env.root / "codex-jobs"))
    monkeypatch.setattr(sidebar, "read_system", lambda: (({}, {}, {}, {}), {}, {}, {}, {}, {}))
    monkeypatch.setattr(sidebar.codex, "read_limits", lambda *_: {})
    server = Quiet(env.app)
    bridge = sidebar.Bridge(None, server)
    bridge.app = NoWindows()
    bridge.status = sidebar.tabstatus.Writer(invoke=no_status)
    # As main() wires it: each word of the gateway's presence is the daemon's phone change.
    env.presence_changed = bridge._phone_changed
    return bridge, server


def phone_rev_of(frame):
    return json.loads(frame.decode().removeprefix("data: "))["phone_rev"]


@pytest.mark.asyncio
async def test_a_saved_setting_reaches_the_gateway_and_the_frame_carries_only_a_rev(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        before = bridge.phone_rev
        assert bridge.latest["phone_rev"] == before
        assert env.row() == OFF
        assert env.app.route("POST", "/settings", b'{"phone_access": true}', sidebar.FROM_MAC)[0] == 200
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
        code = env.switch.access.state()["window"]["code"]
        await settled(lambda: env.presence.current().rev == env.switch.rev)
        assert bridge.latest["phone_rev"] == bridge.phone_rev > before
        assert phone_rev_of(server.frames[-1]) == bridge.phone_rev
        assert all(code.encode() not in frame for frame in server.frames)
        on = bridge.phone_rev
        # A rebuild carries no setting: the gateway has it from the file, and stays as it is.
        await bridge.rebuild()
        assert env.row()["status"] == "ready"
        assert env.app.route("POST", "/settings", b'{"phone_access": false}', sidebar.FROM_MAC)[0] == 200
        await settled(lambda: env.row() == OFF and env.switch.idle())
        await settled(lambda: env.presence.current().rev == env.switch.rev)
        assert phone_rev_of(server.frames[-1]) == bridge.phone_rev > on


@pytest.mark.asyncio
async def test_a_phone_change_mid_rebuild_pushes_the_last_complete_frame_with_only_its_rev(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        await bridge.rebuild()
        full = json.loads(server.frames[-1].decode().removeprefix("data: "))
        loop = asyncio.get_running_loop()
        inside, release = asyncio.Event(), threading.Event()
        def held(*_):
            loop.call_soon_threadsafe(inside.set)
            release.wait(5)
            return {}
        monkeypatch.setattr(sidebar.codex, "read_limits", held)
        rebuilding = asyncio.ensure_future(bridge.rebuild())
        await inside.wait()
        pushed = len(server.frames)
        env.switch.want(True)
        await settled(lambda: len(server.frames) > pushed)
        mid = json.loads(server.frames[pushed].decode().removeprefix("data: "))
        assert mid == {**full, "phone_rev": mid["phone_rev"]}
        assert mid["phone_rev"] > full["phone_rev"]
        release.set()
        await rebuilding
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())


@pytest.mark.asyncio
async def test_no_frame_is_pushed_before_the_first_rebuild_lands(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        bridge, server = rebuilt_bridge(env, monkeypatch)
        env.switch.want(True)
        await settled(lambda: env.row()["status"] == "ready")
        await settled(lambda: env.presence.current().rev == env.switch.rev)
        assert bridge.phone_rev > 0
        assert server.frames == []
        await bridge.rebuild()
        assert phone_rev_of(server.frames[-1]) == bridge.phone_rev
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())


@pytest.mark.asyncio
async def test_the_gateways_stop_ends_the_watch_and_closes_both_ports(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        env.switch.want(True)
        await settled(lambda: env.switch.row()["status"] == "ready" and env.switch.row()["window"] is not None)
        ports, access, watch = env.switch.ports, env.switch.access, env.switch._watch_task
        panel, pairing = ports.panel_port, ports.pairing_port
        await asyncio.wait_for(env.switch.stop(), 3)
        assert watch.done() is True
        assert access.active is False
        for port in (panel, pairing):
            with pytest.raises(ConnectionRefusedError):
                await asyncio.wait_for(asyncio.open_connection("127.0.0.1", port), 1)
        env.switch.want(True)
        assert env.switch.row()["status"] == "suspended"
        env.switch._stopping = False
        env.switch.want(False)
        await settled(lambda: env.switch.row() == OFF and env.switch.idle())


@pytest.mark.asyncio
async def test_reset_is_refused_once_the_gateway_stops(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        env.switch.want(True)
        await settled(lambda: env.switch.row()["status"] == "ready")
        key = (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").read_bytes()
        await asyncio.wait_for(env.switch.stop(), 3)
        assert env.switch.reset() is False
        await asyncio.sleep(0.2)
        assert (phone_runtime.PHONE_IDENTITY_FOLDER / "key.pem").read_bytes() == key
        env.switch._stopping = False
        env.switch.want(False)
        await settled(lambda: env.switch.row() == OFF and env.switch.idle())


@pytest.mark.asyncio
async def test_a_stop_during_the_panel_bind_leaves_nothing_bound_and_phone_access_stopped(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        built = []
        real_init = phone_ports.PhonePorts.__init__
        def recorded(self, *args, **kwargs):
            built.append(self)
            real_init(self, *args, **kwargs)
        monkeypatch.setattr(phone_ports.PhonePorts, "__init__", recorded)
        # The real bind, held at its start so the stop lands while the switch turns on.
        inside, release = asyncio.Event(), asyncio.Event()
        real_bind = phone_ports.PhonePorts._bind
        async def held_bind(self, listener, port, number):
            inside.set()
            await release.wait()
            return await real_bind(self, listener, port, number)
        monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
        env.switch.want(True)
        await inside.wait()
        asyncio.get_running_loop().call_later(0.2, release.set)
        await asyncio.wait_for(env.switch.stop(), 4)
        assert (env.switch.ports, env.switch.access.active) == (None, False)
        assert [ports.listeners for ports in built] == [{}]
        env.switch._stopping = False
        env.switch.want(False)
        await settled(lambda: env.switch.row() == OFF and env.switch.idle())


EMPTY_RECORDS = '{\n "pairings": [],\n "version": 3\n}\n'


def write_earlier_records(env):
    """A records file of format 2, which bound each pairing to a node and a scope, holding one phone."""
    phone_runtime.PHONE_RECORDS_FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    certificate = record_for(env, label="Old iPhone").record.certificate
    phone_runtime.PHONE_RECORDS_FILE.write_text(json.dumps({"version": 2, "pairings": [{
        "id": "pairing-placeholder", "certificate": certificate.pem, "certificate_sha256": certificate.sha256.hex(),
        "node_id": "nPHONEnodeCNTRL", "label": "Old iPhone", "created": 100, "last_seen": 200,
        "scope": {"owner_user_id": "1001", "tailnet": "jane.roe@example.com", "node_id": "nMACnodeCNTRL",
                  "node_name": "mac.tail1234.ts.net"}}]}))


@pytest.mark.asyncio
@pytest.mark.parametrize("records", ["none", "format 2"])
async def test_a_gateway_start_with_no_pairing_opens_no_window_and_turning_on_afterwards_does(tmp_path, monkeypatch,
                                                                                            records):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        if records == "format 2":
            write_earlier_records(env)
        sidebar.save_settings({"phone_access": True}, env.app.settings_path)
        env.switch.start()
        await settled(lambda: env.row()["status"] == "ready")
        await asyncio.sleep(0.3)
        assert env.row() == {"status": "ready", "detail": None, "window": None, "ended": None, "phones": []}
        assert listener(env).pairing_server is None
        if records == "format 2":
            assert phone_runtime.PHONE_RECORDS_FILE.read_text() == EMPTY_RECORDS
        env.switch.want(False)
        await settled(lambda: env.row() == OFF and env.switch.idle())
        env.switch.want(True)
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)
        assert env.switch.access.state()["window"] is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("setting", ["off", "on with no tailscale"])
async def test_an_earlier_records_format_is_replaced_at_the_gateway_start_whatever_the_setting_and_tailscale(
        tmp_path, monkeypatch, setting):
    async with switch_at(tmp_path, monkeypatch, tailscale=setting == "off", start=False) as env:
        write_earlier_records(env)
        if setting != "off":
            sidebar.save_settings({"phone_access": True}, env.app.settings_path)
        env.switch.start()
        assert phone_runtime.PHONE_RECORDS_FILE.read_text() == EMPTY_RECORDS
        assert env.logs == [f"phone pairings dropped: {phone_runtime.PHONE_RECORDS_FILE} held records format 2"]
        await settled(lambda: env.row()["status"] == ("off" if setting == "off" else "no_address"))
        assert env.row()["phones"] == []


@pytest.mark.asyncio
async def test_a_reread_that_finds_the_setting_on_opens_no_window_and_the_owners_switch_does(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        path = env.app.settings_path
        path.write_text('{"phone_access": tr')
        env.switch.start()
        assert env.row() == OFF
        assert env.logs == [f"phone access reads as off: {path} is unreadable: Expecting value: line 1 column 18 (char 17)"]
        env.logs.clear()
        sidebar.save_settings({"phone_access": True}, path)
        # The daemon's /hello, as at its start: the gateway reads the file again and turns on, with no window.
        assert (await asyncio.to_thread(env.app.phone_proxy.hello)).status == 200
        await settled(lambda: env.row()["status"] == "ready")
        await asyncio.sleep(0.3)
        assert env.row() == {"status": "ready", "detail": None, "window": None, "ended": None, "phones": []}
        # The owner's switch from the Mac, off and then on, opens it.
        sidebar.save_settings({"phone_access": False}, path)
        assert (await asyncio.to_thread(env.app.phone_proxy.switch)).status == 200
        await settled(lambda: env.row() == OFF and env.switch.idle())
        sidebar.save_settings({"phone_access": True}, path)
        assert (await asyncio.to_thread(env.app.phone_proxy.switch)).status == 200
        await settled(lambda: env.row()["status"] == "ready" and env.row()["window"] is not None)


@pytest.mark.asyncio
async def test_a_rebuild_after_the_first_open_opens_no_window_though_no_phone_is_paired_now(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        assert (await turned_on(env))["window"] is None
        assert page_route(env, "POST", "/phone/forget", json.dumps({"pairing": one.record.pairing_id}).encode())[0] == 200
        await settled(lambda: env.row()["phones"] == [])
        # 127.0.0.2 is no address of this Mac: the move binds nothing and ends phone access, and the next
        # reading at 127.0.0.1 builds it again.
        write_status(env, lambda s: s["Self"].update(TailscaleIPs=["127.0.0.2"]))
        await settled(lambda: env.row()["status"] == "bind_failed")
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        await asyncio.sleep(0.3)
        assert env.row() == {"status": "ready", "detail": None, "window": None, "ended": None, "phones": []}
        assert [line.split(":")[0] for line in env.logs] == ["phone ports not bound"]
        env.logs.clear()


async def runs_settled(env):
    """The tailscale script's run log once no read is under way: two looks 0.3 s apart agree, within 5 s."""
    async def agreed():
        while True:
            runs = env.script.counter.read_text()
            await asyncio.sleep(0.3)
            if env.script.counter.read_text() == runs:
                return runs
    return await asyncio.wait_for(agreed(), 5)


@pytest.mark.asyncio
async def test_a_paired_certificate_and_a_pairing_are_admitted_from_an_address_no_peer_has_with_no_tailscale_read(
        tmp_path, monkeypatch):
    # The status puts this Mac at 127.0.0.1 and no peer there, so the phone's requests come from an address the
    # tailnet gives none of the owner's devices.
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
        await turned_on(env)
        runs = await runs_settled(env)
        reader, _ = await phone_request(env, one, "GET", "/settings")
        assert (await asyncio.wait_for(reader.read(), 2)).startswith(b"HTTP/1.1 200 OK\r\n")
        status, _, body = page_route(env, "POST", "/phone/pair", b"{}")
        assert status == 200
        code = json.loads(body)["code"]
        await settled(lambda: listener(env).pairing_server is not None)
        two = record_for(env, label="Spare iPhone")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.load_verify_locations(cafile=env.switch.identity.cert_path)
        reader, writer = await asyncio.wait_for(asyncio.open_connection(
            str(env.switch.ports.listening()[0]), env.switch.ports.pairing_port, ssl=context, server_hostname=""), 2)
        env.writers.append(writer)
        pair = json.dumps({"code": code, "secret": "s" * 22, "certificate": two.cert.read_text(),
                           "label": "Spare iPhone"}).encode()
        writer.write(request_head([("Content-Type", "application/json"), ("Content-Length", str(len(pair)))],
                                  "POST", "/pair") + pair)
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), 2)
        assert answer.startswith(b"HTTP/1.1 200 OK\r\n")
        request = env.switch.access.pairing_window()["request"]
        assert json.loads(answer.split(b"\r\n\r\n", 1)[1]) == {"pending": request["pending"], "number": request["number"]}
        assert env.script.counter.read_text() == runs


#: The recorded router's network, turned on the day of the recording.
ROUTER_ON = {"hardware": ROUTER_HARDWARE, "router": "192.0.2.30", "since": 1796126400}
#: The Bonjour record on the local network's interface, answered under the name asked.
REGISTERED = {"state": "registered", "cause": None, "renamed": None}
JSON_TYPE = "application/json"


@pytest.mark.asyncio
async def test_a_failed_tailnet_read_keeps_the_local_listener_and_names_the_failure_on_a_ready_row(tmp_path, monkeypatch):
    target = other_address()
    outputs, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=outputs) as env:
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: (env.switch.network() or {}).get("listening", {}).get("local") is not None)
        await settled(lambda: env.switch.network()["bonjour"] == REGISTERED)
        local = {"router": entry["router"], "hardware": ROUTER_HARDWARE, "address": str(target), "on": True}
        both = {"local": str(target), "tailnet": "127.0.0.1"}
        assert env.switch.network() == {"local": local, "local_cause": None, "tailnet": "127.0.0.1", "tailnet_cause": None,
                                        "tailnet_held": None,
                                        "listening": both, "refused": [], "networks": [entry], "networks_unread": None,
                                        "bonjour": REGISTERED}
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: env.switch.network()["listening"]["tailnet"] is None)
        # Only the tailnet listeners go: the local one stays, so the row stays ready and names why Tailscale is not there.
        assert env.row()["status"] == "ready" and env.switch.ports.listening() == (target,)
        assert env.switch.network() == {
            "local": local, "local_cause": None, "tailnet": None,
            "tailnet_cause": {"status": "tailscale_unreachable", "detail": {"reason": "BackendState must be 'Running': 'Stopped'"}},
            "tailnet_held": None,
            "listening": {"local": str(target), "tailnet": None}, "refused": [], "networks": [entry], "networks_unread": None,
            "bonjour": REGISTERED}
        write_status(env)
        await settled(lambda: env.switch.network()["listening"] == both)
        assert env.switch.access.state()["suspended"] == []
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_tailnet_that_goes_keeps_the_paired_devices_a_pending_request_and_forget_on_the_row(
        tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        two = record_for(env, "Spare iPhone", seen_after=1)
        write_records(one.record, two.record)
        await turned_on(env)
        access = env.switch.access
        assert page_route(env, "POST", "/phone/pair")[0] == 200
        await settled(lambda: env.row()["window"] is not None)
        newcomer = record_for(env, "New iPad")
        offer = access.pair(window_code(env), "s" * 22, newcomer.record.certificate, "New iPad", "127.0.0.1")
        await settled(lambda: (env.row()["window"] or {}).get("request") is not None)
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: env.row()["status"] == "no_address")
        row = env.row()
        assert (env.switch.access, env.switch.ports) == (access, None)
        assert row["window"] == {"qr": None, "closes_at": row["window"]["closes_at"], "request": {
            "pending": offer.pending, "label": "New iPad", "number": offer.number, "state": "pending"}}
        assert [phone["label"] for phone in row["phones"]] == ["Work iPhone", "Spare iPhone"]
        # The owner decides on the row while nothing listens.
        assert page_route(env, "POST", "/phone/allow", json.dumps({"pending": offer.pending}).encode())[0] == 200
        await settled(lambda: len(env.row()["phones"]) == 3)
        # A Forget whose write fails retries while nothing listens, and lands once the folder takes it.
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            assert page_route(env, "POST", "/phone/forget", json.dumps({"pairing": one.record.pairing_id}).encode())[0] == 200
            await settled(lambda: env.row()["status"] == "suspended")
            [forgetting] = [phone["forgetting"] for phone in env.row()["phones"] if phone["label"] == "Work iPhone"]
            assert isinstance(forgetting, int)
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.row()["status"] == "no_address")
        assert {record.label for record in phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE)} == {
            "Spare iPhone", "New iPad"}
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        assert env.switch.access is access
        assert {line.split(": ")[0] for line in env.logs} == {"phone records not saved"}
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_request_left_pending_while_nothing_listens_expires_at_its_deadline(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "PAIR_DEADLINE_SECONDS", 1)
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await settled(lambda: env.row()["window"] is not None)
        newcomer = record_for(env, "New iPad")
        offer = env.switch.access.pair(window_code(env), "s" * 22, newcomer.record.certificate, "New iPad", "127.0.0.1")
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: env.row()["status"] == "no_address")
        assert env.row()["window"]["request"]["pending"] == offer.pending
        rev = env.switch.rev
        # Its deadline passes with no ports and their timer: the row drops it, tells the page, and Allow pairs nothing.
        await settled(lambda: env.switch.rev > rev and env.row()["window"] is None, 3)
        assert page_route(env, "POST", "/phone/allow", json.dumps({"pending": offer.pending}).encode()) == (
            409, "application/json", b'{"error": "no such request"}')
        assert env.row()["phones"] == []


@pytest.mark.asyncio
async def test_phone_access_is_built_at_turn_on_so_devices_show_and_forget_with_no_tailscale(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, tailscale=False) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        row = await turned_on(env, "no_address")
        assert (row["status"], [phone["label"] for phone in row["phones"]]) == ("no_address", ["Work iPhone"])
        assert page_route(env, "POST", "/phone/pair") == (503, "application/json", b'{"error": "phone access is not ready"}')
        assert page_route(env, "POST", "/phone/forget", json.dumps({"pairing": one.record.pairing_id}).encode()) == (
            200, "application/json", b'{"ok": true}')
        await settled(lambda: env.row()["phones"] == [])
        await env.switch.access.saved()
        assert phone_records.load_records(phone_runtime.PHONE_RECORDS_FILE) == []


@pytest.mark.asyncio
async def test_a_close_whose_port_stop_raises_keeps_phone_access(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env, seen_after=1)
        write_records(one.record)
        await turned_on(env)
        access = env.switch.access
        real_stop = phone_ports.PhonePorts.stop

        async def broken_stop(self):
            await real_stop(self)
            raise RuntimeError("ports stop broke")

        monkeypatch.setattr(phone_ports.PhonePorts, "stop", broken_stop)
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: env.row()["status"] == "no_address")
        assert (env.switch.access, env.switch.ports) == (access, None)
        assert access.state()["suspended"] == []
        assert [phone["label"] for phone in env.row()["phones"]] == ["Work iPhone"]
        assert env.logs[0] == "phone watch Close failed: RuntimeError('ports stop broke')"
        monkeypatch.setattr(phone_ports.PhonePorts, "stop", real_stop)
        write_status(env)
        await settled(lambda: env.row()["status"] == "ready")
        assert env.switch.access is access
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_local_network_read_that_never_ends_reads_as_out_of_time_and_runs_once(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_network, "READ_SECONDS", 0.2)
    async with switch_at(tmp_path, monkeypatch, local=ON_ROUTER) as env:
        await turned_on(env)
        await settled(lambda: env.switch.network() is not None)
        shown = env.switch.network()["local"]
        pair = {"hardware": shown["hardware"], "router": shown["router"]}
        release, began = threading.Event(), []

        def hung(argv, seconds, stdin):
            began.append((tuple(argv), stdin))
            release.wait()
            return recorded(env.local)(argv, seconds, stdin)

        monkeypatch.setattr(phone_network, "run_command", hung)
        try:
            # Turn on answers well inside the daemon's 5 s, naming the read, and the watch reads the same.
            assert await daemon_route(env, "/phone/networks/on", pair) == (
                409, JSON_TYPE, b'{"error": "this Mac reads no local network now: '
                                b'the local network read did not end within 1.2 s"}')
            await settled(lambda: env.switch.network()["local_cause"] == "the local network read did not end within 1.2 s")
            # One read at a time: every tick and Turn on wait on the one that hangs, and none starts another.
            assert began == [LIST]
        finally:
            release.set()
        await settled(lambda: env.switch.network()["local"] is not None)


async def daemon_route(env, path, body):
    """One of the Mac page's routes through the daemon, off the loop, since the daemon asks the gateway on it."""
    return await asyncio.to_thread(env.app.route, "POST", path, json.dumps(body).encode(), sidebar.FROM_MAC)


@pytest.mark.asyncio
async def test_turn_on_is_refused_once_the_mac_reads_another_network_and_saves_nothing(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, local=ON_ROUTER) as env:
        # The watch reads only when woken: what Turn on checks is a read of its own.
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
        # On as the Mac turns it on, in the settings file: each save of a network tells the gateway to read it.
        assert env.app.route("POST", "/settings", b'{"phone_access": true}', sidebar.FROM_MAC)[0] == 200
        await settled(lambda: env.row()["status"] == "ready" and env.switch.network() is not None)
        shown = env.switch.network()["local"]
        assert shown["on"] is False
        shown_pair = {"hardware": shown["hardware"], "router": shown["router"]}
        commands = []
        monkeypatch.setattr(phone_network, "run_command",
                            lambda argv, seconds, stdin: (commands.append((tuple(argv), stdin))
                                                          or recorded(env.local)(argv, seconds, stdin)))
        # Past the read the save's own /switch wakes.
        await asyncio.sleep(0.5)
        reads = commands.count(LIST)
        # Another router at the same IP address, which the watch has not read yet.
        code, services = env.local[show(RECORDED)]
        env.local[show(RECORDED)] = (code, services.replace("02:00:5e:10:00:01", "02:00:5e:10:00:02"))
        rev = env.switch.rev
        assert await daemon_route(env, "/phone/networks/on", shown_pair) == (
            409, JSON_TYPE, b'{"error": "this Mac is on another network now"}')
        # The refusal's own read is the row's at once, and the watch reads again then, 60 s before it would.
        assert env.switch.network()["local"]["hardware"] == "02:00:5e:10:00:02" and env.switch.rev > rev
        await settled(lambda: commands.count(LIST) == reads + 2, 2)
        # The same hardware address at another router IP address, as routers sharing a VRRP address answer.
        assert await daemon_route(env, "/phone/networks/on", {"hardware": "02:00:5e:10:00:02", "router": "192.0.2.2"}) == (
            409, JSON_TYPE, b'{"error": "this Mac is on another network now"}')
        assert sidebar.load_settings(env.app.settings_path)["phone_networks"] == []
        current = {"hardware": "02:00:5e:10:00:02", "router": "192.0.2.30"}
        assert await daemon_route(env, "/phone/networks/on", current) == (200, JSON_TYPE, b'{"ok": true}')
        [saved] = sidebar.load_settings(env.app.settings_path)["phone_networks"]
        assert {key: saved[key] for key in ("hardware", "router")} == current
        assert abs(saved["since"] - time.time()) <= 5
        await settled(lambda: env.switch.network()["local"]["on"] is True)
        assert await daemon_route(env, "/phone/networks/off", current) == (200, JSON_TYPE, b'{"ok": true}')
        assert sidebar.load_settings(env.app.settings_path)["phone_networks"] == []
        await settled(lambda: env.switch.network()["local"]["on"] is False)
        assert await daemon_route(env, "/phone/networks/off", current) == (
            409, JSON_TYPE, b'{"error": "no such network"}')
        for body in ({"hardware": "02:00:5E:10:00:02", "router": "192.0.2.30"}, {"hardware": current["hardware"]},
                     {**current, "since": 1}, {"hardware": current["hardware"], "router": "192.0.2.030"}):
            assert await daemon_route(env, "/phone/networks/on", body) == (
                400, JSON_TYPE, b'{"error": "malformed body"}')
        # A read that runs out of its time names that, well inside the daemon's wait for the gateway.
        monkeypatch.setattr(phone_network, "READ_SECONDS", 0)
        assert await daemon_route(env, "/phone/networks/on", current) == (
            409, JSON_TYPE, b'{"error": "this Mac reads no local network now: scutil did not run: '
                            b'the local network read takes at most 0 s"}')
        assert sidebar.load_settings(env.app.settings_path)["phone_networks"] == []
        # While it was on, the gateway tried the recorded address, which is not this Mac's.
        port = env.switch.ports.panel_port
        assert env.logs == [f"phone ports not bound: port {port} at 192.0.2.40: {unbindable('192.0.2.40', port)}"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_turn_on_is_refused_while_a_reset_has_stopped_the_watch(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_pairing, "RECORDS_RETRY_SECONDS", 0.05)
    async with switch_at(tmp_path, monkeypatch, local=ON_ROUTER) as env:
        write_records(record_for(env, seen_after=1).record)
        assert env.app.route("POST", "/settings", b'{"phone_access": true}', sidebar.FROM_MAC)[0] == 200
        await settled(lambda: env.row()["status"] == "ready" and env.switch.network() is not None)
        folder = phone_runtime.PHONE_RECORDS_FILE.parent
        folder.chmod(0o500)
        try:
            assert env.switch.reset() is True
            # The row reads resetting at once; the watch stops once the Reset holds the mutex.
            await settled(lambda: (env.row()["detail"] or {}).get("cause") == "resetting" and env.switch.network() is None)
            assert await daemon_route(env, "/phone/networks/on", {"hardware": ROUTER_HARDWARE, "router": "192.0.2.30"}) == (
                409, JSON_TYPE, b'{"error": "phone access is not ready"}')
            assert sidebar.load_settings(env.app.settings_path)["phone_networks"] == []
        finally:
            folder.chmod(0o700)
        await settled(lambda: env.switch.idle() and env.row()["status"] == "ready")
        env.logs.clear()


def tailscale_runs(env):
    return env.script.counter.read_text().count("run") if env.script.counter.exists() else 0


@pytest.mark.asyncio
async def test_a_switch_reads_the_local_network_at_once_and_tailscale_waits_for_its_own_interval(
        tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, local=ON_ROUTER) as env:
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
        commands = []
        monkeypatch.setattr(phone_network, "run_command",
                            lambda argv, seconds, stdin: (commands.append((tuple(argv), stdin))
                                                          or recorded(env.local)(argv, seconds, stdin)))
        sidebar.save_settings({"phone_access": True}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.network() is not None)
        reads, runs = commands.count(LIST), tailscale_runs(env)
        assert (reads, runs) == (1, 1)
        # The owner's save of a network: read at once, not 60 s later.
        env.switch.switched()
        await settled(lambda: commands.count(LIST) == 2, 2)
        # The local network every tick; Tailscale only once its own 60 s have passed.
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 0.01)
        env.switch.switched()
        await settled(lambda: commands.count(LIST) >= 12)
        assert tailscale_runs(env) == 1
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 0.01)
        await settled(lambda: tailscale_runs(env) >= 3)


@pytest.mark.asyncio
async def test_a_turned_on_list_that_cannot_be_read_is_named_on_the_row(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, local=ON_ROUTER) as env:
        env.app.settings_path.write_text(json.dumps({"phone_access": True, "phone_networks": "192.0.2.30"}))
        await turned_on(env)
        await settled(lambda: env.switch.network() is not None)
        reason = f"{env.app.settings_path} holds phone_networks as '192.0.2.30'"
        network = env.switch.network()
        assert (network["networks_unread"], network["networks"], network["local"]["on"]) == (reason, [], False)
        assert env.logs == [f"no network reads as turned on for mobile access: {reason}"]
        env.logs.clear()
        env.app.settings_path.write_text(json.dumps({"phone_access": True, "phone_networks": [ROUTER_ON]}))
        env.switch.switched()
        await settled(lambda: env.switch.network()["networks_unread"] is None)
        assert env.switch.network()["local"]["on"] is True


def on_network_at(address):
    """The recorded Wi-Fi with this Mac's address there swapped for `address`, one of its own, and its router beside
    it in the same /24, so the gateway can bind the local address -> (the recorded outputs, the turned-on entry)."""
    octets = str(address).split(".")
    router = ".".join([*octets[:3], str(int(octets[3]) % 254 + 1)])
    wifi = (EN0[0], EN0[1].replace("192.0.2.40", str(address)).replace("192.0.2.30", router))
    return services_answers((EN11, UTUN8, UTUN4, wifi)), {"hardware": ROUTER_HARDWARE, "router": router, "since": 1796126400}


@pytest.mark.asyncio
async def test_a_bind_refused_at_the_local_address_is_named_for_it_and_the_tailnet_listener_stays(tmp_path, monkeypatch):
    target = other_address()
    local, turned_on_entry = on_network_at(target)
    holder = socket.socket()
    holder.bind((str(target), 0))
    holder.listen()
    panel = holder.getsockname()[1]
    try:
        async with switch_at(tmp_path, monkeypatch, panel_port=panel, local=local) as env:
            sidebar.save_settings({"phone_networks": [turned_on_entry]}, env.app.settings_path)
            write_records(record_for(env, seen_after=1).record)
            await turned_on(env)
            await settled(lambda: (env.switch.network() or {}).get("refused"))
            status, content_type, body = page_route(env, "GET", "/phone")
            answer = json.loads(body)
            assert (status, answer["status"], answer["network"]["listening"], answer["network"]["refused"]) == (
                200, "ready", {"local": None, "tailnet": "127.0.0.1"}, [{"address": str(target), "port": panel, "reason": None}])
            assert env.switch.ports.listening() == (ipaddress.IPv4Address("127.0.0.1"),)
            reader, writer = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
            env.writers.append(writer)
            holder.close()
            await settled(lambda: env.switch.network()["listening"]["local"] == str(target))
            assert (env.row()["status"], env.switch.network()["refused"]) == ("ready", [])
            assert env.switch.ports.listening() == (ipaddress.IPv4Address("127.0.0.1"), target)
            # The tailnet listener's connection outlived the local address's bind.
            assert len(env.switch.ports.connections) == 1
            assert env.logs == [f"phone ports not bound: port {panel} at {target} is held by another process"]
            env.logs.clear()
    finally:
        holder.close()


LOOPBACK = ipaddress.IPv4Address("127.0.0.1")


def pairing_holder(address):
    """A socket of this test's own listening at the address, holding a port the gateway's pairing port then takes."""
    holder = socket.socket()
    holder.bind((str(address), 0))
    holder.listen()
    return holder, holder.getsockname()[1]


@pytest.mark.asyncio
async def test_a_pairing_port_refused_at_the_tailnet_address_draws_the_qr_with_the_local_one(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    holder, pairing = pairing_holder(LOOPBACK)
    try:
        async with switch_at(tmp_path, monkeypatch, pairing_port=pairing, local=local) as env:
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            # The QR's draw, or the window's end had the refusal at one address ended it.
            await awaited(lambda: env.switch.access.state()["window"] is None
                          or (env.row()["window"] or {}).get("qr") is not None)
            # The refusal at one address leaves the window open on the other.
            assert env.switch.access.state()["window"] is not None
            assert listener(env, target).pairing_server is not None and listener(env, LOOPBACK).pairing_server is None
            assert env.switch.ports.pairing_refusals() == [phone_ports.PortsRefused(
                LOOPBACK, pairing, f"port {pairing} at 127.0.0.1 is held by another process", None)]
            window = env.row()["window"]
            assert window is not None and window["qr"] is not None
            assert qr_text(env) == pairing_text(env, local=target)
            assert env.switch.network()["refused"] == [{"address": "127.0.0.1", "port": pairing, "reason": None}]
            assert env.logs == []
    finally:
        holder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("asked", [False, True], ids=["unused", "holding a request"])
async def test_a_window_whose_last_pairing_port_goes_ends_naming_the_refused_one_unless_it_holds_a_request(
        tmp_path, monkeypatch, asked):
    target = other_address()
    local, entry = on_network_at(target)
    holder, pairing = pairing_holder(target)
    try:
        async with switch_at(tmp_path, monkeypatch, pairing_port=pairing, local=local) as env:
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                          and listener(env, LOOPBACK).pairing_server is not None and env.switch.ports.pairing_refusals())
            access = env.switch.access
            if asked:
                newcomer = record_for(env, "New iPad")
                offer = access.pair(window_code(env), "s" * 22, newcomer.record.certificate, "New iPad", "127.0.0.1")
                await settled(lambda: (env.row()["window"] or {}).get("request") is not None)
            write_status(env, lambda s: s.update(BackendState="Stopped"))
            await settled(lambda: env.switch.ports.listening() == (target,))
            row = env.row()
            assert row["status"] == "ready"
            if asked:
                # A window holding a request stays to the request's own deadline, decided on the row, and ends in the
                # owner's words, never the refused bind's.
                assert row["window"]["request"]["pending"] == offer.pending
                assert access.state()["window"] is not None
                assert access.deny(offer.pending) is True
                await settled(lambda: env.row()["window"] is None)
                assert env.row()["ended"] == {"why": "denied"}
            else:
                assert (row["window"], row["ended"]) == (None, {"why": "port_held", "port": pairing, "address": str(target)})
                assert access.state()["window"] is None
            assert env.logs == []
    finally:
        holder.close()


@pytest.mark.asyncio
async def test_a_reading_that_raises_closes_every_listener_keeps_phone_access_and_is_said_once(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        access, panel = env.switch.access, env.switch.ports.panel_port
        real = phone_runtime.read_phone_networks
        raised = []

        def failing(path):
            raised.append(path)
            raise OSError("the settings file went mid-read")
        monkeypatch.setattr(phone_runtime, "read_phone_networks", failing)
        await settled(lambda: len(raised) >= 3)
        assert (env.switch.access, env.switch.ports) == (access, None)
        assert env.row() == {**OFF, "status": "checking", "detail": {"reason": MID_READ}}
        # No reading to show: the last one that landed is gone with its addresses.
        assert env.switch.network() is None
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        assert env.logs == ["phone watch reading failed: OSError('the settings file went mid-read')"]
        monkeypatch.setattr(phone_runtime, "read_phone_networks", real)
        await settled(lambda: env.row()["status"] == "ready")
        assert env.switch.access is access
        # The same failure after a reading that landed is said again.
        count = len(raised)
        monkeypatch.setattr(phone_runtime, "read_phone_networks", failing)
        await settled(lambda: len(raised) >= count + 2)
        assert env.logs == ["phone watch reading failed: OSError('the settings file went mid-read')"] * 2
        monkeypatch.setattr(phone_runtime, "read_phone_networks", real)
        await settled(lambda: env.row()["status"] == "ready")
        env.logs.clear()


MID_READ = "OSError('the settings file went mid-read')"


def failing_networks(raised):
    """A read of the networks turned on that raises, counting its calls in `raised`."""
    def failing(path):
        raised.append(path)
        raise OSError("the settings file went mid-read")
    return failing


@pytest.mark.asyncio
async def test_a_reading_that_raises_after_one_with_no_address_reads_checking_and_names_why(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await turned_on(env, "no_address")
        raised = []
        monkeypatch.setattr(phone_runtime, "read_phone_networks", failing_networks(raised))
        await settled(lambda: len(raised) >= 2)
        assert env.row() == {**OFF, "status": "checking", "detail": {"reason": MID_READ}}
        assert env.logs == ["phone watch reading failed: OSError('the settings file went mid-read')"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_reading_that_raises_while_the_records_cannot_be_read_keeps_records_unreadable(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch, start=False) as env:
        phone_runtime.PHONE_RECORDS_FILE.parent.mkdir(parents=True)
        phone_runtime.PHONE_RECORDS_FILE.write_text("not json")
        unreadable = {**OFF, "status": "records_unreadable",
                      "detail": {"reason": f"{phone_runtime.PHONE_RECORDS_FILE} is invalid: not JSON"}}
        env.switch.start()
        assert await turned_on(env, "records_unreadable") == unreadable
        raised = []
        monkeypatch.setattr(phone_runtime, "read_phone_networks", failing_networks(raised))
        await settled(lambda: len(raised) >= 2)
        assert env.row() == unreadable
        assert env.logs == [f"phone records not opened: {unreadable['detail']['reason']}",
                            f"phone watch reading failed: {MID_READ}"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_tailnet_read_that_raises_leaves_no_reading_to_reuse(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        real = phone_runtime.PhoneRuntime._read_tailnet
        raised = []

        async def failing(self):
            if raised:
                return await real(self)
            raised.append(True)
            # Tailscale stops as the read raises, and from here a tailnet reading is reused for a minute: only a read
            # that raised leaves none to reuse.
            write_status(env, lambda s: s.update(BackendState="Stopped"))
            monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 60)
            raise OSError("tailscale went mid-read")
        monkeypatch.setattr(phone_runtime.PhoneRuntime, "_read_tailnet", failing)
        await awaited(lambda: env.row()["status"] == "no_address")
        assert (env.row()["status"], cause_of(env)) == ("no_address", "tailscale_unreachable")
        assert env.logs == ["phone watch reading failed: OSError('tailscale went mid-read')"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_local_read_that_raises_reads_as_no_local_network_and_the_tailnet_listener_stays(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        kept = listener(env, LOOPBACK)

        def failing():
            raise OSError("scutil went mid-read")
        monkeypatch.setattr(phone_network, "read_local_network", failing)
        await awaited(lambda: env.switch.ports is not None and env.switch.ports.listening() == (LOOPBACK,))
        ports = env.switch.ports
        assert (env.row()["status"], ports is not None and ports.listeners.get(LOOPBACK) is kept) == ("ready", True)
        assert env.switch.network()["local_cause"] == "the local network read failed: OSError('scutil went mid-read')"
        assert env.logs == []


@pytest.mark.asyncio
async def test_an_address_still_binding_is_not_named_as_listening(tmp_path, monkeypatch):
    target = other_address()
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        inside, release = asyncio.Event(), asyncio.Event()
        real_bind = phone_ports.PhonePorts._bind

        async def held_bind(self, listener, port, number):
            if port is phone.Port.PANEL and listener.address == target:
                inside.set()
                await release.wait()
            return await real_bind(self, listener, port, number)
        monkeypatch.setattr(phone_ports.PhonePorts, "_bind", held_bind)
        env.status = mac_status(str(target))
        write_status(env)
        await inside.wait()
        try:
            assert env.switch.network()["listening"] == {"local": None, "tailnet": None}
        finally:
            release.set()
        await settled(lambda: env.switch.network()["listening"] == {"local": None, "tailnet": str(target)})



def qr_text(env):
    """What the row's QR reads, or None while it shows none."""
    window = env.row()["window"]
    if window is None or window["qr"] is None:
        return None
    return read_back(env.root, base64.b64decode(window["qr"]["png"]))


def pairing_text(env, local=None, tailnet=None, hostname="example.local"):
    """What the row's QR reads when it carries these addresses, the local one with the hostname, the recorded one
    unless the test names another."""
    return "1\n" + phone_qr.pairing_string(
        local=local, hostname=None if local is None else hostname, tailnet=tailnet,
        panel_port=env.switch.ports.panel_port, pairing_port=env.switch.ports.pairing_port,
        key_sha256=env.switch.identity.spki_sha256, code=window_code(env)) + "\n"


@pytest.mark.asyncio
async def test_the_qr_carries_every_address_whose_pairing_port_listens_and_drops_one_that_goes(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK) and qr_text(env) is not None)
        await awaited(lambda: qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK))
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
        code = window_code(env)
        first = env.row()["window"]["qr"]
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        await settled(lambda: env.switch.ports.listening() == (target,))
        # The same window, drawn again with the address left.
        await awaited(lambda: (env.row()["window"] or {}).get("qr") not in (None, first))
        assert qr_text(env) == pairing_text(env, local=target)
        assert window_code(env) == code
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_local_hostname_that_cannot_be_read_draws_no_qr_and_the_row_says_why(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                      and (env.row()["window"] or {}).get("qr") is not None)
        assert env.row()["window"]["qr"] == {
            "unmade": "this Mac's local hostname could not be read: configd holds no Setup:/Network/HostNames"}
        assert env.logs == ["phone pairing QR not drawn: this Mac's local hostname could not be read: "
                            "configd holds no Setup:/Network/HostNames"]


@pytest.mark.asyncio
async def test_a_hostname_that_could_not_be_read_is_read_again_at_the_next_reading_and_said_once(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                      and (env.row()["window"] or {}).get("qr") is not None)
        code = window_code(env)
        reads = sum(1 for command in env.commands if command == SHOW_HOSTNAMES)
        # Readings every 0.05 s: the hostname is read again at each while the QR is unmade.
        await settled(lambda: sum(1 for command in env.commands if command == SHOW_HOSTNAMES) >= reads + 3)
        assert env.row()["window"]["qr"] == {
            "unmade": "this Mac's local hostname could not be read: configd holds no Setup:/Network/HostNames"}
        env.local[SHOW_HOSTNAMES] = (0, HOSTNAMES)
        await awaited(lambda: "png" in env.row()["window"]["qr"])
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
        assert window_code(env) == code
        assert env.logs == ["phone pairing QR not drawn: this Mac's local hostname could not be read: "
                            "configd holds no Setup:/Network/HostNames"]


@pytest.mark.asyncio
async def test_a_qr_left_unmade_is_drawn_again_at_the_next_reading(tmp_path, monkeypatch):
    real_png, drawn = phone_qr.qr_png, []

    def unmade_once(text):
        drawn.append(text)
        return phone_qr.QrUnmade("osascript stood in for") if len(drawn) == 1 else real_png(text)
    monkeypatch.setattr(phone_qr, "qr_png", unmade_once)
    async with switch_at(tmp_path, monkeypatch) as env:
        await turned_on(env)
        await awaited(lambda: "png" in ((env.row()["window"] or {}).get("qr") or {}))
        assert qr_text(env) == pairing_text(env, tailnet=LOOPBACK)
        assert len(drawn) == 2
        assert env.logs == ["phone pairing QR not drawn: osascript stood in for"]


@pytest.mark.asyncio
async def test_a_qr_left_unmade_is_drawn_again_only_at_a_reading(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        # On in the file too, which the wake's reread of the settings keeps; a reading only when woken.
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                      and (env.row()["window"] or {}).get("qr") is not None)

        def reads():
            return sum(1 for command in env.commands if command == SHOW_HOSTNAMES)
        await asyncio.sleep(0.3)
        before = reads()
        # Checks that are no reading, the unmade QR's own among them, read nothing.
        await asyncio.sleep(0.5)
        assert reads() == before
        env.switch.switched()
        await settled(lambda: reads() > before)
        await asyncio.sleep(0.5)
        assert reads() == before + 1
        assert env.row()["window"]["qr"] == {
            "unmade": "this Mac's local hostname could not be read: configd holds no Setup:/Network/HostNames"}


@pytest.mark.asyncio
async def test_a_local_address_that_joins_a_tailnet_only_qr_draws_it_again_with_the_same_code(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        # On in the file too, which Turn on's save keeps.
        sidebar.save_settings({"phone_access": True}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (LOOPBACK,) and qr_text(env) is not None)
        assert qr_text(env) == pairing_text(env, tailnet=LOOPBACK)
        code = window_code(env)
        assert await daemon_route(env, "/phone/networks/on", {"hardware": entry["hardware"], "router": entry["router"]}) == (
            200, JSON_TYPE, b'{"ok": true}')
        await settled(lambda: env.switch.ports is not None and set(env.switch.ports.listening()) == {target, LOOPBACK})
        await awaited(lambda: qr_text(env) not in (None, pairing_text(env, tailnet=LOOPBACK)))
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
        assert window_code(env) == code
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_local_address_that_joins_a_tailnet_only_qr_while_the_hostname_is_unread_leaves_the_qr_unmade(
        tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        # On in the file too, which Turn on's save keeps.
        sidebar.save_settings({"phone_access": True}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (LOOPBACK,) and qr_text(env) is not None)
        assert qr_text(env) == pairing_text(env, tailnet=LOOPBACK)
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        assert await daemon_route(env, "/phone/networks/on", {"hardware": entry["hardware"], "router": entry["router"]}) == (
            200, JSON_TYPE, b'{"ok": true}')
        await settled(lambda: env.switch.ports is not None and set(env.switch.ports.listening()) == {target, LOOPBACK})
        # The QR drawn carries the tailnet address alone, so it does not stay for the two: the row says why there is
        # none.
        await awaited(lambda: "unmade" in ((env.row()["window"] or {}).get("qr") or {}))
        assert env.row()["window"]["qr"] == {
            "unmade": "this Mac's local hostname could not be read: configd holds no Setup:/Network/HostNames"}
        assert env.logs == ["phone pairing QR not drawn: this Mac's local hostname could not be read: "
                            "configd holds no Setup:/Network/HostNames"]


@pytest.mark.asyncio
async def test_a_hostname_renamed_while_the_window_is_open_is_drawn_again_with_the_same_code(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK) and qr_text(env) is not None)
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
        code = window_code(env)
        env.local[SHOW_HOSTNAMES] = (0, HOSTNAMES.replace("example", "renamed"))
        await awaited(lambda: qr_text(env) not in (None, pairing_text(env, local=target, tailnet=LOOPBACK)))
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK, hostname="renamed.local")
        assert window_code(env) == code
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_hostname_read_that_never_ends_lets_the_draw_go_keeps_a_drawn_qr_and_holds_no_stop(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_network, "READ_SECONDS", 0.2)
    target = other_address()
    local, entry = on_network_at(target)
    through, readers = threading.Event(), []
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            def held(argv, seconds, stdin):
                if (tuple(argv), stdin) == SHOW_HOSTNAMES:
                    readers.append((threading.current_thread().name, threading.current_thread().daemon))
                    through.wait()
                return recorded(env.local)(argv, seconds, stdin)

            monkeypatch.setattr(phone_network, "run_command", held)
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                          and (env.row()["window"] or {}).get("qr") is not None)
            assert env.row()["window"]["qr"] == {
                "unmade": "this Mac's local hostname could not be read: the hostname read did not end within 1.2 s"}
            # One read at a time, in a daemon thread of its own: every draw waits on the one that hangs.
            assert readers == [("local hostname read", True)]
            through.set()
            await awaited(lambda: "png" in env.row()["window"]["qr"])
            assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
            drawn = env.row()["window"]["qr"]
            # A read again at a later reading that hangs keeps the QR drawn, and the Off and stop below wait on none.
            through.clear()
            count = len(readers)
            await settled(lambda: len(readers) > count)
            await asyncio.sleep(1.5)
            assert env.row()["window"]["qr"] == drawn
            assert len(readers) == count + 1
            assert env.logs == ["phone pairing QR not drawn: this Mac's local hostname could not be read: "
                                "the hostname read did not end within 1.2 s"]
    finally:
        through.set()


@pytest.mark.asyncio
async def test_a_qr_is_withheld_once_one_of_its_addresses_loses_its_pairing_port_until_it_is_drawn_again(
        tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    holding, inside, release = threading.Event(), threading.Event(), threading.Event()
    real_png = phone_qr.qr_png

    def held_png(text):
        if holding.is_set():
            inside.set()
            release.wait(10)
        return real_png(text)
    monkeypatch.setattr(phone_qr, "qr_png", held_png)
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK) and qr_text(env) is not None)
            assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
            holding.set()
            write_status(env, lambda s: s.update(BackendState="Stopped"))
            await settled(lambda: env.switch.ports.listening() == (target,))
            await asyncio.wait_for(asyncio.to_thread(inside.wait, 10), 11)
            # The QR drawn carries the tailnet address, whose pairing port is gone: the row shows none until the
            # one for the local address alone is drawn, though the window stays open.
            assert env.row()["window"] is None
            assert env.switch.access.pairing_window() is not None
            release.set()
            await awaited(lambda: qr_text(env) is not None)
            assert qr_text(env) == pairing_text(env, local=target)
            assert env.logs == []
    finally:
        release.set()


@pytest.mark.asyncio
async def test_a_tailnet_address_that_joins_takes_the_qr_as_soon_as_its_pairing_port_binds(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        # On in the file too, which the wake's reread of the settings keeps.
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        write_status(env, lambda s: s.update(BackendState="Stopped"))
        # A reading only when woken: after the one that brings the tailnet, only the pairing bind's landing can redraw
        # the QR.
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
        # Each of those readings reads Tailscale, however soon it follows the one before: a wake that reused the status
        # read at the turn on would bind nothing at the tailnet address, and no later reading would.
        monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 0)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target,) and qr_text(env) is not None)
        assert qr_text(env) == pairing_text(env, local=target)
        first = env.row()["window"]["qr"]
        # Every row the page is told of from here: the window stays on it throughout, the old QR until the new one.
        shown, said = [], env.link.changed

        def changed():
            shown.append(env.row())
            said()
        env.link.changed = changed
        write_status(env)
        env.switch.switched()
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        await awaited(lambda: (env.row()["window"] or {}).get("qr") not in (None, first))
        assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
        assert [(row["status"], row["window"] is not None and row["window"]["qr"] is not None) for row in shown
                if row["status"] != "ready" or row["window"] is None or row["window"]["qr"] is None] == []
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_pairing_bind_that_lands_while_the_hostname_is_read_is_drawn_with_no_reading_after_it(tmp_path, monkeypatch):
    # Room for the held read below: it must not end as unread while the tailnet binds.
    monkeypatch.setattr(phone_network, "READ_SECONDS", 10)
    target = other_address()
    local, entry = on_network_at(target)
    holding, inside, through = threading.Event(), threading.Event(), threading.Event()
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            def held(argv, seconds, stdin):
                if holding.is_set() and (tuple(argv), stdin) == SHOW_HOSTNAMES:
                    inside.set()
                    through.wait(10)
                return recorded(env.local)(argv, seconds, stdin)

            monkeypatch.setattr(phone_network, "run_command", held)
            # On in the file too, which the wake's reread of the settings keeps.
            sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
            write_status(env, lambda s: s.update(BackendState="Stopped"))
            # A reading only when woken, so nothing but the bind's landing can draw the QR after the last one.
            monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
            # Each of those readings reads Tailscale, however soon it follows the one before: the second wake below
            # lands within milliseconds of the first, and a reading that reused the last status would bind nothing.
            monkeypatch.setattr(phone_runtime, "PHONE_WATCH_SECONDS", 0)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target,) and qr_text(env) is not None)
            assert qr_text(env) == pairing_text(env, local=target)
            # A reading draws the QR's local address again for its hostname, and that read holds.
            holding.set()
            env.switch.switched()
            await asyncio.wait_for(asyncio.to_thread(inside.wait, 10), 11)
            # The next reading brings the tailnet, whose pairing port binds while the draw waits on the hostname.
            write_status(env)
            env.switch.switched()
            await settled(lambda: env.switch.ports.pairing_at(LOOPBACK))
            holding.clear()
            through.set()
            await awaited(lambda: qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK))
            assert qr_text(env) == pairing_text(env, local=target, tailnet=LOOPBACK)
            assert env.logs == []
    finally:
        through.set()


@pytest.mark.asyncio
async def test_a_refused_local_bind_with_no_tailnet_reads_port_held_for_the_local_address(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    holder, panel = pairing_holder(target)
    try:
        async with switch_at(tmp_path, monkeypatch, panel_port=panel, local=local) as env:
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            write_status(env, lambda s: s.update(BackendState="Stopped"))
            env.switch.want(True)
            await settled(lambda: env.switch.network() is not None and env.switch.network()["refused"]
                          and cause_of(env) == "tailscale_unreachable")
            assert env.row() == {**OFF, "status": "port_held", "detail": {"port": panel, "address": str(target)}}
            assert env.logs == [f"phone ports not bound: port {panel} at {target} is held by another process"]
            env.logs.clear()
    finally:
        holder.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["turn off", "no local network read"])
async def test_the_local_address_that_goes_ends_its_connections_and_the_tailnet_listener_keeps_its_own(
        tmp_path, monkeypatch, how):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        # On in the file too, which Turn off's save keeps.
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        write_records(record_for(env, seen_after=1).record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        panel = env.switch.ports.panel_port
        # Plain connections that never start TLS: only their address's close ends one before the 10 s handshake limit.
        gone_reader, gone = await asyncio.wait_for(asyncio.open_connection(str(target), panel), 1)
        kept_reader, kept = await asyncio.wait_for(asyncio.open_connection("127.0.0.1", panel), 1)
        env.writers += [gone, kept]
        await settled(lambda: len(env.switch.ports.connections) == 2)
        access = env.switch.access
        if how == "turn off":
            assert await daemon_route(env, "/phone/networks/off", {"hardware": entry["hardware"], "router": entry["router"]}) == (
                200, JSON_TYPE, b'{"ok": true}')
        else:
            env.local = dict(NO_LOCAL_NETWORK)
        assert await asyncio.wait_for(gone_reader.read(), 2) == b""
        await settled(lambda: env.switch.ports.listening() == (LOOPBACK,))
        assert (env.row()["status"], env.switch.access) == ("ready", access)
        assert env.switch.network()["listening"] == {"local": None, "tailnet": "127.0.0.1"}
        assert [connection.listener.address for connection in env.switch.ports.connections] == [LOOPBACK]
        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(kept_reader.read(1), 0.3)
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(asyncio.open_connection(str(target), panel), 1)
        assert env.logs == []


LIVE_HEAD = [("Upgrade", "websocket"), ("Connection", "Upgrade"), ("Sec-WebSocket-Version", "13"),
             ("Sec-WebSocket-Key", base64.b64encode(b"k" * 16).decode())]
SNAPSHOT = (0x81, b'data: {"groups": []}\n\n')


async def first_live_messages(env, phone_identity, count=2):
    """The first `count` messages of a /live the phone opens at the first address the gateway listens on."""
    reader, _ = await phone_request(env, phone_identity, "GET", "/live", LIVE_HEAD)
    assert (await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 2)).startswith(b"HTTP/1.1 101 ")
    return [await server_message(reader) for _ in range(count)]


@pytest.mark.asyncio
async def test_a_live_stream_starts_with_the_tailnet_address_alone_when_no_local_network_is_on(tmp_path, monkeypatch):
    async with switch_at(tmp_path, monkeypatch) as env:
        one = record_for(env)
        write_records(one.record)
        await turned_on(env)
        assert await first_live_messages(env, one) == [
            (0x81, b'event: addresses\ndata: {"t": "127.0.0.1"}\n\n'), SNAPSHOT]
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_live_stream_starts_with_every_address_the_mac_listens_on_as_the_qr_names_them(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        one = record_for(env)
        write_records(one.record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        expected = json.dumps({"l": str(target), "h": "example.local", "t": "127.0.0.1"}).encode()
        assert await first_live_messages(env, one) == [(0x81, b"event: addresses\ndata: " + expected + b"\n\n"),
                                                       SNAPSHOT]
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_live_stream_sends_no_addresses_while_the_hostname_cannot_be_read_and_says_so_once(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
        one, two = record_for(env), record_for(env, label="Other iPhone")
        write_records(one.record, two.record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
        await settled(lambda: SHOW_HOSTNAMES in env.commands)
        reads = env.commands.count(SHOW_HOSTNAMES)
        # Without the hostname the local address cannot go (the app keeps the two together), and the tailnet one alone
        # would replace the saved local address: the phone keeps what it saved.
        assert await first_live_messages(env, one, count=1) == [SNAPSHOT]
        assert await first_live_messages(env, two, count=1) == [SNAPSHOT]
        # The streams read no hostname of their own: they name the one the watch read last.
        assert env.commands.count(SHOW_HOSTNAMES) - reads <= 1
        assert env.logs == ["phone live stream carried no addresses: this Mac's local hostname could not be read: "
                            "configd holds no Setup:/Network/HostNames"]
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_live_stream_whose_hostname_read_hangs_starts_at_once_with_the_one_read_before(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_network, "READ_SECONDS", 10)
    target = other_address()
    local, entry = on_network_at(target)
    holding, inside, through = threading.Event(), threading.Event(), threading.Event()
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            def held(argv, seconds, stdin):
                env.commands.append((tuple(argv), stdin))
                if holding.is_set() and (tuple(argv), stdin) == SHOW_HOSTNAMES:
                    inside.set()
                    through.wait(10)
                return recorded(env.local)(argv, seconds, stdin)

            monkeypatch.setattr(phone_network, "run_command", held)
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            one = record_for(env)
            write_records(one.record)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            await settled(lambda: SHOW_HOSTNAMES in env.commands)
            holding.set()
            await asyncio.wait_for(asyncio.to_thread(inside.wait, 10), 11)
            # A read hangs in scutil: the stream's first frame waits on none.
            started = time.monotonic()
            expected = json.dumps({"l": str(target), "h": "example.local", "t": "127.0.0.1"}).encode()
            assert await first_live_messages(env, one) == [(0x81, b"event: addresses\ndata: " + expected + b"\n\n"),
                                                           SNAPSHOT]
            # The hung read holds for 10 s (READ_SECONDS); a stream that waited on it would take that long.
            assert time.monotonic() - started < 5
            assert env.logs == []
    finally:
        through.set()


@pytest.mark.asyncio
async def test_a_live_stream_after_off_and_on_names_no_hostname_read_before_the_off(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_network, "READ_SECONDS", 10)
    target = other_address()
    local, entry = on_network_at(target)
    holding, inside, through = threading.Event(), threading.Event(), threading.Event()
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            def held(argv, seconds, stdin):
                env.commands.append((tuple(argv), stdin))
                if holding.is_set() and (tuple(argv), stdin) == SHOW_HOSTNAMES:
                    inside.set()
                    through.wait(10)
                return recorded(env.local)(argv, seconds, stdin)

            monkeypatch.setattr(phone_network, "run_command", held)
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            one = record_for(env)
            write_records(one.record)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            await settled(lambda: SHOW_HOSTNAMES in env.commands)
            env.switch.want(False)
            await settled(lambda: env.row()["status"] == "off" and env.switch.idle())
            # The hostname this On reads hangs in scutil; the one read before the Off speaks for no Mac now.
            holding.set()
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            await asyncio.wait_for(asyncio.to_thread(inside.wait, 10), 11)
            assert await first_live_messages(env, one, count=1) == [SNAPSHOT]
            assert env.logs == []
    finally:
        through.set()


RENAMED_HOSTNAMES = """<dictionary> {
  LocalHostName : renamed
}
"""


@pytest.mark.asyncio
async def test_a_live_stream_names_a_renamed_hostname_while_a_qr_without_the_local_address_shows(tmp_path, monkeypatch):
    target = other_address()
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    pairing = probe.getsockname()[1]
    probe.close()
    local, entry = on_network_at(target)
    holder = socket.socket()
    holder.bind((str(target), pairing))
    holder.listen()
    try:
        async with switch_at(tmp_path, monkeypatch, pairing_port=pairing, local=local) as env:
            # On in the file too, which the wake's reread of the settings keeps; a reading only when woken.
            sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
            monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
            one = record_for(env)
            write_records(one.record)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            assert page_route(env, "POST", "/phone/pair", b"")[0] == 200
            await settled(lambda: qr_text(env) is not None)
            assert qr_text(env) == pairing_text(env, tailnet=LOOPBACK)
            # The local pairing bind is refused, so the QR names the tailnet address alone and its draw reads no
            # hostname: the watch's own read is the one that learns the Mac was renamed.
            env.local[SHOW_HOSTNAMES] = (0, RENAMED_HOSTNAMES)
            reads = env.commands.count(SHOW_HOSTNAMES)
            env.switch.switched()
            await settled(lambda: env.commands.count(SHOW_HOSTNAMES) > reads and env.switch._hostname == "renamed.local")
            expected = json.dumps({"l": str(target), "h": "renamed.local", "t": "127.0.0.1"}).encode()
            assert await first_live_messages(env, one) == [(0x81, b"event: addresses\ndata: " + expected + b"\n\n"),
                                                           SNAPSHOT]
            assert env.logs == []
    finally:
        holder.close()


@pytest.mark.asyncio
async def test_a_hostname_that_cannot_be_read_is_said_again_once_an_addresses_event_went(tmp_path, monkeypatch):
    target = other_address()
    local, entry = on_network_at(target)
    async with switch_at(tmp_path, monkeypatch, local=local) as env:
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        sidebar.save_settings({"phone_access": True, "phone_networks": [entry]}, env.app.settings_path)
        monkeypatch.setattr(phone_runtime, "PHONE_LOCAL_SECONDS", 60)
        one, two, three = (record_for(env, label=label) for label in ("One iPhone", "Two iPhone", "Three iPhone"))
        write_records(one.record, two.record, three.record)
        await turned_on(env)
        await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK)
                      and isinstance(env.switch._hostname, phone_network.NoHostname))
        said = ["phone live stream carried no addresses: this Mac's local hostname could not be read: "
                "configd holds no Setup:/Network/HostNames"]
        assert await first_live_messages(env, one, count=1) == [SNAPSHOT]
        assert env.logs == said
        env.local[SHOW_HOSTNAMES] = (0, HOSTNAMES)
        env.switch.switched()
        await settled(lambda: env.switch._hostname == "example.local")
        expected = json.dumps({"l": str(target), "h": "example.local", "t": "127.0.0.1"}).encode()
        assert await first_live_messages(env, two) == [(0x81, b"event: addresses\ndata: " + expected + b"\n\n"),
                                                       SNAPSHOT]
        # The same cause again, after an event went: said again.
        env.local[SHOW_HOSTNAMES] = (0, "  No such key\n")
        env.switch.switched()
        await settled(lambda: isinstance(env.switch._hostname, phone_network.NoHostname))
        assert await first_live_messages(env, three, count=1) == [SNAPSHOT]
        assert env.logs == said * 2
        env.logs.clear()


@pytest.mark.asyncio
async def test_a_hostname_read_that_outlives_an_off_names_nothing_after_the_next_on(tmp_path, monkeypatch):
    monkeypatch.setattr(phone_network, "READ_SECONDS", 10)
    target = other_address()
    local, entry = on_network_at(target)
    first, second = (threading.Event(), threading.Event()), (threading.Event(), threading.Event())
    gates = [first, second]
    try:
        async with switch_at(tmp_path, monkeypatch, local=local) as env:
            def held(argv, seconds, stdin):
                env.commands.append((tuple(argv), stdin))
                if (tuple(argv), stdin) == SHOW_HOSTNAMES and gates:
                    inside, through = gates.pop(0)
                    inside.set()
                    through.wait(10)
                return recorded(env.local)(argv, seconds, stdin)

            monkeypatch.setattr(phone_network, "run_command", held)
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            one = record_for(env)
            write_records(one.record)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            await asyncio.wait_for(asyncio.to_thread(first[0].wait, 10), 11)
            env.switch.want(False)
            await settled(lambda: env.row()["status"] == "off" and env.switch.idle())
            # The read the watch started before the Off ends now, with the hostname of then.
            first[1].set()
            await asyncio.sleep(0.3)
            await turned_on(env)
            await settled(lambda: env.switch.ports.listening() == (target, LOOPBACK))
            await asyncio.wait_for(asyncio.to_thread(second[0].wait, 10), 11)
            assert await first_live_messages(env, one, count=1) == [SNAPSHOT]
            assert env.logs == []
    finally:
        first[1].set()
        second[1].set()


@pytest.mark.asyncio
async def test_a_live_stream_sends_no_addresses_while_a_wanted_address_does_not_listen(tmp_path, monkeypatch):
    target = other_address()
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    panel = probe.getsockname()[1]
    probe.close()
    local, entry = on_network_at(target)
    holder = socket.socket()
    holder.bind((str(target), panel))
    holder.listen()
    try:
        async with switch_at(tmp_path, monkeypatch, panel_port=panel, local=local) as env:
            sidebar.save_settings({"phone_networks": [entry]}, env.app.settings_path)
            one, two = record_for(env), record_for(env, label="Other iPhone")
            write_records(one.record, two.record)
            await turned_on(env)
            held = f"phone ports not bound: port {panel} at {target} is held by another process"
            await settled(lambda: env.switch.ports.listening() == (LOOPBACK,) and held in env.logs)
            # The local network is on and read, but its bind is refused: a tailnet-only set would make the phone
            # erase the local address and hostname it saved, so the stream names none until every address listens.
            assert await first_live_messages(env, one, count=1) == [SNAPSHOT]
            holder.close()
            await settled(lambda: set(env.switch.ports.listening()) == {target, LOOPBACK})
            expected = json.dumps({"l": str(target), "h": "example.local", "t": "127.0.0.1"}).encode()
            assert await first_live_messages(env, two) == [(0x81, b"event: addresses\ndata: " + expected + b"\n\n"),
                                                           SNAPSHOT]
            assert env.logs == [held]
            env.logs.clear()
    finally:
        holder.close()
