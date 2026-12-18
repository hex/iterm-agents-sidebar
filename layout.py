# ABOUTME: The window layout the daemon saves and the closed windows it offers to rebuild: the file's shape,
# ABOUTME: parsed whole at the boundary, which saved windows iTerm2 closed, and what each restored pane opens and types.
import hashlib
import json
import math
import os
import re
import threading
from dataclasses import dataclass, replace

import past

#: Where the daemon keeps the layout it last read, and the windows it offers to restore, in its status folder.
LAYOUT_FILE = "layout.json"
OFFER_FILE = "closed-layout.json"
#: The only shape this module reads and writes.
VERSION = 1
#: The agents a restored pane can resume.
PROVIDERS = ("claude", "openai")
#: A conversation id as Claude Code and Codex write it: sidebar.CONVERSATION_ID's pattern.
CONVERSATION_ID = past.CONVERSATION


@dataclass(frozen=True)
class Pane:
    """One pane as it was saved: its iTerm2 session id, its directory (None when it had none here), the agent
    and conversation it ran (None for a shell), and its size in cells."""
    session: str
    path: str | None
    provider: str | None
    conversation: str | None
    columns: int
    rows: int


@dataclass(frozen=True)
class Split:
    """Two or more nodes side by side (vertical dividers) or stacked, in iTerm2's order: left to right, or
    top to bottom."""
    vertical: bool
    children: tuple


@dataclass(frozen=True)
class Window:
    """A window's frame, (x, y, width, height) in points from the bottom left of the main screen as iTerm2
    gives it, and its tabs in order, each a Pane or a Split."""
    frame: tuple
    tabs: tuple


@dataclass(frozen=True)
class Layout:
    """Every saved window, and when it was saved (seconds since the epoch)."""
    saved: float
    windows: tuple


class Unusable(ValueError):
    """A file this module will not read any part of, with the reason."""


def serialise(saved):
    """A Layout -> the JSON object the file holds."""
    return {"version": VERSION, "saved": saved.saved,
            "windows": [{"frame": list(window.frame), "tabs": [_node_json(tab) for tab in window.tabs]}
                        for window in saved.windows]}


def _node_json(node):
    if isinstance(node, Pane):
        return {"pane": {"session": node.session, "path": node.path, "provider": node.provider,
                         "conversation": node.conversation, "columns": node.columns, "rows": node.rows}}
    return {"split": {"vertical": node.vertical, "children": [_node_json(child) for child in node.children]}}


def parse(data):
    """The file's bytes -> a Layout. Raises Unusable saying why for anything but the whole of the shape
    serialise writes: not JSON, another version, a missing or extra key, a wrong type, a split of fewer than
    two, a window with no tab, a provider no pane resumes, or a conversation id of any other shape."""
    try:
        saved = json.loads(data)
    # RecursionError: nesting deeper than the decoder goes.
    except (ValueError, RecursionError) as failure:
        raise Unusable(f"not JSON: {failure}") from None
    _check(isinstance(saved, dict), "the file", saved)
    if saved.get("version") != VERSION or isinstance(saved.get("version"), bool):
        raise Unusable(f"version {saved.get('version')!r}, where this daemon reads {VERSION}")
    _check(set(saved) == {"version", "saved", "windows"} and _is_number(saved["saved"])
           and isinstance(saved["windows"], list), "the file", saved)
    try:
        return Layout(float(saved["saved"]), tuple(_window(window, f"windows[{index}]")
                                                   for index, window in enumerate(saved["windows"])))
    except RecursionError:
        raise Unusable("splits nested deeper than Python reads") from None


def _window(window, where):
    _check(isinstance(window, dict) and set(window) == {"frame", "tabs"}
           and isinstance(window["frame"], list) and len(window["frame"]) == 4
           and all(_is_number(value) for value in window["frame"])
           and window["frame"][2] > 0 and window["frame"][3] > 0
           and isinstance(window["tabs"], list) and window["tabs"], where, window)
    return Window(tuple(float(value) for value in window["frame"]),
                  tuple(_node(tab, f"{where}.tabs[{index}]") for index, tab in enumerate(window["tabs"])))


def _node(node, where):
    _check(isinstance(node, dict) and len(node) == 1 and set(node) <= {"pane", "split"}, where, node)
    if "split" in node:
        split = node["split"]
        _check(isinstance(split, dict) and set(split) == {"vertical", "children"}
               and isinstance(split["vertical"], bool)
               and isinstance(split["children"], list) and len(split["children"]) >= 2, where, split)
        return Split(split["vertical"], tuple(_node(child, f"{where}.children[{index}]")
                                              for index, child in enumerate(split["children"])))
    pane = node["pane"]
    _check(isinstance(pane, dict)
           and set(pane) == {"session", "path", "provider", "conversation", "columns", "rows"}
           and isinstance(pane["session"], str) and pane["session"]
           and (pane["path"] is None or isinstance(pane["path"], str) and pane["path"].startswith("/"))
           and (pane["provider"] is None or pane["provider"] in PROVIDERS)
           and _is_cells(pane["columns"]) and _is_cells(pane["rows"]), where, pane)
    conversation = pane["conversation"]
    if not (conversation is None or isinstance(conversation, str) and CONVERSATION_ID.fullmatch(conversation)):
        raise Unusable(f"{where}: conversation {conversation!r} is not a conversation id")
    return Pane(pane["session"], pane["path"], pane["provider"], conversation, pane["columns"], pane["rows"])


def _is_number(value):
    """Is `value` a finite JSON number a float holds? NaN, the infinities and an integer past a float's range are
    not, so a frame or a time read back is always a float."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _is_cells(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _check(holds, where, value):
    if not holds:
        raise Unusable(f"{where} is not the saved layout's shape: {json.dumps(value)[:200]}")


def pane_of(session, columns, rows, row):
    """One pane as the daemon reads it -> the Pane it saves. `row` is the rebuild's row for the session, or
    None for a session it has no row for. Its directory is iTerm2's own, this machine's even for a session on
    another; only Claude Code and Codex are kept as agents, never one on another machine, and the conversation
    only in a conversation id's exact shape, since a hook's variable is anyone's to set."""
    if row is None:
        return Pane(session, None, None, None, columns, rows)
    path = row["local_path"] if isinstance(row["local_path"], str) and row["local_path"].startswith("/") else None
    if row["host"] or row["provider"] not in PROVIDERS:
        return Pane(session, path, None, None, columns, rows)
    conversation = row["conversation"]
    kept = conversation if isinstance(conversation, str) and CONVERSATION_ID.fullmatch(conversation) else None
    return Pane(session, path, row["provider"], kept, columns, rows)


def joined(vertical, children):
    """iTerm2's splitter of `children` -> the node it saves: a splitter of one, as the root of an unsplit tab is,
    is that one."""
    return children[0] if len(children) == 1 else Split(vertical, tuple(children))


def tab_kept(visible, minimized, on_file):
    """A tab as the daemon reads it -> (the node it saves, a line for the log or None). `visible` is the tree of
    the tab's root, which holds only the panes on screen: while one pane is maximized iTerm2 lists the others
    apart, minimized, and `minimized` holds their session ids. Then the tab is the node of `on_file`, the windows
    LAYOUT_FILE holds, whose panes are exactly the tab's panes, visible and minimized, so a maximize loses no
    split, with each visible pane's directory and agent as read now and its size kept from the split, since a
    maximized pane reads the whole tab's size; with no such node it is `visible`, and the line says which panes
    were not saved."""
    if not minimized:
        return visible, None
    fresh = {pane.session: pane for pane in panes(visible)}
    every = set(fresh) | set(minimized)

    def refreshed(node):
        if isinstance(node, Pane):
            now = fresh.get(node.session)
            return node if now is None else replace(now, columns=node.columns, rows=node.rows)
        return Split(node.vertical, tuple(refreshed(child) for child in node.children))

    for window in on_file:
        for tab in window.tabs:
            if {pane.session for pane in panes(tab)} == every:
                return refreshed(tab), None
    return visible, (f"layout: a tab with a maximized pane saved without its minimized panes "
                     f"{', '.join(sorted(minimized))}: no layout written holds every pane of the tab")


def window_of(frame, hotkey, tabs):
    """A window as the daemon reads it -> the Window it saves, or None when it saves none of it. `tabs` holds
    (is a tmux integration tab, its node) in order. tmux keeps its own windows and iTerm2 recreates the hotkey
    window, so neither is saved."""
    kept = tuple(node for tmux, node in tabs if not tmux)
    return None if hotkey or not kept else Window(tuple(frame), kept)


@dataclass(frozen=True)
class PanePlan:
    """What a restored pane does: the directory it opens in, and either the command typed at its shell or, for
    a pane that stays a shell when it was saved with an agent or a directory, why."""
    directory: str
    command: str | None
    shell_because: str | None

    def __post_init__(self):
        assert self.command is None or self.shell_because is None, f"{self} both types and stays a shell"


def plan(windows, live_conversations, home, command_for, transcript_saved):
    """Each pane of `windows` -> its PanePlan, by its saved session id.

    A pane opens in its directory, or in `home` when it had none or its directory is gone. An agent's pane is
    typed `command_for(path, provider, conversation)` (sidebar.resume_command) unless its directory is gone,
    that gives None, its conversation is in `live_conversations` (open in a pane now) or was resumed by an
    earlier pane of this restore, or `transcript_saved(provider, conversation)` finds nothing to resume from.
    """
    planned, resumed = {}, set()
    for window in windows:
        for tab in window.tabs:
            for pane in panes(tab):
                there = pane.path is not None and os.path.isdir(pane.path)
                directory = pane.path if there else home
                gone = "its directory is gone" if pane.path is not None and not there else None
                if pane.provider is None or gone:
                    planned[pane.session] = PanePlan(directory, None, gone)
                    continue
                command = command_for(pane.path, pane.provider, pane.conversation)
                because = ("no conversation to resume" if command is None
                           else "its conversation is open in another pane" if pane.conversation in live_conversations
                           else "an earlier pane of this restore resumed its conversation"
                           if pane.conversation in resumed
                           else "its conversation saved no transcript"
                           if not transcript_saved(pane.provider, pane.conversation)
                           else None)
                if because is None:
                    resumed.add(pane.conversation)
                planned[pane.session] = PanePlan(directory, None if because else command, because)
    return planned


def on_display(frame, screens):
    """Does the middle of `frame` lie on one of `screens`? Both are (x, y, width, height) in the same points
    from the bottom left of the main screen, as iTerm2 and NSScreen give them. A frame that does not is left to
    iTerm2 to place."""
    x, y, width, height = frame
    middle_x, middle_y = x + width / 2, y + height / 2
    return any(left <= middle_x < left + across and bottom <= middle_y < bottom + up
               for left, bottom, across, up in screens)


def offer_at_start(folder, live_sessions, write):
    """What the daemon offers to restore when it starts, before its first write of LAYOUT_FILE ->
    (the Layout offered or None, the closed windows not filed or None, lines for the log).

    The saved windows none of whose panes is open now are added to the offer file, which an earlier start may
    have left: the file is the offer, so a restart before the click keeps it. A saved window with a pane the offer
    already holds is in it, from a start before the daemon wrote LAYOUT_FILE again, and is not added twice. A
    file this module cannot read whole is set aside with a .bad suffix and said once, and none of it is offered.
    When the offer file cannot be written, the closed windows come back as a Layout not filed, which the Keeper
    keeps in LAYOUT_FILE and file_offer() files later, and the last line says why.
    """
    lines = []
    saved = _read(folder / LAYOUT_FILE, lines)
    offer = _read(folder / OFFER_FILE, lines)
    offered = sessions(offer.windows) if offer else set()
    gone = Layout(saved.saved, tuple(window for window in closed(saved, live_sessions)
                                     if not sessions((window,)) & offered)) if saved else None
    try:
        return file_offer(folder, offer, gone, write), None, lines
    except OSError as failure:
        lines.append(unfiled_line(folder, gone, failure))
        return offer, gone, lines


def file_offer(folder, offer, gone, write):
    """Add the windows of `gone`, a Layout of closed windows or None, to `offer`, the offer filed now or None ->
    the offer filed. A window with a pane the offer already holds is not added twice, and with nothing to add
    nothing is written. Raises OSError when the offer file cannot be written."""
    offered = sessions(offer.windows) if offer else set()
    fresh = tuple(window for window in gone.windows if not sessions((window,)) & offered) if gone else ()
    if not fresh:
        return offer
    filed = Layout(gone.saved, (offer.windows if offer else ()) + fresh)
    write(folder / OFFER_FILE, serialise(filed))
    return filed


def unfiled_line(folder, gone, failure):
    """The log's line for closed windows the offer file could not take."""
    return (f"layout: {folder / OFFER_FILE} not written, {len(gone.windows)} closed windows wait in "
            f"{folder / LAYOUT_FILE} until it is: {failure}")


def identity(offer):
    """The name a Restore or a Dismiss gives the offer it acts on: a digest of its windows as the file holds them,
    so an offer that gains or loses a window, even from the same layout.json, is another offer."""
    return hashlib.sha256(json.dumps(serialise(offer)["windows"], separators=(",", ":")).encode()).hexdigest()


#: An identity() as a request may carry it.
IDENTITY = re.compile(r"[0-9a-f]{64}")


class Refused(Exception):
    """A Restore or Dismiss with no offer to take, and why."""


class Changed(Refused):
    """A Restore or Dismiss of an offer other than the one filed now, `current`, which stays filed."""

    def __init__(self, current):
        super().__init__("the offer changed since the panel showed it")
        self.current = current


def take_offer(folder, named):
    """Take the offer file away for a Restore or a Dismiss of the offer whose identity() is `named`, the one the
    panel showed -> the Layout it held. Raises Refused once it is gone, so a second click, or one after the other
    button, opens nothing: the claim is the file's move, which only one taker wins. Raises Changed, and puts the
    file back, when the offer filed now is another, so a click never takes an offer it did not name."""
    path = folder / OFFER_FILE
    taken = path.with_name(path.name + ".taken")
    try:
        os.replace(path, taken)
    except FileNotFoundError:
        raise Refused("nothing to restore: the windows were restored or dismissed") from None
    except OSError as failure:
        raise Refused(f"layout: {path} not taken: {failure}") from None
    try:
        data = taken.read_bytes()
        try:
            offer = parse(data)
        except Unusable as reason:
            aside = path.with_name(path.name + ".bad")
            aside.write_bytes(data)
            raise Refused(f"layout: {path} not used, {reason}; set aside as {aside}") from None
        if identity(offer) != named:
            # A link, never a rename: an offer filed since the move is never overwritten.
            try:
                os.link(taken, path)
            except OSError as failure:
                aside = path.with_name(path.name + ".bad")
                aside.write_bytes(data)
                raise Refused(f"layout: {path} changed and not put back: {failure}; set aside as {aside}") from None
            raise Changed(offer)
        return offer
    finally:
        taken.unlink(missing_ok=True)


def put_back(folder, offer, write):
    """File `offer` again after a take whose next step failed, by a link, so an offer filed since is never
    overwritten. Raises OSError when it cannot."""
    path = folder / OFFER_FILE
    staged = path.with_name(path.name + ".back")
    write(staged, serialise(offer))
    try:
        os.link(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _read(path, lines):
    """The Layout in `path`, or None when there is none to use; a file that cannot be used whole is set aside
    and the reason added to `lines`."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as failure:
        lines.append(f"layout: {path} not read: {failure}")
        return None
    try:
        return parse(data)
    except Unusable as reason:
        aside = path.with_name(path.name + ".bad")
        try:
            os.replace(path, aside)
        except OSError as failure:
            lines.append(f"layout: {path} not used, {reason}; not set aside: {failure}")
            return None
        lines.append(f"layout: {path} not used, {reason}; set aside as {aside}")
        return None


#: How long, in seconds, the windows read must leave out the same saved windows before LAYOUT_FILE drops them: a
#: quit closes every window in the seconds before the daemon dies, and those windows are the ones to offer.
SHRINK_HOLD = 15.0


class Keeper:
    """LAYOUT_FILE as the daemon last wrote it, `written` (a Layout, None before the first write), written again
    only when the windows read differ, and a failed write said once per error and tried again at the next rebuild.
    Before the first write, what load() read stands in for `written` below.

    Windows read that drop a written window, none of whose panes is open in them, as closed() says, are smaller,
    and are written only once reads have dropped those same written windows for SHRINK_HOLD seconds. A read that
    drops another set of them starts the wait again; one that also adds a window, or changes a window that stays,
    waits as a whole. Windows read that drop none, a window added or a pane closed, split or resized in a window
    that stays, are written at once."""

    def __init__(self, path, write):
        self.path = path
        self.write = write
        self.written = None
        self.failure = None
        #: (the written windows the reads drop, the monotonic clock when they first did), while a smaller set waits.
        self.shrinking = None
        #: The Layout an earlier daemon left in the file, or None.
        self.loaded = None
        #: Closed windows the start found but the offer file could not take: every write keeps them until filed().
        self.pending = ()
        #: Held while the file is read or written: keep() runs on the daemon's loop, forget() also from a server
        #: thread.
        self.lock = threading.Lock()

    def load(self, offer, unfiled):
        """Read the file an earlier daemon wrote, as what the file holds until this one writes -> lines for the
        log. Until then its windows are what a smaller read waits against, so a window gone in the first seconds
        after a start waits as any drop does, and a daemon restarted while a pane is maximized keeps that tab's
        splits. The windows of `offer`, the Layout offered at start or None, are left out: they are closed, so
        they neither hold a write back nor stay in the file. The windows of `unfiled`, closed windows the offer
        file could not take, or None, stay in every write until filed() says the offer holds them."""
        self.pending = unfiled.windows if unfiled is not None else ()
        lines = []
        saved = _read(self.path, lines)
        offered = sessions(offer.windows) if offer is not None else set()
        self.loaded = None if saved is None else Layout(saved.saved, tuple(
            window for window in saved.windows if not sessions((window,)) & offered))
        return lines

    def hold(self, offer):
        """Keep the windows of `offer`, an offer taken but in no file now, in every write until filed()."""
        with self.lock:
            self.pending = self.pending + offer.windows

    def filed(self, unfiled):
        """The offer file now holds the windows of `unfiled`: they stop staying in the writes, and stop being what
        a read is measured against, as the windows offered at start never were."""
        gone = sessions(unfiled.windows)
        with self.lock:
            self.pending = ()
            for name in ("written", "loaded"):
                held = getattr(self, name)
                if held is not None:
                    setattr(self, name, Layout(held.saved, tuple(
                        window for window in held.windows if not sessions((window,)) & gone)))

    def on_file(self):
        """The windows the file holds as this daemon knows them: what it last wrote, else what it loaded."""
        held = self.written if self.written is not None else self.loaded
        return held.windows if held is not None else ()

    def forget(self, taken):
        """Take the windows of `taken`, an offer a Restore or a Dismiss took, out of the file, so no later start
        offers them again. They closed before this daemon started, so neither `written` nor `loaded` holds them;
        only the file can, until this daemon first writes. Raises OSError when the file cannot be read or written,
        and the caller then keeps the offer: the windows are still in the file."""
        gone = sessions(taken.windows)
        with self.lock:
            try:
                data = self.path.read_bytes()
            except FileNotFoundError:
                return
            try:
                saved = parse(data)
            except Unusable:
                # The next start sets the file aside and offers nothing from it.
                return
            kept = tuple(window for window in saved.windows if not sessions((window,)) & gone)
            if kept != saved.windows:
                self.write(self.path, serialise(Layout(saved.saved, kept)))

    def keep(self, windows, now, clock):
        """Write `windows`, read at `now` in seconds since the epoch, unless they are what the file holds or a
        smaller set still waiting -> a line for the log, or None. `clock` is time.monotonic() at the read: the
        wait runs on it, so a wall clock set forward or back neither ends it early nor stretches it; `now` is
        only the saved time."""
        with self.lock:
            return self._keep(windows, now, clock)

    def _keep(self, windows, now, clock):
        # Closed windows the offer file could not take yet: never dropped while they wait.
        windows = windows + self.pending
        if self.written is not None and windows == self.written.windows:
            self.shrinking = None
            return None
        baseline = self.written if self.written is not None else self.loaded
        dropped = closed(baseline, sessions(windows)) if baseline is not None else ()
        if dropped:
            if self.shrinking is None or self.shrinking[0] != dropped:
                self.shrinking = (dropped, clock)
            if clock - self.shrinking[1] < SHRINK_HOLD:
                return None
        data = serialise(Layout(now, windows))
        try:
            # What the next start could not read whole would be set aside there, and with it every window.
            parse(json.dumps(data).encode())
            self.write(self.path, data)
        except Unusable as reason:
            return self._failed(f"layout: {self.path} not written, it would not read back: {reason}")
        except OSError as failure:
            return self._failed(f"layout: {self.path} not written: {failure}")
        self.written, self.failure, self.shrinking = Layout(now, windows), None, None
        return None

    def _failed(self, line):
        said, self.failure = self.failure, line
        return None if line == said else line


@dataclass(frozen=True)
class SplitStep:
    """One split of a tab being rebuilt: split the pane made `source`-th (the tab's first pane is 0, each step's
    pane the next), with vertical dividers or not, and the new pane, after it, stands for `pane`."""
    source: int
    vertical: bool
    pane: Pane


def splits(tab):
    """The splits that rebuild `tab` from one pane standing for its first. At each split every sibling is made
    first, each split off the one before it so their order holds, then each sibling's own splits: a sibling
    split early would put the next one inside it."""
    steps = []

    def build(node, holder):
        if isinstance(node, Pane):
            return
        holders = [holder]
        for child in node.children[1:]:
            steps.append(SplitStep(holders[-1], node.vertical, panes(child)[0]))
            holders.append(len(steps))
        for child, at in zip(node.children, holders):
            build(child, at)

    build(tab, 0)
    return tuple(steps)


def panes(node):
    """The panes of a tab, or of a split in it, in iTerm2's order."""
    if isinstance(node, Pane):
        return [node]
    return [pane for child in node.children for pane in panes(child)]


def sessions(windows):
    """The session ids of every pane of `windows`."""
    return {pane.session for window in windows for tab in window.tabs for pane in panes(tab)}


def counts(saved):
    """How many windows and panes a Layout holds, as the panel's offer says them."""
    return {"windows": len(saved.windows),
            "panes": sum(len(panes(tab)) for window in saved.windows for tab in window.tabs)}


def closed(saved, live_sessions):
    """The saved windows iTerm2 closed: those none of whose panes' session ids is open now. A window with any
    pane still open stayed, as every window does across a daemon restart while iTerm2 runs."""
    return tuple(window for window in saved.windows
                 if not any(pane.session in live_sessions for tab in window.tabs for pane in panes(tab)))
