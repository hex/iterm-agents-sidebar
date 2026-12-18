# ABOUTME: Drives the gateway's end of the phone link against the daemon's real end: leases and presence through
# ABOUTME: DaemonLink to a real LeaseListener, Server and Sidebar, and gateway.sock's ControlListener, over Unix sockets.
import asyncio
import os
import socket
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

import http_wire
import phone_gateway
import phone_link
import phone_pairing as pairing
import sidebar
from gateway_peer import daemon_at, until
from test_phone_leases import paired
from test_lease_listener import Dispatched, WaitingAccounts
from test_phone_pairing import access_at

ROOT = Path(__file__).resolve().parent.parent
JSON = "application/json"
FOCUS = b'{"verb":"focus","session_id":"abc"}'
GATEWAY_STATE = phone_gateway.GatewayState("2026.11.10", 4, None)


@asynccontextmanager
async def gateway_at(env, state_fn=lambda: GATEWAY_STATE):
    """The gateway's DaemonLink to the daemon in `env`, its presence connection up and its first message read."""
    link = phone_gateway.DaemonLink(env.folder, print)
    presence = asyncio.ensure_future(link.presence(state_fn))
    try:
        await until(lambda: env.presence.current() is not None)
        yield link
    finally:
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)
        await until(lambda: env.presence.current() is None)


@asynccontextmanager
async def phone_asking(tmp_path, monkeypatch):
    """A PhoneAccess with one paired phone -> (its env, the phone's asker)."""
    async with access_at(tmp_path, monkeypatch) as phones:
        pairing_id = await paired(phones)
        yield phones, pairing.FromPhone(phones.access, pairing_id, phones.access.generation)


@pytest.mark.asyncio
async def test_a_lease_reaches_the_daemons_route_as_the_gateway_and_returns_its_reply_unchanged(
        short_folder, tmp_path, monkeypatch):
    askers = []
    async with daemon_at(short_folder, action_fn=lambda sid, verb, text, asker: askers.append((sid, verb, asker))) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            reply = await lease.send("POST", "/action", JSON, FOCUS)
            await lease.done()
    assert reply == phone_gateway.Reply(200, JSON, b'{"ok": true}')
    assert [(sid, verb, type(by)) for sid, verb, by in askers] == [("abc", "focus", sidebar.FromGateway)]


class GatewayLoop:
    """The gateway's own event loop, in a thread of its own, as its own process would have it: blocking the
    daemon's loop leaves this one running."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()

    def run(self, coroutine):
        """-> an awaitable of `coroutine`, run on the gateway's loop."""
        return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coroutine, self.loop))

    def close(self):
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.mark.asyncio
async def test_a_forget_on_the_gateways_loop_refuses_a_thread_effect_with_the_daemons_loop_blocked(
        short_folder, tmp_path, monkeypatch):
    accounts = WaitingAccounts()
    may_forget, forgotten = threading.Event(), threading.Event()

    async def gateway_side(env):
        async with phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
            async with link.lease(asker) as lease:
                sending = asyncio.ensure_future(lease.send("POST", "/accounts", JSON, b'{"op":"read"}'))
                assert await asyncio.to_thread(may_forget.wait, 10)
                assert phones.access.forget(asker.pairing_id) is True
                forgotten.set()
                ended = await sending
                await lease.done()
        return ended

    gateway = GatewayLoop()
    try:
        async with daemon_at(short_folder, accounts_fn=accounts) as env:
            gateway_ended = gateway.run(gateway_side(env))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            # From here to the assertion nothing awaits: the daemon's loop is blocked, and only the gateway's loop,
            # the kernel and the daemon's worker thread move.
            may_forget.set()
            assert forgotten.wait(10)
            accounts.release.set()
            assert accounts.checked.wait(10)
            assert accounts.outcomes == ["admitted", "refused"]
            # The route's reply and the lease's end are both ready once the daemon's loop runs again; which the
            # gateway reads first is the loop's order, and either is right.
            await gateway_ended
    finally:
        gateway.close()


@pytest.mark.asyncio
async def test_a_revocation_before_the_reply_ends_the_send_with_no_reply(short_folder, tmp_path, monkeypatch):
    accounts = WaitingAccounts()
    async with daemon_at(short_folder, accounts_fn=accounts) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            sending = asyncio.ensure_future(lease.send("POST", "/accounts", JSON, b'{"op":"read"}'))
            assert await asyncio.to_thread(accounts.inside.wait, 10)
            phones.access.suspend(pairing.SuspendCause.RESETTING)
            assert await sending == phone_gateway.LeaseEnded("the daemon ended the lease before its reply")
            accounts.release.set()
            await lease.done()
        assert await asyncio.to_thread(accounts.checked.wait, 10)
        assert accounts.outcomes == ["admitted", "refused"]


@pytest.mark.asyncio
async def test_a_task_the_daemon_holds_under_a_lease_ends_when_the_gateway_shuts_it_and_done_waits_for_it(
        short_folder, tmp_path, monkeypatch):
    dispatched = Dispatched()
    async with daemon_at(short_folder, action_fn=dispatched) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            assert await lease.send("POST", "/action", JSON, FOCUS) == phone_gateway.Reply(200, JSON, b'{"ok": true}')
            done = asyncio.ensure_future(lease.done())
            await asyncio.sleep(0.2)
            assert not done.done()
            assert dispatched.ended == []
            phones.access.suspend(pairing.SuspendCause.RESETTING)
            await asyncio.wait_for(done, 10)
            assert dispatched.ended == ["cancelled"]


@pytest.mark.asyncio
async def test_a_lease_stays_held_after_its_reply_so_a_forget_then_still_refuses_the_daemons_effects(
        short_folder, tmp_path, monkeypatch):
    dispatched = Dispatched()
    async with daemon_at(short_folder, action_fn=dispatched) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            assert await lease.send("POST", "/action", JSON, FOCUS) == phone_gateway.Reply(200, JSON, b'{"ok": true}')
            assert dispatched.asker.admits() is True
            phones.access.forget(asker.pairing_id)
            assert dispatched.asker.admits() is False
            await asyncio.wait_for(lease.done(), 10)


def counting_accepts(monkeypatch):
    """-> the list of every connection the daemon accepts from here on, each as the descriptor it was checked on."""
    accepted = []
    peer_uid = phone_link.peer_uid
    monkeypatch.setattr(phone_link, "peer_uid", lambda sock: accepted.append(sock.fileno()) or peer_uid(sock))
    return accepted


@pytest.mark.asyncio
async def test_no_lease_is_forwarded_before_presence_has_said_its_first_message(short_folder, tmp_path, monkeypatch):
    accepted = counting_accepts(monkeypatch)
    async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker):
        link = phone_gateway.DaemonLink(short_folder, print)
        async with link.lease(asker) as lease:
            assert lease == phone_gateway.NoDaemon("no presence has told the daemon this gateway's protocol yet")
        await asyncio.sleep(0.1)
        assert accepted == []
        presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
        try:
            await until(lambda: env.presence.current() is not None)
            async with link.lease(asker) as lease:
                assert await lease.send("POST", "/action", JSON, FOCUS) == phone_gateway.Reply(200, JSON, b'{"ok": true}')
                await lease.done()
            assert len(accepted) == 2
        finally:
            presence.cancel()
            await asyncio.gather(presence, return_exceptions=True)
            await until(lambda: env.presence.current() is None)


#: A daemon in a process of its own: daemon.sock and presence only, each presence change printed, until killed.
#: launchd names argv[3] as the gateway's pid.
DAEMON_PROCESS = """
import asyncio, pathlib, sys
sys.path.insert(0, sys.argv[1])
import sidebar

async def gateway_pid():
    return int(sys.argv[3])

async def main():
    presence = sidebar.Presence(lambda: print("presence", presence.current(), flush=True), print)
    listener = sidebar.LeaseListener(None, presence, sidebar.PhoneOnFlag(True), print, gateway_pid,
                                     folder=pathlib.Path(sys.argv[2]))
    print(await listener.start(), flush=True)
    await asyncio.Event().wait()

asyncio.run(main())
"""


async def line_of(process):
    """The next line `process` prints, within 10 s; killing it ends a read still waiting."""
    return await asyncio.wait_for(asyncio.to_thread(process.stdout.readline), 10)


@pytest.mark.asyncio
async def test_presence_says_its_first_message_again_to_a_daemon_that_restarted(short_folder, tmp_path, monkeypatch):
    first = subprocess.Popen([sys.executable, "-c", DAEMON_PROCESS, str(ROOT), str(short_folder), str(os.getpid())],
                             stdout=subprocess.PIPE, text=True,
                             env={"PYTHONDONTWRITEBYTECODE": "1", "HOME": os.environ["HOME"]})
    link = phone_gateway.DaemonLink(short_folder, print)
    presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
    try:
        assert await line_of(first) == "LinkListening()\n"
        said = "presence PresenceState(version='2026.11.10', protocol=3, rev=4, pending=None)\n"
        assert [await line_of(first) for _ in range(2)] == ["presence None\n", said]
        first.kill()
        assert first.wait(10) == -9
        async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker):
            await until(lambda: env.presence.current() == sidebar.PresenceState("2026.11.10", 3, 4, None), 10)
            async with link.lease(asker) as lease:
                assert await lease.send("POST", "/action", JSON, FOCUS) == phone_gateway.Reply(200, JSON, b'{"ok": true}')
                await lease.done()
            presence.cancel()
            await asyncio.gather(presence, return_exceptions=True)
            await until(lambda: env.presence.current() is None)
    finally:
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)
        first.kill()
        first.wait(10)
        first.stdout.close()


@pytest.mark.asyncio
async def test_presence_says_each_change_of_the_gateways_state_and_nothing_when_none(short_folder):
    states = [GATEWAY_STATE]
    async with daemon_at(short_folder) as env, gateway_at(env, lambda: states[-1]) as link:
        said = len(env.changes)
        link.changed()
        await asyncio.sleep(0.2)
        assert len(env.changes) == said
        states.append(phone_gateway.GatewayState("2026.11.10", 5, phone_gateway.PendingPairing("phone", "042817")))
        link.changed()
        await until(lambda: env.presence.current().rev == 5)
        assert env.presence.current() == sidebar.PresenceState("2026.11.10", 3, 5, {"label": "phone", "number": "042817"})
        assert len(env.changes) == said + 1


def read_presence_head_and_message(sock):
    data = b""
    while b"\r\n\r\n" not in data or not data.endswith(b"\n") or data.endswith(b"\r\n\r\n"):
        chunk = sock.recv(1)
        assert chunk, f"the connection ended after {data!r}"
        data += chunk
    return data


@pytest.mark.asyncio
async def test_with_no_daemon_listening_a_lease_gets_no_daemon(short_folder, tmp_path, monkeypatch):
    """Presence has said its first message to a socket that then stopped listening: the socket file gone, then one
    bound by no listener; and once that presence connection ends, no lease is tried at all."""
    path = short_folder / "daemon.sock"
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(path))
    listening.listen(1)
    listening.settimeout(10)
    link = phone_gateway.DaemonLink(short_folder, print)
    presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
    try:
        held, _ = await asyncio.to_thread(listening.accept)
        async with phone_asking(tmp_path, monkeypatch) as (phones, asker):
            with held:
                held.settimeout(10)
                assert await asyncio.to_thread(read_presence_head_and_message, held) \
                    == b"GET /presence HTTP/1.1\r\n\r\n" + phone_gateway.presence_message(GATEWAY_STATE)
                listening.close()
                path.unlink()
                async with link.lease(asker) as lease:
                    assert lease == phone_gateway.NoDaemon("the daemon is not listening: No such file or directory")
                with socket.socket(socket.AF_UNIX) as bound:
                    bound.bind(str(path))
                    async with link.lease(asker) as lease:
                        assert lease == phone_gateway.NoDaemon("the daemon is not listening: Connection refused")
                path.unlink()
            unsaid = phone_gateway.NoDaemon("no presence has told the daemon this gateway's protocol yet")
            leases = []

            async def lease_after_presence_ended():
                while True:
                    async with link.lease(asker) as lease:
                        leases.append(lease)
                        if lease == unsaid:
                            return
                    await asyncio.sleep(0.01)

            await asyncio.wait_for(lease_after_presence_ended(), 10)
    finally:
        listening.close()
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)


@pytest.mark.asyncio
async def test_a_link_folder_that_is_not_this_users_alone_refuses_a_lease_and_connects_nothing(
        short_folder, tmp_path, monkeypatch):
    short_folder.chmod(0o755)
    link = phone_gateway.DaemonLink(short_folder, print)
    async with phone_asking(tmp_path, monkeypatch) as (phones, asker):
        with pytest.raises(phone_link.LinkRefused, match="has mode 755, not 700"):
            async with link.lease(asker):
                pass


async def forget_before_the_lease(phones, asker, monkeypatch):
    phones.access.forget(asker.pairing_id)


def forgetting_while_the_lease_connects(pairing_id_of):
    """-> a step that forgets the phone `pairing_id_of(phones, asker)` names once the lease's connect returns."""
    async def forget(phones, asker, monkeypatch):
        forgotten = await pairing_id_of(phones, asker)
        loop = asyncio.get_running_loop()
        connect = loop.sock_connect

        async def connect_then_forget(sock, address):
            await connect(sock, address)
            phones.access.forget(forgotten)

        monkeypatch.setattr(loop, "sock_connect", connect_then_forget)
    return forget


async def its_own(phones, asker):
    return asker.pairing_id


async def another_phone(phones, asker):
    """Any Forget shuts every request lease, and this one is not held yet: only the generation says so."""
    return await paired(phones)


@pytest.mark.asyncio
@pytest.mark.parametrize("forget", [forget_before_the_lease, forgetting_while_the_lease_connects(its_own),
                                    forgetting_while_the_lease_connects(another_phone)],
                         ids=["before", "while it connects", "another phone while it connects"])
async def test_a_phone_forgotten_before_its_lease_is_held_gets_none_and_nothing_is_routed(
        short_folder, tmp_path, monkeypatch, forget):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        await forget(phones, asker, monkeypatch)
        async with link.lease(asker) as lease:
            assert lease == phone_gateway.NotAdmitted()
        await asyncio.sleep(0.1)
    assert routed == []


def revoking_while_the_lease_opens(revoke):
    """-> a step after which `revoke(phones, forgotten)` runs while the lease's stream is being opened over its
    connected socket, the gateway's last wait before it gives the lease out."""
    async def arrange(phones, asker, monkeypatch, pairing_id_of):
        named = await pairing_id_of(phones, asker)
        opened = asyncio.open_unix_connection

        async def open_then_revoke(*args, **kwargs):
            asyncio.get_running_loop().call_soon(revoke, phones, named)
            return await opened(*args, **kwargs)

        monkeypatch.setattr(asyncio, "open_unix_connection", open_then_revoke)
    return arrange


@pytest.mark.asyncio
@pytest.mark.parametrize("revoke, pairing_id_of", [
    (lambda phones, named: phones.access.forget(named), its_own),
    (lambda phones, named: phones.access.forget(named), another_phone),
    (lambda phones, named: phones.access.suspend(pairing.SuspendCause.RESETTING), its_own),
], ids=["its own forget", "another phone's forget", "a suspension"])
async def test_a_revocation_while_the_lease_is_being_opened_forwards_nothing(
        short_folder, tmp_path, monkeypatch, revoke, pairing_id_of):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        await revoking_while_the_lease_opens(revoke)(phones, asker, monkeypatch, pairing_id_of)
        async with link.lease(asker) as lease:
            # Held before the wait the revocation landed in, so it was shut: nothing can be sent on it.
            assert isinstance(lease, phone_gateway.LeaseClient), lease
            assert await lease.send("POST", "/action", JSON, FOCUS) \
                == phone_gateway.LeaseEnded("the lease ended before its request was sent")
            await asyncio.wait_for(lease.done(), 10)
        await asyncio.sleep(0.1)
    assert routed == []


async def frames_of(stream, count):
    """The next `count` whole frames of a live stream, as (opcode, payload)."""
    return [await asyncio.wait_for(stream.__anext__(), 10) for _ in range(count)]


async def frames_to_the_end(stream):
    """Every frame still to come on a live stream, which must end within 5 s."""
    async def rest():
        return [frame async for frame in stream]
    try:
        return await asyncio.wait_for(rest(), 5)
    except asyncio.TimeoutError:
        raise AssertionError("the live stream was still open 5 s after what should have ended it") from None


START = [(http_wire.LIVE_TEXT, sidebar.sse_frame({"groups": []})), (http_wire.LIVE_TEXT, sidebar.heartbeat_frame(True))]
CLOSE = (http_wire.LIVE_CLOSE, b"")


@pytest.mark.asyncio
async def test_a_live_lease_relays_whole_frames_in_order_until_its_own_phone_is_forgotten(short_folder, tmp_path, monkeypatch):
    async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker), \
            gateway_at(env) as link:
        other = await paired(phones)
        async with link.live(asker) as live:
            stream = (await live.open()).__aiter__()
            assert await frames_of(stream, 2) == START
            large = sidebar.sse_frame({"groups": [], "pad": "x" * 30000})
            env.server.broadcast(large)
            env.server.broadcast(sidebar.sse_frame({"groups": [], "phone_rev": 3}))
            assert await frames_of(stream, 2) == [(http_wire.LIVE_TEXT, large),
                                                  (http_wire.LIVE_TEXT, sidebar.sse_frame({"groups": [], "phone_rev": 3}))]
            phones.access.forget(other)
            after = sidebar.sse_frame({"groups": [], "phone_rev": 4})
            env.server.broadcast(after)
            assert await frames_of(stream, 1) == [(http_wire.LIVE_TEXT, after)]
            phones.access.forget(asker.pairing_id)
            assert await frames_to_the_end(stream) == [CLOSE]
        await until(lambda: env.server.subscribers == set())


@pytest.mark.asyncio
async def test_a_suspension_ends_a_live_lease(short_folder, tmp_path, monkeypatch):
    async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker), \
            gateway_at(env) as link:
        async with link.live(asker) as live:
            stream = (await live.open()).__aiter__()
            assert await frames_of(stream, 2) == START
            phones.access.suspend(pairing.SuspendCause.RESETTING)
            assert await frames_to_the_end(stream) == [CLOSE]
        await until(lambda: env.server.subscribers == set())


@pytest.mark.asyncio
async def test_a_live_lease_relays_a_snapshot_frame_over_64_kib(short_folder, tmp_path, monkeypatch):
    async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker), \
            gateway_at(env) as link:
        async with link.live(asker) as live:
            stream = (await live.open()).__aiter__()
            assert await frames_of(stream, 2) == START
            snapshot = sidebar.sse_frame({"groups": [], "pad": "x" * 70000})
            env.server.broadcast(snapshot)
            try:
                assert await frames_of(stream, 1) == [(http_wire.LIVE_TEXT, snapshot)]
            finally:
                phones.access.forget(asker.pairing_id)


@pytest.mark.asyncio
async def test_a_daemon_frame_over_the_gateways_own_cap_is_refused_whole(short_folder, tmp_path, monkeypatch):
    monkeypatch.setattr(phone_gateway, "LIVE_LEASE_FRAME_LIMIT", 1000)
    async with daemon_at(short_folder) as env, phone_asking(tmp_path, monkeypatch) as (phones, asker), \
            gateway_at(env) as link:
        async with link.live(asker) as live:
            stream = (await live.open()).__aiter__()
            assert await frames_of(stream, 2) == START
            env.server.broadcast(sidebar.sse_frame({"groups": [], "pad": "x" * 30000}))
            try:
                with pytest.raises(ValueError, match="^a 30033-byte frame, over the limit of 1000$"):
                    await frames_of(stream, 1)
            finally:
                phones.access.forget(asker.pairing_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("method, target, content_type", [
    ("POST", "/action HTTP/1.1\r\nX-Forged: 1\r\n\r\nPOST /action", JSON),
    ("POST /x", "/action", JSON),
    ("POST", "/action", "application/json\r\nContent-Length: 0"),
    ("POST", "action", JSON),
], ids=["a line break in the target", "a space in the method", "a line break in the type", "no leading slash"])
async def test_a_request_head_that_would_not_be_one_request_is_refused_before_a_byte_is_sent(
        short_folder, tmp_path, monkeypatch, method, target, content_type):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            with pytest.raises(ValueError, match="not one request head"):
                await lease.send(method, target, content_type, FOCUS)
    assert routed == []


@pytest.mark.asyncio
async def test_presence_cancelled_leaves_no_task_of_its_own_running(short_folder):
    async with daemon_at(short_folder) as env:
        before = asyncio.all_tasks()
        link = phone_gateway.DaemonLink(short_folder, print)
        presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
        await until(lambda: env.presence.current() is not None)
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)
        await until(lambda: env.presence.current() is None)
        await asyncio.sleep(0.1)
        assert sorted(task.get_coro().__qualname__ for task in asyncio.all_tasks() - before if not task.done()) == []


def read_request_head(sock):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        assert chunk, f"the connection ended after {data!r}"
        data += chunk
    return data


@pytest.mark.asyncio
async def test_bytes_after_a_reply_are_logged_as_a_protocol_error_and_done_still_waits_for_the_close(
        short_folder, tmp_path, monkeypatch):
    """The daemon's end is a bare socket here: the real daemon never writes past its reply."""
    path = short_folder / "daemon.sock"
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(path))
    listening.listen(2)
    listening.settimeout(10)
    logs = []
    link = phone_gateway.DaemonLink(short_folder, logs.append)
    presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
    try:
        held, _ = await asyncio.to_thread(listening.accept)
        with held:
            held.settimeout(10)
            await asyncio.to_thread(read_presence_head_and_message, held)
            async with phone_asking(tmp_path, monkeypatch) as (phones, asker):
                async with link.lease(asker) as lease:
                    sending = asyncio.ensure_future(lease.send("POST", "/action", JSON, FOCUS))
                    daemon_end, _ = await asyncio.to_thread(listening.accept)
                    with daemon_end:
                        daemon_end.settimeout(10)
                        await asyncio.to_thread(read_request_head, daemon_end)
                        daemon_end.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                                           b"Content-Length: 2\r\n\r\n{}extra")
                        assert await sending == phone_gateway.Reply(200, JSON, b"{}")
                        done = asyncio.ensure_future(lease.done())
                        await asyncio.sleep(0.1)
                        assert not done.done()
                    await asyncio.wait_for(done, 10)
        assert logs == ["link: lease protocol error, 5 bytes after the reply"]
    finally:
        listening.close()
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)


def end_each_presence_until(listening, seconds):
    """Accepts each presence connection, reads its first message and ends it, until `seconds` have passed. -> how
    many it accepted."""
    accepted = 0
    deadline = time.monotonic() + seconds
    listening.settimeout(0.05)
    while time.monotonic() < deadline:
        try:
            held, _ = listening.accept()
        except socket.timeout:
            continue
        with held:
            held.settimeout(10)
            read_presence_head_and_message(held)
            accepted += 1
    return accepted


@pytest.mark.asyncio
async def test_presence_backs_off_from_a_daemon_that_ends_each_connection_at_once(short_folder):
    """Waits of 0.1, 0.2, 0.4 and 0.8 s fill 1.5 s; with no wait after an end it would reconnect a dozen times."""
    listening = socket.socket(socket.AF_UNIX)
    listening.bind(str(short_folder / "daemon.sock"))
    listening.listen(1)
    logs = []
    link = phone_gateway.DaemonLink(short_folder, logs.append)
    presence = asyncio.ensure_future(link.presence(lambda: GATEWAY_STATE))
    try:
        accepted = await asyncio.to_thread(end_each_presence_until, listening, 1.5)
    finally:
        listening.close()
        presence.cancel()
        await asyncio.gather(presence, return_exceptions=True)
    assert 3 <= accepted <= 5
    assert logs == ["link: the daemon ended the presence connection"]


@pytest.mark.asyncio
async def test_a_revocation_after_the_hold_and_before_the_request_sends_nothing_and_done_returns(
        short_folder, tmp_path, monkeypatch):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            phones.access.suspend(pairing.SuspendCause.RESETTING)
            assert await lease.send("POST", "/action", JSON, FOCUS) \
                == phone_gateway.LeaseEnded("the lease ended before its request was sent")
            await asyncio.wait_for(lease.done(), 10)
        await asyncio.sleep(0.1)
    assert routed == []


REFUSED_OFF = phone_gateway.Reply(503, JSON, b'{"error": "phone access changed"}')


@pytest.mark.asyncio
async def test_the_daemons_refusal_of_a_lease_is_the_reply_unchanged(short_folder, tmp_path, monkeypatch):
    async with daemon_at(short_folder, phone_on=False) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.lease(asker) as lease:
            assert await lease.send("POST", "/action", JSON, FOCUS) == REFUSED_OFF
            await asyncio.wait_for(lease.done(), 10)


@pytest.mark.asyncio
async def test_the_daemons_refusal_of_a_live_lease_is_the_reply_unchanged(short_folder, tmp_path, monkeypatch):
    async with daemon_at(short_folder, phone_on=False) as env, \
            phone_asking(tmp_path, monkeypatch) as (phones, asker), gateway_at(env) as link:
        async with link.live(asker) as live:
            assert await live.open() == REFUSED_OFF
        assert env.server.subscribers == set()
