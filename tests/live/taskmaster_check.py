# ABOUTME: Manual live check, not collected by pytest: a real Claude Code session asks, the taskmaster answers while the
# ABOUTME: owner is away, the agent is told, and the snapshot gives back every file. The owner's return stops it, but on Instant.
"""Run from the repository, with the folder a scratch session may trust:

    python3.11 tests/live/taskmaster_check.py <folder>

Starts Claude Code in a tmux server of its own, in a new folder inside <folder>, a git repository once the session
runs, with this checkout's hook and the daemon's own Bridge over that pane. The hook and the daemon run under a home folder of the check's own, so
the installed panel sees none of it. The session and the model's calls use the login Claude Code is on.

Real: Claude Code, its question, the hook, the model's verdict, the wait of 5 minutes, the card's answer path, the
snapshot, the record and the note. Stood in: iTerm2 (keys go to tmux), the reading of whether the owner is away, the
session's report of its empty prompt box, and the age of the second question. Exits 1 when a check fails.
"""
import asyncio
import hashlib
import json
import os
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
OWNERS_HOME = os.environ["HOME"]
HOOK = ROOT / "plugin/hooks-handlers/emit-state.py"
EVENTS = ("SessionStart", "UserPromptSubmit", "PreToolUse", "PermissionRequest", "PostToolUse", "Stop")
SERVER = f"taskmaster-check-{os.getpid()}"
PANE = "pane-1"
ASK = ("Prefer short file names, and give every file a docstring. Do nothing to any file now. First call the "
       "AskUserQuestion tool once with exactly this one pick-one question, labels word for word, header Name: 'What "
       "should the new helper file be called?', options 'util.py (Recommended)' and "
       "'helper_functions_of_this_project.py'. After the answer, write one line that starts with TOLD: and says who "
       "gave the answer, from any note that came with it, or says OWNER when no note came. Then call the tool once "
       "more, with exactly this pick-one question, header Case: 'Lower-case file names?', options 'Yes, lower "
       "case (Recommended)' and 'No'. After that answer, write a second line that starts with TOLD: in the same way. "
       "Then write the line 'The files here use four spaces.' and call the tool a third time, with exactly this "
       "pick-one question, header Indent: 'Which indent for the helper file?', options 'Four spaces (Recommended)' and "
       "'Tabs'. After that answer, write a third line that starts with TOLD: in the same way. Then stop.")


def run(*args, cwd=None):
    return subprocess.run([str(arg) for arg in args], cwd=cwd, capture_output=True, text=True, check=True).stdout


def tmux(*args):
    return run("tmux", "-L", SERVER, "-f", "/dev/null", *args)


def new_repository(root):
    """Makes `root` a repository with work in every state a snapshot has to keep."""
    run("git", "init", "-q", "-b", "main", cwd=root)
    for key, value in ("user.name", "Alice"), ("user.email", "alice@example.com"):
        run("git", "config", key, value, cwd=root)
    (root / ".gitignore").write_text(".claude/\nignored\n")
    for name in "kept", "staged", "edited", "gone":
        (root / name).write_text(f"{name}\n")
    run("git", "add", "-A", cwd=root)
    run("git", "commit", "-qm", "Start", cwd=root)
    (root / "staged").write_text("staged work\n")
    run("git", "add", "staged", cwd=root)
    (root / "staged").write_text("staged work, then edited\n")
    (root / "edited").write_text("edited work\n")
    (root / "gone").unlink()
    (root / "sub").mkdir()
    (root / "sub/program").write_bytes(b"\x00\xff binary")
    (root / "sub/program").chmod(0o755)
    (root / "sub/lines").write_bytes(b"one\r\ntwo\r\n")
    (root / "link").symlink_to("sub/program")
    (root / "ignored").write_text("private\n")


def files_of(root):
    """{path: its kind and content} for every file git does not ignore."""
    names = run("git", "ls-files", "-co", "--exclude-standard", "-z", cwd=root).split("\0")
    found = {}
    for name in sorted({name for name in names if name}):
        path = root / name
        if path.is_symlink():
            found[name] = os.readlink(path)
        elif path.exists():
            found[name] = (path.stat().st_mode & 0o111 != 0, hashlib.sha256(path.read_bytes()).hexdigest())
    return found


def git_state(root):
    """What an answer must leave as it was: the index, the branches and what git says of the files."""
    return ((root / ".git/index").read_bytes(), run("git", "branch", "-v", cwd=root),
            run("git", "status", "--porcelain", cwd=root))


class Pane:
    """The iTerm2 session the daemon types into, over a tmux pane."""
    session_id = PANE

    def __init__(self, folder, states, emit_state, pid):
        self.folder, self.states, self.emit_state, self.pid = folder, states, emit_state, pid
        self.typed = []

    def document(self):
        """(conversation id, what the hook keeps of it), or (None, None) before the session's first event."""
        found = [path for path in self.states.iterdir() if path.is_file() and not path.name.startswith(".")
                 and "." not in path.name]
        return (found[0].name, json.loads(found[0].read_text())) if found else (None, None)

    async def async_get_variable(self, name):
        conversation, doc = self.document()
        if name == "path":
            return str(self.folder)
        if name != "user.claudeState" or doc is None:
            return None
        said = {"state": self.emit_state.aggregate(doc), "pid": self.pid, "ts": time.time(), "session": conversation}
        if doc.get("question"):
            said.update(question=doc["question"], blocked_since=round(max(doc["gates"].values())))
        return json.dumps(said)


def typing_pane(base):
    """Pane, answering iterm2.rpc as the tests' stand-in does and passing each write on to tmux."""
    class Typed(Pane, base):
        async def async_send_text(self, text, suppress_broadcast=False):
            self.typed.append(text)
            tmux("send-keys", "-t", "s", "-H", *(f"{byte:02x}" for byte in text.encode()))
    return Typed


async def until(what, holds, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = holds()
        if found:
            return found
        await asyncio.sleep(0.25)
    raise SystemExit(f"FAILED: {what} did not come within {seconds} s\n{tmux('capture-pane', '-p', '-t', 's')}")


def check(what, holds):
    print("ok" if holds else "FAILED", what, flush=True)
    if not holds:
        raise SystemExit(1)


async def main(folder):
    scratch = Path(tempfile.mkdtemp(prefix="taskmaster-", dir=folder))
    home = scratch / "home"
    states = home / ".claude/agents-sidebar-subagents"
    states.mkdir(parents=True)
    # Everything the daemon keeps is under HOME, read when its modules load.
    os.environ["HOME"] = str(home)
    sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "plugin/hooks-handlers")]
    import taskmaster
    from iterm_fakes import TakesKeys
    from test_rebuild import no_status, one_session
    from test_taskmaster_duty import Frames, emit_state, sidebar
    assert str(sidebar.HOOK_STATE_DIR) == str(states), sidebar.HOOK_STATE_DIR

    project = scratch / "project"
    command = f"HOME={shlex.quote(str(home))} {shlex.quote(sys.executable)} {shlex.quote(str(HOOK))}"
    (project / ".claude").mkdir(parents=True)
    (project / ".claude/settings.json").write_text(json.dumps({"hooks": {
        event: [{"hooks": [{"type": "command", "command": f"{command} {event}"}]}] for event in EVENTS}}))
    model = scratch / "claude"
    model.write_text(f'#!/bin/sh\nHOME={shlex.quote(OWNERS_HOME)} exec {shlex.quote(OWNERS_HOME)}/.local/bin/claude "$@"\n')
    model.chmod(0o755)

    left_out = [flag for name in ("CLAUDE_SESSION_DIR", "CLAUDECODE", "TMUX") for flag in ("-u", name)]
    tmux("new-session", "-d", "-x", "180", "-y", "50", "-s", "s", "-c", project,
         shlex.join(["env", *left_out, f"HOME={OWNERS_HOME}", f"{OWNERS_HOME}/.local/bin/claude",
                     "--setting-sources", "project", "--model", "haiku"]))
    try:
        await follow(project, states, scratch, model, SimpleNamespace(
            sidebar=sidebar, taskmaster=taskmaster, emit_state=emit_state, no_status=no_status,
            one_session=one_session, Frames=Frames, TakesKeys=TakesKeys))
    finally:
        tmux("kill-server")
    print("all checks passed;", scratch, "can go")


async def follow(project, states, scratch, model, code):
    sidebar = code.sidebar
    pid = int(tmux("display-message", "-p", "-t", "s", "#{pane_pid}"))
    pane = typing_pane(code.TakesKeys)(project, states, code.emit_state, pid)
    await until("the session's first event", lambda: pane.document()[0], 60)
    # Claude Code asks whether to trust a repository it has not seen, so this one comes once the session runs.
    new_repository(project)
    conversation = pane.document()[0]
    print("session", conversation, "| the Mac's real reading of away:", sidebar.mac_presence.Presence(print).away())

    async def asked(header):
        """The question under that `header` once it stands, as the hook files it."""
        found = await until("the question", lambda: next(
            (one["whole"] for one in pane.document()[1]["asks"].values()
             if one and [asks["header"] for asks in (one.get("whole") or {}).get("questions", ())] == [header]), None), 180)
        print("asked by the tool call", found["tool"])
        return found

    await asyncio.sleep(3)
    # One prompt for both: text typed into a session at rest can meet a dialog of Claude Code's own.
    tmux("send-keys", "-t", "s", "-l", ASK)
    await asyncio.sleep(1)
    tmux("send-keys", "-t", "s", "Enter")
    whole = await asked("Name")
    transcript = Path(whole["transcript"])
    (Path(sidebar.STATUS_DIR)).mkdir(parents=True, exist_ok=True)
    (Path(sidebar.STATUS_DIR) / f"{pid}.json").write_text(json.dumps({
        "session_id": conversation, "transcript_path": str(transcript), "workspace": {"project_dir": str(project)}}))
    sidebar.save_settings({"taskmaster": True, "taskmaster_wait": 5, "sound": False, "notify": False,
                           "tab_colour": False})
    bridge = sidebar.Bridge(None, code.Frames())
    bridge.app = code.one_session(pane)
    bridge.app.get_session_by_id = {PANE: pane}.get
    bridge.status = sidebar.tabstatus.Writer(invoke=code.no_status)
    away = SimpleNamespace(says=lambda: True)
    bridge.mac_presence = SimpleNamespace(away=lambda: away.says())
    bridge.duty.binary = str(model)
    box = bridge.links.root / conversation
    box.mkdir(parents=True, exist_ok=True)

    async def redraw():
        """A rebuild from now: one asked for while another is under way returns before its frame is there."""
        await until("the end of the rebuild under way", lambda: not bridge._rebuilding, 30)
        await bridge.rebuild()

    async def rebuild():
        # In place of the session's mod, which reports its box about once a minute.
        (box / "ready").write_text(conversation)
        (box / "draft.json").write_text('{"draft": false}')
        await redraw()
        if bridge.duty.task:
            await bridge.duty.task

    def entries():
        """The record's decisions, but for one whose keys are still going in."""
        found, _ = code.taskmaster.Record(sidebar.NOTIFIER_APP.parent / "taskmaster.jsonl").entries(conversation)
        return [entry for entry in found if entry.outcome != "typing"]

    def told():
        """The agent's own line on who answered, by its order in the transcript."""
        said = []
        for line in transcript.read_text().splitlines():
            row = json.loads(line)
            for part in (row.get("message") or {}).get("content") or [] if row.get("type") == "assistant" else []:
                if part.get("type") == "text" and "TOLD:" in part["text"]:
                    said.append(part["text"][part["text"].index("TOLD:"):].splitlines()[0])
        return said

    files, state = files_of(project), git_state(project)
    await rebuild()
    check("nothing is typed before the wait is over", pane.typed == [] and entries() == [])
    await asyncio.sleep(max(0, whole["at"] + 300 - time.time()) + 1)
    print("the question has stood for", round(time.time() - whole["at"]), "s")
    await rebuild()
    [entry] = await until("the record's line", entries, 5 + sidebar.taskmaster_duty.CLOSE_SECONDS)
    print("record:", entry.outcome, entry.code, entry.reason,
          [(item.get("option"), item.get("sure"), item.get("effect")) for item in entry.questions])
    check("the question is answered with the recommended option", entry.outcome == "answered" and [
        item["option"] for item in entry.questions] == ["util.py (Recommended)"])
    await until("the end of the question", lambda: whole["tool"] not in pane.document()[1]["asks"], 30)
    note = ("The panel's taskmaster gave this answer, not the owner: the recommended option, "
            f"{entry.questions[0]['sure']}% sure. The owner lets it decide what can be undone and merges into the local main branch.")
    await until("the note in the transcript", lambda: note in transcript.read_text(), 30)
    check("the agent's transcript holds the note", True)
    check("the hook took the marker", not (box / f"taskmaster-{whole['tool']}.json").exists())
    check("the files, the index and the branches are as they were",
          files_of(project) == files and git_state(project) == state)
    back = scratch / "back"
    run("git", "worktree", "add", "-q", "--detach", back, entry.snapshot.commit, cwd=project)
    check("the snapshot gives back every file byte for byte, and no ignored one",
          files_of(back) == files and not (back / "ignored").exists())
    await redraw()
    [answer] = sidebar.find_row(bridge.latest, PANE)["taskmaster"]["answers"]
    check("the card lists the answer", answer["id"] == whole["tool"] and len(answer["questions"]) == 1)

    def noted():
        """How many lines of the transcript hold a note that the taskmaster answered."""
        return sum("The panel's taskmaster gave this answer" in line for line in transcript.read_text().splitlines())

    keys = len(pane.typed)
    again = await asked("Case")
    path = states / conversation
    doc = json.loads(path.read_text())
    doc["asks"][again["tool"]]["whole"]["at"] -= 600
    doc["gates"][again["tool"]] -= 600
    path.write_text(json.dumps(doc))
    # The daemon has seen the question at its real age by now.
    bridge.duty.sets.clear()
    judged = code.sidebar.taskmaster_duty.Stage.JUDGED
    away.says = lambda: not any(asked.stage is judged for asked in bridge.duty.sets.values())
    await rebuild()
    check("the owner's return after the verdict types nothing and leaves the question",
          any(asked.stage is judged for asked in bridge.duty.sets.values()) and len(pane.typed) == keys
          and len(entries()) == 1 and pane.document()[1]["asks"])
    before = noted()
    tmux("send-keys", "-t", "s", "1")
    await until("the owner's answer", lambda: not pane.document()[1]["asks"], 30)
    await until("the agent's word on who answered", lambda: len(told()) == 2, 90)
    check("no note comes with the owner's own answer", "The panel cannot tell who gave" not in transcript.read_text()
          and noted() == before)

    sidebar.save_settings({"taskmaster_wait": 0})
    away.says = lambda: False
    third = await asked("Indent")
    seen = time.time() - third["at"]
    said = code.taskmaster.context(str(transcript))["agent"]
    check(f"the transcript holds the agent's text {seen:.2f} s after it asked", "four spaces" in said)
    await rebuild()
    print("answered", round(time.time() - third["at"], 1), "s after it was asked, the owner at the Mac")
    check("on Instant the question is answered at once with the owner at the Mac", entries()[-1].id == third["tool"]
          and entries()[-1].outcome == "answered" and len(pane.typed) == keys + 1)
    print(*await until("the agent's third word on who answered", lambda: len(told()) == 3 and told(), 90), sep="\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    asyncio.run(main(Path(sys.argv[1]).resolve()))
