# ABOUTME: How often each slash command was typed in each project folder, counted from Claude Code's prompt history.
# ABOUTME: The history holds every prompt and paste typed: no line's text is ever logged, printed or put in an error.
import json
import os
import re
import threading
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

import project_commands

#: Claude Code appends one JSON object here per prompt typed: display, the prompt as typed, and project, the folder
#: its session runs in, among others.
PROMPT_HISTORY = Path.home() / ".claude" / "history.jsonl"
#: A prompt that types a slash command: the slash, then the command's name up to the first white space.
TYPED_COMMAND = re.compile(r"/(\S*)")


class CommandUse:
    """How often each slash command was typed in each project folder, read from a prompt history as it grows."""

    def __init__(self, path=None):
        #: The history read; None reads PROMPT_HISTORY as it is at each read.
        self._path = path
        #: Held for a whole read: the daemon reads from a worker thread, and its rebuilds may overlap.
        self._lock = threading.Lock()
        #: The (device, inode) of the history last read, and the byte after the last complete line read of it.
        self._file = None
        self._offset = 0
        #: Folder, its links followed -> {command name: times typed}. A read replaces it whole and never changes a
        #: mapping in it, so what uses() hands out stays as it was.
        self._counts = {}

    @property
    def path(self):
        """The history this reads."""
        return PROMPT_HISTORY if self._path is None else self._path

    def read(self) -> int:
        """Counts what was appended to the history since the last read -> how many complete lines of it could not be
        read. A line with no newline yet is left for the next read. A history replaced by another file, or now shorter
        than what was read, is counted again from its start; a missing one has no counts. Any other OSError is the
        caller's."""
        with self._lock:
            try:
                history = open(self.path, "rb")
            except FileNotFoundError:
                self._file, self._offset, self._counts = None, 0, {}
                return 0
            with history:
                status = os.fstat(history.fileno())
                same = (status.st_dev, status.st_ino) == self._file and status.st_size >= self._offset
                offset = self._offset if same else 0
                history.seek(offset)
                data = history.read()
            end = data.rfind(b"\n") + 1
            if same and not end:
                return 0
            counts = {folder: dict(names) for folder, names in self._counts.items()} if same else {}
            unread = _count(data[:end], counts)
            self._file, self._offset, self._counts = (status.st_dev, status.st_ino), offset + end, counts
            return unread

    def uses(self, project) -> Mapping[str, int]:
        """-> how many times each command was typed in `project`, by name, its links followed as the history's are;
        empty for a folder the history has no command in."""
        return MappingProxyType(self._counts.get(os.path.realpath(project), {}))


def _count(lines, counts):
    """Adds each command typed in `lines`, complete lines of the history, to `counts` -> how many of them could not be
    read. Each distinct project is resolved once: a history holds a few dozen over tens of thousands of lines."""
    unread = 0
    folders = {}
    for line in lines.split(b"\n")[:-1]:
        try:
            project, display = _prompt(line)
            name = _command(display)
            if name is None:
                continue
            if project not in folders:
                folders[project] = os.path.realpath(project)
        except ValueError:
            unread += 1
            continue
        names = counts.setdefault(folders[project], {})
        names[name] = names.get(name, 0) + 1
    return unread


def _prompt(line):
    """-> (project, display) of one history line. ValueError for a line that is not JSON, not an object, or lacks
    either as a string."""
    entry = json.loads(line)
    if not isinstance(entry, dict) or not isinstance(entry.get("project"), str) \
            or not isinstance(entry.get("display"), str):
        raise ValueError("not a prompt record")
    return entry["project"], entry["display"]


def _command(display):
    """The name of the command a prompt typed, or None for a prompt that types none: one not starting with a slash,
    or whose first word has no command's shape, as a typed path like /Users/... has not."""
    typed = TYPED_COMMAND.match(display)
    if typed is None or not project_commands.has_command_shape(typed.group(1).split(":")):
        return None
    return typed.group(1)
