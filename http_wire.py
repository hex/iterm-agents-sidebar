# ABOUTME: Reads one HTTP request off a stream within its size and time caps, and frames SSE and WebSocket messages.
# ABOUTME: Standard library only and imports nothing from this repo, so every process that speaks HTTP can share it.
import asyncio
import base64
import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from http import HTTPStatus


REQUEST_HEAD_LIMIT = 16384
REQUEST_BODY_LIMIT = 65536
REQUEST_SECONDS = 10


class DeclaredLengthRefusal(Enum):
    MALFORMED = "malformed"
    TOO_LARGE = "too large"


@dataclass(frozen=True)
class RequestHead:
    method: str
    target: str
    head: bytes
    length: int | DeclaredLengthRefusal


@dataclass(frozen=True)
class Request:
    method: str
    target: str
    head: bytes
    body: bytes


@dataclass(frozen=True)
class RequestClosed:
    """The connection ends without an HTTP answer."""


@dataclass(frozen=True)
class RequestRefused:
    response: bytes


def body_limit(method, target):
    """The most body bytes any request may declare, whatever its line says."""
    return REQUEST_BODY_LIMIT


def parse_request(raw, ceiling_of=body_limit):
    """Raw request head -> (method, target, length or DeclaredLengthRefusal).

    An absent Content-Length means 0. A single value must contain only ASCII
    digits after surrounding spaces are stripped; anything else, including
    duplicate headers, gives MALFORMED. A value over `ceiling_of(method,
    target)` (REQUEST_BODY_LIMIT, unless a listener names another ceiling for
    a route) gives TOO_LARGE, checked before integer conversion. Otherwise the
    length is an int from 0 through that ceiling.

    (None, None, 0) for anything that is not a request line. WebKit is not the
    only thing that can reach this port -- a stray TLS handshake or a port
    scanner must not take the daemon down.
    """
    try:
        request_line = raw.decode("latin-1").split("\r\n", 1)[0]
        method, target, version = request_line.split(" ")
        if not version.startswith("HTTP/"):
            return (None, None, 0)
    except ValueError:
        return (None, None, 0)

    lengths = []
    for line in raw.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"content-length":
            lengths.append(value.strip())
    if len(lengths) > 1 or (lengths and not lengths[0].isdigit()):
        return (method, target, DeclaredLengthRefusal.MALFORMED)
    digits = lengths[0].lstrip(b"0") if lengths else b""
    maximum = str(ceiling_of(method, target)).encode()
    # int() rejects more than 4300 digits on Python 3.10.7+, which a 16 KiB head can contain.
    if len(digits) > len(maximum) or (len(digits) == len(maximum) and digits > maximum):
        return (method, target, DeclaredLengthRefusal.TOO_LARGE)
    return (method, target, int(digits or b"0"))


async def read_head(reader: asyncio.StreamReader, ceiling_of=body_limit) -> RequestHead | RequestClosed:
    """Read a capped head within its deadline -> RequestHead, or a silent close. `ceiling_of` as parse_request's."""
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=REQUEST_SECONDS)
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError,
            asyncio.TimeoutError, ConnectionResetError):
        return RequestClosed()
    if len(head) > REQUEST_HEAD_LIMIT:
        return RequestClosed()
    method, target, length = parse_request(head, ceiling_of)
    if method is None:
        return RequestClosed()
    return RequestHead(method, target, head, length)


async def read_body(reader: asyncio.StreamReader, length: int, seconds=None) -> bytes | RequestClosed:
    """Read a validated, capped length within `seconds`, REQUEST_SECONDS unless a route names more -> body bytes,
    or a silent close."""
    seconds = REQUEST_SECONDS if seconds is None else seconds
    try:
        return await asyncio.wait_for(reader.readexactly(length), timeout=seconds) if length else b""
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionResetError):
        return RequestClosed()


async def read_request(reader: asyncio.StreamReader) -> Request | RequestClosed | RequestRefused:
    """Read a capped head and body -> Request, RequestClosed, or RequestRefused.

    Each read has its own deadline. RequestClosed sends no answer;
    RequestRefused carries the HTTP refusal. No route runs on either result.
    """
    head = await read_head(reader)
    if isinstance(head, RequestClosed):
        return head
    if head.length is DeclaredLengthRefusal.MALFORMED:
        return RequestRefused(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
    if head.length is DeclaredLengthRefusal.TOO_LARGE:
        return RequestRefused(b"HTTP/1.1 413 Content Too Large\r\nContent-Length: 0\r\n\r\n")
    body = await read_body(reader, head.length)
    if isinstance(body, RequestClosed):
        return body
    return Request(head.method, head.target, head.head, body)


def sse_frame(payload):
    """One Server-Sent Events message carrying a JSON snapshot.

    json.dumps escapes newlines by default, which matters here: a literal
    newline inside `data:` would split one frame into two and desynchronise the
    stream, and a session label is a directory name, which can contain one.
    """
    return b"data: " + json.dumps(payload).encode() + b"\n\n"


#: RFC 6455's opcodes, the ones the live socket and a phone's terminal send or answer.
LIVE_TEXT, LIVE_BINARY, LIVE_CLOSE, LIVE_PING, LIVE_PONG = 0x1, 0x2, 0x8, 0x9, 0xA
#: The page sends nothing the daemon acts on, so a frame this long ends the
#: connection rather than be buffered.
LIVE_FRAME_LIMIT = 65536


def live_accept(head):
    """Raw request head -> the Sec-WebSocket-Accept its key asks for, or None
    when it carries no key."""
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"sec-websocket-key":
            digest = hashlib.sha1(value.strip() + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
            return base64.b64encode(digest)
    return None


def live_message(payload, opcode=LIVE_TEXT):
    """One final WebSocket frame from the daemon. A server never masks; a
    frame is one bytes object so a pong cannot land inside a snapshot."""
    length = len(payload)
    if length < 126:
        head = bytes([0x80 | opcode, length])
    elif length < 65536:
        head = bytes([0x80 | opcode, 126]) + length.to_bytes(2, "big")
    else:
        head = bytes([0x80 | opcode, 127]) + length.to_bytes(8, "big")
    return head + payload


def live_close(code, reason=b""):
    """A close frame with its status code and reason, as RFC 6455 lays them out."""
    return live_message(code.to_bytes(2, "big") + reason, LIVE_CLOSE)


async def read_live_frame(reader, limit=LIVE_FRAME_LIMIT):
    """-> (opcode, payload) of the other end's next frame, unmasked.

    IncompleteReadError at the end of the connection, ValueError for a frame
    over `limit`: the page's and a phone's unless the caller reads an end it trusts with more.
    ValueError too for a fragment, its FIN bit clear: nothing that speaks to
    these sockets splits a message, and its pieces would read as messages.
    """
    first, second = await reader.readexactly(2)
    if not first & 0x80:
        raise ValueError(f"a fragment of a message, opcode {first & 0x0F}")
    length = second & 0x7F
    if length == 126:
        length = int.from_bytes(await reader.readexactly(2), "big")
    elif length == 127:
        length = int.from_bytes(await reader.readexactly(8), "big")
    if length > limit:
        raise ValueError(f"a {length}-byte frame, over the limit of {limit}")
    if not second & 0x80:
        # The daemon's frames, each the whole panel: returned as read, where unmasking one byte at a time against
        # a mask of zeros held the event loop for the frame's length.
        return first & 0x0F, await reader.readexactly(length)
    mask = await reader.readexactly(4)
    payload = await reader.readexactly(length)
    return first & 0x0F, bytes(byte ^ mask[i % 4] for i, byte in enumerate(payload))


def status_line(status):
    """An HTTP status code -> its status line, with the standard reason phrase."""
    return f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n".encode()
