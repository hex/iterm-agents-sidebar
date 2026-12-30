# ABOUTME: Phone access as the gateway runs it: follows the phone_access setting in the settings file, keeps in step
# ABOUTME: with the tailnet and the local network, owns the records lock, identity, ports and the Settings row, and
# ABOUTME: answers the page's phone routes.
import asyncio
import base64
import json
import threading
import time
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

import phone_gateway
import phone_identity
import phone_network
import phone_pairing
import phone_ports
from phone_push_records import PushRecords, read_json
from phone_push_sender import Sender
import phone_qr
import phone_records
import phone_tailnet
from phone_voice_records import VoiceRecords
import phone_watch
from phone_ports import PhonePorts, PortsRefused

#: Phone access's state on disk, owned by the one gateway that holds the lock.
PHONE_LOCK_FILE = Path.home() / ".config" / "agents-sidebar" / "phones.lock"
PHONE_RECORDS_FILE = Path.home() / ".config" / "agents-sidebar" / "phones.json"
PHONE_IDENTITY_FOLDER = Path.home() / ".config" / "agents-sidebar" / "phone-identity"
#: How often the address watch reads the tailnet.
PHONE_WATCH_SECONDS = 30
#: How often the address watch reads the local network, and the networks turned on in the settings file.
PHONE_LOCAL_SECONDS = 10


class PhoneStatus(str, Enum):
    """What the Settings row says of phone access; the value is the wire string."""
    OFF = "off"
    CHECKING = "checking"
    #: Neither a local network the owner turned on nor Tailscale gives an address; the network part says why.
    NO_ADDRESS = "no_address"
    PORT_HELD = "port_held"
    IDENTITY_UNREADABLE = "identity_unreadable"
    BIND_FAILED = "bind_failed"
    LOCK_HELD = "lock_held"
    RECORDS_UNREADABLE = "records_unreadable"
    SUSPENDED = "suspended"
    READY = "ready"


@dataclass(frozen=True)
class SettingUnread:
    """The settings file could not say what a setting holds, phone_access or phone_networks; `reason` is the log's
    line."""
    reason: str


#: How long past phone_network.READ_SECONDS a read through scutil, of the local network or the hostname, is waited
#: on before it reads as one that did not end: its commands time out by then, unless one is stuck past its kill.
READ_GRACE_SECONDS = 1


def _start_read(read, name) -> asyncio.Future:
    """`read` in a daemon thread of its own, not asyncio.to_thread: the loop's end joins the default executor's
    threads, so a read stuck there would hold the gateway's stop. -> the future of its result, which nothing
    cancels."""
    loop = asyncio.get_running_loop()
    done = loop.create_future()

    def settle(result, error):
        if done.done():
            return
        if error is not None:
            done.set_exception(error)
        else:
            done.set_result(result)

    def run():
        result = error = None
        try:
            result = read()
        except Exception as raised:  # noqa: BLE001 -- handed to the caller awaiting it, which says why
            error = raised
        try:
            loop.call_soon_threadsafe(settle, result, error)
        except RuntimeError:
            pass  # The loop has closed: nothing waits for this read any more.

    threading.Thread(target=run, name=name, daemon=True).start()
    return done


class _NotEnded(Exception):
    """A _ThreadRead that has not ended READ_GRACE_SECONDS past phone_network.READ_SECONDS."""


class _ThreadRead:
    """One read through scutil at a time, each in a daemon thread of its own (_start_read), so one that hangs never
    has a second beside it."""

    def __init__(self, read, name):
        self._read = read
        self._name = name
        self._pending = None

    async def result(self):
        """The read under way when one has not ended, else a new one -> its result. Raises _NotEnded when it has not
        ended READ_GRACE_SECONDS past its own deadline, and the next caller waits on it again; and what it raised."""
        if self._pending is None or self._pending.done():
            self._pending = _start_read(self._read, self._name)
        pending = self._pending
        await asyncio.wait({pending}, timeout=phone_network.READ_SECONDS + READ_GRACE_SECONDS)
        if not pending.done():
            raise _NotEnded
        return pending.result()


def _stored_settings(path: Path) -> dict | SettingUnread | None:
    """The settings file's object; None when there is no file."""
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as error:
        return SettingUnread(f"{path} is unreadable: {error}")
    if not isinstance(stored, dict):
        return SettingUnread(f"{path} holds no settings object")
    return stored


def read_phone_networks(path: Path) -> tuple[phone_network.TurnedOn, ...] | SettingUnread:
    """The networks the owner turned on, as the settings file holds them under phone_networks. A file that is not
    there, or that has no such key, turned none on; one that cannot be read, or holds something else, is
    SettingUnread."""
    stored = _stored_settings(path)
    if stored is None or isinstance(stored, SettingUnread):
        return () if stored is None else stored
    entries = phone_network.turned_on_list(stored.get("phone_networks", []))
    if entries is None:
        return SettingUnread(f"{path} holds phone_networks as {stored['phone_networks']!r:.200}")
    return tuple(entries)


def read_phone_access(path: Path) -> bool | SettingUnread:
    """The phone_access setting as the settings file holds it. A file that is not there, or that has no such
    key, says Off, the setting's default; one that cannot be read, or holds something else, is SettingUnread."""
    stored = _stored_settings(path)
    if stored is None or isinstance(stored, SettingUnread):
        return False if stored is None else stored
    on = stored.get("phone_access", False)
    if not isinstance(on, bool):
        return SettingUnread(f"{path} holds phone_access as {on!r}")
    return on


class PhoneRuntime:
    """Phone access as the Settings row sees it: turned on and off by the setting, kept in step with the
    tailnet and the local network by the address watch, and reset on request. One mutex orders every change it
    makes, so a watch reading, an Off and a Reset never interleave. It holds the records lock from its start to its
    stop, Off included."""

    def __init__(self, link: phone_gateway.DaemonLink, log_fn, settings_path: Path, version: str,
                 panel_port=phone_ports.PANEL_PORT, pairing_port=phone_ports.PAIRING_PORT):
        #: The link to the daemon: every phone request is forwarded on it, and its presence says each change
        #: of the row.
        self.link = link
        self.log = log_fn
        #: The settings file, which the daemon alone writes; phone_access is read from it.
        self.settings_path = settings_path
        self.version = version
        self.panel_port = panel_port
        self.pairing_port = pairing_port
        #: Bumped on every change the row shows. The frame carries it, since frames also reach phones and
        #: the window's code must not.
        self.rev = 0
        self.lock = None
        self.identity = None
        self.reader = None
        self.access = None
        self.ports = None
        self.sender = Sender(PushRecords(PHONE_RECORDS_FILE.with_name("phone-push.json"), self.log), self.log)
        self.sender.enabled = self._can_send
        #: A kept session and the lock on its use outlive the ports, even across Off and On.
        self._tmux_servers = {}
        self._mutex = asyncio.Lock()
        self._wanted = False
        self._on = False
        self._stopping = False
        #: The status and its detail while no PhoneAccess is built, or one is with nothing listening.
        self._held = (PhoneStatus.OFF, None)
        self._watch = phone_watch.Watch()
        self._watch_task = None
        #: Address -> its panel port's refused bind, for each address the watch wants that does not listen.
        self._refusals = {}
        #: The watch's last reading, None until its first and while phone access is off.
        self._reading = None
        #: The last tailnet reading, and when it began (monotonic): the tailnet is read every PHONE_WATCH_SECONDS,
        #: the local network every PHONE_LOCAL_SECONDS.
        self._tailnet = None
        self._tailnet_at = None
        #: The local network's and the hostname's reads.
        self._local_read = _ThreadRead(lambda: phone_network.read_local_network(), "local network read")
        self._hostname_read = _ThreadRead(lambda: phone_network.read_local_hostname(), "local hostname read")
        #: The last hostname read's result, a QR draw's or the watch's, which a phone's /live names; None before one.
        self._hostname = None
        #: The watch's read of the hostname under way, which nothing waits on.
        self._hostname_refresh = None
        #: Why the last /live carried no addresses, so a cause is said once until an event goes again.
        self._live_unsaid = None
        #: Set to read again at once, as when the owner turned a network on or off.
        self._wake = asyncio.Event()
        #: Why phone_networks could not be read at the last reading, so it is said once.
        self._networks_unread = None
        #: The log's line for the last reading that raised, so it is said once until a reading lands.
        self._read_failure = None
        #: Set when the owner turns phone access on (/switch), and by a Reset: the next Open that binds opens the
        #: first pairing window when no phone is paired. A read of the setting at the start or at a /hello sets
        #: nothing.
        self._first_window = False
        #: ((code, local, hostname, tailnet), qr) for the window shown, the hostname as read for its draw (None without
        #: a local address), and the code a draw is under way for.
        self._qr = None
        self._drawing = None
        self._applying = None
        self._resetting = None
        #: Pairing ids forgotten whose records write had not landed when their PhoneAccess ended: the next
        #: build of a PhoneAccess drops them from the records, so Off and On never undo a Forget.
        self._forgotten = set()
        #: When the unfinished Reset began (epoch seconds); None while none is. It outlives an Off: the
        #: next On finishes the Reset before anything binds, so phone access never comes back on the old key.
        self._reset_since = None
        self._shown = None

    def start(self):
        """Takes the records lock, which is held until the stop, and applies the setting as the file holds it.
        A lock that cannot be taken now is tried again by each On and each Reset, whose row and answer say so."""
        self._take_lock()
        self.reread()

    def reread(self):
        """Reads phone_access from the settings file and applies it, at the start and at each /hello: turned on
        this way, phone access opens no first window."""
        self.want(self._read_setting(), first_window=False)
        self._wake.set()

    def switched(self):
        """The owner changed phone_access or phone_networks on the Mac (/switch): reads them and applies them;
        turned on with no phone paired, the first pairing window opens."""
        self.want(self._read_setting())
        self._wake.set()

    def _read_setting(self) -> bool:
        """phone_access from the settings file; a file that cannot say reads as Off."""
        on = read_phone_access(self.settings_path)
        if isinstance(on, SettingUnread):
            self.log(f"phone access reads as off: {on.reason}")
            return False
        return on

    def state(self) -> phone_gateway.GatewayState:
        """What presence tells the daemon: this gateway's version, the row's revision, and the pairing request
        waiting on Allow or Deny, by its label and number only."""
        window = self.access.pairing_window() if self.access is not None else None
        request = window["request"] if window is not None else None
        pending = None
        if request is not None and request["state"] == phone_pairing.RequestState.PENDING.value:
            pending = phone_gateway.PendingPairing(request["label"], request["number"])
        return phone_gateway.GatewayState(self.version, self.rev, pending)

    def routes(self) -> dict:
        """The daemon's requests on gateway.sock: (method, path) -> (body) -> Reply,
        or a coroutine giving one."""
        return {("GET", "/phone"): lambda body: phone_gateway.json_reply(200, self._page_row()),
                ("POST", "/notice"): self._answer_notice,
                ("POST", "/phone/reset"): self._answer_reset,
                ("POST", "/phone/pair"): self._answer_pair,
                ("POST", "/phone/allow"): lambda body: self._answer_named(body, "pending", "allow"),
                ("POST", "/phone/deny"): lambda body: self._answer_named(body, "pending", "deny"),
                ("POST", "/phone/forget"): lambda body: self._answer_named(body, "pairing", "forget"),
                ("POST", "/phone/networks/on"): self._answer_network_on}

    def _can_send(self):
        return (self._wanted and self._on and not self._stopping and self._reset_since is None
                and self.access is not None and self.access.active)

    async def _answer_notice(self, body):
        try:
            notice = read_json(body)
        except (ValueError, RecursionError):
            return phone_gateway.json_reply(400, {"error": "invalid notice"})
        status, result = await self.sender.send(notice)
        self._check()
        return phone_gateway.json_reply(status, result)

    async def _answer_network_on(self, body):
        """Turn on: the daemon asks before it saves the network the row showed. The local network is read afresh
        for it, and anything but that same pair, or a watch that is not running, is 409; the row redraws."""
        try:
            pair = phone_network.parse_pair(json.loads(body))
        except (ValueError, UnicodeError, RecursionError):
            pair = None
        if pair is None:
            return phone_gateway.json_reply(400, {"error": "malformed body"})
        if self._stopping or not self._on or self._watch_task is None:
            return phone_gateway.json_reply(409, {"error": "phone access is not ready"})
        local = await self._read_local()
        if isinstance(local, phone_network.NoLocalNetwork):
            refusal = f"this Mac reads no local network now: {local.cause}"
        elif (local.hardware, local.router) != pair:
            refusal = "this Mac is on another network now"
        else:
            refusal = None
        if refusal is not None:
            # The row showed a network the Mac is no longer on: this read is the row's at once, and the watch
            # reads again to act on it.
            if self._on and self._reading is not None:
                self._reading = replace(self._reading, local=local)
                self._check()
            self._wake.set()
            return phone_gateway.json_reply(409, {"error": refusal})
        return phone_gateway.json_reply(200, {"ok": True})

    def _answer_reset(self, body):
        if not self.reset():
            return phone_gateway.json_reply(409, {"error": "phone access is not ready"})
        return phone_gateway.json_reply(200, {"ok": True})

    def _answer_pair(self, body):
        # A window opens only while its pairing port can follow it.
        if self.access is None or self.ports is None:
            return phone_gateway.json_reply(503, {"error": "phone access is not ready"})
        window = self.access.open_window()
        if window is None:
            return phone_gateway.json_reply(409, {"error": "phone access is not ready"})
        return phone_gateway.json_reply(200, window)

    def _answer_named(self, body, key, action):
        """Allow or Deny of the request, or Forget of the pairing, that the body names under `key`."""
        access = self.access
        if access is None:
            return phone_gateway.json_reply(503, {"error": "phone access is not ready"})
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError, RecursionError):
            return phone_gateway.json_reply(400, {"error": "malformed body"})
        if not isinstance(payload, dict) or not isinstance(payload.get(key), str):
            return phone_gateway.json_reply(400, {"error": "malformed body"})
        if getattr(access, action)(payload[key]):
            return phone_gateway.json_reply(200, {"ok": True})
        return phone_gateway.json_reply(409, {"error": "no such phone" if key == "pairing" else "no such request"})

    def _take_lock(self) -> phone_records.LockHeld | phone_records.LockFailed | None:
        """Takes the records lock unless this gateway holds it already -> None once it does, else why not."""
        if self.lock is not None:
            return None
        lock = phone_records.take_lock(PHONE_LOCK_FILE)
        if isinstance(lock, phone_records.HeldLock):
            self.lock = lock
            # At once, whatever the setting and Tailscale say: an earlier format's certificates leave the disk.
            replaced = phone_records.replace_earlier_format(self.lock, PHONE_RECORDS_FILE)
            if isinstance(replaced, phone_records.RecordsUnavailable):
                self.log(f"phone records not replaced: {replaced.reason}")
            self._said_dropped(replaced)
            return None
        return lock

    def _said_dropped(self, replaced):
        """Says that an earlier format's pairings were dropped, naming the file and the format it held."""
        if isinstance(replaced, phone_records.EarlierFormat):
            self.log(f"phone pairings dropped: {PHONE_RECORDS_FILE} held records format {replaced.version}")

    def want(self, on, first_window=True):
        """The setting says on or off; the switch gets there in the background. With `first_window`, as when
        the owner turns it on, the next Open opens the first pairing window if no phone is paired."""
        if self._stopping or on == self._wanted:
            return
        self._wanted = on
        if on:
            self._first_window = first_window
        if self._applying is None or self._applying.done():
            self._applying = asyncio.ensure_future(self._apply())

    def idle(self):
        """Whether no switch or Reset is under way."""
        return all(task is None or task.done() for task in (self._applying, self._resetting))

    async def _apply(self):
        try:
            async with self._mutex:
                while not self._stopping and self._wanted != self._on:
                    if self._wanted:
                        await self._turn_on()
                    else:
                        await self._turn_off()
                    self._check()
        except Exception as error:  # noqa: BLE001 -- said; the next change of the setting tries again
            self.log(f"phone access not switched: {error!r}")
            self._check()

    async def _turn_on(self):
        self._on = True
        self._held = (PhoneStatus.CHECKING, None)
        self._check()
        refused = self._take_lock()
        if isinstance(refused, phone_records.LockHeld):
            self._held = (PhoneStatus.LOCK_HELD, None)
            return
        if isinstance(refused, phone_records.LockFailed):
            self._hold((PhoneStatus.RECORDS_UNREADABLE, {"reason": refused.error}),
                       f"phone records lock not taken: {refused.error}")
            return
        if self._reset_since is not None:
            self._resetting = asyncio.ensure_future(self._reset())
        elif await self._open_identity():
            await self._build_access()
            self._start_watch()

    async def _turn_off(self):
        self._on = False
        self._held = (PhoneStatus.OFF, None)
        try:
            # Off holds the mutex, so a Reset under way is outside it: at its wait for the records, or
            # queued for the mutex. Its _reset_since stays, for the next On.
            if self._resetting is not None and not self._resetting.done():
                self._resetting.cancel()
                await asyncio.gather(self._resetting, return_exceptions=True)
            await self._stop_watch()
            await self._tear_down()
        finally:
            self.reader = None
            self.identity = None
            self._reading = None

    async def _open_identity(self, open_fn=phone_identity.open_identity):
        identity = await asyncio.to_thread(open_fn, self.lock, PHONE_IDENTITY_FOLDER)
        if isinstance(identity, phone_identity.IdentityUnreadable):
            self.identity = None
            self._held = (PhoneStatus.IDENTITY_UNREADABLE, {"reason": identity.reason})
            return False
        self.identity = identity
        return True

    def _hold(self, held, line):
        """Holds a status for while no PhoneAccess is built or nothing listens, saying why only when the status is
        new."""
        if held[0] is not self._held[0]:
            self.log(line)
        self._held = held

    def _start_watch(self):
        self._watch = phone_watch.Watch()
        self._reading = self._tailnet = self._tailnet_at = None
        # Its first reading is at once: a wake from before it started would only read a second time.
        self._wake.clear()
        self._watch_task = asyncio.ensure_future(self._watch_loop())

    async def _stop_watch(self):
        task, self._watch_task = self._watch_task, None
        refresh, self._hostname_refresh = self._hostname_refresh, None
        for running in (task, refresh):
            if running is not None:
                running.cancel()
                await asyncio.gather(running, return_exceptions=True)
        # A reading outlives no watch: Reset, Off and a failed identity all show none.
        self._reading = None
        self._hostname = None

    async def _watch_loop(self):
        """The address watch: one reading every PHONE_LOCAL_SECONDS, or at once when woken, and what it calls
        for. A tick that fails is said and the next one runs, so the watch ends only with the setting or the
        gateway."""
        while True:
            try:
                await self._tick()
            except Exception as error:  # noqa: BLE001 -- the watch outlives any one failed tick
                self.log(f"phone watch tick failed: {error!r}")
            # asyncio.wait, not wait_for: on Python 3.11 wait_for drops a cancel that lands as the wake is set,
            # and an Off would then wait on a watch that never ends.
            waking = asyncio.ensure_future(self._wake.wait())
            try:
                await asyncio.wait({waking}, timeout=PHONE_LOCAL_SECONDS)
            finally:
                waking.cancel()
            self._wake.clear()

    async def _read(self) -> phone_watch.Reading:
        """The local network and the networks turned on, read each time; the tailnet, once PHONE_WATCH_SECONDS
        have passed since its last reading began."""
        now = time.monotonic()
        if self._tailnet is None or now - self._tailnet_at >= PHONE_WATCH_SECONDS:
            # A read that raises leaves no reading to reuse, so the next tick reads again.
            self._tailnet = None
            self._tailnet = await self._read_tailnet()
            self._tailnet_at = now
        local = await self._read_local()
        if isinstance(local, phone_network.LocalNetwork):
            self._refresh_hostname()
        tailnet = self._tailnet
        # A hold keeps listeners and never opens them: with none at the held address (a watch just started, a
        # Tailscale that went missing meanwhile, a bind refused, listeners a failed reading closed), this reading
        # has no tailnet address.
        if isinstance(tailnet, phone_watch.HeldRead) and self._watch.bound.tailnet != tailnet.address:
            tailnet = phone_watch.FailedRead(phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE, tailnet.detail)
        return phone_watch.Reading(tailnet, local, self._read_networks())

    def _refresh_hostname(self):
        """Starts a read of the hostname for the next /live unless one is under way. The watch never waits on it, so
        a read that hangs in scutil holds no reading. It reads whether or not the reading's QR draw reads the hostname
        too: a QR whose local pairing bind was refused carries no local address and reads none, and a draw that does
        read shares the read under way (_ThreadRead) rather than starting a second."""
        if self._hostname_refresh is None or self._hostname_refresh.done():
            self._hostname_refresh = asyncio.ensure_future(self._read_hostname())

    async def _read_local(self) -> phone_network.LocalNetwork | phone_network.NoLocalNetwork:
        """The local network, from the read under way when one has not ended, else from a new one. A read that has
        not ended READ_GRACE_SECONDS past its own deadline reads as no local network, and the next caller waits on it
        again."""
        try:
            return await self._local_read.result()
        except _NotEnded:
            waited = phone_network.READ_SECONDS + READ_GRACE_SECONDS
            return phone_network.NoLocalNetwork(f"the local network read did not end within {waited} s")
        except Exception as error:  # noqa: BLE001 -- a read that raised finds no local network, and the row says why
            return phone_network.NoLocalNetwork(f"the local network read failed: {error!r}")

    async def _read_hostname(self) -> str | phone_network.NoHostname:
        """This Mac's .local hostname, read as _read_local reads the local network; kept as the one a /live names."""
        try:
            hostname = await self._hostname_read.result()
        except _NotEnded:
            waited = phone_network.READ_SECONDS + READ_GRACE_SECONDS
            hostname = phone_network.NoHostname(f"the hostname read did not end within {waited} s")
        except Exception as error:  # noqa: BLE001 -- a read that raised gives no hostname, and the row says why
            hostname = phone_network.NoHostname(f"the hostname read failed: {error!r}")
        self._hostname = hostname
        return hostname

    def _read_networks(self) -> tuple[phone_network.TurnedOn, ...]:
        """The networks turned on; none while the settings file cannot say, which is said once."""
        networks = read_phone_networks(self.settings_path)
        if isinstance(networks, SettingUnread):
            if networks.reason != self._networks_unread:
                self.log(f"no network reads as turned on for mobile access: {networks.reason}")
            self._networks_unread = networks.reason
            return ()
        self._networks_unread = None
        return networks

    async def _read_tailnet(self) -> phone_watch.TailnetReading:
        binary = phone_ports.tailscale_binary()
        if binary is None:
            return phone_watch.FailedRead(phone_tailnet.Unavailable.TAILSCALE_MISSING)
        if self.reader is None:
            self.reader = phone_tailnet.TailnetReader(binary)
        self.reader.binary = binary
        address = await self.reader.refresh()
        if address is None:
            failure = self.reader.failure()
            assert failure is not None, "a read that gave no address names why"
            return phone_watch.FailedRead(failure, self.reader.reason())
        held = self.reader.held()
        if held is not None:
            return phone_watch.HeldRead(address, held.since, held.reason)
        return phone_watch.GoodRead(address)

    async def _tick(self):
        try:
            reading = await self._read()
        except Exception as error:  # noqa: BLE001 -- a reading that raises gives no address; said once
            reading, failure = None, repr(error)
        async with self._mutex:
            if self._stopping or not self._on:
                return
            if reading is None:
                await self._lose_reading(failure)
                return
            self._read_failure = None
            self._reading = reading
            action = None
            try:
                # Records that could not be opened at the On are tried again at each reading, whatever the
                # addresses do; nothing binds until they open.
                if self.access is None and not await self._build_access():
                    return
                self._watch, actions = phone_watch.step(self._watch, reading)
                for action in actions:
                    if not await self._perform(action):
                        break
                # A reading that moved no address still re-applies the Bonjour record: one refused is tried again, and
                # one on another interface than this reading's moves to it.
                if not actions and self.ports is not None:
                    self.ports.advertise(self._advertised(reading.addresses()))
                # With no address to listen on, the row says so, and its network part says why for each; nothing is
                # suspended for it.
                if self.ports is None and not reading.addresses().listed():
                    self._held = (PhoneStatus.NO_ADDRESS, None)
            except Exception as error:  # noqa: BLE001 -- said; the next tick binds again
                doing = "reading" if action is None else type(action).__name__
                self.log(f"phone watch {doing} failed: {error!r}")
                self._watch = phone_watch.Watch()
                self._held = (PhoneStatus.CHECKING, None)
                # Only the listeners go: the PhoneAccess ends only with Off, a Reset or the stop.
                await self._close_ports()
            finally:
                self._check(reading=True)

    async def _lose_reading(self, failure: str):
        """A reading that raised: it gives no address, so every listener closes and the PhoneAccess stays, as for a
        reading with none; the row reads checking, naming the failure, until a reading lands, unless it already says
        the records cannot be read, which no reading changes. Said once until a reading lands."""
        if failure != self._read_failure:
            self.log(f"phone watch reading failed: {failure}")
        self._read_failure = failure
        self._reading = None
        self._watch = phone_watch.Watch()
        self._refusals = {}
        if self._held[0] is not PhoneStatus.RECORDS_UNREADABLE:
            self._held = (PhoneStatus.CHECKING, {"reason": failure})
        try:
            await self._close_ports()
        finally:
            self._check()

    async def _perform(self, action) -> bool:
        """Carries out one of the watch's actions -> whether the rest of this reading's actions follow."""
        if isinstance(action, phone_watch.Open):
            return await self._open(action.addresses)
        if isinstance(action, phone_watch.Listen):
            return await self._listen(action.addresses)
        if isinstance(action, phone_watch.Close):
            self._refusals = {}
            await self._close_ports()
            return True
        raise AssertionError(f"the watch asked for an unknown action: {action!r}")

    async def _open(self, addresses: phone_watch.Addresses) -> bool:
        """Binds the ports at each address for the PhoneAccess built at the On, which stays until Off, a Reset or
        the stop, whatever the addresses do: the ports alone follow them."""
        assert self.ports is None, "the watch opens the ports only while none are bound"
        access = self.access
        assert access is not None, "the watch opens the ports only once the PhoneAccess is built"
        ports = PhonePorts(self.link, access, self.identity, self.panel_port, self.pairing_port,
                           on_pairing_bound=self._check, live_addresses=self._live_addresses, on_advertised=self._check,
                           tmux_servers=self._tmux_servers)
        try:
            results = await ports.listen(addresses.listed(), self._advertised(addresses))
        except BaseException:
            # Not yet the runtime's: nothing else would ever unbind what it bound before the raise.
            await ports.stop()
            raise
        self._said_refusals(results, addresses)
        if not ports.listening() or self._stopping:
            await ports.stop()
            self._hold_refused()
            # The next reading opens again, and so tries the binds again.
            self._watch = phone_watch.Watch()
            return False
        self.ports = ports
        self._watch = phone_watch.Watch(self._listening(addresses))
        if self._first_window and not access.pairings():
            access.open_window()
        self._first_window = False
        return True

    async def _listen(self, addresses: phone_watch.Addresses) -> bool:
        """Moves the ports to these addresses: an address that goes loses its listeners and its connections, one that
        comes is bound, and the rest keep running. With none left listening, the ports close as at a Close."""
        self._said_refusals(await self.ports.listen(addresses.listed(), self._advertised(addresses)), addresses)
        if not self.ports.listening():
            await self._close_ports()
            self._hold_refused()
            self._watch = phone_watch.Watch()
            return False
        self._watch = phone_watch.Watch(self._listening(addresses))
        return True

    def _advertised(self, addresses: phone_watch.Addresses) -> tuple | None:
        """The local address and the interface of the turned-on network it is on, where the Bonjour record goes; None
        without a local address."""
        local = self._reading.local if self._reading is not None else None
        if addresses.local is None or not isinstance(local, phone_network.LocalNetwork):
            return None
        return addresses.local, local.interface

    def _listening(self, addresses: phone_watch.Addresses) -> phone_watch.Addresses:
        """Of these addresses, those whose panel port's bind has finished and holds: what the watch reads the next
        reading against, and what the row names as listening."""
        listening = self.ports.listening()
        return phone_watch.Addresses(addresses.local if addresses.local in listening else None,
                                     addresses.tailnet if addresses.tailnet in listening else None)

    def _live_addresses(self) -> dict[str, str] | None:
        """Where this Mac listens now, for the first message of a phone's /live (Settled questions, "The app's
        search"), as the QR names them: every address the last reading wants, the local one with the hostname read
        last, and no read of its own. The app saves the set in place of its own, so it goes only whole: None while
        nothing listens, while an address the reading wants is not listening yet or its bind was refused (a set
        without it would erase the address and hostname the phone saved), and while the hostname is unread or could
        not be read, which is said once."""
        if self.ports is None or self._reading is None:
            return None
        wanted = self._reading.addresses()
        if wanted.local is None and wanted.tailnet is None or self._listening(wanted) != wanted:
            return None
        hostname = None
        if wanted.local is not None:
            hostname = self._hostname
            if not isinstance(hostname, str):
                if isinstance(hostname, phone_network.NoHostname) and hostname.cause != self._live_unsaid:
                    self.log(f"phone live stream carried no addresses: this Mac's local hostname could not be read: "
                             f"{hostname.cause}")
                    self._live_unsaid = hostname.cause
                return None
        self._live_unsaid = None
        return phone_qr.address_fields(local=wanted.local, hostname=hostname, tailnet=wanted.tailnet)

    def _said_refusals(self, results, addresses: phone_watch.Addresses):
        """Keeps each address's refused bind for the row, and says one that is new or has new words; an address that
        bound, or that the watch no longer wants, drops its own."""
        for address, result in results.items():
            if isinstance(result, PortsRefused):
                if self._refusals.get(address) != result:
                    self.log(f"phone ports not bound: {result.reason}")
                self._refusals[address] = result
            else:
                self._refusals.pop(address, None)
        self._refusals = {address: refused for address, refused in self._refusals.items()
                          if address in addresses.listed()}

    def _refused_now(self) -> list[PortsRefused]:
        """The refused binds of the addresses the last reading wants, the local one first."""
        wanted = self._reading.addresses().listed() if self._reading is not None else ()
        return [self._refusals[address] for address in wanted if address in self._refusals]

    def _hold_refused(self):
        """With nothing listening, the row names the first refused bind, its port and its address."""
        refused = self._refused_now()
        if refused:
            self._held = self._refused(refused[0])

    async def _build_access(self) -> bool:
        """Opens the records and builds the PhoneAccess on them -> whether it is built; the row says why not."""
        forgotten = frozenset(self._forgotten)
        # A replacement that failed at the lock's taking is tried again here, and said once it lands.
        self._said_dropped(await asyncio.to_thread(phone_records.replace_earlier_format, self.lock, PHONE_RECORDS_FILE))
        opened = await asyncio.to_thread(phone_records.open_records, self.lock, PHONE_RECORDS_FILE, int(time.time()),
                                         forgotten)
        if isinstance(opened, phone_records.RecordsUnavailable):
            self._hold((PhoneStatus.RECORDS_UNREADABLE, {"reason": opened.reason}), f"phone records not opened: {opened.reason}")
            return False
        self._forgotten -= forgotten
        self.access = phone_pairing.PhoneAccess(opened, self.log, sender=self.sender)
        self.access.on_change(self._check)
        return True

    async def _close_ports(self):
        """Closes every address's ports and ends every connection made on them: the window's last address goes, so a
        window no phone has used closes with them. The PhoneAccess stays: its pairings, a request in the window
        until its deadline, and its records writes go on, and the row still forgets and decides."""
        ports, self.ports = self.ports, None
        self._qr = self._drawing = None
        if ports is not None:
            if self.access is not None:
                self.access.close_unused_window()
            await ports.stop()

    @staticmethod
    def _refused(bound):
        """A refused panel bind -> the status the row holds for it."""
        if bound.os_error is None:
            return PhoneStatus.PORT_HELD, {"port": bound.port, "address": str(bound.address)}
        return PhoneStatus.BIND_FAILED, {"port": bound.port, "address": str(bound.address), "reason": bound.os_error}

    async def _tear_down(self):
        """Ends the PhoneAccess and ports built: suspends, closes every address's ports, waits for the records
        writes, then closes. Both are one-way, so phone access comes back only as new ones. Each step runs
        whether or not one before it raised; when one did, the error goes on to the caller and the row
        holds suspended, stopping, since the stop did not finish."""
        access, ports = self.access, self.ports
        self._qr = self._drawing = None
        if access is None:
            return
        finished = False
        try:
            access.suspend(phone_pairing.SuspendCause.STOPPING)
            try:
                if ports is not None:
                    await ports.stop()
            finally:
                try:
                    await access.stop()
                finally:
                    self._forgotten |= access.unsaved_forgets()
                    await access.close()
            finished = True
        finally:
            self.access = self.ports = None
            if not finished:
                self._held = (PhoneStatus.SUSPENDED, {"cause": phone_pairing.SuspendCause.STOPPING.value})

    def reset(self) -> bool:
        """Reset this Mac's identity, begun in the background -> whether it began: only while phone access
        is on, nothing else is under way, and the lock is held or can be taken now."""
        if self._stopping or not self._on or not self.idle():
            return False
        if self._take_lock() is not None:
            return False
        self._reset_since = int(time.time())
        self._first_window = True
        self._resetting = asyncio.ensure_future(self._reset())
        return True

    async def _reset(self):
        """Removes every pairing, waiting for as many records writes as it takes to land, and only then
        replaces the key and certificate: phone access never comes back on the old key. The row reads
        suspended, resetting, until the new identity exists. The wait for the records holds no mutex, so
        an Off ends it at once and leaves the Reset for the next On."""
        try:
            async with self._mutex:
                if self._stopping or not self._on or self.lock is None:
                    return
                self._check()
                await self._stop_watch()
                # Nothing follows the networks while the records wait, so nothing listens: an address that goes
                # meanwhile keeps no port.
                self._refusals = {}
                await self._close_ports()
                access = self.access
                if access is not None:
                    # Bumps the generation, so an Allow whose write is in flight lands expired, not paired.
                    access.suspend(phone_pairing.SuspendCause.RESETTING)
                    for pairing in access.pairings():
                        access.forget(pairing.pairing_id)
            if access is not None:
                await access.settle()
                await access.saved()
            else:
                await self._empty_records()
            async with self._mutex:
                await self._tear_down()
                self._held = (PhoneStatus.CHECKING, None)
                opened = await self._open_identity(phone_identity.make_identity)
                self._reset_since = None
                if opened:
                    await self._build_access()
                    self._start_watch()
        except Exception as error:  # noqa: BLE001 -- said; the row shows where it stopped
            self.log(f"phone identity not reset: {error!r}")
            self._reset_since = None
            # A Reset that stopped before its tear-down leaves phone access built: the watch runs on for it.
            if self._on and not self._stopping and self.access is not None and self._watch_task is None:
                self._start_watch()
        finally:
            self._check()

    async def _empty_records(self):
        """With no PhoneAccess to forget through, writes the records empty itself, retrying until a write
        lands. A cancel lets the write under way finish, so it never runs after the lock has gone."""
        while True:
            writing = asyncio.ensure_future(asyncio.to_thread(phone_records.write_records, PHONE_RECORDS_FILE, []))
            try:
                result = await asyncio.shield(writing)
            except asyncio.CancelledError:
                await writing
                raise
            if isinstance(result, phone_records.Landed):
                self.sender.store.prune(set())
                VoiceRecords(PHONE_RECORDS_FILE.with_name("phone-voice.json"), self.log).reconcile({}, set())
                return
            self.log(f"phone records not saved: {result.error}")
            await asyncio.sleep(phone_pairing.RECORDS_RETRY_SECONDS)

    async def stop(self):
        """The gateway stops: a Reset still waiting on its records write ends, the watch ends, phone access is
        suspended, every address's ports close while the records writes queued so far are tried, and the records lock is
        let go last."""
        self._stopping = True
        if self._resetting is not None and not self._resetting.done():
            self._resetting.cancel()
            await asyncio.gather(self._resetting, return_exceptions=True)
        try:
            async with self._mutex:
                await self._stop_watch()
                parts = []
                if self.access is not None:
                    self.access.suspend(phone_pairing.SuspendCause.STOPPING)
                    parts.append(self.access.stop())
                if self.ports is not None:
                    parts.append(self.ports.stop())
                for result in await asyncio.gather(*parts, return_exceptions=True):
                    if isinstance(result, BaseException):
                        self.log(f"phone access not stopped cleanly: {result!r}")
        finally:
            if self.lock is not None:
                self.lock.release()
                self.lock = None

    def _status(self):
        if self._reset_since is not None and self._on and self.lock is not None:
            return PhoneStatus.SUSPENDED, {"cause": phone_pairing.SuspendCause.RESETTING.value, "since": self._reset_since}
        suspended = self.access.state()["suspended"] if self.access is not None else []
        if suspended:
            detail = {"cause": suspended[0].value}
            if suspended[0] is phone_pairing.SuspendCause.RECORDS_NOT_SAVED:
                detail["since"] = self.access.suspended_since(suspended[0])
            return PhoneStatus.SUSPENDED, detail
        if self.access is None or self.ports is None:
            return self._held
        return PhoneStatus.READY, None

    def network(self):
        """The Settings row's network object while the watch has read: the local network read (its router, this
        Mac's address there, and whether it is turned on) or why there is none, the tailnet address read or why
        there is none, the hold that address is kept under while Tailscale gives no answer (when it was read, and
        the unanswered read's words), the addresses that listen, each refused bind with its address, the networks turned on, and
        why they could not be read. None while off or while no watch has read."""
        reading = self._reading
        if reading is None or not self._on:
            return None
        local = reading.local
        found = isinstance(local, phone_network.LocalNetwork)
        tailnet = reading.addresses().tailnet
        listening = self._listening(reading.addresses()) if self.ports is not None else phone_watch.Addresses(None, None)
        refused = [*self._refused_now(), *(self.ports.pairing_refusals() if self.ports is not None else [])]
        return {"local": {"router": str(local.router), "hardware": local.hardware, "address": str(local.address),
                          "on": reading.local_on()} if found else None,
                "local_cause": None if found else local.cause,
                "tailnet": None if tailnet is None else str(tailnet),
                "tailnet_cause": self._tailnet_cause(reading.tailnet),
                "tailnet_held": ({"since": reading.tailnet.since, "reason": reading.tailnet.detail}
                                 if isinstance(reading.tailnet, phone_watch.HeldRead) else None),
                "listening": {"local": None if listening.local is None else str(listening.local),
                              "tailnet": None if listening.tailnet is None else str(listening.tailnet)},
                "refused": [{"address": str(bound.address), "port": bound.port, "reason": bound.os_error}
                            for bound in refused],
                "networks": [entry.wire() for entry in reading.networks],
                "networks_unread": self._networks_unread,
                "bonjour": self.ports.advertised() if self.ports is not None else None}

    @staticmethod
    def _tailnet_cause(tailnet: phone_watch.TailnetReading):
        """Why the tailnet gave no address, in that reading's own words, or None after a good read."""
        if not isinstance(tailnet, phone_watch.FailedRead):
            return None
        unreachable = tailnet.reason is phone_tailnet.Unavailable.TAILSCALE_UNREACHABLE
        return {"status": tailnet.reason.value, "detail": {"reason": tailnet.detail} if unreachable else None}

    def _page_row(self):
        return {**self.row(), "network": self.network(), "push": self.sender.row()}

    def row(self):
        """The Settings row's phone access object (the row contract): its status, and while ready, the
        window, how the last one ended and every paired phone. Any other status with phone access built (suspended,
        or nothing listening) carries every paired phone too, so Forget works and one that is retrying shows, and
        a request waiting on Allow or Deny."""
        status, detail = self._status()
        if status is not PhoneStatus.READY:
            if self.access is None:
                return {"status": status.value, "detail": detail, "window": None, "ended": None, "phones": []}
            # Built with nothing listening, or suspended: a request still waits on Allow or Deny here.
            window = self._window()
            if window is not None and window["request"] is None:
                window = None
            return {"status": status.value, "detail": detail, "window": window, "ended": None,
                    "phones": self.access.phones()}
        return {"status": status.value, "detail": None, "window": self._window(),
                "ended": self._ended(), "phones": self.access.phones()}

    def _ended(self):
        """How the last window ended: its pairing port's refused bind when that closed it, else the
        PhoneAccess's word for it."""
        refusal = self.ports.pairing_refusal
        if refusal is not None and self.access.pairing_window() is None:
            if refusal.os_error is None:
                return {"why": "port_held", "port": refusal.port, "address": str(refusal.address)}
            return {"why": "bind_failed", "port": refusal.port, "address": str(refusal.address), "reason": refusal.os_error}
        why = self.access.ended()
        return None if why is None else {"why": why}

    def _window(self):
        """The open window, once its QR is drawn; with a request, no QR, since its code pairs nothing more. A QR whose
        addresses all still have their pairing port bound stays while one for a new set of addresses is drawn."""
        window = self.access.pairing_window()
        if window is None:
            return None
        if window["request"] is not None:
            return {"qr": None, "closes_at": window["closes_at"], "request": window["request"]}
        if self.ports is None or self._qr is None:
            return None
        (code, local, _hostname, tailnet), qr = self._qr
        carried = [address for address in (local, tailnet) if address is not None]
        if code != window["code"] or not all(self.ports.pairing_at(address) for address in carried):
            return None
        return {"qr": qr, "closes_at": window["closes_at"], "request": None}

    def _check(self, reading=False):
        """Starts the open window's QR when it has none, and bumps rev when what the row shows changed. `reading`: a
        reading of the watch's calls, which also draws again as _draw says."""
        if self.access is not None and self.ports is not None:
            window = self.access.pairing_window()
            if window is not None and window["request"] is None:
                self._draw(window["code"], reading)
        shown = self._page_row()
        if shown["window"] is not None:
            # A wall-clock reading of a monotonic deadline moves by a second between reads.
            shown["window"] = {**shown["window"], "closes_at": None}
        if shown != self._shown:
            self._shown = shown
            self.rev += 1
            self.link.changed()

    def _qr_addresses(self):
        """The addresses the QR carries, (local, tailnet): each one whose pairing port is bound for this window, None
        in place of one that is not; None while neither is."""
        if self.ports is None or self._reading is None:
            return None
        addresses = self._reading.addresses()
        local, tailnet = (address if address is not None and self.ports.pairing_at(address) else None
                          for address in (addresses.local, addresses.tailnet))
        return None if local is None and tailnet is None else (local, tailnet)

    def _draw(self, code, reading=False):
        """Starts a draw of the window's QR unless one is under way or one is drawn for its addresses. At a reading of
        the watch, it also starts one for a QR left unmade, which is never kept past the next reading, and for one
        carrying a local address, whose hostname is read again in case it was renamed."""
        if code == self._drawing:
            return
        if self._qr is not None:
            (drawn, local, _hostname, tailnet), qr = self._qr
            if ((drawn, local, tailnet) == (code, *(self._qr_addresses() or ()))
                    and not (reading and ("unmade" in qr or local is not None))):
                return
        self._drawing = code
        asyncio.ensure_future(self._draw_qr(code, self.ports, self.identity))

    async def _draw_qr(self, code, ports, identity):
        """Draws one window's QR, off the loop, once the pairing-port binds under way have ended, with the addresses
        _qr_addresses gives then and, beside a local one, this Mac's .local hostname read at that moment: osascript
        takes a quarter second. A hostname that cannot be read draws no QR, and the row says why, once; a QR drawn
        before for the same addresses stays then. A draw that ends without an address lets the next check start
        another, as when the window opened while the panel port was binding and no pairing port was bound yet; one
        whose addresses changed meanwhile is drawn again at the check that ends it, the one that keeps the QR drawn
        before included."""
        try:
            await ports.pairing_settled()
            addresses = self._qr_addresses() if ports is self.ports else None
            if addresses is None:
                self._let_go(code)
                return
            local, tailnet = addresses
            hostname = None if local is None else await self._read_hostname()
            key = (code, local, hostname, tailnet)
            if self._qr is not None and "unmade" not in self._qr[1]:
                drawn = self._qr[0]
                if drawn == key or (isinstance(hostname, phone_network.NoHostname)
                                    and (drawn[0], drawn[1], drawn[3]) == (code, local, tailnet)):
                    self._let_go(code)
                    # A pairing bind that landed during the hostname read found this draw under way.
                    self._check()
                    return
            if isinstance(hostname, phone_network.NoHostname):
                image = phone_qr.QrUnmade(f"this Mac's local hostname could not be read: {hostname.cause}")
            else:
                text = phone_qr.pairing_string(local=local, hostname=hostname, tailnet=tailnet,
                                               panel_port=ports.panel_port, pairing_port=ports.pairing_port,
                                               key_sha256=identity.spki_sha256, code=code)
                image = await asyncio.to_thread(phone_qr.qr_png, text)
        except Exception as error:  # noqa: BLE001 -- the row shows no QR, and says why in the log
            self.log(f"phone pairing QR not drawn: {error!r}")
            self._let_go(code)
            return
        if isinstance(image, phone_qr.QrImage):
            qr = {"png": base64.b64encode(image.png).decode("ascii")}
        else:
            qr = {"unmade": image.reason}
            if self._qr is None or self._qr[1] != qr:
                self.log(f"phone pairing QR not drawn: {image.reason}")
        if self._drawing == code and self.ports is ports:
            self._qr = (key, qr)
            self._drawing = None
            self._check()

    def _let_go(self, code):
        if self._drawing == code:
            self._drawing = None
