# ABOUTME: End to end across both processes: the real daemon classes in this process, the gateway as a real process,
# ABOUTME: and a phone that pairs over TLS with its own certificate, acts, and is revoked while the daemon types.
import asyncio
import base64
import hashlib
import ipaddress
import json
import signal
import socket
import ssl
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest

import sidebar
from gateway_peer import TOKEN, StandInLaunchd, until
from gateway_process import free_port, launched_gateway, link_folder, spare_home
from iterm_fakes import TakesKeys
from test_integration import SAMPLE_KEY, server_message
from test_phone import pairing_certificate, request_head
from test_phone_forwarding import answer, page_request
from test_phone_qr import read_back
from test_phone_switch import mac_status
from test_phone_tailnet import status_script
from test_prompt_guard import App

JSON = [("Content-Type", "application/json")]
SECRET = "poll-secret-placeholder"[:22]
#: Typed as two strokes, the text and then Enter, with a wait between them.
TYPE = json.dumps({"verb": "send", "session_id": "abc", "text": "ls\n"}).encode()
LIVE = [("Sec-WebSocket-Key", SAMPLE_KEY), ("Upgrade", "websocket"), ("Connection", "Upgrade")]
CHANGED = b'{"error": "phone access changed"}'


class HeldPane(TakesKeys):
    """An iTerm2 session that records each stroke typed into it, and holds the daemon after the first one until
    the test lets it go on, so a revocation can land between two strokes."""

    def __init__(self):
        self.session_id, self.typed = "abc", []
        self.first_typed, self.go_on = asyncio.Event(), asyncio.Event()

    async def async_send_text(self, text, suppress_broadcast=False):
        self.typed.append(text)
        if len(self.typed) == 1:
            self.first_typed.set()
            await self.go_on.wait()


class HeldAccounts:
    """An accounts route that checks its admission, waits in its worker thread to be let go, and checks again."""

    def __init__(self):
        self.inside, self.release, self.checked = threading.Event(), threading.Event(), threading.Event()
        self.outcomes = []

    def __call__(self, op, request, check):
        self.outcomes.append(self.outcome(check))
        self.inside.set()
        assert self.release.wait(20)
        self.outcomes.append(self.outcome(check))
        self.checked.set()

    @staticmethod
    def outcome(check):
        try:
            check()
        except sidebar.PhoneAccessChanged:
            return "refused"
        return "admitted"


@asynccontextmanager
async def stack(monkeypatch, tmp_path, records_write_seconds=0):
    """The daemon, built from its real classes over one fake pane, and the gateway as a process under a spare HOME,
    with a tailnet that puts this Mac at 127.0.0.1, where the phone comes from too. With
    `records_write_seconds`, each of the gateway's records writes takes that long."""
    with spare_home() as home:
        env = SimpleNamespace(home=home, tmp=tmp_path, logs=[], writers=[], pane=HeldPane(), accounts=HeldAccounts(),
                              records_write_seconds=records_write_seconds)
        env.settings = home / ".claude" / "agents-sidebar-settings.json"
        monkeypatch.setattr(sidebar, "SETTINGS_FILE", env.settings)
        monkeypatch.setattr(sidebar, "STATUS_DIR", str(tmp_path))
        # Past any hold of the pane here: a stroke left unanswered that long ends the typing, whatever the phone lost.
        monkeypatch.setattr(sidebar, "ANSWER_KEY_SECONDS", 120)
        env.address = ipaddress.IPv4Address("127.0.0.1")
        env.bin = home / "bin"
        env.bin.mkdir()
        env.script = status_script(env.bin)
        env.status = mac_status(str(env.address))
        env.script.output.write_text(json.dumps(env.status))
        env.panel, env.pairing = free_port(), free_port()
        page = tmp_path / "page.html"
        page.write_text("<h1>agents</h1>")
        app = sidebar.Sidebar(TOKEN, page, lambda: bridge.frame(),
                              lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text, asker)),
                              settings_path=env.settings, accounts_fn=env.accounts)
        env.app, env.server = app, sidebar.Server(app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        bridge.app = App(env.pane)
        bridge.latest = {"groups": [{"name": "AGENTS", "rows": [{"session_id": "abc", "state": "idle"}]}]}
        env.port = await env.server.start()
        env.server.heartbeat_task.cancel()
        # launchd names the gateway's process once start_gateway has spawned it.
        env.launchd = StandInLaunchd(None)
        env.listener = await sidebar.start_phone_link(env.server, bridge._phone_changed, env.logs.append,
                                                      env.launchd.job_pid, folder=link_folder(home))
        env.presence = env.listener.presence
        env.gateway = None
        try:
            start_gateway(env)
            yield env
        finally:
            env.accounts.release.set()
            env.pane.go_on.set()
            for writer in env.writers:
                writer.close()
            env.gateway.kill()
            await until(lambda: env.presence.current() is None)
            await env.listener.stop()
            env.server.listener.close()
            await env.server.listener.wait_closed()


def start_gateway(env):
    env.gateway = launched_gateway(env.home, env.bin, env.panel, env.pairing,
                                   records_write_seconds=env.records_write_seconds)
    env.launchd.pid = env.gateway.process.pid


async def row(env):
    response = await page_request(env, "GET", "/phone")
    assert response.startswith(b"HTTP/1.1 200 OK\r\n"), response
    return json.loads(response.split(b"\r\n\r\n", 1)[1])


async def row_until(env, predicate, seconds=20):
    async def wait():
        while True:
            shown = await row(env)
            if predicate(shown):
                return shown
            await asyncio.sleep(0.05)
    return await asyncio.wait_for(wait(), seconds)


def phone_context(env, identity=None):
    """A phone's TLS: this Mac's certificate is the only one it trusts, and its own is the one it paired."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(cafile=env.home / ".config" / "agents-sidebar" / "phone-identity" / "cert.pem")
    if identity is not None:
        context.load_cert_chain(identity.cert, identity.key)
    return context


async def phone_connect(env, port, identity=None):
    reader, writer = await asyncio.wait_for(asyncio.open_connection(
        str(env.address), port, ssl=phone_context(env, identity), server_hostname="", local_addr=("127.0.0.1", 0)), 5)
    env.writers.append(writer)
    return reader, writer


async def phone_asks(env, identity, method, path, body=b"", headers=()):
    """One request from the phone on the panel port -> (reader, writer), its answer not yet read."""
    reader, writer = await phone_connect(env, env.panel, identity)
    writer.write(request_head([*headers, ("Content-Length", str(len(body)))], method, path) + body)
    await writer.drain()
    return reader, writer


async def answered(reader, seconds=10):
    """-> (status, body) of the whole answer."""
    response = await asyncio.wait_for(reader.read(), seconds)
    head, _, body = response.partition(b"\r\n\r\n")
    return int(head.split(b" ", 2)[1]), body


async def turned_on(env):
    """Turns phone access on from the page once the gateway is up: a gateway that starts with the setting
    already on opens no window."""
    await until(lambda: env.presence.current() is not None)
    assert (await page_request(env, "POST", "/settings", b'{"phone_access": true}')).startswith(b"HTTP/1.1 200 OK\r\n")


async def paired_phone(env):
    """Turns phone access on from the page, and pairs the first phone through the window that opens -> the
    phone's identity."""
    await turned_on(env)
    identity = await pairs_through_the_window(env, "Work iPhone")
    env.pairing_id = identity.pairing_id
    return identity


async def another_paired_phone(env):
    """Opens a window from the page and pairs a second phone through it -> that phone's identity."""
    assert (await page_request(env, "POST", "/phone/pair")).startswith(b"HTTP/1.1 200 OK\r\n")
    return await pairs_through_the_window(env, "Spare iPhone")


async def scanned_window(env, other_than=None):
    """The open window's QR, read as a phone's camera would -> its fields. With `other_than`, a scan made
    before, waits for a window whose QR reads differently."""
    last_qr = None

    async def scan():
        nonlocal last_qr
        while True:
            shown = await row(env)
            # The gateway retries an unmade QR on its next network reading.
            last_qr = (shown["window"] or {}).get("qr")
            if shown["status"] == "ready" and last_qr is not None and "png" in last_qr:
                text = read_back(env.tmp, base64.b64decode(last_qr["png"])).split("\n")[1]
                scanned = parse_qs(urlsplit(text).query)
                if scanned != other_than:
                    return scanned
            await asyncio.sleep(0.05)

    try:
        scanned = await asyncio.wait_for(scan(), 20)
    except asyncio.TimeoutError:
        if last_qr is not None and "unmade" in last_qr:
            raise AssertionError(f"no QR to scan within 20 s. Last drawing failed: {last_qr['unmade']}") from None
        raise
    # No local network is turned on here, so the QR carries the tailnet address alone.
    assert (sorted(scanned), scanned["v"], scanned["t"], scanned["p"], scanned["q"]) == (
        ["c", "k", "p", "q", "t", "v"], ["2"], [str(env.address)], [str(env.panel)], [str(env.pairing)])
    return scanned


def key_sha256(der):
    """The SHA-256 of a certificate's public key, as SubjectPublicKeyInfo: what the QR's `k` pins."""
    public = subprocess.run(["/usr/bin/openssl", "x509", "-inform", "DER", "-pubkey", "-noout"], input=der,
                            capture_output=True, check=True, timeout=5).stdout
    key = subprocess.run(["/usr/bin/openssl", "pkey", "-pubin", "-outform", "DER"], input=public,
                         capture_output=True, check=True, timeout=5).stdout
    return hashlib.sha256(key).digest()


async def pinned_mac(env, scanned):
    """Connects to the pairing port as the app does -> (reader, writer) when the Mac reached is the one whose key
    the scanned QR pinned, else None, with the connection closed and nothing sent."""
    reader, writer = await phone_connect(env, env.pairing)
    der = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    if scanned["k"] != [base64.urlsafe_b64encode(key_sha256(der)).rstrip(b"=").decode()]:
        writer.close()
        return None
    return reader, writer


async def pairs_through_the_window(env, label):
    """Reads the open window's QR as a phone's camera would, pairs over the pairing port with a new certificate,
    and allows the request from the page -> the phone's identity, with its pairing id."""
    before = {item["pairing"] for item in (await row(env))["phones"]}
    scanned = await scanned_window(env)
    folder = env.tmp / f"phone-{len(before)}"
    folder.mkdir()
    cert = pairing_certificate(folder, ["basicConstraints=critical,CA:FALSE"])
    identity = SimpleNamespace(cert=cert, key=folder / "key.pem")
    reached = await pinned_mac(env, scanned)
    assert reached is not None, "the Mac at the pairing port is not the one whose key the QR pinned"
    reader, writer = reached
    body = json.dumps({"code": scanned["c"][0], "secret": SECRET, "certificate": cert.read_text(),
                       "label": label}).encode()
    writer.write(request_head([*JSON, ("Content-Length", str(len(body)))], "POST", "/pair") + body)
    await writer.drain()
    status, offered = await answered(reader)
    assert status == 200
    offer = json.loads(offered)
    shown = await row_until(env, lambda shown: shown["window"] is not None and shown["window"]["request"] is not None)
    assert shown["window"]["request"] == {"pending": offer["pending"], "label": label,
                                          "number": offer["number"], "state": "pending"}
    assert env.presence.current().pending == {"label": label, "number": offer["number"]}
    # The phone waits on its request, as it does while its owner reads the number on the Mac; then the Mac allows.
    reader, writer = await phone_connect(env, env.pairing)
    writer.write(request_head([("X-Pair-Poll", SECRET), ("Content-Length", "0")], "GET", "/pair/" + offer["pending"]))
    await writer.drain()
    allowed = await page_request(env, "POST", "/phone/allow", json.dumps({"pending": offer["pending"]}).encode())
    assert allowed == answer(200, {"ok": True})
    assert await answered(reader, 30) == (200, b'{"state":"paired"}')
    shown = await row_until(env, lambda shown: len(shown["phones"]) == len(before) + 1)
    [identity.pairing_id] = {item["pairing"] for item in shown["phones"]} - before
    return identity


async def typing_held_after_its_first_stroke(env, identity):
    """The phone asks for two strokes -> the reader its answer comes on, with the first typed and the daemon held before
    the second."""
    reader, _ = await phone_asks(env, identity, "POST", "/action", TYPE, JSON)
    await asyncio.wait_for(env.pane.first_typed.wait(), 10)
    assert env.pane.typed == ["ls"]
    return reader


async def worker_held_before_its_second_check(env, identity):
    """The phone asks for its accounts -> the daemon's worker thread, admitted once and held before it checks again."""
    await phone_asks(env, identity, "POST", "/accounts", b'{"op":"read"}', JSON)
    assert await asyncio.to_thread(env.accounts.inside.wait, 10)
    assert env.accounts.outcomes == ["admitted"]


async def held_worker_is_refused(env):
    """Lets the daemon's worker thread go on to its second check, which must refuse."""
    env.accounts.release.set()
    assert await asyncio.to_thread(env.accounts.checked.wait, 10)
    assert env.accounts.outcomes == ["admitted", "refused"]


@asynccontextmanager
async def gateway_frozen(env):
    """The gateway's loop held still for the block, by the launcher's SIGUSR1: it accepts nothing, answers nothing,
    cancels nothing and closes nothing, so what the daemon reads of a lease inside the block is what the gateway
    had done to it before. Held by the gateway itself and not by SIGSTOP, which a SIGCONT from any other process
    ends early."""
    held, let_go = env.home / "loop-held", env.home / "loop-let-go"
    env.gateway.signal(signal.SIGUSR1)
    await until(held.exists)
    try:
        yield
    finally:
        let_go.touch()
        await until(lambda: not held.exists())


async def no_second_stroke(env):
    """Lets the daemon go on from its first stroke; the second must never come."""
    env.pane.go_on.set()
    await asyncio.sleep(0.5)
    assert env.pane.typed == ["ls"]


async def forget(env, pairing_id=None):
    assert await page_request(env, "POST", "/phone/forget",
                              json.dumps({"pairing": pairing_id or env.pairing_id}).encode()) == answer(200, {"ok": True})


async def off(env):
    assert (await page_request(env, "POST", "/settings", b'{"phone_access": false}')).startswith(b"HTTP/1.1 200 OK\r\n")


@pytest.mark.asyncio
async def test_a_phone_pairs_through_both_processes_then_reads_acts_and_streams_and_a_second_live_is_refused(
        monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)
        reader, _ = await phone_asks(env, identity, "GET", "/settings")
        status, body = await answered(reader)
        assert (status, json.loads(body)["phone_access"]) == (200, True)
        env.pane.go_on.set()
        reader, _ = await phone_asks(env, identity, "POST", "/action", TYPE, JSON)
        assert await answered(reader) == (200, b'{"ok": true}')
        await until(lambda: env.pane.typed == ["ls", "\r"])
        live, live_writer = await phone_asks(env, identity, "GET", "/live", headers=LIVE)
        assert (await asyncio.wait_for(live.readuntil(b"\r\n\r\n"), 5)).startswith(b"HTTP/1.1 101 Switching Protocols\r\n")
        # The stream starts with where this Mac listens, as the QR names it, ahead of the daemon's first snapshot.
        assert await server_message(live) == (0x81, b'event: addresses\ndata: {"t": "127.0.0.1"}\n\n')
        first, frame = await server_message(live)
        assert first == 0x81 and json.loads(frame.decode().removeprefix("data: "))["groups"][0]["rows"] == [
            {"session_id": "abc", "state": "idle"}]
        second, _ = await phone_asks(env, identity, "GET", "/live", headers=LIVE)
        assert await answered(second) == (409, b'{"error":"this phone already has a live stream"}')
        # A phone without the paired certificate gets no byte from the panel port.
        with pytest.raises((ssl.SSLError, ConnectionResetError, asyncio.IncompleteReadError)):
            reader, writer = await phone_connect(env, env.panel)
            writer.write(request_head([("Content-Length", "0")], "GET", "/settings"))
            await writer.drain()
            assert await asyncio.wait_for(reader.readexactly(1), 5) == b"never"


@pytest.mark.asyncio
async def test_a_phone_holding_a_qr_from_before_a_reset_refuses_the_mac_it_reaches(monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path) as env:
        await turned_on(env)
        stale = await scanned_window(env)
        assert (await page_request(env, "POST", "/phone/reset")).startswith(b"HTTP/1.1 200 OK\r\n")
        fresh = await scanned_window(env, other_than=stale)
        assert fresh["k"] != stale["k"]
        assert await pinned_mac(env, stale) is None
        assert await pinned_mac(env, fresh) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["close", "abort"])
async def test_a_phone_that_hangs_up_before_its_answer_still_gets_its_whole_action_typed(monkeypatch, tmp_path, how):
    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)
        _, writer = await phone_asks(env, identity, "POST", "/action", TYPE, JSON)
        if how == "close":
            writer.close()
        else:
            writer.transport.abort()
        await asyncio.wait_for(env.pane.first_typed.wait(), 10)
        # Long enough for the gateway to have found no phone for its answer, and for the daemon to have heard a
        # lease's end, had the hang-up ended it.
        await asyncio.sleep(0.5)
        env.pane.go_on.set()
        await asyncio.sleep(0.5)
        assert env.pane.typed == ["ls", "\r"], f"typed {env.pane.typed!r} after the phone hung up"
        assert [line for line in env.gateway.lines if "phone answer not written" in line] != []


REVOCATIONS = {"forget": forget, "off": off}


@pytest.mark.asyncio
@pytest.mark.parametrize("gateway", ["frozen", "killed"])
@pytest.mark.parametrize("revocation", list(REVOCATIONS))
async def test_a_revocation_while_the_daemon_types_for_a_phone_stops_the_next_stroke(monkeypatch, tmp_path, revocation,
                                                                                     gateway):
    """Each revocation, with the daemon held before a worker thread's next check and before its next stroke. Once
    the revocation has been answered or shown, the gateway is frozen or killed, and only then is the daemon let
    go on: what refuses is what the gateway did by then, or the kernel's end of a dead gateway's leases."""
    async with stack(monkeypatch, tmp_path) as env:
        env.identity = await paired_phone(env)
        await typing_held_after_its_first_stroke(env, env.identity)
        await worker_held_before_its_second_check(env, env.identity)
        await REVOCATIONS[revocation](env)
        if gateway == "killed":
            assert env.gateway.kill() == -9
            await held_worker_is_refused(env)
            await no_second_stroke(env)
            return
        async with gateway_frozen(env):
            await held_worker_is_refused(env)
            await no_second_stroke(env)
        # And the phone's next request types nothing either.
        if revocation == "forget":
            # Its certificate is no longer one the panel port knows: the connection ends with no answer.
            try:
                reader, _ = await phone_asks(env, env.identity, "POST", "/action", TYPE, JSON)
                assert await asyncio.wait_for(reader.read(), 10) == b""
            except (ssl.SSLError, ConnectionResetError, BrokenPipeError):
                pass
        else:
            await row_until(env, lambda shown: shown["status"] == "off")
            with pytest.raises(ConnectionRefusedError):
                await phone_asks(env, env.identity, "POST", "/action", TYPE, JSON)
        assert env.pane.typed == ["ls"]


@pytest.mark.asyncio
async def test_a_tailnet_that_goes_mid_typing_revokes_nothing_and_leaves_nothing_listening(monkeypatch, tmp_path):
    """A failed Tailscale read only takes the tailnet listeners away: what the daemon does for a phone goes on to
    its end, as when any address goes, the phone stays paired on the row, and its next request finds nothing there."""
    async with stack(monkeypatch, tmp_path) as env:
        env.identity = await paired_phone(env)
        await typing_held_after_its_first_stroke(env, env.identity)
        await worker_held_before_its_second_check(env, env.identity)
        env.script.output.write_text("tailscale is not answering")
        shown = await row_until(env, lambda shown: shown["status"] == "no_address")
        assert [item["pairing"] for item in shown["phones"]] == [env.identity.pairing_id]
        env.accounts.release.set()
        assert await asyncio.to_thread(env.accounts.checked.wait, 10)
        assert env.accounts.outcomes == ["admitted", "admitted"]
        env.pane.go_on.set()
        await until(lambda: env.pane.typed == ["ls", "\r"])
        with pytest.raises(ConnectionRefusedError):
            await phone_asks(env, env.identity, "POST", "/action", TYPE, JSON)


@pytest.mark.asyncio
async def test_another_phones_forget_stops_this_phones_next_stroke_and_leaves_it_paired(monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)
        other = await another_paired_phone(env)
        typing = await typing_held_after_its_first_stroke(env, identity)
        await worker_held_before_its_second_check(env, identity)
        # Nothing of this phone's is cancelled by the other's Forget: only the shut of its request leases, done
        # before the page's answer, can refuse what the daemon does next.
        await forget(env, other.pairing_id)
        async with gateway_frozen(env):
            await held_worker_is_refused(env)
            await no_second_stroke(env)
        assert await answered(typing) == (503, CHANGED)
        shown = await row_until(env, lambda shown: len(shown["phones"]) == 1)
        assert [item["pairing"] for item in shown["phones"]] == [identity.pairing_id]
        env.pane.typed.clear()
        reader, _ = await phone_asks(env, identity, "POST", "/action", TYPE, JSON)
        assert await answered(reader) == (200, b'{"ok": true}')
        await until(lambda: env.pane.typed == ["ls", "\r"])


@pytest.mark.asyncio
async def test_the_gateway_killed_while_the_daemon_types_and_while_a_worker_thread_is_held_stops_both(
        monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)
        await typing_held_after_its_first_stroke(env, identity)
        reader, _ = await phone_asks(env, identity, "POST", "/accounts", b'{"op":"read"}', JSON)
        assert await asyncio.to_thread(env.accounts.inside.wait, 10)
        assert env.accounts.outcomes == ["admitted"]
        assert env.gateway.kill() == -9
        # The worker thread is let go before the daemon's loop has turned once since the kill.
        env.accounts.release.set()
        assert env.accounts.checked.wait(10)
        assert env.accounts.outcomes == ["admitted", "refused"]
        await no_second_stroke(env)
        await until(lambda: env.presence.current() is None)
        assert await row(env) == {"status": "gateway_unreachable", "detail": None, "window": None, "ended": None,
                                  "phones": [], "network": None}
        assert await page_request(env, "POST", "/phone/pair") == answer(503, {"error": "the phone gateway is unreachable"})
        rev = env.bridge.phone_rev
        start_gateway(env)
        shown = await row_until(env, lambda shown: shown["status"] == "ready")
        assert [item["label"] for item in shown["phones"]] == ["Work iPhone"]
        assert env.bridge.phone_rev > rev
        env.pane.typed.clear()
        reader, _ = await phone_asks(env, identity, "POST", "/action", TYPE, JSON)
        assert await answered(reader) == (200, b'{"ok": true}')
        await until(lambda: env.pane.typed == ["ls", "\r"])


def answer_read_and_connection_held(env, context, request, held):
    """A TLS client over memory BIOs from 127.0.0.1: sends `request`, reads the whole answer and the gateway's
    close_notify, never sends its own, and leaves its TCP socket open in `held` -> the answer."""
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing)
    raw = socket.create_connection((str(env.address), env.panel), timeout=10, source_address=("127.0.0.1", 0))
    held.append(raw)
    while True:
        try:
            tls.do_handshake()
            break
        except ssl.SSLWantReadError:
            raw.sendall(outgoing.read())
            incoming.write(raw.recv(65536))
    raw.sendall(outgoing.read())
    tls.write(request)
    raw.sendall(outgoing.read())
    answer = b""
    while True:
        incoming.write(raw.recv(65536))
        try:
            while chunk := tls.read(65536):
                answer += chunk
        except ssl.SSLWantReadError:
            continue
        except ssl.SSLZeroReturnError:
            pass
        return answer


@pytest.mark.asyncio
async def test_the_gateway_stops_within_its_bound_while_a_phone_withholds_close_notify_after_its_answer(
        monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path) as env:
        identity = await paired_phone(env)
        held = []
        try:
            answer = await asyncio.to_thread(answer_read_and_connection_held, env, phone_context(env, identity),
                                             request_head([("Content-Length", "0")], "GET", "/settings"), held)
            assert answer.startswith(b"HTTP/1.1 200 OK\r\n"), answer[:80]
            # The gateway's connection task has ended; its transport waits on the phone's close_notify.
            await asyncio.sleep(0.2)
            began = time.monotonic()
            env.gateway.signal(signal.SIGTERM)
            status = await asyncio.to_thread(env.gateway.ended, 15)
            took = time.monotonic() - began
        finally:
            for raw in held:
                raw.close()
        assert (status, env.gateway.lines[-1]) == (0, "gateway: stopped")
        assert took < 1, took


@pytest.mark.asyncio
async def test_a_stop_that_a_records_write_outlasts_gives_up_at_its_bound_and_says_so(monkeypatch, tmp_path):
    async with stack(monkeypatch, tmp_path, records_write_seconds=3) as env:
        identity = await paired_phone(env)
        # The phone's first request of the run queues a records write, which the stop then waits on.
        reader, _ = await phone_asks(env, identity, "GET", "/settings")
        assert (await answered(reader))[0] == 200
        began = time.monotonic()
        env.gateway.signal(signal.SIGTERM)
        await until(lambda: "gateway: stop not finished within 2 s" in env.gateway.lines)
        gave_up = time.monotonic() - began
        assert 1.9 < gave_up < 2.6, gave_up
        assert await asyncio.to_thread(env.gateway.ended, 15) == 0
        assert env.gateway.lines[-1] == "gateway: stop not finished within 2 s"


@pytest.mark.asyncio
@pytest.mark.parametrize("path, body", [("/phone/forget", "pairing"), ("/phone/reset", None)], ids=["forget", "reset"])
async def test_a_page_action_the_page_was_told_failed_is_not_carried_out_once_the_gateway_runs_again(
        monkeypatch, tmp_path, path, body):
    async with stack(monkeypatch, tmp_path) as env:
        await paired_phone(env)
        sent = b"" if body is None else json.dumps({body: env.pairing_id}).encode()
        # Frozen for longer than the daemon waits on it: the page reads that the gateway is unreachable, and the
        # request is still in gateway.sock's queue when the gateway runs again.
        async with gateway_frozen(env):
            assert await page_request(env, "POST", path, sent) == answer(
                503, {"error": "the phone gateway is unreachable"})
        # Long enough for the gateway to have read everything that waited in its queue.
        await asyncio.sleep(2)
        shown = await row(env)
        assert (shown["status"], [item["pairing"] for item in shown["phones"]]) == ("ready", [env.pairing_id])
        assert f"gateway: link: POST {path} not carried out: the daemon had stopped waiting for its answer" \
            in env.gateway.lines
