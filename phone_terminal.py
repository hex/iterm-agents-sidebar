# ABOUTME: Phone terminals: a tmux client on a PTY the daemon owns, bound to one pairing and one pane.
# ABOUTME: Keeps the per-pairing registry, the unattached deadline, and each terminal's end and every terminal's.
import asyncio
import errno
import fcntl
import json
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
from enum import Enum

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
#: pane closes and another pane of the window is left, or when another is picked there: only the server says so.
PANE_CHECK_SECONDS = 1.0
#: How long a look at the server may take; one that does not answer within it leaves the pane counted as there, and a
#: kept phone session to the next look.
PANE_CHECK_TIMEOUT = 5.0
#: One read's most bytes.
READ_SIZE = 65536
#: Where tmux lives, in the daemon's order: the gateway runs under launchd's PATH, which has no Homebrew.
TMUX_PATHS = ("/opt/homebrew/bin/tmux", "/usr/local/bin/tmux", "/opt/local/bin/tmux", "/usr/bin/tmux")
#: The window option that names the pane a phone's terminal shows alone in it, so only that is undone.
SHOWN_ALONE = "@agents-sidebar-alone"
#: The window option that holds the split as it was before a phone's terminal, as tmux writes a layout.
SPLIT = "@agents-sidebar-split"
#: The window option that lists the window's panes as the phone's was shown alone: with one opened or closed since,
#: the split kept in SPLIT is no longer this window's.
PANES = "@agents-sidebar-panes"
#: The tmux format that lists them now.
PANES_NOW = "#{P:#{pane_id} }"
#: The tmux format of a pane's window's split without a phone: as it is now, or as kept in SPLIT while the window has a
#: phone's size.
SPLIT_NOW = f"#{{?#{{&&:#{{{SHOWN_ALONE}}},#{{==:#{{{PANES}}},{PANES_NOW}}}}},#{{{SPLIT}}},#{{window_layout}}}}"
#: A layout that can stand between single quotes in a tmux command: tmux writes it in printable ASCII, with no quote.
QUOTABLE = re.compile(r"[ -&(-~]+")
#: The session option that names the pane a phone's session shows.
SHOWS = "@agents-sidebar-pane"
#: The session option that marks a phone's own session, also once somebody has renamed it.
PHONES = "@agents-sidebar-phone"
#: The session option that names the client a phone's session was made for: its pid, a dot and its terminal's number.
CLIENT = "@agents-sidebar-client"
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


class Look(Enum):
    """What tmux says of the pane a terminal was opened on."""
    #: The phone's keys go to the pane, or will once its client is there.
    SHOWN = "shown"
    #: The phone's keys would go to another pane: the person, another device or the phone picked it.
    ANOTHER_PICKED = "another picked"
    #: The pane closed, was killed, or its server has gone.
    GONE = "gone"
    #: The server did not answer within PANE_CHECK_TIMEOUT.
    UNREAD = "unread"


def keep_split(pane_id: str, split: str | None) -> list:
    """The tmux command that keeps `split` for the phones that open a pane of the window after this one, as argv.
    Nothing is kept when show_alone will leave the window as it is."""
    kept = f"-wu -t {pane_id} {SPLIT}" if split is None else f"-w -t {pane_id} {SPLIT} '{split}'"
    return ["if-shell", "-F", "-t", pane_id, "#{&&:#{window_zoomed_flag},#{pane_active}}", "", f"set-option {kept}"]


def show_alone(pane_id: str) -> list:
    """The tmux command that gives `pane_id` its whole window (tmux calls it zoom), as argv. A window that shows the
    pane alone already is left as it is: another terminal is on the pane, or the person maximized it."""
    return ["if-shell", "-F", "-t", pane_id, "#{window_zoomed_flag}", "",
            f"resize-pane -Z -t {pane_id} ; set-option -w -t {pane_id} {SHOWN_ALONE} {pane_id} ; "
            f"set-option -wF -t {pane_id} {PANES} '{PANES_NOW}'"]


def without_pick(split: str, last: str) -> str:
    """`split` without the pane it marks active, which select-layout would pick again, and with `last` as the one pane
    in tmux's order of the last ones, which could name the pane picked since. One that is no JSON marks none."""
    def unmarked(cell):
        kept = {key: value for key, value in cell.items() if key not in ("a", "l")}
        return {**kept, "l": 0} if cell.get("I") == last else kept
    try:
        layout = json.loads(split, object_hook=unmarked)
    except ValueError:
        return split
    return json.dumps(layout, separators=(",", ":"))


def give_back_split(pane_id: str, split: str | None) -> str:
    """The tmux command that undoes show_alone once no phone's terminal is on `pane_id`. The panes get `split`, their
    sizes before, also when another pane was picked, which ends the zoom or takes it over, unless a pane was opened or
    closed meanwhile; without it tmux shares the window out as it grows back. A pane still picked and no longer zoomed
    is as the person left it. A pane that has gone leaves its window's options alone to undo: tmux then reads the
    formats in the window its command stands in."""
    others = f"#{{S:#{{?#{{&&:#{{session_attached}},#{{==:#{{{SHOWS}}},{pane_id}}}}},1,}}}}"
    zoomed = f"if-shell -F -t {pane_id} '#{{window_zoomed_flag}}'"
    unzoom = f"resize-pane -Z -t {pane_id}"
    sizes = sizes_only = ""
    if split is not None:
        same_panes = f"if-shell -F -t {pane_id} '#{{&&:#{{{SPLIT}}},#{{==:#{{{PANES}}},{PANES_NOW}}}}}'"
        sizes = f" ; {same_panes} {{ select-layout -t {pane_id} '{split}' }}"
        sizes_only = f" ; {same_panes} {{ select-layout -t {pane_id} '{without_pick(split, pane_id)}' }}"
    forget = " ; ".join(f"set-option -wu {option}" for option in (SHOWN_ALONE, SPLIT, PANES))
    forget_there = " ; ".join(f"set-option -wu -t {pane_id} {option}" for option in (SHOWN_ALONE, SPLIT, PANES))
    unused = f"#{{&&:#{{==:#{{{SHOWN_ALONE}}},{pane_id}}},#{{==:{others},}}}}"
    return (f"if-shell -F -t {pane_id} '#{{==:#{{pane_id}},{pane_id}}}' "
            f"{{ if-shell -F -t {pane_id} '{unused}' "
            f"{{ if-shell -F -t {pane_id} '#{{pane_active}}' {{ {zoomed} {{ {unzoom}{sizes} }} }} "
            f"{{ {zoomed} {{ {unzoom} }}{sizes_only} }} ; {forget_there} }} }} "
            f"{{ if-shell -F '{unused}' {{ {forget} }} }}")


def stay_alone(pane_id: str) -> list:
    """The tmux command that shows `pane_id` alone again after a pane beside it opened or closed, which ends a zoom, as
    argv. When the window's active pane is another by then, the person went there, and the split stays. A zoom that
    ended with the same panes and this one still picked was the person's to end: the sizes are theirs from then on."""
    ended = f"#{{&&:#{{==:#{{{SHOWN_ALONE}}},{pane_id}}},#{{?window_zoomed_flag,0,#{{pane_active}}}}}}"
    changed = f"#{{&&:#{{==:#{{{SHOWN_ALONE}}},{pane_id}}},#{{!=:#{{{PANES}}},{PANES_NOW}}}}}"
    return ["if-shell", "-F", "-t", pane_id, changed,
            f"if-shell -F -t {pane_id} '#{{?window_zoomed_flag,0,#{{pane_active}}}}' {{ resize-pane -Z -t {pane_id} }} ; "
            f"set-option -wu -t {pane_id} {SPLIT} ; set-option -wF -t {pane_id} {PANES} '{PANES_NOW}'",
            f"if-shell -F -t {pane_id} '{ended}' {{ set-option -wu -t {pane_id} {SPLIT} }}"]


def phone_client(number: int) -> str:
    """The tmux format, read in the phone's session, that is 1 while the client of the terminal `number` is attached,
    and empty otherwise. The client is known by its pid: its terminal device is soon given to another one, the
    person's own included. Where the session has gone tmux reads this in the person's, which has no CLIENT. A tmux
    without the loop over clients (before 3.4) finds none."""
    return f"#{{L:#{{?#{{==:#{{client_pid}}.{number},#{{{CLIENT}}}}},1,}}}}"


def undo_attach(pane_id: str, number: int, split: str | None, target: str | None = None) -> str:
    """The tmux command that takes away all that the terminal `number` put on its server, once its client has gone,
    but the session: in the session whose hook runs it, or in `target`. Another terminal can have the session by
    then, so only what CLIENT still says is this one's goes from it. It comes before the split: a person can be in
    the session, and is no phone."""
    where = "" if target is None else f"-t '{target}:' "
    own = " ; ".join([*(f"set-option -u {where}{option}" for option in (SHOWS, CLIENT, "detach-on-destroy")),
                      f"set-hook -u {where}client-detached"])
    return (f"if-shell -F {where}'#{{m:*.{number},#{{{CLIENT}}}}}' {{ {own} }} ; "
            f"{give_back_split(pane_id, split)}")


def session_target(session: str, reuse: bool) -> str:
    """The tmux target of the phone's session: a kept one is named by its id, its own by its name, and no other's."""
    return session if reuse else "=" + session


def attach_argv(tmux: Sequence[str], pane_id: str, session: str, number: int, *, reuse: bool = False,
                destroy: bool = False, split: str | None = None) -> list:
    """The tmux command that shows `pane_id` to the phone, as one argv, never a shell line. `number` is the
    terminal's own in CLIENT, and `split` the window's layout without a phone, None when that could not be read.

    How the phone reaches the pane is the owner's call (spec §5 item 2), and this is the one place
    that decides it. Measured on tmux 3.8: a session of the phone's own, grouped with the pane's,
    keeps the Mac's current window wherever the pane is, since the current window belongs to the
    session. The window's active pane and its size belong to the window, so the Mac sees both
    change when it shows that window, and the pane alone in it while a phone is on it: a phone is too
    narrow for two panes beside each other. The hook that gives the split back is tmux's, so it runs
    also when the gateway dies. tmux runs it too when another client is detached, in the session used
    last, so it does nothing while the phone's client is there. `has-session` comes first because
    `new-session -t` with a group that no longer exists makes a fresh session running a shell; tmux
    stops a command list at its first error. The mark identifies a phone session even after a rename. If the person's
    settings rule out keeping it or the server cannot be checked, tmux ends the session with its
    client even if the gateway dies. `detach-on-destroy`: with the person's at `off`, `previous` or
    `next`, tmux would take the phone's client to another session as its own ends with its last pane.
    `-N`: a list holding new-session starts a server when none runs, and a server that starts runs
    the user's tmux config, its run-shell lines and plugins included, from the gateway; with no
    server the client exits instead.
    """
    if not PANE_ID.fullmatch(pane_id):
        raise ValueError(f"pane id {pane_id!r} is not % followed by digits")
    # -u: the phone's emulator speaks UTF-8 whatever locale the daemon was started with.
    argv = [*tmux, "-N", "-u", "has-session", "-t", pane_id, ";"]
    target = session_target(session, reuse)
    if not reuse:
        argv.extend(["new-session", "-d", "-t", pane_id, "-s", session, ";",
                     "set-option", "-t", f"{target}:", PHONES, "1", ";"])
    return [*argv, "set-option", "-t", f"{target}:", SHOWS, pane_id, ";",
            "set-option", "-t", f"{target}:", "detach-on-destroy", "on", ";",
            "set-hook", "-t", f"{target}:", "client-detached",
            f"if-shell -F '#{{?{phone_client(number)},0,1}}' {{ {undo_attach(pane_id, number, split)} }}", ";",
            *keep_split(pane_id, split), ";",
            "attach-session", "-t", f"{target}:.{pane_id}", ";",
            "set-option", "-F", "-t", f"{target}:", CLIENT, f"#{{client_pid}}.{number}", ";",
            *show_alone(pane_id), ";",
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

    async def _look(self, pane: str | None = None) -> tuple[dict[str, _Session], set[str], str | None, str | None]:
        """One command list so the links and clients belong to the same look. Each pane gives
        its window, with that window's split, once per session that links it. Only the name at
        the end of a session row and the split at the end of a pane row can hold spaces."""
        rows = await self._run(
            "list-sessions", "-F",
            "s #{session_id} #{session_activity} #{?#{@agents-sidebar-phone},1,0} "
            "#{destroy-unattached} #{detach-on-destroy} #{session_name}", ";",
            "list-panes", "-a", "-F", f"p #{{session_id}} #{{window_id}} #{{pane_id}} {SPLIT_NOW}", ";",
            "list-clients", "-F", "c #{session_id} #{client_pid} #{?client_control_mode,1,0}")
        # Outside a UTF-8 locale tmux can print the same name for two different sessions.
        by_id = {}
        protected = set()
        window = split = None
        for line in rows.split("\n"):
            if not line:
                continue
            kind, sid, rest = line.split(" ", 2)
            if kind == "s":
                activity, mark, destroy, detach, name = rest.split(" ", 4)
                can_keep = destroy not in ("keep-last", "keep-group") and detach in ("on", "1")
                by_id[sid] = _Session(sid, name, int(activity), mark == "1", can_keep, set(), set())
            elif kind == "p":
                linked, found, layout = rest.split(" ", 2)
                by_id[sid].windows.add(linked)
                if found == pane:
                    window = linked
                    split = layout if QUOTABLE.fullmatch(layout) else None
            elif kind == "c":
                pid, control = rest.split()
                by_id[sid].clients.add(int(pid))
                if control == "1":
                    protected.update(by_id[sid].windows)
                elif control != "0":
                    raise ValueError(f"unknown tmux control mode in {line!r}")
            else:
                raise ValueError(f"unknown tmux row {line!r}")
        return by_id, protected, window, split

    async def _reuse(self, pane: str) -> tuple[str | None, bool, str | None]:
        async with self._lock:
            sessions, _, window, split = await self._look(pane)
            self._last_failure = None
            linked = [s for s in sessions.values() if window in s.windows]
            destroy = any(not s.can_keep_phone_session for s in linked if not s.is_phone)
            for session in linked:
                if session.is_phone and not session.clients and self._held.isdisjoint((session.id, session.name)):
                    self._held.add(session.id)
                    return session.id, destroy, split
            return None, destroy, split

    def _report_failure(self, error: Exception) -> None:
        if self._last_failure == str(error):
            return
        self._last_failure = str(error)
        asyncio.get_running_loop().call_exception_handler({
            "message": f"could not check phone sessions on {self.tmux[-1]}", "exception": error})

    async def claim(self, pane: str) -> tuple[str, bool, bool, str | None]:
        """The session name or id, whether to reuse it, whether it ends with its client, and
        the split of the pane's window without a phone."""
        destroy = True
        split = None
        try:
            sid, destroy, split = await asyncio.wait_for(self._reuse(pane), END_GRACE)
        except asyncio.TimeoutError:
            self._check_later()
        except (OSError, RuntimeError, ValueError, KeyError) as error:
            if isinstance(error, OSError) and error.filename == self.tmux[0]:
                raise  # The attach itself cannot start this tmux.
            self._report_failure(error)
            self._check_later()
        else:
            if sid is not None:
                return sid, True, destroy, split
        name = "phone-" + secrets.token_hex(6)
        self._held.add(name)
        return name, False, destroy, split

    async def _settle_sessions(self, ending: str | None, pid: int | None) -> bool:
        """tmux tells a control client %window-close even when only another session's link
        goes. iTerm2 closes the tab. Keep a marked session's link only when the person's
        sessions sharing a window allow it and have the group's full set of windows.

        For a shared pane tmux takes the session used last. Keys through a control client
        do not count. A brief attach hands the Mac's tab changes back to the session the
        person used last in that group, leaving its environment alone.
        Activity has whole seconds only: a tie calls for another attach on the next look."""
        async with self._lock:
            sessions, protected, *_ = await self._look()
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

    async def undo_attach(self, pane: str, number: int, split: str | None, target: str) -> None:
        """Undoes a terminal's attach where the phone session's own hook did not run: the session was ended, or its
        client had gone to another one. Where the hook ran, this finds nothing to undo."""
        try:
            await asyncio.wait_for(self._run("if-shell", "-F", "1", undo_attach(pane, number, split, target)), END_GRACE)
        except asyncio.TimeoutError:
            pass  # A silent server; the person ends the zoom as they would their own.
        except (OSError, RuntimeError) as error:
            self._report_failure(error)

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
        #: The tmux target of that session.
        self._target = None
        #: What the pane's window goes back to as this terminal leaves.
        self._split = None
        #: This terminal's own number in CLIENT.
        self._number = secrets.randbelow(2 ** 31)
        #: Done once the terminal has left its pairing's count.
        self._gone = asyncio.get_running_loop().create_future()
        self._deadline = asyncio.get_running_loop().call_later(unattached_limit, self.expire)

    @property
    def attached(self) -> bool:
        """Whether its phone has opened it, also after its client has gone."""
        return self._attached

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
            session, reuse, destroy, self._split = await self._sessions.claim(self.pane_id)
            if self._stopping is not None:
                self._sessions.give_back(session, reuse)
                return Refused("ended")
            self._session = session
            self._target = session_target(session, reuse)
            master, slave = pty.openpty()
            try:
                set_size(master, *FIRST_SIZE)
                os.set_blocking(master, False)
                self._proc = await asyncio.create_subprocess_exec(
                    *attach_argv(self._tmux, self.pane_id, session, self._number, reuse=reuse, destroy=destroy,
                                 split=self._split),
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

    def expire(self) -> None:
        """Ends a terminal still waiting for its phone; it has no process, so nothing to wait on."""
        if self._stopping is None and not self._attached:
            self._deadline.cancel()
            self._stopping = asyncio.get_running_loop().create_future()
            self._stopping.set_result(None)
            self._release()

    async def look(self) -> Look:
        """Where the phone's keys go now, read from its own tmux client, whose session has a current window of its own.
        Keeps the pane alone in its window while others open and close there."""
        # A gone pane is an error, after which tmux may still run the next command, so each line says what it is.
        # A file, as in _PhoneSessions._run: a silent server would hold a pipe open past the time limit.
        with tempfile.TemporaryFile() as output:
            check = await asyncio.create_subprocess_exec(
                *self._tmux, *stay_alone(self.pane_id), ";",
                "display-message", "-p", "-t", self.pane_id, "pane #{pane_id}", ";",
                "list-clients", "-F",
                f"#{{?#{{==:#{{client_pid}},{self.pid}}},"
                f"keys #{{?#{{{PHONES}}},#{{pane_id}},in the person's session}},}}",
                stdin=asyncio.subprocess.DEVNULL, stdout=output,
                stderr=asyncio.subprocess.DEVNULL, env=attach_environment())
            # asyncio.wait, not wait_for: on Python 3.11 wait_for drops a cancel that lands as the check ends, and the
            # terminal's end would then wait on a watch that never ends.
            ended = asyncio.ensure_future(check.wait())
            try:
                await asyncio.wait({ended}, timeout=PANE_CHECK_TIMEOUT)
                if not ended.done():
                    with suppress(ProcessLookupError):
                        check.kill()
                    await ended
                    return Look.UNREAD
            except asyncio.CancelledError:
                ended.cancel()
                with suppress(ProcessLookupError):
                    check.kill()
                raise
            output.seek(0)
            lines = output.read().decode().splitlines()
        if f"pane {self.pane_id}" not in lines:
            return Look.GONE
        # No line for the client: the attach, which picks the pane, is still on its way.
        keys = next((line for line in lines if line.startswith("keys ")), None)
        return Look.SHOWN if keys in (None, f"keys {self.pane_id}") else Look.ANOTHER_PICKED

    async def keep_pane_alone(self) -> Look:
        """Looks every PANE_CHECK_SECONDS until the phone's keys no longer go to the pane -> ANOTHER_PICKED or GONE."""
        while True:
            await asyncio.sleep(PANE_CHECK_SECONDS)
            look = await self.look()
            if look in (Look.ANOTHER_PICKED, Look.GONE):
                return look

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
            with suppress(ProcessLookupError):  # it can leave as its time runs out
                self._proc.kill()
            await asyncio.wait_for(self._proc.wait(), KILL_WAIT)
        else:
            await self._sessions.undo_attach(self.pane_id, self._number, self._split, self._target)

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
        """A terminal on `pane_id` of the tmux server at `socket`, the one the daemon listed the pane from. At the
        pairing's limit it takes the place of the oldest one its phone never opened, such as one stepped past, and is
        refused only when the phone has opened them all."""
        if not isinstance(pane_id, str) or not PANE_ID.fullmatch(pane_id):
            return Refused("pane")
        assert is_socket_path(socket), socket
        held = [terminal for terminal in self._live.values() if terminal.pairing_id == pairing_id]
        if len(held) >= PER_PAIRING:
            unopened = next((terminal for terminal in held if not terminal.attached), None)
            if unopened is None:
                return Refused("limit")
            unopened.expire()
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
