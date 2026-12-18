# ABOUTME: The link between the panel daemon and the phone gateway: its 0700 folder, the two socket and lock
# ABOUTME: paths in it, the protocol number, the peer's user id and pid, and each binder's lock. Standard library only.
import fcntl
import os
import socket
import stat
import struct
from dataclasses import dataclass
from pathlib import Path

LINK_DIR = Path.home() / ".local" / "share" / "agents-sidebar" / "link"
#: The daemon listens here: the gateway's leases and its one presence connection.
DAEMON_SOCK = LINK_DIR / "daemon.sock"
#: The gateway listens here: the page's /phone routes the daemon forwards, /switch and /hello.
GATEWAY_SOCK = LINK_DIR / "gateway.sock"
#: Each binder holds its lock before it removes a stale socket and binds, so a second binder never removes
#: a live one.
DAEMON_LOCK = LINK_DIR / "daemon.lock"
GATEWAY_LOCK = LINK_DIR / "gateway.lock"
#: What the presence messages and the forwarded requests mean; both ends must say the same number.
PROTOCOL = 3


#: Darwin's sys/un.h and sys/ucred.h, which the socket module does not name: LOCAL_PEERCRED is an option of
#: level 0 (SOL_LOCAL), and answers a struct xucred: u_int cr_version, then uid_t cr_uid at offset 4.
SOL_LOCAL = 0
XUCRED_VERSION = 0
XUCRED_HEAD = struct.Struct("=II")
#: Darwin's sys/un.h, line 89 of the macOS SDK's copy: `#define LOCAL_PEERPID 0x002`, an option of level SOL_LOCAL that
#: answers the pid of the process that made the connection; the socket module does not name it.
LOCAL_PEERPID = 0x002


class LinkRefused(Exception):
    """The folder is not a real 0700 directory owned by this user."""


def checked_link_dir(folder: Path = LINK_DIR) -> Path:
    """-> `folder`, made 0700 when absent; LinkRefused unless it is a real directory, owned by this user,
    of mode exactly 0700."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.mkdir(folder, 0o700)
    except FileExistsError:
        pass
    else:
        # mkdir's mode passes through the umask, which may take bits away.
        os.chmod(folder, 0o700)
    # lstat, never stat: a symlink to a good folder must not pass for one.
    found = os.lstat(folder)
    if not stat.S_ISDIR(found.st_mode):
        raise LinkRefused(f"{folder} is not a real directory")
    if found.st_uid != os.getuid():
        raise LinkRefused(f"{folder} is owned by uid {found.st_uid}, not {os.getuid()}")
    if stat.S_IMODE(found.st_mode) != 0o700:
        raise LinkRefused(f"{folder} has mode {stat.S_IMODE(found.st_mode):o}, not 700")
    return folder


def peer_uid(sock: socket.socket) -> int:
    """-> the user id of the process at the other end of a connected Unix socket, as the kernel recorded it
    when the connection was made."""
    raw = sock.getsockopt(SOL_LOCAL, socket.LOCAL_PEERCRED, 128)
    assert len(raw) >= XUCRED_HEAD.size, f"LOCAL_PEERCRED answered {len(raw)} bytes"
    version, uid = XUCRED_HEAD.unpack_from(raw)
    assert version == XUCRED_VERSION, f"LOCAL_PEERCRED answered struct xucred version {version}"
    return uid


def peer_pid(sock: socket.socket) -> int:
    """-> the pid of the process at the other end of a connected Unix socket, as the kernel recorded it when the
    connection was made."""
    return sock.getsockopt(SOL_LOCAL, LOCAL_PEERPID)


class BinderLock:
    """A binder's lock on its socket, held from before it removes a stale socket until it stops serving."""

    def __init__(self, fd: int):
        self.fd = fd

    def release(self) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


@dataclass(frozen=True)
class BinderLockHeld:
    """Another process holds the lock, and serves the socket."""


def take_binder_lock(path: Path) -> BinderLock | BinderLockHeld:
    """flock `path`, made 0600 when absent, without waiting. Close-on-exec, so a child the binder runs
    never inherits it past its exec."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        return BinderLockHeld()
    except BaseException:
        os.close(fd)
        raise
    return BinderLock(fd)
