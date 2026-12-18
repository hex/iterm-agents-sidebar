# ABOUTME: Drives the gateway's presence connection to daemon.sock: what each message, its connect and its end
# ABOUTME: tell the daemon, protocol skew, and the messages that end it, over a real Unix socket.
import asyncio
import json

import pytest

import phone_link
import sidebar
from gateway_peer import VERSION, connected, daemon_at, message, read_to_end, refusal_of, until


async def presence_of(env):
    """The gateway's presence connection, once the daemon has counted its connect."""
    client = connected(env.path)
    client.sendall(b"GET /presence HTTP/1.1\r\n\r\n")
    await until(lambda: len(env.changes) == 1)
    return client


@pytest.mark.asyncio
async def test_the_connect_each_message_and_the_end_each_say_so_once(short_folder):
    async with daemon_at(short_folder) as env:
        assert env.presence.current() is None
        client = await presence_of(env)
        assert env.changes == [None]
        client.sendall(message(rev=4))
        await until(lambda: len(env.changes) == 2)
        first = sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 4, None)
        assert env.presence.current() == first
        client.sendall(message(rev=5, pending={"label": "Work iPhone", "number": "482913"}))
        await until(lambda: len(env.changes) == 3)
        second = sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 5, {"label": "Work iPhone", "number": "482913"})
        assert env.presence.current() == second
        client.close()
        await until(lambda: len(env.changes) == 4)
        await asyncio.sleep(0.1)
        assert env.changes == [None, first, second, None]
        assert env.presence.current() is None
        assert env.logs == []


@pytest.mark.asyncio
async def test_a_gateway_of_another_protocol_is_skew_until_it_speaks_this_one(short_folder):
    async with daemon_at(short_folder) as env:
        client = await presence_of(env)
        # Another protocol's message is read for its version and protocol alone: its other keys are its own.
        client.sendall(json.dumps({"version": "2027.1.2", "protocol": phone_link.PROTOCOL + 1,
                                   "rows": [], "window_code": "never read"}).encode() + b"\n")
        await until(lambda: len(env.changes) == 2)
        skew = sidebar.PresenceSkew("2027.1.2", phone_link.PROTOCOL + 1)
        assert env.presence.current() == skew
        client.sendall(message(rev=7))
        await until(lambda: len(env.changes) == 3)
        assert env.presence.current() == sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 7, None)
        client.close()
        await until(lambda: len(env.changes) == 4)
        assert env.changes[1] == skew
        assert env.logs == [f"link: the gateway {'2027.1.2'} speaks protocol {phone_link.PROTOCOL + 1}, "
                            f"this daemon {phone_link.PROTOCOL}"]


BROKEN = {
    "a pending request's code": (message(pending={"label": "Work iPhone", "number": "482913", "code": "K7Q2"}),
                                 "pending is not exactly a label and a number"),
    "a pending request with only its label": (message(pending={"label": "Work iPhone"}),
                                              "pending is not exactly a label and a number"),
    "a pending number that is not text": (message(pending={"label": "Work iPhone", "number": 482913}),
                                          "pending is not exactly a label and a number"),
    "pending that is a list": (message(pending=["Work iPhone", "482913"]),
                               "pending is not exactly a label and a number"),
    "a key no message has": (message(window={"code": "K7Q2"}),
                             "keys are ['pending', 'protocol', 'rev', 'version', 'window']"),
    "a key missing": (json.dumps({"version": VERSION, "protocol": phone_link.PROTOCOL, "rev": 1}).encode() + b"\n",
                      "keys are ['protocol', 'rev', 'version']"),
    "a rev that is not a count": (message(rev=-1), "rev is -1"),
    "a rev that is a bool": (message(rev=True), "rev is True"),
    "a version that is not text": (message(version=3), "version is 3"),
    "no protocol": (json.dumps({"version": VERSION}).encode() + b"\n", "protocol is None"),
    "a protocol that is a bool": (message(protocol=True), "protocol is True"),
    "not an object": (b"[1, 2]\n", "not an object: [1, 2]"),
    "malformed JSON": (b'{"version": \n', "not JSON: Expecting value: line 2 column 1 (char 13)"),
    "a line too long": (message(version="v" * sidebar.PRESENCE_LINE_LIMIT),
                        f"a message longer than {sidebar.PRESENCE_LINE_LIMIT} bytes"),
    "a line past what the stream buffers": (b"v" * (sidebar.REQUEST_HEAD_LIMIT + 1),
                                            f"a message longer than {sidebar.PRESENCE_LINE_LIMIT} bytes"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", sorted(BROKEN))
async def test_a_message_that_breaks_the_protocol_ends_the_connection(short_folder, case):
    line, reason = BROKEN[case]
    async with daemon_at(short_folder) as env:
        client = await presence_of(env)
        client.sendall(message(rev=2))
        await until(lambda: len(env.changes) == 2)
        # Off the loop: a line past the socket's buffer waits for the daemon to read it.
        await asyncio.to_thread(client.sendall, line)
        assert await read_to_end(client) == b""
        await until(lambda: len(env.changes) == 3)
        assert env.changes[2] is None and env.presence.current() is None
        assert env.logs == [f"link: presence protocol error, {reason}; the connection ends"]
        client.close()


@pytest.mark.asyncio
async def test_a_connection_that_ends_inside_a_message_says_so(short_folder):
    async with daemon_at(short_folder) as env:
        client = await presence_of(env)
        client.sendall(message(rev=2)[:20])
        client.close()
        await until(lambda: len(env.changes) == 2)
        assert env.changes == [None, None]
        assert env.logs == [f"link: presence protocol error, it ended inside a message: {message(rev=2)[:20]!r}"]


@pytest.mark.asyncio
async def test_a_second_presence_connection_replaces_the_first(short_folder):
    """A restarted gateway can connect before the daemon has read the old one's end."""
    async with daemon_at(short_folder) as env:
        first = await presence_of(env)
        first.sendall(message(rev=1))
        await until(lambda: len(env.changes) == 2)
        second = connected(env.path)
        second.sendall(b"GET /presence HTTP/1.1\r\n\r\n")
        assert await read_to_end(first) == b""
        second.sendall(message(rev=2))
        await until(lambda: len(env.changes) == 4)
        await asyncio.sleep(0.1)
        newest = sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 2, None)
        assert env.changes == [None, sidebar.PresenceState(VERSION, phone_link.PROTOCOL, 1, None), None, newest]
        assert env.presence.current() == newest
        assert env.logs == ["link: a second presence connection replaces the first"]
        first.close()
        second.close()
        await until(lambda: len(env.changes) == 5)
        assert env.presence.current() is None


LEASE_ACTION = b'{"verb":"focus","session_id":"abc"}'
NO_PRESENCE = "no gateway presence has said its protocol"


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["/action", "/live"])
async def test_a_lease_is_refused_while_no_gateway_presence_is_up(short_folder, target):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env:
        assert env.presence.current() is None
        with connected(env.path) as client:
            client.sendall(f"POST {target} HTTP/1.1\r\nSec-WebSocket-Key: x\r\nContent-Length: {len(LEASE_ACTION)}\r\n\r\n"
                           .encode() + LEASE_ACTION)
            assert await read_to_end(client) == refusal_of(NO_PRESENCE)
        assert routed == [] and env.server.subscribers == set()


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["/action", "/live"])
async def test_a_lease_is_refused_between_a_presence_connect_and_its_first_message(short_folder, target):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env:
        presence = await presence_of(env)
        with connected(env.path) as client:
            client.sendall(f"POST {target} HTTP/1.1\r\nSec-WebSocket-Key: x\r\nContent-Length: {len(LEASE_ACTION)}\r\n\r\n"
                           .encode() + LEASE_ACTION)
            assert await read_to_end(client) == refusal_of(NO_PRESENCE)
        assert routed == [] and env.server.subscribers == set()
        presence.sendall(message())
        await until(lambda: len(env.changes) == 2)
        with connected(env.path) as client:
            client.sendall(f"POST /action HTTP/1.1\r\nContent-Length: {len(LEASE_ACTION)}\r\n\r\n".encode() + LEASE_ACTION)
            assert (await read_to_end(client)).startswith(b"HTTP/1.1 200 OK\r\n")
        assert len(routed) == 1
        presence.close()
        await until(lambda: env.presence.current() is None)


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["/action", "/live"])
async def test_leases_are_refused_while_the_gateway_speaks_another_protocol(short_folder, target):
    routed = []
    async with daemon_at(short_folder, action_fn=lambda *args: routed.append(args)) as env:
        presence = await presence_of(env)
        presence.sendall(message(protocol=phone_link.PROTOCOL + 1))
        await until(lambda: len(env.changes) == 2)
        body = b'{"verb":"focus","session_id":"abc"}'
        with connected(env.path) as client:
            client.sendall(f"POST {target} HTTP/1.1\r\nSec-WebSocket-Key: x\r\nContent-Length: {len(body)}\r\n\r\n"
                           .encode() + body)
            refusal = json.dumps({"error": "the phone gateway speaks another protocol"}).encode()
            assert await read_to_end(client) == (
                f"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
                f"Content-Length: {len(refusal)}\r\nConnection: close\r\n\r\n").encode() + refusal
        assert routed == [] and env.server.subscribers == set()
        presence.sendall(message(rev=3))
        await until(lambda: len(env.changes) == 3)
        if target == "/action":
            with connected(env.path) as client:
                client.sendall(f"POST /action HTTP/1.1\r\nContent-Length: {len(body)}\r\n\r\n".encode() + body)
                assert (await read_to_end(client)).startswith(b"HTTP/1.1 200 OK\r\n")
            assert len(routed) == 1
        presence.close()
