# ABOUTME: Manual live check, not collected by pytest: a card answer to a Claude session whose prompt holds an unsent
# ABOUTME: draft is refused and types nothing, and the same question takes the card's answer once the draft is sent
# ABOUTME: and the question is back on the card.
"""Needs the daemon running from this checkout and the plugin installed from it (./install.sh): the throwaway
session's mod reports the draft. Run with a python that has the iterm2 package:

    python tests/live/draft_answer_check.py SCRATCH_DIR

SCRATCH_DIR must be a folder Claude Code already trusts, or the session stops at the trust dialog. Each case opens a
throwaway window, starts `claude --model haiku` there, sends a prompt that makes it ask, types a draft into its prompt
while it works (Claude Code then holds the question: 2.1.339 and later), clicks the card through /action, and reads
the transcript. A draft is read back by sending it: Enter puts the box's text in the transcript. Prints one PASS or
FAIL line per expectation; exit 0 only when every line passed.
"""
import asyncio
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.request

import iterm2

WORKDIR = sys.argv[1]
with open(os.path.expanduser("~/.local/share/agents-sidebar/endpoint.json")) as fh:
    _endpoint = json.load(fh)
PORT, TOKEN = _endpoint["port"], _endpoint["token"]
del _endpoint

ONE = ("Call the AskUserQuestion tool exactly once, with one single-select question "
       "'Pick a colour for this test' (header 'Colour') and the options Red, Green, Blue. "
       "After the answer, reply with only the colour picked.")
SET = ("Call the AskUserQuestion tool exactly once with TWO single-select questions: "
       "first 'Pick a colour for this test' (header 'Colour', options Red, Green, Blue), "
       "then 'Pick a size for this test' (header 'Size', options Small, Medium, Large). "
       "After the answers, reply with only the two picks.")
failed = []


def check(name, ok, detail=""):
    if not ok:
        failed.append(name)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)


def row_of(sid):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/events?token={TOKEN}", timeout=5) as r:
        for line in r:
            line = line.decode()
            if line.startswith("data:"):
                snapshot = json.loads(line[5:])
                break
        else:
            raise SystemExit("the /events stream ended before its first frame")
    for group in snapshot["groups"]:
        for row in group["rows"]:
            if row["session_id"] == sid:
                return row
    return None


def click(sid, pick, question, step=None):
    answer = {"pick": pick, "question": question, **({} if step is None else {"step": step})}
    body = json.dumps({"session_id": sid, "verb": "answer", "text": json.dumps(answer)}).encode()
    request = urllib.request.Request(f"http://127.0.0.1:{PORT}/action?token={TOKEN}", method="POST", data=body)
    try:
        with urllib.request.urlopen(request, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


async def until(predicate, seconds):
    end = time.time() + seconds
    while time.time() < end:
        got = predicate()
        if got:
            return got
        await asyncio.sleep(0.4)
    return None


def sent_texts(pane_state):
    """Every text the person sent, in order: prompts and messages queued mid-turn."""
    paths = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{pane_state['session']}.jsonl"))
    texts = []
    for line in open(paths[0]):
        entry = json.loads(line)
        if entry.get("type") == "queue-operation" and entry.get("operation") == "enqueue":
            if "repl-" not in str(entry.get("content")):
                texts.append(entry.get("content"))
        elif entry.get("type") == "user" and isinstance((entry.get("message") or {}).get("content"), str):
            texts.append(entry["message"]["content"])
    return texts


def replies(pane_state):
    paths = glob.glob(os.path.expanduser(f"~/.claude/projects/*/{pane_state['session']}.jsonl"))
    said = []
    for line in open(paths[0]):
        entry = json.loads(line)
        if entry.get("type") == "assistant":
            said += [b["text"] for b in entry["message"]["content"] if b.get("type") == "text"]
    return said


async def case(conn, home, name, prompt, draft, clicks, expected_reply):
    window = await iterm2.Window.async_create(conn, command="/bin/zsh -l")
    if window is None or window.current_tab.tmux_connection_id:
        raise SystemExit("scratch window did not open as a plain shell")
    pane = window.current_tab.current_session
    sid = pane.session_id
    await home.async_activate(select_tab=True, order_window_front=True)
    try:
        await asyncio.sleep(3)
        await pane.async_send_text("\x15" + f"cd {WORKDIR} && env -u CLAUDE_SESSION_DIR ~/.local/bin/claude"
                                   " --setting-sources user --model haiku\n")
        if not await until(lambda: (row_of(sid) or {}).get("state") == "idle", 60):
            return check(f"{name}: session started", False, repr(row_of(sid)))
        await asyncio.sleep(1.5)
        await pane.async_send_text(prompt)
        await asyncio.sleep(0.6)
        await pane.async_send_text("\r")
        if not await until(lambda: (row_of(sid) or {}).get("state") not in (None, "idle"), 15):
            return check(f"{name}: turn started", False)
        if draft:
            await pane.async_send_text(draft)
        asked = await until(lambda: (row_of(sid) or {}).get("question"), 120)
        if not asked:
            return check(f"{name}: question on the card", False)
        await asyncio.sleep(1.0)
        state = json.loads(await pane.async_get_variable("user.claudeState") or "{}")
        first = asked["question"]
        if draft:
            pick, *step = clicks[0]
            status, reply = click(sid, pick, first, *step)
            check(f"{name}: a click while the draft stands is refused",
                  status == 409 and reply.get("code") == "draft" and reply.get("typed") == 0, f"{status} {reply}")
            await pane.async_send_text("\r")
            sent = await until(lambda: draft in sent_texts(state) and sent_texts(state), 10) or sent_texts(state)
            check(f"{name}: the draft is sent as typed, untouched", sent[-1:] == [draft], repr(sent[1:]))
            # The queued draft's UserPromptSubmit reads as a new turn and takes the question off the card until
            # Claude Code's permission_prompt Notification brings it back, about 7 s later.
            sent_at = time.time()
            await until(lambda: (row_of(sid) or {}).get("state") != "blocked", 5)
            back = await until(lambda: (row_of(sid) or {}).get("state") == "blocked" and (row_of(sid) or {}).get("question"), 20)
            check(f"{name}: the question is back on the card after the send", bool(back), f"{time.time() - sent_at:.1f} s")
            await asyncio.sleep(1.0)
        for pick, *step in clicks:
            status, reply = click(sid, pick, first, *step)
            check(f"{name}: click {pick} {step or ''} typed", status == 200, f"{status} {reply}")
            await asyncio.sleep(1.5)
        left = await until(lambda: (row_of(sid) or {}).get("state") != "blocked", 20)
        check(f"{name}: the question was answered", bool(left), str((row_of(sid) or {}).get("state")))
        said = await until(lambda: [s for s in replies(state) if all(word in s for word in expected_reply)], 20)
        check(f"{name}: Claude got the picks", bool(said), repr(replies(state)[-2:]))
    finally:
        await window.async_close(force=True)
        await home.async_activate(select_tab=True, order_window_front=True)


async def main(conn):
    app = await iterm2.async_get_app(conn)
    home = app.current_terminal_window.current_tab.current_session
    await case(conn, home, "one, no draft", ONE, "", [(2,)], ("Green",))
    await case(conn, home, "one, draft", ONE, "zqx", [(2,)], ("Green",))
    await case(conn, home, "set, draft", SET, "al", [(3, 0), (2, 1), (1, "submit")], ("Blue", "Medium"))
    print("ALL PASS" if not failed else f"FAILED: {', '.join(failed)}", flush=True)
    sys.exit(0 if not failed else 1)

iterm2.run_until_complete(main)
