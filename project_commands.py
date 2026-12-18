# ABOUTME: Reads a project's own Claude Code slash commands from its .claude folder, for the project's cards.
# ABOUTME: The files are untrusted: a name becomes keystrokes, so only a strict pattern passes and nothing is repaired.
import errno
import os
import re
import stat
from dataclasses import dataclass

#: How many folders deep under .claude/commands a command is still read.
FOLDER_DEPTH = 3
#: The most commands a card offers.
COUNT_LIMIT = 64
#: The largest file read; a larger one is dropped whole.
FILE_LIMIT = 64 * 1024
#: The most of a description a card's menu shows.
DESCRIPTION_LIMIT = 80
#: One folder or file name in a command's name, ASCII only: the name is typed into a pane.
NAME_PART = re.compile(r"[A-Za-z0-9_-]+")
#: The longest name typed.
NAME_LIMIT = 64
#: Names the card's menu types itself (page.html HOUSEKEEPING); a project's own of that name is not offered.
MENU_NAMES = frozenset({"compact", "rotate", "clear"})
#: Names a project's own command or skill never runs under, so none of that name is offered: Claude Code lets a
#: project's replace a built-in command or bundled skill of its name but not an alias, and does not load ship,
#: ship-local or steward. The aliases are every one the commands reference, https://code.claude.com/docs/en/commands,
#: names, those it gives as "Also available as" included, and the rest are from the skills reference,
#: https://code.claude.com/docs/en/skills ("Resolve skills that share a name"), both read on 2026-12-15.
NAMES_CLAUDE_CODE_KEEPS = frozenset({
    "allowed-tools", "android", "app", "bashes", "bg", "checkpoint", "checkup", "continue", "cost", "ios", "new",
    "peers", "proactive", "quit", "rc", "release-notes", "reset", "review", "routines", "settings", "share",
    "ship:review", "ship:steward", "stats", "tp", "ultrareview", "undo", "update",
    "ship", "ship-local", "steward",
})
#: Claude Code keeps this name, and every name under it, for skills synced from claude.ai, and loads no project
#: command or skill of it (the skills reference, as above).
SYNCED_NAMESPACE = "anthropic-skills"
#: The skill folder Claude Code keeps for skills synced from claude.ai, in any letter case (the skills reference).
SYNCED_FOLDER = "synced"
#: Where a command's body takes what is typed after its name: all of it, or one word by position.
ARGUMENT_PLACE = re.compile(r"\$(ARGUMENTS|[0-9])")
#: A YAML comment after a plain value: a # with white space before it, to the end of the line.
TRAILING_COMMENT = re.compile(r"[ \t]+#.*")
#: What the system answers for a path through a link it cannot follow: one that loops, or one whose target has a name
#: too long for the file system. The scan passes over such a path, as over one that is not there.
UNFOLLOWED_LINK = frozenset({errno.ELOOP, errno.ENAMETOOLONG})
#: The words a boolean field reads false by, in any letter case: Claude Code's skills reference, Frontmatter reference
#: (https://code.claude.com/docs/en/skills, read 2026-12-15), takes yes, no, on, off, 1 and 0 besides true and false.
FALSE_WORDS = frozenset({"false", "no", "off", "0"})


@dataclass(frozen=True)
class Command:
    """One slash command a project defines: typed as "/" + name. A command that takes an argument
    is typed without Return, so the argument can be added in the pane."""
    name: str
    description: str | None
    takes_argument: bool


def has_command_shape(parts):
    """Whether a name made of `parts`, joined by colons, is one a card may type: each part a NAME_PART and the whole at
    most NAME_LIMIT characters."""
    return all(NAME_PART.fullmatch(part) for part in parts) and len(":".join(parts)) <= NAME_LIMIT


def _inside(path, project):
    """Whether `path`, its links followed, is in `project` (itself resolved)."""
    return os.path.realpath(path).startswith(project + os.sep)


def _is_folder(entry):
    """Whether a scanned entry is a folder once its links are followed; an unfollowed link, or one that leads
    through a file or a folder this user cannot read, is not."""
    try:
        return entry.is_dir()
    except (NotADirectoryError, PermissionError):
        return False
    except OSError as error:
        if error.errno not in UNFOLLOWED_LINK:
            raise
        return False


def _entries(folder):
    """-> the entries of `folder` by name, or none when it is missing, not a folder, one this user cannot read,
    or an unfollowed link."""
    try:
        return sorted(os.scandir(folder), key=lambda entry: entry.name)
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return []
    except OSError as error:
        if error.errno not in UNFOLLOWED_LINK:
            raise
        return []


def _command_files(folder, project, parts=()):
    """-> (name parts, path) of every .md file under `folder`, at most FOLDER_DEPTH folders down,
    each inside `project` once its links are followed."""
    found = []
    for entry in _entries(folder):
        if not _inside(entry.path, project):
            continue
        if _is_folder(entry):
            if len(parts) < FOLDER_DEPTH:
                found += _command_files(entry.path, project, parts + (entry.name,))
        elif entry.name.endswith(".md"):
            found.append((parts + (entry.name[:-3],), entry.path))
    return found


def front_matter(text):
    """-> ({key: text value}, {key: value as written}, body) of a Markdown file with YAML front matter.

    Only the plain scalars a command's fields are: `key: value`, quoted or not, and a
    folded or literal block (`key: >` with indented lines under it), joined by spaces.
    The second map holds each value before its quotes are taken off; a block's is the same in both.
    No front matter: no fields, and the whole text is the body."""
    lines = text.split("\n")
    if lines[0].strip() != "---" or "---" not in (line.strip() for line in lines[1:]):
        return {}, {}, text
    end = next(at for at in range(1, len(lines)) if lines[at].strip() == "---")
    fields, written, key = {}, {}, None
    for line in lines[1:end]:
        if key and line[:1] in (" ", "\t"):
            fields[key] = written[key] = (fields[key] + " " + line.strip()).strip()
            continue
        key = None
        name, colon, value = line.partition(":")
        if not colon or not name.strip() or name[:1] in (" ", "\t", "#", "-"):
            continue
        value = value.strip()
        if value[:1] in (">", "|"):
            key, value = name.strip(), ""
        written[name.strip()] = value
        fields[name.strip()] = value if key else _unquoted(value)
    return fields, written, "\n".join(lines[end + 1:])


def _unquoted(value):
    """A plain scalar's text: inside its quotes when it is quoted whole, else as it stands."""
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def _is_false(value):
    """Whether a boolean field's value, as written, reads false as Claude Code reads a boolean: false, no, off or 0 in
    any letter case, quoted or not, with any YAML comment after it taken off first."""
    return _unquoted(TRAILING_COMMENT.sub("", value)).lower() in FALSE_WORDS


def _shown(text):
    """Text from a project file as a card shows it: printable characters only, clipped; None when none are left."""
    return "".join(ch for ch in text if ch.isprintable())[:DESCRIPTION_LIMIT] or None


def _text(path):
    """-> the text of a regular UTF-8 file of at most FILE_LIMIT bytes, or None for anything else:
    a pipe or device (never opened), a larger file, one that is not UTF-8, one this user cannot read,
    an unfollowed link or one that leads through a file."""
    try:
        if not stat.S_ISREG(os.stat(path).st_mode):
            return None
        with open(path, "rb") as file:
            data = file.read(FILE_LIMIT + 1)
    except (FileNotFoundError, NotADirectoryError, PermissionError):
        return None
    except OSError as error:
        if error.errno not in UNFOLLOWED_LINK:
            raise
        return None
    if len(data) > FILE_LIMIT:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _read(name, path, skill):
    """-> the Command a file defines, or None when it is not one this panel reads or a skill
    is not user-invocable."""
    text = _text(path)
    if text is None:
        return None
    fields, written, body = front_matter(text)
    if skill and _is_false(written.get("user-invocable", "")):
        return None
    takes_argument = bool(fields.get("argument-hint")) or bool(ARGUMENT_PLACE.search(body))
    return Command(name, _shown(fields.get("description", "")), takes_argument)


def _skill_files(folder, project):
    """-> (name parts, path) of every skills/<name>/SKILL.md under `folder`, inside `project` once its
    links are followed."""
    return [((entry.name,), os.path.join(entry.path, "SKILL.md")) for entry in _entries(folder)
            if _is_folder(entry) and os.path.isfile(os.path.join(entry.path, "SKILL.md"))
            and _inside(os.path.join(entry.path, "SKILL.md"), project)]


def scan(project):
    """-> the commands `project` defines in .claude/commands and .claude/skills, alphabetical, at most COUNT_LIMIT.

    Claude Code names a command by its path, one colon per folder, and a skill by its folder;
    a name: field changes neither. A skill that is not user-invocable is no slash command. The home
    folder offers none: its .claude holds the user's own commands, not a project's."""
    project = os.path.realpath(project)
    if project == os.path.realpath(os.path.expanduser("~")):
        return []
    claude = os.path.join(project, ".claude")
    found = {}
    for parts, path, skill in ([(parts, path, True) for parts, path
                                in _skill_files(os.path.join(claude, "skills"), project)]
                               + [(parts, path, False) for parts, path
                                  in _command_files(os.path.join(claude, "commands"), project)]):
        name = ":".join(parts)
        if not has_command_shape(parts):
            continue
        # Claude Code compares names in any letter case (the skills reference, as above).
        folded = name.lower()
        if folded in MENU_NAMES or folded in NAMES_CLAUDE_CODE_KEEPS:
            continue
        if folded == SYNCED_NAMESPACE or folded.startswith(SYNCED_NAMESPACE + ":"):
            continue
        if skill and folded == SYNCED_FOLDER:
            continue
        command = _read(name, path, skill)
        if command is None:
            continue
        known = found.get(name)
        found[name] = command if known is None else Command(
            name, known.description or command.description, known.takes_argument or command.takes_argument)
    return sorted(found.values(), key=lambda command: command.name)[:COUNT_LIMIT]
