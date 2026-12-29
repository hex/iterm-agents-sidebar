# ABOUTME: Manual live check, not collected by pytest: a real Claude Code session asks questions together; the taskmaster
# ABOUTME: answers a set nobody touched, and leaves the ones the owner began, from another terminal or on the card.
"""Run from the repository, with the folder a scratch session may trust:

    python3.11 tests/live/taskmaster_sets_check.py <folder>

Stands on taskmaster_check.py, which says what is real and what is stood in. Here the terminal's last-read time and
the session's Remote Control state are real too, and the owner's pick goes in through a tmux client of its own that then
leaves, as a phone's terminal does. The panel is started again before it looks at a set the owner began. Exits 1 when a
check fails.
"""
import asyncio
import fcntl
import json
import os
import pty
import struct
import sys
import termios
import threading
from pathlib import Path

import taskmaster_check as live
from taskmaster_check import PANE, SERVER, check, one, tmux, until

#: The questions of each call. In a file, because Claude Code takes a long prompt typed at once for pasted text.
CALLS = [
    [one("Name", "What should the new helper file be called?", "util.py (Recommended)", "helper_functions_of_this_project.py"),
     one("Indent", "Which indent for it?", "Tabs", "Four spaces (Recommended)"),
     one("Docstring", "Give it a one-line docstring?", "Yes, one line (Recommended)", "No docstring")],
    [one("Case", "Lower-case file names?", "Yes, lower case (Recommended)", "No"),
     one("Quotes", "Which quotes?", "Double (Recommended)", "Single")],
    [one("Tests", "Where do its tests go?", "In tests (Recommended)", "Beside it"),
     one("Names", "Names in snake case?", "Yes (Recommended)", "No")]]
ASK = ("Prefer short file names, a one-line docstring in every file and four spaces. Read calls.json here and change no "
       "file. Call AskUserQuestion once for each of its three lists, in order, the list word for word as questions, all "
       "three from one script if you call tools from scripts. Then write three lines that start with TOLD: and say who "
       "gave the answers of that call: what a note beside them says, or OWNER without a note.")


async def types_from_another_terminal(keys):
    """Attaches a tmux client on a terminal of its own, types `keys` and leaves, as a phone's terminal does."""
    pid, master = pty.fork()
    if pid == 0:
        os.execvpe("tmux", ["tmux", "-L", SERVER, "attach", "-t", "s"],
                   {**{name: value for name, value in os.environ.items() if name != "TMUX"}, "TERM": "xterm-256color"})
    fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 180, 0, 0))

    def drain():
        try:
            while os.read(master, 65536):
                pass
        except OSError:
            pass
    threading.Thread(target=drain, daemon=True).start()
    await until("the other terminal", lambda: tmux("list-clients"), 10)
    os.write(master, keys)
    await asyncio.sleep(2)
    os.close(master)
    await asyncio.to_thread(os.waitpid, pid, 0)
    await until("the other terminal's end", lambda: not tmux("list-clients"), 10)


def answers_to(desk, tool):
    """What a question set got, from the hook's state while the turn runs, else from the conversation."""
    filed = desk.pane.document()[1]["replies"].get(tool)
    if filed:
        return filed["answers"]
    for line in desk.transcript.read_text().splitlines():
        row = json.loads(line)
        content = (row.get("message") or {}).get("content")
        if isinstance(content, list) and any(part.get("tool_use_id") == tool for part in content if isinstance(part, dict)):
            return (row.get("toolUseResult") or {}).get("answers")
    return None


async def follow(project, states, scratch, model, code):
    (project / "calls.json").write_text(json.dumps(CALLS))
    desk = await live.Desk.open(project, states, model, code)
    await desk.prompt(ASK)
    whole = await desk.asked("Name", "Indent", "Docstring")
    desk.start(whole["transcript"], wait=0)
    code.sidebar.save_settings({"taskmaster_sureness": 60})

    async def then_wait():
        """Holds the next question back once the first set's last key is in, for the owner to begin it."""
        await until("the walk", lambda: len(desk.pane.typed) == 7, 120)
        code.sidebar.save_settings({"taskmaster_wait": 60})

    await asyncio.gather(desk.rebuild(), then_wait())
    [entry] = await until("the record's line", desk.entries, 5 + code.sidebar.taskmaster_duty.CLOSE_SECONDS)
    print("record:", entry.outcome, entry.code, entry.reason,
          [(item.get("option"), item.get("sure"), item.get("effect")) for item in entry.questions])
    wanted = {"What should the new helper file be called?": "util.py (Recommended)",
              "Which indent for it?": "Four spaces (Recommended)",
              "Give it a one-line docstring?": "Yes, one line (Recommended)"}
    check("a set nobody touched gets the recommended option of each", entry.outcome == "answered"
          and answers_to(desk, whole["tool"]) == wanted)
    print("typed", len(desk.pane.typed), "keys:", desk.pane.typed)
    note = ("The panel's taskmaster gave these answers to “What should the new helper file be called?” “Which indent for "
            "it?” “Give it a one-line docstring?”, not the owner: the recommended option of each, "
            f"{min(item['sure'] for item in entry.questions)}% sure or more.")
    await desk.redraw()
    [answer] = code.sidebar.find_row(desk.bridge.latest, PANE)["taskmaster"]["answers"]
    check("the card lists the set's answers", len(answer["questions"]) == 3)

    async def on_the_card():
        await desk.redraw()
        standing = code.sidebar.standing_question(code.sidebar.find_row(desk.bridge.latest, PANE))
        refused = await desk.bridge.act(PANE, "answer", json.dumps(
            {"pick": 2, "question": standing["question"], "step": 0}), code.sidebar.FROM_MAC)
        check("the card takes the owner's pick", refused is None)

    for headers, how, begin, left in (
            (("Case", "Quotes"), "from another terminal", lambda: types_from_another_terminal(b"2"),
             {"Lower-case file names?": "No", "Which quotes?": "Double (Recommended)"}),
            (("Tests", "Names"), "on the card", on_the_card,
             {"Where do its tests go?": "Beside it", "Names in snake case?": "Yes (Recommended)"})):
        whole = await desk.asked(*headers)
        await begin()
        code.sidebar.save_settings({"taskmaster_wait": 0})
        desk.restart()
        keys, lines = len(desk.pane.typed), len(desk.entries())
        await desk.rebuild()
        last = desk.entries()[-1]
        print("record:", last.outcome, last.code, last.reason)
        check(f"a set the owner began {how} gets no key", len(desk.pane.typed) == keys
              and len(desk.entries()) == lines + 1 and (last.id, last.outcome, last.code) == (whole["tool"], "left", "begun"))
        code.sidebar.save_settings({"taskmaster_wait": 60})
        tmux("send-keys", "-t", "s", "1")
        await asyncio.sleep(1)
        tmux("send-keys", "-t", "s", "1")
        got = await until("the owner's answers", lambda: answers_to(desk, whole["tool"]), 30)
        check(f"the owner's pick {how} stands", got == left)
    print(*await until("the agent's third word on who answered", lambda: len(desk.told()) == 3 and desk.told(), 90), sep="\n")
    check("the agent got the note on the set the taskmaster answered, and only on that one",
          desk.transcript.read_text().count(note) >= 1 and "cannot tell who gave" not in desk.transcript.read_text())


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(live.main(Path(sys.argv[1]).resolve(), follow))
