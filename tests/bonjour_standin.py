# ABOUTME: A stand-in for phone_bonjour.DnsSd that registers nothing: it records each registration, answers it through a
# ABOUTME: pipe the loop reads as it would mDNSResponder's socket, and lets a test send a rename, an error or a lost daemon.
import os
import re
import threading

#: kDNSServiceFlagsAdd, as a registration's reply carries it.
FLAGS_ADD = 0x2


class Handle:
    """One registration's stand-in ref: its interface index, name and port, and the replies queued for process()."""

    def __init__(self, interface_index, name, port, reply):
        self.interface_index = interface_index
        self.name = name
        self.port = port
        self.reply = reply
        self.read_fd, self.write_fd = os.pipe()
        #: ("reply", error, name) runs the reply with kDNSServiceFlagsAdd, ("reply", error, name, flags) with those flags;
        #: ("process", error) is DNSServiceProcessResult's own error.
        self.queued = []

    def send(self, event):
        self.queued.append(event)
        os.write(self.write_fd, b"x")


class StandinDnsSd:
    """What the gateway registers, without mDNS: an interface's index is `indexes[name]` when the test sets one, else
    100 plus its number for an `en` interface and 0 for any other; each registration is answered with the name asked,
    unless `answered` says another. `calls` lists every DNSServiceRegister as (index, name, port); `live` the handles
    not yet deallocated, and `deallocated` each deallocation, so a second of one handle shows."""

    def __init__(self):
        self.indexes = {}
        self.answered = lambda name: name
        #: An error code DNSServiceRegister returns, or None for a registration that goes through.
        self.refuse = None
        #: An exception if_nametoindex raises, or None.
        self.index_error = None
        #: An exception DNSServiceRegister raises, or None.
        self.register_error = None
        #: How many times the gateway asked for a registration's socket, which it reads.
        self.sock_fds = 0
        #: What DNSServiceRefSockFD answers instead of the socket, as -1 for its error, or None.
        self.sock_fd_answer = None
        #: An exception the socket's lookup raises, or None.
        self.sock_fd_error = None
        #: True: a registration gets no reply yet, as while mDNSResponder probes the name.
        self.silent = False
        self.calls = []
        self.live = []
        self.deallocated = []
        self._lock = threading.Lock()

    def if_nametoindex(self, interface):
        if self.index_error is not None:
            raise self.index_error
        if interface in self.indexes:
            return self.indexes[interface]
        numbered = re.fullmatch(r"en([0-9]+)", interface)
        return 100 + int(numbered[1]) if numbered else 0

    def register(self, interface_index, name, port, reply):
        with self._lock:
            self.calls.append((interface_index, name, port))
            if self.register_error is not None:
                raise self.register_error
            if self.refuse is not None:
                return self.refuse
            handle = Handle(interface_index, name, port, reply)
            self.live.append(handle)
        if not self.silent:
            handle.send(("reply", 0, self.answered(name)))
        return handle

    def sock_fd(self, handle):
        self.sock_fds += 1
        if self.sock_fd_error is not None:
            raise self.sock_fd_error
        if self.sock_fd_answer is not None:
            return self.sock_fd_answer
        return handle.read_fd

    def process(self, handle):
        os.read(handle.read_fd, 1)
        event = handle.queued.pop(0)
        if event[0] == "process":
            return event[1]
        handle.reply(event[3] if len(event) > 3 else FLAGS_ADD, event[1], event[2])
        return 0

    def deallocate(self, handle):
        with self._lock:
            self.deallocated.append(handle)
            if handle in self.live:
                self.live.remove(handle)
                os.close(handle.read_fd)
                os.close(handle.write_fd)

    def close(self):
        for handle in list(self.live):
            self.deallocate(handle)

