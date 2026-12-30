# ABOUTME: Owns phone pairing windows, pending requests, and paired certificate admission.
# ABOUTME: Serializes durable writes and suspends admission until failed records are saved.
import asyncio
import collections
import errno
import hashlib
import hmac
import math
import secrets
import socket
import time
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import Enum, auto

import phone
from phone_push_records import PushRecords
from phone_push_sender import Sender
from phone_voice_records import VoiceRecords
import phone_records

PAIR_WINDOW_SECONDS = 300
PAIR_DEADLINE_SECONDS = 120
#: Failed attempts one source address may make in a window still unused; its fifth ends its turn in that window.
PAIR_FAILED_ATTEMPTS = 5
POLL_WAIT_SECONDS = 25
RECORDS_RETRY_SECONDS = 10
LAST_SEEN_WRITE_SECONDS = 86400


@dataclass(frozen=True)
class FromPhone:
    access: "PhoneAccess"
    pairing_id: str | None
    generation: int
    answer_sha256: bytes | None = None
    voice_sha256: bytes | None = None

    def admits(self):
        return (self.pairing_id is not None and self.access.admits(self.pairing_id, self.generation)
                and (self.answer_sha256 is None or self.access.answer_matches(self.pairing_id, self.answer_sha256))
                and (self.voice_sha256 is None or self.access.voice_matches(self.pairing_id, self.voice_sha256)))

    def dispatch(self, coro):
        return self.access.dispatch(self, coro)


@dataclass(frozen=True)
class PairOffer:
    pending: str
    number: str


class PairRefusal(Enum):
    VOICE_CERTIFICATE = auto()
    ANSWER_CERTIFICATE = auto()
    STOPPING = auto()
    NO_WINDOW = auto()
    WRONG_CODE = auto()
    CODE_USED = auto()
    #: The source address made PAIR_FAILED_ATTEMPTS failed attempts in this window.
    TOO_MANY_ATTEMPTS = auto()


@dataclass(frozen=True)
class PollState:
    state: str


class PollRefusal(Enum):
    NOT_THIS_REQUEST = auto()


class RequestState(Enum):
    PENDING = "pending"
    ALLOWED = "allowed"
    PAIRED = "paired"
    DENIED = "denied"
    EXPIRED = "expired"
    FAILED = "failed"


REQUEST_TRANSITIONS = {
    RequestState.PENDING: {RequestState.ALLOWED, RequestState.DENIED, RequestState.EXPIRED},
    RequestState.ALLOWED: {RequestState.PAIRED, RequestState.FAILED, RequestState.EXPIRED},
    RequestState.PAIRED: set(),
    RequestState.DENIED: set(),
    RequestState.EXPIRED: set(),
    RequestState.FAILED: set(),
}


class SuspendCause(str, Enum):
    RECORDS_NOT_SAVED = "records not saved"
    STOPPING = "stopping"
    RESETTING = "resetting"


@dataclass(frozen=True)
class Closed:
    pass


@dataclass(repr=False)
class Open:
    code: str
    deadline: float
    #: Source address -> its failed attempts in this window.
    failures: collections.Counter = field(default_factory=collections.Counter)


@dataclass(repr=False)
class Used:
    code: str
    deadline: float
    pending: str
    failures: collections.Counter


@dataclass(repr=False)
class Request:
    offer: PairOffer
    secret_sha256: bytes
    certificate: phone.PhoneCertificate
    label: str
    deadline: float
    state: RequestState = RequestState.PENDING
    generation: int | None = None
    ended: float | None = None
    changed: asyncio.Event = field(default_factory=asyncio.Event)


class LeaseKind(Enum):
    """A forwarded phone request, or a phone's /live stream."""
    REQUEST = "request"
    ANSWER = "answer"
    VOICE = "voice"
    LIVE = "live"


@dataclass(frozen=True, eq=False)
class Lease:
    """The gateway's end of one daemon.sock connection, held open while the phone it carries is admitted."""
    sock: socket.socket
    pairing_id: str
    kind: LeaseKind


class Revocation(Enum):
    VOICE = auto()
    ANSWER = auto()
    FORGET = auto()
    #: A new suspension cause, Off (close) and the stop step; Reset reaches PhoneAccess as these.
    SUSPENSION = auto()


#: Which leases each revocation shuts, given the pairings it names: Forget every request lease and the forgotten
#: phone's stream, leaving other phones' streams open; a suspension every lease.
SHUTS = {
    Revocation.VOICE: lambda lease, named: lease.kind is LeaseKind.VOICE and lease.pairing_id in named,
    Revocation.ANSWER: lambda lease, named: lease.kind is LeaseKind.ANSWER and lease.pairing_id in named,
    Revocation.FORGET: lambda lease, named: lease.kind is not LeaseKind.LIVE or lease.pairing_id in named,
    Revocation.SUSPENSION: lambda lease, named: True,
}


@dataclass
class Write:
    result: asyncio.Future[None]
    request: Request | None = field(default=None, repr=False)


class PhoneAccess:
    def __init__(self, opened: phone_records.OpenedRecords, log_fn, write_fn=phone_records.write_records, *, sender=None):
        if not isinstance(opened, phone_records.OpenedRecords) or opened.lock.fd is None:
            raise ValueError("phone access requires records under a held lock")
        self.opened = opened
        self.log_fn = log_fn
        self.write_fn = write_fn
        self._window = Closed()
        self._requests = {}
        self._records = {item.pairing_id: item for item in opened.records}
        self._landed_seen = {item.pairing_id: item.last_seen for item in opened.records}
        self._forgetting = {}
        self._suspended = {}
        self._generation = 0
        self._queue = asyncio.Queue()
        self._writer = None
        self._writing = None
        self.tasks = {}
        self._leases = set()
        self._stopping = False
        self._rewrote_at_stop = False
        self._window_changed = None
        self._pairings_changed = None
        self._row_changed = None
        #: The window that closed last, and the request it held: what the Settings row says ended.
        self._last_closed = None
        #: The pairings that made an authenticated request in this run.
        self._verified = set()
        #: Pairing id -> when its Forget's write first failed (epoch seconds).
        self._forget_failed = {}
        #: Set while the records in memory are on disk as far as anyone knows: cleared by a failed write.
        self._saved = asyncio.Event()
        self._saved.set()
        self.sender = sender or Sender(PushRecords(opened.path.with_name("phone-push.json"), log_fn), log_fn)
        store = self.sender.store
        store.changed = self._push_changed
        store.recover = self._reconcile_push
        self._answers = {}
        self.voice = VoiceRecords(opened.path.with_name("phone-voice.json"), log_fn)
        self._reconcile_push()
        self.voice.reconcile(self._records, self._reserved())

    def _reconcile_push(self):
        # Forget removes the live pairing before either file's write can fail.
        first = {key: record.certificate.sha256 for key, record in self._records.items()}
        self.sender.store.reconcile(first, self._pending_hashes() + list(self.voice.reserved))
        self._push_changed()

    def _push_changed(self):
        answers = {key: item.certificate for key, item in self.sender.store.records.items() if key in self._records}
        revoked = {key for key, cert in self._answers.items() if answers.get(key) != cert}
        if revoked:
            self._shut(Revocation.ANSWER, revoked)
        if answers != self._answers:
            self._answers = answers
            self._notify(self._pairings_changed)
        self._notify(self._row_changed)

    def answer_matches(self, pairing_id, digest):
        certificate = self._answers.get(pairing_id)
        return certificate is not None and hmac.compare_digest(digest, certificate.sha256)

    def voice_matches(self, pairing_id, digest):
        certificate = self.voice.records.get(pairing_id)
        return certificate is not None and hmac.compare_digest(digest, certificate.sha256)

    def _reserved(self):
        return ({record.certificate.sha256 for record in self._records.values()}
                | set(self._pending_hashes()) | {cert.sha256 for cert in self._answers.values()})

    def _voice_changed(self, before):
        if before == self.voice.records:
            return
        revoked = {key for key, cert in before.items() if self.voice.records.get(key) != cert}
        self._shut(Revocation.VOICE, revoked)
        self._notify(self._pairings_changed)
        self._notify(self._row_changed)

    def register_voice(self, pairing_id, body):
        if body != {"on": False}:
            refusal = self.sender.store.unavailable()
            if refusal:
                return refusal
        before = self.voice.records
        if self.voice.error:
            self.voice.reconcile(self._records, self._reserved())
        result = self.voice.register(pairing_id, body, self._reserved())
        self._voice_changed(before)
        return result

    def _pending_hashes(self):
        # A pairing whose write is still in flight also reserves its first certificate.
        return [item.certificate.sha256 for item in self._requests.values() if item.ended is None]

    def register(self, pairing_id, body):
        first = [item.certificate.sha256 for item in self._records.values()]
        first.extend(self._pending_hashes())
        first.extend(self.voice.reserved)
        return self.sender.store.register(pairing_id, body, first, ready=self.sender.ready)

    def watch(self, window_changed, pairings_changed):
        self._window_changed = window_changed
        self._pairings_changed = pairings_changed

    def on_change(self, callback):
        """callback() runs after the loop turns, whenever something the Settings row shows may have changed."""
        self._row_changed = callback

    def _notify(self, callback):
        if callback is not None:
            asyncio.get_running_loop().call_soon(callback)

    def _set_window(self, window):
        old = self._window
        changed = isinstance(old, Closed) != isinstance(window, Closed)
        self._window = window
        if not isinstance(old, Closed) and isinstance(window, Closed):
            self._last_closed = (old, self._requests.get(old.pending) if isinstance(old, Used) else None)
        elif not isinstance(window, Closed):
            self._last_closed = None
        if changed:
            self._notify(self._window_changed)
        self._notify(self._row_changed)

    def _transition(self, request, state):
        if state not in REQUEST_TRANSITIONS[request.state]:
            raise ValueError(f"a request cannot go from {request.state.value} to {state.value}")
        request.state = state
        self._notify(self._row_changed)

    def _end(self, request, state):
        self._transition(request, state)
        request.ended = time.monotonic()
        request.changed.set()
        if isinstance(self._window, Used) and self._window.pending == request.offer.pending:
            self._set_window(Closed())

    def _close_window(self):
        window = self._window
        self._set_window(Closed())
        if isinstance(window, Used) and window.pending in self._requests:
            request = self._requests[window.pending]
            if request is not self._writing:
                self._end(request, RequestState.EXPIRED)

    def close_window(self):
        self._close_window()

    def close_unused_window(self):
        """Closes the window while no code of it is used, as when its last address goes; a window holding a
        request stays until the request's own deadline."""
        if isinstance(self._window, Open):
            self._close_window()

    def _expire(self):
        now = time.monotonic()
        if isinstance(self._window, Open) and now >= self._window.deadline:
            self._set_window(Closed())
        for pending, request in list(self._requests.items()):
            if request.ended is None and request is not self._writing and now >= request.deadline:
                self._end(request, RequestState.EXPIRED)
                request.ended = request.deadline
            if request.ended is not None:
                if now >= request.ended + PAIR_DEADLINE_SECONDS:
                    del self._requests[pending]

    def open_window(self):
        if self._stopping or not self.admitting():
            return None
        self._expire()
        self._close_window()
        code = secrets.token_urlsafe(16)
        self._set_window(Open(code, time.monotonic() + PAIR_WINDOW_SECONDS))
        return {"code": code, "closes_in": PAIR_WINDOW_SECONDS}

    def pair(self, code, secret, certificate: phone.PhoneCertificate, label: str, source: str) -> PairOffer | PairRefusal:
        """A POST /pair from `source`, the peer's address."""
        if self._stopping:
            return PairRefusal.STOPPING
        self._expire()
        window = self._window
        if isinstance(window, Closed) or not self.admitting():
            return PairRefusal.NO_WINDOW
        if isinstance(window, Open) and window.failures[source] >= PAIR_FAILED_ATTEMPTS:
            return PairRefusal.TOO_MANY_ATTEMPTS
        digest = hashlib.sha256(secret.encode()).digest()
        same_code = hmac.compare_digest(code.encode("utf-8", "surrogatepass"), window.code.encode())
        if isinstance(window, Used):
            request = self._requests[window.pending]
            if (same_code and request.ended is None and hmac.compare_digest(digest, request.secret_sha256)
                    and hmac.compare_digest(certificate.sha256, request.certificate.sha256)):
                return request.offer
            return PairRefusal.CODE_USED
        if same_code:
            if certificate.sha256 in self.voice.reserved:
                return PairRefusal.VOICE_CERTIFICATE
            if any(self.answer_matches(key, certificate.sha256) for key in self._answers):
                return PairRefusal.ANSWER_CERTIFICATE
            offer = PairOffer(secrets.token_urlsafe(16), f"{secrets.randbelow(1_000_000):06d}")
            self._requests[offer.pending] = Request(offer, digest, certificate, label, time.monotonic() + PAIR_DEADLINE_SECONDS)
            self._set_window(Used(window.code, window.deadline, offer.pending, window.failures))
            return offer
        self.failed_attempt(source)
        return PairRefusal.WRONG_CODE

    def failed_attempt(self, source: str):
        """Counts a failed attempt from `source` while the window's code is unused. No count closes the window: one
        shared by every device would let any of them end the owner's."""
        self._expire()
        window = self._window
        if isinstance(window, Open):
            window.failures[source] += 1

    def state(self):
        self._expire()
        window = self._window
        return {"window": None if isinstance(window, Closed) else {
                    "code": window.code, "closes_in": math.ceil(window.deadline - time.monotonic()),
                    "used": isinstance(window, Used)},
                "requests": [{"pending": r.offer.pending, "number": r.offer.number, "label": r.label, "state": r.state.value}
                             for r in self._requests.values() if r.ended is None],
                "phones": [{"pairing": r.pairing_id, "label": r.label, "created": r.created,
                            "last_seen": r.last_seen, "forgetting": forgetting}
                           for r, forgetting in [
                               *[(r, False) for r in sorted(self._records.values(), key=lambda item: item.created)],
                               *[(r, True) for r in self._forgetting.values()]]],
                "suspended": list(self._suspended)}

    def pairing_window(self):
        """The open window as the Settings row shows it: its code, when it closes in wall-clock epoch
        seconds, and the request waiting on Allow or Deny or being written; None while no window is open."""
        self._expire()
        window = self._window
        if isinstance(window, Closed):
            return None
        request = self._requests.get(window.pending) if isinstance(window, Used) else None
        if request is not None and request.ended is not None:
            request = None
        deadline = window.deadline if request is None else request.deadline
        return {"code": window.code, "closes_at": math.ceil(time.time() + deadline - time.monotonic()),
                "request": None if request is None else {
                    "pending": request.offer.pending, "label": request.label, "number": request.offer.number,
                    "state": request.state.value}}

    def ended(self):
        """How the last window ended, "denied", "expired" or "not_saved", until another opens; None while one
        is open, before any closed, and when it closed on a pairing or with its request still deciding."""
        self._expire()
        if self._last_closed is None:
            return None
        window, request = self._last_closed
        if request is None:
            return "expired"
        return {RequestState.DENIED: "denied", RequestState.EXPIRED: "expired", RequestState.FAILED: "not_saved",
                RequestState.PAIRED: None, RequestState.PENDING: None, RequestState.ALLOWED: None}[request.state]

    def phones(self):
        """Every pairing, oldest first, as the Settings row shows it. A phone is verified once it has made an
        authenticated request: in this run, or before it, which a record says by a last_seen past its
        created. Until then its last_seen is None. forgetting is False, or when that Forget's write first
        failed (epoch seconds)."""
        rows = [(record, False) for record in self._records.values()]
        rows += [(record, True) for record in self._forgetting.values()]
        result = []
        for record, forgetting in sorted(rows, key=lambda row: row[0].created):
            verified = record.pairing_id in self._verified or record.last_seen > record.created
            result.append({"pairing": record.pairing_id, "label": record.label,
                           **({"voice": True} if record.pairing_id in self.voice.records else {}),
                           "last_seen": record.last_seen if verified else None, "verified": verified,
                           "forgetting": self._forget_failed.get(record.pairing_id, False) if forgetting else False})
        return result

    def unsaved_forgets(self) -> frozenset[str]:
        """The pairing ids forgotten whose records write has not landed."""
        return frozenset(self._forgetting)

    def suspended_since(self, cause):
        """When the cause began suspending phone access (epoch seconds), or None while it does not."""
        return self._suspended.get(cause)

    def allow(self, pending_id) -> bool:
        if self._stopping:
            return False
        self._expire()
        request = self._requests.get(pending_id)
        if request is None or request.state is not RequestState.PENDING or not self._eligible(request):
            return False
        self._transition(request, RequestState.ALLOWED)
        request.generation = self.generation
        self._queue_write(request)
        request.changed.set()
        return True

    def _eligible(self, request):
        window = self._window
        return (not self._stopping and self.admitting() and isinstance(window, Used)
                and window.pending == request.offer.pending)

    def _writable(self, request):
        return (request.state is RequestState.ALLOWED and time.monotonic() < request.deadline
                and self.generation == request.generation and self._eligible(request))

    def deny(self, pending_id):
        if self._stopping:
            return False
        self._expire()
        request = self._requests.get(pending_id)
        if request is None or request.state is not RequestState.PENDING:
            return False
        self._end(request, RequestState.DENIED)
        return True

    def _bound_request(self, admission):
        self._expire()
        request = self._requests.get(admission.pending_id)
        if request is None:
            return None
        digest = hashlib.sha256(admission.poll_secret.encode()).digest()
        return request if hmac.compare_digest(digest, request.secret_sha256) else None

    async def poll(self, admission: phone.PollRequest) -> PollState | PollRefusal:
        request = self._bound_request(admission)
        if request is None:
            return PollRefusal.NOT_THIS_REQUEST
        wait_deadline = time.monotonic() + POLL_WAIT_SECONDS
        while request.state in (RequestState.PENDING, RequestState.ALLOWED):
            request.changed.clear()
            try:
                await asyncio.wait_for(request.changed.wait(), min(wait_deadline, request.deadline) - time.monotonic())
            except asyncio.TimeoutError:
                request = self._bound_request(admission)
                if request is None:
                    return PollRefusal.NOT_THIS_REQUEST
                break
            request = self._bound_request(admission)
            if request is None:
                return PollRefusal.NOT_THIS_REQUEST
        return PollState(request.state.value)

    def pairings(self) -> list[phone.Pairing]:
        return [replace(record.pairing,
                        answer_sha256=self._answers[key].sha256 if key in self._answers else None,
                        voice_sha256=self.voice.records[key].sha256 if key in self.voice.records else None)
                for key, record in self._records.items()]

    def certificates(self) -> list[str]:
        first = [record.certificate.pem for record in sorted(self._records.values(), key=lambda item: item.created)]
        return first + [certificate.pem for certificate in (*self._answers.values(), *self.voice.records.values())]

    def admitting(self):
        return not self._suspended

    @property
    def active(self):
        return self.admitting()

    @property
    def generation(self):
        return self._generation

    def suspend(self, cause):
        if cause is SuspendCause.RECORDS_NOT_SAVED:
            self._saved.clear()
        if cause not in self._suspended:
            self._suspended[cause] = int(time.time())
            self._generation += 1
            self._shut(Revocation.SUSPENSION)
            for task in self.tasks:
                task.cancel()
            self._notify(self._row_changed)
        self._close_window()
        for request in self._requests.values():
            if request.state in (RequestState.PENDING, RequestState.ALLOWED) and request is not self._writing:
                self._end(request, RequestState.EXPIRED)

    def admits(self, pairing_id, generation):
        return self.admitting() and pairing_id in self._records and generation == self.generation

    def hold(self, task, pairing_id):
        if task not in self.tasks:
            task.add_done_callback(lambda done: self.tasks.pop(done, None))
        self.tasks[task] = pairing_id

    def dispatch(self, asker, coro):
        task = asyncio.ensure_future(coro)
        self.hold(task, asker.pairing_id)
        return task

    @contextmanager
    def hold_lease(self, sock: socket.socket, pairing_id: str, kind: LeaseKind):
        """Holds `sock`, the gateway's end of a lease, under `pairing_id` for the block: a revocation the
        table names for it shuts its write side. Released when the block ends, however it ends."""
        assert isinstance(pairing_id, str), f"a lease is held only for a paired phone, not {pairing_id!r}"
        lease = Lease(sock, pairing_id, kind)
        self._leases.add(lease)
        try:
            yield lease
        finally:
            self._leases.discard(lease)

    def _shut(self, revocation, named=frozenset()):
        """Shuts the write side of every lease SHUTS names for `revocation`, before returning, so the daemon's
        next peek on any thread reads the end. A lease already shut, or whose daemon end has closed, raises
        ENOTCONN or EBADF, which counts as shut; any other error is logged and counts as shut too."""
        for lease in [lease for lease in self._leases if SHUTS[revocation](lease, named)]:
            self._leases.discard(lease)
            try:
                lease.sock.shutdown(socket.SHUT_WR)
            except OSError as error:
                if error.errno not in (errno.ENOTCONN, errno.EBADF):
                    self.log_fn(f"lease not shut: {errno.errorcode.get(error.errno, error.errno)} {error}")

    def resume(self, cause):
        if cause is SuspendCause.RECORDS_NOT_SAVED:
            self._saved.set()
        if self._suspended.pop(cause, None) is not None:
            self._notify(self._row_changed)

    def forget(self, pairing_id):
        if self._stopping:
            return False
        record = self._records.pop(pairing_id, None)
        if record is None:
            return False
        self._notify(self._pairings_changed)
        self._close_window()
        self._forgetting[pairing_id] = record
        self._revoke(pairing_id)
        self._queue_write()
        self._notify(self._row_changed)
        return True

    def _revoke(self, pairing_id):
        before = self.voice.records
        self.voice.remove(pairing_id)
        self._voice_changed(before)
        self.sender.store.remove(pairing_id)
        self._generation += 1
        self._shut(Revocation.FORGET, {pairing_id})
        self._landed_seen.pop(pairing_id, None)
        for task, owner in self.tasks.items():
            if owner == pairing_id:
                task.cancel()

    def seen(self, pairing_id):
        record = self._records.get(pairing_id)
        if record is None:
            return
        now = int(time.time())
        first = pairing_id not in self._verified
        self._records[pairing_id] = replace(record, last_seen=now)
        self._verified.add(pairing_id)
        self._notify(self._row_changed)
        # The run's first request goes to disk at once, so verified, which a record says by a last_seen
        # past its created, outlives a restart; later ones at most once a day.
        if first or now - self._landed_seen[pairing_id] >= LAST_SEEN_WRITE_SECONDS:
            self._queue_write()

    async def saved(self):
        """Returns once a records write has landed since the last one failed: at once when none failed."""
        await self._saved.wait()

    async def settle(self):
        """Returns once every write queued so far has been tried."""
        await self._queue.join()

    def _queue_write(self, request=None) -> asyncio.Future[None]:
        result = asyncio.get_running_loop().create_future()
        self._queue.put_nowait(Write(result, request))
        if self._writer is None:
            self._writer = asyncio.create_task(self._write_records())
        return result

    async def _write_records(self):
        retry = False
        while True:
            if retry:
                try:
                    write = await asyncio.wait_for(self._queue.get(), RECORDS_RETRY_SECONDS)
                except asyncio.TimeoutError:
                    write = None
            else:
                write = await self._queue.get()
            try:
                retry = await self._save(write)
            finally:
                if write is not None:
                    self._queue.task_done()

    async def _save(self, write):
        request = write.request if write is not None else None
        record = None
        if request is not None:
            if self._writable(request):
                now = int(time.time())
                record = phone_records.Record(secrets.token_urlsafe(16), request.certificate, request.label, now, now)
            elif request.ended is None:
                self._end(request, RequestState.EXPIRED)
        snapshot = list(self._records.values())
        replaced = None
        if record is not None:
            for item in self._records.values():
                if hmac.compare_digest(item.certificate.sha256, record.certificate.sha256):
                    replaced = item.pairing_id
                    snapshot.remove(item)
                    break
            snapshot.append(record)
        forgetting = list(self._forgetting)
        self._writing = request
        on_disk = [self._as_written(item) for item in snapshot]
        operation = asyncio.create_task(asyncio.to_thread(self.write_fn, self.opened.path, on_disk))
        try:
            result = await asyncio.shield(operation)
        except asyncio.CancelledError:
            await operation
            if write is not None:
                write.result.cancel()
            raise
        finally:
            self._writing = None
        invalid_landing = False
        if isinstance(result, phone_records.Landed):
            for pairing_id in forgetting:
                self._forgetting.pop(pairing_id, None)
                self._forget_failed.pop(pairing_id, None)
            if forgetting:
                self._notify(self._row_changed)
            if record is not None:
                if self._writable(request):
                    if replaced is not None:
                        del self._records[replaced]
                        self._verified.discard(replaced)
                        self._revoke(replaced)
                    self._records[record.pairing_id] = record
                    self._notify(self._pairings_changed)
                    self._end(request, RequestState.PAIRED)
                else:
                    invalid_landing = True
                    self._end(request, RequestState.FAILED)
                    self.suspend(SuspendCause.RECORDS_NOT_SAVED)
            if not invalid_landing:
                self.resume(SuspendCause.RECORDS_NOT_SAVED)
            for item in snapshot:
                if item.pairing_id in self._records:
                    self._landed_seen[item.pairing_id] = item.last_seen
        else:
            self.log_fn(f"phone records not saved: {result.error}")
            failed_at = int(time.time())
            for pairing_id in forgetting:
                if pairing_id in self._forgetting:
                    self._forget_failed.setdefault(pairing_id, failed_at)
            if record is not None:
                self._end(request, RequestState.FAILED)
            self.suspend(SuspendCause.RECORDS_NOT_SAVED)
        if write is not None and not write.result.done():
            write.result.set_result(None)
        return invalid_landing or not isinstance(result, phone_records.Landed)

    def _as_written(self, record):
        """A record as the file holds it: a verified phone's last_seen stays past its created, even for a
        first request in the second the pairing was written, since the file says verified only that way."""
        if record.pairing_id in self._verified and record.last_seen <= record.created:
            return replace(record, last_seen=record.created + 1)
        return record

    async def stop(self):
        self._shut(Revocation.SUSPENSION)
        if not self._stopping:
            self._stopping = True
            self.suspend(SuspendCause.STOPPING)
            if SuspendCause.RECORDS_NOT_SAVED in self._suspended:
                self._queue_write()
        await self._queue.join()
        # An Allow's write landing during the stop leaves a record the phone was told failed.
        if SuspendCause.RECORDS_NOT_SAVED in self._suspended and not self._rewrote_at_stop:
            self._rewrote_at_stop = True
            self._queue_write()
        await self._queue.join()

    async def close(self):
        self._shut(Revocation.SUSPENSION)
        tasks = list(self.tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if self._writer is not None:
            self._writer.cancel()
            try:
                await self._writer
            except asyncio.CancelledError:
                pass
        while not self._queue.empty():
            self._queue.get_nowait().result.cancel()
            self._queue.task_done()
        self._close_window()
        for request in self._requests.values():
            if request.ended is None:
                self._end(request, RequestState.EXPIRED)
