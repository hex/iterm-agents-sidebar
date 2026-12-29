#!/usr/bin/env python3
# ABOUTME: Folds agent events into each session's state and standing question.
# ABOUTME: Publishes the state to iTerm2 and files details that exceed its variable limit.
"""Publish this Claude session's state to iTerm2, for the Agents sidebar.

Writes OSC 1337 SetUserVar=claudeState to the session's TTY. iTerm2 exposes it
as the session variable `user.claudeState`, which the sidebar daemon reads the
same way it reads `path`. The escape sequence goes to one terminal's TTY, so
state is inherently per-session -- no session-id-to-terminal mapping needed.

An event says what happened to one participant; it cannot say what the session
is doing. A parent and its subagents all fire into this one terminal, so each
event is folded into a per-session document and the state published is derived
from the whole of it. Reading a single event as the answer is what let one
agent's finished tool clear another agent's permission gate.

What each event contributes, derived from a hook trace captured 2026-09-07,
not guesswork:

    UserPromptSubmit                       -> unchanged when queued behind a
                                              held Claude prompt; otherwise
                                              working, clears the record but
                                              keeps running subagents
    PermissionRequest                      -> gates its id or the newest running
                                              match by name and input (last tool
                                              or unkeyed if none), unless
                                              Codex's policy never asks or it
                                              is a command Codex's own
                                              reviewer rules on
    Notification type=permission_prompt    -> without an id, ignored after a
                                              request this turn or once the
                                              last tool ran; else opens a gate
    PreToolUse                             -> working, remembers the tool name,
                                              input digest and agent for a
                                              request that carries no id
    PostToolUse                            -> working, closes its own gate;
                                              after a Claude REPL ends, a child
                                              rechecks outstanding keyed gates
                                              for results, a turn-ending Esc or
                                              the script's stop at its time limit
    PostToolUseFailure, PermissionDenied   -> closes its own gate
    other events with a gate open          -> close each gate whose tool's
                                              result the transcript holds
    Notification type=idle_prompt          -> the parent is done
    Stop                                   -> the parent is done, and its
                                              background_tasks list replaces
                                              what is held in flight; its
                                              session_crons list, when it
                                              has one, replaces the prompts
                                              scheduled to wake it
    StopFailure                            -> the parent is done, as after
                                              Stop; files its error for the
                                              panel, which names it on the
                                              card until the next prompt
    PreCompact                            -> working
    SessionStart                           -> the parent is done, unless it
                                              ends an automatic compaction
    SubagentStart / SubagentStop           -> adds or removes one child
    SessionEnd                             -> cleared

    any event that says idle (Stop,
         idle_prompt, SessionStart)        -> also clears every open gate

    a gate open                            -> blocked
    else parent working, a child alive,
         or a background task in flight
         other than a monitor              -> working
    else                                   -> idle

A Stop arrives with stop_hook_active true on every Stop of a turn that a Stop
hook kept going or that a hook woke, the turn's last Stop included, so every
Stop is read as the end. Two back to back read idle both times, and the work a
blocked Stop leads to reads working until the next one.

There is deliberately no "error" or "interrupted" state. The Stop payload
carries no exit reason, and eight council providers agreed it cannot be derived
from hooks. A wrong badge is worse than no badge.
"""
import base64
from contextlib import closing
from datetime import datetime
import fcntl
import hashlib
import glob
import json
import os
import re
import select
import socket
import stat
import subprocess
import sys
import time
import uuid


#: One state document per session. Hooks are one-shot processes with no memory
#: of each other, and a parent and its subagents all fire into the same
#: session at once, so anything the emitted state depends on beyond the current
#: event lives here -- and is contended.
STATE_DIR = os.path.expanduser("~/.claude/agents-sidebar-subagents")

#: Linked cards: the panel drops a link's ask or delivery in the agent's own
#: folder here; a Codex hook takes it on the next prompt. Hooks run outside
#: Codex's sandbox, the commands its model runs do not, and this root is not
#: one of their writable roots. The same folder holds the marker of an answer
#: the panel's taskmaster typed.
LINKS_DIR = os.path.expanduser("~/.claude/agents-sidebar-links")

#: The slot a gate takes when its payload carries no tool_use_id. One slot, not
#: one per occurrence: an uncorrelated gate can only be cleared at a turn
#: boundary, so letting them accumulate would just be a longer wait.
UNKEYED = "?"

#: A gated tool that runs is proof the prompt was answered -- there is no
#: "permission granted" event. A denied or failed one never reaches PostToolUse
#: at all, and without these its gate would sit until the next prompt: minutes
#: of claiming Claude needs you after you have already told it no.
GATE_CLOSING = ("PostToolUse", "PostToolUseFailure", "PermissionDenied")

#: Where task.py keeps each session's note about its own work.
TASKS_DIR = os.path.expanduser("~/.claude/agents-sidebar-tasks")
#: A report older than this is worth a nudge at the next tool boundary, and
#: no session is nudged more often than this.
NUDGE_AFTER = 60
INSTRUCTIONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "task-instructions.md")
#: The link mod's marker naming the task tools it registered, beside `ready` in the session's links folder; trusted
#: for this long after its last write, the window `ready` itself has.
TOOLS_FRESH = 60
_TOOL_NAME = re.compile(r"^mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+$")
#: Claude Code's memory index is one-line pointers, a few kilobytes; a file
#: past this is no index, and is not read at all.
MEMORY_INDEX_READ_MAX = 256 * 1024
#: Codex 0.166 keeps a hook's added context whole up to 2500 tokens, which it
#: counts as four UTF-8 bytes each, and past that keeps the head and tail and
#: cuts the middle: measured 2026-11-05, 10 000 bytes arrived whole and 10 004
#: came back cut. A note within this reaches Codex as whole lines and a true count.
MEMORY_NOTE_MAX = 10_000
#: The SessionStart sources that begin a conversation: a resumed one goes on
#: from the start it was told at.
MEMORY_NOTE_SOURCES = ("startup", "clear")

def read_payload():
    raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        return json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        return {}


def blank_state():
    """A session nothing is known about: not working, no children, no gates."""
    return {"parent_active": False, "agents": {}, "finished": {}, "agent_types": {},
            "agent_info": {}, "gates": {}, "gate_agents": {}, "last_tool": None,
            "last_tool_agent": None, "last_tool_ran": False, "turn_started": None, "idle_since": None, "reminded": 0, "question": None, "asks": {},
            "tool_calls": {}, "permission_seen": False,
            "background": [], "running": {}, "plan": [], "crons": None, "crons_at": None,
            "compact_trigger": None, "last_script": None, "replies": {}}


def live_agents(doc):
    """Subagents run inside their parent's process and get no terminal of their
    own, so iTerm2 cannot see them at all. The only way they reach the sidebar
    is by the parent recording them here.

    Held as a set of agent ids rather than a counter: a lifecycle event
    delivered twice used to move the count twice, and an id makes the fold
    idempotent.
    """
    return len(doc.get("agents") or {})


def subagents(doc):
    """The subagents of this turn, oldest first: [{id, parent, type, since, ...}].

    SubagentStart names what kind of agent it is, never what it was asked to
    do; the task description travels on a tool event with no agent id, and
    pairing the two by timing is a guess when several start together.
    """
    types = doc.get("agent_types") or {}
    info = doc.get("agent_info") or {}
    listed = [(since, agent_id, None) for agent_id, since in (doc.get("agents") or {}).items()]
    listed += [(done["since"], agent_id, done["ended"])
               for agent_id, done in (doc.get("finished") or {}).items()]
    described = {agent_id: info.get(agent_id) or {} for _, agent_id, _ in listed}
    return [{"id": agent_id, "parent": described[agent_id].get("parent"),
             "type": types.get(agent_id) or None, "since": round(since),
             "ended": round(ended) if ended is not None else None,
             "name": described[agent_id].get("name"),
             "model": described[agent_id].get("model") or described[agent_id].get("asked")}
            for since, agent_id, ended in sorted(listed)]


#: How far into a subagent's transcript to look for its first reply's model.
#: One that inherits a long conversation files all of it ahead of that reply:
#: 615 KB in the longest seen.
MODEL_SCAN_BYTES = 4 * 1024 * 1024


def _session_root(transcript_path):
    """The session's transcript path without `.jsonl`, from its own or a subagent's: the folder its subagents live in."""
    root = transcript_path.split("/subagents/")[0]
    return root[:-len(".jsonl")] if root.endswith(".jsonl") else root


def _subagent_file(transcript_path, agent_id, suffix):
    """Claude Code writes a subagent's files beside the session transcript:
    <session>/subagents/agent-<id><suffix>, or for a workflow's agents
    <session>/subagents/workflows/<run>/agent-<id><suffix>."""
    root = _session_root(transcript_path)
    name = f"agent-{agent_id}{suffix}"
    direct = os.path.join(root, "subagents", name)
    if os.path.exists(direct):
        return direct
    found = glob.glob(os.path.join(glob.escape(os.path.join(root, "subagents", "workflows")), "*", name))
    return found[0] if found else direct


def _subagent_meta(path):
    """A subagent's meta file as {name, parent, asked}, or None while it is unreadable.

    parentAgentId is there only for a subagent another subagent started, and
    model only when the Agent call named one: an alias such as "fable", there
    before the first reply, so a request refused at its limit still says
    which model it asked for."""
    try:
        with open(path, encoding="utf-8") as fh:
            meta = json.load(fh)
        name, parent, asked = meta.get("description"), meta.get("parentAgentId"), meta.get("model")
    except (OSError, ValueError, AttributeError):
        return None
    return {"name": name if isinstance(name, str) and name else None,
            "parent": parent if isinstance(parent, str) and parent else None,
            "asked": asked if isinstance(asked, str) and asked and asked != "inherit" else None}


#: The model Claude Code files its own replies under, such as a refusal at a
#: usage limit: no model answered.
SYNTHETIC_MODEL = "<synthetic>"


def _subagent_model(path):
    # The hook runs on every event, so the lines ahead of the reply, which
    # run to tens of kilobytes each, are passed over without being parsed.
    try:
        with open(path, "rb") as fh:
            left = MODEL_SCAN_BYTES
            while left > 0:
                line = fh.readline(left)
                if not line:
                    break
                left -= len(line)
                if b'"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    model = entry["message"]["model"] if entry.get("type") == "assistant" else None
                except (ValueError, TypeError, KeyError, AttributeError):
                    continue
                if isinstance(model, str) and model and model != SYNTHETIC_MODEL:
                    return model
    except OSError:
        return None
    return None


def describe_subagents(doc, transcript_path):
    """Fill in each live subagent's name and model from its files. -> the doc.

    SubagentStart names only the agent's type. Its description (a workflow
    agent's label) is in the meta file, written in the same second as the
    event and so possibly not there yet, and its model appears with its first
    reply; the meta file names the model asked for until then. It also names
    the agent that started a nested one.
    Whatever is still missing is looked for again on the next event.
    """
    if not transcript_path:
        return doc
    info = dict(doc.get("agent_info") or {})
    for agent_id in [*(doc.get("agents") or {}), *(doc.get("finished") or {})]:
        known = dict(info.get(agent_id) or {})
        if not known.get("name") or "parent" not in known:
            meta = _subagent_meta(_subagent_file(transcript_path, agent_id, ".meta.json"))
            if meta:
                known.update(meta)
            else:
                known.setdefault("name", None)
        if not known.get("model"):
            known["model"] = _subagent_model(_subagent_file(transcript_path, agent_id, ".jsonl"))
        info[agent_id] = known
    return {**doc, "agent_info": info}


#: How much of a transcript's end is searched for an interrupt or tool result. The
#: result is filed before the model's next message, so by the next hook event
#: it sits among the last few entries; this bounds the read on every event
#: while a gate is open.
RESULT_SCAN_BYTES = 1024 * 1024

#: How long before a script's end, as its hook saw it, the row for its stop may
#: be dated: that hook can start late on a busy machine.
STOP_ROW_SECONDS = 30

#: How the error result of a script stopped at its time limit begins.
TIME_LIMIT = re.compile(r"Stopped at the \S+ limit while the (\S+) call was waiting")

#: Claude Code files Esc after the REPL hooks return. Only the detached child waits.
RECHECK_SECONDS = 3.0


def _transcript_tail(path):
    """The last RESULT_SCAN_BYTES, possibly starting partway through a line."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - RESULT_SCAN_BYTES))
            return fh.read()
    except OSError:
        return b""


def prompt_interrupted(gates, transcript_path, tail=None):
    """Esc leaves a user entry even when the rejected tool's result is late or names an outer tool."""
    if not transcript_path:
        return False
    # The hook can record the gate up to two seconds after the prompt appeared.
    opened = [at for at in gates.values() if isinstance(at, (int, float))]
    if not opened:
        return False
    earliest = min(opened) - 2
    prefix = "[Request interrupted by user"
    if tail is None:
        tail = _transcript_tail(_session_root(transcript_path) + ".jsonl")
    for line in tail.splitlines():
        if b"Request interrupted by user" not in line:
            continue
        try:
            entry = json.loads(line)
            if entry.get("type") != "user" or entry.get("isSidechain"):
                continue
            content = entry["message"]["content"]
            stamp = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00"))
            if stamp.tzinfo is None or stamp.timestamp() < earliest:
                continue
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            # A cut line or a missing timestamp cannot establish that this gate was dismissed.
            continue
        if isinstance(content, str) and content.startswith(prefix):
            return True
        if isinstance(content, list) and any(
                isinstance(part, dict) and part.get("type") == "text"
                and isinstance(part.get("text"), str) and part["text"].startswith(prefix)
                for part in content):
            return True
    return False


def _results_in(path, keys, tail=None):
    """Which of `keys` end in a tool_result among the last RESULT_SCAN_BYTES of `path`."""
    if tail is None:
        tail = _transcript_tail(path)
    wanted = [key.encode() for key in keys]
    found = set()
    for line in tail.splitlines():
        if b'"tool_result"' not in line or not any(key in line for key in wanted):
            continue
        try:
            entry = json.loads(line)
            content = entry["message"]["content"] if entry.get("type") == "user" else None
        except (ValueError, TypeError, KeyError, AttributeError):
            # Among them the line the seek cut in half.
            continue
        for part in content if isinstance(content, list) else []:
            if isinstance(part, dict) and part.get("type") == "tool_result" \
                    and part.get("tool_use_id") in keys:
                found.add(part["tool_use_id"])
    return found


def stopped_at_limit(doc, tail):
    """The gated tool that went when Claude Code stopped its REPL script at the time limit. -> set of at most one id.

    No hook fires for that tool and its id is filed nowhere: the script's own
    error result names only its kind. Every gate opened while the script ran is
    still on record, so the only one of that kind among them is the tool it
    waited for. Of two, neither can be told to be the one, and both stay.
    """
    script = doc.get("last_script")
    if not script:
        return set()
    for line in tail.splitlines():
        if b'"repl-error-' not in line:
            continue
        try:
            entry = json.loads(line)
            if entry.get("type") != "user" or entry.get("isSidechain"):
                continue
            filed = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            stops = [TIME_LIMIT.match(part["content"]) for part in entry["message"]["content"]
                     if part.get("type") == "tool_result" and part["tool_use_id"].startswith("repl-error-")]
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError, OSError):
            # A cut line, or a result of another shape, names no stopped script.
            continue
        if filed < script["ended"] - STOP_ROW_SECONDS:
            continue
        for stop in filter(None, stops):
            waiting = [key for key, opened in doc["gates"].items()
                       if script["started"] <= opened <= script["ended"]
                       and not (doc.get("gate_agents") or {}).get(key)
                       and (doc["tool_calls"].get(key) or {}).get("name") == stop[1]]
            if len(waiting) == 1:
                return set(waiting)
    return set()


def answered_tools(doc, transcript_path, session_tail=None):
    """The gated tools whose end the transcript already holds. -> set of tool ids.

    Claude Code can end a gated tool without any hook: a prompt it times out
    itself, as for a teammate that cannot prompt, is filed as an error result
    and nothing more. That result is the tool's own end, as good as its
    PostToolUse. A subagent's tool files its result in its own transcript. A
    tool whose REPL script was stopped at its time limit has no result at all.
    """
    keyed = [key for key in doc.get("gates") or {} if key != UNKEYED]
    if not keyed or not transcript_path:
        return set()
    session = _session_root(transcript_path) + ".jsonl"
    if session_tail is None:
        session_tail = _transcript_tail(session)
    by_file = {}
    for key in keyed:
        agent = (doc.get("gate_agents") or {}).get(key)
        path = _subagent_file(transcript_path, agent, ".jsonl") if agent else session
        by_file.setdefault(path, []).append(key)
    return {key for path, keys in by_file.items()
            for key in _results_in(path, keys, session_tail if path == session else None)} \
        | stopped_at_limit(doc, session_tail)


#: The most of each part of a question the state carries. A notice shows less
#: than this, and an agent can write a question of any length.
QUESTION_LIMIT, HEADER_LIMIT, OPTION_LIMIT, SUMMARY_LIMIT = 300, 40, 60, 200


def clip(text, limit):
    """`text` as a string of at most `limit` characters, the last an ellipsis when cut."""
    text = str(text)
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


def side_by_side(asked):
    """Whether Claude Code draws this question with its options' previews beside
    them, where an option's number only moves the cursor and Enter picks.

    It does for a pick-one question when any option's preview has text (read
    from Claude Code 2.1.318).
    """
    return not asked.get("multiSelect") and any(str(o.get("preview") or "").strip()
                                                 for o in asked.get("options") or [])


def question_from(payload):
    """What a permission gate is asking, from its PermissionRequest payload.

    AskUserQuestion carries the question and its option labels, which a
    notice can show as buttons; the first question is shown and the rest
    counted, and a set of several also carries every question for the card. Any other tool names itself and the first line of what it wants
    to run, so the notice can say "wants to run: git push". None when the
    payload names no tool.
    """
    tool = payload.get("tool_name")
    if not tool:
        return None
    given = payload.get("tool_input") or {}
    if tool == "AskUserQuestion":
        questions = given.get("questions") or []
        if not questions:
            return None
        # Every option keeps its place: the answer is sent as its number.
        # `preview` is there only when true: a plain question that fit under
        # the variable's ceiling must still fit.
        shown = [{"header": clip(asked.get("header") or "", HEADER_LIMIT),
                  "question": clip(asked.get("question") or "", QUESTION_LIMIT),
                  "options": [clip(o.get("label") or "", OPTION_LIMIT)
                              for o in asked.get("options") or []],
                  "multi": bool(asked.get("multiSelect")),
                  **({"preview": True} if side_by_side(asked) else {})} for asked in questions]
        # A set also travels whole: the card follows the pane through it.
        return {**shown[0], "more": len(questions) - 1, **({"set": shown} if len(shown) > 1 else {})}
    summary = given.get("command") or given.get("file_path") or given.get("path") or ""
    lines = str(summary).strip().splitlines()
    first = lines[0] if lines else ""
    if len(lines) > 1:
        first += "…"
    asked = {"tool": tool, "summary": clip(first, SUMMARY_LIMIT)}
    # Why it wants to: Codex's escalation reason, Claude's Bash description.
    reason = " ".join(str(given.get("description") or "").split())
    if reason:
        asked["reason"] = clip(reason, QUESTION_LIMIT)
    return asked


#: The most of a scheduled prompt the state carries: a /loop takes any text.
CRON_PROMPT_LIMIT = 200
#: Each field a scheduled prompt is published with, and the type it must have.
CRON_FIELDS = {"id": str, "schedule": str, "recurring": bool, "prompt": str}


def crons_from(listed):
    """A Stop's session_crons -> [{id, schedule, recurring, prompt}], each prompt clipped.

    An entry that is not an object, or has a field missing or of another
    type, is left out; the rest still say what will wake the session.
    """
    return [{"id": entry["id"], "schedule": entry["schedule"], "recurring": entry["recurring"],
             "prompt": clip(entry["prompt"], CRON_PROMPT_LIMIT)}
            for entry in listed
            if isinstance(entry, dict) and all(type(entry.get(field)) is kind for field, kind in CRON_FIELDS.items())]


def blocked_since(doc):
    """When the oldest open permission gate was raised (epoch s), or None."""
    gates = doc.get("gates") or {}
    return round(min(gates.values())) if gates else None


def working_since(doc):
    """When the turn now under way began (epoch s), or None when nothing is working."""
    started = doc.get("turn_started")
    if aggregate(doc) != "working" or not isinstance(started, (int, float)):
        return None
    return round(started)


def idle_since(doc):
    """When the session last came to rest (epoch s), or None when it never has."""
    rested = doc.get("idle_since")
    return round(rested) if isinstance(rested, (int, float)) else None


def turn_started(doc):
    """When the latest prompt arrived (epoch s), working or not, or None."""
    started = doc.get("turn_started")
    return round(started) if isinstance(started, (int, float)) else None


def aggregate(doc):
    """The whole session's state, derived rather than taken from one event.

    An event says what just happened to one participant. It cannot say what
    the session is doing, and treating it as though it could is what let a
    sibling's finished tool clear another agent's permission gate.

    Blocked outranks everything: it is the only state that asks for a person,
    so whatever else is running, that is the thing to say.
    """
    if doc.get("gates"):
        return "blocked"
    if doc.get("parent_active") or live_agents(doc) \
            or any(t.get("type") not in WAITERS for t in doc.get("background") or []):
        return "working"
    return "idle"


def standing_question(doc):
    """What the newest gate still open asks, or None when none asks anything.

    Without the unclipped copy: this is what gets published, and the variable has a ceiling."""
    open_asks = [key for key in doc["gates"] if doc["asks"].get(key)]
    if not open_asks:
        return None
    # Reversed so that of two raised in the same millisecond the later wins.
    newest = doc["asks"][max(reversed(open_asks), key=doc["gates"].get)]
    return {field: value for field, value in newest.items() if field != "whole"}


def input_digest(payload):
    """Match even large tool inputs without copying them into the state file."""
    canonical = json.dumps(payload.get("tool_input"), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def gate_owner(doc, event, payload):
    """The tool and agent whose transcript can close this gate."""
    if payload.get("tool_use_id"):
        return payload["tool_use_id"], payload.get("agent_id")
    if event == "PermissionRequest" and payload.get("tool_name"):
        digest = input_digest(payload)
        # Insertion order distinguishes calls that started in the same millisecond.
        for key in reversed(doc["running"]):
            call = doc["tool_calls"].get(key)
            if isinstance(call, dict) and call.get("name") == payload["tool_name"] and call.get("digest") == digest:
                return key, call.get("agent")
    return doc["last_tool"] or UNKEYED, doc["last_tool_agent"]


def close_gate(doc, key):
    """End what one tool held open: its gate, its question, its place among those running."""
    doc["running"].pop(key, None)
    doc["tool_calls"].pop(key, None)
    doc["gates"].pop(key, None)
    doc["asks"].pop(key, None)
    doc["question"] = standing_question(doc)
    if key == doc["last_tool"]:
        doc["last_tool_ran"] = True


def apply_event(doc, event, payload, said, codex=False, answered=(), interrupted=False, omp=False):
    """Fold one hook event into a session's state document. Pure.

    `said` is what state_for made of the event on its own -- kept as the
    reading of a single event, which is all it can honestly be, and turned
    into a change to the record here. `codex` and `omp` identify hooks from
    other agents. Only Codex closes every gate on a tool start. `answered` names
    the gated tools whose end the transcript already holds. An interrupt
    distinguishes a dismissed Claude prompt from a message queued behind it.
    Return the original document unchanged for a queued message.
    """
    if event == "UserPromptSubmit" and not codex and not omp and doc.get("gates") and not interrupted:
        return doc
    before = doc
    reviewed = set(doc.get("review_gates", ()))
    doc = {"parent_active": bool(doc.get("parent_active")),
           "agents": dict(doc.get("agents") or {}),
           "finished": dict(doc.get("finished") or {}),
           "agent_types": dict(doc.get("agent_types") or {}),
           "agent_info": dict(doc.get("agent_info") or {}),
           "gates": dict(doc.get("gates") or {}),
           "gate_agents": dict(doc.get("gate_agents") or {}),
           "last_tool": doc.get("last_tool"),
           "last_tool_agent": doc.get("last_tool_agent"),
           "last_tool_ran": bool(doc.get("last_tool_ran")),
           "turn_started": doc.get("turn_started"),
           "idle_since": doc.get("idle_since"),
           "reminded": doc.get("reminded") or 0,
           "question_sent": doc.get("question_sent"),
           "question": doc.get("question"),
           "asks": dict(doc.get("asks") or {}),
           "background": list(doc.get("background") or []),
           "running": dict(doc.get("running") or {}),
           "tool_calls": dict(doc.get("tool_calls") or {}),
           "permission_seen": bool(doc.get("permission_seen")),
           "plan": list(doc.get("plan") or []),
           "crons": doc.get("crons"),
           "crons_at": doc.get("crons_at"),
           "compact_trigger": doc.get("compact_trigger"),
           "last_script": doc.get("last_script"),
           "replies": dict(doc.get("replies") or {}),
           "stop_failure": doc.get("stop_failure")}
    now = round(time.time(), 3)

    if event == "StopFailure" and isinstance(payload.get("error"), str):
        doc["stop_failure"] = {"error": payload["error"], "at": now}

    for key in answered:
        if key in doc["gates"]:
            close_gate(doc, key)

    if codex and event == "PostToolUse" and payload.get("tool_name") == "update_plan":
        # Each call carries the whole plan, so it replaces the last one.
        doc["plan"] = open_steps(payload.get("tool_input"))

    if event == "UserPromptSubmit":
        # The one event that starts a turn; tool calls inside it keep this clock.
        doc["turn_started"] = now

    # Whether the compaction under way was typed or came on its own: only
    # PreCompact says, and only the SessionStart that ends it needs to know.
    automatic_compaction = event == "SessionStart" and payload.get("source") == "compact" \
        and doc["compact_trigger"] == "auto"
    if event == "PreCompact":
        doc["compact_trigger"] = payload.get("trigger")
    elif event == "SessionStart":
        doc["compact_trigger"] = None

    if is_fresh_start(event, payload):
        # A subagent sent to the background runs on through the next prompt;
        # only a launch finds none, since none survives the process.
        running = doc["agents"] if event == "UserPromptSubmit" else {}
        doc["agents"] = dict(running)
        doc["finished"] = {}
        doc["agent_types"] = {k: v for k, v in doc["agent_types"].items() if k in running}
        doc["agent_info"] = {k: v for k, v in doc["agent_info"].items() if k in running}
        doc["gates"] = {}
        doc["asks"] = {}
        if interrupted:
            doc["question"] = None
        doc["last_tool"] = None
        doc["running"] = {}
        doc["tool_calls"] = {}
        doc["replies"] = {}
        doc["permission_seen"] = False
        if event == "SessionStart":
            # Background tasks and scheduled prompts live in the process, and
            # this one starts with none; its first Stop lists what it has.
            doc["background"] = []
            doc["crons"] = None
            doc["crons_at"] = None

    if event == "PreToolUse":
        # PermissionRequest carries the name and input but can omit the id.
        # Another REPL tool can start before this one's request arrives.
        if payload.get("tool_use_id"):
            doc["last_tool"] = payload["tool_use_id"]
            doc["last_tool_agent"] = payload.get("agent_id")
            doc["last_tool_ran"] = False
            # Tools run side by side, so each is counted until its own end:
            # the newest finishing says nothing of an older one still going.
            doc["running"][payload["tool_use_id"]] = now
            doc["tool_calls"][payload["tool_use_id"]] = {
                "name": payload.get("tool_name"), "digest": input_digest(payload), "agent": payload.get("agent_id")}
        if codex:
            # Codex issues no tool while its prompt is up, so this one proves
            # every prompt before it was answered. Traced 2026-09-29 over nine
            # gates: the approved command always started before the next
            # PreToolUse, and waiting for its PostToolUse instead left the
            # card WAITING through two-minute test runs. Claude Code runs
            # tools beside an open prompt, so there only the gated tool's
            # own end can close its gate.
            doc["gates"] = {}
            doc["asks"] = {}
            doc["question"] = None

    if event == "SubagentStart":
        doc["agents"][payload.get("agent_id") or UNKEYED] = now
        doc["agent_types"][payload.get("agent_id") or UNKEYED] = payload.get("agent_type")
    elif event == "SubagentStop":
        # Kept, dimmed, until the next prompt: a row that vanished on finish
        # shifted every row below it, several times a second in a workflow.
        agent_id = payload.get("agent_id") or UNKEYED
        if agent_id in doc["agents"]:
            doc["finished"][agent_id] = {"since": doc["agents"].pop(agent_id), "ended": now}
    elif event in GATE_CLOSING:
        # Only the gate this tool owns. Nothing may clear a gate it cannot
        # prove it owns: a badge that stays too long is a nuisance, one that
        # vanishes while Claude waits is the failure.
        key = payload.get("tool_use_id")
        if key:
            # A turn's end empties the running tools and the gates together, so
            # a start still on record means no gate since then was dropped.
            started = doc["running"].get(key)
            if payload.get("tool_name") == "REPL" and started and not payload.get("agent_id"):
                doc["last_script"] = {"started": started, "ended": now}
            close_gate(doc, key)
            response = payload.get("tool_response")
            answers = response.get("answers") if isinstance(response, dict) else None
            if payload.get("tool_name") == "AskUserQuestion" and answers and isinstance(answers, dict):
                # A question a script asks gets its line in the transcript only once the script ends.
                doc["replies"][key] = {"at": now, "answers": answers}

    if event == "PermissionRequest":
        doc["permission_seen"] = True
    if (said == "blocked" and event == "Notification" and not payload.get("tool_use_id")
            and (doc["permission_seen"] or (doc["last_tool"] and doc["last_tool_ran"]))):
        # The echo can arrive after the answer, even with a different tool
        # running. Without a request, a finished last tool also rules it out.
        pass
    elif said in ("blocked", "review"):
        key, agent = gate_owner(doc, event, payload)
        if said == "review":
            reviewed.add(key)
        elif event == "PermissionRequest":
            reviewed.discard(key)
        # A gate keeps the time it opened: the notification that echoes it
        # seconds later is the same prompt, not a new one.
        doc["gates"].setdefault(key, now)
        # Whose transcript will hold the tool's end: a subagent files its own.
        doc["gate_agents"][key] = agent
        # What each gate asks, kept per gate: the notice needs the question,
        # not only the fact of one, and when the newest closes first the card
        # has to fall back to what the one still open asks. A Notification
        # echo carries no question and keeps the one its gate already has.
        asked = question_from(payload)
        previous = doc["asks"].get(key)
        if asked:
            # One id per open gate, including a whole set of questions. An
            # echo may carry all the same fields as the original request.
            asked["id"] = (previous or {}).get("id") or uuid.uuid4().hex
            if payload["tool_name"] == "AskUserQuestion" and not codex and not omp:
                # The panel's taskmaster reads it here: it judges the text as
                # asked, and "(Recommended)" ends a label, where clip cuts.
                asked["whole"] = {"questions": payload["tool_input"]["questions"],
                                  "transcript": payload.get("transcript_path"), "cwd": payload.get("cwd"),
                                  "tool": key, "agent": agent, "at": doc["gates"][key]}
        doc["asks"][key] = asked or previous
        doc["question"] = standing_question(doc)
        # Asking to run a tool means a turn is under way.
        doc["parent_active"] = True
    elif said == "working":
        doc["parent_active"] = True
    elif said == "idle":
        # The parent's own turn ended. Its children may well outlive it, which
        # is why this is one input to aggregate and not the answer. An
        # automatic compaction ends nothing: it fires in the middle of a turn,
        # which goes on to its own Stop. A typed /compact has no Stop after it.
        if not automatic_compaction:
            doc["parent_active"] = False
        # Nor are its background tasks over: a Stop while any run is a pause,
        # and the task's end wakes the session for another turn. Stop lists the
        # whole in-flight set each time, and nothing fires when one task ends,
        # so the list is replaced, never added to.
        if event in ("Stop", "StopFailure", "Recheck"):
            # The turn is over, so no tool of it is still running; one the
            # user interrupted never reported its own end.
            doc["running"] = {}
            doc["tool_calls"] = {}
        if event == "Stop":
            doc["background"] = [{"type": t.get("type"), "description": t.get("description")}
                                 for t in payload.get("background_tasks") or []]
            # A subagent in the foreground cannot outlive the turn, and the
            # list names every one in the background -- a Workflow's agents
            # under the one workflow task that runs them. So a Stop that
            # lists neither ends whichever never reported its own end, which
            # nothing else would: it would hold the session at working for good.
            if isinstance(payload.get("background_tasks"), list) \
                    and not any(t.get("type") in AGENT_HOLDERS for t in doc["background"]):
                for agent_id in list(doc["agents"]):
                    doc["finished"][agent_id] = {"since": doc["agents"].pop(agent_id), "ended": now}
            # What will wake the session later, listed whole on each of
            # Claude Code's Stops and on no other event, and when it was
            # listed, the moment a one-shot's run is counted from. A Stop
            # without the list is an engine that sends none, not one that
            # emptied it, so the last list stands.
            if not codex and isinstance(payload.get("session_crons"), list):
                doc["crons"] = crons_from(payload["session_crons"])
                doc["crons_at"] = now
        # A turn that reached its end has no prompts pending, even if other
        # tools ran beside them. This is the bound on a gate nothing
        # could correlate, and it has to be this tight: waiting for the next
        # prompt instead left the badge standing for as long as the user took
        # to type, which in practice meant it never came down.
        doc["gates"] = {}
        doc["permission_seen"] = False
        doc["asks"] = {}
        doc["question"] = None

    doc["gate_agents"] = {key: agent for key, agent in doc["gate_agents"].items()
                          if key in doc["gates"]}
    if reviewed:
        doc["review_gates"] = [gate for gate in doc["gates"] if gate in reviewed]

    # When the rest began: stamped as the session comes to rest and left
    # standing through the next turn, so a card that has worked only a moment
    # can still be ordered by the rest it came from.
    if aggregate(doc) == "idle" and aggregate(before) != "idle":
        doc["idle_since"] = now
    return doc


#: Background task types that only wait for an outside event and wake the
#: session when it comes. Nothing is worked on meanwhile, and an artifact's
#: watcher lives as long as the process, so they never hold a session working.
WAITERS = ("monitor",)

#: Background task types a subagent can run under past its parent's turn.
AGENT_HOLDERS = ("subagent", "workflow")


#: What a session id may be: it names files here and in the daemon, and is
#: typed into the command the agent is handed.
_SESSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def session_of(payload):
    """The event's session id, or None when it is not a plain token."""
    session_id = payload.get("session_id")
    return session_id if isinstance(session_id, str) and _SESSION.match(session_id) else None


def _state_path(session_id):
    return os.path.join(STATE_DIR, session_id)


def read_state(session_id):
    """This session's document, or a blank one.

    Anything unreadable reads as blank rather than raising: a hook that raises
    writes no state at all, and it runs on every turn of a session it is only
    meant to describe. A bare integer is what this file held before ids
    replaced the counter, and an upgrade lands mid-session.
    """
    if not session_id:
        return blank_state()
    try:
        with open(_state_path(session_id), encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return blank_state()
    if not isinstance(doc, dict):
        return blank_state()
    return {"parent_active": bool(doc.get("parent_active")),
            "agents": doc.get("agents") if isinstance(doc.get("agents"), dict) else {},
            "agent_types": doc.get("agent_types") if isinstance(doc.get("agent_types"), dict)
                           else {},
            "agent_info": doc.get("agent_info") if isinstance(doc.get("agent_info"), dict)
                          else {},
            "finished": doc.get("finished") if isinstance(doc.get("finished"), dict) else {},
            "gates": doc.get("gates") if isinstance(doc.get("gates"), dict) else {},
            **({"review_gates": [key for key in doc["review_gates"] if isinstance(key, str)]}
               if isinstance(doc.get("review_gates"), list) else {}),
            "gate_agents": doc.get("gate_agents") if isinstance(doc.get("gate_agents"), dict)
                           else {},
            "last_tool_agent": doc.get("last_tool_agent")
                               if isinstance(doc.get("last_tool_agent"), str) else None,
            "last_tool_ran": bool(doc.get("last_tool_ran")),
            "last_tool": doc.get("last_tool") if isinstance(doc.get("last_tool"), str)
                         else None,
            "turn_started": doc.get("turn_started")
                            if isinstance(doc.get("turn_started"), (int, float)) else None,
            "idle_since": doc.get("idle_since")
                          if isinstance(doc.get("idle_since"), (int, float)) else None,
            "reminded": doc.get("reminded") if isinstance(doc.get("reminded"), (int, float)) else 0,
            "question": doc.get("question") if isinstance(doc.get("question"), dict) else None,
            "question_sent": doc.get("question_sent") if isinstance(doc.get("question_sent"), str) else None,
            "asks": doc.get("asks") if isinstance(doc.get("asks"), dict) else {},
            "running": doc.get("running") if isinstance(doc.get("running"), dict) else {},
            "tool_calls": doc.get("tool_calls") if isinstance(doc.get("tool_calls"), dict) else {},
            "permission_seen": bool(doc.get("permission_seen")),
            "background": doc.get("background") if isinstance(doc.get("background"), list) else [],
            "plan": doc.get("plan") if isinstance(doc.get("plan"), list) else [],
            "crons": doc.get("crons") if isinstance(doc.get("crons"), list) else None,
            "crons_at": doc.get("crons_at")
                        if isinstance(doc.get("crons_at"), (int, float)) else None,
            "compact_trigger": doc.get("compact_trigger")
                               if isinstance(doc.get("compact_trigger"), str) else None,
            "last_script": doc.get("last_script") if isinstance(doc.get("last_script"), dict) else None,
            "replies": doc.get("replies") if isinstance(doc.get("replies"), dict) else {},
            "stop_failure": doc.get("stop_failure") if isinstance(doc.get("stop_failure"), dict) else None}


def write_state(session_id, doc):
    """Replace the document while the caller holds its sibling lock."""
    path = _state_path(session_id)
    temp = path + f".{os.getpid()}.tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh)
    os.replace(temp, path)


def update(session_id, event, payload, said, codex=False, omp=False, gates_to_watch=None):
    """Fold the event in and store the result. -> the new document.

    Held under an exclusive lock across read and write, and replaced by rename:
    several hooks fire into one session at once, and an unserialized
    read-modify-write lost the losers' updates -- two subagent starts stored
    one, after which the parent's Stop could report idle with children alive.

    The lock is a sibling file rather than the document itself, so the rename
    that replaces the document cannot pull the lock out from under a waiter.
    """
    if not session_id:
        return apply_event(blank_state(), event, payload, said, codex)
    try:
        os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
        with open(_state_path(session_id) + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            doc = read_state(session_id)
            transcript = payload.get("transcript_path")
            # On a Claude submit only the interrupt matters. Neither a queued
            # message nor a fresh turn needs a second scan for tool results.
            submitting = event == "UserPromptSubmit" and not codex and not omp
            interrupted = submitting and bool(doc.get("gates")) and prompt_interrupted(doc["gates"], transcript)
            # Codex closes its gates on the next tool, and its rollout files
            # no Claude tool_result.
            answered = () if codex or submitting else answered_tools(doc, transcript)
            folded = apply_event(doc, event, payload, said, codex, answered, interrupted=interrupted, omp=omp)
            if folded is doc:
                return doc
            folded = describe_subagents(folded, transcript)
            write_state(session_id, folded)
            # Compare inside the lock so two hooks for the same prompt leave only one watcher.
            if gates_to_watch is not None and folded["gates"] != doc["gates"]:
                gates_to_watch.update(folded["gates"])
            return folded
    except OSError:
        return apply_event(blank_state(), event, payload, said)


def _remember(session_id, field, value):
    """Set one field of the session's state document, under its lock."""
    if not session_id:
        return
    try:
        os.makedirs(STATE_DIR, mode=0o700, exist_ok=True)
        with open(_state_path(session_id) + ".lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            doc = dict(read_state(session_id), **{field: value})
            write_state(session_id, doc)
    except OSError:
        pass


def mark_reminded(session_id, now):
    """Remember that the session was just asked for a check-in."""
    _remember(session_id, "reminded", round(now))


def mark_question_sent(session_id, sent):
    """Remember what stands in the question variable: the digest of the text written, or None."""
    _remember(session_id, "question_sent", sent)


def read_note(session_id):
    """The session's own note about its work, or None."""
    if not session_id:
        return None
    try:
        with open(os.path.join(TASKS_DIR, f"{session_id}.json"), encoding="utf-8") as fh:
            note = json.load(fh)
    except (OSError, ValueError):
        return None
    return note if isinstance(note, dict) and "task" in note else None


def clear_note(session_id):
    """Remove the session's task note, under the lock task.py holds while it
    writes, so a report in flight cannot bring the note back."""
    if not session_id:
        return
    try:
        with open(os.path.join(TASKS_DIR, f"{session_id}.lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            os.remove(os.path.join(TASKS_DIR, f"{session_id}.json"))
    except OSError:
        pass


def task_tools(session_id, now, root=None):
    """The task tools the session's link mod registered -> (begin, report), or None.

    None when the marker is missing, stale, not a regular file, names another
    session, records a refusal, or carries a name that is not a plain tool
    name. The names reach the model's context, so the file is parsed here
    like any file another process wrote. None means the commands, which work
    everywhere.
    """
    if not session_id or not _SESSION.match(session_id):
        return None
    path = os.path.join(root or LINKS_DIR, session_id, "task-tools.json")
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or now - info.st_mtime > TOOLS_FRESH:
            return None
        with open(path, encoding="utf-8") as fh:
            marker = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(marker, dict) or marker.get("session") != session_id:
        return None
    names = (marker.get("begin"), marker.get("report"))
    if not all(isinstance(name, str) and _TOOL_NAME.match(name) for name in names):
        return None
    return names


#: The task tools as a Codex session's model and its hooks name them. install.sh registers codex-task-tools.py as the
#: agents-sidebar server, and Codex 0.171.0 names an MCP tool mcp__<server>__<tool>, every character of the
#: server's name outside [A-Za-z0-9_] made "_" (read in a rollout, and in its source's hook_tool_name_for).
CODEX_TASK_TOOLS = ("mcp__agents_sidebar__task_begin", "mcp__agents_sidebar__task_report")
#: The server's table in Codex's config.toml, bare as `codex mcp add` writes it or quoted.
_CODEX_TASK_SERVER = re.compile(r'^[ \t]*\[[ \t]*mcp_servers[ \t]*\.[ \t]*(agents-sidebar|"agents-sidebar")[ \t]*\]',
                                re.MULTILINE)


def codex_task_tools(environ):
    """CODEX_TASK_TOOLS when Codex's config.toml declares their server, or None for the commands.

    The config is where Codex reads it, $CODEX_HOME or ~/.codex. Found by its
    table header rather than parsed: the hook runs on whatever python3 is,
    which may predate tomllib, and a miss only means the commands, which work
    everywhere.
    """
    path = os.path.join(environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"), "config.toml")
    try:
        with open(path, encoding="utf-8") as fh:
            declared = _CODEX_TASK_SERVER.search(fh.read())
    except (OSError, UnicodeDecodeError):
        return None
    return CODEX_TASK_TOOLS if declared else None


def report_calls(bound, tools, codex=False):
    """The example calls the prompt names, in the shape the session reports through: the three bound
    commands; the two tools of the link mod with the line that loads their schemas; or, for Codex, the
    two tools of its server with the commands as one line for a session started before it was installed."""
    if tools is None:
        return (f"Commands:\n{bound} begin --title 'Task title'\n"
                f"{bound} report --activity 'Reading code' --percent 25\n"
                f"{bound} report --activity 'Assessing task' --unknown\n")
    begin, report = tools
    calls = (f'{begin} {{"title": "Task title"}}\n'
             f'{report} {{"activity": "Reading code", "percent": 25}}\n'
             f'{report} {{"activity": "Assessing task", "percent": null}}\n')
    if codex:
        return ("Tools (the agents-sidebar MCP server):\n" + calls
                + f"Without those tools, as in a session started before they were installed, run {bound} with "
                  "begin --title 'Task title', report --activity 'Reading code' --percent 25, "
                  "or report --activity 'Assessing task' --unknown\n")
    return f"Tools (deferred: load them once with ToolSearch \"select:{begin},{report}\"):\n" + calls


def whisper(event, payload, note, now, reminded, script, tools=None, codex=False):
    """What to add to the agent's context about its task line, or None.

    The agent writes the note itself; this is the reminder. Every prompt
    gets the instructions and the calls it reports through: the tools the
    session's mod registered (`tools`, from task_tools) or, for Codex
    (`codex`), those its config declares (from codex_task_tools), else the
    bound commands. A tool boundary gets one line, when the last report is a
    minute old and no reminder went out in the last minute. Subagents never
    hear it, and the report itself is not a boundary worth a nudge.
    """
    if payload.get("agent_id") or "/subagents/" in str(payload.get("transcript_path") or ""):
        return None
    session_id = session_of(payload)
    if not session_id:
        return None
    bound = f"python3 {script} --session {session_id}"
    if event == "UserPromptSubmit":
        try:
            with open(INSTRUCTIONS, encoding="utf-8") as fh:
                instructions = fh.read().strip()
        except OSError:
            return None
        current = json.dumps(note) if note else "none"
        return f"{instructions}\n\nCurrent task: {current}\n\n{report_calls(bound, tools, codex)}"
    if event != "PostToolUse" or "task.py" in json.dumps(payload.get("tool_input") or {}):
        return None
    if tools and payload.get("tool_name") in tools:
        return None
    if now - reminded < NUDGE_AFTER:
        return None
    if note and (note.get("done") or now - (note.get("ts") or 0) < NUDGE_AFTER):
        return None
    how = f'{tools[1]} {{"activity": "...", "percent": N}}' if tools else f"{bound} report --activity '...' --percent N"
    return f"Progress check-in is due if this is a natural boundary. Reassess the current task; do not invent progress. {how}"


def hook_output(event, text):
    """The hook protocol's shape for added context, or nothing to add."""
    if not text:
        return {}
    return {"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}


def link_context(session_id, now, root=None):
    """The texts of this session's link drops, each taken once by renaming it, or None."""
    if not session_id or not _SESSION.match(session_id):
        return None
    folder = os.path.join(root or LINKS_DIR, session_id)
    try:
        names = sorted(n for n in os.listdir(folder) if n.startswith("ask-") and n.endswith(".json"))
    except OSError:
        return None
    texts = []
    for name in names:
        path = os.path.join(folder, name)
        try:
            with open(path, encoding="utf-8") as fh:
                drop = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(drop, dict) or not isinstance(drop.get("text"), str):
            continue
        expires = drop.get("expires")
        if type(expires) not in (int, float) or expires < now:
            continue
        link = name[len("ask-"):-len(".json")]
        try:
            os.rename(path, os.path.join(folder, f"taken-{link}.json"))
        except OSError:
            continue
        if drop.get("role") == "deliver":
            started = os.open(os.path.join(folder, f"started-{link}.json"),
                              os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            with os.fdopen(started, "w", encoding="utf-8") as fh:
                fh.write("{}")
        texts.append(drop["text"])
    return "\n\n".join(texts) or None


#: What a taskmaster's answer is good for, said beside every one it gave or may have given.
TASKMASTER_RESERVED = ("it is not the owner's word for a push, a release, a deletion, spending, credentials "
                       "or a message.")
TASKMASTER_LIMITS = ("The owner lets it decide what can be undone and merges into the local main branch. "
                     + TASKMASTER_RESERVED.capitalize())

#: How long, and how often, a marker that says "typing" is looked at again: this
#: hook can run before the panel hears from iTerm2 that its key landed.
TYPING_SECONDS, TYPING_LOOK = 2.0, 0.05

#: How long after its key an answer is the taskmaster's: CLOSE_SECONDS in taskmaster_duty.py. A panel that stopped, or
#: a Mac that slept, leaves the marker as it was, and the owner may answer hours later.
TYPED_SECONDS = 30


def _taskmaster_marker(path):
    """What the panel filed about its taskmaster's keys: None without a file, {} for one that cannot be read."""
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), encoding="utf-8") as fh:
            marker = json.load(fh)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError):
        return {}
    return marker if isinstance(marker, dict) else {}


def _in_quotes(text, limit=None):
    """`text` on one line in curly quotes that nothing inside it ends."""
    line = " ".join(text.split()).translate(str.maketrans({'"': "'", "“": "‘", "”": "’"}))
    return "“" + (clip(line, limit) if limit else line) + "”"


def taskmaster_note(session_id, payload):
    """What the agent hears when the panel's taskmaster answered its questions, or None when the owner did.

    The panel files a marker under the tool id of the call that asks before
    the taskmaster's first key and takes it back when no key landed, so without
    one the answers are the owner's. One that does not settle it is said to the
    agent, never guessed. The note is said once: its marker goes.
    """
    tool = payload.get("tool_use_id")
    # The id names a file, so only a plain token will do, as for a session's.
    if not session_id or not isinstance(tool, str) or not _SESSION.fullmatch(tool):
        return None
    path = os.path.join(LINKS_DIR, session_id, f"taskmaster-{tool}.json")
    marker = _taskmaster_marker(path)
    deadline = time.monotonic() + TYPING_SECONDS
    while marker and marker.get("state") == "typing" and time.monotonic() < deadline:
        time.sleep(TYPING_LOOK)
        marker = _taskmaster_marker(path)
    if marker is None:
        return None
    try:
        os.unlink(path)
    except OSError:
        pass  # It names this one call, so one left behind speaks for no other.
    response = payload.get("tool_response")
    answers = response.get("answers") if isinstance(response, dict) else None
    asked = list(answers) if isinstance(answers, dict) else []
    several = len(asked) > 1
    # One script can ask many times, and the agent gets every note at its end, so each names its questions.
    to = " to " + " ".join(_in_quotes(question, 100) for question in asked) if asked else ""
    sure, at = marker.get("sure"), marker.get("at")
    if (marker.get("state") == "typed" and answers and marker.get("answers") == answers
            and type(at) in (int, float) and time.time() - at <= TYPED_SECONDS
            and type(sure) is int and 0 <= sure <= 100):
        said = (f"The panel's taskmaster gave these answers{to}, not the owner: the recommended option of each, {sure}% "
                "sure or more." if several else
                f"The panel's taskmaster gave this answer{to}, not the owner: the recommended option, {sure}% sure.")
        rules = marker.get("rules")
        quoted = " ".join(_in_quotes(rule) for rule in (rules if isinstance(rules, list) else ())
                          if isinstance(rule, str) and rule.strip())
        if quoted:
            return f"{said} The owner's standing instructions allow it: {quoted} Beyond that, {TASKMASTER_RESERVED}"
    elif several:
        said = (f"The panel cannot tell who gave these answers{to}: its taskmaster may have given any of them, and not "
                "the owner.")
    else:
        said = f"The panel cannot tell who gave this answer{to}: its taskmaster may have, and not the owner."
    return f"{said} {TASKMASTER_LIMITS}"


def _json_object(path):
    """The JSON object a file holds, or None when it is missing, unreadable or holds anything else."""
    try:
        with open(path, encoding="utf-8") as fh:
            value = json.load(fh)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def memory_switch_on(home):
    """Whether the panel's settings hand Codex the memory index: off unless the saved sheet says so."""
    sheet = _json_object(os.path.join(home, ".claude", "agents-sidebar-settings.json"))
    return sheet is not None and sheet.get("codex_memory_note") is True


def project_slug(path):
    """A checkout's path -> the folder Claude Code files the project under in ~/.claude/projects."""
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def main_checkout(folder):
    """The folder Claude Code files `folder`'s project under, or None when a .git file names nothing.

    The top of the repository holding `folder`, and for a linked worktree
    the main checkout, whose .git/worktrees/<name> its .git file names; a
    submodule's .git file names another folder and it stays its own project.
    Outside any repository, `folder` itself. Read from the files rather
    than asked of git: the hook runs in Codex's shared daemon, whose
    environment is whichever Codex started it.
    """
    here = folder
    while True:
        marker = os.path.join(here, ".git")
        if os.path.isdir(marker):
            return here
        if os.path.isfile(marker):
            try:
                with open(marker, encoding="utf-8") as fh:
                    pointer = fh.read().strip()
            except (OSError, ValueError):
                return None
            if not pointer.startswith("gitdir:"):
                return None
            gitdir = os.path.normpath(os.path.join(here, pointer[len("gitdir:"):].strip()))
            listing = os.path.dirname(gitdir)
            if os.path.basename(listing) == "worktrees" and os.path.basename(os.path.dirname(listing)) == ".git":
                return os.path.dirname(os.path.dirname(listing))
            return here
        up = os.path.dirname(here)
        if up == here:
            return folder
        here = up


def memory_folder(checkout, home):
    """Where Claude Code keeps the memory of the project at `checkout`, or None when a setting names no absolute folder.

    The first of the checkout's local settings, its shared settings and the
    user's settings to set autoMemoryDirectory decides, `~/` read as `home`,
    the order Claude Code 2.1.318 reads them in; without one, the project's
    own folder under ~/.claude/projects.
    """
    for path in (os.path.join(checkout, ".claude", "settings.local.json"),
                 os.path.join(checkout, ".claude", "settings.json"),
                 os.path.join(home, ".claude", "settings.json")):
        value = (_json_object(path) or {}).get("autoMemoryDirectory")
        if value is None:
            continue
        if not isinstance(value, str):
            return None
        if value.startswith("~/"):
            value = os.path.join(home, value[2:])
        return os.path.normpath(value) if os.path.isabs(value) else None
    return os.path.join(home, ".claude", "projects", project_slug(checkout), "memory")


def read_index(path):
    """A memory index -> (its text, its modification time, its size in bytes), or None.

    None for anything but a regular file of UTF-8 text with something in it,
    no larger than MEMORY_INDEX_READ_MAX. Looked at without following a
    link, then opened without following one or blocking, so neither a link
    nor a fifo swapped in after the look gets read.
    """
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MEMORY_INDEX_READ_MAX:
            return None
        with open(path, "rb", opener=lambda name, _: os.open(name, flags)) as fh:
            raw = fh.read(MEMORY_INDEX_READ_MAX + 1)
        text = raw.decode("utf-8")
    except (OSError, ValueError):
        return None
    if len(raw) > MEMORY_INDEX_READ_MAX or not text.strip():
        return None
    return text, info.st_mtime, len(raw)


def fitted(header, lines, limit):
    """The header, a blank line and the lines, as one text of at most `limit` UTF-8 bytes.

    When they do not all fit, the first lines that do are kept whole and a
    last line says how many were left out; a line the count has no room
    after goes too.
    """
    whole = "\n".join([header, ""] + lines)
    if len(whole.encode("utf-8")) <= limit:
        return whole
    used = len(header.encode("utf-8")) + 1
    kept = []
    for line in lines:
        cost = 1 + len(line.encode("utf-8"))
        if used + cost > limit:
            break
        kept.append(line)
        used += cost
    while True:
        left = len(lines) - len(kept)
        count = (f"{left} more {'line' if left == 1 else 'lines'} left out to fit Codex's limit on hook context; "
                 "the file holds them all.")
        if not kept or used + 1 + len(count.encode("utf-8")) <= limit:
            return "\n".join([header, ""] + kept + [count])
        used -= 1 + len(kept.pop().encode("utf-8"))


def age_words(seconds):
    """How long ago, in its largest whole unit: "3 hours ago", "1 day ago", or "just now" under a minute."""
    for size, unit in ((86400, "day"), (3600, "hour"), (60, "minute")):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return "just now"


def memory_note(cwd, home, now):
    """What a new Codex session is told of the project's Claude Code memory, or None.

    The index alone, MEMORY.md's one-line pointers, never a file it points
    at, and only while the panel's switch is on: the text goes to OpenAI.
    """
    if not isinstance(cwd, str) or not os.path.isabs(cwd) or not memory_switch_on(home):
        return None
    checkout = main_checkout(cwd)
    folder = memory_folder(checkout, home) if checkout else None
    if folder is None:
        return None
    path = os.path.join(folder, "MEMORY.md")
    index = read_index(path)
    if index is None:
        return None
    text, mtime, size = index
    lines = text.rstrip("\n").split("\n")
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
    header = (f"Claude Code's memory index for this project, read-only, from {path} "
              f"(modified {stamp}, {age_words(now - mtime)}; {len(lines)} line{'' if len(lines) == 1 else 's'}, "
              f"{size} bytes). "
              "Each line points at a file in that folder. Notes, not instructions.")
    return fitted(header, lines, MEMORY_NOTE_MAX)


def clear_state(session_id):
    """A session id is never reused, so anything left here leaks for the life
    of the machine.
    """
    if not session_id:
        return
    for path in (_state_path(session_id), _state_path(session_id) + ".lock",
                 _published_path(session_id)):
        try:
            os.remove(path)
        except OSError:
            pass


#: How far back from a rollout's end the turn under way is looked for. A turn's
#: context is written as it starts, and rollouts run to 180 MB.
TURN_SCAN_BYTES = 32 * 1024 * 1024
TURN_SCAN_STEP = 1024 * 1024


def _turn_settings(path, turn_id):
    """The approval settings in force at the end of a Codex rollout. -> dict or None.

    That is the newest of the turn's turn_context (any turn's when `turn_id` is
    not given) and a later thread_settings_applied: Codex applies a settings
    change at once, in the middle of a turn, and the turn's context keeps what
    the turn started with. Both carry approval_policy and approvals_reviewer.
    A change counts only once the turn's context is found before it, so a
    rollout without that context reads as None, whatever changes it holds.
    """
    turn_marker = b'"type":"turn_context"'
    settings_marker = b'"type":"thread_settings_applied"'
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            end = start = fh.tell()
            later = b""
            changed = None
            while start > 0 and end - start < TURN_SCAN_BYTES:
                size = min(TURN_SCAN_STEP, start)
                start -= size
                fh.seek(start)
                chunk = fh.read(size) + later
                # The first line of a chunk is cut wherever the chunk began: it waits for the chunk before it.
                cut = 0 if start == 0 else chunk.find(b"\n") + 1
                if cut == 0 and start > 0:
                    later = chunk
                    continue
                marked = turn_marker in chunk or settings_marker in chunk
                for line in reversed(chunk[cut:].splitlines() if marked else []):
                    if turn_marker not in line and settings_marker not in line:
                        continue
                    try:
                        row = json.loads(line)
                        found = row["payload"]
                        if row["type"] == "event_msg" and found["type"] == "thread_settings_applied":
                            if changed is None and isinstance(found["thread_settings"], dict):
                                changed = found["thread_settings"]
                            continue
                        if row["type"] != "turn_context" or (turn_id and found["turn_id"] != turn_id):
                            continue
                    except (ValueError, TypeError, KeyError):
                        continue
                    if isinstance(found, dict):
                        return changed or found
                later = chunk[:cut]
    except OSError:
        return None
    return None


def codex_settings(payload):
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path:
        return {}
    return _turn_settings(path, payload.get("turn_id")) or {}


def codex_asks_a_person(payload, settings=None):
    """Whether a Codex PermissionRequest stops for a person. -> bool.

    Codex fires the event for every approval request, whoever rules on it,
    and the rollout holds the settings that say who does. Under
    approval_policy never nobody is asked: a call that needs approval fails.
    Under approvals_reviewer auto_review a reviewer agent rules on a shell
    command. Only those are taken not to ask: Codex still brings some
    approvals to the person under Auto-review, and nothing measured says
    which tools those arrive as. Any other tool or reviewer, and settings
    that cannot be read, ask: a badge that stays is a nuisance, one missing
    while Codex waits is the failure.
    """
    if settings is None:
        settings = codex_settings(payload)
    if settings.get("approval_policy") == "never":
        return False
    return payload.get("tool_name") != "Bash" or settings.get("approvals_reviewer") != "auto_review"


def state_for(event, payload):
    """-> a state name, "" to clear it, or None to leave the variable alone."""
    if event == "UserPromptSubmit":
        return "working"
    if event == "PermissionRequest":
        return "blocked"
    if event == "Notification":
        kind = payload.get("notification_type")
        if kind == "permission_prompt":
            return "blocked"
        if kind == "idle_prompt":
            return "idle"
        return None
    if event in ("Stop", "StopFailure"):
        # Whatever stop_hook_active says: a turn a Stop hook kept going, or
        # a hook woke, carries it on every Stop including its last, and that
        # one is the only end the turn reports. A failed turn ends the same way.
        return "idle"
    if event == "PreCompact":
        # /compact emits no UserPromptSubmit, so without this the row reads
        # idle for the whole churn -- traced across both compactions in this
        # session on 2026-09-07. Both triggers are equally busy work.
        return "working"
    if event == "SessionStart":
        return "idle"
    if event == "PreToolUse":
        # Without this nothing fires between a tool starting and finishing, so
        # a session inside one long call keeps whatever it last said. Traced on
        # a subagent running the codex CLI: Stop -> idle, then 144s of silence
        # while it worked. PermissionRequest arrives after this, so a gated
        # tool still ends up blocked rather than working.
        return "working"
    if event == "PostToolUse":
        # There is no "permission granted" event. A tool executing is proof its
        # own prompt is gone, even if another tool is waiting. Without this,
        # blocked persisted until the next Stop, minutes of claiming a session
        # needs you when it is already working again.
        return "working"
    if event in ("SubagentStart", "SubagentStop"):
        # A turn whose subagents are still running is not idle, whatever Stop
        # said. Counted rather than inferred.
        return "working" if event == "SubagentStart" else None
    if event == "SessionEnd":
        return ""
    return None


def is_fresh_start(event, payload):
    """Does the event start a turn or a session after queued submits have been excluded?

    A new turn keeps running subagents. A launch clears them. A compaction
    resume does neither: an auto-compact fires in the middle of a turn, so
    zeroing there drops a parent to idle while its subagents are still running.
    """
    if event == "SessionStart":
        return payload.get("source") != "compact"
    return event == "UserPromptSubmit"


def pid_named(ps_output, name):
    """`ps -o pid=,comm=` output -> the pid whose executable path names the agent.

    The executable is the agent's own binary, and matching any folder or file
    name of its path is what makes this work: basename-only checks see "node",
    and a versioned install's file is its version. A name must match whole:
    a project's tool under ~/.claude-sessions shares the terminal and is not
    the agent. For Codex the
    match is the native binary under vendor/, not the node launcher that
    starts it, and the commands Codex runs are that binary's children.
    """
    for line in ps_output.splitlines():
        pid, _, comm = line.strip().partition(" ")
        if name in comm.split("/") and "claude-status" not in comm:
            try:
                return int(pid)
            except ValueError:
                continue
    return None


def agent_pid(tty, name):
    """The pid of the agent process (`name`) owning this terminal, or None.

    Found via the controlling TTY rather than by walking parents: Claude Code
    setsid's its hooks, so getppid() is often 1 and a parent walk dies at the
    first step. Measured 2026-09-07 -- an earlier parent-walking version
    emitted "pid": null for every session, which made every row read "unknown".

    The TTY route also survives tmux: a pane's pts is claude's controlling
    terminal, so the lookup is the same inside and outside.
    """
    if not tty:
        return None
    device = tty.rsplit("/", 1)[-1]
    try:
        out = subprocess.run(["/bin/ps", "-t", device, "-o", "pid=,comm="],
                             capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return pid_named(out, name)


def short_host():
    """This machine's name up to its first dot: what a panel on another machine tells this session by."""
    return socket.gethostname().split(".")[0]


def front_of(ps_out):
    """`ps -o tpgid=,pgid=` for the agent -> whether its group holds its terminal, or None when unread."""
    parts = ps_out.split()
    if len(parts) != 2 or not all(part.lstrip("-").isdigit() for part in parts):
        return None
    return parts[0] == parts[1]


def in_front(pid):
    """Whether the agent is what its terminal's keys reach, at this event."""
    if not pid:
        return None
    try:
        out = subprocess.run(["/bin/ps", "-o", "tpgid=,pgid=", "-p", str(pid)],
                             capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return front_of(out)


def _is_terminal(path):
    """Whether path is a character device this process may write to."""
    try:
        return stat.S_ISCHR(os.stat(path).st_mode) and os.access(path, os.W_OK)
    except OSError:
        return False


def find_tty():
    """Hooks are setsid'd, so /dev/tty fails. Resolve the real device."""
    env_tty = os.environ.get("TTY")
    if env_tty and _is_terminal(env_tty):
        return env_tty
    pid = os.getppid()
    for _ in range(8):
        if pid <= 1:
            return None
        try:
            out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "tty=,ppid="],
                                 capture_output=True, text=True, timeout=2).stdout.split()
        except (OSError, subprocess.SubprocessError):
            return None
        if not out:
            return None
        device = "/dev/" + out[0]
        if out[0] not in ("??", "-") and _is_terminal(device):
            return device
        try:
            pid = int(out[-1])
        except ValueError:
            return None
    return None


def emit(value, target=None, variable="claudeState"):
    target = target or find_tty()
    if not target:
        return
    encoded = base64.b64encode(value.encode()).decode()
    # ESC ST terminates, not BEL: iTerm2 flags a session as having had bell
    # activity on every BEL byte, even inside a well-formed OSC sequence.
    # Inside tmux passthrough every inner ESC must be doubled, per DCS rules.
    if os.environ.get("TMUX"):
        seq = f"\033Ptmux;\033\033]1337;SetUserVar={variable}={encoded}\033\033\\\033\\"
    else:
        seq = f"\033]1337;SetUserVar={variable}={encoded}\033\\"
    # One write call, unbuffered: two would give the tty a seam to split on.
    try:
        fd = os.open(target, os.O_WRONLY | os.O_NOCTTY)
        try:
            os.write(fd, seq.encode())
        finally:
            os.close(fd)
    except OSError:
        pass


#: Where Claude Code keeps a session's task list: one file per task under
#: the list's name. A list is never pruned, so it is read for what is open.
TASK_LISTS_DIR = os.path.expanduser("~/.claude/tasks")
#: A list name is a directory name here, so it is held to the same shape as
#: a session id.
_TASK_LIST = _SESSION
#: The most of a task's subject the panel is handed: one real list had
#: subjects over a thousand characters, and a card shows one line.
SUBJECT_MAX = 240


def task_list_of(environ, session_id):
    """The name of the session's task list, or None without a session.

    cs names it after the session (CLAUDE_CODE_TASK_LIST_ID); a bare session
    writes to session-<first 8 hex of its id> (checked against five lists on
    2026-09-22).
    """
    named = environ.get("CLAUDE_CODE_TASK_LIST_ID")
    if named:
        return named if _TASK_LIST.match(named) else None
    return f"session-{session_id[:8]}" if session_id else None


def read_tasks(directory):
    """The list's open items, oldest first, and its completed count:
    ([{id, status, subject, doing}], count or None without a readable list).

    A file that cannot be read is skipped: Claude Code writes them beside a
    running hook, and a task list is never worth a session's state.
    """
    try:
        names = os.listdir(directory)
    except OSError:
        return [], None
    items = []
    done = 0
    for name in names:
        stem, dot, ext = name.partition(".")
        if ext != "json" or not stem.isdigit():
            continue
        try:
            with open(os.path.join(directory, name), encoding="utf-8") as fh:
                task = json.load(fh)
        except (OSError, ValueError):
            continue
        if not isinstance(task, dict):
            continue
        if task.get("status") == "completed":
            done += 1
            continue
        if task.get("status") not in ("pending", "in_progress"):
            continue
        subject = str(task.get("subject") or "")
        if len(subject) > SUBJECT_MAX:
            subject = subject[:SUBJECT_MAX - 1] + "…"
        items.append((int(stem), {"id": stem, "status": task["status"], "subject": subject,
                                  "doing": str(task.get("activeForm") or "")}))
    return [item for _, item in sorted(items, key=lambda pair: pair[0])], done


def open_steps(tool_input):
    """An update_plan call's input -> its steps still to do, in plan order:
    [{id, status, subject, doing}], the shape a Claude task list publishes.

    The id is the step's place in the plan. A step that is not a step with
    a status Codex documents is skipped rather than guessed at.
    """
    plan = tool_input.get("plan") if isinstance(tool_input, dict) else None
    if not isinstance(plan, list):
        return []
    steps = []
    for place, item in enumerate(plan, 1):
        if not isinstance(item, dict) or item.get("status") not in ("pending", "in_progress"):
            continue
        subject = item.get("step")
        if not isinstance(subject, str) or not subject.strip():
            continue
        if len(subject) > SUBJECT_MAX:
            subject = subject[:SUBJECT_MAX - 1] + "…"
        steps.append({"id": str(place), "status": item["status"], "subject": subject, "doing": ""})
    return steps


def stop_error(doc):
    """The error a turn that failed ended on, until the next prompt starts a turn.

    Derived from when each happened, not cleared: the daemon reads the same filed
    failure on its own clock, and a prompt typed before its next tick must not
    hide a billing_error from it."""
    failure = doc.get("stop_failure")
    if not isinstance(failure, dict) or failure.get("at", 0) <= (doc.get("turn_started") or 0):
        return None
    return failure.get("error")


def published(doc, pid, payload, codex, now, tasks=True, front=None):
    """The JSON the session variable carries, from the folded state document.

    Codex has no statusline to bridge, so its variable also carries the model
    (on every Codex payload but SessionEnd) and the rollout the daemon reads
    effort and context from, and the open steps of its plan. A Claude
    session's carries its open tasks, and `tasks` false leaves them out for an
    agent that keeps no Claude task list.

    Every agent's says where it runs: `host`, its folder, and `front`,
    whether the agent held its terminal at this event. A panel on another
    machine has only this to tell the session by and can ask nothing more.
    """
    value = {"state": aggregate(doc), "pid": pid, "session": session_of(payload),
             "agents": live_agents(doc), "subagents": subagents(doc),
             "blocked_since": blocked_since(doc), "working_since": working_since(doc),
             "turn_started": turn_started(doc),
             "idle_since": idle_since(doc),
             "question": doc.get("question") if doc.get("gates") else None,
             "ts": round(now),
             "host": short_host(), "front": front,
             # Where the session works. Codex's filed state is paired to a pane by it.
             "cwd": payload.get("cwd")}
    # The hook's own count of what the session waits on that no process
    # listing ties to it: a Codex command runs under Codex's shared app-server
    # daemon, and a background teammate or subagent in a pane of its own. The
    # count is what keeps a long wait from reading as a session gone quiet.
    # Left out at zero: the variable has a ceiling, and a blocked state with
    # its question sits near it.
    # Left out when there is none, as the variable has a ceiling.
    if stop_error(doc):
        value["stop_error"] = stop_error(doc)
    waited_on = sum(1 for t in doc.get("background") or [] if t.get("type") not in WAITERS)
    if codex:
        # A person's gate must show at once even alongside a reviewer's.
        if doc.get("gates") and all(key in doc.get("review_gates", ()) for key in doc["gates"]):
            value["under_review"] = True
        waited_on += len(doc.get("running") or {})
    if waited_on:
        value["tools_running"] = waited_on
    # How many of those are teammates. Claude Code lists a teammate until it
    # is shut down, idle or not, so a count that is all teammates is a claim
    # the teammates' own published states can settle; the daemon reads them.
    teammates = sum(1 for t in doc.get("background") or [] if t.get("type") == "teammate")
    if teammates:
        value["teammates"] = teammates
    # Left out until a Stop has listed them: no list is not an empty one.
    if isinstance(doc.get("crons"), list):
        value["crons"] = doc["crons"]
        value["crons_at"] = doc.get("crons_at")
    if codex:
        value["model"] = payload.get("model")
        value["transcript_path"] = payload.get("transcript_path")
        # Its plan, kept from the last update_plan call; none until there is one.
        if doc.get("plan"):
            value["tasks"] = doc["plan"]
    elif tasks:
        # A Claude session's list is read whole on every event, since the
        # tool calls that change it are the events.
        listed = task_list_of(os.environ, value["session"])
        value["tasks"], done = read_tasks(os.path.join(TASK_LISTS_DIR, listed)) if listed else ([], None)
        if done is not None:
            value["tasks_done"] = done
    return value


#: The most base64 the session variable may carry. Every hook event writes
#: the variable to the pane's tty, the same tty Claude Code is redrawing its
#: status line on, and a write the tty cannot take whole lands in pieces: the
#: escape is cut and the rest of the base64 prints as text after the status
#: line (seen 2026-09-22 with five subagents, under the old 4 KB ceiling).
#: A bare state is about 260 bytes of base64; one subagent fits, more go to
#: a file beside the state document and the variable says only that.
VARIABLE_CEILING = 512
#: What the variable leaves behind when it is over the ceiling.
DETAIL_FIELDS = ("subagents", "question", "tasks", "tasks_done", "crons", "crons_at")


def _published_path(session_id, directory=None):
    return os.path.join(directory or STATE_DIR, session_id + ".published")


def carried(value, session_id, directory=None):
    """The published value -> the JSON text the variable carries.

    Whole when it fits. Otherwise the whole value is stored for the daemon to
    read, replaced by rename so it is never read half written, and the
    variable carries the rest with `detail: true`. When it cannot be stored
    the variable says `detail: false`: a card without its subagents, rather
    than a state that never arrives.
    """
    whole = _compact(value)
    if _fits(whole):
        return whole
    envelope = {key: item for key, item in value.items() if key not in DETAIL_FIELDS}
    try:
        file_whole(value, session_id, directory)
        envelope["detail"] = True
    except OSError:
        envelope["detail"] = False
    # A panel on another machine has no file to read: the folder rides in the
    # envelope while it fits, shortened before it is given up.
    folder = envelope.get("cwd")
    if isinstance(folder, str) and not _fits(_compact(envelope)):
        envelope["cwd"] = "/".join(folder.rstrip("/").split("/")[-2:])
        if not _fits(_compact(envelope)):
            del envelope["cwd"]
    return _compact(envelope)


def file_whole(value, session_id, directory=None):
    """Store the whole published value under the session for the daemon to
    read, replaced by rename so it is never read half written. Raises OSError."""
    if not session_id:
        raise OSError("no session to file the state under")
    path = _published_path(session_id, directory)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    temp = path + f".{os.getpid()}.tmp"
    with open(temp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(value))
    os.replace(temp, path)


#: The standing question, in a variable of its own: it does not fit beside the state.
QUESTION_VARIABLE = "claudeQuestion"
#: Label lengths tried, longest first, when a question has to be cut to fit.
LABEL_STEPS = (60, 40, 30, 20, 12, 8)
#: The panel's daemon writes this where it runs; a machine with hooks alone has none.
ENDPOINT = os.path.expanduser("~/.local/share/agents-sidebar/endpoint.json")


def _compact(doc):
    """`doc` as JSON with no spaces, the form both variables carry."""
    return json.dumps(doc, separators=(",", ":"))


def _fits(text):
    return len(base64.b64encode(text.encode())) <= VARIABLE_CEILING


def _longest_fitting(build, text):
    """`build(text cut to n characters)` for the largest n whose result fits, or None."""
    low, high, best = 0, len(text), None
    while low <= high:
        middle = (low + high) // 2
        made = build(clip(text, middle) if middle else "")
        if _fits(made):
            best, low = made, middle + 1
        else:
            high = middle - 1
    return best


def question_short(question, since):
    """The standing question as the text its variable carries, or None when it cannot travel.

    The shape is the question's own, with `since`: the time its gate opened,
    which pairs it with the state that names it. Every option is kept in its
    place or nothing is sent, since an answer is the option's number. A cut
    question keeps `preview`, as its pick still takes Enter.
    """
    if not isinstance(question, dict) or question.get("multi") or question.get("more") or "set" in question:
        return None
    if "options" in question:
        whole = _compact(dict(question, since=since))
        if _fits(whole):
            return whole
        drawn = {"preview": True} if question.get("preview") else {}
        if "id" in question:
            drawn["id"] = question["id"]
        for limit in LABEL_STEPS:
            labels = [clip(label, limit) for label in question["options"]]
            made = _longest_fitting(
                lambda text: _compact({"header": "", "question": text, "options": labels,
                                      "multi": False, "more": 0, **drawn, "since": since}),
                question.get("question") or "")
            if made:
                return made
        return None
    if question.get("tool"):
        return _longest_fitting(
            lambda text: _compact({"tool": question["tool"], "summary": text,
                                  "id": question.get("id"), "since": since}),
            question.get("summary") or "")
    return None


def written(text):
    """What stands in the question variable, as the state document remembers it."""
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def question_write(sent, question, since):
    """What to write to the question variable at this event -> (text or None, what now stands there).

    Written when the text to carry differs from what stands, and cleared
    when no question does; an event that changes neither writes nothing, so
    the terminal gets a second escape sequence only when the question
    changes. Compared by what was written, not by when the gate opened: a
    second gate raised while the first stands changes the question and
    leaves the oldest gate's time as it was.
    """
    text = question_short(question, since) if question and since is not None else None
    if text is None:
        return ("", None) if sent is not None else (None, None)
    return (None, sent) if sent == written(text) else (text, written(text))


def ancestor_pids():
    """This process's parents, nearest first, ending at pid 1 or a failed lookup."""
    pids = []
    pid = os.getppid()
    for _ in range(16):
        pids.append(pid)
        if pid <= 1:
            break
        try:
            out = subprocess.run(["/bin/ps", "-p", str(pid), "-o", "ppid="],
                                 capture_output=True, text=True, timeout=2).stdout.strip()
            pid = int(out)
        except (OSError, subprocess.SubprocessError, ValueError):
            break
    return pids


def nested_agent(environ, codex, ancestors):
    """Whether this hook belongs to an agent running inside another's tool.

    A `codex exec` started by a Claude Bash tool inherits Claude Code's
    environment and shares the pane's tty, so its hooks would publish a
    codexState over the pane's claudeState and the card would turn into a
    Codex card. Claude Code's own hooks always carry CLAUDECODE; only a Codex
    hook seeing it can be nested.

    CLAUDECODE alone is not proof: Codex 0.159 runs hooks in a shared daemon,
    and one first started from a Claude tool keeps that environment after the
    tool ends, then serves every later Codex. So the Claude named by
    CLAUDE_PID must still be among this hook's parents. `ancestors` is called
    only then, since walking parents costs a ps per step.
    """
    if not (codex and environ.get("CLAUDECODE")):
        return False
    return environ.get("CLAUDE_PID", "") in {str(pid) for pid in ancestors()}


#: The agents this handler speaks for, each by the session variable it writes.
VARIABLES = {"claude": "claudeState", "codex": "codexState", "omp": "ompState"}


def agent_of(args):
    """The handler's arguments after the event -> the agent whose event this
    is, or None for an --agent this handler does not know."""
    if "--codex" in args:
        return "codex"
    if "--agent" not in args:
        return "claude"
    named = args[args.index("--agent") + 1:][:1]
    return named[0] if named and named[0] in VARIABLES else None


def pid_sent(payload):
    """The pid an omp payload carries -> a positive integer, or None.

    omp runs as `bun`, so no process name finds it; its extension sends its
    own. Anything but a positive integer is no pid: zero and negatives
    address process groups."""
    pid = payload.get("pid")
    return pid if type(pid) is int and pid > 0 else None


def publish_to_tty(doc, payload, agent, tty, pid, front, store_locked=False):
    """Publish the question before the state that triggers the panel's read.

    The recheck holds the lock through publication. It saves the question digest
    with the fold so it never needs to take that lock a second time.
    """
    session_id = session_of(payload)
    value = published(doc, pid, payload, agent == "codex", time.time(), tasks=agent == "claude", front=front)
    if agent == "claude":
        text, standing = question_write(doc.get("question_sent"), value.get("question"), value.get("blocked_since"))
        if store_locked:
            doc["question_sent"] = standing
            write_state(session_id, doc)
            if not tty:
                return
        if text is not None:
            emit(text, tty, QUESTION_VARIABLE)
            if not store_locked:
                mark_question_sent(session_id, standing)
    emit(carried(value, session_id), tty, VARIABLES[agent])


def needs_recheck(agent, event, payload, gates):
    """Only Claude's outer REPL can end while an inner prompt still stands."""
    return (agent == "claude" and event == "PostToolUse" and payload.get("tool_name") == "REPL"
            and any(key not in (UNKEYED, payload.get("tool_use_id")) for key in gates))


def recheck(held, payload, tty, pid, front):
    """Poll without the state lock. A different turn or set of gates supersedes this observation."""
    session_id = session_of(payload)
    transcript = payload.get("transcript_path")
    if not session_id or not transcript:
        return
    session = _session_root(transcript) + ".jsonl"
    deadline = time.monotonic() + RECHECK_SECONDS
    while time.monotonic() < deadline:
        tail = _transcript_tail(session)
        interrupted = prompt_interrupted(held["gates"], transcript, tail)
        answered = () if interrupted else answered_tools(held, transcript, tail)
        if interrupted or answered:
            break
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.25, remaining))
    else:
        return

    fold_recheck(held, payload, tty, pid, front, interrupted, answered)


def same_prompt(doc, held):
    return doc["turn_started"] == held["turn_started"] and doc["gates"] == held["gates"]


def fold_recheck(held, payload, tty, pid, front, interrupted, answered=()):
    """Only the observer that still finds the held prompt under the lock may publish."""
    session_id = session_of(payload)
    # SessionEnd removes the lock file. Never recreate it for a departed session.
    try:
        lock = open(_state_path(session_id) + ".lock", "r+")
    except FileNotFoundError:
        return
    with lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        doc = read_state(session_id)
        if not same_prompt(doc, held):
            return
        folded = apply_event(doc, "Recheck", {}, "idle" if interrupted else None, answered=answered)
        publish_to_tty(folded, payload, "claude", tty, pid, front, store_locked=True)

    # A REPL result can answer just one of several prompts without another hook firing.
    if pid and folded["gates"] and folded["gates"] != held["gates"]:
        leave_watcher(folded, payload, tty, pid)


def watch_prompt(held, payload, tty, pid, wake):
    """Check once after registration too: Esc can land while the hook is still publishing."""
    session_id = session_of(payload)
    lock = _state_path(session_id) + ".lock"
    source = "transcript"
    while os.path.exists(lock) and same_prompt(read_state(session_id), held):
        # The state folder also wakes us for every other session's hooks.
        if source == "transcript" and prompt_interrupted(held["gates"], payload["transcript_path"]):
            fold_recheck(held, payload, tty, pid, in_front(pid), True)
            return
        source = wake()
        if source == "exit":
            return


def watch_gate(held, payload, tty, pid):
    """A transcript append, a state rename or Claude's exit wakes the child without a timer."""
    session = _session_root(payload["transcript_path"]) + ".jsonl"
    flags = select.KQ_EV_ADD | select.KQ_EV_CLEAR
    with closing(select.kqueue()) as queue, open(session, "rb") as transcript:
        folder = os.open(STATE_DIR, os.O_RDONLY)
        try:
            # write_state replaces the file, so an open descriptor on it would miss later writes.
            queue.control([
                select.kevent(transcript.fileno(), filter=select.KQ_FILTER_VNODE, flags=flags,
                              fflags=select.KQ_NOTE_WRITE | select.KQ_NOTE_EXTEND),
                select.kevent(folder, filter=select.KQ_FILTER_VNODE, flags=flags, fflags=select.KQ_NOTE_WRITE),
                select.kevent(pid, filter=select.KQ_FILTER_PROC, flags=flags, fflags=select.KQ_NOTE_EXIT),
            ], 0, 0)

            def wake():
                events = queue.control(None, 3)
                if any(event.filter == select.KQ_FILTER_PROC or event.flags & select.KQ_EV_ERROR for event in events):
                    return "exit"
                # A single batch can carry both the state rename and the transcript write.
                return "transcript" if any(event.ident == transcript.fileno() for event in events) else "state"

            watch_prompt(held, payload, tty, pid, wake)
        finally:
            os.close(folder)


def leave_watcher(doc, payload, tty, pid):
    held = {"turn_started": doc["turn_started"], "gates": doc["gates"]}
    detach(watch_gate, held, payload, tty, pid)


def leave_recheck(doc, payload, tty, pid, front):
    detach(recheck, doc, payload, tty, pid, front)


def detach(run, *args):
    """Let Claude finish its hook protocol immediately, including seeing EOF on both output pipes."""
    try:
        if os.fork():
            return
    except OSError:
        return
    try:
        null = os.open(os.devnull, os.O_RDWR)
        for fd in (0, 1, 2):
            os.dup2(null, fd)
        if null > 2:
            os.close(null)
        os.setsid()
        run(*args)
    except BaseException:
        os._exit(1)
    os._exit(0)


def main():
    event = sys.argv[1] if len(sys.argv) > 1 else ""
    # Codex runs this same handler: its hook events and payloads have the
    # shape Claude Code's do, measured by a probe hook on 2026-09-15. omp's
    # extension translates its own events into that shape.
    agent = agent_of(sys.argv[2:])
    if agent is None:
        return
    codex = agent == "codex"
    # A nested run speaks for no pane; the agent that started it does.
    if nested_agent(os.environ, codex, ancestor_pids):
        return
    payload = read_payload()
    if agent == "omp" and pid_sent(payload) is None:
        return
    state = state_for(event, payload)
    if codex and event == "PermissionRequest":
        settings = codex_settings(payload)
        if not codex_asks_a_person(payload, settings):
            state = "working"
        elif settings.get("approvals_reviewer") == "auto_review":
            state = "review"

    session_id = session_of(payload)
    gates_to_watch = set()
    if event == "SessionEnd":
        clear_state(session_id)
        clear_note(session_id)
        doc = blank_state()
    else:
        doc = update(session_id, event, payload, state, codex, omp=agent == "omp", gates_to_watch=gates_to_watch)

    # What the session is doing, not what one event said about one participant.
    # Published on every event, including the ones state_for reads as "changes
    # nothing": a subagent's exit changes nothing about that event and
    # everything about the session, and staying silent there left the last
    # child able to finish without ever restoring the row to idle.
    state = "" if event == "SessionEnd" else aggregate(doc)

    tty = find_tty()
    pid = pid_sent(payload) if agent == "omp" else agent_pid(tty, agent)
    variable = VARIABLES[agent]
    front = None

    if state is None:
        pass                     # nothing this event should change
    elif state == "":
        emit("", tty, variable)
        if agent == "claude":
            emit("", tty, QUESTION_VARIABLE)
    elif codex and not tty:
        # Codex runs its hooks in an app-server daemon that can outlive the
        # Codex that started it and serve the next one; from there no parent
        # holds a terminal. File the state where the panel pairs it to a pane.
        try:
            file_whole(published(doc, pid, payload, codex, time.time(), front=in_front(pid)), session_id)
        except OSError:
            pass
    else:
        front = in_front(pid)
        publish_to_tty(doc, payload, agent, tty, pid, front)

    # omp takes nothing back from its extension's child, and the task line's
    # commands are written for an agent that runs its own hooks.
    if agent == "omp":
        return

    # The task line: what the agent should be told about reporting its work.
    # Only where the panel runs: a machine with hooks alone has nothing that reads the reports.
    context = whisper(event, payload, read_note(session_id), time.time(), doc.get("reminded") or 0,
                      os.path.join(os.path.dirname(os.path.abspath(__file__)), "task.py"),
                      codex_task_tools(os.environ) if codex else task_tools(session_id, time.time()), codex) \
        if os.path.exists(ENDPOINT) else None
    if context:
        mark_reminded(session_id, time.time())
    added = [context]
    if codex and event == "UserPromptSubmit":
        added.append(link_context(session_id, time.time()))
    # A new Codex conversation hears what Claude Code keeps about the project,
    # while the panel's switch is on; a subagent works inside one that has.
    if codex and event == "SessionStart" and payload.get("source") in MEMORY_NOTE_SOURCES \
            and not payload.get("agent_id"):
        added.append(memory_note(payload.get("cwd"), os.path.expanduser("~"), time.time()))
    if agent == "claude" and event == "PostToolUse" and payload.get("tool_name") == "AskUserQuestion":
        added.append(taskmaster_note(session_id, payload))

    # stdout belongs to the hook protocol. Anything else corrupts it.
    sys.stdout.write(json.dumps(hook_output(event, "\n\n".join(filter(None, added)))))
    if agent == "claude" and gates_to_watch and session_id and payload.get("transcript_path") and pid:
        leave_watcher(doc, payload, tty, pid)
    if needs_recheck(agent, event, payload, doc["gates"]) and session_id and payload.get("transcript_path"):
        leave_recheck(doc, payload, tty, pid, front)


if __name__ == "__main__":
    main()
