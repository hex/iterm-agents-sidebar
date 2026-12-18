#!/usr/bin/env python3
"""The note a session writes about its own work, for the Agents sidebar.

ABOUTME: One JSON file per session: task title, percent, activity, done.
ABOUTME: Run by the agent itself; the hook tells it when and how.

    task.py --session <id> begin --title "Fix the login bug"
    task.py --session <id> report --activity "Reading code" --percent 35
    task.py --session <id> report --activity "Assessing task" --unknown

Self-reported, not measured. What keeps it honest is the time of the last
report, which the panel shows, and that a new request starts a new task.
A hundred percent means done and locks the task; more work needs `begin`.
"""
import argparse
import fcntl
import json
import os
import re
import sys
import time
import uuid

TASKS_DIR = os.path.expanduser("~/.claude/agents-sidebar-tasks")
TITLE_WIDTH = 80
ACTIVITY_WIDTH = 40

_SESSION = re.compile(r"^[A-Za-z0-9._-]+$")
#: Control characters and the bidi overrides that could make a label read as
#: something else on the card.
_UNPRINTABLE = re.compile(r"[\x00-\x1f\x7f‪-‮⁦-⁩]")


def clean(text, width):
    return _UNPRINTABLE.sub("", text)[:width].strip()


def note_path(session_id):
    return os.path.join(TASKS_DIR, f"{session_id}.json")


def lock_path(session_id):
    """Held around every read-then-write of the note and its removal at
    SessionEnd. A sibling file, because the write renames a new note over
    the old one and a lock on the note itself would go with it."""
    return os.path.join(TASKS_DIR, f"{session_id}.lock")


def read_note(path):
    """The note at path, or None when there is none or it cannot be read."""
    try:
        with open(path, encoding="utf-8") as fh:
            note = json.load(fh)
    except (OSError, ValueError):
        return None
    return note if isinstance(note, dict) and "task" in note else None


def write_note(path, note):
    """Whole and then renamed into place: the daemon reads on a timer."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = f"{path}.{os.getpid()}"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(note, fh)
    os.replace(tmp, path)


def begin(title, now):
    title = clean(title, TITLE_WIDTH)
    if not title:
        raise ValueError("title is empty")
    return {"task": uuid.uuid4().hex, "title": title, "activity": None,
            "percent": None, "done": False, "ts": round(now)}


def report(note, activity, percent, now):
    if note is None:
        raise ValueError("no task yet: run begin first")
    if note.get("done"):
        raise ValueError("task is done: begin a new one for more work")
    activity = clean(activity, ACTIVITY_WIDTH)
    if not activity:
        raise ValueError("activity is empty")
    # An int and not a bool or a fraction: the MCP tool passes the model's JSON as it came.
    if percent is not None and (type(percent) is not int or not 0 <= percent <= 100):
        raise ValueError("percent must be 0 to 100")
    done = percent == 100
    return dict(note, activity="Complete" if done else activity, percent=percent,
                done=done, ts=round(now))


def update_note(session_id, change):
    """Read the session's note, pass it through `change` and write what comes
    back, all under the session's lock, so two writers never lose each
    other's report. -> the note written.

    Raises ValueError for a session id that is not a plain token or a change
    that refuses, OSError when the note cannot be read or written.
    """
    if not _SESSION.match(session_id):
        raise ValueError("session id must be a plain token")
    path = note_path(session_id)
    os.makedirs(TASKS_DIR, mode=0o700, exist_ok=True)
    with open(lock_path(session_id), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        note = change(read_note(path))
        write_note(path, note)
    return note


def parse(argv):
    parser = argparse.ArgumentParser(prog="task.py", add_help=True)
    parser.add_argument("--session", required=True)
    verbs = parser.add_subparsers(dest="verb", required=True)
    b = verbs.add_parser("begin")
    b.add_argument("--title", required=True)
    r = verbs.add_parser("report")
    r.add_argument("--activity", required=True)
    how = r.add_mutually_exclusive_group(required=True)
    how.add_argument("--percent", type=int)
    how.add_argument("--unknown", action="store_true")
    return parser.parse_args(argv)


def main(argv):
    try:
        args = parse(argv)
    except SystemExit as error:
        return int(error.code or 0)
    def change(note):
        if args.verb == "begin":
            return begin(args.title, time.time())
        return report(note, args.activity, None if args.unknown else args.percent, time.time())

    try:
        note = update_note(args.session, change)
    except (ValueError, OSError) as error:
        print(f"task.py: {error}", file=sys.stderr)
        return 1
    print(json.dumps(note))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
