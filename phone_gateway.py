# ABOUTME: The phone gateway process and its end of the link to the panel daemon: leases and presence on daemon.sock,
# ABOUTME: and the control socket gateway.sock the daemon asks. Never imports sidebar; run as `python3.12 -E -s`.
import asyncio
import fcntl
import inspect
import json
import math
import os
import signal
import socket
import stat
import sys
from collections.abc import Awaitable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

import http_wire
import phone_link
import phone_pairing

#: The longest reply the gateway takes off a lease. /activity, the largest, measured 455,510 bytes on
#: 2026-11-10; this leaves room for a long window of a busy machine.
LEASE_REPLY_LIMIT = 8 * 1024 * 1024
#: The longest frame the gateway takes off a /live lease. A frame is the whole panel, 40,401 bytes when measured
#: on 2026-11-10 and growing with every session, so the page's 64 KiB cap would end a busy panel's stream; the
#: daemon is trusted, and this only bounds what one frame can hold in memory, at the reply's own bound.
LIVE_LEASE_FRAME_LIMIT = LEASE_REPLY_LIMIT
#: Presence's waits between attempts to reach a daemon that is not there: doubled from the first after each failed
#: attempt, up to the last, so a restarted daemon hears from the gateway within 2 s and a gone one costs a connect
#: every 2 s.
PRESENCE_RETRY_FIRST = 0.1
PRESENCE_RETRY_MOST = 2.0
#: The statuses of a daemon's reply the gateway gives a phone: those whose status line it can write, with the
#: standard phrase, and that answer a request.
REPLY_STATUSES = frozenset(status.value for status in HTTPStatus if 200 <= status.value <= 599)


@dataclass(frozen=True)
class Reply:
    """The daemon's reply to one forwarded request, as the phone gets it."""
    status: int
    content_type: str
    body: bytes


@dataclass(frozen=True)
class LeaseEnded:
    """The daemon ended the lease with no whole reply: a revocation cancelled the request, or the daemon went.
    `reason` is the log's line."""
    reason: str


@dataclass(frozen=True)
class NoDaemon:
    """No daemon took the lease, so nothing of the request ran; the phone hears 503. `reason` is the log's line."""
    reason: str


@dataclass(frozen=True)
class NotAdmitted:
    """The phone lost its admission before its lease was held, so nothing of the request ran."""


@dataclass(frozen=True)
class PendingPairing:
    """A pairing request waiting on Allow or Deny, as the daemon's notice shows it: never the window's code."""
    label: str
    number: str


@dataclass(frozen=True)
class GatewayState:
    """What presence tells the daemon of the gateway and its row."""
    version: str
    rev: int
    pending: PendingPairing | None


def presence_message(state: GatewayState) -> bytes:
    """One presence message, its newline included."""
    pending = None if state.pending is None else {"label": state.pending.label, "number": state.pending.number}
    return json.dumps({"version": state.version, "protocol": phone_link.PROTOCOL, "rev": state.rev,
                       "pending": pending}).encode() + b"\n"


def parse_reply_head(head: bytes) -> tuple[int, str, int] | LeaseEnded:
    """A reply's head, its blank line included -> (status, content type, length), or LeaseEnded naming what is
    wrong with it. The daemon's bytes are untrusted, and its status and type reach the phone's own reply head, so
    each is held to what that head can carry."""
    status_text, *field_lines = head[:-4].decode("latin-1").split("\r\n")
    if any("\r" in line or "\n" in line for line in (status_text, *field_lines)):
        return LeaseEnded("a bare CR or LF in the reply's head")
    parts = status_text.split(" ", 2)
    if len(parts) < 2 or parts[0] != "HTTP/1.1" or not (parts[1].isascii() and parts[1].isdigit()):
        return LeaseEnded(f"not an HTTP reply: {status_text[:80]!r}")
    if len(parts[1]) != 3 or int(parts[1]) not in REPLY_STATUSES:
        return LeaseEnded(f"a status of {parts[1][:80]}")
    fields = {}
    for line in field_lines:
        name, _, value = line.partition(":")
        fields.setdefault(name.strip().lower(), []).append(value.strip())
    for name in ("content-type", "content-length"):
        if len(fields.get(name, [])) != 1:
            return LeaseEnded(f"{len(fields.get(name, []))} {name} headers in the reply")
    length = fields["content-length"][0]
    # By its digits first: int() refuses more than 4300 of them on Python 3.10.7 and later.
    if not (length.isascii() and length.isdigit()) or len(length.lstrip("0")) > len(str(LEASE_REPLY_LIMIT)) \
            or int(length) > LEASE_REPLY_LIMIT:
        return LeaseEnded(f"a Content-Length of {length[:80]!r}")
    return int(parts[1]), fields["content-type"][0], int(length)


async def written(writer: asyncio.StreamWriter, data: bytes) -> LeaseEnded | None:
    """Writes `data` on a lease -> None, or LeaseEnded when the lease has already ended."""
    try:
        writer.write(data)
        await writer.drain()
    except (BrokenPipeError, ConnectionResetError):
        return LeaseEnded("the lease ended before its request was sent")
    return None


async def reply_head(reader: asyncio.StreamReader) -> bytes | LeaseEnded:
    """The head of the daemon's reply on a lease, its blank line included."""
    try:
        return await reader.readuntil(b"\r\n\r\n")
    except (asyncio.IncompleteReadError, ConnectionResetError):
        return LeaseEnded("the daemon ended the lease before its reply")
    except asyncio.LimitOverrunError:
        return LeaseEnded(f"a reply head over {http_wire.REQUEST_HEAD_LIMIT} bytes")


async def reply_body(reader: asyncio.StreamReader, head: bytes) -> Reply | LeaseEnded:
    """The reply `head` begins, its body read by its Content-Length."""
    parsed = parse_reply_head(head)
    if isinstance(parsed, LeaseEnded):
        return parsed
    status, content_type, length = parsed
    try:
        return Reply(status, content_type, await reader.readexactly(length))
    except (asyncio.IncompleteReadError, ConnectionResetError):
        return LeaseEnded("the daemon ended the lease inside its reply")


class LeaseClient:
    """One forwarded request on its lease."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, log_fn):
        self._reader = reader
        self._writer = writer
        self.log = log_fn

    async def send(self, method: str, target: str, content_type: str | None, body: bytes) -> Reply | LeaseEnded:
        """Writes the request and reads the daemon's reply by its Content-Length. The lease stays open after
        the reply: the daemon's effects may still be running. ValueError, with nothing sent, when the method,
        target or content type would not make one request head."""
        if not (method.isascii() and method.isalpha() and target.startswith("/")
                and all("!" <= character <= "~" for character in target)
                and (content_type is None or all(" " <= character <= "~" for character in content_type))):
            raise ValueError(f"not one request head: {method!r} {target!r} {content_type!r}")
        head = f"{method} {target} HTTP/1.1\r\nContent-Length: {len(body)}\r\n"
        if content_type is not None:
            head += f"Content-Type: {content_type}\r\n"
        ended = await written(self._writer, head.encode("latin-1") + b"\r\n" + body)
        if ended is not None:
            return ended
        head = await reply_head(self._reader)
        if isinstance(head, LeaseEnded):
            return head
        return await reply_body(self._reader, head)

    async def done(self) -> None:
        """Returns once the daemon closed the lease: every task it held under it has ended. The daemon writes
        nothing after its reply, so bytes there are logged as a protocol error. A lease whose connection broke has
        ended as well."""
        stray = 0
        try:
            while chunk := await self._reader.read(65536):
                stray += len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass
        if stray:
            self.log(f"link: lease protocol error, {stray} bytes after the reply")


#: The key the gateway's /live asks the daemon with. The phone's own handshake ends at the gateway, so any key
#: does; this is RFC 6455's sample.
LIVE_KEY = "dGhlIHNhbXBsZSBub25jZQ=="


class LiveFrames:
    """The daemon's frames on a /live lease, each whole, as (opcode, payload), until the lease ends. ValueError
    for a frame over LIVE_LEASE_FRAME_LIMIT, after which the stream cannot be read further."""

    def __init__(self, reader: asyncio.StreamReader):
        self._reader = reader

    def __aiter__(self):
        return self

    async def __anext__(self) -> tuple[int, bytes]:
        try:
            return await http_wire.read_live_frame(self._reader, LIVE_LEASE_FRAME_LIMIT)
        except (asyncio.IncompleteReadError, ConnectionResetError):
            raise StopAsyncIteration from None


class LiveClient:
    """One phone's /live on its lease."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        self._reader = reader
        self._writer = writer

    async def open(self) -> LiveFrames | Reply | LeaseEnded:
        """Sends the /live head and, as the daemon requires, nothing after it -> the stream's frames once the
        daemon switched protocols, or its refusal as a Reply, unchanged."""
        ended = await written(self._writer, f"GET /live HTTP/1.1\r\nSec-WebSocket-Key: {LIVE_KEY}\r\n\r\n".encode())
        if ended is not None:
            return ended
        head = await reply_head(self._reader)
        if isinstance(head, LeaseEnded):
            return head
        if head.startswith(b"HTTP/1.1 101 "):
            return LiveFrames(self._reader)
        return await reply_body(self._reader, head)


class DaemonLink:
    """The gateway's client of daemon.sock: a lease per forwarded request, and the one presence connection."""

    def __init__(self, folder=phone_link.LINK_DIR, log_fn=print):
        self.folder = folder
        self.log = log_fn
        #: Whether presence has written its first message on the connection it has now. Until it has, the daemon
        #: cannot know this gateway's protocol, and a lease is not forwarded.
        self._presence_said = False
        self._state_changed = asyncio.Event()

    def changed(self) -> None:
        """The gateway's state may have changed: presence says it, if it did, on its connection. On the loop."""
        self._state_changed.set()

    def _path(self) -> str:
        return str(phone_link.checked_link_dir(self.folder) / phone_link.DAEMON_SOCK.name)

    @asynccontextmanager
    async def lease(self, asker: phone_pairing.FromPhone):
        """A lease for one request of the phone `asker` names -> LeaseClient; NoDaemon with no connection made;
        or NotAdmitted, with no byte sent, when the phone lost its admission before the lease was held. Held under
        the phone's pairing from before its first byte until the block ends."""
        kind = phone_pairing.LeaseKind.ANSWER if asker.answer_sha256 is not None else phone_pairing.LeaseKind.REQUEST
        if asker.voice_sha256 is not None:
            kind = phone_pairing.LeaseKind.VOICE
        async with self._held(asker, kind) as held:
            yield LeaseClient(*held, self.log) if isinstance(held, tuple) else held

    @asynccontextmanager
    async def live(self, asker: phone_pairing.FromPhone):
        """A lease for the /live stream of the phone `asker` names -> LiveClient, NoDaemon or NotAdmitted, as
        lease() gives them."""
        async with self._held(asker, phone_pairing.LeaseKind.LIVE) as held:
            yield LiveClient(*held) if isinstance(held, tuple) else held

    @asynccontextmanager
    async def _held(self, asker: phone_pairing.FromPhone, kind: phone_pairing.LeaseKind):
        """A connection to daemon.sock held under the phone's pairing -> its (reader, writer), NoDaemon or
        NotAdmitted."""
        path = self._path()
        if not self._presence_said:
            yield NoDaemon("no presence has told the daemon this gateway's protocol yet")
            return
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.setblocking(False)
        with sock:
            try:
                await asyncio.get_running_loop().sock_connect(sock, path)
            except (FileNotFoundError, ConnectionRefusedError) as error:
                yield NoDaemon(f"the daemon is not listening: {error.strerror}")
                return
            with asker.access.hold_lease(sock, asker.pairing_id, kind):
                # With no await since the hold: a revocation from here on shuts this lease, and one before it is
                # seen now.
                if not asker.admits():
                    yield NotAdmitted()
                    return
                reader, writer = await asyncio.open_unix_connection(sock=sock, limit=http_wire.REQUEST_HEAD_LIMIT)
                try:
                    yield reader, writer
                finally:
                    writer.close()

    async def presence(self, state_fn, connecting_fn=lambda: None) -> None:
        """Keeps the presence connection for the gateway's life: its first message at once on each connection,
        and a new connection after each end. The wait before it doubles after each attempt that failed or ended
        sooner than the longest wait, and starts again from the first after one that lasted; each kind of end is
        logged once until then. `connecting_fn` is called before each attempt."""
        loop = asyncio.get_running_loop()
        wait = PRESENCE_RETRY_FIRST
        reported = None
        while True:
            connecting_fn()
            began = loop.time()
            try:
                await self._present(state_fn)
                ended = "the daemon ended the presence connection"
            except (OSError, phone_link.LinkRefused) as error:
                ended = f"no presence connection to the daemon: {error}"
            if loop.time() - began >= PRESENCE_RETRY_MOST:
                wait, reported = PRESENCE_RETRY_FIRST, None
            if ended != reported:
                self.log(f"link: {ended}")
                reported = ended
            await asyncio.sleep(wait)
            wait = min(wait * 2, PRESENCE_RETRY_MOST)

    async def _present(self, state_fn) -> None:
        """One presence connection, from its first message to its end. The daemon writes nothing on it, so a
        byte is a protocol error that ends it too."""
        reader, writer = await asyncio.open_unix_connection(self._path())
        ending = asyncio.ensure_future(reader.read(1))
        changing = None
        try:
            self._state_changed.clear()
            said = state_fn()
            writer.write(b"GET /presence HTTP/1.1\r\n\r\n" + presence_message(said))
            await writer.drain()
            self._presence_said = True
            while True:
                changing = asyncio.ensure_future(self._state_changed.wait())
                await asyncio.wait({ending, changing}, return_when=asyncio.FIRST_COMPLETED)
                if ending.done():
                    if ending.result():
                        self.log("link: presence protocol error, the daemon wrote on it; the connection ends")
                    return
                self._state_changed.clear()
                state = state_fn()
                if state != said:
                    writer.write(presence_message(state))
                    await writer.drain()
                    said = state
        finally:
            self._presence_said = False
            ending.cancel()
            if changing is not None:
                changing.cancel()
            writer.close()


def json_reply(status: int, payload) -> Reply:
    return Reply(status, "application/json", json.dumps(payload).encode())


@dataclass(frozen=True)
class ControlListening:
    pass


@dataclass(frozen=True)
class ControlHeld:
    """Another gateway holds gateway.lock, and serves gateway.sock."""


@dataclass(frozen=True)
class ControlRefused:
    """gateway.sock cannot be served here while nothing changes: the folder cannot be made or read, or is not this
    user's alone, gateway.lock cannot be opened, or the socket cannot be bound. `reason` is the log's line."""
    reason: str


#: The daemon's notice and the page's phone routes on gateway.sock. The runtime answers each.
PHONE_ROUTES = frozenset({("GET", "/phone"), ("POST", "/phone/pair"), ("POST", "/phone/allow"),
                          ("POST", "/phone/deny"), ("POST", "/phone/forget"), ("POST", "/phone/reset"),
                          ("POST", "/phone/networks/on"), ("POST", "/notice")})


class ControlListener:
    """gateway.sock: what the daemon asks the gateway. One request per connection, answered and closed: GET /hello
    re-reads the setting, POST /switch reads it as the owner's change, the page's phone routes go to the runtime's
    table, anything else is 404.
    The folder's mode and the peer's user id stand in for a token, as on daemon.sock. The daemon keeps its end
    open until it has its answer or gives up on it, and a phone route it gave up on is not carried out: the page
    was told that the gateway was unreachable."""

    def __init__(self, version: str, reread_fn, switch_fn, phone_routes: dict, log_fn, folder=phone_link.LINK_DIR,
                 uid=os.getuid(), hello_answered_fn=lambda: None):
        assert set(phone_routes) == PHONE_ROUTES, f"the phone routes are {sorted(phone_routes)}"
        self.version = version
        #: () -> None: re-read the setting from the settings file, on the loop, at a /hello.
        self.reread = reread_fn
        #: () -> None: read the setting as the owner changed it, on the loop, at a /switch.
        self.switch = switch_fn
        #: () -> None: called on the loop once a /hello's answer is written and its connection closed.
        self.hello_answered = hello_answered_fn
        #: (method, path) -> (body bytes) -> Reply, or an awaitable giving one, awaited on the loop.
        self.phone_routes = phone_routes
        self.log = log_fn
        self.folder = folder
        #: The user id every peer must have: this process's own.
        self.uid = uid
        self.listener = None
        self.lock = None
        #: The connections being answered, which stop() aborts.
        self.connections = set()

    async def start(self) -> ControlListening | ControlHeld | ControlRefused:
        """-> ControlListening; ControlHeld while another gateway holds gateway.lock; or ControlRefused. With either
        of the last two nothing is bound, nothing logged, and gateway.lock is not held."""
        try:
            folder = phone_link.checked_link_dir(self.folder)
        except phone_link.LinkRefused as refusal:
            return ControlRefused(str(refusal))
        except OSError as error:
            return ControlRefused(f"could not check {self.folder}: {error}")
        try:
            lock = phone_link.take_binder_lock(folder / phone_link.GATEWAY_LOCK.name)
        except OSError as error:
            return ControlRefused(f"could not take {phone_link.GATEWAY_LOCK.name}: {error}")
        if isinstance(lock, phone_link.BinderLockHeld):
            return ControlHeld()
        path = folder / phone_link.GATEWAY_SOCK.name
        try:
            path.unlink(missing_ok=True)
            self.listener = await asyncio.start_unix_server(self._client, str(path),
                                                            limit=http_wire.REQUEST_HEAD_LIMIT)
        except OSError as error:
            lock.release()
            return ControlRefused(f"could not serve {path}: {error}")
        except BaseException:
            lock.release()
            raise
        self.lock = lock
        return ControlListening()

    async def stop(self) -> None:
        """Stops accepting, aborts the connections still open, since on 3.12 the server's close waits for them,
        removes gateway.sock while the lock still says it is this gateway's, then lets the lock go."""
        if self.listener is not None:
            self.listener.close()
            for writer in list(self.connections):
                writer.transport.abort()
            await self.listener.wait_closed()
            (self.folder / phone_link.GATEWAY_SOCK.name).unlink(missing_ok=True)
            self.listener = None
        if self.lock is not None:
            self.lock.release()
            self.lock = None

    async def _client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        uid = phone_link.peer_uid(writer.get_extra_info("socket"))
        if uid != self.uid:
            self.log(f"link: refused a peer of uid {uid}")
            writer.close()
            return
        self.connections.add(writer)
        hello = False
        try:
            request = await http_wire.read_request(reader)
            if isinstance(request, http_wire.RequestClosed):
                return
            if isinstance(request, http_wire.RequestRefused):
                writer.write(request.response)
            else:
                method, path = request.method, urlsplit(request.target).path
                # /hello and /switch only re-read the setting, and run however late they are read.
                if (method, path) in self.phone_routes and self._asker_gone(writer):
                    self.log(f"link: {method} {path} not carried out: the daemon had stopped waiting for its answer")
                    return
                reply = self._answer(method, path, request.body)
                # Turn on reads the local network before it answers.
                if inspect.isawaitable(reply):
                    reply = await reply
                hello = (method, path) == ("GET", "/hello")
                writer.write(http_wire.status_line(reply.status)
                             + f"Content-Type: {reply.content_type}\r\nContent-Length: {len(reply.body)}\r\n"
                               f"Connection: close\r\n\r\n".encode() + reply.body)
            try:
                await writer.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass
        finally:
            self.connections.discard(writer)
            writer.close()
        if hello:
            self.hello_answered()

    @staticmethod
    def _asker_gone(writer: asyncio.StreamWriter) -> bool:
        """Whether the daemon has closed its end of the connection, read from the kernel without blocking: the
        end of a request that waited in the socket's queue may not have reached the loop yet."""
        with socket.socket(fileno=os.dup(writer.get_extra_info("socket").fileno())) as end:
            try:
                return end.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT) == b""
            except BlockingIOError:
                return False
            except ConnectionResetError:
                return True

    def _answer(self, method: str, path: str, body: bytes) -> Reply | Awaitable[Reply]:
        if (method, path) == ("GET", "/hello"):
            self.reread()
            return json_reply(200, {"version": self.version})
        if (method, path) == ("POST", "/switch"):
            self.switch()
            return json_reply(200, {"ok": True})
        if (method, path) in self.phone_routes:
            return self.phone_routes[method, path](body)
        return json_reply(404, {"error": "not found"})


#: The settings file, which the daemon alone writes; the gateway reads phone_access and phone_networks from it.
SETTINGS_FILE = Path.home() / ".claude" / "agents-sidebar-settings.json"
VERSION_FILE = Path(__file__).resolve().with_name("VERSION")
#: Where install.sh puts each copy of the gateway, and `current`, the link launchd starts the gateway through.
INSTALLED_COPIES = Path.home() / ".local" / "share" / "agents-sidebar" / "gateway"
#: The folder this gateway's code came from, resolved once at start: install.sh may move `current` under it.
STARTED_FROM = Path(__file__).resolve().parent
#: How long the stop at SIGTERM may take in all, under launchd's own 5 s before it kills.
STOP_SECONDS = 2


def retry_seconds(text: str) -> float:
    """-> `text` as a finite, positive number of seconds; ValueError, naming the variable, for anything else: a wait
    of 0 or less would never let SIGTERM's wait run."""
    try:
        seconds = float(text)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        raise ValueError(f"AGENTS_SIDEBAR_GATEWAY_LOCK_RETRY_SECONDS is {text!r}, not a positive number of seconds")
    return seconds


#: How long a waiting gateway waits between its tries of a held gateway.lock, and between its reads of `current`
#: after a start it could not make. A test shortens it.
LOCK_RETRY_SECONDS = retry_seconds(os.environ.get("AGENTS_SIDEBAR_GATEWAY_LOCK_RETRY_SECONDS", "30"))
#: The size over which the log the gateway starts with is cut, and how much of its end the cut keeps: launchd
#: appends to gateway.log for as long as the job is loaded, and nothing else bounds it.
LOG_TRIM_ABOVE_BYTES = 1_048_576
LOG_KEPT_BYTES = 262_144


def log(line: str) -> None:
    print(f"gateway: {line}", flush=True)


def trim_log(fd: int = 1) -> None:
    """Cuts the log on `fd` to its last LOG_KEPT_BYTES when it is over LOG_TRIM_ABOVE_BYTES; run before the first
    line is logged. Only a regular file opened with O_APPEND is cut: under any other fd the next line would land at
    the fd's old offset, past the cut, and leave a hole. The tail is read from the fd itself, which launchd opens
    read-write for a job's StandardOutPath. A failure, as on a write-only fd, is logged and the gateway runs all the
    same."""
    try:
        logged_to = os.fstat(fd)
        if (not stat.S_ISREG(logged_to.st_mode) or not fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_APPEND
                or logged_to.st_size <= LOG_TRIM_ABOVE_BYTES):
            return
        tail = os.pread(fd, LOG_KEPT_BYTES, logged_to.st_size - LOG_KEPT_BYTES)
        os.ftruncate(fd, 0)
        while tail:
            tail = tail[os.write(fd, tail):]
    except OSError as error:
        log(f"could not trim the log: {error}")


def replacing_copy(copies: Path = INSTALLED_COPIES, started_from: Path = STARTED_FROM) -> Path | None:
    """-> the copy `current` leads to when it is no longer the installed copy this gateway started from, else None.
    A gateway that did not start from one of the installed copies, as from a checkout, is never replaced; nor is
    one whose `current` is missing, which no copy could replace it with."""
    if started_from.parent != copies.resolve():
        return None
    current = copies / "current"
    if not current.exists():
        return None
    led_to = current.resolve()
    return None if led_to == started_from else led_to


def name_running_copy() -> None:
    """Writes the name of the installed copy this gateway started from to `.running` beside it, in one rename:
    install.sh keeps that copy, and the Python it links to, while this gateway runs on them. A gateway that did not
    start from an installed copy names none. A failed write is logged, and the gateway runs all the same."""
    if STARTED_FROM.parent != INSTALLED_COPIES.resolve():
        return
    running = INSTALLED_COPIES / ".running"
    staged = INSTALLED_COPIES / f".running.{os.getpid()}"
    try:
        staged.write_text(f"{STARTED_FROM.name}\n", encoding="utf-8")
        os.replace(staged, running)
    except OSError as error:
        log(f"could not write {running}: {error}; install.sh may remove the copy this gateway runs from")


def says_replaced() -> bool:
    """Whether `current` leads to another copy than the one this gateway started from; when it does, the log says
    so. The gateway then exits 0 all the same: launchd's KeepAlive starts it again, through `current`, on that
    copy."""
    replacing = replacing_copy()
    if replacing is None:
        return False
    log(f"{INSTALLED_COPIES / 'current'} now leads to {replacing}, not {STARTED_FROM}; "
        f"stopping for launchd to start that copy")
    return True


async def stopped_within(stop: asyncio.Event, seconds: float) -> bool:
    """Waits up to `seconds` -> whether SIGTERM or SIGINT came meanwhile."""
    try:
        await asyncio.wait_for(stop.wait(), seconds)
    except asyncio.TimeoutError:
        return False
    return True


async def refused(stop: asyncio.Event, reason: str) -> int:
    """A start that cannot succeed while the gateway runs: says why once, then waits for SIGTERM or SIGINT, or for
    `current` to lead to another copy, read every LOCK_RETRY_SECONDS -> 0. Exiting at once instead would have
    launchd's KeepAlive start it again every 10 s, each start a line in the log."""
    log(f"not started: {reason}; waiting to be stopped or replaced")
    while not (await stopped_within(stop, LOCK_RETRY_SECONDS) or says_replaced()):
        pass
    return 0


async def serve() -> int:
    """The gateway's whole run -> its exit status: gateway.sock, then its copy's name in `.running`, then phone
    access as the settings file says, then presence, until SIGTERM or SIGINT; then the stop, within STOP_SECONDS.
    While another gateway holds gateway.lock it says so once and tries again every LOCK_RETRY_SECONDS, and exits 0
    if `current` meanwhile leads to another copy. An unreadable VERSION, or a gateway.sock that cannot be served
    (ControlRefused), is said once, and the gateway waits for SIGTERM or SIGINT, reading `current` as often and
    exiting 0 as well when it leads to another copy. Every wait ends at SIGTERM or SIGINT, with 0."""
    assert __name__ == "phone_gateway", (
        f"the gateway runs as the module the other gateway modules import by name, not as {__name__}: "
        f"two copies of this file would each have their own lease and reply types")
    import phone_ports
    import phone_runtime
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(number, stop.set)
    try:
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        return await refused(stop, f"{VERSION_FILE} is unreadable: {error}")

    def stop_if_replaced():
        if not stop.is_set() and says_replaced():
            stop.set()

    link = DaemonLink(phone_link.LINK_DIR, log)
    runtime = phone_runtime.PhoneRuntime(link, log, SETTINGS_FILE, version,
                                         panel_port=phone_ports.PANEL_PORT, pairing_port=phone_ports.PAIRING_PORT)
    control = ControlListener(version, runtime.reread, runtime.switched, runtime.routes(), log, phone_link.LINK_DIR,
                              hello_answered_fn=stop_if_replaced)
    listening = await control.start()
    if isinstance(listening, ControlHeld):
        log(f"{phone_link.GATEWAY_LOCK.name} is held by another gateway; trying it again every "
            f"{LOCK_RETRY_SECONDS:g} s")
    while isinstance(listening, ControlHeld):
        if await stopped_within(stop, LOCK_RETRY_SECONDS) or says_replaced():
            return 0
        listening = await control.start()
    if isinstance(listening, ControlRefused):
        return await refused(stop, listening.reason)
    # Only once gateway.lock is this gateway's: one that finds another running must not name its own copy.
    name_running_copy()
    runtime.start()
    sweeping = asyncio.ensure_future(phone_ports.photo_sweeps(log, stop))
    presence = asyncio.ensure_future(link.presence(runtime.state, stop_if_replaced))
    log(f"started, version {version}")
    await stop.wait()

    async def stopped():
        try:
            await runtime.stop()
        finally:
            presence.cancel()
            await asyncio.gather(presence, sweeping, return_exceptions=True)
            await control.stop()

    try:
        await asyncio.wait_for(stopped(), STOP_SECONDS)
        log("stopped")
    except asyncio.TimeoutError:
        log(f"stop not finished within {STOP_SECONDS} s")
    return 0


def main() -> int:
    trim_log()
    return asyncio.run(serve())


if __name__ == "__main__":
    # Run as a script this file is the module __main__; its types must be the ones the other gateway modules
    # import by name, so the run goes through that copy.
    import phone_gateway
    sys.exit(phone_gateway.main())
