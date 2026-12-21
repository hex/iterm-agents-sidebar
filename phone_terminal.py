# ABOUTME: Phone terminals: a tmux client on a PTY the daemon owns, bound to one pairing and one pane.
# ABOUTME: Keeps the per-pairing registry, the unattached deadline, and each terminal's end and every terminal's.
import asyncio
import errno
import fcntl
import os
import pty
import re
import secrets
import signal
import struct
import tempfile
import termios
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass

#: A tmux pane id as the daemon's rows carry it; ASCII digits only, so `\d`'s other scripts never pass.
PANE_ID = re.compile(r"%[0-9]{1,10}")
#: The PTY's size until the phone sends its own.
FIRST_SIZE = (80, 24)
#: The sizes a phone may ask for, inclusive (decision 8).
COLS = range(20, 501)
ROWS = range(5, 201)
#: Seconds a terminal waits for its phone to attach before it is ended (decision 8).
UNATTACHED_LIMIT = 30.0
#: Terminals one pairing may hold at once (decision 8).
PER_PAIRING = 4
#: How long a tmux client gets to leave after its PTY hangs up, before it is killed. Measured on
#: tmux 3.8: a hangup ends it in about 20 ms, while SIGTERM with the PTY still open left it running.
END_GRACE = 1.0
#: How often to look again for phone sessions a terminal left behind.
KEPT_CHECK_SECONDS = 5.0
#: How long reaping takes after SIGKILL, at most.
KILL_WAIT = 1.0
#: How often an attached terminal looks for its pane. Its tmux client shows the pane's window, so it stays when the
#: pane closes and another pane of the window is left: only the server says the pane is gone.
PANE_CHECK_SECONDS = 1.0
#: How long a look that nothing waits on may take; a server that does not answer within it leaves the pane counted
#: as there, and a kept phone session to the next look.
PANE_CHECK_TIMEOUT = 5.0
#: One read's most bytes.
READ_SIZE = 65536
#: Where tmux lives, in the daemon's order: the gateway runs under launchd's PATH, which has no Homebrew.
TMUX_PATHS = ("/opt/homebrew/bin/tmux", "/usr/local/bin/tmux", "/opt/local/bin/tmux", "/usr/bin/tmux")
#: The most bytes a Unix socket's path holds on macOS (sockaddr_un.sun_path, its NUL included).
SOCKET_PATH_LIMIT = 103


def is_socket_path(value: object) -> bool:
    """Whether `value` can name a tmux server's socket for `-S`: an absolute path, short enough for a Unix
    socket's address, with no NUL, which no argv can carry."""
    return (isinstance(value, str) and value.startswith("/") and "\x00" not in value
            and len(value.encode()) <= SOCKET_PATH_LIMIT)


def tmux_command() -> "list | None":
    """The tmux a phone's terminal runs, as an argv prefix; None when tmux is at none of TMUX_PATHS."""
    found = next((path for path in TMUX_PATHS if os.access(path, os.X_OK)), None)
    return None if found is None else [found]


@dataclass(frozen=True)
class Refused:
    reason: str


class NotRunning(Exception):
    """The terminal has no tmux client: it was never attached, or it has ended."""


def attach_argv(tmux: Sequence[str], pane_id: str, session: str, *, reuse: bool = False,
                destroy: bool = False) -> list:
    """The tmux command that shows `pane_id` to the phone, as one argv, never a shell line.

    How the phone reaches the pane is the owner's call (spec §5 item 2), and this is the one place
    that decides it. Measured on tmux 3.8: a session of the phone's own, grouped with the pane's,
    keeps the Mac's current window wherever the pane is, since the current window belongs to the
    session. The window's active pane and its size belong to the window, so the Mac sees both
    change when it shows that window. `has-session` comes first because `new-session -t` with a
    group that no longer exists makes a fresh session running a shell; tmux stops a command list
    at its first error. The mark identifies a phone session even after a rename. If the person's
    settings rule out keeping it or the server cannot be checked, tmux ends the session with its
    client even if the gateway dies. `-N`: a list holding new-session starts a server when none
    runs, and a server that starts runs the user's tmux config, its run-shell lines and plugins
    included, from the gateway; with no server the client exits instead.
    """
    if not PANE_ID.fullmatch(pane_id):
        raise ValueError(f"pane id {pane_id!r} is not % followed by digits")
    # -u: the phone's emulator speaks UTF-8 whatever locale the daemon was started with.
    argv = [*tmux, "-N", "-u", "has-session", "-t", pane_id, ";"]
    target = session if reuse else "=" + session
    if not reuse:
        argv.extend(["new-session", "-d", "-t", pane_id, "-s", session, ";",
                     "set-option", "-t", f"{target}:", "@agents-sidebar-phone", "1", ";"])
    return [*argv, "attach-session", "-t", f"{target}:.{pane_id}", ";",
            "set-option", "-t", f"{target}:", "destroy-unattached", "on" if destroy else "off"]


def attach_environment() -> dict:
    """The daemon's environment without the variables that send tmux to the server they name.

    TERM is the phone's emulator, xterm-compatible either way the §6 benchmark goes; a daemon
    started without TERM gets a client that exits at once.
    """
    environment = {key: value for key, value in os.environ.items() if key not in ("TMUX", "TMUX_PANE")}
    environment["TERM"] = "xterm-256color"
    return environment


def set_size(fd: int, cols: int, rows: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


@dataclass
class _Session:
    id: str
    name: str
    activity: int
    is_phone: bool
    can_keep_phone_session: bool
    windows: set[str]
    clients: set[int]


class _PhoneSessions:
    """One server's marked phone sessions. A terminal holds the name it chooses or the id
    of the session it reuses until its client ends. Claim and removal take the same lock
    from the look at the server through the choice or the removal."""

    def __init__(self, tmux: tuple[str, ...]):
        self.tmux = tmux
        self._held: set[str] = set()
        self._lock = asyncio.Lock()
        self._later: asyncio.TimerHandle | None = None
        self._last_failure: str | None = None
        self._checks = set()

    async def _run(self, *args: str) -> str:
        # A silent server holds the client's output descriptors. Files let the gateway close
        # its own copies at the time limit without waiting for the server to close a pipe.
        with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as error:
            proc = await asyncio.create_subprocess_exec(
                *self.tmux, "-N", *args, stdin=asyncio.subprocess.DEVNULL,
                stdout=output, stderr=error, env=attach_environment())
            try:
                status = await proc.wait()
            except asyncio.CancelledError:
                with suppress(ProcessLookupError):
                    proc.kill()
                raise
            if not status:
                output.seek(0)
                return output.read().decode(errors="surrogateescape")
            socket = self.tmux[-1]
            error.seek(0)
            reason = error.read().decode(errors="replace").strip()
            if reason in ("no current target", f"no server running on {socket}",
                          f"error connecting to {socket} (No such file or directory)"):
                return ""
            if status == 1 and not reason and args[:2] == ("-C", "attach-session") and args[-2] == "-t":
                # A session can end before the hand-back. Control mode puts the error on stdout.
                output.seek(0)
                if {f"can't find session: {args[-1]}".encode(), b"no sessions"} & set(output.read().splitlines()):
                    return ""
            raise RuntimeError(f"tmux {args!r} on {socket} exited {status}: {reason}")

    async def _look(self, pane: str | None = None) -> tuple[dict[str, _Session], set[str], str | None]:
        """One command list so the links and clients belong to the same look. Each pane gives
        its window once per session that links it. Only the name at the end of a session row
        can hold spaces."""
        rows = await self._run(
            "list-sessions", "-F",
            "s #{session_id} #{session_activity} #{?#{@agents-sidebar-phone},1,0} "
            "#{destroy-unattached} #{detach-on-destroy} #{session_name}", ";",
            "list-panes", "-a", "-F", "p #{session_id} #{window_id} #{pane_id}", ";",
            "list-clients", "-F", "c #{session_id} #{client_pid} #{?client_control_mode,1,0}")
        # Outside a UTF-8 locale tmux can print the same name for two different sessions.
        by_id = {}
        protected = set()
        window = None
        for line in rows.split("\n"):
            if not line:
                continue
            kind, sid, rest = line.split(" ", 2)
            if kind == "s":
                activity, mark, destroy, detach, name = rest.split(" ", 4)
                can_keep = destroy not in ("keep-last", "keep-group") and detach in ("on", "1")
                by_id[sid] = _Session(sid, name, int(activity), mark == "1", can_keep, set(), set())
            elif kind == "p":
                linked, found = rest.split()
                by_id[sid].windows.add(linked)
                if found == pane:
                    window = linked
            elif kind == "c":
                pid, control = rest.split()
                by_id[sid].clients.add(int(pid))
                if control == "1":
                    protected.update(by_id[sid].windows)
                elif control != "0":
                    raise ValueError(f"unknown tmux control mode in {line!r}")
            else:
                raise ValueError(f"unknown tmux row {line!r}")
        return by_id, protected, window

    async def _reuse(self, pane: str) -> tuple[str | None, bool]:
        async with self._lock:
            sessions, _, window = await self._look(pane)
            self._last_failure = None
            linked = [s for s in sessions.values() if window in s.windows]
            destroy = any(not s.can_keep_phone_session for s in linked if not s.is_phone)
            for session in linked:
                if session.is_phone and not session.clients and self._held.isdisjoint((session.id, session.name)):
                    self._held.add(session.id)
                    return session.id, destroy
            return None, destroy

    def _report_failure(self, error: Exception) -> None:
        if self._last_failure == str(error):
            return
        self._last_failure = str(error)
        asyncio.get_running_loop().call_exception_handler({
            "message": f"could not check phone sessions on {self.tmux[-1]}", "exception": error})

    async def claim(self, pane: str) -> tuple[str, bool, bool]:
        """The session name or id, whether to reuse it and whether it ends with its client."""
        destroy = True
        try:
            sid, destroy = await asyncio.wait_for(self._reuse(pane), END_GRACE)
        except asyncio.TimeoutError:
            self._check_later()
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            if isinstance(error, OSError) and error.filename == self.tmux[0]:
                raise  # The attach itself cannot start this tmux.
            self._report_failure(error)
            self._check_later()
        else:
            if sid is not None:
                return sid, True, destroy
        name = "phone-" + secrets.token_hex(6)
        self._held.add(name)
        return name, False, destroy

    async def _settle_sessions(self, ending: str | None, pid: int | None) -> bool:
        """tmux tells a control client %window-close even when only another session's link
        goes. iTerm2 closes the tab. Keep a marked session's link only when the person's
        sessions sharing a window allow it and have the group's full set of windows.

        For a shared pane tmux takes the session used last. Keys through a control client
        do not count. A brief attach hands the Mac's tab changes back to the session the
        person used last in that group, leaving its environment alone.
        Activity has whole seconds only: a tie calls for another attach on the next look."""
        async with self._lock:
            sessions, protected, _ = await self._look()
            others = [s for s in sessions.values() if not s.is_phone]
            remove = []
            left = False
            restore = set()
            for session in sessions.values():
                if not session.is_phone or not self._held.isdisjoint((session.id, session.name)):
                    continue
                if session.clients and not (ending in (session.id, session.name) and session.clients == {pid}):
                    left = True
                    continue
                shared = [s for s in others if not s.windows.isdisjoint(session.windows)]
                if session.windows.isdisjoint(protected) or any(
                        not s.can_keep_phone_session or s.windows != session.windows for s in shared):
                    remove.append(session.id)
                    continue
                left = True
                latest = max(shared, key=lambda s: s.activity, default=None)
                if latest is not None and latest.activity <= session.activity:
                    restore.add(latest.id)
            if remove:
                commands = [arg for sid in remove for arg in ("kill-session", "-t", sid, ";")]
                await self._run(*commands[:-1])
            for sid in restore:
                await self._run("-C", "attach-session", "-E", "-f", "ignore-size,no-output,read-only", "-t", sid)
            return left

    def _check_later(self) -> None:
        if self._later is None:
            self._later = asyncio.get_running_loop().call_later(KEPT_CHECK_SECONDS, self._check)

    def _check(self) -> None:
        self._later = None
        task = asyncio.create_task(self._sweep())
        self._checks.add(task)
        task.add_done_callback(self._checks.discard)

    async def _sweep(self, ending: str | None = None, pid: int | None = None) -> None:
        """Only a later look that finds nothing left stops the checks."""
        timeout = END_GRACE if ending is not None else PANE_CHECK_TIMEOUT
        try:
            kept = await asyncio.wait_for(self._settle_sessions(ending, pid), timeout)
        except asyncio.TimeoutError:
            pass  # The next look gives the server another chance to answer.
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            self._report_failure(error)
        else:
            self._last_failure = None
            if not kept:
                return
        if ending is None:
            self._check_later()

    def give_back(self, session: str, reuse: bool) -> None:
        """A client that never started made no session. Only a kept one needs another look."""
        self._held.remove(session)
        if reuse:
            self._check_later()

    def release(self, session: str, pid: int | None) -> Awaitable[None]:
        """Give up the claim and set the timer before the caller can cancel the sweep.
        The client can make a session after the first look."""
        self._held.remove(session)
        self._check_later()
        return self._sweep(session, pid)


class Terminal:
    """One phone's terminal on one pane: no process until attached, then one tmux client on a PTY.

    `released` takes the terminal out of its pairing's count, and may run more than once: at its
    end, when its tmux client exits on its own, or when the client cannot start. Output already
    written stays readable until `end`, which the caller still owes a client that exited, to close
    the PTY. One reader and one writer at a time. Made inside the running loop, which keeps its
    unattached deadline.
    """

    def __init__(self, sessions: _PhoneSessions, pairing_id: str, pane_id: str,
                 released: Callable[["Terminal"], None], unattached_limit: float):
        self.id = secrets.token_urlsafe(16)
        self.pairing_id = pairing_id
        self.pane_id = pane_id
        self._sessions = sessions
        self._tmux = sessions.tmux
        self._released = released
        self._attached = False
        self._proc = None
        self._master = None
        self._wakers = set()
        self._stopping = None
        self._watcher = None
        #: A phone session is ours from the attach's choice until the end or a failed start.
        self._session = None
        #: Done once the terminal has left its pairing's count.
        self._gone = asyncio.get_running_loop().create_future()
        self._deadline = asyncio.get_running_loop().call_later(unattached_limit, self._expire)

    @property
    def pid(self) -> int:
        if self._proc is None:
            raise NotRunning(f"terminal {self.id} has no tmux client")
        return self._proc.pid

    async def attach(self) -> "Refused | None":
        """Starts the tmux client: once only, and never after the end."""
        if self._stopping is not None:
            return Refused("ended")
        if self._attached:
            return Refused("attached")
        self._attached = True
        self._deadline.cancel()
        try:
            session, reuse, destroy = await self._sessions.claim(self.pane_id)
            if self._stopping is not None:
                self._sessions.give_back(session, reuse)
                return Refused("ended")
            self._session = session
            master, slave = pty.openpty()
            try:
                set_size(master, *FIRST_SIZE)
                os.set_blocking(master, False)
                self._proc = await asyncio.create_subprocess_exec(
                    *attach_argv(self._tmux, self.pane_id, session, reuse=reuse, destroy=destroy),
                    stdin=slave, stdout=slave, stderr=slave, env=attach_environment(),
                    start_new_session=True)
            except BaseException:
                os.close(master)
                raise
            finally:
                os.close(slave)
        except BaseException as error:
            self._release()
            if self._session is not None:
                if isinstance(error, asyncio.CancelledError):
                    # A client cancelled while starting may have made its session already.
                    await self._sessions.release(self._session, None)
                else:
                    self._sessions.give_back(self._session, reuse)
            raise
        self._master = master
        self._watcher = asyncio.ensure_future(self._watch())
        if self._gone.done():
            # The end ran before the client existed, so the attach has to stop it.
            await self._finish_client()
        elif self._stopping is not None:
            # The end is scheduled and will find the client.
            await asyncio.shield(self._stopping)
        return None

    async def read(self) -> bytes:
        """The next output, or b"" once the client has gone or the terminal has ended."""
        while self._master is not None:
            try:
                data = os.read(self._master, READ_SIZE)
            except BlockingIOError:
                await self._ready(asyncio.get_running_loop().add_reader,
                                  asyncio.get_running_loop().remove_reader)
                continue
            except OSError as error:
                if error.errno == errno.EIO:  # macOS: the client's side of the PTY has closed
                    return b""
                raise
            return data
        return b""

    async def write(self, data: bytes) -> None:
        """Every byte of `data` into the PTY, waiting while its input is full."""
        if self._master is None:
            raise NotRunning(f"terminal {self.id} has no tmux client")
        view = memoryview(data)
        while view:
            if self._master is None:
                raise NotRunning(f"terminal {self.id} ended during a write")
            try:
                view = view[os.write(self._master, view):]
            except BlockingIOError:
                await self._ready(asyncio.get_running_loop().add_writer,
                                  asyncio.get_running_loop().remove_writer)
            except OSError as error:
                if error.errno == errno.EIO:  # macOS: the client's side of the PTY has closed
                    raise NotRunning(f"terminal {self.id}'s tmux client has exited") from error
                raise

    def resize(self, cols: object, rows: object) -> "Refused | None":
        """Sets the PTY's size and tells the client, which has no controlling terminal to hear it."""
        if self._master is None:
            raise NotRunning(f"terminal {self.id} has no tmux client")
        if self._proc.returncode is not None:  # reaped: its pid may name another process by now
            raise NotRunning(f"terminal {self.id}'s tmux client has exited")
        # type() rather than isinstance(): JSON's true is a bool, and bool is an int.
        if type(cols) is not int or type(rows) is not int or cols not in COLS or rows not in ROWS:
            return Refused("size")
        set_size(self._master, cols, rows)
        try:
            # Between the client's exit and asyncio reaping it, returncode is still None. A pid
            # reused in that moment gets only SIGWINCH, which a process ignores unless it asked.
            os.kill(self._proc.pid, signal.SIGWINCH)
        except ProcessLookupError as error:
            raise NotRunning(f"terminal {self.id}'s tmux client has exited") from error
        return None

    async def end(self) -> None:
        """Ends the tmux client, never the pane or the server; safe to call again or concurrently."""
        if self._stopping is None:
            self._stopping = asyncio.ensure_future(self._end())
        await asyncio.shield(self._stopping)

    def _expire(self) -> None:
        """Ends a terminal still waiting for its phone; it has no process, so nothing to wait on."""
        if self._stopping is None and not self._attached:
            self._stopping = asyncio.get_running_loop().create_future()
            self._stopping.set_result(None)
            self._release()

    async def wait_pane_gone(self) -> None:
        """Returns once the tmux server no longer has the pane, looked for every PANE_CHECK_SECONDS: closed, killed,
        or its server gone."""
        while True:
            await asyncio.sleep(PANE_CHECK_SECONDS)
            check = await asyncio.create_subprocess_exec(
                *self._tmux, "display-message", "-p", "-t", self.pane_id, "#{pane_id}",
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, env=attach_environment())
            try:
                found, _ = await asyncio.wait_for(check.communicate(), PANE_CHECK_TIMEOUT)
            except asyncio.TimeoutError:
                check.kill()
                await check.wait()
                continue
            if found.strip() != self.pane_id.encode():
                return

    async def wait_released(self) -> None:
        """Returns once the terminal has left its pairing's count: ended, unattached past its limit, or its client
        gone, after which the caller still owes it `end`."""
        await asyncio.shield(self._gone)

    def _release(self) -> None:
        if not self._gone.done():
            self._gone.set_result(None)
        self._released(self)

    async def _end(self) -> None:
        self._deadline.cancel()
        self._release()
        if self._proc is not None:
            await self._finish_client()

    async def _finish_client(self) -> None:
        self._close_master()
        pid = self.pid if self._proc.returncode is None else None
        # Together: a server that stopped answering holds each up to its own limit, never the two in turn.
        await asyncio.gather(self._stop_client(), self._sessions.release(self._session, pid))

    async def _stop_client(self) -> None:
        try:
            await asyncio.wait_for(self._proc.wait(), END_GRACE)
        except asyncio.TimeoutError:
            self._proc.kill()
            await asyncio.wait_for(self._proc.wait(), KILL_WAIT)

    def _close_master(self) -> None:
        """Hangs up the PTY, which ends its client, and wakes any read or write waiting on it."""
        if self._master is None:
            return
        loop = asyncio.get_running_loop()
        loop.remove_reader(self._master)
        loop.remove_writer(self._master)
        os.close(self._master)
        self._master = None
        for waker in self._wakers:
            if not waker.done():
                waker.set_result(None)

    async def _ready(self, add, remove) -> None:
        waker = asyncio.get_running_loop().create_future()
        self._wakers.add(waker)
        fd = self._master
        add(fd, lambda: waker.done() or waker.set_result(None))
        try:
            await waker
        finally:
            self._wakers.discard(waker)
            if self._master == fd:
                remove(fd)

    async def _watch(self) -> None:
        await self._proc.wait()
        self._release()


class Terminals:
    """Every live terminal, by id."""

    def __init__(self, tmux: Sequence[str], unattached_limit: float = UNATTACHED_LIMIT, *,
                 servers: dict[tuple[str, ...], _PhoneSessions] | None = None):
        self._tmux = tuple(tmux)
        self._unattached_limit = unattached_limit
        self._live = {}
        self._servers = {} if servers is None else servers

    def create(self, pairing_id: str, pane_id: object, socket: str) -> "Terminal | Refused":
        """A terminal on `pane_id` of the tmux server at `socket`, the one the daemon listed the pane from."""
        if not isinstance(pane_id, str) or not PANE_ID.fullmatch(pane_id):
            return Refused("pane")
        assert is_socket_path(socket), socket
        if sum(1 for held in self._live.values() if held.pairing_id == pairing_id) >= PER_PAIRING:
            return Refused("limit")
        server = (*self._tmux, "-S", socket)
        if server not in self._servers:
            self._servers[server] = _PhoneSessions(server)
        terminal = Terminal(self._servers[server], pairing_id, pane_id, self._release, self._unattached_limit)
        self._live[terminal.id] = terminal
        return terminal

    def get(self, terminal_id: str, pairing_id: str) -> "Terminal | None":
        """The live terminal with this id, only for the pairing that opened it."""
        terminal = self._live.get(terminal_id)
        if terminal is None or terminal.pairing_id != pairing_id:
            return None
        return terminal

    async def end_all(self) -> None:
        """Ends every terminal, attached or not: for the ports' stop, which Off and a Reset run too."""
        await asyncio.gather(*(terminal.end() for terminal in list(self._live.values())))

    def _release(self, terminal: Terminal) -> None:
        self._live.pop(terminal.id, None)
