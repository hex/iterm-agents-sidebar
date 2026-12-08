# ABOUTME: Advertises the phone gateway's panel port by Bonjour on one interface, through DNSServiceRegister in libSystem
# ABOUTME: via ctypes, so the record ends with the process; its socket is read on the asyncio loop.
import asyncio
import base64
import ctypes
import socket
import threading

#: The service the gateway registers and the app browses for (Settled questions, "The Bonjour service").
SERVICE_TYPE = "_agents-sidebar._tcp"
DOMAIN = "local."
#: kDNSServiceInterfaceIndexAny: every interface. The gateway never registers with it; it is what if_nametoindex gives
#: for a name it does not know.
INTERFACE_ANY = 0
#: kDNSServiceInterfaceIndexLocalOnly, (uint32_t)-1: this Mac alone, for the tests.
INTERFACE_LOCAL_ONLY = 0xFFFFFFFF
#: kDNSServiceFlagsAdd: a reply that carries it registered the name; one without it took the name back.
FLAGS_ADD = 0x2
#: The names of dns_sd.h's error codes the causes quote.
ERRORS = {-65537: "Unknown", -65538: "NoSuchName", -65539: "NoMemory", -65540: "BadParam", -65541: "BadReference",
          -65542: "BadState", -65543: "BadFlags", -65544: "Unsupported", -65545: "NotInitialized",
          -65547: "AlreadyRegistered", -65548: "NameConflict", -65549: "Invalid", -65550: "Firewall",
          -65551: "Incompatible", -65552: "BadInterfaceIndex", -65553: "Refused", -65554: "NoSuchRecord",
          -65555: "NoAuth", -65556: "NoSuchKey", -65562: "Transient", -65563: "ServiceNotRunning",
          -65568: "Timeout", -65569: "DefunctConnection", -65570: "PolicyDenied"}


def instance_name(key_sha256: bytes) -> str:
    """The instance name for this Mac's key: its SHA-256 in unpadded base64url, all 43 characters, as the QR's k."""
    return base64.urlsafe_b64encode(key_sha256).rstrip(b"=").decode("ascii")


def _named(code: int) -> str:
    name = ERRORS.get(code)
    return f"kDNSServiceErr_{name} ({code})" if name else f"error {code}"


class DnsSd:
    """The calls of dns_sd.h the gateway makes, bound from libSystem. A registration's handle holds its ref and the
    ctypes callback together, so the callback lives as long as the ref it was given to."""

    _REPLY = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int32, ctypes.c_char_p, ctypes.c_char_p,
                              ctypes.c_char_p, ctypes.c_void_p)

    class Handle:
        def __init__(self, ref, callback):
            self.ref = ref
            self.callback = callback

    def __init__(self):
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        lib.DNSServiceRegister.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.c_uint32,
                                           ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p,
                                           ctypes.c_uint16, ctypes.c_uint16, ctypes.c_void_p, self._REPLY,
                                           ctypes.c_void_p]
        lib.DNSServiceRegister.restype = ctypes.c_int32
        lib.DNSServiceRefSockFD.argtypes = [ctypes.c_void_p]
        lib.DNSServiceRefSockFD.restype = ctypes.c_int
        lib.DNSServiceProcessResult.argtypes = [ctypes.c_void_p]
        lib.DNSServiceProcessResult.restype = ctypes.c_int32
        lib.DNSServiceRefDeallocate.argtypes = [ctypes.c_void_p]
        lib.DNSServiceRefDeallocate.restype = None
        lib.if_nametoindex.argtypes = [ctypes.c_char_p]
        lib.if_nametoindex.restype = ctypes.c_uint
        self._lib = lib

    def if_nametoindex(self, interface: str) -> int:
        """The interface's index; 0 for a name the system does not know."""
        return self._lib.if_nametoindex(interface.encode())

    def register(self, interface_index: int, name: str, port: int, reply) -> "DnsSd.Handle | int":
        """DNSServiceRegister of SERVICE_TYPE in DOMAIN at `port` on one interface, renamed by mDNS on a conflict.
        `reply(flags, error, name)` runs inside process(). -> the handle, or the error code the call returned."""
        def replied(ref, flags, error, registered, kind, domain, context):
            reply(flags, error, registered.decode("utf-8", "replace") if registered else "")

        callback = self._REPLY(replied)
        ref = ctypes.c_void_p()
        # The port goes in network byte order, as dns_sd.h asks.
        error = self._lib.DNSServiceRegister(ctypes.byref(ref), 0, interface_index, name.encode(),
                                             SERVICE_TYPE.encode(), DOMAIN.encode(), None, socket.htons(port), 0, None,
                                             callback, None)
        if error:
            return error
        return self.Handle(ref, callback)

    def sock_fd(self, handle) -> int:
        return self._lib.DNSServiceRefSockFD(handle.ref)

    def process(self, handle) -> int:
        """DNSServiceProcessResult: reads the socket and runs the reply -> its own error code."""
        return self._lib.DNSServiceProcessResult(handle.ref)

    def deallocate(self, handle):
        self._lib.DNSServiceRefDeallocate(handle.ref)


#: The binding every advertisement uses unless it is given one; made at the first, so importing this loads nothing.
BACKEND = None


def backend():
    global BACKEND
    if BACKEND is None:
        BACKEND = DnsSd()
    return BACKEND


class SaidRefusal:
    """The cause last logged for one address's record, kept across the registrations tried there, so a refusal that
    lasts is logged once however often it is tried; a success there clears it, so the same refusal after it is logged
    again."""

    def __init__(self):
        self.cause = None


class Advertisement:
    """One registration of the service at `port` under `name` on one interface, from its call to its withdrawal.
    The call runs in a daemon thread of its own, so an mDNSResponder that does not answer holds no loop; its replies
    are read on the loop, only when its socket is readable. A refusal, at the call, in a reply or from
    DNSServiceProcessResult, after a first success too, ends the registration and is said once; a reply naming
    another instance than asked is a rename, said once. The ref is deallocated exactly once, whichever way it ends."""

    def __init__(self, name: str, port: int, interface_index: int | None, interface: str, dnssd=None, on_change=None,
                 log=None, said: SaidRefusal | None = None, shown: dict | None = None):
        """Says nothing until start(), so its holder keeps it before any change it reports: `interface_index` None is
        read with if_nametoindex at start(). `said` holds the refusal last logged for the address, which this one logs
        again only if its cause differs; `shown` is the reading of the refused record it retries, which it keeps until
        it ends otherwise."""
        self.name = name
        self.port = port
        self.interface_index = interface_index
        #: The interface as a cause names it.
        self.interface = interface
        #: The binding, taken at start() when none was given, so one that never starts loads nothing.
        self._dnssd = dnssd
        self._on_change = on_change or (lambda: None)
        self._log = log or (lambda line: None)
        self._said = said if said is not None else SaidRefusal()
        self._loop = None
        #: Guards the handle between the call's thread and the loop.
        self._lock = threading.Lock()
        self._handle = None
        self._fd = None
        self._withdrawn = False
        #: What a reply said, recorded inside process() and acted on once it has returned.
        self._replied = None
        #: A retry of a refused record shows that refusal until it ends otherwise, so a refusal that lasts changes no row.
        self._reading = dict(shown) if shown is not None else {"state": "registering", "cause": None, "renamed": None}
        self._refused = False

    @property
    def refused(self) -> bool:
        """Whether this registration has ended in a refusal, which the next reading tries again."""
        return self._refused

    def reading(self) -> dict:
        """The row's words for it: registering, registered (with the name mDNS gave when it renamed it) or refused,
        with the cause."""
        return dict(self._reading)

    def start(self):
        """Begins the registration on the running loop. An interface with no index is refused here: 0, which
        if_nametoindex gives for a name it does not know, is kDNSServiceInterfaceIndexAny and would advertise on every
        interface. A start that raises (the binding, if_nametoindex, the thread) is refused with the exception as its
        cause, so the panel port stays bound."""
        self._loop = asyncio.get_running_loop()
        try:
            if self._dnssd is None:
                self._dnssd = backend()
            if self.interface_index is None:
                self.interface_index = self._dnssd.if_nametoindex(self.interface)
            if self.interface_index != INTERFACE_ANY:
                threading.Thread(target=self._register, name="bonjour register", daemon=True).start()
                return
        except Exception as error:  # noqa: BLE001 -- the row says why, and the panel port stays bound
            self._refuse(f"the registration could not start: {error!r}")
            return
        self._refuse(f"{self.interface} has no interface index, and index 0 would advertise on every interface")

    def _register(self):
        try:
            outcome = self._dnssd.register(self.interface_index, self.name, self.port, self._replied_with)
        except Exception as error:  # noqa: BLE001 -- the row says why, and the panel port stays bound
            outcome = error
        handle = None if isinstance(outcome, (int, Exception)) else outcome
        with self._lock:
            if self._withdrawn:
                # Withdrawn while the call was under way: nothing else will ever see this ref.
                if handle is not None:
                    self._dnssd.deallocate(handle)
                return
            self._handle = handle
        try:
            self._loop.call_soon_threadsafe(self._registered, outcome)
        except RuntimeError:
            pass  # The loop has closed with the gateway; the process's end takes the record.

    def _registered(self, outcome):
        if self._withdrawn:
            return
        if isinstance(outcome, Exception):
            self._refuse(f"DNSServiceRegister raised {outcome!r}")
            return
        if isinstance(outcome, int):
            self._refuse(f"DNSServiceRegister answered {_named(outcome)}")
            return
        try:
            fd = self._dnssd.sock_fd(outcome)
            if fd >= 0:
                self._loop.add_reader(fd, self._readable)
        except Exception as error:  # noqa: BLE001 -- the row says why, and the next reading registers again
            # The lookup raised, or the loop rejected the descriptor: nothing can read this ref's replies.
            self._release()
            self._refuse(f"the registration's socket could not be read: {error!r}")
            return
        if fd < 0:
            # dns_sd.h: -1 on error; nothing could ever read this ref's replies.
            self._release()
            self._refuse(f"DNSServiceRefSockFD answered {fd}, so its replies cannot be read")
            return
        self._fd = fd

    def _replied_with(self, flags, error, name):
        # Inside process(): only recorded, since an exception raised in a ctypes callback is lost.
        self._replied = (flags, error, name)

    def _readable(self):
        with self._lock:
            handle = self._handle
        if handle is None:
            return
        self._replied = None
        processed = self._dnssd.process(handle)
        replied, self._replied = self._replied, None
        if processed:
            self._release()
            self._refuse(f"DNSServiceProcessResult answered {_named(processed)}")
            return
        if replied is None:
            return
        flags, error, name = replied
        if error:
            self._release()
            self._refuse(f"mDNSResponder answered {_named(error)}")
            return
        if not flags & FLAGS_ADD:
            # dns_sd.h: a registered name that has to be deregistered comes in a reply without the Add flag.
            self._release()
            self._refuse(f"mDNSResponder took back {name!r}: a reply without kDNSServiceFlagsAdd")
            return
        renamed = None if name == self.name else name
        if renamed is not None and renamed != self._reading["renamed"]:
            self._log(f"Bonjour registered this Mac as {renamed!r}: another device advertises {self.name!r}")
        self._said.cause = None
        self._reading = {"state": "registered", "cause": None, "renamed": renamed}
        self._on_change()

    def _refuse(self, cause):
        self._refused = True
        if cause != self._said.cause:
            self._log(f"Bonjour could not register on {self.interface}: {cause}")
            self._said.cause = cause
        self._reading = {"state": "refused", "cause": cause, "renamed": None}
        self._on_change()

    def _release(self):
        """Stops reading the socket and deallocates the ref, once: the handle is taken under the lock."""
        with self._lock:
            handle, self._handle = self._handle, None
        if self._fd is not None:
            self._loop.remove_reader(self._fd)
            self._fd = None
        if handle is not None:
            self._dnssd.deallocate(handle)

    def withdraw(self):
        """Withdraws the record, on the loop: the ref is deallocated now, or by the call's thread when it returns."""
        with self._lock:
            self._withdrawn = True
        self._release()

