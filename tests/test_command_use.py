# ABOUTME: Checks how often each slash command was typed in each project folder, counted from a prompt history each test
# ABOUTME: writes itself in Claude Code's shape: one JSON object a line, appended as each prompt is typed.
import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from command_use import CommandUse  # noqa: E402


def typed(project, display):
    """One line of the history as Claude Code appends it for a prompt typed in `project`."""
    return json.dumps({"display": display, "pastedContents": {}, "project": str(project),
                       "sessionId": "test-session", "timestamp": 1789480000000}) + "\n"


def append(path, text):
    with open(path, "a", encoding="utf-8") as file:
        file.write(text)


def test_each_command_typed_in_a_folder_is_counted_there_by_its_name(tmp_path):
    """A command typed with arguments counts under its name; a plain prompt, a typed path, a bare slash and a word of
    the wrong shape count as nothing."""
    alpha, bravo = tmp_path / "alpha", tmp_path / "bravo"
    history = tmp_path / "history.jsonl"
    history.write_text("".join([
        typed(alpha, "/deploy"),
        typed(alpha, "/deploy staging --now"),
        typed(alpha, "/db:migrate add-users"),
        typed(alpha, "fix the build"),
        typed(alpha, "/Users/example/notes.md is wrong"),
        typed(alpha, "/"),
        typed(alpha, "/ deploy"),
        typed(alpha, "/v1.2 is out"),
        typed(alpha, "/" + "a" * 65),
        typed(alpha, "/" + "a" * 64),
        typed(bravo, "/deploy"),
        typed(bravo, "/lint\nthe whole tree"),
    ]))
    use = CommandUse(history)
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 2, "db:migrate": 1, "a" * 64: 1}
    assert use.uses(bravo) == {"deploy": 1, "lint": 1}
    assert use.uses(tmp_path / "charlie") == {}


def test_a_line_that_is_not_a_prompt_record_is_counted_unread_once(tmp_path):
    """Not JSON, not an object, no project, a display that is no string, and a project that is no path: five lines
    unread, the one prompt among them counted, and none of them unread again on the next read."""
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    history.write_text("".join([
        "not json at all\n",
        "[1, 2]\n",
        json.dumps({"display": "/deploy"}) + "\n",
        json.dumps({"project": str(alpha), "display": 5}) + "\n",
        typed(str(alpha) + "\0", "/deploy"),
        typed(alpha, "/deploy"),
    ]))
    use = CommandUse(history)
    assert use.read() == 5
    assert use.uses(alpha) == {"deploy": 1}
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 1}


def test_a_line_still_being_written_is_counted_once_its_newline_arrives(tmp_path):
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    lint = typed(alpha, "/lint")
    history.write_text(typed(alpha, "/deploy") + lint[:20])
    use = CommandUse(history)
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 1}
    append(history, lint[20:-1])
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 1}
    append(history, "\n")
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 1, "lint": 1}


def test_a_read_takes_only_what_was_appended_since_the_last(tmp_path):
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    history.write_text(typed(alpha, "/deploy") + typed(alpha, "/lint"))
    use = CommandUse(history)
    use.read()
    append(history, typed(alpha, "/deploy now"))
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 2, "lint": 1}
    assert use.read() == 0
    assert use.uses(alpha) == {"deploy": 2, "lint": 1}


def test_a_history_replaced_by_another_file_is_counted_from_its_start(tmp_path):
    """The new file is longer than what was read of the old, so only its inode tells them apart."""
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    history.write_text(typed(alpha, "/deploy"))
    use = CommandUse(history)
    use.read()
    replacement = tmp_path / "replacement.jsonl"
    replacement.write_text(typed(alpha, "/lint") + typed(alpha, "/lint") + typed(alpha, "/build"))
    os.replace(replacement, history)
    assert use.read() == 0
    assert use.uses(alpha) == {"lint": 2, "build": 1}


def test_a_history_shorter_than_what_was_read_is_counted_from_its_start(tmp_path):
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    history.write_text(typed(alpha, "/deploy") + typed(alpha, "/deploy") + typed(alpha, "/lint"))
    use = CommandUse(history)
    use.read()
    inode = history.stat().st_ino
    with open(history, "w", encoding="utf-8") as file:
        file.write(typed(alpha, "/build"))
    assert history.stat().st_ino == inode
    assert use.read() == 0
    assert use.uses(alpha) == {"build": 1}


def test_a_missing_history_has_no_counts_and_is_no_error(tmp_path):
    alpha = tmp_path / "alpha"
    history = tmp_path / "history.jsonl"
    use = CommandUse(history)
    assert use.read() == 0
    assert use.uses(alpha) == {}
    history.write_text(typed(alpha, "/deploy"))
    use.read()
    history.unlink()
    assert use.read() == 0
    assert use.uses(alpha) == {}


def test_a_history_that_cannot_be_read_is_the_callers_error(tmp_path):
    (tmp_path / "history.jsonl").mkdir()
    with pytest.raises(IsADirectoryError):
        CommandUse(tmp_path / "history.jsonl").read()


def test_a_folder_reached_through_a_link_counts_as_the_folder_it_leads_to(tmp_path):
    """Typed in the folder and through a link to it, and asked for either way: one count."""
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "link"
    os.symlink(real, link)
    history = tmp_path / "history.jsonl"
    history.write_text(typed(real, "/deploy") + typed(link, "/deploy") + typed(link, "/lint"))
    use = CommandUse(history)
    use.read()
    assert use.uses(real) == {"deploy": 2, "lint": 1}
    assert use.uses(link) == {"deploy": 2, "lint": 1}
