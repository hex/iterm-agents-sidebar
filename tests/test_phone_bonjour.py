# ABOUTME: Registers this Mac's service through the gateway's own ctypes binding of DNSServiceRegister on the real
# ABOUTME: mDNSResponder, local-only (never on a network), and watches it with a browse of the test's own binding.
"""Every registration here uses kDNSServiceInterfaceIndexLocalOnly and an instance name made up for the run, so
nothing reaches a network and no name is a real key hash. The browse and the resolve are bound here, apart from
phone_bonjour, so what the module registers is read by code that is not its own."""
import asyncio
import ctypes
import gc
import secrets
import select
import signal
import socket
import subprocess
import sys
from pathlib import Path

import pytest

import phone_bonjour

ROOT = Path(__file__).resolve().parent.parent
LIB = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
#: kDNSServiceInterfaceIndexLocalOnly, (uint32_t)-1: seen by this Mac alone.
LOCAL_ONLY = 0xFFFFFFFF
FLAGS_ADD = 0x2
BROWSE_REPLY = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32,
                                ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_void_p)
RESOLVE_REPLY = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int32,
                                 ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint16, ctypes.c_uint16, ctypes.c_void_p,
                                 ctypes.c_void_p)
LIB.DNSServiceBrowse.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.c_uint32, ctypes.c_char_p,
                                 ctypes.c_char_p, BROWSE_REPLY, ctypes.c_void_p]
LIB.DNSServiceBrowse.restype = ctypes.c_int32
LIB.DNSServiceResolve.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_uint32, ctypes.c_uint32, ctypes.c_char_p,
                                  ctypes.c_char_p, ctypes.c_char_p, RESOLVE_REPLY, ctypes.c_void_p]
LIB.DNSServiceResolve.restype = ctypes.c_int32
LIB.DNSServiceRefSockFD.argtypes = [ctypes.c_void_p]
LIB.DNSServiceRefSockFD.restype = ctypes.c_int
LIB.DNSServiceProcessResult.argtypes = [ctypes.c_void_p]
LIB.DNSServiceProcessResult.restype = ctypes.c_int32
LIB.DNSServiceRefDeallocate.argtypes = [ctypes.c_void_p]
LIB.DNSServiceRefDeallocate.restype = None


class Watched:
    """One local-only DNS-SD operation of the test's own: its replies as they come, read whenever its socket is
    readable, and its ref deallocated at close."""

    def __init__(self, start, reply_type, read):
        self.replies = []
        self._callback = reply_type(lambda *args: self.replies.append(read(*args)))
        self.ref = ctypes.c_void_p()
        error = start(ctypes.byref(self.ref), self._callback)
        assert error == 0, f"the test's own DNS-SD call answered {error}"

    async def until(self, predicate, seconds=5):
        """Reads replies until `predicate` holds of them, for at most `seconds`."""
        fd = LIB.DNSServiceRefSockFD(self.ref)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while not predicate(self.replies):
            if loop.time() > deadline:
                raise AssertionError(f"not seen within {seconds} s: {self.replies}")
            if select.select([fd], [], [], 0)[0]:
                assert LIB.DNSServiceProcessResult(self.ref) == 0
            else:
                await asyncio.sleep(0.01)

    def close(self):
        LIB.DNSServiceRefDeallocate(self.ref)


def browse():
    """A local-only browse for the service type -> its replies as ("add" or "remove", instance name)."""
    return Watched(lambda ref, callback: LIB.DNSServiceBrowse(ref, 0, LOCAL_ONLY, phone_bonjour.SERVICE_TYPE.encode(),
                                                              b"local.", callback, None),
                   BROWSE_REPLY,
                   lambda ref, flags, index, error, name, kind, domain, context:
                   ("error", error) if error else ("add" if flags & FLAGS_ADD else "remove", name.decode()))


def resolve(name):
    """A local-only resolve of one instance -> its replies as (error, port in host order)."""
    return Watched(lambda ref, callback: LIB.DNSServiceResolve(ref, 0, LOCAL_ONLY, name.encode(),
                                                               phone_bonjour.SERVICE_TYPE.encode(), b"local.",
                                                               callback, None),
                   RESOLVE_REPLY,
                   lambda ref, flags, index, error, fullname, host, port, length, text, context:
                   (error, socket.ntohs(port)))


def made_up_name():
    return f"test-{secrets.token_hex(8)}"


@pytest.mark.asyncio
async def test_a_local_only_registration_is_browsed_at_its_port_and_its_withdrawal_is_seen():
    name, port = made_up_name(), 40000 + secrets.randbelow(20000)
    changes = []
    changed = asyncio.Event()

    def on_change():
        changes.append(advertisement.reading())
        changed.set()

    advertisement = phone_bonjour.Advertisement(name, port, LOCAL_ONLY, "local only", phone_bonjour.DnsSd(),
                                                on_change=on_change)
    seen = browse()
    try:
        advertisement.start()
        # Only the advertisement holds its callback now: one collected with its ref still live would crash here.
        gc.collect()
        # The browse and registration replies arrive on independent sockets, in either order.
        async with asyncio.timeout(5):
            await seen.until(lambda replies: ("add", name) in replies)
            await changed.wait()
        found = resolve(name)
        try:
            await found.until(lambda replies: replies)
            assert found.replies[0] == (0, port)
        finally:
            found.close()
        assert advertisement.reading() == {"state": "registered", "cause": None, "renamed": None}
        advertisement.withdraw()
        await seen.until(lambda replies: ("remove", name) in replies)
        assert changes == [{"state": "registered", "cause": None, "renamed": None}]
    finally:
        # A second withdrawal deallocates nothing a second time.
        advertisement.withdraw()
        seen.close()


CHILD = """
import asyncio, sys
sys.path.insert(0, sys.argv[2])
import phone_bonjour

async def main():
    advertisement = phone_bonjour.Advertisement(sys.argv[1], 41000, 0xFFFFFFFF, "local only", phone_bonjour.DnsSd(),
                                                on_change=lambda: print(advertisement.reading()["state"], flush=True))
    advertisement.start()
    await asyncio.sleep(60)

asyncio.run(main())
"""


@pytest.mark.asyncio
async def test_a_registrant_killed_with_sigkill_takes_its_record_with_it():
    name = made_up_name()
    seen = browse()
    child = subprocess.Popen([sys.executable, "-I", "-c", CHILD, name, str(ROOT)], cwd=ROOT,
                             stdout=subprocess.PIPE, text=True)
    try:
        line = await asyncio.wait_for(asyncio.to_thread(child.stdout.readline), 5)
        assert line == "registered\n"
        await seen.until(lambda replies: ("add", name) in replies)
        child.send_signal(signal.SIGKILL)
        assert await asyncio.wait_for(asyncio.to_thread(child.wait), 5) == -signal.SIGKILL
        await seen.until(lambda replies: ("remove", name) in replies)
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        child.stdout.close()
        seen.close()
