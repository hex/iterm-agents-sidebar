# ABOUTME: The phone gateway's two TLS ports on each address phone access listens on: admits each phone connection,
# ABOUTME: serves pairing itself, and forwards every panel request and /live stream to the daemon on a lease. Never imports sidebar.
import asyncio
import collections
import concurrent.futures
import contextlib
import errno
import hashlib
import ipaddress
import json
import os
import re
import shutil
import ssl
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qsl, urlencode, urlsplit

import phone
import phone_bonjour
import phone_gateway
import phone_identity
import phone_pairing
import phone_photo
from phone_push_records import read_json
from phone_push_sender import valid_id, valid_pick
import phone_terminal
import phone_voice
from http_wire import (LIVE_BINARY, LIVE_CLOSE, LIVE_PING, LIVE_PONG, LIVE_TEXT, REQUEST_BODY_LIMIT, REQUEST_HEAD_LIMIT,
                       DeclaredLengthRefusal, RequestClosed, body_limit, live_accept, live_close, live_message,
                       read_body, read_head, read_live_frame, status_line)

PANEL_PORT = 47821
PAIRING_PORT = 47822
#: Where Tailscale's CLI lives when it is not on PATH: the standalone and App Store app.
TAILSCALE_PATHS = (Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
                   Path("/opt/homebrew/bin/tailscale"), Path("/usr/local/bin/tailscale"))
#: Connections not yet admitted, across its panel and pairing ports, that one listening address holds at once.
PHONE_PENDING_LIMIT = 16
#: Connections not yet admitted that one source address holds at one listening address, within its 16.
PHONE_SOURCE_LIMIT = 4
PHONE_HANDSHAKE_SECONDS = 10
PHONE_CLOSE_SECONDS = 5
#: How often a terminal's socket pings its phone; a phone that sent nothing since the last ping is gone.
TERMINAL_PING_SECONDS = 15.0
#: The reason of a terminal's close (code 1000) once the phone's keys no longer go to its pane.
PANE_LEFT = {phone_terminal.Look.ANOTHER_PICKED: b"another pane picked", phone_terminal.Look.GONE: b"exited"}
#: How long a forwarded request may wait for the daemon's reply, and then for the daemon to end what it ran
#: under the lease. The daemon's slowest route, an update, is a handful of steps of at most 120 s each; past
#: this the daemon is not answering, and without it each retry of a phone would hold a connection and a lease
#: for as long as that lasts.
PHONE_FORWARD_SECONDS = 900
#: How many forwarded requests one phone may have in flight, each from its start until its lease has ended. A
#: forward outlives its phone's connection, and each holds a lease, a descriptor in both processes, for as long as
#: the daemon works for it; without a bound one paired phone could use up the gateway's descriptors.
PHONE_FORWARD_LIMIT = 8
#: How long a photo's body may take to arrive: 3 MiB at 0.42 Mbit/s.
PHOTO_BODY_SECONDS = 60
#: How long the daemon may take to answer a photo's /type-photo before the gateway stops waiting; the file then stays.
PHOTO_TYPE_SECONDS = 30
#: A shot reply only reads files, with no terminal write to wait for.
SHOT_REPLY_SECONDS = 10
#: How often the photo folder is swept while the gateway runs.
PHOTO_SWEEP_SECONDS = 3600
#: The entries of the photo folder that are not the Mac's photos, each logged once while this process runs.
_said_strangers = set()
#: The one thread that does the photo folder's work, uploads' and the sweep's alike, one job at a time: its listing,
#: its stats and its writes stay off the gateway's loop, and the count that lets a photo in is never split from the
#: write it allows by another job.
PHOTO_FOLDER_WORKER = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="phone-photo-folder")


@dataclass(frozen=True)
class PortsBound:
    pass


@dataclass(frozen=True)
class PortsRefused:
    """A bind the OS refused at one address: `reason` is the log's line; `os_error` is None when the port is held
    by another process (EADDRINUSE), else the OS's own words for why the bind failed."""
    address: ipaddress.IPv4Address
    port: int
    reason: str
    os_error: str | None


class _Listener:
    """One address phone access listens on: its panel port, its pairing port while a window is open, and the slots
    of the connections it holds that are not yet admitted."""

    def __init__(self, address: ipaddress.IPv4Address):
        self.address = address
        self.panel_server: asyncio.Server | None = None
        self.pairing_server: asyncio.Server | None = None
        #: The pairing port's refused bind here, until the window it was for closes.
        self.pairing_refusal: PortsRefused | None = None
        self.pending = 0
        #: Source address -> how many of its connections here are not yet admitted.
        self.sources = collections.Counter()
        #: Set as its close begins: a connection its server accepted just before is refused, and a pairing bind
        #: that ends after it is let go.
        self.closed = False
        #: The Bonjour record of its panel port, on the local network's interface: only the local address has one.
        self.advertisement: phone_bonjour.Advertisement | None = None


class _PhoneConnection(asyncio.Protocol):
    def __init__(self, owner, listener, port):
        self.owner = owner
        self.listener = listener
        self.port = port
        #: The peer's address, set once it connects.
        self.source: str | None = None
        self.transport = None
        self.task = None
        self.pending = False
        self.reader = asyncio.StreamReader(limit=REQUEST_HEAD_LIMIT)
        self.stream = asyncio.StreamReaderProtocol(self.reader)
        self.writer = None
        self.admitted = False
        self.polling = False
        #: The abort that follows this connection's close, while it is still to come.
        self._abort_due = None

    def connection_made(self, transport):
        self.transport = transport
        self.source = transport.get_extra_info("peername")[0]
        listener = self.listener
        if (self.owner._stopping or listener.closed
                or listener.pending >= PHONE_PENDING_LIMIT or listener.sources[self.source] >= PHONE_SOURCE_LIMIT):
            transport.close()
            return
        if self.port is phone.Port.PAIRING and self.owner.access.state()["window"] is None:
            transport.close()
            return
        self.owner.connections.add(self)
        self.pending = True
        listener.pending += 1
        listener.sources[self.source] += 1
        # Python 3.10's transport starts its reader just after connection_made, paused or not, and
        # a ClientHello read before TLS starts is lost. This runs after that and before start_tls.
        asyncio.get_running_loop().call_soon(transport.pause_reading)
        self.task = asyncio.create_task(self.owner._serve(self))
        self.owner.access.hold(self.task, None)
        self.task.add_done_callback(self._finished)

    def _finished(self, task):
        # A failed TLS handshake need not call the application's connection_lost.
        self.release_slot()
        self.owner.connections.discard(self)
        # A second close() on a Python 3.11 TLS transport disarms its abort().
        if not self.transport.is_closing():
            self.transport.close()
        # A TLS close waits for the peer's close_notify, for ever on Python 3.10.
        self.owner.closing.add(self)
        self._abort_due = asyncio.get_running_loop().call_later(PHONE_CLOSE_SECONDS, self.abort)
        if not task.cancelled() and task.exception() is not None:
            asyncio.get_running_loop().call_exception_handler({
                "message": "phone connection failed", "exception": task.exception(), "task": task})

    def abort(self):
        """Ends the connection now, whether or not the peer has answered its close."""
        self._no_abort_due()
        self.transport.abort()

    def _no_abort_due(self):
        self.owner.closing.discard(self)
        if self._abort_due is not None:
            self._abort_due.cancel()
            self._abort_due = None

    def release_slot(self):
        if self.pending:
            self.pending = False
            listener = self.listener
            listener.pending -= 1
            listener.sources[self.source] -= 1
            if not listener.sources[self.source]:
                del listener.sources[self.source]

    def connection_lost(self, error):
        # The error goes to a write waiting on the phone and to the reader, where each raises it; the stream itself
        # hears a plain close, so its closed future holds no exception that nobody retrieves.
        if error is not None:
            asyncio.streams.FlowControlMixin.connection_lost(self.stream, error)
            self.reader.set_exception(error)
        self.stream.connection_lost(None)
        self.release_slot()
        self._no_abort_due()

    def data_received(self, data):
        self.stream.data_received(data)

    def eof_received(self):
        return self.stream.eof_received()

    def pause_writing(self):
        self.stream.pause_writing()

    def resume_writing(self):
        self.stream.resume_writing()


class PhonePorts:
    def __init__(self, link: phone_gateway.DaemonLink, access: phone_pairing.PhoneAccess, identity: phone_identity.Identity,
                 panel_port=PANEL_PORT, pairing_port=PAIRING_PORT, on_pairing_bound=lambda: None, live_addresses=None,
                 on_advertised=lambda: None, *, tmux_servers=None):
        #: Where every admitted panel request and /live stream goes: the daemon, on a lease of its own.
        self.link = link
        self.access = access
        self.identity = identity
        #: The port numbers, the same at every address; 0 until the first bind picks one.
        self.panel_port = panel_port
        self.pairing_port = pairing_port
        #: Called each time the pairing port's bind lands at an address, so whatever shows the window follows at once.
        self.on_pairing_bound = on_pairing_bound
        #: Called at each phone's /live -> the fields of where this Mac listens (phone_qr.address_fields), which the
        #: stream's first message carries so the app saves them, or None for no such message. None: never sent.
        self.live_addresses = live_addresses
        #: Called each time the Bonjour record's reading changes: registered, renamed or refused.
        self.on_advertised = on_advertised
        #: Address -> its listener, for each address whose panel port is bound.
        self.listeners = {}
        #: Address -> the Bonjour refusal last logged for its record, across the registrations tried there.
        self._said_refusals: dict[ipaddress.IPv4Address, phone_bonjour.SaidRefusal] = {}
        #: The pairing port's refused bind that ended the window, its pairing port being bound at no address left.
        self.pairing_refusal: PortsRefused | None = None
        self.connections = set()
        #: The connections whose task has ended and whose transport is closing: each waits on its peer's
        #: close_notify until its abort, or until its listener's close aborts it.
        self.closing = set()
        self._live = {}
        #: Pairing id -> the last snapshot the daemon's frames gave that phone on any of its /live streams, the one a
        #: terminal's pane must be listed in.
        self._snapshots = {}
        #: Pairing id -> the last sixteen shot names returned to it, including uncertain strokes.
        self._shots = {}
        #: The tmux phone terminals run, looked for each time the ports open; None on a Mac with no tmux.
        tmux = phone_terminal.tmux_command()
        self.terminals = None if tmux is None else phone_terminal.Terminals(
            tmux, phone_terminal.UNATTACHED_LIMIT, servers=tmux_servers)
        #: Pairing id -> how many of that phone's forwarded requests are in flight; /live streams are not among
        #: them, being one a phone already.
        self._forwarding = collections.Counter()
        #: The pairing ids with a photo upload under way: one at a time per phone.
        self._photos = set()
        self._stopping = False
        self._binding = None
        self._window_timer = None
        self._window_code = None
        self._pending_deadline = None
        self.panel_context = self._context(phone.Port.PANEL)
        self.pairing_context = self._context(phone.Port.PAIRING)
        self.access.watch(self._window_changed, self._pairings_changed)

    def _context(self, port):
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_3
        context.num_tickets = 0
        context.load_cert_chain(self.identity.cert_path, self.identity.key_path)
        context.verify_mode = ssl.CERT_REQUIRED if port is phone.Port.PANEL else ssl.CERT_NONE
        if port is phone.Port.PANEL:
            # OpenSSL finds a self-signed certificate's issuer by subject name and stops at the
            # first match, so without this, pinned phones sharing a subject would refuse all but one.
            context.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
            certificates = self.access.certificates()
            if certificates:
                context.load_verify_locations(cadata="\n".join(certificates))
        return context

    @property
    def pending(self) -> int:
        """The connections not yet admitted, at every address."""
        return sum(listener.pending for listener in self.listeners.values())

    def listening(self) -> tuple[ipaddress.IPv4Address, ...]:
        """The addresses whose panel port is bound, in the order they were bound."""
        return tuple(self.listeners)

    async def listen(self, addresses, advertised: tuple[ipaddress.IPv4Address, str] | None = None
                     ) -> dict[ipaddress.IPv4Address, PortsBound | PortsRefused]:
        """Listens on exactly these addresses: one that leaves closes its ports and ends every connection made at it;
        one that joins, or whose bind was refused before, binds the panel port, and the pairing port while a window is
        open; the rest keep running. `advertised` is the local address and its network's interface: once its panel
        port is bound, its listener registers the Bonjour record there, and the record goes when that listener closes.
        -> what each address that tried a bind got; a refused bind leaves the others."""
        if self._binding is not None:
            await asyncio.shield(self._binding)
        wanted = list(dict.fromkeys(addresses))
        for address in [address for address in self.listeners if address not in wanted]:
            await self._close(self.listeners.pop(address))
        results = {}
        for address in wanted:
            if address in self.listeners:
                self._advertise(self.listeners[address], advertised)
                continue
            if self._stopping:
                continue
            listener = _Listener(address)
            result = await self._bind(listener, phone.Port.PANEL, self.panel_port)
            if isinstance(result, PortsRefused):
                results[address] = result
                continue
            if self._stopping:
                # The stop's unbind ran while this bind was under way: what it bound goes too.
                result.close()
                await result.wait_closed()
                continue
            listener.panel_server = result
            self.panel_port = result.sockets[0].getsockname()[1]
            self.listeners[address] = listener
            self._advertise(listener, advertised)
            results[address] = PortsBound()
        self._window_changed()
        self._end_window_bound_nowhere()
        return results

    def advertise(self, advertised: tuple[ipaddress.IPv4Address, str] | None):
        """Applies the Bonjour record to every listener as `listen` does, at a watch reading that moved no address: a
        refused record is registered again, and one on another interface than `advertised` moves to it."""
        for listener in self.listeners.values():
            self._advertise(listener, advertised)

    def _advertise(self, listener: _Listener, advertised: tuple[ipaddress.IPv4Address, str] | None):
        """Registers the Bonjour record on a listener whose panel port is bound when it is the advertised address, at
        its interface; one registered on another interface, no longer advertised or refused is withdrawn first, so a
        refused record is tried again, showing its refusal until the retry ends otherwise. One still registering
        stays."""
        interface = advertised[1] if advertised is not None and advertised[0] == listener.address else None
        current = listener.advertisement
        if current is not None and current.interface == interface and not current.refused:
            return
        shown = current.reading() if current is not None and current.refused and interface is not None else None
        if current is not None:
            listener.advertisement = None
            current.withdraw()
        if interface is not None and not self._stopping:
            # Held before it starts: a start refused at once reports it, and the row must read this one, never none.
            listener.advertisement = phone_bonjour.Advertisement(
                phone_bonjour.instance_name(self.identity.spki_sha256), self.panel_port, None, interface,
                on_change=self.on_advertised, log=self.link.log,
                said=self._said_refusals.setdefault(listener.address, phone_bonjour.SaidRefusal()), shown=shown)
            listener.advertisement.start()

    def advertised(self) -> dict | None:
        """The Bonjour record's reading (phone_bonjour.Advertisement.reading), None while no listener has one."""
        return next((listener.advertisement.reading() for listener in self.listeners.values()
                     if listener.advertisement is not None), None)

    def _window_changed(self):
        if self._stopping or not self.listeners:
            return
        window = self.access.state()["window"]
        code = window["code"] if window is not None else None
        if window is not None and code != self._window_code:
            self.pairing_refusal = None
        if code != self._window_code or window is None:
            self._window_code = code
            self._pending_deadline = None
            for listener in self.listeners.values():
                listener.pairing_refusal = None
                if listener.pairing_server is not None:
                    listener.pairing_server.close()
                    listener.pairing_server = None
            for connection in self.connections:
                if connection.port is phone.Port.PAIRING and not connection.polling:
                    connection.task.cancel()
        if window is None:
            if self._window_timer is not None:
                self._window_timer.cancel()
                self._window_timer = None
        else:
            if not window["used"]:
                self._expire_after(min(phone_pairing.PAIR_WINDOW_SECONDS, window["closes_in"]))
            if self._unpaired() and (self._binding is None or self._binding.done()):
                self._binding = asyncio.create_task(self._open_pairing())

    def _unpaired(self) -> list[_Listener]:
        """The listeners whose pairing port is neither bound nor refused for this window."""
        return [listener for listener in self.listeners.values()
                if listener.pairing_server is None and listener.pairing_refusal is None]

    def _expire_after(self, seconds):
        if self._window_timer is not None:
            self._window_timer.cancel()
        self._window_timer = asyncio.get_running_loop().call_later(seconds, self._window_changed)

    async def _open_pairing(self):
        """Binds the pairing port at each address that has none for the open window, those that join meanwhile
        included. A refused bind is kept on its listener and leaves the others; the window ends only when its pairing
        port is bound at no address."""
        while not self._stopping and self.access.state()["window"] is not None and self._unpaired():
            listener = self._unpaired()[0]
            result = await self._bind(listener, phone.Port.PAIRING, self.pairing_port)
            if isinstance(result, PortsRefused):
                listener.pairing_refusal = result
            elif self._stopping or self.access.state()["window"] is None or listener.closed:
                result.close()
                await result.wait_closed()
            else:
                listener.pairing_server = result
                self.pairing_port = result.sockets[0].getsockname()[1]
                try:
                    self.on_pairing_bound()
                except Exception as error:  # noqa: BLE001 -- said; the bind holds and the binds go on
                    self.link.log(f"phone pairing bind not announced: {error!r}")
        self._end_window_bound_nowhere()

    def _end_window_bound_nowhere(self):
        """With every pairing-port bind of the open window tried and none bound at an address that listens, as when the
        last address that had it goes, the window ends: an unused one closes, naming the refused bind; one holding a
        request stays to the request's own deadline."""
        if self._stopping or not self.listeners or self._unpaired():
            return
        if any(listener.pairing_server is not None for listener in self.listeners.values()):
            return
        window = self.access.state()["window"]
        if window is None or window["used"]:
            return
        self.pairing_refusal = next(listener.pairing_refusal for listener in self.listeners.values())
        self.access.close_unused_window()

    def pairing_at(self, address: ipaddress.IPv4Address) -> bool:
        """Whether the pairing port is bound at the address now."""
        listener = self.listeners.get(address)
        return listener is not None and listener.pairing_server is not None

    async def pairing_settled(self):
        """Waits for the pairing-port binds under way."""
        if self._binding is not None:
            await asyncio.shield(self._binding)

    def pairing_refusals(self) -> list[PortsRefused]:
        """The pairing port's refused binds at the addresses that listen, while the window they were for is open."""
        return [listener.pairing_refusal for listener in self.listeners.values() if listener.pairing_refusal is not None]

    @staticmethod
    def _shut(listener: _Listener) -> list[asyncio.Server]:
        """Closes one address's servers at once, before any wait, and withdraws its Bonjour record -> the servers, for
        _end to wait on."""
        listener.closed = True
        if listener.advertisement is not None:
            advertisement, listener.advertisement = listener.advertisement, None
            advertisement.withdraw()
        servers = [server for server in (listener.panel_server, listener.pairing_server) if server is not None]
        listener.panel_server = listener.pairing_server = None
        for server in servers:
            server.close()
        return servers

    async def _close(self, listener: _Listener):
        """Closes one address's ports and ends every connection made at it."""
        await self._end(listener, self._shut(listener), self._abort(listener))

    def _abort(self, listener: _Listener) -> list[_PhoneConnection]:
        """Ends every connection made at a listener at once, before any wait -> them, for _end to wait on."""
        connections = [connection for connection in self.connections if connection.listener is listener]
        for connection in connections:
            connection.task.cancel()
            connection.transport.abort()
        return connections

    async def _end(self, listener: _Listener, servers: list[asyncio.Server], connections: list[_PhoneConnection]):
        """Waits out the connections _abort ended at a listener whose servers are closed, then aborts those already
        closing, before the wait for its servers: a closed server waits on Python 3.12 for every connection whose
        transport is not yet lost."""
        await asyncio.gather(*(connection.task for connection in connections), return_exceptions=True)
        # After the gather: a task that ended in it has only now joined the closing ones.
        await asyncio.sleep(0)
        for connection in [connection for connection in self.closing if connection.listener is listener]:
            connection.abort()
        for server in servers:
            await server.wait_closed()

    async def _unbind(self):
        """Closes every address's ports and ends every connection made on them, all before the first wait, so a cancel
        leaves none bound and none served, then waits them out."""
        listeners, self.listeners = list(self.listeners.values()), {}
        ended = [(listener, self._shut(listener), self._abort(listener)) for listener in listeners]
        for listener, servers, connections in ended:
            await self._end(listener, servers, connections)

    def _pairings_changed(self):
        if self._stopping:
            return
        for gone in self._shots.keys() - {p.pairing_id for p in self.access.pairings()}:
            del self._shots[gone]
        try:
            self.panel_context = self._context(phone.Port.PANEL)
        finally:
            for connection in self.connections:
                if connection.port is phone.Port.PANEL and not connection.admitted:
                    connection.task.cancel()

    async def _bind(self, listener, port, number):
        """One port at one address: a server of its own, so a refusal or a close there touches no other."""
        address = listener.address
        try:
            return await asyncio.get_running_loop().create_server(
                lambda: _PhoneConnection(self, listener, port), str(address), number)
        except OSError as error:
            if error.errno == errno.EADDRINUSE:
                return PortsRefused(address, number, f"port {number} at {address} is held by another process", None)
            return PortsRefused(address, number, f"port {number} at {address}: {error}", str(error))

    async def _serve(self, connection):
        try:
            context = self.panel_context if connection.port is phone.Port.PANEL else self.pairing_context
            transport = await asyncio.get_running_loop().start_tls(
                connection.transport, connection, context, server_side=True,
                ssl_handshake_timeout=PHONE_HANDSHAKE_SECONDS)
            if transport is not None:
                connection.transport = transport
                connection.stream.connection_made(transport)
                connection.writer = asyncio.StreamWriter(transport, connection.stream, connection.reader,
                                                         asyncio.get_running_loop())
                await self._request(connection)
        except (ConnectionError, ssl.SSLError, asyncio.TimeoutError):
            return
        finally:
            connection.release_slot()
            # Here, not only in the task's done callback: on Python 3.12 a gather of finished tasks returns
            # before their callbacks run, and a stop must leave no connection behind.
            self.connections.discard(connection)

    async def _request(self, connection):
        certificate = connection.transport.get_extra_info("ssl_object").getpeercert(binary_form=True)
        digest = hashlib.sha256(certificate).digest() if connection.port is phone.Port.PANEL else None
        peer = phone.admit_peer(connection.port, digest, self.access.pairings())
        generation = self.access.generation
        pairing_id = peer.pairing.pairing_id if isinstance(peer, phone.Peer) and peer.pairing is not None else None
        self.access.hold(connection.task, pairing_id)
        head = await read_head(connection.reader, photo_ceiling if connection.port is phone.Port.PANEL else body_limit)
        if isinstance(head, RequestClosed):
            return
        if isinstance(peer, phone.Refused):
            await self._refuse(connection, head, peer)
            return
        assert isinstance(peer, phone.Peer), peer
        admission = phone.admit_request(connection.port, head.head, peer)
        if isinstance(admission, phone.Refused):
            await self._refuse(connection, head, admission)
            return
        if not self.access.active:
            await self._refuse(connection, head, self._error(503, "phone access is suspended"))
            return
        if head.length is DeclaredLengthRefusal.MALFORMED:
            await self._refuse(connection, head, self._error(400, "malformed content length"))
            return
        if head.length is DeclaredLengthRefusal.TOO_LARGE:
            await self._refuse(connection, head, self._error(413, "body too large"))
            return
        if isinstance(admission, phone.Admitted) and admission.kind is phone.RouteKind.PHOTO:
            await self._photo_request(connection, head, pairing_id, generation)
            return
        # A certificate admits a panel request, which frees its slot; nothing on the pairing port is admitted so,
        # and a request there keeps its slot until its body is read.
        if connection.port is phone.Port.PANEL:
            connection.release_slot()
        connection.admitted = True
        try:
            body = await read_body(connection.reader, head.length)
        except asyncio.CancelledError:
            if connection.port is phone.Port.PAIRING or self._stopping:
                raise
            refusal = self._error(503, "phone access changed")
            await self._reply(connection.writer, refusal.status, refusal.body)
            return
        if isinstance(body, RequestClosed):
            return
        if connection.port is phone.Port.PAIRING:
            connection.release_slot()
            await self._pairing(connection, admission, body)
            return
        assert isinstance(admission, phone.Admitted), admission
        answer = admission.kind is phone.RouteKind.NOTICE_ANSWER
        asker = phone_pairing.FromPhone(self.access, pairing_id, generation, digest if answer else None,
                                       digest if peer.role is phone.Role.VOICE else None)
        if not asker.admits():
            refusal = self._error(503, "phone access changed")
            await self._reply(connection.writer, refusal.status, refusal.body)
            return
        self.access.seen(pairing_id)
        if admission.kind is phone.RouteKind.WAITING and body:
            await self._reply(connection.writer, 400, b'{"error":"malformed body"}')
            return
        if admission.kind in (phone.RouteKind.NOTICES, phone.RouteKind.NOTICE_ANSWER,
                              phone.RouteKind.VOICE, phone.RouteKind.WAITING_ANSWER):
            try:
                payload = read_json(body)
            except (ValueError, RecursionError):
                payload = None
            if admission.kind in (phone.RouteKind.NOTICES, phone.RouteKind.VOICE):
                register = self.access.register_voice if admission.kind is phone.RouteKind.VOICE else self.access.register
                status, result = register(pairing_id, payload)
                await self._reply(connection.writer, status, json.dumps(result, separators=(",", ":")).encode())
                return
            if answer:
                valid = (isinstance(payload, dict) and payload.keys() == {"notice", "pick"}
                         and valid_id(payload["notice"]) and valid_pick(payload["pick"]))
            else:
                valid = phone_voice.valid_answer(payload)
            if not valid:
                refusal = self._error(400, "malformed body")
                await self._reply(connection.writer, refusal.status, refusal.body)
                return
            body = json.dumps(payload).encode()
        if admission.kind is phone.RouteKind.TERM:
            await self._open_terminal(connection.writer, body, asker)
            return
        if admission.kind is phone.RouteKind.TERM_SOCKET:
            await self._terminal_socket(connection, head, admission.terminal_id, asker)
            return
        if admission.kind is phone.RouteKind.LIVE:
            accept = live_accept(head.head)
            if accept is None:
                refusal = self._error(400, "not a WebSocket request")
                await self._reply(connection.writer, refusal.status, refusal.body)
                return
            # With no await between this check and the hold, so two requests of one phone never both pass.
            if pairing_id in self._live:
                refusal = self._error(409, "this phone already has a live stream")
                await self._reply(connection.writer, refusal.status, refusal.body)
                return
            self._live[pairing_id] = connection
            try:
                await self._relay_live(connection, accept, asker)
            finally:
                del self._live[pairing_id]
            return
        shot = None
        if admission.kind is phone.RouteKind.SHOT:
            shot = self._admit_shot(head.target, pairing_id)
            if isinstance(shot, phone.Refused):
                await self._reply(connection.writer, shot.status, shot.body)
                return
        # With no await between this check and the count, so two requests of one phone never both take the last place.
        if self._forwarding[pairing_id] >= PHONE_FORWARD_LIMIT:
            refusal = self._error(503, "too many requests from this phone")
            await self._reply(connection.writer, refusal.status, refusal.body)
            return
        self._forwarding[pairing_id] += 1
        forward = asyncio.ensure_future(self._forward(connection, head, body, asker, shot))
        # Under the phone's pairing, with no await since the task was made: a revocation ends the forward and its
        # lease, and the end of this connection, at a hang-up or as its address goes, does not.
        self.access.hold(forward, pairing_id)
        forward.add_done_callback(lambda ended: self._forward_ended(ended, pairing_id))
        # wait() leaves the forward running when this connection's task is cancelled, and raises nothing of its.
        await asyncio.wait({forward})

    def _admit_shot(self, target, pairing_id):
        """Check the phone's own snapshot and upload history before taking a forward or opening a lease."""
        shot = shot_query(target)
        if shot is None:
            return self._error(400, "malformed query")
        session, name = shot
        if session not in self._agent_sessions_shown(pairing_id):
            return self._error(404, "no such session")
        if name not in self._shots.get(pairing_id, ()):
            return self._error(404, "no such shot")
        return shot

    async def _photo_request(self, connection, head, pairing_id, generation):
        """POST /photo, once its peer and its head are admitted: the phone's one photo place, then its body within
        PHOTO_BODY_SECONDS, then the upload as a task of its own under the phone's pairing, as a forward runs."""
        if head.length == 0:
            await self._refuse(connection, head, self._error(400, "no photo"))
            return
        # With no await between this check and the take, so two uploads of one phone never both pass.
        if pairing_id in self._photos:
            await self._refuse(connection, head, self._error(409, "this phone is already sending a photo"))
            return
        self._photos.add(pairing_id)
        upload = None
        try:
            connection.release_slot()
            connection.admitted = True
            try:
                body = await read_body(connection.reader, head.length, PHOTO_BODY_SECONDS)
            except asyncio.CancelledError:
                if self._stopping:
                    raise
                refusal = self._error(503, "phone access changed")
                await self._reply(connection.writer, refusal.status, refusal.body)
                return
            if isinstance(body, RequestClosed):
                return
            asker = phone_pairing.FromPhone(self.access, pairing_id, generation)
            if not asker.admits():
                refusal = self._error(503, "phone access changed")
                await self._reply(connection.writer, refusal.status, refusal.body)
                return
            self.access.seen(pairing_id)
            upload = asyncio.ensure_future(self._photo(connection, head, body, asker))
            # Under the phone's pairing, with no await since the task was made, as a forward is.
            self.access.hold(upload, pairing_id)
            upload.add_done_callback(lambda ended: self._photo_ended(ended, pairing_id))
            await asyncio.wait({upload})
        finally:
            if upload is None:
                self._photos.discard(pairing_id)

    def _photo_ended(self, upload, pairing_id):
        """Frees the phone's photo place however its upload ended, and reports an upload that failed."""
        self._photos.discard(pairing_id)
        if not upload.cancelled() and upload.exception() is not None:
            asyncio.get_running_loop().call_exception_handler({
                "message": "phone photo failed", "exception": upload.exception(), "task": upload})

    def _agent_sessions_shown(self, pairing_id) -> set:
        """The session ids of the AGENTS rows the last snapshot relayed to this phone lists; none before its first."""
        snapshot = self._snapshots.get(pairing_id)
        if snapshot is None:
            return set()
        try:
            frame = json.loads(snapshot.removeprefix(b"data: "))
            shown = {row["session_id"] for group in frame["groups"] if group["name"] == "AGENTS"
                     for row in group["rows"]}
            if not all(isinstance(session, str) for session in shown):
                raise ValueError("a session id that is not a string")
            return shown
        except (ValueError, KeyError, TypeError):
            # The daemon's frame, read across a process boundary: one of another shape names no session.
            self.link.log(f"phone photo: the last snapshot relayed to {pairing_id} lists no AGENTS sessions")
            return set()

    async def _photo(self, connection, head, body, asker):
        """One photo, checked, kept and typed: the steps of the spec's decision 3 from the session on, each refusal
        answered to the phone. The file's fate follows one rule: until /type-photo is sent, any end, a cancellation
        included, deletes it; once sent, only a refusal the daemon answered does."""
        writer = connection.writer
        target = photo_session(head.target)
        if target is None:
            refusal = self._error(400, "malformed session")
        elif target.session not in self._agent_sessions_shown(asker.pairing_id):
            refusal = self._error(404, "no such session")
        elif (words := await asyncio.to_thread(phone_photo.check_jpeg, body)) is not None:
            refusal = self._error(422, words)
        # With no await between this check and the count, as a forward's.
        elif self._forwarding[asker.pairing_id] >= PHONE_FORWARD_LIMIT:
            refusal = self._error(503, "too many requests from this phone")
        else:
            self._forwarding[asker.pairing_id] += 1
            if target.words is not None:
                # The upload ends with the reply. A deferred submit keeps its pairing's
                # lease and forward place until the daemon finishes or access ends.
                ready = asyncio.get_running_loop().create_future()
                forward = self.access.dispatch(asker, self._keep_and_type(
                    target.session, body, asker, target.parts, target.words, ready))
                forward.add_done_callback(lambda ended: self._forward_ended(ended, asker.pairing_id))
                await asyncio.wait({ready, forward}, return_when=asyncio.FIRST_COMPLETED)
                status, answer = ready.result() if ready.done() else forward.result()
                await self._answered(self._reply(writer, status, answer))
                return
            try:
                status, answer = await self._keep_and_type(target.session, body, asker, target.parts)
                if target.parts == phone_photo.SHOT_PARTS:
                    name = json.loads(answer).get("photo")
                    if name and any(p.pairing_id == asker.pairing_id for p in self.access.pairings()):
                        self._shots.setdefault(asker.pairing_id, collections.deque(maxlen=16)).append(name)
            finally:
                self._forwarding[asker.pairing_id] -= 1
                if not self._forwarding[asker.pairing_id]:
                    del self._forwarding[asker.pairing_id]
            await self._answered(self._reply(writer, status, answer))
            return
        await self._answered(self._reply(writer, refusal.status, refusal.body))

    async def _keep_and_type(self, session, body, asker, parts, words=None, ready=None) -> tuple[int, bytes]:
        """Writes the photo into the folder and has the daemon type its path into `session` -> the phone's answer,
        (status, body). The folder's work runs on PHOTO_FOLDER_WORKER; a cancellation while it writes leaves the write
        to end there, and the file it made is deleted then."""
        if not asker.admits():
            return self._words(503, "phone access changed")
        size = len(body)
        work = PHOTO_FOLDER_WORKER.submit(keep_photo, body, parts)
        del body
        try:
            kept = await asyncio.wrap_future(work)
        except asyncio.CancelledError:
            work.add_done_callback(self._dropped_once_written(asyncio.get_running_loop(), parts))
            raise
        say_strangers(kept.strangers, self.link.log, parts)
        if kept.why == "unsafe":
            self.link.log(f"phone photo refused: the photo folder is not safe to write: {kept.error}")
            return self._words(500, "the Mac's photo folder is not safe to write")
        if kept.why == "full":
            return self._words(507, "the Mac's photo folder is full")
        if kept.why == "unwritten":
            self.link.log(f"phone photo not written: {kept.error}")
            if kept.error.errno == errno.ENOSPC:
                return self._words(507, "the Mac's disk is full")
            return self._words(500, "the photo could not be written")
        name = kept.name
        shot = name if parts == phone_photo.SHOT_PARTS else None
        sent = False
        try:
            self.link.log(f"phone photo {name}: {size} bytes for {session[:8]}")
            if not asker.admits():
                await self._drop(name, parts)
                return self._words(503, "phone access changed")
            async with self.link.lease(asker) as lease:
                if not isinstance(lease, phone_gateway.LeaseClient):
                    await self._drop(name, parts)
                    return self._unanswered(lease, asker)
                sent = True
                fields = {"session_id": session, "photo": name}
                target = "/type-photo"
                if words is not None:
                    target += "?" + urlencode({"pairing": asker.pairing_id})
                    fields["send"] = True
                    if words:
                        fields["words"] = words
                if shot:
                    fields["kind"] = "shot"
                request = json.dumps(fields).encode()
                try:
                    reply = await asyncio.wait_for(lease.send("POST", target, "application/json", request),
                                                   PHOTO_TYPE_SECONDS)
                except asyncio.TimeoutError:
                    self.link.log(f"phone photo {name}: no answer from the daemon within {PHOTO_TYPE_SECONDS} s; "
                                  "kept for the sweep")
                    return self._words(504, "the panel did not answer", shot)
                if isinstance(reply, phone_gateway.LeaseEnded):
                    self.link.log(f"phone photo {name}: the lease ended before the daemon answered; kept for the "
                                  "sweep")
                    return self._unanswered(reply, asker, shot)
                answer = await self._typed_answer(name, reply, parts, words is not None)
                if ready is not None and answer[0] == 200 and json.loads(answer[1])["sent"] == "turn end":
                    ready.set_result(answer)
                    await lease.done()
                return answer
        except BaseException:
            if not sent:
                self._drop_later(name, asyncio.get_running_loop(), parts)
            raise

    async def _drop(self, name, parts):
        """Deletes a photo on PHOTO_FOLDER_WORKER and waits for it. The delete outlives a cancellation of the upload
        that waits, since it is queued on the worker whatever ends the upload; a folder that cannot be opened is
        logged and leaves the photo for the sweep, so the phone still gets its answer."""
        work = self._drop_later(name, asyncio.get_running_loop(), parts)
        try:
            await asyncio.shield(asyncio.wrap_future(work))
        except (phone_photo.FolderUnsafe, OSError):
            pass  # _drop_later's callback logged it, before this await returns.

    def _dropped_once_written(self, loop, parts):
        """A done-callback for keep_photo's job that an upload's cancellation left running: the photo it wrote, if
        it wrote one, is deleted."""
        def written(work):
            if not work.cancelled() and work.exception() is None and work.result().name is not None:
                self._drop_later(work.result().name, loop, parts)
        return written

    def _drop_later(self, name, loop, parts) -> concurrent.futures.Future:
        """Deletes a photo on PHOTO_FOLDER_WORKER without waiting, from any thread -> the delete's job; a failure is
        logged on `loop`."""
        def dropped(work):
            if work.exception() is not None:
                loop.call_soon_threadsafe(self.link.log, f"phone photo {name} not deleted: {work.exception()}")
        work = PHOTO_FOLDER_WORKER.submit(drop_photo, name, parts)
        work.add_done_callback(dropped)
        return work

    def _words(self, status, reason, shot=None) -> tuple[int, bytes]:
        if shot:
            return status, json.dumps({"error": reason, "photo": shot}, separators=(",", ":")).encode()
        return status, self._error(status, reason).body

    def _unanswered(self, why, asker, shot=None) -> tuple[int, bytes]:
        """_unforwarded's choice of words, as an answer rather than a write."""
        if isinstance(why, phone_gateway.NotAdmitted) or (isinstance(why, phone_gateway.LeaseEnded) and not asker.admits()):
            return self._words(503, "phone access changed", shot)
        if isinstance(why, phone_gateway.NoDaemon):
            return self._words(503, "the panel is not running")
        assert isinstance(why, phone_gateway.LeaseEnded), why
        return self._words(503, "the panel stopped answering", shot)

    async def _typed_answer(self, name, reply, parts, sending=False) -> tuple[int, bytes]:
        """The daemon's answer to /type-photo -> the phone's. Typed only on the requested shape; a refusal
        the daemon answered, which it gives only when the pane holds no path, deletes the file; its 504, a stroke
        iTerm2 did not answer, which may be in the prompt, keeps it, and so does anything else."""
        try:
            said = json.loads(reply.body) if reply.content_type == "application/json" else None
        except (ValueError, UnicodeError, RecursionError):
            said = None
        shot = name if parts == phone_photo.SHOT_PARTS else None
        if (sending and reply.status == 200 and isinstance(said, dict)
                and said.get("typed") is False and said == {"typed": False, "sent": "turn end"}):
            return 200, b'{"ok":true,"sent":"turn end"}'
        if reply.status == 200 and isinstance(said, dict) and said.get("typed") is True:
            del said["typed"]
            if not sending and not said:
                if shot:
                    return 200, json.dumps({"ok": True, "photo": shot}, separators=(",", ":")).encode()
                return 200, b'{"ok":true}'
            if sending and (said in ({"sent": "now"}, {"sent": "turn end"})
                            or (set(said) == {"sent", "reason"} and said["sent"] == "no"
                                and isinstance(said["reason"], str))):
                return 200, json.dumps({"ok": True, **said}, separators=(",", ":")).encode()
        words = said["error"] if isinstance(said, dict) and set(said) == {"error"} and isinstance(said["error"], str) \
            else None
        if reply.status == 504 and words is not None:
            detail = "timed out" if sending else f"says {words}"
            self.link.log(f"phone photo {name}: the daemon {detail}; kept for the sweep")
            return self._words(504, "the panel did not answer", shot)
        # An unfamiliar status cannot tell the phone that the shot's path stayed out of the pane.
        refused = reply.status in (400, 404, 409, 500, 503) if shot else reply.status >= 400
        if refused and words is not None:
            await self._drop(name, parts)
            return self._words(reply.status, words)
        self.link.log(f"phone photo {name}: the daemon's answer was not one /type-photo gives "
                      f"({reply.status}, {reply.content_type}); kept for the sweep")
        return self._words(503, "the panel stopped answering", shot)

    def _forward_ended(self, forward, pairing_id):
        """Frees the phone's place however its forward ended, and reports a forward that failed."""
        self._forwarding[pairing_id] -= 1
        if not self._forwarding[pairing_id]:
            del self._forwarding[pairing_id]
        if not forward.cancelled() and forward.exception() is not None:
            asyncio.get_running_loop().call_exception_handler({
                "message": "phone forward failed", "exception": forward.exception(), "task": forward})

    async def _answered(self, writing) -> None:
        """Awaits a write of a forwarded request's answer. A phone that is no longer there to read it is logged,
        and the forward goes on: the lease lasts as long as the daemon's work, whoever is left to hear of it."""
        try:
            await writing
        # Any OSError: a lost phone shows as a reset, a broken pipe, a TLS error, a timeout or an unreachable host.
        except OSError as error:
            self.link.log(f"phone answer not written: {error!r}")

    async def _forward(self, connection, head, body, asker, shot=None):
        """One admitted panel request, on a lease of its own: the daemon's reply goes to the phone as it came,
        and the lease is held until the daemon has ended everything it ran under it. Runs as a task of its own
        under the phone's pairing, so it outlives the phone's connection."""
        if asker.voice_sha256 is not None:
            method, target = head.method, "/waiting"
            content_type, seconds = "application/json", PHONE_FORWARD_SECONDS
        elif asker.answer_sha256 is not None:
            method, target = "POST", "/notice-answer?" + urlencode({"pairing": asker.pairing_id})
            content_type, seconds = "application/json", PHONE_FORWARD_SECONDS
        elif shot is not None:
            method, target, content_type = "POST", "/shot-reply", "application/json"
            session, name = shot
            body = json.dumps({"session_id": session, "photo": name}).encode()
            seconds = SHOT_REPLY_SECONDS
        else:
            method, target, content_type = head.method, head.target, None
            seconds = PHONE_FORWARD_SECONDS
        async with self.link.lease(asker) as lease:
            if not isinstance(lease, phone_gateway.LeaseClient):
                await self._answered(self._forward_failed(connection.writer, lease, asker, shot))
                return
            try:
                reply = await asyncio.wait_for(lease.send(method, target, content_type, body), seconds)
            except ValueError:
                refusal = self._error(400, "malformed target")
                await self._answered(self._reply(connection.writer, refusal.status, refusal.body))
                return
            except asyncio.TimeoutError:
                self.link.log(f"phone request not answered: no reply from the daemon within {seconds} s")
                refusal = self._error(504, "the panel did not answer")
                await self._answered(self._reply(connection.writer, refusal.status, refusal.body))
                return
            if isinstance(reply, phone_gateway.LeaseEnded):
                await self._answered(self._forward_failed(connection.writer, reply, asker, shot))
                return
            await self._answered(self._reply(connection.writer, reply.status, reply.body, reply.content_type))
            # The phone's connection ends with its answer; the lease, and this task under the phone's pairing,
            # last as long as the work the daemon still does for the request.
            connection.writer.close()
            # A TLS close waits for the peer's close_notify, which a phone can withhold for as long as the lease lasts.
            asyncio.get_running_loop().call_later(PHONE_CLOSE_SECONDS, connection.transport.abort)
            try:
                await asyncio.wait_for(lease.done(), PHONE_FORWARD_SECONDS)
            except asyncio.TimeoutError:
                self.link.log(f"phone lease ended: the daemon held it {PHONE_FORWARD_SECONDS} s past its reply")

    def _forward_failed(self, writer, why, asker, shot):
        if shot is not None:
            return self._reply(writer, *self._unanswered(why, asker))
        return self._unforwarded(writer, why, asker)

    async def _unforwarded(self, writer, why, asker):
        """Answers a phone whose request or stream got no reply from the daemon: 503, saying whether the phone
        lost its admission or the panel was not there to answer."""
        if isinstance(why, phone_gateway.NotAdmitted) or (isinstance(why, phone_gateway.LeaseEnded) and not asker.admits()):
            # In the daemon's own bytes for this refusal: whether its route or the lease's end answers a request
            # revoked in flight is a race, and the phone reads one answer either way.
            await self._reply(writer, 503, json.dumps({"error": "phone access changed"}).encode())
            return
        if isinstance(why, phone_gateway.NoDaemon):
            reason = "the panel is not running"
        else:
            assert isinstance(why, phone_gateway.LeaseEnded), why
            reason = "the panel stopped answering"
            self.link.log(f"phone request not answered: {why.reason}")
        refusal = self._error(503, reason)
        await self._reply(writer, refusal.status, refusal.body)

    async def _relay_live(self, connection, accept, asker):
        """A phone's /live stream, on a lease of its own. The phone's WebSocket ends here: its handshake, its
        pings and its close are answered here, and nothing of them goes to the daemon. The daemon's frames go
        to the phone whole, each in one write, so a pong lands only between two of them. The lease's end ends
        the phone's stream."""
        reader, writer = connection.reader, connection.writer
        async with self.link.live(asker) as live:
            if not isinstance(live, phone_gateway.LiveClient):
                await self._unforwarded(writer, live, asker)
                return
            try:
                frames = await asyncio.wait_for(live.open(), PHONE_FORWARD_SECONDS)
            except asyncio.TimeoutError:
                self.link.log(f"phone live stream not opened: no answer from the daemon within {PHONE_FORWARD_SECONDS} s")
                refusal = self._error(504, "the panel did not answer")
                await self._reply(writer, refusal.status, refusal.body)
                return
            if isinstance(frames, phone_gateway.Reply):
                await self._reply(writer, frames.status, frames.body, frames.content_type)
                return
            if isinstance(frames, phone_gateway.LeaseEnded):
                await self._unforwarded(writer, frames, asker)
                return
            writer.write(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\n"
                         b"Connection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: " + accept + b"\r\n" + phone.RESPONSE_HEADERS + b"\r\n")
            addresses = self._addresses_message()
            if addresses is not None:
                writer.write(live_message(addresses))
            listening = asyncio.ensure_future(self._listen(reader, writer))
            relaying = asyncio.ensure_future(self._relay_frames(frames, writer, asker.pairing_id))
            try:
                await asyncio.wait({listening, relaying}, return_when=asyncio.FIRST_COMPLETED)
                # The daemon's own close frame was relayed when the lease ended the stream; a phone that closed,
                # or a daemon that went without one, gets the gateway's.
                if not (relaying.done() and not relaying.cancelled() and relaying.exception() is None
                        and relaying.result()):
                    writer.write(live_message(b"", LIVE_CLOSE))
                    await writer.drain()
            except OSError:
                pass  # The phone is gone, whichever way its connection was lost.
            finally:
                listening.cancel()
                relaying.cancel()
                await asyncio.gather(listening, relaying, return_exceptions=True)

    def _addresses_message(self) -> bytes | None:
        """The /live stream's first message, the event the app saves this Mac's current addresses from, ahead of the
        daemon's frames; None when there is none to send."""
        if self.live_addresses is None:
            return None
        try:
            fields = self.live_addresses()
        except Exception as error:  # noqa: BLE001 -- the stream goes on without it, and the phone keeps what it saved
            self.link.log(f"phone live stream carried no addresses: {error!r}")
            return None
        if fields is None:
            return None
        return b"event: addresses\ndata: " + json.dumps(fields).encode() + b"\n\n"

    async def _relay_frames(self, frames, writer, pairing_id) -> bool:
        """Writes the daemon's frames to the phone until the lease ends -> whether a close frame was among
        them. Each snapshot is kept as the phone's last, before it is written."""
        try:
            async for opcode, payload in frames:
                # A snapshot is a bare data event (http_wire.sse_frame); the heartbeat is a named one.
                if opcode == LIVE_TEXT and payload.startswith(b"data: "):
                    self._snapshots[pairing_id] = payload
                writer.write(live_message(payload, opcode))
                await writer.drain()
                if opcode == LIVE_CLOSE:
                    return True
        except ValueError as error:
            self.link.log(f"phone live stream ended: {error}")
        except OSError:
            pass  # The phone is gone, whichever way its connection was lost.
        return False

    def _panes_shown(self, pairing_id) -> dict:
        """The tmux panes the last snapshot relayed to this phone lists -> the socket of each one's server; none
        before its first."""
        snapshot = self._snapshots.get(pairing_id)
        if snapshot is None:
            return {}
        try:
            frame = json.loads(snapshot.removeprefix(b"data: "))
            shown = {}
            for row in (row for group in frame["groups"] for row in group["rows"] if "tmux_pane" in row):
                socket = row["tmux_socket"]
                if not phone_terminal.is_socket_path(socket) or shown.setdefault(row["tmux_pane"], socket) != socket:
                    raise ValueError(f"pane {row['tmux_pane']!r} has the socket {socket!r}")
            return shown
        except (ValueError, KeyError, TypeError):
            # The daemon's frame, read across a process boundary: one of another shape names no pane to open.
            self.link.log(f"phone terminal: the last snapshot relayed to {pairing_id} lists no panes: it is not "
                          "a list of groups of rows, each pane on one absolute socket")
            return {}

    async def _open_terminal(self, writer, body, asker):
        """POST /term: a terminal on a pane the last snapshot relayed to this phone lists, held under the phone's
        pairing -> its id. Its tmux client starts only when its socket opens."""
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            payload = None
        if not isinstance(payload, dict) or set(payload) != {"pane"}:
            refusal = self._error(400, "malformed body")
        elif not isinstance(payload["pane"], str) or not phone_terminal.PANE_ID.fullmatch(payload["pane"]):
            refusal = self._error(400, "malformed pane")
        elif (socket := self._panes_shown(asker.pairing_id).get(payload["pane"])) is None:
            refusal = self._error(404, "no such pane")
        elif self.terminals is None:
            refusal = self._error(503, "tmux not found")
        # The side-effect check, at the creation itself.
        elif not asker.admits():
            refusal = self._error(503, "phone access changed")
        else:
            terminal = self.terminals.create(asker.pairing_id, payload["pane"], socket)
            if isinstance(terminal, phone_terminal.Terminal):
                # With no await since the creation: Forget and a suspension cancel what a pairing holds.
                hold = asyncio.ensure_future(self._hold_terminal(terminal))
                hold.add_done_callback(lambda ended: self._hold_ended(terminal, ended))
                self.access.hold(hold, asker.pairing_id)
                await self._reply(writer, 200, json.dumps({"id": terminal.id}, separators=(",", ":")).encode())
                return
            assert terminal == phone_terminal.Refused("limit"), terminal
            refusal = self._error(409, "this phone already has four terminals")
        await self._reply(writer, refusal.status, refusal.body)

    @staticmethod
    def _hold_ended(terminal, hold):
        """A revocation queued in the loop turn that made the hold cancels it before its first step, where its except
        never runs: the terminal, which no socket can have attached yet, ends here."""
        if hold.cancelled():
            # After the except's own end this one finds it already running and only waits on it.
            asyncio.ensure_future(terminal.end())

    @staticmethod
    async def _hold_terminal(terminal):
        """Runs under the terminal's pairing for as long as the terminal holds its place there, so a revocation,
        which cancels what the pairing holds, ends it whether or not its socket ever opened."""
        try:
            await terminal.wait_released()
        except asyncio.CancelledError:
            await terminal.end()
            raise

    async def _terminal_socket(self, connection, head, terminal_id, asker):
        """GET /term/<id>/ws: the WebSocket of a terminal this phone opened, which starts its tmux client."""
        accept = live_accept(head.head)
        terminal = None if self.terminals is None else self.terminals.get(terminal_id, asker.pairing_id)
        if accept is None:
            refusal = self._error(400, "not a WebSocket request")
        elif terminal is None:
            refusal = self._error(404, "no such terminal")
        else:
            try:
                attached = await terminal.attach()
            except OSError as error:
                self.link.log(f"phone terminal not started: {error!r}")
                attached = phone_terminal.Refused("start")
            if attached is None:
                await self._serve_terminal(connection, terminal, accept, asker.pairing_id)
                return
            refusal = {"attached": self._error(409, "this terminal is already open"),
                       "ended": self._error(404, "no such terminal"),
                       "start": self._error(503, "the terminal could not start")}[attached.reason]
        await self._reply(connection.writer, refusal.status, refusal.body)

    async def _serve_terminal(self, connection, terminal, accept, pairing_id):
        """An attached terminal's WebSocket until either side ends it: the PTY's output as binary messages, the
        phone's binary messages into the PTY and its text messages as resizes. Its end, however it comes, ends the
        tmux client, never the pane."""
        reader, writer = connection.reader, connection.writer
        try:
            writer.write(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\n"
                         b"Connection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: " + accept + b"\r\n" + phone.RESPONSE_HEADERS + b"\r\n")
            heard = asyncio.Event()
            heard.set()
            output = asyncio.ensure_future(self._terminal_output(terminal, writer))
            keys = asyncio.ensure_future(self._terminal_input(reader, writer, terminal, pairing_id, heard))
            pane = asyncio.ensure_future(self._pane_end(terminal))
            quiet = asyncio.ensure_future(self._phone_quiet(writer, heard))
            pumps = (output, keys, pane, quiet)
            try:
                await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for pump in pumps:
                    pump.cancel()
                await asyncio.gather(*pumps, return_exceptions=True)
            close = next(pump for pump in pumps if pump.done() and not pump.cancelled()).result()
            if close is not None:
                writer.write(close)
                # Bounded: a phone gone from the network never takes the close, and its tmux client ends below.
                await asyncio.wait_for(writer.drain(), PHONE_CLOSE_SECONDS)
        except asyncio.CancelledError:
            # A revocation ends the connection: a phone still reading hears why first. Off, a Reset and the stop
            # abort the connection with the ports before this runs, so the close reaches no phone.
            writer.write(live_close(1008, b"phone access changed"))
            raise
        except (OSError, asyncio.TimeoutError):
            pass  # The phone is gone, whichever way its connection was lost.
        finally:
            await terminal.end()

    @staticmethod
    async def _terminal_output(terminal, writer) -> bytes | None:
        """Writes the PTY's output to the phone, one binary message a read -> the close the attach's end sends, or
        None once the phone is gone."""
        while chunk := await terminal.read():
            try:
                writer.write(live_message(chunk, LIVE_BINARY))
                await writer.drain()
            except OSError:
                return None
        return live_close(1000, b"exited")

    @staticmethod
    async def _phone_quiet(writer, heard) -> bytes:
        """Pings the phone every TERMINAL_PING_SECONDS -> the close for a phone that sent nothing, its pong or any
        other message, in a whole period since the last ping: off the network, or asleep."""
        while True:
            await asyncio.sleep(TERMINAL_PING_SECONDS)
            if not heard.is_set():
                return live_close(1001, b"no answer")
            heard.clear()
            # Undrained, as a pong is: the close above ends a phone that never reads it.
            writer.write(live_message(b"", LIVE_PING))

    @staticmethod
    async def _pane_end(terminal) -> bytes:
        """Waits for the pane to end, or for another to be picked -> the close that says which."""
        return live_close(1000, PANE_LEFT[await terminal.keep_pane_alone()])

    async def _terminal_input(self, reader, writer, terminal, pairing_id, heard) -> bytes | None:
        """The phone's messages into the terminal until one ends it -> the close to answer with, or None once the
        phone is gone. Each message sets `heard`."""
        while True:
            try:
                opcode, payload = await read_live_frame(reader)
            except ValueError:
                return live_close(1008, b"message refused")
            except (asyncio.IncompleteReadError, OSError):
                return None
            heard.set()
            if opcode == LIVE_CLOSE:
                return live_message(b"", LIVE_CLOSE)
            if opcode == LIVE_PING:
                # Undrained: a pong is never longer than the ping it answers.
                writer.write(live_message(payload, LIVE_PONG))
                continue
            if opcode == LIVE_PONG:
                continue  # RFC 6455 §5.5.3: a pong may come unasked, as a heartbeat, and asks for no answer.
            if opcode not in (LIVE_BINARY, LIVE_TEXT):
                return live_close(1008, b"message refused")
            size = None if opcode == LIVE_BINARY else asked_size(payload)
            if opcode == LIVE_TEXT and size is None:
                return live_close(1008, b"not a resize")
            # The side-effect check, against phone access and this phone's pairing as they are now: another phone's
            # Forget moves the generation every phone shares and leaves this socket open, as it leaves this phone's
            # /live, while this phone's own Forget and a suspension have already ended it.
            if not self.access.admits(pairing_id, self.access.generation):
                return live_close(1008, b"phone access changed")
            try:
                if size is None:
                    await terminal.write(payload)
                elif terminal.resize(*size) is not None:
                    return live_close(1008, b"size out of range")
            except phone_terminal.NotRunning:
                return live_close(1000, b"exited")

    @staticmethod
    async def _listen(reader, writer):
        """Answers the phone's pings, and returns at its close or the end of its connection."""
        try:
            while True:
                opcode, payload = await read_live_frame(reader)
                if opcode == LIVE_CLOSE:
                    return
                if opcode == LIVE_PING:
                    # Undrained: a pong is never longer than the ping it answers.
                    writer.write(live_message(payload, LIVE_PONG))
        except (asyncio.IncompleteReadError, OSError, ValueError):
            return

    async def _pairing(self, connection, admission, body):
        if isinstance(admission, phone.PollRequest):
            connection.polling = True
            try:
                try:
                    result = await self.access.poll(admission)
                except asyncio.CancelledError:
                    if self._stopping or self.access.active:
                        raise
                    result = await self.access.poll(admission)
                if isinstance(result, phone_pairing.PollState):
                    await self._reply(connection.writer, 200, json.dumps({"state": result.state}, separators=(",", ":")).encode())
                else:
                    assert result is phone_pairing.PollRefusal.NOT_THIS_REQUEST, result
                    refusal = self._error(403, "not this request")
                    await self._reply(connection.writer, refusal.status, refusal.body)
            finally:
                connection.polling = False
            return
        assert isinstance(admission, phone.PairRequest), admission
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            payload = None
        if (not isinstance(payload, dict) or set(payload) != {"code", "secret", "certificate", "label"}
                or any(not isinstance(value, str) for value in payload.values())
                or re.fullmatch(r"[A-Za-z0-9_-]{22,128}", payload["secret"]) is None):
            refusal = self._error(400, "malformed body")
            await self._reply(connection.writer, refusal.status, refusal.body)
            return
        certificate = phone.check_certificate(payload["certificate"])
        label = phone.check_label(payload["label"])
        refusal = certificate if isinstance(certificate, phone.Refused) else label if isinstance(label, phone.Refused) else None
        if refusal is not None:
            self.access.failed_attempt(connection.source)
            await self._reply(connection.writer, refusal.status, refusal.body)
            return
        result = self.access.pair(payload["code"], payload["secret"], certificate, label, connection.source)
        if result is phone_pairing.PairRefusal.VOICE_CERTIFICATE:
            await self._reply(connection.writer, 409, b'{"error":"certificate already used","code":"certificate_used"}')
            return
        if isinstance(result, phone_pairing.PairOffer):
            if self._pending_deadline != result.pending:
                self._pending_deadline = result.pending
                self._expire_after(phone_pairing.PAIR_DEADLINE_SECONDS)
            await self._reply(connection.writer, 200, json.dumps({"pending": result.pending, "number": result.number},
                                                               separators=(",", ":")).encode())
            return
        status, reason = {
            phone_pairing.PairRefusal.ANSWER_CERTIFICATE: (409, "certificate already used"),
            phone_pairing.PairRefusal.NO_WINDOW: (403, "no pairing window"),
            phone_pairing.PairRefusal.WRONG_CODE: (403, "wrong code"),
            phone_pairing.PairRefusal.CODE_USED: (403, "code already used"),
            phone_pairing.PairRefusal.TOO_MANY_ATTEMPTS: (403, "too many failed attempts from this address"),
            phone_pairing.PairRefusal.STOPPING: (503, "phone access is stopping"),
        }[result]
        refusal = self._error(status, reason)
        await self._reply(connection.writer, refusal.status, refusal.body)

    @staticmethod
    def _error(status, reason):
        return phone.Refused(status, "application/json", json.dumps({"error": reason}, separators=(",", ":")).encode())

    async def _reply(self, writer, status, body, content_type="application/json"):
        writer.write(status_line(status)
                     + f"Content-Type: {content_type}\r\nContent-Length: {len(body)}\r\n".encode()
                     + phone.RESPONSE_HEADERS + b"Connection: close\r\n\r\n" + body)
        await writer.drain()

    async def _refuse(self, connection, head, refusal):
        # A body over the usual cap is left unread: a peer refused before admission never makes the gateway read a
        # photo's 3 MiB. The answer closes the connection either way.
        if isinstance(head.length, int) and head.length <= REQUEST_BODY_LIMIT:
            body = await read_body(connection.reader, head.length)
            if isinstance(body, RequestClosed):
                return
        connection.release_slot()
        await self._reply(connection.writer, refusal.status, refusal.body)

    async def stop(self):
        self._stopping = True
        if self._window_timer is not None:
            self._window_timer.cancel()
            self._window_timer = None
        try:
            if self._binding is not None:
                # A wait on the bind, never the bind's own end: one that a cancelled stop leaves lands and is let go. A
                # bind that raised fails the stop, which says the tear-down did not finish.
                await asyncio.wait({self._binding})
                if not self._binding.cancelled():
                    self._binding.result()
        finally:
            await self._unbind()
            if self.terminals is not None:
                await self.terminals.end_all()


def photo_ceiling(method, target):
    """The panel port's body ceiling: a photo's for POST /photo, the usual one for every other route."""
    if method == "POST" and urlsplit(target).path == "/photo":
        return phone_photo.MAX_BYTES
    return REQUEST_BODY_LIMIT


class PhotoTarget(NamedTuple):
    session: str
    parts: tuple[str, ...]
    words: str | None = None


def valid_session(session):
    return 1 <= len(session) <= 256 and session.isascii() and session.isprintable()


def shot_query(target) -> tuple[str, str] | None:
    """GET /shot takes exactly one session and one Mac-made photo name, in either order."""
    try:
        fields = dict(parse_qsl(urlsplit(target).query, keep_blank_values=True, strict_parsing=True, max_num_fields=2))
    except ValueError:
        return None
    if set(fields) != {"session", "photo"} or not valid_session(fields["session"]):
        return None
    if not phone_photo.NAME.fullmatch(fields["photo"]):
        return None
    return fields["session"], fields["photo"]


def photo_session(target) -> PhotoTarget | None:
    """None for a bad query. A target's words are None for typing only, "" for sending the photo alone."""
    try:
        query = urlsplit(target).query
        if re.search(r"%(?![0-9A-Fa-f]{2})", query):
            return None
        pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True,
                          errors="strict", max_num_fields=3)
    except ValueError:
        return None
    fields = dict(pairs)
    if len(fields) != len(pairs) or not valid_session(fields.get("session", "")):
        return None
    session = fields.pop("session")
    if not fields or fields == {"kind": "shot"}:
        return PhotoTarget(session, phone_photo.SHOT_PARTS if fields else phone_photo.FOLDER_PARTS)
    if fields.pop("send", None) != "1" or set(fields) - {"words"}:
        return None
    if "words" in fields and phone_photo.check_words(fields["words"]):
        return None
    return PhotoTarget(session, phone_photo.FOLDER_PARTS, fields.get("words", ""))


class Kept(NamedTuple):
    """What PHOTO_FOLDER_WORKER did with one photo: wrote it under `name`, or refused it for `why`: "unsafe" (the
    folder could not be opened or swept, `error` says why), "full" (it holds FOLDER_FILES photos, or would hold more
    than FOLDER_LIMIT bytes with this one) or "unwritten" (the write failed with `error`). `strangers` are the
    folder's entries that are not the Mac's photos, for the loop to log."""
    name: str | None = None
    why: str | None = None
    error: BaseException | None = None
    strangers: tuple = ()


def keep_photo(body, parts=phone_photo.FOLDER_PARTS) -> Kept:
    """On PHOTO_FOLDER_WORKER: the folder opened and swept, the photo counted against its limits, then written, all
    in one job, so no other upload's write comes between this count and this write."""
    with contextlib.ExitStack() as held:
        try:
            folder = held.enter_context(phone_photo.PhotoFolder(parts=parts))
            kept, photos, strangers = phone_photo.sweep(folder)
        except (phone_photo.FolderUnsafe, OSError) as error:
            return Kept(why="unsafe", error=error)
        if photos >= phone_photo.FOLDER_FILES or kept + len(body) > phone_photo.FOLDER_LIMIT:
            return Kept(why="full", strangers=strangers)
        try:
            return Kept(name=phone_photo.write_photo(folder, body), strangers=strangers)
        except OSError as error:
            return Kept(why="unwritten", error=error, strangers=strangers)


def drop_photo(name, parts=phone_photo.FOLDER_PARTS):
    """On PHOTO_FOLDER_WORKER: deletes a photo the gateway wrote; one gone, or a folder gone, is nothing to delete."""
    try:
        with phone_photo.PhotoFolder(make=False, parts=parts) as folder:
            phone_photo.delete_photo(folder, name)
    except FileNotFoundError:
        pass


def sweep_folder(parts=phone_photo.FOLDER_PARTS) -> tuple:
    """On PHOTO_FOLDER_WORKER: one sweep of the folder -> the entries that are not the Mac's photos; an absent folder
    is nothing to sweep."""
    try:
        with phone_photo.PhotoFolder(make=False, parts=parts) as folder:
            return phone_photo.sweep(folder)[2]
    except FileNotFoundError:
        return ()


async def on_folder_worker(job, *args):
    """job(*args) on PHOTO_FOLDER_WORKER, after every job sent there before it -> its result."""
    return await asyncio.wrap_future(PHOTO_FOLDER_WORKER.submit(job, *args))


def say_strangers(strangers, log, parts):
    """Logs each entry of the folder that is not the Mac's photo, once while the process runs."""
    for name in strangers:
        if (parts, name) not in _said_strangers:
            _said_strangers.add((parts, name))
            kind = "shot" if parts == phone_photo.SHOT_PARTS else "photo"
            log(f"phone {kind} folder: left {name!r}, which is not one of the Mac's photos")


async def photo_sweeps(log, stop: asyncio.Event):
    """Sweeps both folders at once and every PHOTO_SWEEP_SECONDS until `stop`, whatever phone access says, since
    launchd keeps the gateway running. A folder that cannot be opened is logged, and the next sweep tries again."""
    while True:
        for parts in (phone_photo.FOLDER_PARTS, phone_photo.SHOT_PARTS):
            try:
                say_strangers(await on_folder_worker(sweep_folder, parts), log, parts)
            except (phone_photo.FolderUnsafe, OSError) as why:
                kind = "shot" if parts == phone_photo.SHOT_PARTS else "photo"
                log(f"phone {kind} folder not swept: {why}")
        try:
            await asyncio.wait_for(stop.wait(), PHOTO_SWEEP_SECONDS)
            return
        except asyncio.TimeoutError:
            pass


def asked_size(payload: bytes) -> tuple | None:
    """A terminal's text message -> the (cols, rows) of `{"resize": [cols, rows]}`, its values as sent, or None for
    any other message."""
    try:
        message = json.loads(payload)
    except (ValueError, UnicodeError, RecursionError):
        return None
    if (not isinstance(message, dict) or set(message) != {"resize"} or not isinstance(message["resize"], list)
            or len(message["resize"]) != 2):
        return None
    return tuple(message["resize"])


def tailscale_binary():
    """Find Tailscale on PATH, in the app bundle or under Homebrew, in that order."""
    found = shutil.which("tailscale")
    if found:
        return Path(found)
    for path in TAILSCALE_PATHS:
        if os.access(path, os.X_OK):
            return path
    return None
