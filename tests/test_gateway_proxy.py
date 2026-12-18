# ABOUTME: Drives the daemon's forwarding of the page's /phone routes to gateway.sock: the reply relayed as it came,
# ABOUTME: and the row or 503 the daemon makes itself when no gateway answers, over real Unix sockets.
import asyncio
import json
import os
import socket
import time
from contextlib import asynccontextmanager

import pytest

import phone_link
import sidebar
from gateway_peer import daemon_at, presence_up

JSON = "application/json"


def row(status):
    """The Settings row's phone access object, as the daemon makes it with no gateway behind it."""
    body = json.dumps({"status": status, "detail": None, "window": None, "ended": None, "phones": [],
                       "network": None}).encode()
    return sidebar.Reply(200, JSON, body)


def refused(error):
    return sidebar.Reply(503, JSON, json.dumps({"error": error}).encode())


UNREACHABLE = "the phone gateway is unreachable"


@asynccontextmanager
async def proxied(folder, seconds=2):
    async with daemon_at(folder) as env:
        env.proxy = sidebar.GatewayProxy(env.presence, env.listener, env.logs.append, folder=folder, seconds=seconds)
        env.gateway_path = str(folder / "gateway.sock")
        yield env


async def forward(env, method, path, body=b""):
    """From a worker thread, as the daemon calls it."""
    return await asyncio.to_thread(env.proxy.forward, method, path, body)


@pytest.mark.asyncio
async def test_with_no_gateway_present_the_row_says_unreachable_and_a_post_is_refused(short_folder):
    async with proxied(short_folder) as env:
        assert await forward(env, "GET", "/phone") == row("gateway_unreachable")
        assert await forward(env, "POST", "/phone/pair", b"{}") == refused(UNREACHABLE)


@asynccontextmanager
async def gateway_answering(env, answer):
    """gateway.sock, answering each connection with `answer`'s bytes and recording what it was sent."""
    env.received = []

    async def serve(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        length = next((int(line.split(b":")[1]) for line in head.split(b"\r\n")
                       if line.lower().startswith(b"content-length:")), 0)
        env.received.append(head + await reader.readexactly(length))
        writer.write(answer)
        await writer.drain()
        writer.close()

    server = await asyncio.start_unix_server(serve, path=env.gateway_path)
    try:
        yield server
    finally:
        server.close()
        await server.wait_closed()


@pytest.mark.asyncio
async def test_a_good_reply_is_relayed_byte_for_byte_with_its_status_and_type(short_folder):
    payload = '{"status":"ready","note":"café"}'.encode()
    answer = (f"HTTP/1.1 409 Conflict\r\nContent-Type: application/json; charset=utf-8\r\n"
              f"Content-Length: {len(payload)}\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n").encode() + payload
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        async with gateway_answering(env, answer):
            assert await forward(env, "POST", "/phone/forget", b'{"pairing":"p-1"}') == sidebar.Reply(
                409, "application/json; charset=utf-8", payload)
        assert env.received == [b'POST /phone/forget HTTP/1.1\r\nContent-Length: 17\r\nConnection: close\r\n\r\n'
                                b'{"pairing":"p-1"}']
        assert env.logs == []
        presence.close()


def assert_unreachable_logged(env, method, path, reason):
    assert env.logs == [f"link: no answer from the gateway to {method} {path}: {reason}"]


@pytest.mark.asyncio
async def test_a_missing_gateway_socket_gives_the_row_and_a_503(short_folder):
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        assert await forward(env, "GET", "/phone") == row("gateway_unreachable")
        assert_unreachable_logged(env, "GET", "/phone", "[Errno 2] No such file or directory")
        assert await forward(env, "POST", "/phone/allow", b"{}") == refused(UNREACHABLE)
        presence.close()


@pytest.mark.asyncio
async def test_a_socket_nobody_listens_on_gives_the_row(short_folder):
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        dead = socket.socket(socket.AF_UNIX)
        dead.bind(env.gateway_path)
        dead.close()
        assert await forward(env, "GET", "/phone") == row("gateway_unreachable")
        assert_unreachable_logged(env, "GET", "/phone", "[Errno 61] Connection refused")
        presence.close()


@pytest.mark.asyncio
async def test_a_gateway_that_never_answers_gives_the_row_at_the_deadline(short_folder):
    async with proxied(short_folder, seconds=0.3) as env:
        presence = await presence_up(env)
        async def silent(reader, writer):
            await reader.read()
            writer.close()
        server = await asyncio.start_unix_server(silent, path=env.gateway_path)
        began = time.monotonic()
        assert await forward(env, "POST", "/phone/pair", b"{}") == refused(UNREACHABLE)
        assert 0.25 <= time.monotonic() - began < 2
        assert_unreachable_logged(env, "POST", "/phone/pair", "no answer within 0.3 s")
        server.close()
        presence.close()


@pytest.mark.asyncio
async def test_a_gateway_that_trickles_its_reply_is_cut_at_the_deadline(short_folder):
    """The deadline covers the whole exchange: 57 bytes 50 ms apart would take 2.8 s against a deadline of 0.3 s."""
    async with proxied(short_folder, seconds=0.3) as env:
        presence = await presence_up(env)

        async def trickle(reader, writer):
            await reader.readuntil(b"\r\n\r\n")
            for byte in b"HTTP/1.1 200 OK\r\nContent-Type: a/b\r\nContent-Length: 0\r\n\r\n":
                writer.write(bytes([byte]))
                await writer.drain()
                await asyncio.sleep(0.05)
            writer.close()
        server = await asyncio.start_unix_server(trickle, path=env.gateway_path)
        began = time.monotonic()
        assert await forward(env, "POST", "/phone/pair", b"{}") == refused(UNREACHABLE)
        assert time.monotonic() - began < 2
        assert_unreachable_logged(env, "POST", "/phone/pair", "no answer within 0.3 s")
        server.close()
        presence.close()


def reply_of(length, body=b"", content_type="application/json"):
    return (f"HTTP/1.1 200 OK\r\nContent-Type: {content_type}\r\nContent-Length: {length}\r\n\r\n").encode() + body


UNUSABLE = {
    "a body over the limit": (reply_of(sidebar.PROXY_REPLY_LIMIT + 1),
                              f"a reply of {sidebar.PROXY_REPLY_LIMIT + 1} bytes, over the limit of {sidebar.PROXY_REPLY_LIMIT}"),
    "a length too long to be a number": (reply_of("9" * 5000),
                                         "a Content-Length of " + repr("9" * 80)),
    "a head over the limit": (b"HTTP/1.1 200 OK\r\nX: " + b"y" * sidebar.REQUEST_HEAD_LIMIT + b"\r\n\r\n",
                              f"a reply head over {sidebar.REQUEST_HEAD_LIMIT} bytes"),
    "not HTTP": (b"hello\r\n\r\n", "not an HTTP reply: 'hello'"),
    "no length": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b\r\n\r\n", "0 content-length headers in the reply"),
    "two lengths": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b\r\nContent-Length: 1\r\nContent-Length: 1\r\n\r\nx",
                    "2 content-length headers in the reply"),
    "no type": (b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n", "0 content-type headers in the reply"),
    "a length that is not a number": (reply_of("-1"), "a Content-Length of '-1'"),
    "a body cut short": (reply_of(10, b"short"), "the connection ended 5 bytes short of the reply"),
    "a head cut short": (b"HTTP/1.1 200 OK\r\n", "the connection ended inside the reply's head"),
    "a status under 200": (b"HTTP/1.1 101 Switching Protocols\r\nContent-Type: a/b\r\nContent-Length: 0\r\n\r\n",
                           "a status of 101"),
    "a status over 599": (b"HTTP/1.1 600 Nonsense\r\nContent-Type: a/b\r\nContent-Length: 0\r\n\r\n",
                          "a status of 600"),
    "a bare line feed in a field": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b\nSet-Cookie: x=1\r\nContent-Length: 0\r\n\r\n",
                                    "a bare CR or LF in the reply's head"),
    "a bare carriage return in a field": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b\rSet-Cookie: x=1\r\nContent-Length: 0\r\n\r\n",
                                          "a bare CR or LF in the reply's head"),
    "a bare line feed in the status line": (b"HTTP/1.1 200 OK\nX: y\r\nContent-Type: a/b\r\nContent-Length: 0\r\n\r\n",
                                            "a bare CR or LF in the reply's head"),
    "a control byte in the type": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b\x07\r\nContent-Length: 0\r\n\r\n",
                                   "a Content-Type of 'a/b\\x07'"),
    "a tab in the type": (b"HTTP/1.1 200 OK\r\nContent-Type: a/b;\tq=1\r\nContent-Length: 0\r\n\r\n",
                          "a Content-Type of 'a/b;\\tq=1'"),
    "a byte past ASCII in the type": (b"HTTP/1.1 200 OK\r\nContent-Type: a/\xe9\r\nContent-Length: 0\r\n\r\n",
                                      "a Content-Type of 'a/\xe9'"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", sorted(UNUSABLE))
async def test_a_reply_that_cannot_be_relayed_gives_the_row_and_a_503(short_folder, case):
    answer, reason = UNUSABLE[case]
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        async with gateway_answering(env, answer):
            assert await forward(env, "GET", "/phone") == row("gateway_unreachable")
            assert_unreachable_logged(env, "GET", "/phone", reason)
            assert await forward(env, "POST", "/phone/deny", b"{}") == refused(UNREACHABLE)
        presence.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [200, 599])
async def test_a_status_at_either_end_of_what_is_relayed_is_relayed(short_folder, status):
    answer = f"HTTP/1.1 {status} Whatever\r\nContent-Type: a/b\r\nContent-Length: 2\r\n\r\nok".encode()
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        async with gateway_answering(env, answer):
            assert await forward(env, "GET", "/phone") == sidebar.Reply(status, "a/b", b"ok")
        presence.close()


@pytest.mark.asyncio
async def test_the_longest_reply_allowed_is_relayed(short_folder):
    body = b"x" * sidebar.PROXY_REPLY_LIMIT
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        async with gateway_answering(env, reply_of(len(body), body)):
            assert await forward(env, "GET", "/phone") == sidebar.Reply(200, JSON, body)
        presence.close()


@pytest.mark.asyncio
async def test_a_gateway_of_another_protocol_is_not_asked_and_the_row_says_mismatch(short_folder):
    async with proxied(short_folder) as env:
        presence = await presence_up(env, protocol=phone_link.PROTOCOL + 1)
        async with gateway_answering(env, reply_of(0)):
            assert await forward(env, "GET", "/phone") == row("gateway_mismatch")
            assert await forward(env, "POST", "/phone/pair", b"{}") == refused("the phone gateway speaks another protocol")
        assert env.received == []
        presence.close()


@pytest.mark.asyncio
async def test_a_daemon_that_could_not_take_the_link_says_link_held(short_folder):
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        env.listener.held = True
        async with gateway_answering(env, reply_of(0)):
            assert await forward(env, "GET", "/phone") == row("link_held")
            assert await forward(env, "POST", "/phone/reset", b"{}") == refused("another panel serves phones")
        assert env.received == []
        presence.close()


@pytest.mark.asyncio
async def test_a_folder_that_is_not_this_users_alone_is_not_connected_to(short_folder):
    async with proxied(short_folder) as env:
        presence = await presence_up(env)
        async with gateway_answering(env, reply_of(0)):
            os.chmod(short_folder, 0o755)
            try:
                assert await forward(env, "GET", "/phone") == row("gateway_unreachable")
            finally:
                os.chmod(short_folder, 0o700)
        assert env.received == []
        assert_unreachable_logged(env, "GET", "/phone", f"{short_folder} has mode 755, not 700")
        presence.close()


@pytest.mark.asyncio
async def test_a_target_with_its_token_never_reaches_the_gateway(short_folder):
    async with proxied(short_folder) as env:
        with pytest.raises(AssertionError) as wrong:
            env.proxy.forward("GET", "/phone?token=panel-token-placeholder", b"")
        assert str(wrong.value) == ("forward takes a path, never a target with its token: "
                                    "'/phone?token=panel-token-placeholder'")


@pytest.mark.asyncio
async def test_a_switch_reaches_the_gateway_and_its_answer_is_the_result(short_folder):
    async with proxied(short_folder) as env:
        async with gateway_answering(env, reply_of(2, b"{}")):
            assert await asyncio.to_thread(env.proxy.switch) == sidebar.Reply(200, JSON, b"{}")
        assert env.received == [b"POST /switch HTTP/1.1\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"]


@pytest.mark.asyncio
async def test_a_switch_that_fails_says_so_as_its_result(short_folder):
    async with proxied(short_folder) as env:
        assert await asyncio.to_thread(env.proxy.switch) == sidebar.GatewayUnanswered(
            "[Errno 2] No such file or directory")


@pytest.mark.asyncio
async def test_a_switch_the_gateway_refuses_says_so_as_its_result(short_folder):
    refusal = b"HTTP/1.1 500 Internal Server Error\r\nContent-Type: a/b\r\nContent-Length: 0\r\n\r\n"
    async with proxied(short_folder) as env:
        async with gateway_answering(env, refusal):
            assert await asyncio.to_thread(env.proxy.switch) == sidebar.GatewayUnanswered("/switch answered 500")
