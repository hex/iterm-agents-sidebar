#!/usr/bin/env python3.10
# ABOUTME: Serves the Agents panel and connects its actions to iTerm2.
# ABOUTME: Collects terminal state and streams it to the panel's local web view.
"""iTerm2 Toolbelt sidebar: every terminal session, agents first.

Runs as a Basic iTerm2 script (single file, stdlib only, no pip). The shebang
above is what iTerm2 parses to pick an interpreter -- it resolves
`iterm2env-3.10` from it -- so do not drop the version.
"""
import asyncio
import datetime
import errno
import hmac
import json
import math
import os
import re
import secrets
import select
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections import deque
from dataclasses import asdict, dataclass, field, replace
from enum import Enum
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

# AutoLaunch runs this file through runpy.run_path, which does not put its
# folder on the import path, so the modules beside it would not be found.
sys.path.insert(0, str(Path(__file__).resolve().parent))

import accounts  # noqa: E402
import activity  # noqa: E402
import alerts  # noqa: E402
import codex  # noqa: E402
import command_use  # noqa: E402
import context_usage  # noqa: E402
import disk_use  # noqa: E402
from http_wire import (LIVE_CLOSE, LIVE_PING, LIVE_PONG, REQUEST_HEAD_LIMIT,  # noqa: E402
                       RequestClosed, RequestRefused, live_accept, live_message, read_live_frame,
                       read_request, sse_frame, status_line)
import layout  # noqa: E402
import links  # noqa: E402
import mac_presence  # noqa: E402
import omp  # noqa: E402
import partners  # noqa: E402
import past  # noqa: E402
import phone_link  # noqa: E402
import phone_network  # noqa: E402
import phone_photo  # noqa: E402
import phone_push  # noqa: E402
import phone_voice  # noqa: E402
from phone_push import standing_question  # noqa: E402
import ports  # noqa: E402
import project_commands  # noqa: E402
import remote  # noqa: E402
import schedules  # noqa: E402
from sidebar_rules import (VIM_NORMAL, connection_refusal, prompt_refusal, remote_key_refusal,  # noqa: E402
                           remote_question_refusal, typing_refusal)
import sound  # noqa: E402
import marks  # noqa: E402
import tab_panes  # noqa: E402
import statusline  # noqa: E402
import tabcolour  # noqa: E402
import tabstatus  # noqa: E402
import tabunderline  # noqa: E402
import tailscale_cli  # noqa: E402
import taskmaster_duty  # noqa: E402
import update  # noqa: E402

#: Where the `cs` tool keeps its managed sessions. A terminal sitting anywhere
#: under here is an agent session even when nothing in the title says so.
CS_ROOT = Path.home() / ".claude-sessions"

#: Claude Code prefixes the terminal title with U+2733. It is the only signal
#: for an agent running outside a cs session directory -- jobName is useless
#: here, since it reports the foreground MCP subprocess (node, python3.12) or
#: nothing at all when there is no foreground job.
AGENT_TITLE_MARKER = "\u2733"

#: A working claim is refreshed by PostToolUse on every tool call, so silence
#: this long under one means the writer stopped reporting rather than that it
#: is still going. Generous, because a turn can think for a while without
#: touching a tool. Only `working` ages: idle is a resting state that nothing
#: refreshes and nothing needs to. A claim with a command running under its
#: pid, or with tools or background tasks the hook itself counts as open,
#: never ages: nothing fires while a session waits on those.
WORKING_GOES_STALE_AFTER = 300

#: Seconds for Codex's reviewer to rule before an open gate reads as waiting on you.
CODEX_REVIEW_HOLD = 12

#: How long a resume typed into a pane holds its button down while nothing
#: reports and the pane is back at the shell it was typed at: long enough for
#: the agent to start, short enough to try again after one that did not.
RESUME_HOLD = 60

#: What Resume types for a cs session, at a dead pane's prompt or in a Past
#: sessions tab. The click on Resume is the answer to cs's "Continue previous
#: conversation?", so --resume has cs reopen its recorded conversation without
#: reading a key. A cs that lacks the flag refuses it and opens nothing.
CS_RESUME = "cs . --resume"

#: A terminal whose foreground job is one of these is sitting at its prompt:
#: the shell itself is not a command anyone ran. A login shell reports "-zsh".
SHELLS = frozenset({"zsh", "bash", "fish", "sh", "dash", "ksh", "tcsh", "nu"})
#: How long a new tab gets to show a shell before a reopen gives up on it,
#: and how often it is asked: a login shell with mise and a prompt takes a
#: few seconds here.
SHELL_WAIT = 10.0
SHELL_POLL = 0.25

#: What a row shows for anything iTerm2 could not tell us.
UNKNOWN = "?"

#: Everything the page may ask of a session. Deliberately short: nothing here
#: takes arbitrary code, and `send` targets a named session id only. Alerts --
#: sounds, banners, the focus move to a blocked session and back -- are not
#: here: the daemon decides them from its own reading (alerts.Watch).
VERBS = ("focus", "send", "close",
         # text meant as the agent's next input; refused where it cannot
         # land (prompt_refusal). `send` stays raw keys, for keys typed into
         # a waiting prompt on purpose.
         "prompt",
         # reopen an exited agent's conversation where it died; the daemon
         # builds the command, the page sends no text.
         "resume",
         # Put aside a Claude Code draft with Ctrl+S. The answer takes another click.
         "stash",
         # pick an option of a standing AskUserQuestion; the daemon checks
         # the question and types only the keys that pick it.
         "answer")

#: What the page may do with accounts. Nothing here removes one.
ACCOUNT_OPS = ("add", "switch", "rename", "read")

#: Settings live in a file, not in the page. The daemon takes an ephemeral
#: port, so the page's origin changes on every restart and anything stored
#: per-origin goes with it.
SETTINGS_FILE = Path.home() / ".claude" / "agents-sidebar-settings.json"

#: The release number, YYYY.M.BUILD, written by release.sh. Nothing else
#: carries it: the plugin manifest and the panel both read from here.
VERSION_FILE = Path(__file__).resolve().parent / "VERSION"


def terminal_font(normal_font):
    """iTerm2's "PostScriptName size" for a profile's font -> the name, or None.

    The name goes into the page's stylesheet, so anything that is not a plain
    font name is refused rather than escaped.
    """
    if not isinstance(normal_font, str):
        return None
    name = re.sub(r"\s+\d+(\.\d+)?$", "", normal_font.strip())
    return name if re.fullmatch(r"[A-Za-z0-9._-]+", name) else None


def terminal_background(profile, theme):
    """The background iTerm2 paints for a session's profile -> "#rrggbb".

    A profile with separate colours for light and dark mode paints the one for
    iTerm2's theme, whose words (`theme`, from async_get_theme) say "dark" or
    "light"; its plain background colour is then unused.
    """
    if profile.use_separate_colors_for_light_and_dark_mode:
        colour = profile.background_color_dark if "dark" in theme else profile.background_color_light
    else:
        colour = profile.background_color
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in (colour.red, colour.green, colour.blue))


def version(path=None):
    """-> the release number, or None for a checkout that has none."""
    try:
        return (path or VERSION_FILE).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None

#: The daemon owns the shape. A key the page posts that is not here is a
#: version mismatch, not a new setting.
DEFAULT_SETTINGS = {
    "sound": True,
    "volume": 0.4,
    "sound_blocked": True,
    "sound_done": True,
    "focus_blocked": False,
    "return_after_blocked": True,
    # A turn that ended while you looked elsewhere: its card lifted under
    # any blocked card and washed green until you focus its pane, and the
    # word Done as iTerm2's badge in that pane.
    "finished_first": True,
    "finished_wash": True,
    "mark_badge": True,
    "notify": True,
    "notify_blocked": True,
    "notify_done": True,
    # Leave an account that is filling up, without being asked.
    "auto_switch": False,
    "context_threshold": 40,
    # A session tree at or over either reads as heavy: percent of one core,
    # and gigabytes resident.
    "cpu_threshold": 100,
    "memory_threshold": 2.0,
    # Decimal GB written in a day per card, and remaining on the home volume.
    "disk_threshold": 5.0,
    "low_disk_threshold": 50.0,
    "show_model": True,
    "show_branch": True,
    "show_task": True,
    "show_task_activity": True,
    "show_task_age": True,
    "show_task_bar": True,
    "show_task_list": True,
    # The foot offers the statusline bridge while settings.json lacks it,
    # until the offer is declined.
    "offer_statusline": True,
    # The word under each agent's tab title, in the panel's words; and the
    # foot's offer to take it over from iTerm2's own hooks, until declined.
    "tab_status": True,
    "offer_tab_status": True,
    "show_agents": True,
    "show_shells": True,
    # The list follows the terminals by default: a card sits where its tab
    # does, and nothing a session does moves it. "name" orders the cards by
    # name; "attention" gathers them by what they are doing.
    "order": "terminal",
    # The order the cards were dragged into, by name, top first. Used while
    # "order" is "hand"; a name not on screen keeps its place for its return.
    "hand_order": [],
    "expand_shells": False,
    # The accounts and limits at the foot, folded to the active account and
    # Codex by a click on their head.
    "limits_folded": False,
    # The History fold's tab last shown, the one the fold opens on.
    "history_tab": "sessions",
    # History's Activity counts cache reads in its tokens; off, it leaves
    # them out, as most of every week's tokens are the conversation read again.
    "activity_cache": False,
    # Settings cards whose bodies stay closed across panel restarts.
    "sheet_folds": ["on_card"],
    # A multiplier on the stylesheet's own sizes, so 1.0 means "as designed".
    "ui_scale": 1.0,
    # How a card says which agent runs in it, beyond the glyph on its facts line.
    "provider_mark": "groups",
    # The face a shell card's name wears: the panel's own, SF Mono, or the
    # default iTerm2 profile's font.
    "shell_font": "system",
    # How a session row stands on the canvas: a card, a hairline between
    # rows, air between them, a rule inset to the text column, the card's
    # outline alone, or Serenity's quiet list of only what changes what you do.
    "card_style": "cards",
    "card_anatomy": "task",
    # The panel's canvas takes the background of the terminal in front, and
    # every surface on it is derived from that colour.
    "follow_terminal": True,
    # Each card's iTerm2 tab wears its cs session's colour, over the pane's
    # own background.
    "tab_colour": True,
    # Experimental: dragging a card onto another links the two. Off, nothing
    # is linked and a link already made ends.
    "links": False,
    # Experimental: each agent card shows its project's commits per day for
    # twelve weeks. Off, no card asks git; History's Activity still does.
    "commit_heatmap": False,
    # Experimental: a new Codex session is handed the project's Claude Code
    # memory index, and OpenAI receives it with the session. Off, the Codex
    # hook reads none.
    "codex_memory_note": False,
    # Experimental: a Claude Code card offers its project's own slash commands, read from the project's
    # .claude/commands and .claude/skills: in its menu, as chips on the card, both, or off, when no
    # project is read.
    "project_commands": "both",
    # Experimental: the owner's paired iPhone reaches this panel over the tailnet. Off, nothing listens
    # beyond 127.0.0.1 and Tailscale is never asked.
    "phone_access": False,
    # The local networks the owner turned on for mobile access, each known by its router's hardware and IP
    # address, with when it was turned on: [{"hardware", "router", "since"}]. Only the Mac's own page changes it.
    "phone_networks": [],
    # Answers a Claude Code session's waiting question with the option the agent recommended, once a model judges the
    # owner would: the model asked, how sure it must be in percent, and how many minutes a question waits first, for an
    # owner who is away. At 0 it answers at once, with the owner at the Mac too.
    "taskmaster": False,
    "taskmaster_model": "opus",
    "taskmaster_sureness": 80,
    "taskmaster_wait": 10,
    "taskmaster_prompt": "",
    # The folders whose cards keep their questions for the owner, changed only through /taskmaster.
    "taskmaster_left": [],
}

#: Only the Mac's own page can change pairing and the networks that offer it.
MAC_SETTINGS = {"phone_access": "pairing is managed on the Mac", "phone_networks": "pairing is managed on the Mac"}

#: The settings that change what a session card shows, which every frame carries so a phone draws its cards as
#: the panel does. Named one by one: the rest of the settings never reach a phone this way. The frame also says
#: whether the taskmaster is on and how long a question waits for it (taskmaster_duty.Duty.step).
CARD_SETTINGS = ("context_threshold", "show_branch", "show_model", "show_task", "show_task_activity",
                 "show_task_age", "show_task_bar", "show_agents", "finished_first", "finished_wash", "project_commands",
                 "show_task_list", "show_shells", "auto_switch")

#: (low, high) for the values that are numbers.
SETTING_RANGES = {"volume": (0.0, 1.0), "context_threshold": (0, 100),
                  "cpu_threshold": (25, 1600), "memory_threshold": (0.5, 32.0),
                  "disk_threshold": (1.0, 50.0), "low_disk_threshold": (10.0, 200.0),
                  # Below 0.8 the 9px metadata stops being readable; above 1.6
                  # a row no longer fits the 250px the Toolbelt gives us.
                  "ui_scale": (0.8, 1.6),
                  "taskmaster_sureness": (60, 95), "taskmaster_wait": (0, 120)}

#: How many card names the hand order remembers, closed sessions included.
HAND_ORDER_MAX = 200


#: Why no card links while the experimental setting is off, and why a link
#: made before it was turned off ended.
LINKS_OFF = "linking is off in Settings"
LINKS_TURNED_OFF = "linking was turned off"

#: The values a setting that is one of a few words can take.
SETTING_CHOICES = {"provider_mark": ("tag", "corner", "groups", "off"),
                   "order": ("terminal", "name", "attention", "hand"),
                   "shell_font": ("system", "mono", "terminal"),
                   "card_style": ("cards", "hairlines", "air", "inset", "outlines", "serenity"),
                   "card_anatomy": ("task", "name"),
                   "history_tab": ("sessions", "activity"),
                   "project_commands": ("off", "menu", "card", "both"),
                   "taskmaster_model": ("opus", "fable", "sonnet", "haiku")}

#: The most characters a setting of the owner's own words holds; a longer save is refused whole, never cut.
SETTING_LONGEST = {"taskmaster_prompt": 2000}


def _taskmaster_prompt(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc").strip()


def _clean(settings):
    """Keep only known keys, coerced and clamped to something usable."""
    out = dict(DEFAULT_SETTINGS)
    for key, default in DEFAULT_SETTINGS.items():
        if key not in settings:
            continue
        value = settings[key]
        if key == "phone_networks":
            if isinstance(value, list):
                kept = [item for item in value if phone_network.turned_on(item) is not None]
                out[key] = [entry.wire() for entry in phone_network.turned_on_list(kept)]
            continue
        if isinstance(default, list):
            if isinstance(value, list):
                names = list(dict.fromkeys(name for name in value if isinstance(name, str) and name))
                # A folder that fell off taskmaster_left would have its questions answered.
                out[key] = names if key == "taskmaster_left" else names[:HAND_ORDER_MAX]
            continue
        if isinstance(default, bool):
            out[key] = bool(value)
        elif key == "taskmaster_prompt":
            if isinstance(value, str):
                out[key] = _taskmaster_prompt(value)
        elif key in SETTING_CHOICES:
            if isinstance(value, str) and value in SETTING_CHOICES[key]:
                out[key] = value
        else:
            try:
                value = type(default)(value)
            except (TypeError, ValueError, OverflowError):
                continue
            low, high = SETTING_RANGES[key]
            out[key] = max(low, min(high, value))
    return out


def load_settings(path=None):
    """-> the stored settings, filled in from the defaults.

    Any unreadable or half-written file falls back rather than taking the
    daemon down on the next start.
    """
    path = Path(path or SETTINGS_FILE)
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(DEFAULT_SETTINGS)
    if not isinstance(stored, dict):
        return dict(DEFAULT_SETTINGS)
    # A saved sheet keeps its existing layout until its owner chooses another.
    if "card_anatomy" not in stored:
        stored["card_anatomy"] = "name"
    return _clean(stored)


#: Held by each load-merge-replace of the settings file, so no two interleave and one's write never undoes another's.
#: Reentrant, so a route that reads and changes a value holds it across its own save_settings.
SETTINGS_LOCK = threading.RLock()


def save_settings(changes, path=None):
    """Merge `changes` over what is stored and write it back. -> the result.

    Written beside and renamed over, so a save that fails part way raises and leaves the stored sheet as it
    was, and a reader gets the old sheet or the new one, never half of one. A sheet that is a link to a file
    kept elsewhere stays one: the file it names is the one staged beside and renamed over. Holds SETTINGS_LOCK
    from the read to the rename.
    """
    with SETTINGS_LOCK:
        return _merge_and_replace(changes, path)


def _unreadable_phone_networks(path):
    """phone_networks as the settings file holds it, in a list of one, when the gateway cannot read it; None when
    it can or the file holds none."""
    try:
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(stored, dict) or "phone_networks" not in stored:
        return None
    value = stored["phone_networks"]
    return None if phone_network.turned_on_list(value) is not None else [value]


def _merge_and_replace(changes, path):
    path = Path(path or SETTINGS_FILE)
    merged = _clean({**load_settings(path), **(changes or {})})
    written = merged
    unreadable = _unreadable_phone_networks(path)
    if unreadable is not None and "phone_networks" not in (changes or {}):
        # Written back as stored: the gateway names a list it cannot read on the row until the owner fixes it, and a
        # save of another setting that wrote it cleaned would drop what it could not read without a word. The caller
        # gets it cleaned, as load_settings gives it.
        written = {**merged, "phone_networks": unreadable[0]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path = path.resolve()
    staged = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}")
    # O_EXCL after the unlink: a leftover of a run that died mid-save is never written through.
    staged.unlink(missing_ok=True)
    try:
        with os.fdopen(os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
            out.write(json.dumps(written, indent=1))
            out.flush()
            os.fsync(out.fileno())
        os.replace(staged, path)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    return merged

#: Permanent. iterm2.tool exposes no unregister, so a tool identifier used
#: once sits in the Toolbelt forever.
TOOL_IDENTIFIER = "com.hexul.agents-sidebar"
TOOL_DISPLAY_NAME = "Agents"

#: Clicking a notice brings iTerm2 forward. Which tab it lands on is whichever
#: was last in front: reaching a named session would mean baking this daemon's
#: port and token into the notification, and both change on every restart.
ITERM_BUNDLE_ID = "com.googlecode.iterm2"

#: Our own sender, assembled by install.sh: a notification wears its sender's
#: icon and name and nothing the poster passes changes that, and
#: UNUserNotificationCenter refuses to run outside a bundle. Both reasons the
#: bundle exists.
NOTIFIER_APP = Path.home() / ".local" / "share" / "agents-sidebar" / "Agents.app"

#: Where a script finds this daemon: the port and token change on every
#: restart, and the Toolbelt URL was the only other place they were written.
ENDPOINT_FILE = NOTIFIER_APP.parent / "endpoint.json"


def write_private(path, payload):
    """Write `payload` to `path` as JSON, readable by its own user alone. -> None.

    Written beside and renamed over, so a reader gets the old file or the
    new one, never half of one.
    """
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    staged = path.with_name(f"{path.name}.{os.getpid()}")
    # O_EXCL: a leftover from a run that died mid-write keeps its own mode.
    staged.unlink(missing_ok=True)
    descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as out:
        json.dump(payload, out)
    os.replace(staged, path)


def write_endpoint(path, port, token, pid):
    """Say where the daemon listens, readable by its own user alone. -> None.

    Written beside and renamed over, so a script reading it mid-restart gets
    the old file or the new one, never half of one. The token on disk is no
    more than that user can already do: drive iTerm2 directly.
    """
    write_private(path, {"port": port, "token": token, "pid": pid})

#: What each moment says. The session's own name is the title, so the message
#: only has to finish the sentence.
NOTIFY_MESSAGES = {
    # Blocked is a question or a tool waiting for permission; a question
    # says itself in the body, so this covers what is known to be neither.
    "blocked": "needs you",
    "done": "finished a turn",
}

#: One standing notice for account switches: a second switch replaces the first.
SWITCH_NOTICE_ID = "account-switch"


def switch_notice_argv(app, name, why):
    """agents-notifier's argv for an account the daemon switched to on its own."""
    exe = str(Path(app) / "Contents" / "MacOS" / "agents-notifier")
    return [exe, "post", "--id", SWITCH_NOTICE_ID, "--title", f"Switched to {name}", "--body", why]


def switch_log_line(event):
    """One account event from the meter loop, as the log says it."""
    if event["kind"] == "switched":
        return f"auto-switch -> {event['name']} ({event['why']})"
    if event["kind"] == "blocked":
        return f"auto-switch: nowhere to go, {event['why']}"
    return f"auto-switch refused: {event['why']}"

#: macOS shows no more buttons than this on a notice.
NOTICE_BUTTONS = 4


def notify_argv(app, session_id, name, kind, question, remote=False, refusal=None, not_answered=None):
    """agents-notifier's argv for one moment, or None for a moment we skip.

    `kind` is a key of NOTIFY_MESSAGES, or "clear" to take a standing notice
    down. `question` is the row's, when the session is asking one: its
    options become buttons, and Other -- which Claude Code offers unless it
    draws the options beside their previews -- becomes the reply field. A
    multi-select question gets neither, since one button cannot express
    several picks. Any other gated tool gets a single
    Allow button. A finished turn offers a reply that becomes the next prompt.
    A session on another machine (`remote`) gets no reply field: a reply is a
    typed line, and only single keys are typed into a remote pane. One the
    daemon would type no key into now (`refusal`, the card's own reason) gets
    no buttons either, as its card offers none. One posted because a button's
    keys were not typed (`not_answered`, the reason) says so in the card's
    words and offers nothing to press.
    """
    exe = str(Path(app) / "Contents" / "MacOS" / "agents-notifier")
    if kind == "clear":
        return [exe, "remove", "--id", session_id]
    body = NOTIFY_MESSAGES.get(kind)
    if body is None:
        return None
    argv = [exe, "post", "--id", session_id,
            # The sender titles an empty string with its own name, which is
            # not what this is about.
            "--title", name or "Session"]
    if not_answered:
        return argv + ["--body", f"not answered: {not_answered}"]
    if kind == "done":
        return argv + ["--body", body] + ([] if remote else ["--reply", "Next prompt"])
    if question and "options" in question:
        body = question.get("question") or body
        if question.get("more"):
            body += f" (+{question['more']} more)"
        argv += ["--body", body]
        if not question.get("multi") and not refusal:
            for n, label in enumerate(question["options"][:NOTICE_BUTTONS], 1):
                argv += ["--button", f"{n}={label}"]
            if not remote and not question.get("preview"):
                argv += ["--reply", "Other"]
        return argv
    if question and question.get("tool"):
        # One action is all macOS shows flat; two fold into an Options menu.
        # Allow is the one worth a click, and No stays in the terminal.
        return argv + ["--body", "wants to run: " + (question.get("summary") or question["tool"])] \
            + ([] if refusal else ["--button", "allow=Allow"])
    return argv + ["--body", body]


def notify_response(line, kind, question):
    """One line the sender printed -> (verb, text) for act, or (None, None).

    A click brings the session forward. Allow on a tool gate sends 1, the
    Yes of every permission prompt. A button sends the keys that pick that
    option (option_keys). A reply to a question picks Other -- the option
    after the last listed -- and types the text, and sends nothing where
    there is no Other; a reply to a finished turn is the next prompt. Both are sent
    only while the question the buttons were built for still stands, since
    keystrokes into whatever replaced it are the one failure this must not
    have. The next prompt goes as `prompt`, so act refuses it once the
    session waits on a question or its agent has exited.
    """
    try:
        response = json.loads(line)
        action = response.get("action")
    except (ValueError, TypeError, AttributeError):
        return None, None
    if action == "default":
        return "bring", None
    if action == "reply":
        text = response.get("text") or ""
        if kind == "done":
            return "prompt", text + "\n"
        if question and "options" in question and not question.get("preview"):
            return "send", f"{len(question['options']) + 1}{text}\n"
        return None, None
    if action == "allow" and question and question.get("tool") and "options" not in question:
        # Yes is option 1 on every Claude Code permission prompt.
        return "send", "1"
    if isinstance(action, str) and action.isdigit() and question and "options" in question:
        if 1 <= int(action) <= min(len(question["options"]), NOTICE_BUTTONS):
            return "send", "".join(option_keys(question, int(action)))
    return None, None


def _typed(standing, answered):
    """How many steps of the standing question the card has typed: the
    answered entry names that question, with its count (1 when it has none)."""
    if not isinstance(answered, dict):
        return 0
    if {key: value for key, value in answered.items() if key not in ("typed", "cut_off")} != standing:
        return 0
    return answered.get("typed", 1)


def answer_was_cut(standing, answered):
    """Only a cut on the question still waiting leaves the pane to the terminal."""
    return bool(isinstance(answered, dict) and answered.get("cut_off") and _typed(standing, answered))


def next_answered(standing, answered):
    """The answered entry once one more step of `standing` has been typed."""
    return {**standing, "typed": _typed(standing, answered) + 1}


#: What a gate card's Yes and No type, per row provider (None is Claude).
#: The shortcut, not an option number: neither CLI tells the hook which
#: options its prompt shows, and Yes and Esc mean the same on all of them.
GATE_KEYS = {None: {"yes": "1", "no": "\x1b"}, "claude": {"yes": "1", "no": "\x1b"},
             "openai": {"yes": "y", "no": "\x1b"}}


#: The kinds of answer refusal, each a 409's "code", which a client acts on: its "error" words are for people.
ANSWER_REFUSALS = ("malformed", "not_on_card", "no_question", "no_gate", "no_gate_id", "not_yes_or_no", "replaced",
                   "answered", "cut_off", "wrong_step", "not_an_option", "remote_pane", "tmux_synchronized", "tmux_unread",
                   "draft", "session_gone", "access_changed", "iterm2_refused", "unanswered", "takes_no_prompt",
                   "not_claude", "nothing_to_stash", "stash_held", "unknown_notice")


@dataclass(frozen=True)
class AnswerRefused:
    """Why a click on a card's answer button, or any other typing (type_keys), did not type all its keys: its kind,
    one of ANSWER_REFUSALS, the words its client shows, and how many of the keys are in the pane: none when the daemon
    refused the click, so the card may offer it again."""
    code: str
    reason: str
    typed: int = 0
    #: For a click on the wrong step of a set, the step it waits on: the set's length for its Submit step.
    step: int | None = None

    def __post_init__(self):
        if self.code not in ANSWER_REFUSALS:
            raise ValueError(f"answer refusal {self.code!r} ({self.reason!r}) is not one of {ANSWER_REFUSALS}")


MALFORMED_ANSWER = AnswerRefused("malformed", "malformed answer")
NO_QUESTION = AnswerRefused("no_question", "no question is waiting")
ANSWERED_FROM_CARD = AnswerRefused("answered", "already answered from the card")
CUT_ANSWER = AnswerRefused("cut_off", "An answer was cut off here. Finish it in the terminal.")
UNKNOWN_NOTICE = AnswerRefused("unknown_notice", "this notification is out of date")
DRAFT_HELD = AnswerRefused(
    "draft", "Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)")
LEFT_HELD = AnswerRefused(
    "draft", "an earlier prompt was cut off and may still be in the box: look at the pane, then send again")
TMUX_SYNCHRONIZED = AnswerRefused("tmux_synchronized",
                                  "tmux would copy the keys to every pane of its window: synchronize-panes is on")


def gate_keys(request, standing, answered, provider):
    """A click on a gate card's Yes or No -> the key to type, or AnswerRefused.

    Typed only onto the gate the button was drawn for, named by the id the
    hook gave it, and only once while it stands.
    """
    keys = GATE_KEYS.get(provider)
    if keys is None:
        return AnswerRefused("not_on_card", "the panel knows no keys for this agent's prompts")
    if not isinstance(request["gate"], str):
        return MALFORMED_ANSWER
    if request["gate"] not in keys:
        return AnswerRefused("not_yes_or_no", "a permission prompt takes yes or no")
    gate = standing.get("id")
    if not isinstance(gate, str):
        return AnswerRefused("no_gate_id", "the permission prompt carries no id")
    if request.get("id") != gate:
        return AnswerRefused("replaced", "another permission prompt stands now")
    if _typed(standing, answered):
        return ANSWERED_FROM_CARD
    return keys[request["gate"]]


#: Claude Code's picker steps between the questions of a set with these,
#: Left stopping at the first and Right at the review step. Each goes as
#: one write: a lone Esc would cancel the whole set.
LEFT, RIGHT = "\x1b[D", "\x1b[C"


def at_step(questions, step):
    """The arrows that walk Claude Code's picker to `step` from wherever it
    stands: Left to the first question, then Right to the step, or Right
    alone to the review step. On a lone pick-any question Left goes to the first
    option. No arrows for a lone pick-one question, whose picker has no tab
    bar."""
    if len(questions) == 1 and not questions[0].get("multi"):
        return []
    if step == len(questions):
        return [RIGHT] * len(questions)
    return [LEFT] * len(questions) + [RIGHT] * step


def option_keys(asked, number):
    """The keys that pick option `number` of a pick-one question on Claude Code.

    The digit picks outright from a list. Beside their previews it only
    moves the cursor, and Enter, typed as a write of its own, picks
    (measured on 2.1.318). A question published without `preview` is a list.
    """
    return [str(number)] + (["\r"] if asked.get("preview") else [])


def ticked_keys(pick, options, lone):
    """A pick-any question's Submit -> its ticked digits, then Tab, or None.

    Claude Code's digits toggle boxes, so each is typed once and in order;
    the one after the last option ticks an empty free-text box. Tab moves to
    the next question, or on a lone question to the Submit line under its
    options. Enter submits there, while a digit would still toggle a box
    (measured on 2.1.348 and 2.1.353).
    """
    if type(pick) is not list or not pick:
        return None
    if any(type(one) is not int or not 1 <= one <= len(options) for one in pick):
        return None
    if len(set(pick)) != len(pick):
        return None
    return [str(one) for one in sorted(pick)] + ["\t"] + (["\r"] if lone else [])


def answer_keys(text, standing, answered, provider=None):
    """answer_click's keys, or None where it refuses the click."""
    keys = answer_click(text, standing, answered, provider)
    return None if isinstance(keys, AnswerRefused) else keys


def voice_question(row, answered=None):
    """Only offer questions whose entire range of answers the card can type."""
    asked = standing_question(row)
    provider = row.get("provider")
    if (not asked or not phone_voice.valid_id(asked.get("id")) or provider == "omp"
            or row.get("remote_refusal") or not row.get("session_id")):
        return None
    if "tool" in asked:
        keys = GATE_KEYS.get(provider)
        if asked["tool"] and keys and not any(typing_refusal(row, [key]) for key in keys.values()):
            return asked
        return None
    steps = asked.get("set") or [asked]
    if answer_was_cut(asked, answered) or ("set" in asked and _typed(asked, answered)):
        return None
    if ("question" not in asked or not asked.get("options")
            or ("set" in asked and len(steps) < 2)
            or asked.get("more", len(steps) - 1) != len(steps) - 1):
        return None
    for one in steps:
        if not one.get("options") or not (one.get("question") or one.get("header")):
            return None
        if (one.get("multi") or "set" in asked) and (provider not in (None, "claude") or row.get("host")):
            return None
        if row.get("host") and (one.get("preview") or typing_refusal(row, [str(len(one["options"]))])):
            return None
    return asked


def answer_click(text, standing, answered, provider=None, *, hand=None, voice_steps=None):
    """A click on a card's answer button -> the keys to type, or AnswerRefused saying why none are.

    The page sends the option's number and the question it drew the button
    for; `standing` is the row's question now and `answered` what this
    session has typed into it from the card. The digit goes only to the
    question the button was drawn for, once: a replaced question and a second
    click send nothing. A set is walked in order: each question once, then
    Submit (1; 2 is Cancel, which throws the set away), and a click must name
    the step the daemon expects next. A question answered in the terminal is
    not seen: on Claude Code `at_step` first walks the picker back to the
    card's question; elsewhere the card's next click answers the question
    after it. A pick-one question takes the keys `option_keys` gives; a
    multi-select question takes its ticks as a list, typed by `ticked_keys`.
    A taskmaster Hand or a voice click may submit all picks together, starting
    before the card has answered any step and ending with Submit.

    The keys come back as a list, each typed as its own write, led by the
    arrows that take the pane to the question the click was meant for. A
    gate card's click goes to `gate_keys` instead. An omp card is never
    answered here: omp draws its own dialogs, and these keys were built for
    Claude Code's and Codex's prompts.
    """
    if provider == "omp":
        return AnswerRefused("not_on_card", "omp draws its own prompts: answer in its pane")
    voice = isinstance(text, phone_voice.Click)
    try:
        request = text.request() if voice else json.loads(text)
    except (ValueError, TypeError):
        return MALFORMED_ANSWER
    if not isinstance(request, dict):
        return MALFORMED_ANSWER
    if not isinstance(standing, dict):
        return NO_QUESTION
    if answer_was_cut(standing, answered):
        return CUT_ANSWER
    typed = _typed(standing, answered)
    walk = "picks" in request
    if walk and ((not isinstance(hand, taskmaster_duty.Hand) and not voice) or provider not in (None, "claude")
                 or set(request) != {"picks", "question"} or not standing.get("set")):
        return MALFORMED_ANSWER
    if "gate" in request:
        if "tool" not in standing:
            return AnswerRefused("no_gate", "no permission prompt is waiting")
        key = gate_keys(request, standing, answered, provider)
        return key if isinstance(key, AnswerRefused) else [key]
    try:
        pick, meant = request["picks" if walk else "pick"], request["question"]
    except KeyError:
        return MALFORMED_ANSWER
    if "options" not in standing:
        return NO_QUESTION
    if meant != standing.get("question"):
        return AnswerRefused("replaced", "another question stands now")
    questions = standing.get("set") or [standing]
    if walk:
        if typed:
            return ANSWERED_FROM_CARD
        if voice:
            # Use each card click's own navigation, including the review step.
            keys = []
            if len(pick) != len(questions):
                return MALFORMED_ANSWER
            for index, choices in enumerate([*pick, [1]]):
                submit = index == len(questions)
                step = "submit" if submit else index
                value = choices if not submit and questions[index].get("multi") else choices[0]
                click = json.dumps({"question": meant, "step": step, "pick": value})
                part = answer_click(click, standing, answered, provider)
                if isinstance(part, AnswerRefused):
                    return part
                keys.extend(part)
                if voice_steps is not None:
                    voice_steps.append(len(keys))
                answered = next_answered(standing, answered)
            return keys
        if (not isinstance(pick, list) or len(pick) != len(questions) or len(questions) < 2
                or any(one.get("multi") or type(number) is not int or not 1 <= number <= len(one["options"])
                       for one, number in zip(questions, pick))):
            return AnswerRefused("not_an_option", "not one of the question's options")
        keys = at_step(questions, 0)
        for one, number in zip(questions, pick):
            keys.extend(option_keys(one, number))
        return keys + ["1"]
    if typed > len(questions) or (typed == len(questions) and "set" not in standing):
        return ANSWERED_FROM_CARD
    expected = typed if typed < len(questions) else "submit"
    if "set" in standing and request.get("step") != expected:
        return AnswerRefused("wrong_step", f"wrong step: the set waits on step {expected}", step=typed)
    # The arrows, Tab and the ticks were measured on Claude Code only:
    # another agent's card types its one pick and takes no ticks.
    measured = provider in (None, "claude")
    asked = questions[typed] if typed < len(questions) else {"options": ["Submit answers"]}
    if asked.get("multi") and not measured:
        return AnswerRefused("not_on_card", "the panel ticks no boxes in this agent's prompts: answer in its pane")
    if asked.get("multi"):
        keys = ticked_keys(pick, asked["options"], "set" not in standing)
    elif type(pick) is not int or not 1 <= pick <= len(asked["options"]):
        keys = None
    else:
        keys = option_keys(asked, pick) if measured else [str(pick)]
    if not keys:
        return AnswerRefused("not_an_option", "not one of the question's options")
    return at_step(questions, typed) + keys if measured else keys


def agent_row(snapshot, session_id):
    agents = {"groups": [group for group in snapshot.get("groups", []) if group.get("name") == "AGENTS"]}
    return find_row(agents, session_id)


def prompt_refusal_in(snapshot, session_id):
    """prompt_refusal for that session's row in `snapshot`.

    Only an AGENTS row can take a prompt. A pane listed under SESSIONS is a
    plain shell -- one whose agent exited cleanly lands there with no state,
    so prompt_refusal alone would let the shell run the text.
    """
    row = agent_row(snapshot, session_id)
    if row is None and find_row(snapshot, session_id) is not None:
        return "no agent runs there"
    return prompt_refusal(row)


def photo_refusal_in(snapshot, session_id):
    """Why a phone's photo may not be typed into that session's row in `snapshot`, which lists it, or None.

    The path names a file on this Mac, so a remote agent would get a path to
    nothing there. What `@` does in Codex or omp is unmeasured, so a photo
    reaches Claude Code alone. Past those, a photo is a prompt's start and
    takes prompt_refusal's rules.
    """
    row = agent_row(snapshot, session_id)
    if row is None:
        return "no agent runs there"
    if row.get("host"):
        return f"the photo stays on this Mac; {row['host']} cannot read it"
    if row.get("provider") not in (None, "claude"):
        return "a photo reaches only a Claude Code session"
    return prompt_refusal(row)


SHOT_LIMIT = 16
SHOT_TOOLS = ("mcp__agents-sidebar__mark_photo",)


def shot_ready(root, conversation, now):
    """Even a build without shot tools needs a marker from a mod that files camera replies."""
    if not links.is_ready(root, conversation, now):
        return False
    marker = links.read_json(root, conversation, "shot-tools.json")
    if not marker or "refused" in marker or marker.get("session", conversation) != conversation:
        return False
    tools = marker.get("tools")
    return (isinstance(tools, list) and all(isinstance(name, str) for name in tools)
            and all(name in tools for name in SHOT_TOOLS))


def read_shots(root, conversation, typed, *, include_turn=False):
    """A conversation's newest shots in file order, limited to paths typed into this pane. Turn ids stay local."""
    data = links.read_json(root, conversation, "shots.json")
    if not data or not isinstance(data.get("shots"), list):
        return []
    shots = []
    for entry in data["shots"]:
        if not isinstance(entry, dict):
            continue
        name, state, at = entry.get("photo"), entry.get("state"), entry.get("at")
        if not isinstance(name, str) or not phone_photo.NAME.fullmatch(name) or name not in typed:
            continue
        if state not in ("working", "answered", "stopped", "queued") or not isinstance(entry.get("turn"), str):
            continue
        # Comparing directly rejects NaN and infinity without converting a huge integer to a float.
        if type(at) not in (int, float) or not 0 <= at <= 4_102_444_800:
            continue
        if "reason" not in entry:
            continue
        reason = entry["reason"]
        if isinstance(reason, str):
            reason = "".join(c for c in reason if unicodedata.category(c) not in ("Cc", "Cs"))[:120]
        elif reason is not None:
            continue
        shots.append({"photo": name, "state": state, "at": at, "reason": reason})
        if include_turn:
            shots[-1]["turn"] = entry["turn"]
        if len(shots) == SHOT_LIMIT:
            break
    return shots


def shot_mark(mark):
    """Keep only the fields the phone draws. Bound each coordinate before adding even a pair of them."""
    def unit(n):
        return type(n) in (int, float) and 0 <= n <= 1

    if not isinstance(mark, dict):
        return None
    kind = mark.get("kind")
    result = {"kind": kind}
    if kind == "arrow":
        for key in ("from", "to"):
            point = mark.get(key)
            if not isinstance(point, list) or len(point) != 2 or not all(map(unit, point)):
                return None
            result[key] = point
    elif kind in ("box", "ring", "label"):
        x, y = mark.get("x"), mark.get("y")
        if not unit(x) or not unit(y):
            return None
        result.update(x=x, y=y)
        if kind != "label":
            w, h = mark.get("w"), mark.get("h")
            if not unit(w) or not unit(h) or not w or not h or x + w > 1 or y + h > 1:
                return None
            result.update(w=w, h=h)
    else:
        return None
    if kind == "label" or "label" in mark:
        key = "text" if kind == "label" else "label"
        label = mark.get(key)
        if not isinstance(label, str):
            return None
        label = "".join(c for c in label if unicodedata.category(c) not in ("Cc", "Cs")
                        and not "\u202a" <= c <= "\u202e" and not "\u2066" <= c <= "\u2069").strip()
        if not 1 <= len(label) <= 40:
            return None
        result[key] = label
    return result


def read_shot_reply(root, conversation, typed, name):
    """Recheck the index on disk: a resubmit may have overtaken the frame, leaving an earlier turn's file."""
    entries = read_shots(root, conversation, typed, include_turn=True)
    shot = next((entry for entry in entries if entry["photo"] == name), None)
    if shot is None:
        return 404, {"error": "no such shot"}
    pending = 404, {"error": "the shot has no answer yet"}
    if shot["state"] != "answered":
        return pending
    stem = name[:-4]
    answer = links.read_marker(root, conversation, "shot", stem)
    if answer is None:
        if links.oversized(root, conversation, "shot", stem):
            return 422, {"error": "the answer is too long to read"}
        return pending
    text, cut, marks = answer.get("text"), answer.get("cut"), answer.get("marks")
    if (answer.get("turn") != shot["turn"] or answer.get("photo") != name
            or not isinstance(text, str) or not isinstance(cut, bool) or not isinstance(marks, list)):
        return pending
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs"))
    valid = []
    for mark in marks:
        if (checked := shot_mark(mark)) is not None:
            valid.append(checked)
            if len(valid) == 16:
                break
    return 200, {"text": text[:16000], "cut": cut or len(text) > 16000, "marks": valid}


def still_answered(answered, snapshot):
    """Keep only the answers whose question still stands on its row.

    Once a question closes it is forgotten, so the same words asked again
    later can be answered from the card again.
    """
    return {session_id: entry for session_id, entry in answered.items()
            if _typed((find_row(snapshot, session_id) or {}).get("question"), entry)}


def response_target(line, own_session_id):
    """Which session's notice one sender's line answers.

    macOS hands every response for the bundle to one running sender,
    whichever notice was clicked, so a sender prints the notice's id with
    the response and the daemon routes on it. A line without one is the
    sender answering for itself.
    """
    try:
        named = json.loads(line).get("id")
    except (ValueError, TypeError, AttributeError):
        named = None
    return named if isinstance(named, str) and named else own_session_id


def keystrokes(text):
    """Text for a session -> the writes that type it, Enter on its own.

    A newline written together with text reaches Claude Code as a pasted
    block, where a newline is a line break; sent by itself, as carriage
    return, it is the Enter key.
    """
    if text.endswith(("\n", "\r")):
        body = text[:-1]
        return ([body] if body else []) + ["\r"]
    return [text] if text else []


def prompt_keystrokes(row, text):
    """A prompt for the agent in `row` -> the writes that type it (keystrokes). Into Claude Code each carriage return,
    alone or before a newline, goes in as a newline, a line break in the same prompt, and each tab as a space: Claude
    Code takes a typed carriage return for Enter, which would submit the text before it, and drops a typed tab. The
    text a checked prompt files in send.json is then the text the pane gets. A Codex or omp row gets the text as it
    comes."""
    if row.get("provider") in (None, "claude"):
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    return keystrokes(text)


class Notices:
    """One standing notice per session: the sender process behind it.

    The sender stays alive until the notice is acted on, so the response
    reaches a daemon that still remembers the session and nothing about this
    daemon -- port, token -- is ever written into a notification. A new notice
    for the same session replaces the old, and a session going back to work
    takes its notice down.
    """

    def __init__(self):
        self._procs = {}
        self._asked = {}

    def standing(self, session_id):
        proc = self._procs.get(session_id)
        return proc if proc is not None and proc.returncode is None else None

    def asked(self, session_id):
        """(kind, question) the standing notice was built from, or None."""
        return self._asked.get(session_id) if self.standing(session_id) else None

    def asked_of(self, session_id, sender):
        """(kind, question) `sender`'s own notice was built from, or None once
        that notice was replaced or taken down.

        By identity: a sender prints its response and exits at once, so its
        exit can be seen before its line is read.
        """
        return self._asked.get(session_id) if self._procs.get(session_id) is sender else None

    def replace(self, session_id, proc, kind, question):
        self.clear(session_id)
        self._procs[session_id] = proc
        self._asked[session_id] = (kind, question)

    def clear(self, session_id):
        proc = self._procs.pop(session_id, None)
        self._asked.pop(session_id, None)
        if proc is not None and proc.returncode is None:
            proc.terminate()

    async def retire(self, session_id):
        """Take the standing notice down and wait until it is gone.

        A sender's exit removes the notice by id, and its replacement will
        carry the same id: posted before the old sender has finished, the
        new notice is the one that disappears.
        """
        proc = self._procs.pop(session_id, None)
        self._asked.pop(session_id, None)
        if proc is None or proc.returncode is not None:
            return
        proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), 2)
        except asyncio.TimeoutError:
            pass

    def forget(self, session_id, proc):
        """Drop `proc` once it ended on its own, unless it was replaced first."""
        if self._procs.get(session_id) is proc:
            del self._procs[session_id]
            self._asked.pop(session_id, None)


def card_label(frame_row):
    """What a card is called in log lines and refusals: its label, or its pane id when it has none."""
    return frame_row.get("label") or frame_row["session_id"]


def find_row(snapshot, session_id):
    """The panel's row for that session, or None when it does not list it."""
    for group in snapshot.get("groups", []):
        for row in group.get("rows", []):
            if row.get("session_id") == session_id:
                return row
    return None


def checks_draft(row, verb):
    """A new prompt can join unsent text even after a turn ends. Raw keys answer a prompt only while blocked."""
    return bool(row) and row.get("provider") in (None, "claude") and (verb == "prompt" or row.get("state") == "blocked")


def row_label(snapshot, session_id):
    """What the panel calls that session, or "" when it does not list it.

    The notice takes its title from here rather than from iTerm2 so that the
    banner and the card always say the same thing -- teammates included, which
    the panel names by their agent name and iTerm2 does not know about.
    """
    row = find_row(snapshot, session_id)
    return row.get("label", "") if row else ""


def statusline_offer(state, settings):
    """Should the foot offer the statusline bridge? Only while settings.json
    lacks it and can take it, and until the person says not now."""
    return state == "missing" and bool(settings["offer_statusline"])


#: How long a model counts for switching after its last use. A Fable request
#: refused at the limit ends within a second; the retry that follows should
#: find an account with Fable room, and balancing should not return to one
#: without it meanwhile.
MODEL_HOLD_SECONDS = 600
#: How long a model still counts against a switch target after its last use:
#: one that runs in bursts must not send the login to an account whose limit
#: for it is spent, only to leave it again on the next burst.
RECENT_MODEL_SECONDS = 2 * 3600


def model_use(snapshot, now):
    """When each model family the Claude sessions on the panel and their
    subagents use was last in use: {"opus": now, "fable": <when it ended>}.
    A running agent uses its model now and a finished subagent until it
    ended. One whose model is not known yet is left out: it reports one
    within seconds, and counting every limit meanwhile moved the account for
    a limit nothing ran. None only when no running agent has reported a
    model, so every limit decides; {} when no Claude session runs. An exited
    session uses nothing."""
    used, unknown = {}, False
    for group in snapshot.get("groups", []):
        for row in group["rows"]:
            if row.get("state") in (None, "exited") or row.get("provider") not in (None, "claude"):
                continue
            for agent in [row] + [sub for sub in row.get("subagents") or []
                                  if sub.get("provider") in (None, "claude")]:
                ended = None if agent is row else agent.get("ended")
                if agent.get("model"):
                    family, at = accounts.family(agent["model"]), now if ended is None else ended
                    used[family] = max(at, used.get(family, at))
                elif ended is None:
                    unknown = True
    return None if unknown and not used else used


def held_models(used, seen, now):
    """The families switching counts, and `seen` brought up to date: each in
    `used`, and each used within MODEL_HOLD_SECONDS, which outlasts the
    finished subagents the next prompt clears. `seen` keeps each for
    RECENT_MODEL_SECONDS, for `recent_models`. No Claude session counts
    nothing, and models not known yet stay None."""
    if used is None:
        return None, seen
    if not used:
        return set(), seen
    merged = {**seen, **{family: max(at, seen.get(family, at)) for family, at in used.items()}}
    seen = {family: at for family, at in merged.items() if now - at <= RECENT_MODEL_SECONDS}
    return {family for family, at in seen.items() if now - at <= MODEL_HOLD_SECONDS}, seen


def recent_models(seen, now):
    """The families used within RECENT_MODEL_SECONDS, from `held_models`'
    record: what a switch target is judged on."""
    return {family for family, at in seen.items() if now - at <= RECENT_MODEL_SECONDS}


def notifies_itself(row):
    """Whether the row's agent already tells the terminal about its own moments."""
    return row.get("provider") == "omp"


def notify_wanted(kind, session_id, active, app_active):
    """Whether a notice is worth posting, given what you are looking at.

    Pointless only when that very session is in front AND iTerm2 is the
    frontmost application. Another tab of the same window still gets one --
    that is the case a shell hook cannot see, and the one that matters most.

    Unknown focus posts: a banner you did not need costs less than a question
    you never saw.
    """
    if kind == "clear":
        return True
    return not (session_id == active and app_active is True)


#: The profile fields that define a hotkey window's hotkey.
HOTKEY_FIELDS = ["Name", "Has Hotkey", "HotKey Key Code", "HotKey Modifier Flags", "HotKey Window AutoHides"]

#: NSEvent modifier flag bits, in the order System Events lists them.
HOTKEY_MODIFIERS = [(1 << 17, "shift down"), (1 << 18, "control down"),
                    (1 << 19, "option down"), (1 << 20, "command down")]


def hotkey_summon(profiles):
    """The osascript argv for a profile's hotkey, or None if it has no
    key to press or the profile says its window stays visible on resign.

    A hidden hotkey window answers to nothing the API offers -- activating the
    app, the window or the session leaves it hidden, and AppleScript does not
    list it -- so the panel presses the key iTerm2 itself listens for. A
    hotkey that is a double-tapped modifier alone has no key code to press.
    """
    for profile in profiles:
        if not profile.get("Has Hotkey") or not profile.get("HotKey Key Code"):
            continue
        if "HotKey Window AutoHides" in profile and not profile["HotKey Window AutoHides"]:
            return None
        flags = profile.get("HotKey Modifier Flags") or 0
        held = ", ".join(word for bit, word in HOTKEY_MODIFIERS if flags & bit)
        return ["osascript", "-e",
                f'tell application "System Events" to key code {profile["HotKey Key Code"]} using {{{held}}}']
    return None


def classify(path, auto_name, agent_state=None, agent_job=False):
    """One session's cwd, title, reported state and foreground job -> (kind, label).

    Pure. `kind` is "agent" or "shell"; `label` is what the row shows.

    A path under the cs root is deliberately NOT evidence of an agent: it says
    which directory a terminal is in, not what is running there, and a shell
    cd'd into a session directory inherits the same path.
    """
    # iTerm2 hands back None for a variable it cannot resolve. Say so rather
    # than guessing -- a plausible wrong cwd is worse than a visible "?".
    resolved = Path(path) if path else None
    if resolved is None:
        label = UNKNOWN
    elif resolved == Path.home():
        label = "~"
    else:
        label = resolved.name

    marked = bool(auto_name) and auto_name.startswith(AGENT_TITLE_MARKER)
    # Union, not any one alone: a session running inside tmux loses the marker
    # to tmux but still reports state, an agent that has not reported yet
    # still carries the marker, and a Codex TUI has neither until its first
    # prompt, when the process itself is the only evidence there is.
    if marked or agent_state or agent_job:
        # A cwd says where a terminal is standing, not which session it is:
        # one session cd'd into another session's directory and took its name.
        # The marked title survives any cd, so prefer it when it is there.
        return ("agent", subagent_label(auto_name) or label if marked else label)
    # A plain terminal is a place, and its row says what its prompt says:
    # the path from home. The basename alone repeats the agent card above
    # it when both stand in the same directory.
    return ("shell", tilde_path(resolved) if resolved else label)


#: omp opens every title with its brand, then one mark for the state, then
#: the session's label: `π > label`, `π ! label`, `π <spinner frame> label`.
OMP_TITLE_BRAND = "\u03c0"
OMP_TITLE_MARKS = {">": "idle", "!": "blocked"}


def omp_title_state(auto_name):
    """An omp pane's title -> "idle", "working", "blocked" or "unknown"; None
    when the title is not omp's.

    The title is the only thing omp publishes without an extension loaded into
    it. Working is whatever mark is not one of the other two: the spinner's
    frames are a setting, and a terminal that cannot animate gets a colon.
    "unknown" is omp with its title states switched off (`π: label`, or the
    brand alone).
    """
    if not auto_name:
        return None
    brand, _, rest = auto_name.partition(" ")
    if brand == OMP_TITLE_BRAND + ":" or auto_name == OMP_TITLE_BRAND:
        return "unknown"
    if brand != OMP_TITLE_BRAND or not rest:
        return None
    return OMP_TITLE_MARKS.get(rest.split(" ", 1)[0], "working")


def omp_title_topic(auto_name):
    """An omp title -> the name omp gave the session, or None when it gave none.

    The word after the brand is the state mark, whatever glyph it is; with
    title states off the brand's own colon stands there instead.
    """
    if omp_title_state(auto_name) is None:
        return None
    brand, _, rest = auto_name.partition(" ")
    if brand == OMP_TITLE_BRAND:
        rest = rest.partition(" ")[2]
    return rest.strip() or None


def tilde_path(path):
    """A path as a prompt writes it: home and below as `~/...`, others whole."""
    try:
        return "~/" + str(path.relative_to(Path.home())) if path != Path.home() else "~"
    except ValueError:
        return str(path)


def shell_title(session_name, auto_name, path):
    """The title a person gave a plain terminal's tab, or None.

    zsh's default title is user@host:path and iTerm2's automatic name is the
    shell's own; both repeat what the row already says, so only a title
    that mentions neither the shell nor the place is worth a line.
    """
    if not session_name or session_name == auto_name:
        return None
    place = os.path.basename(path) if path else None
    if place and place in session_name:
        return None
    if session_name.lstrip("-") in SHELLS:
        return None
    return session_name


def agent_name(session_name):
    """A pane's name -> the agent running in it, or None.

    iTerm2 reports "agy-executor (node /path/to/mcp)" -- the agent's name, then
    whatever process is in the foreground. Only the first part identifies it.
    """
    if not session_name:
        return None
    # The marker is Claude Code's punctuation for "this pane is an agent", not
    # part of what the agent is called. A row reading "* general-purpose" is
    # showing the prefix as if it were a name.
    name = session_name.split(" (", 1)[0]
    return name.lstrip(AGENT_TITLE_MARKER).strip() or None


def subagent_label(auto_name):
    """A subagent pane's title -> the agent type it is running, or None.

    Claude Code titles a subagent pane with its type, e.g. "* general-purpose",
    which is what distinguishes it from the parent it shares a directory with.
    """
    if not auto_name:
        return None
    stripped = auto_name.lstrip(AGENT_TITLE_MARKER).strip()
    return stripped or None


def position(session, panes_in_tab, many_windows):
    """Where a session sits, as something a person can act on.

    Deliberately NOT tab_id: that is iTerm2's monotonic identifier, so six tabs
    can read t27. A number that looks like a position and is not one is the
    misleading display this design forbids.
    """
    where = "t{}".format(session["tab_index"])
    if panes_in_tab[(session["window_index"], session["tab_index"])] > 1:
        where += "\u00b7{}".format(session["pane_index"])
    if many_windows:
        # Tab indices restart per window, so t5 alone is ambiguous.
        where = "w{}\u00b7".format(session["window_index"]) + where
    return where


def _blocks(rows):
    """Rows -> each top-level card with everything nested in it.

    A card's block is its own row plus the teammates indented under it and
    the worktree cards docked to it; moving the rows flat would put an
    indent under whatever row happened to land above it.
    """
    blocks = []
    for row in rows:
        if blocks and (row["depth"] or row.get("worktree_of") or row.get("partner_of")):
            blocks[-1].append(row)
        else:
            blocks.append([row])
    return blocks


def _placed_by(block):
    """The card whose place a block takes: a pair's lower card, the one dropped on; else the block's own."""
    return next((row for row in block if row.get("partner_of")), block[0])


def by_name(rows):
    """Top-level cards in name order, each with everything nested in it."""
    blocks = sorted(_blocks(rows), key=lambda block: _placed_by(block)["label"].casefold())
    return [row for block in blocks for row in block]


def dock_partners(rows, pairs):
    """Each pair's upper card, with everything nested in it, moved to just before the lower card's block, so every
    order keeps the two together where the card dropped on was. A pair one of whose cards is not a top-level card
    here is left as it is."""
    for upper, lower in pairs:
        blocks = _blocks(rows)
        top = {block[0]["session_id"]: block for block in blocks}
        if upper not in top or lower not in top:
            continue
        moved = top[upper]
        gone = {id(row) for row in moved}
        rest = [row for row in rows if id(row) not in gone]
        at = next(i for i, row in enumerate(rest) if row is top[lower][0])
        rows[:] = rest[:at] + moved + rest[at:]
        moved[0]["partner"] = {"side": "upper", "with": lower}
        top[lower][0]["partner"] = {"side": "lower", "with": upper}
        top[lower][0]["partner_of"] = upper
    return rows


def by_hand(rows, names):
    """Top-level cards in the order they were dragged into, each with
    everything nested in it. A card whose name was never placed goes after
    every placed one, in the order it came."""
    place = {name: at for at, name in enumerate(names)}
    blocks = sorted(_blocks(rows), key=lambda block: place.get(_placed_by(block)["label"], len(place)))
    return [row for block in blocks for row in block]


#: The order agents' groups take. Fixed, so a group stays put when a session
#: of another agent opens above it; an agent not named here comes after.
PROVIDER_ORDER = ("claude", "openai", "omp")


#: How long a card holds a new state before the attention order moves it.
#: A tool pause reads as idle and a turn that just ended still has the
#: person's eyes on it; neither is a move.
ATTENTION_DWELL_SECONDS = 30

#: After this long at rest a card in the attention order is tinted, and
#: more strongly after the second: the sessions that slipped the mind.
RESTED_SECONDS = (600, 1800)


def placement(row, now):
    """Which attention group a card belongs to, "working" or "idle".

    The settled state decides: a card whose state changed less than the
    dwell ago stays with the group its earlier state put it in, and a state
    that itself never held the dwell put it nowhere, so a short turn after a
    rest leaves the card at rest and a short rest in a turn leaves it
    working. A prompt held open is part of a turn, so a blocked card is
    among the working.
    """
    state = row.get("state")
    rested = row.get("idle_since")
    if state == "blocked":
        return "working"
    if state == "working":
        since = row.get("working_since")
        recent = since is not None and now - since < ATTENTION_DWELL_SECONDS
        settled_rest = rested is not None and since is not None and since - rested >= ATTENTION_DWELL_SECONDS
        return "idle" if recent and settled_rest else "working"
    prompt = row.get("turn_started")
    recent = rested is not None and now - rested < ATTENTION_DWELL_SECONDS
    settled_turn = prompt is not None and rested is not None and rested - prompt >= ATTENTION_DWELL_SECONDS
    return "working" if recent and state == "idle" and settled_turn else "idle"


def observed_clocks(seen, sessions, now):
    """Give the sessions that publish no clocks the daemon's own: when their
    turn began and when they last came to rest, as the daemon saw it.

    -> (what is now known, the sessions). `seen` maps a session id to
    (state, turn began, last rest); a session gone from the list is dropped.
    Only a session with a state and none of the three clocks is touched.
    """
    known = {}
    for session in sessions:
        state = session.get("agent_state")
        if state not in ("working", "blocked", "idle") or any(
                session.get(clock) is not None for clock in ("working_since", "idle_since", "turn_started")):
            continue
        was, turn, rest = seen.get(session["session_id"], (None, None, None))
        if was != state:
            if state == "idle":
                rest = now
            elif was in (None, "idle"):
                turn = now
        known[session["session_id"]] = (state, turn, rest)
        session["idle_since"] = rest
        session["working_since"] = turn if state == "working" else None
        session["turn_started"] = turn
    return known, sessions


def by_attention(rows, now):
    """Top-level cards gathered into the working and then the idle group,
    each marked with its group, the longest turn and the longest rest first.

    The keys are the clocks of the states themselves, so two cards keep
    their order for as long as both stay put; one with no clock goes last.
    """
    def judged(head):
        bucket = placement(head, now)
        clock = head.get("turn_started") if bucket == "working" else head.get("idle_since")
        return (bucket == "idle", clock is None, clock or 0)

    def lead(block):
        """The head a block is judged by: its own, or its partner card's when that one is more urgent."""
        return min([block[0]] + [row for row in block if row.get("partner_of")], key=judged)

    blocks = sorted(_blocks(rows), key=lambda block: judged(lead(block)))
    for block in blocks:
        head, winner = block[0], lead(block)
        head["bucket"] = placement(winner, now)
        rested = winner.get("idle_since")
        if head["bucket"] == "idle" and rested is not None:
            passed = sum(1 for limit in RESTED_SECONDS if now - rested >= limit)
            if passed:
                head["rested"] = passed
    return [row for block in blocks for row in block]


def by_provider(rows):
    """Top-level cards gathered by agent, each group in the order it had."""
    def place(block):
        provider = block[0].get("provider") or "claude"
        return PROVIDER_ORDER.index(provider) if provider in PROVIDER_ORDER else len(PROVIDER_ORDER)
    return [row for block in sorted(_blocks(rows), key=place) for row in block]


#: A lead's place in the band: a question held open, then a turn that ended
#: unseen, then everyone else.
BAND_TIERS = {"blocked": 0, "finished": 1}


def band(rows, unseen, by_provider):
    """Top-level cards gathered so that blocked leads come first, then leads
    whose turn ended while nobody looked, then the rest, each tier in the
    order it had. -> the rows, blocks intact.

    This is the one exception to the terminal order's promise that nothing
    a session does moves a card: a card that wants the eyes is lifted to
    where they land, and sinks back when they have. "Finished first" off
    keeps the promise whole. A lifted lead wears its tier as `band` and
    sheds the attention order's rest. In that order a finished lead's group
    becomes "done", which the page heads above Working; a blocked lead
    sheds its group and sits above every head. With the provider groups
    on, the band runs inside each group, so no card crosses a provider
    heading.
    """
    def tier(block):
        # Any card of the block speaks for it: the lead, a docked worktree
        # or a linked partner each has a pane of its own that wants the
        # eyes. Unseen alone says finished: it already drops a sid that
        # began a turn, and keeps one through a Stop hook's brief flip.
        cards = [row for row in block if not row["depth"]]
        if any(row.get("state") == "blocked" for row in cards):
            return "blocked"
        if any(row["session_id"] in unseen for row in cards):
            return "finished"
        return None

    def lift(blocks):
        lifted = sorted(blocks, key=lambda block: BAND_TIERS.get(tier(block), len(BAND_TIERS)))
        for block in lifted:
            place = tier(block)
            if place is not None:
                block[0]["band"] = place
                block[0].pop("rested", None)
                if place == "finished" and "bucket" in block[0]:
                    block[0]["bucket"] = "done"
                else:
                    block[0].pop("bucket", None)
        return lifted

    runs = []
    for block in _blocks(rows):
        provider = block[0].get("provider") if by_provider else None
        if runs and runs[-1][0] == provider:
            runs[-1][1].append(block)
        else:
            runs.append((provider, [block]))
    return [row for _, blocks in runs for block in lift(blocks) for row in block]


def snapshot(sessions, order="terminal", group_by_provider=False, now=None, hand_order=(), pairs=(), here=None):
    """Raw session dicts -> the payload the page renders.

    Agents first, then everything else. Order within a group is the order
    handed in, which is the order iTerm2 enumerates windows, tabs and panes,
    so a card sits where its terminal does and nothing a session does moves
    it; `order` "name" puts the top-level cards in name order instead, and
    "attention" gathers them by what they are doing, judged at `now`, the
    moment a scheduled prompt's next run is told from too; "hand"
    puts the agent cards in the order of the names in `hand_order`, which
    the payload carries back so the page can tell a frame sorted before a
    drop from one sorted after it. `pairs` lists (upper pane, lower pane)
    partnerships, each drawn as one block in every order. `here` is this
    machine's name, which the payload's `hosts` needs once a session is on
    another (see machines). Each input dict needs session_id, window_id,
    tab_id, path, auto_name and job_name.
    """
    now = time.time() if now is None else now
    # A tab is only worth numbering by pane when it actually has more than one,
    # and a window prefix is noise until a second window exists.
    panes_in_tab = {}
    for session in sessions:
        key = (session["window_index"], session["tab_index"])
        panes_in_tab[key] = panes_in_tab.get(key, 0) + 1
    many_windows = len({session["window_index"] for session in sessions}) > 1

    # A cs directory is one logical session however many panes it occupies. The
    # first pane found is the parent; later ones in the same directory are its
    # subagents, which is what the extra panes of an agent-team session are.
    # Grouping by directory rather than by title is deliberate: a session
    # running inside tmux loses its title to tmux, so titles cannot say which
    # pane is the parent.
    # Directory -> the rows in it, in the order they were enumerated. A child
    # must sit next to its own parent: depth without adjacency renders a
    # subagent under whichever unrelated row happens to precede it, which is a
    # lie the eye believes instantly.
    families = {}
    teammates = []          # (lead's claude session id, name) per row, in row order
    leads = {}              # claude session id -> its row
    by_path = {}            # an agent's directory -> its row, first one wins
    worktrees = []          # (row, main worktree path, own path) for linked worktrees

    rows = {"agent": [], "shell": []}
    for session in sessions:
        kind, label = classify(session.get("path"), session.get("auto_name"),
                               session.get("agent_state"), session.get("agent_job"))
        resolved = Path(session["path"]) if session.get("path") else None
        # A family is one tab, not one directory. Two cs sessions open on the
        # same repo share a directory and nothing else, and keying on the
        # directory alone nested one under the other -- `cs: beacon` drawn as
        # a child of `atlas`, in a different tab, seen live 2026-09-08. A pane an
        # agent spawns is a split of that agent's own tab, so the tab is what
        # makes two panes relatives.
        home = (session.get("window_id"), session.get("tab_id"),
                session.get("path")) if session.get("path") else None
        # Sharing a directory is not enough to be a subagent: a plain shell
        # cd'd into a session directory shares it too, and nesting one under
        # the session -- labelled with its own prompt string -- is a lie the
        # indent makes look official. A real subagent pane carries Claude
        # Code's marker or has reported a state.
        # A subagent is a marked pane sharing a family with an agent already
        # listed, whose title differs from that parent's. Compared against the
        # parent's title rather than the current directory basename: a session
        # that cd's into a subdirectory changes the latter and would otherwise
        # look like a child of itself.
        # A teammate says so itself. Its transcript carries the team it was
        # spawned into; an ordinary session's carries none, however much else
        # the two have in common. Three earlier rules asked whether a pane
        # RESEMBLED a child -- marked title, shared directory, differing name
        # -- and each one nested a session that merely worked in the same
        # place. Resemblance was never evidence.
        #
        # A pane whose transcript cannot be read has no team and stays flat.
        # That is the safe direction: two rows say less, a false parent says
        # something untrue.
        # ...and something to be a child OF. A teammate whose lead has not
        # reported yet has no family to join, and an indent under nothing is
        # the same false claim pointing at empty space.
        child = (kind == "agent" and bool(session.get("team"))
                 and home is not None and bool(families.get(home)))
        if child:
            # A child repeating its parent's directory name would give two
            # identical rows. Prefer the agent's own name -- what Claude Code
            # puts on the teammate badge -- and fall back to its type.
            # The name Claude Code calls it by, then the name iTerm2 has for
            # the pane, then the agent type off the title. The type is the
            # weakest of the three: "general-purpose" says what a thing is and
            # never which one, so two of them are indistinguishable.
            label = (session.get("agent_name")
                     or agent_name(session.get("session_name"))
                     or subagent_label(session.get("auto_name"))
                     or label)

        # A teammate's process names its lead's session outright; that is
        # settled after every row exists, since the lead may be enumerated
        # later, and it holds wherever the teammate runs.
        if kind == "agent" and session.get("parent_session"):
            teammates.append((session["parent_session"],
                              session.get("agent_name") or agent_name(session.get("session_name"))
                              or subagent_label(session.get("auto_name")) or label))
        row = {
            "depth": 1 if child else 0,
            "session_id": session["session_id"],
            "window_id": session["window_id"],
            "tab_id": session["tab_id"],
            "label": label,
            "position": position(session, panes_in_tab, many_windows),
        }
        if resolved:
            row["path"] = tilde_path(resolved)
        # jobName is honest for a plain shell -- nvim really is what that
        # terminal is doing. For an agent it names the foreground MCP child, so
        # showing it would imply something false. An idle shell has no
        # foreground job at all, which is indistinguishable here from a job we
        # failed to read, so the column is omitted rather than claiming "?".
        job = session.get("job_name")
        if kind == "shell" and job and job.lstrip("-") not in SHELLS:
            row["job"] = job
            row["running"] = True
        # A lead whose working claim rests on its teammates alone is settled
        # by their states once they sit under it, so the claim rides along
        # until then, with how many teammates it counts.
        if (kind == "agent" and session.get("agent_state") == "working"
                and session.get("tools_running") is not None
                and session["tools_running"] == session.get("teammates")):
            row["_held_by_teammates"] = session["teammates"]
        if kind == "shell":
            title = shell_title(session.get("session_name"), session.get("auto_name"), session.get("path"))
            if title:
                row["title"] = title

        # Optional signals. Absent means absent -- a key with a placeholder
        # would assert something false, and a session whose state cannot be
        # read is not "idle".
        if session.get("colour"):
            row["colour"] = session["colour"]
        if session.get("task"):
            row["task"] = session["task"]
        # The one thing a script inside the pane can name it by: inside tmux
        # $ITERM_SESSION_ID is whatever the tmux server was started with.
        if session.get("tty"):
            row["tty"] = session["tty"]
        # What a phone opens a terminal on (spec decision 6): only a pane of this Mac's own tmux server.
        if session.get("tmux_pane"):
            row["tmux_pane"] = session["tmux_pane"]
            row["tmux_socket"] = session["tmux_socket"]
        if kind == "agent":
            # Claude rows are the page's unmarked default; others name themselves.
            if session.get("provider") not in (None, "claude"):
                row["provider"] = session["provider"]
            if session.get("agent_state"):
                row["state"] = session["agent_state"]
            if session.get("resumable"):
                row["resumable"] = True
            # The same test context_target makes, so the page offers the
            # breakdown only where the daemon would run it.
            conversation = session.get("conversation")
            if (session.get("provider") == "claude" and isinstance(conversation, str)
                    and CONVERSATION_ID.fullmatch(conversation) and not session.get("host")):
                row["context_readable"] = True
            if session.get("context") is not None:
                row["context"] = session["context"]
            if session.get("model"):
                row["model"] = session["model"]
            if session.get("effort"):
                row["effort"] = session["effort"]
            if session.get("topic"):
                row["topic"] = session["topic"]
            if session.get("in_front"):
                row["in_front"] = session["in_front"]
            # Claude Code's vim mode, from its statusline: in NORMAL mode typed text runs as vim commands.
            if session.get("vim"):
                row["vim"] = session["vim"]
            if session.get("remote_refusal"):
                row["remote_refusal"] = session["remote_refusal"]
            # At rest the agent's last stated intent still stands, and on a
            # card that would read as work going on.
            if session.get("doing") and session.get("agent_state") in ("working", "blocked"):
                row["doing"] = session["doing"]
            # Not nested under the branch: a session whose HEAD cannot be read
            # still has however many subagents it has.
            if session.get("agents"):
                row["agents"] = session["agents"]
            if session.get("subagents"):
                row["subagents"] = session["subagents"]
            if session.get("tasks"):
                row["tasks"] = session["tasks"]
            if session.get("tasks_done") is not None:
                row["tasks_done"] = session["tasks_done"]
            if session.get("stop_error"):
                row["stop_error"] = session["stop_error"]
            # A list reported empty has nothing for a card to show.
            if session.get("crons"):
                row["crons"] = scheduled(session["crons"], session.get("crons_at"), now)
            if session.get("blocked_since") is not None:
                row["blocked_since"] = session["blocked_since"]
            if session.get("question"):
                # The page, screenshots and notices all read the row: a
                # secret in the command leaves here as ***. The matcher that
                # pairs a Codex prompt with its running command reads the
                # session, not the row.
                question = session["question"]
                row["question"] = dict(question, summary=masked(question["summary"])) \
                    if question.get("summary") else question
            if session.get("working_since") is not None:
                row["working_since"] = session["working_since"]
            if session.get("idle_since") is not None:
                row["idle_since"] = session["idle_since"]
            if session.get("turn_started") is not None:
                row["turn_started"] = session["turn_started"]
            if session.get("shells"):
                row["shells"] = [dict(shell, label=masked(shell["label"]), command=masked(shell["command"]))
                                 for shell in session["shells"]]
            if session.get("started_at") is not None:
                row["started_at"] = session["started_at"]
            if session.get("details"):
                row["details"] = session["details"]
            if session.get("heavy"):
                row["heavy"] = session["heavy"]
            if session.get("usage"):
                row["usage"] = session["usage"]
            if session.get("ports"):
                row["ports"] = session["ports"]
            # A nested row works in its parent's project, whose card shows it.
            if session.get("commits") and not child:
                row["commits"] = session["commits"]
            if session.get("commands") and not child:
                row["commands"] = session["commands"]
        if session.get("branch"):
            row["branch"] = session["branch"]
        # Any row can be on another machine: an agent's, or a shell in a tmux server there.
        if session.get("host"):
            row["host"] = session["host"]
        if kind == "agent" and session.get("claude_session"):
            leads[session["claude_session"]] = row
        if kind == "agent" and session.get("parent_session"):
            row["_lead"] = teammates[-1]
        if kind == "agent" and not child and session.get("path"):
            by_path.setdefault(session["path"], row)
            # Git names the main worktree; failing that, cs's own naming
            # does: `<base>@<feature>` beside a session directory `<base>`
            # is that project, whatever the shell's path or the checkout
            # says. Beside it only: a `<base>` in another folder is another
            # project.
            main_path = session.get("worktree_of") or sibling_base(session["path"])
            if main_path:
                worktrees.append((row, main_path, session["path"]))
        if kind == "agent" and home:
            families.setdefault(home, []).append(row)
        else:
            rows[kind].append(row)

    # Emit each family whole, in the order its parent first appeared, so the
    # list still never re-sorts on anything a session does.
    for family in families.values():
        rows["agent"].extend(family)

    # Then teammates that name a listed lead move under it, after any child
    # already there, and take the name Claude Code calls them by. One whose
    # lead is not listed stays where it is: an indent under nothing is a
    # claim pointing at empty space.
    for row in [r for r in rows["agent"] if "_lead" in r]:
        lead_session, name = row.pop("_lead")
        row["label"] = name
        lead = leads.get(lead_session)
        if lead is None or lead is row:
            continue
        rows["agent"].remove(row)
        row["depth"] = 1
        row.pop("commits", None)
        row.pop("commands", None)
        at = rows["agent"].index(lead) + 1
        while at < len(rows["agent"]) and rows["agent"][at]["depth"]:
            at += 1
        rows["agent"].insert(at, row)

    settle_leads_held_by_teammates(rows["agent"])

    # A session in a linked worktree of another session's repo is its own
    # card, placed right after that session and everything nested in it, and
    # named by its feature: cs names the directory `<repo>@<feature>`, and
    # the branch already has its own chip. A directory without an `@` is
    # named by its branch. One whose main session is not open stays where it
    # is under its own name.
    for row, main_path, path in worktrees:
        main = by_path.get(main_path)
        if main is None or main is row or row not in rows["agent"]:
            continue
        # The row moves with its own nested rows, which follow it directly.
        start = rows["agent"].index(row)
        end = start + 1
        while end < len(rows["agent"]) and rows["agent"][end]["depth"]:
            end += 1
        family = rows["agent"][start:end]
        del rows["agent"][start:end]
        row["worktree_of"] = main["session_id"]
        feature = Path(path).name.partition("@")[2]
        if feature or row.get("branch"):
            row["label"] = feature or row["branch"]
        at = rows["agent"].index(main) + 1
        while at < len(rows["agent"]) and (rows["agent"][at]["depth"]
                                           or rows["agent"][at].get("worktree_of") == main["session_id"]):
            at += 1
        rows["agent"][at:at] = family

    dock_partners(rows["agent"], pairs)
    if order == "name":
        for kind in rows:
            rows[kind] = by_name(rows[kind])
    elif order == "attention":
        rows["agent"] = by_attention(rows["agent"], now)
    elif order == "hand":
        rows["agent"] = by_hand(rows["agent"], hand_order)
    if group_by_provider:
        rows["agent"] = by_provider(rows["agent"])
    mark_busy_teammates(rows["agent"])

    groups = [
        {"name": "AGENTS", "rows": rows["agent"]},
        {"name": "SESSIONS", "rows": rows["shell"]},
    ]
    # A header over nothing reads as breakage, and costs a row of a narrow panel.
    payload = {"groups": [group for group in groups if group["rows"]],
               "hand_order": list(hand_order) if order == "hand" else []}
    hosts = machines(sessions, here)
    if hosts:
        payload["hosts"] = hosts
    return payload


def machines(sessions, here):
    """The machines the sessions' panes reach, this one (`here`) first -> [{host, agents, ...}].

    [] when every pane is on this machine: a list naming this machine alone
    states a resting fact. Another machine follows in the order its first
    pane is enumerated, so the list never re-sorts. `agents` counts the rows
    with a provider. Another machine answers while any pane to it has its
    transport in front; otherwise `reason` gives the words its cards refuse a
    key with. `reported` is the freshest event its states carry, stamped by
    that machine's clock.
    """
    if not any(session.get("host") for session in sessions):
        return []
    if not here:
        raise ValueError(f"no name for this machine beside {sorted({s['host'] for s in sessions if s.get('host')})}")
    found = {None: {"host": here, "local": True, "agents": 0}}
    answering = set()
    for session in sessions:
        host = session.get("host")
        machine = found.setdefault(host, {"host": host, "agents": 0})
        machine["agents"] += bool(session.get("provider"))
        if host is None:
            continue
        if session.get("job_name") in TRANSPORTS:
            answering.add(host)
        reported = session.get("reported_at")
        if reported is not None:
            machine["reported"] = max(reported, machine.get("reported", reported))
    for host, machine in found.items():
        if host is not None and host not in answering:
            machine["reason"] = connection_refusal(host)
    return list(found.values())


def mark_busy_teammates(rows):
    """Give each lead the number of its teammates that are working. -> None.

    A teammate is its own session in its own pane with its own state, so a
    lead reads idle while work goes on under it. The count is the honest
    middle: the lead still says what its own pane is doing.
    """
    lead = None
    for row in rows:
        if not row.get("depth"):
            lead = row
        elif lead is not None and row.get("state") == "working":
            lead["busy_kids"] = lead.get("busy_kids", 0) + 1


def settle_leads_held_by_teammates(rows):
    """Put a lead that only its teammates hold at working to rest when none
    of them works. -> None.

    Claude Code lists a teammate among a lead's background tasks until it is
    shut down, idle or not, so a lead whose turn ended keeps publishing
    working for as long as the team exists. A teammate still working or
    waiting on you is the lead's work, and the lead stays. So does one not
    carded under it: a pane whose transcript cannot be read stays flat, and
    a teammate without a pane has no row, and neither says what it is
    doing. Only as many teammates as the lead counts, every one of them
    seen at rest, put the lead to rest. The lead's turn clock goes with the
    claim; its rest clock is the hook's to stamp, which it does only when
    its own count lets the session come to rest.
    """
    held = []               # (lead, teammates it counts, teammates seen at rest)
    lead = None
    for row in rows:
        counted = row.pop("_held_by_teammates", 0)
        if not row.get("depth"):
            lead = [row, counted, 0] if counted else None
            if lead:
                held.append(lead)
        elif lead is not None:
            if row.get("state") in ("working", "blocked"):
                held.remove(lead)
                lead = None
            else:
                lead[2] += 1
    resting = [row for row, counted, seen in held if seen >= counted]
    for row in resting:
        row["state"] = "idle"
        row.pop("working_since", None)


#: States the hooks can actually establish. "unknown" and "exited" are
#: reader-derived, never emitted: "exited" is a claim whose writer has died,
#: "unknown" one nobody can vouch for either way.
STATES = ("working", "blocked", "idle", "unknown")

#: iTerm2 renders context usage into user.claudeStatus as "886k (88%)".
CONTEXT_PERCENT = re.compile(r"\((\d{1,3})%\)")


def parse_session(raw):
    """The claudeState user variable -> the session id the hook published, or None."""
    if not raw:
        return None
    try:
        session = json.loads(raw).get("session")
    except (ValueError, TypeError, AttributeError):
        return None
    return session if isinstance(session, str) and session else None


def parse_state(raw, command_running=False, remote=False):
    """The claudeState user variable -> one of STATES, or None if unset.

    Verifies the writer is still alive. SetUserVar is last-writer-wins with no
    concept of death, so a session killed mid-turn leaves "working" sitting in
    the variable indefinitely. A claim whose writer is gone is "exited"; one
    that cannot be checked, or has gone quiet, is "unknown".

    `command_running` says a command is running in the writer's own process
    tree. No hook fires inside a tool call, so that is what keeps a quiet
    working claim believable through a long one.

    `remote` says the state was published on another machine: its pid names
    a process this one cannot ask about, so its liveness is the caller's to
    judge, and it never reads "exited" here.
    """
    if not raw:
        return None
    try:
        payload = json.loads(raw)
        state = payload["state"]
        pid = int(payload["pid"])
    except (ValueError, TypeError, KeyError, OverflowError):
        return "unknown"

    if state not in STATES:
        return "unknown"
    # Guard before kill(): pid 0 addresses the whole process group and negative
    # pids address other groups, so neither is a liveness question at all.
    if pid <= 0:
        return "unknown"
    if not remote:
        try:
            os.kill(pid, 0)          # signal 0 tests existence, sends nothing
        except ProcessLookupError:
            return "exited"
        except (ValueError, OverflowError):
            return "unknown"
        except PermissionError:
            pass                     # alive, just not ours to signal

    if state == "working":
        # The hook's own count of tools started and not finished and of
        # background tasks the turn waits on: a Codex command runs under a
        # daemon, a teammate in its own pane, and neither shows under the pid.
        command_running = command_running or bool(payload.get("tools_running"))
        try:
            age = time.time() - float(payload.get("ts") or 0)
        except (TypeError, ValueError):
            return "unknown"
        if age > WORKING_GOES_STALE_AFTER and not command_running:
            # The writer is alive but has gone quiet. Liveness answers whether
            # it exists, not whether it is still doing what it claimed.
            return "unknown"
    return state


#: A conversation id as Claude Code and Codex write it. The id comes from a
#: user variable any process in the pane can set, and it is typed into a
#: shell, so nothing but this exact shape is ever let through.
CONVERSATION_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

def resume_command(path, provider, conversation):
    """What to type at a pane's prompt to reopen the conversation that died
    there, or None when there is no safe way to.

    A cs session goes back through cs, which resumes its own recorded
    conversation and keeps its memory and task list; bare claude would lose
    both. The click on Resume is the confirmation, so cs is told to resume
    without asking (CS_RESUME).
    """
    if not path or not isinstance(conversation, str) or not CONVERSATION_ID.fullmatch(conversation):
        return None
    if provider == "claude":
        return CS_RESUME if past.cs_session(path) else f"claude --resume {conversation}"
    if provider == "openai":
        return f"codex resume {conversation}"
    return None


def context_target(rows, session_id):
    """-> (directory, conversation id) to read the session's /context from.

    From the last rebuild's rows, never the page's copy. Raises
    context_usage.Refused when the session is not a Claude conversation the
    fork can resume: the id comes from a user variable any process in the pane
    can set, so only its exact shape reaches the argument list.
    """
    row = next((row for row in rows if row["session_id"] == session_id), None)
    if row is None:
        raise context_usage.Refused("no such session")
    if row.get("provider") != "claude":
        raise context_usage.Refused("only a Claude conversation has a /context")
    if row.get("host"):
        raise context_usage.Refused("a remote session has no /context here")
    conversation = row.get("conversation")
    if not isinstance(conversation, str) or not CONVERSATION_ID.fullmatch(conversation):
        raise context_usage.Refused("no conversation id for this session yet")
    if not row.get("path") or not os.path.isdir(row["path"]):
        raise context_usage.Refused("the session's directory is gone")
    return row["path"], conversation


#: Where Claude Code keeps a transcript per conversation, one folder per cwd.
CLAUDE_PROJECTS_DIR = Path.home() / ".claude" / "projects"


def conversation_saved(provider, conversation, transcript_path, projects=CLAUDE_PROJECTS_DIR):
    """Has the conversation written a transcript to resume from?

    An agent killed before its first turn is saved leaves an id that resumes
    to "No conversation found". Claude's hook names no transcript, so any
    project folder may hold it; Codex's names its rollout.
    """
    if not isinstance(conversation, str) or not CONVERSATION_ID.fullmatch(conversation):
        return False
    if provider == "openai":
        return bool(transcript_path) and os.path.isfile(transcript_path)
    return any(Path(projects).glob(f"*/{conversation}.jsonl"))


def transcript_saved(provider, conversation):
    """Has the conversation a transcript to resume from? Codex's is found by its id, for a pane layout.json
    kept, which names no rollout."""
    rollout = codex.rollout_of(conversation) if provider == "openai" else None
    return conversation_saved(provider, conversation, rollout)


def directory_profile(path):
    """Open a login shell in `path` even if the default profile runs a command. The directory never crosses a shell."""
    import iterm2
    profile = iterm2.LocalWriteOnlyProfile()
    profile.set_use_custom_command("No")
    profile.set_initial_directory_mode(iterm2.profile.InitialWorkingDirectory.INITIAL_WORKING_DIRECTORY_CUSTOM)
    profile.set_custom_directory(path)
    return profile


#: Reads every display's frame through AppKit, in the points and from the origin iTerm2 gives a window's frame.
SCREENS_PROGRAM = """ObjC.import('AppKit');
JSON.stringify(ObjC.unwrap($.NSScreen.screens).map(s => [s.frame.origin.x, s.frame.origin.y, s.frame.size.width, s.frame.size.height]))"""
SCREENS_TIMEOUT = 5


def still_resuming(resuming, rows, now):
    """The resumes still under way: {session id: (when sent, job it was typed at)}.

    One ends when its agent reports, or its pane goes. Otherwise it holds for
    RESUME_HOLD, and past that for as long as something other than the shell
    it was typed at runs in the pane: what the resume started is still
    starting there, and a second resume would be typed into it.
    """
    exited = {row["session_id"]: row.get("job_name") for row in rows if row["agent_state"] == "exited"}
    return {sid: (sent, shell) for sid, (sent, shell) in resuming.items()
            if sid in exited and (now - sent < RESUME_HOLD or exited[sid] != shell)}


def resumable(row, rows, resuming):
    """Can this pane's exited agent be resumed where it died, right now?

    Only at a shell prompt, since anything else running there would get the
    keystrokes; only while its directory stands and its transcript exists
    (`row["saved"]`, read once the agent has exited); and never twice: not while
    the conversation is live in another pane, nor while a resume sent to this
    pane (its session id in `resuming`) is still starting.
    """
    if row["agent_state"] != "exited" or row["session_id"] in resuming:
        return False
    if (row.get("job_name") or "").lstrip("-") not in SHELLS:
        return False
    if not row.get("path") or not os.path.isdir(row["path"]):
        return False
    if resume_command(row["path"], row.get("provider"), row.get("conversation")) is None:
        return False
    if not row.get("saved"):
        return False
    return not any(other["session_id"] != row["session_id"]
                   and other.get("conversation") == row["conversation"]
                   and other["agent_state"] not in ("exited", None)
                   for other in rows)


#: claude-status writes "<glyph> <model>  <bar>  <tokens> (<pct>%)", with TWO
#: spaces between fields. The model itself may contain one -- it is either an
#: id like claude-opus-5 or a display name like "Fable 5.1", depending on which
#: branch of claude-status resolved it.
MODEL = re.compile(r"^\S+\s+(.+?)\s\s")


#: Claude Code sources this into every shell it opens. Matching on it rather
#: than on a shell's name survives a different $SHELL and ignores the user's
#: own subprocesses.
SHELL_MARKER = "/.claude/shell-snapshots/"


def shell_command(args):
    """A Claude Code shell's ps args -> the command it is running, or None.

    Claude Code wraps every command as `... && eval '<cmd>' < /dev/null &&
    pwd -P >| /tmp/claude-XXXX-cwd`, quoting an embedded ' as '"'"'. ps prints
    newlines as \\012; they become "; " so the command fits on one row.
    """
    start = args.find(" eval '")
    if start < 0:
        return None
    body = args[start + len(" eval '"):]
    end = body.rfind(" && pwd -P >| ")
    if end >= 0:
        body = body[:end].removesuffix(" < /dev/null")
    body = body.removesuffix("'")
    lines = body.replace("'\"'\"'", "'").split("\\012")
    return "; ".join(line.strip() for line in lines if line.strip()) or None


#: One piece of setup at the front of a command: `cd <dir>` ended by ; or &&,
#: or a `NAME=value` assignment ended by ; or && or the command it prefixes.
_SETUP = re.compile(
    r"""^(?:cd\s+(?:"[^"]*"|'[^']*'|[^\s;&]+)\s*(?:;|&&)
         |[A-Za-z_]\w*=(?:"[^"]*"|'[^']*'|[^\s;&]*)(?:\s*(?:;|&&))?
        )\s*""", re.VERBOSE)


#: What a secret looks like inside a command: a bearer token, a value handed
#: to a name that ends in key, token, secret or password (GITHUB_TOKEN=,
#: Authorization:, --with-token), curl's user:password, or the password in
#: a URL. The name stays and the value goes, so the row still says what the
#: command was for. The name must end in the word: AUTHOR= and --author=
#: are not secrets.
SECRET = re.compile(
    r"(?i)(\bbearer\s+)[^\s\"']+"
    r"|(\b[a-z0-9_.-]*(?:api[_-]?key|token|secret|password|passwd|pwd|auth|authorization)\s*[=:]\s*)"
    r"(?!bearer\b)[^\s\"']+"
    r"|(--(?:with-)?(?:token|password|passwd|secret|api-key|key)\s+)[^\s\"']+"
    r"|((?:^|\s)(?:-u|--user)\s+[^\s:]+:)[^\s\"']+"
    r"|(://[^\s/:@]+:)[^\s@/]+(?=@)")


def masked(text):
    """A command with every secret value it carries replaced by ***."""
    hidden = SECRET.sub(lambda m: next(g for g in m.groups() if g is not None) + "***", text)
    # A value at the cut can swallow the hook's mark that more of the command follows.
    return hidden + "…" if text.endswith("…") and not hidden.endswith("…") else hidden


def shell_label(command):
    """A shell's command -> what its row shows: the command past its setup.

    Claude Code usually opens with a `cd` or a few variables, which read the
    same on every row and push the part that differs off the edge.
    """
    rest = command
    while (match := _SETUP.match(rest)) and match.end() < len(rest):
        rest = rest[match.end():]
    return rest


#: How ps prints `lstart`, a process's start as a calendar stamp in local
#: time, under the C locale the listing is run in.
PROCESS_START_FORMAT = "%a %b %d %H:%M:%S %Y"


def process_start(lstart):
    """ps `lstart` -> POSIX seconds, or None.

    The moment a process began rather than how long ago: an elapsed time
    grows on every rebuild, and a snapshot that differs each time is pushed
    and redrawn each time for nothing.
    """
    if not lstart or not lstart.strip():
        return None
    try:
        return int(time.mktime(time.strptime(lstart.strip(), PROCESS_START_FORMAT)))
    except (ValueError, OverflowError):
        return None


#: Claude Code passes a teammate its badge colour and its lead's session id
#: on the command line, and records neither anywhere else the sidebar can read.
_AGENT_COLOUR = re.compile(r"\s--agent-color[ =]([a-z]+)\b")
_AGENT_PARENT = re.compile(r"\s--parent-session-id[ =]([0-9a-fA-F-]+)\b")


#: The panel's own task report, run by the model at the prompt hook's word.
#: Counting it would make every report grow and shrink the card it describes.
OWN_REPORT = "/agents-sidebar/hooks-handlers/task.py"


def parse_processes(raw, home=None):
    """One process listing -> (shell commands by parent pid, start time by pid,
    teammate colour by pid, lead session id by teammate pid).

    All four come off the same ps: running it once per fact per rebuild would
    be silly. A home directory in a label reads as ~, so the part that
    differs is not pushed off the row by the part that never does.
    """
    home = os.path.expanduser("~") if home is None else home
    shells, started, colours, parents = {}, {}, {}, {}
    for line in (raw or "").splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS:
            continue
        pid, parent, args = parts[0], parts[1], parts[PROCESS_FIELDS]
        try:
            pid, parent = int(pid), int(parent)
        except ValueError:
            continue
        began = process_start(" ".join(parts[LSTART]))
        if began is not None:
            started[pid] = began
        if SHELL_MARKER in args and OWN_REPORT not in args:
            command = shell_command(args) or UNKNOWN
            shells.setdefault(parent, []).append(
                {"label": shell_label(command).replace(home + "/", "~/"), "command": command})
        colour = _AGENT_COLOUR.search(args)
        if colour:
            colours[pid] = colour.group(1)
        parent_session = _AGENT_PARENT.search(args)
        if parent_session:
            parents[pid] = parent_session.group(1)
    return shells, started, colours, parents


#: The one process listing a rebuild takes, and the fields before args. Every
#: fact read off the process table -- shells, start times, teammates,
#: foreground jobs -- parses this shape, so it is run once: an exec costs tens
#: of milliseconds on the event loop, and the endpoint agents inspect each
#: one. -ww: the command sits at the end of a long line, past any width cap.
#: lstart is five words, so %cpu and rss are the eleventh and twelfth fields
#: and args the thirteenth.
PROCESS_LISTING = ["/bin/ps", "-ww", "-eo", "pid=,ppid=,pgid=,tpgid=,tty=,lstart=,%cpu=,rss=,args="]
PROCESS_FIELDS = 12
LSTART = slice(5, 10)


def parse_resources(raw):
    """The process listing -> {pid: (parent pid, %cpu, resident KB, tty or None)}."""
    table = {}
    for line in (raw or "").splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS:
            continue
        try:
            table[int(parts[0])] = (int(parts[1]), float(parts[10]), int(parts[11]),
                                    None if parts[4] in ("??", "-") else parts[4])
        except ValueError:
            continue
    return table


def parse_commands(raw):
    """The process listing -> {pid: the program it runs, without its path}.

    None for a process whose first argument is a flag: its args name no
    program. jdtls, for one, execs java with its JVM flags and no argv[0];
    a login shell's is `-zsh`. tree_hogs asks the kernel for the few it shows.
    """
    names = {}
    for line in (raw or "").splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS:
            continue
        try:
            first = parts[PROCESS_FIELDS].split()[0]
            names[int(parts[0])] = None if first.startswith("-") else os.path.basename(first)
        except ValueError:
            continue
    return names


def parse_args(raw):
    """The process listing -> {pid: its whole command line}."""
    table = {}
    for line in (raw or "").splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS:
            continue
        try:
            table[int(parts[0])] = parts[PROCESS_FIELDS]
        except ValueError:
            continue
    return table


#: How far up from a command to look for the Codex that ran it: the daemon's
#: shell is its child, and a wrapper or two may sit between.
CODEX_ANCESTRY = 6


def approved_codex_command(question, since, args, started, resources, commands):
    """Whether the command a Codex prompt asked to run is already running.

    No hook fires when a Codex prompt is answered: the next one is Codex's
    next PreToolUse, and the approved command runs before it, for minutes if
    it is a test run. So an open gate over a running command is read off the
    process table: a process under a Codex, started since the prompt, running
    the command the prompt named (its first line, as the hook clipped it).
    """
    summary = (question or {}).get("summary") or ""
    wanted = summary.removesuffix("\u2026").strip()
    if not wanted or since is None:
        return False
    for pid, line in args.items():
        # lstart has whole seconds; the prompt's clock has fractions.
        if wanted not in line or (started.get(pid) or 0) < since - 1:
            continue
        parent = (resources.get(pid) or (None,))[0]
        for _ in range(CODEX_ANCESTRY):
            if parent is None or parent <= 1:
                break
            if commands.get(parent) == "codex":
                return True
            parent = (resources.get(parent) or (None,))[0]
    return False


def read_program_names(pids):
    """-> {pid: its executable's name} from the kernel, for processes whose
    args name no program. Missing for a process already gone.

    A separate ps, since ucomm can hold spaces and only the last column may.
    """
    if not pids:
        return {}
    try:
        out = subprocess.run(["/bin/ps", "-o", "pid=,ucomm=", "-p", ",".join(map(str, pids))],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    names = {}
    for line in out.splitlines():
        pid, _, name = line.strip().partition(" ")
        if pid.isdigit():
            names[int(pid)] = name.strip()
    return names


def heavy_on(cpu, rss_kb, settings):
    """-> which of "cpu" and "memory" are at or over their thresholds.

    Only the verdict goes to the page: the figures move on every reading, and
    a snapshot that changes every rebuild is pushed every rebuild.
    """
    heavy = []
    if cpu >= settings["cpu_threshold"]:
        heavy.append("cpu")
    if rss_kb >= settings["memory_threshold"] * 1024 * 1024:
        heavy.append("memory")
    return heavy


def usage_shown(heavy, cpu, rss_kb, hogs):
    """-> the figure and the hungriest program for each kind in `heavy`.

    Rounded to ten percent and a tenth of a gigabyte, and only for a kind that
    reads heavy, so a light session's snapshot holds still between readings.
    """
    usage = {}
    if "cpu" in heavy:
        usage["cpu"] = {"percent": int(round(cpu, -1)), "top": hogs.get("cpu")}
    if "memory" in heavy:
        usage["memory"] = {"gb": round(rss_kb / 1024 / 1024, 1), "top": hogs.get("memory")}
    return usage


#: How long a chip stays after its last heavy reading.
HEAVY_HOLD_SECONDS = 15


def hold_heavy(seen, heavy, pid, now):
    """-> the kinds `pid` has read heavy within the hold, in heavy_on's order.

    Under load a process pegging a core reads anywhere from a quarter to most
    of one from one listing to the next, so a session near a threshold would
    light and clear every refresh. `seen` maps (pid, kind) to its last heavy
    reading and is updated in place.
    """
    for kind in heavy:
        seen[(pid, kind)] = now
    return [kind for kind in ("cpu", "memory")
            if now - seen.get((pid, kind), -HEAVY_HOLD_SECONDS) < HEAVY_HOLD_SECONDS]


def forget_heavy(seen, live):
    """Drop the holds of sessions whose process is no longer listed."""
    for key in [key for key in seen if key[0] not in live]:
        del seen[key]


def tree_usage(table, root, stop_at):
    """(%cpu, resident KB) summed over `root` and every process below it.

    A descendant in `stop_at` is another session's card and is left to it,
    so one busy teammate does not light its lead as well.
    """
    cpu, rss = 0.0, 0
    for pid in tree_pids(table, root, stop_at):
        cpu += table[pid][1]
        rss += table[pid][2]
    return cpu, rss


def tree_pids(table, root, stop_at):
    """`root` and every process below it, down to but not into `stop_at`."""
    children = {}
    for pid, (parent, *_) in table.items():
        children.setdefault(parent, []).append(pid)
    pids, pending = [], [root] if root in table else []
    while pending:
        pid = pending.pop()
        pids.append(pid)
        pending.extend(child for child in children.get(pid, []) if child not in stop_at)
    return pids


def tree_hogs(table, names, root, stop_at):
    """-> {"cpu": program, "memory": program}: what in `root`'s tree uses the
    most of each. Empty when the tree is gone.

    A hog whose args name no program is named by the kernel, which costs a
    ps; the rebuild asks only for a heavy tree's hogs, so that is rare.
    """
    pids = tree_pids(table, root, stop_at)
    if not pids:
        return {}
    hogs = {"cpu": max(pids, key=lambda pid: table[pid][1]),
            "memory": max(pids, key=lambda pid: table[pid][2])}
    unnamed = [pid for pid in set(hogs.values()) if names.get(pid) is None]
    found = read_program_names(unnamed)
    return {kind: names.get(pid) or found.get(pid) for kind, pid in hogs.items()}


def read_process_listing():
    """The process table as text, or "" when ps cannot be run."""
    try:
        # The C locale pins lstart's shape whatever iTerm2 was started under.
        return subprocess.run(PROCESS_LISTING, capture_output=True, text=True,
                              timeout=5, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_tty_listing(tty):
    """The processes on one terminal, in read_process_listing's shape, or "" when ps cannot be run."""
    try:
        return subprocess.run(["/bin/ps", "-ww", "-t", tty, "-o", PROCESS_LISTING[3]], capture_output=True, text=True,
                              timeout=5, env={**os.environ, "LC_ALL": "C"}).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def read_system():
    """Everything a rebuild learns from outside iTerm2, off one ps and one tmux."""
    listing = read_process_listing()
    return (parse_processes(listing), read_tmux_panes(listing), parse_resources(listing),
            parse_commands(listing), parse_args(listing), parse_process_groups(listing))


#: Programs that run a script: the script names what is running, not them.
#: In any case: the python.org build's binary is Python.
INTERPRETERS = re.compile(r"^(node|bun|deno|ruby|perl|php|python[0-9.]*)$", re.I)


def foreground_command(args):
    """A process's command line -> the short name of what it runs.

    `node .../bin/codex` is Codex, not node: an interpreter handed a script is
    named by the script. One given only flags (`python3 -m http.server`) keeps
    its own name.
    """
    words = args.split()
    if not words:
        return None
    name = os.path.basename(words[0])
    if INTERPRETERS.match(name) and len(words) > 1 and not words[1].startswith("-"):
        words, name = words[1:], os.path.basename(words[1])
    # A Codex subcommand is a job, not a person's session: `codex exec` and
    # `codex app-server` say so in the name, so only the bare TUI reads as
    # Codex itself.
    if name == "codex" and len(words) > 1 and not words[1].startswith("-"):
        return f"codex {words[1]}"
    return name


def parse_foreground(out):
    """The process listing -> {tty: what its foreground runs}.

    A terminal's foreground job is its foreground process group; the group's
    leader is the command that was typed. Its children (a vendored binary, a
    helper) and background groups (MCP servers, prompt daemons) are not.
    """
    running = {}
    for line in out.splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS or parts[4] in ("??", "-"):
            continue
        pid, _, pgid, tpgid, tty, args = *parts[:5], parts[PROCESS_FIELDS]
        if pid == pgid == tpgid:
            command = foreground_command(args)
            if command:
                running[tty] = command
    return running


def parse_process_groups(out):
    """The process listing -> {pid: (process group, its tty's foreground group, tty)}
    for every process on a terminal."""
    groups = {}
    for line in (out or "").splitlines():
        parts = line.split(None, PROCESS_FIELDS)
        if len(parts) <= PROCESS_FIELDS or parts[4] in ("??", "-"):
            continue
        try:
            groups[int(parts[0])] = (int(parts[2]), int(parts[3]), parts[4])
        except ValueError:
            continue
    return groups


def program_in_front(pid, tty, groups, args):
    """What a pane's foreground runs when it is not the agent `pid`, or None.

    Typed text reaches the tty's foreground process group, so the agent must
    be in that group. Being its leader is not asked: under a `cs` wrapper bash
    leads the group, and for Codex the node launcher does.
    """
    if pid not in groups:
        return None
    group, front, on = groups[pid]
    if on != tty or group == front:
        return None
    return group_name(front, args)


def group_name(group, args):
    """What a process group runs, by its leader's command line in `args`, as a refusal names it."""
    # A group outlives its leader (`cat log | less` once cat exits), and then
    # nothing listed names it. A login shell's args are `-zsh`.
    name = foreground_command(args.get(group, ""))
    return name.lstrip("-") if name else "another program"


def parse_tmux_panes(out):
    """`tmux list-panes -a -F '#{pane_id} #{pane_tty} #{pane_current_path}'`
    -> {pane number: {tty, path}}. The path is last so one with spaces survives.
    """
    panes = {}
    for line in out.splitlines():
        pane, _, rest = line.partition(" ")
        tty, _, path = rest.partition(" ")
        if pane.startswith("%") and pane[1:].isdigit() and tty.startswith("/dev/"):
            panes[int(pane[1:])] = {"tty": tty.removeprefix("/dev/"), "path": path.strip() or None}
    return panes


#: The longest a rebuild waits on a tmux server's answer; one on another machine can be slow or gone.
TMUX_TABLE_SECONDS = 1
#: How long a tmux server that did not answer is left alone before it is asked again.
TMUX_RETRY_SECONDS = 30
#: How long the answer at a tmux socket here, the pid of the server there or none, holds before it is asked again.
TMUX_SOCKET_SECONDS = 30
#: One line per pane of a tmux server, its host and its server's pid first: what a connection is asked for.
TMUX_TABLE_COMMAND = ("list-panes -a -F "
                      "'#{host_short} #{pid} #{socket_path} #{pane_id} #{pane_tty} #{pane_current_path}'")


def local_host():
    """This machine's name as hooks and tmux write it: up to the first dot."""
    return socket.gethostname().split(".")[0]


#: One line of `#{pid} #{socket_path} #{pane_id} #{pane_tty} #{pane_current_path}`: the socket and the folder may
#: hold spaces, and the pane id and its terminal between them have none.
SERVER_PANE_LINE = re.compile(r"(?P<pid>[0-9]+) (?P<socket>.*?) (?P<pane>%[0-9]+ /dev/\S+ .*)")
#: The most bytes a Unix socket's path holds on macOS (sockaddr_un.sun_path, its NUL included).
SOCKET_PATH_LIMIT = 103


def is_socket_path(value):
    """Whether `value` can name a tmux server's socket for `-S`: an absolute
    path short enough for a Unix socket's address, with no NUL."""
    return (isinstance(value, str) and value.startswith("/") and "\x00" not in value
            and len(value.encode()) <= SOCKET_PATH_LIMIT)


def parse_tmux_table(out):
    """A connection's answer to TMUX_TABLE_COMMAND -> {host, server, socket, panes}.
    The host, the server's pid and its socket are the first line's; every
    line of one server carries the same. A socket that could not be one here
    (none, from a tmux too old to expand it) is None."""
    host, server, socket_path, rest = None, None, None, []
    for line in out.splitlines():
        name, _, fields = line.partition(" ")
        found = SERVER_PANE_LINE.fullmatch(fields)
        if found:
            if host is None:
                host, server = plain(name, HOST_LIMIT), int(found["pid"])
                socket_path = found["socket"] if is_socket_path(found["socket"]) else None
            rest.append(found["pane"])
    return {"host": host, "server": server, "socket": socket_path, "panes": parse_tmux_panes("\n".join(rest))}


def tmux_pane(connection_id, tables, number, here, local_panes, servers_here):
    """What tmux knows of one session's pane, from the server its tab is on.

    Pane numbers start at zero on every server, so a number alone names a
    pane only of one server: the local pane, with its `server`, comes only
    from this machine's default server, matched by its pid. A second server
    on this machine, one of `servers_here` (its socket and pid), gives its
    own pane's terminal and folder. A pane of a server elsewhere, a machine
    that shares this one's name included, gives its folder and its host and
    is never paired with a local terminal; a connection that could not be
    read leaves the pane to iTerm2.
    """
    if number is None:
        return {}
    if connection_id is None:
        return local_panes.get(number) or {}
    table = tables.get(connection_id)
    if table is None:
        return {}
    if table["host"] == here and (table["socket"], table["server"]) in servers_here:
        local = local_panes.get(number)
        if local is not None and local["server"] == table["server"]:
            return local
        return dict(table["panes"].get(number) or {})
    return {"path": (table["panes"].get(number) or {}).get("path"), "host": table["host"]}


def local_tmux():
    """The tmux this machine runs, or None."""
    return next((path for path in TMUX_PATHS if os.path.exists(path)), None)


def tmux_socket_folder():
    """This user's own tmux folder, where tmux puts every socket it names
    with `-L`: ${TMUX_TMPDIR:-/tmp}/tmux-<uid>, its base resolved as tmux
    resolves it."""
    return os.path.join(os.path.realpath(os.environ.get("TMUX_TMPDIR") or "/tmp"), f"tmux-{os.getuid()}")


def own_tmux_socket(found, folder, uid):
    """Whether these lstat results are a socket of this user's in a folder
    of this user's that is closed to everyone else, as tmux keeps its own."""
    return (stat.S_ISSOCK(found.st_mode) and found.st_uid == uid
            and stat.S_ISDIR(folder.st_mode) and folder.st_uid == uid and stat.S_IMODE(folder.st_mode) == 0o700)


def tmux_server_pid(socket_path):
    """The pid of the tmux server that answers at `socket_path` on this
    machine, or None when none does within TMUX_TABLE_SECONDS.

    The socket comes from a tmux connection, which may be a machine elsewhere
    that shares this one's name and names any path: only a socket in this
    user's own tmux folder is asked, by a client that never starts a server
    (`-N`) and is handed none of the daemon's environment, so never
    iTerm2's cookie. It runs as a blocking call with a timeout, as a rebuild
    runs in a thread: a socket that accepts and says nothing is given up on
    at the limit, its client killed and reaped.
    """
    tmux, folder = local_tmux(), tmux_socket_folder()
    if tmux is None or not is_socket_path(socket_path) or os.path.dirname(socket_path) != folder:
        return None
    try:
        if not own_tmux_socket(os.lstat(socket_path), os.lstat(folder), os.getuid()):
            return None
        answer = subprocess.run([tmux, "-N", "-S", socket_path, "display-message", "-p", "#{pid}"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=TMUX_TABLE_SECONDS, env={"PATH": "/usr/bin:/bin"}).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return int(answer) if re.fullmatch(r"[0-9]+", answer) else None


#: Where tmux lives; the daemon starts from iTerm2 without a login shell's PATH.
TMUX_PATHS = ("/opt/homebrew/bin/tmux", "/usr/local/bin/tmux", "/opt/local/bin/tmux", "/usr/bin/tmux")


@dataclass(frozen=True)
class IntegrationPane:
    """A session that is pane %`pane` of iTerm2's tmux integration, on the connection `connection_id` (None when
    its tab names none): iTerm2 types into it with tmux's send-keys, which copies each key to every pane of its
    window while synchronize-panes is on."""
    connection_id: str | None
    pane: int


@dataclass(frozen=True)
class TmuxClient:
    """A session whose terminal `tty` (/dev/ttysNNN) has a tmux client in front: what is typed there goes to the
    pane that client shows, and from there to every pane of its window while synchronize-panes is on."""
    tty: str


class TmuxUnread(Exception):
    """synchronize-panes could not be read for a session known to be in tmux; the words say why."""


def tmux_seat(connection_id, number, job, tty):
    """Where tmux puts a key typed into a session: the pane `number` iTerm2's tmux integration names for it on the
    tab's connection, a TmuxClient when its foreground job `job` on terminal `tty` is tmux, or None outside tmux."""
    if number is not None:
        return IntegrationPane(connection_id, number)
    if job and os.path.basename(job) == "tmux" and tty:
        return TmuxClient(tty)
    return None


#: What tmux is asked of a pane: its id first, since a target it cannot find falls back to no pane, and that reads as
#: "0" (measured on tmux 3.8). A format, not show-options -w: that misses an option set on the pane itself, and tmux
#: copies keys by the pane's own value, inherited from its window when unset there.
SYNC_FORMAT = "#{pane_id} #{synchronize-panes}"


def parse_synchronized(answer, pane_id):
    """tmux's answer to SYNC_FORMAT -> whether synchronize-panes is on for `pane_id`; TmuxUnread when it names
    another pane or no value."""
    pane, _, value = answer.strip().partition(" ")
    if pane != pane_id or value not in ("0", "1"):
        # The answer can come from a server on another machine: printable and clipped, as its host is.
        raise TmuxUnread(f"tmux answered {plain(answer.strip(), HOST_LIMIT)!r} for {pane_id}")
    return value == "1"


def client_synchronized(tty):
    """Whether tmux copies what is typed at the client on `tty` to every pane of the window it shows; TmuxUnread
    when no tmux server of this user's lists that client.

    Each server with a socket in this user's own tmux folder is asked, the
    default one and every `-L` one, as tmux_server_pid asks one: a client
    that never starts a server, handed none of the daemon's environment, given
    up on at TMUX_TABLE_SECONDS. A server started with `-S` elsewhere is not
    found, and its client's keys are refused. Blocks: run it off the loop.
    """
    tmux, folder = local_tmux(), tmux_socket_folder()
    if tmux is None:
        raise TmuxUnread(f"no tmux at any of {', '.join(TMUX_PATHS)}")
    try:
        names, folder_found = sorted(os.listdir(folder)), os.lstat(folder)
    except OSError as error:
        raise TmuxUnread(f"no tmux server of yours lists a client on {tty}: {folder}: {error.strerror}") from error
    for name in names:
        socket_path = os.path.join(folder, name)
        try:
            if not (is_socket_path(socket_path)
                    and own_tmux_socket(os.lstat(socket_path), folder_found, os.getuid())):
                continue
            listed = subprocess.run(
                [tmux, "-N", "-S", socket_path, "list-clients", "-F", "#{client_tty} " + SYNC_FORMAT],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TMUX_TABLE_SECONDS,
                env={"PATH": "/usr/bin:/bin"}).stdout
        except (OSError, subprocess.SubprocessError):
            continue
        for line in listed.splitlines():
            client, _, rest = line.partition(" ")
            if client == tty:
                return parse_synchronized(rest, rest.partition(" ")[0])
    raise TmuxUnread(f"no tmux server of yours lists a client on {tty}")


def read_tmux_panes(listing):
    """{tmux pane number: {job, path, tty}}, or {} without tmux.

    iTerm2 cannot see inside a tmux pane: it reports no jobName, and a `path`
    that can belong to another pane of the same tmux window, which gave
    sessions each other's branches and nested teammates under the wrong
    agent. tmux knows the pane, and the process listing the rebuild already
    holds knows what runs on its tty. One tmux listing per rebuild, however
    many panes there are.
    """
    tmux = local_tmux()
    if tmux is None:
        return {}
    try:
        panes = subprocess.run([tmux, "list-panes", "-a", "-F",
                                "#{pid} #{socket_path} #{pane_id} #{pane_tty} #{pane_current_path}"],
                               capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    if not panes:
        return {}
    server, socket_path, lines = None, None, []
    for line in panes.splitlines():
        found = SERVER_PANE_LINE.fullmatch(line)
        if found:
            server = int(found["pid"])
            socket_path = found["socket"] if is_socket_path(found["socket"]) else None
            lines.append(found["pane"])
    running = parse_foreground(listing)
    return {number: {"job": running.get(pane["tty"]), "path": pane["path"], "tty": pane["tty"], "server": server,
                     "socket": socket_path}
            for number, pane in parse_tmux_panes("\n".join(lines)).items()}


def _reported_at(raw):
    try:
        ts = json.loads(raw)["ts"]
    except (ValueError, TypeError, KeyError):
        return None
    return ts if isinstance(ts, (int, float)) else None


def stale_state_entries(entries, now, live):
    """Names among (name, mtime) pairs that a session long gone left behind.

    A session's files share its id as their stem: the document, its lock, the
    filed detail, and a temp file a killed hook never renamed. They go
    together or not at all, and not while the session has a card or wrote
    anything lately: taking the lock never touches it, so a live session's
    lock is old, and one that sat idle overnight has an old document too.
    """
    stem = lambda name: name.split(".", 1)[0]
    fresh = {stem(name) for name, mtime in entries if now - mtime <= STATUS_SWEEP_AFTER}
    return [name for name, _ in entries if stem(name) not in fresh and stem(name) not in live]


def sweep_state_dir(now, live, directory):
    """Remove what dead sessions left in the hook's state directory.

    The directory is named by the caller: a test that sweeps with a time of
    its own must never be one forgotten patch away from the real one.
    """
    try:
        with os.scandir(directory) as it:
            found = [(e.name, e.stat().st_mtime) for e in it if e.is_file()]
    except OSError:
        return
    for name in stale_state_entries(found, now, live):
        try:
            os.remove(os.path.join(directory, name))
        except OSError:
            pass


#: Where the hook files a published state too large for the session variable.
HOOK_STATE_DIR = os.path.expanduser("~/.claude/agents-sidebar-subagents")
#: A session id as a file name: any program in a pane can set its variable,
#: so the id is checked before it names a path.
_SESSION_FILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


def filed_stamps(directory):
    """Each filed state's file name -> when it was last replaced, in nanoseconds."""
    stamps = {}
    try:
        with os.scandir(directory) as entries:
            for entry in entries:
                if entry.name.endswith(".published"):
                    try:
                        stamps[entry.name] = entry.stat().st_mtime_ns
                    except OSError:
                        pass             # swept between the listing and the stat
    except OSError:
        pass
    return stamps


def filed_codex_state(cwd, since, directory=None, jobs=frozenset()):
    """The state a Codex filed for a pane in `cwd` whose Codex started at
    `since`, as the JSON the variable would carry, or None. `jobs` are Codex
    sessions the codex plugin runs for a Claude session: they file states too,
    and never in a pane.

    Codex runs its hooks in an app-server daemon that outlives the Codex that
    started it and serves the next one, so those hooks can find no terminal to
    write to and file the state instead. Nothing Codex records ties a session
    to a terminal; the directory and the start time are what is left. Only a
    single filing newer than the pane's Codex counts: two would be a guess.

    The directory is the one the session started in, as its rollout says: a
    Codex sent into a worktree files that folder from then on, while its pane
    stays where Codex started. A rollout that cannot be read leaves the filed
    folder to speak.
    """
    if not cwd or since is None:
        return None
    found = []
    try:
        names = os.listdir(directory or HOOK_STATE_DIR)
    except OSError:
        return None
    for name in names:
        if not name.endswith(".published"):
            continue
        try:
            with open(os.path.join(directory or HOOK_STATE_DIR, name), encoding="utf-8") as fh:
                doc = json.load(fh)
        except (OSError, ValueError):
            continue
        if (isinstance(doc, dict) and "transcript_path" in doc
                and (codex.started_in(doc["transcript_path"]) or doc.get("cwd")) == cwd
                and isinstance(doc.get("ts"), (int, float)) and doc["ts"] >= since
                and doc.get("session") not in jobs):
            found.append(doc)
    return json.dumps(found[0]) if len(found) == 1 else None


def with_detail(raw, directory=None):
    """The session variable -> the whole published state, as JSON text.

    A variable that says `detail: true` left its subagents, its tasks, its
    scheduled prompts and its question in a file under the session id. A file
    as new as the variable is the whole state and replaces it. An older one
    lost a race with a later event: its subagents, tasks and scheduled prompts
    still stand, its question may have been answered since and is dropped. No
    readable file leaves the variable as it came.
    """
    try:
        envelope = json.loads(raw)
    except (ValueError, TypeError):
        return raw
    if not isinstance(envelope, dict) or envelope.get("detail") is not True:
        return raw
    session = envelope.get("session")
    if not isinstance(session, str) or not _SESSION_FILE.match(session):
        return raw
    try:
        with open(os.path.join(directory or HOOK_STATE_DIR, session + ".published"),
                  encoding="utf-8") as fh:
            whole = json.load(fh)
    except (OSError, ValueError):
        return raw
    if not isinstance(whole, dict):
        return raw
    stamp = lambda doc: doc.get("ts") if isinstance(doc.get("ts"), (int, float)) else 0
    if stamp(whole) >= stamp(envelope):
        return json.dumps(whole)
    merged = dict(envelope, subagents=whole.get("subagents"), tasks=whole.get("tasks"))
    if "tasks_done" in whole:
        merged["tasks_done"] = whole["tasks_done"]
    if "crons" in whole:
        merged["crons"] = whole["crons"]
    if "crons_at" in whole:
        merged["crons_at"] = whole["crons_at"]
    return json.dumps(merged)


#: The foreground job that names each provider's agent.
PROVIDER_JOBS = {"claude": "claude", "codex": "openai", "omp": "omp"}


def agent_variable(reports, job=None):
    """A pane's state variables, {provider: raw} -> (the one that speaks for it, provider).

    More than one is set when one agent left its variable behind and another
    started in the same pane (a Claude killed without SessionEnd, then Codex),
    or when a `codex exec` started detached under a Claude shares its terminal
    and its hooks write there. The pane's foreground `job` is the agent in
    front of a person, so a provider it names speaks when that provider
    reported. Otherwise the newest report is the one still running; one with
    no readable time loses to one with, and of equal times the later provider
    in `reports` wins. (None, None) when none reported.
    """
    named = PROVIDER_JOBS.get(job)
    if named and reports.get(named):
        return reports[named], named
    chosen = (None, None)
    for provider, raw in reports.items():
        if not raw:
            continue
        reported, best = _reported_at(raw), _reported_at(chosen[0]) if chosen[0] else None
        if chosen[0] is None or (reported is not None and (best is None or reported >= best)):
            chosen = (raw, provider)
    return chosen


def parse_codex(raw):
    """The codexState variable -> the model and rollout path the Codex hook published."""
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        payload = None
    if not isinstance(payload, dict):
        payload = {}
    def text(value):
        return value if isinstance(value, str) else None
    return {"model": text(payload.get("model")), "transcript_path": text(payload.get("transcript_path"))}


def job_pid(value):
    """iTerm2's jobPid for a pane -> the pid of its foreground job, or None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value > 0 else None


#: The programs a pane runs to reach another machine. While one is the pane's
#: foreground job, the pane's keys go to that machine.
TRANSPORTS = frozenset({"ssh", "et"})
HOST_LIMIT = 64
PATH_LIMIT = 512
#: The hook's own limits on a question's parts, and more options than any prompt offers.
QUESTION_LIMIT, HEADER_LIMIT, OPTION_LIMIT, SUMMARY_LIMIT, OPTIONS_MOST = 300, 40, 60, 200, 12


def _published(raw):
    try:
        value = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def plain(text, limit):
    """Another machine's text as this one will show and log it: printable characters only, clipped.
    None when it is not text or nothing is left. A newline kept would start a line of its own in the log."""
    if not isinstance(text, str):
        return None
    return "".join(ch for ch in text if ch.isprintable())[:limit] or None


def remote_host(raw, here):
    """The machine a state was published on when it is not this one, or None.
    Text from that machine: cleaned, shown as text, never part of a command."""
    host = plain(_published(raw).get("host"), HOST_LIMIT)
    return host if host and host != here else None


def parse_front(raw):
    """Whether the agent held its terminal at its last event: True, False, or None when not said."""
    front = _published(raw).get("front")
    return front if isinstance(front, bool) else None


def parse_cwd(raw):
    """The folder a state says its session works in, as text to show."""
    return plain(_published(raw).get("cwd"), PATH_LIMIT)


def remote_question(raw, question_raw):
    """The question a remote state names, from the variable of its own, or None.
    Shown only while the state is blocked and the question is the one raised with it."""
    state, asked = _published(raw), _published(question_raw)
    if state.get("state") != "blocked" or not asked or asked.get("since") != state.get("blocked_since"):
        return None
    return question_shape(asked)


def question_shape(asked, local=False):
    """A question from another machine -> the one shape a card and a notice read, or None.

    `local` reads this machine's own hook instead: its question is kept whole, with the fields only that hook
    sends (a gate's `reason`, a question's `multi`, `more` and `set`), once every field a reader takes is
    of the type it expects; one that is not makes it no question, as it does from another machine.

    Only what they read is kept, each part of the type they expect and no
    longer than the hook would have sent it. Anything else is no question:
    the page walks `options` as a list and a notice builds buttons from it,
    and neither may fail on another machine's word. `preview` is the hook's
    own verdict (side_by_side there), since only labels travel; it is kept
    only when true, as the hook sends it.
    """
    if local:
        return asked if _local_question_holds(asked) else None
    text = lambda key, limit: asked[key][:limit] if isinstance(asked.get(key), str) else None
    if "options" in asked:
        options, question = asked["options"], text("question", QUESTION_LIMIT)
        preview = asked.get("preview", False)
        if (question is None or not isinstance(options, list) or not 1 <= len(options) <= OPTIONS_MOST
                or not all(isinstance(option, str) for option in options) or not isinstance(preview, bool)
                or asked.get("multi") or asked.get("more") or "set" in asked):
            return None
        shaped = {"question": question, "options": [option[:OPTION_LIMIT] for option in options],
                  "multi": False, "more": 0, **({"preview": True} if preview else {})}
        if phone_push.valid_id(asked.get("id")):
            shaped["id"] = asked["id"]
        return dict({"header": text("header", HEADER_LIMIT) or ""}, **shaped) if "header" in asked else shaped
    tool, gate = text("tool", HEADER_LIMIT), text("id", HEADER_LIMIT)
    if tool and gate:
        summary = text("summary", SUMMARY_LIMIT) or ""
        if summary and len(asked["summary"]) > SUMMARY_LIMIT:
            summary = summary[:-1] + "…"
        return {"tool": tool, "summary": summary, "id": gate}
    return None


def parse_pid(raw):
    """The claudeState variable -> the claude pid, or None.

    The same pid the statusline bridge files are named after. Zero and
    negative values are not pids at all, whatever else they mean to kill().
    """
    if not raw:
        return None
    try:
        pid = int(json.loads(raw)["pid"])
    except (ValueError, TypeError, KeyError):
        return None
    return pid if pid > 0 else None


def parse_agents(raw):
    """The claudeState payload -> how many subagents are running under it.

    Zero for anything unreadable: an unknown count is not a count.
    """
    if not raw:
        return 0
    try:
        return max(0, int(json.loads(raw).get("agents") or 0))
    except (ValueError, TypeError, AttributeError):
        return 0


def _epoch(value):
    """A JSON number of seconds, or None. bool is an int to Python; not here."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
        return round(value)
    return None


def parse_subagents(raw):
    """The claudeState payload -> the subagents as a tree: [{type, since, depth, ...}].

    An entry that is not an object is dropped; a field that is not what it
    should be becomes None rather than taking the entry down with it.
    """
    try:
        listed = json.loads(raw).get("subagents")
    except (ValueError, TypeError, AttributeError):
        return []
    if not isinstance(listed, list):
        return []
    text = lambda value: value if isinstance(value, str) and value else None
    items = [item for item in listed if isinstance(item, dict)]
    return [{"type": text(item.get("type")), "since": _epoch(item.get("since")),
             "ended": _epoch(item.get("ended")),
             "name": text(item.get("name")), "model": short_model(item.get("model")),
             "depth": depth}
            for item, depth in _subagent_tree(items, text)]


def _subagent_tree(items, text):
    """Flat subagents, oldest first -> [(item, depth)] with each one's own
    subagents directly below it.

    A parent that is not in the list makes its child a top-level entry, and
    entries caught in a parent loop are kept at the top after the rest.
    """
    ids = {text(item.get("id")) for item in items} - {None}
    children = {}
    for item in items:
        parent = text(item.get("parent"))
        children.setdefault(parent if parent in ids else None, []).append(item)
    ordered, placed = [], set()

    def place(item, depth):
        placed.add(id(item))
        ordered.append((item, depth))
        own_id = text(item.get("id"))
        for child in children.get(own_id, []) if own_id else []:
            if id(child) not in placed:
                place(child, depth + 1)

    for item in children.get(None, []):
        place(item, 0)
    ordered += [(item, 0) for item in items if id(item) not in placed]
    return ordered


def short_model(model_id):
    """A model id -> the name the statusline shows: claude-fable-5-1 -> Fable 5.1.

    Drops the "claude-" prefix, a trailing release date and a context-size
    suffix such as [1m]. A bare word is the alias an Agent call asks for,
    which names only the family: fable -> Fable. Any other id that is not a
    Claude model is None, not a guess.
    """
    if not isinstance(model_id, str):
        return None
    if re.fullmatch(r"[a-z]+", model_id):
        return model_id.capitalize()
    found = re.fullmatch(r"claude-([a-z]+)((?:-\d{1,2})+)(?:-\d{8})?(?:\[\w+\])?", model_id)
    if not found:
        return None
    return found.group(1).capitalize() + " " + ".".join(found.group(2).strip("-").split("-"))


def parse_blocked_since(raw):
    """The claudeState payload -> when its oldest permission gate opened, or None."""
    try:
        return _epoch(json.loads(raw).get("blocked_since"))
    except (ValueError, TypeError, AttributeError):
        return None


def parse_question(raw):
    """The claudeState payload -> what its open gate is asking, or None."""
    try:
        asked = json.loads(raw).get("question")
    except (ValueError, TypeError, AttributeError):
        return None
    return question_shape(asked, local=True) if isinstance(asked, dict) else None


def _local_question_holds(asked, in_set=False):
    """Whether every field of a local question that a reader takes has the type it expects."""
    texts = lambda *keys: all(isinstance(asked.get(key, ""), str) for key in keys)
    if "options" not in asked:
        return isinstance(asked.get("tool"), str) and texts("summary", "id", "reason")
    options = asked["options"]
    more, steps = asked.get("more", 0), asked.get("set")
    # A question Claude Code asks with no options arrives with an empty list, and its text still stands.
    return (texts("header", "question", "id") and isinstance(options, list)
            and all(isinstance(option, str) for option in options)
            and isinstance(asked.get("multi", False), bool) and isinstance(asked.get("preview", False), bool)
            and isinstance(more, int) and not isinstance(more, bool) and more >= 0
            and (steps is None or (not in_set and isinstance(steps, list)
                                   and all(isinstance(step, dict) and _local_question_holds(step, True)
                                           for step in steps))))


def parse_tasks(raw):
    """The claudeState payload -> its open tasks: [{id, status, subject, doing}]."""
    try:
        listed = json.loads(raw).get("tasks")
    except (ValueError, TypeError, AttributeError):
        return []
    return listed if isinstance(listed, list) else []


def parse_stop_error(raw):
    """The claudeState payload -> the error its last turn failed on, or None."""
    try:
        error = json.loads(raw).get("stop_error")
    except (ValueError, TypeError, AttributeError):
        return None
    return error if isinstance(error, str) and error else None


def parse_tasks_done(raw):
    """The claudeState payload -> its completed-task count, or None."""
    try:
        done = json.loads(raw).get("tasks_done")
    except (ValueError, TypeError, AttributeError):
        return None
    return done if type(done) is int and done >= 0 else None


#: Each field of a scheduled prompt the hook publishes, and the type it has.
CRON_FIELDS = {"id": str, "schedule": str, "recurring": bool, "prompt": str}


def parse_crons(raw):
    """The claudeState payload -> the prompts scheduled to wake the session.

    [{id, schedule, recurring, prompt}] as the hook listed them, [] when it
    listed none, and None when no list was published or one entry is not
    as the hook writes it.
    """
    try:
        listed = json.loads(raw).get("crons")
    except (ValueError, TypeError, AttributeError):
        return None
    as_written = isinstance(listed, list) and all(
        isinstance(entry, dict) and entry.keys() == CRON_FIELDS.keys()
        and all(type(entry[field]) is kind for field, kind in CRON_FIELDS.items())
        for entry in listed)
    return listed if as_written else None


def parse_crons_at(raw):
    """The claudeState payload -> when the Stop that listed the scheduled
    prompts ran (epoch s), or None. Left unrounded: a Stop in the last half
    second before a run, rounded up to it, would count that run as past."""
    try:
        listed_at = json.loads(raw).get("crons_at")
    except (ValueError, TypeError, AttributeError):
        return None
    if type(listed_at) in (int, float) and math.isfinite(listed_at) and listed_at > 0:
        return listed_at
    return None


def scheduled(crons, listed_at, now):
    """A session's scheduled prompts -> as its card shows them, at `now`.

    Each gains `next`, its next run (epoch s; None when its expression cannot
    be read or never matches), `when`, that run in words, and `due` once a
    one-shot's run has passed; its prompt is masked as a command is. A
    recurring prompt runs next at the first match after now. A one-shot runs
    at the first match after `listed_at`, when the Stop that listed it ran:
    that stands through the turn the run starts, where the state's own stamp
    has already moved past the run. A list published without that moment
    times its one-shots from now.
    """
    published = []
    for cron in crons:
        after = now if cron["recurring"] or listed_at is None else listed_at
        entry = dict(cron, prompt=masked(cron["prompt"]), next=schedules.next_run(cron["schedule"], after))
        if not cron["recurring"] and entry["next"] is not None and entry["next"] < now:
            entry["due"] = True
        entry["when"] = schedules.said(entry, now)
        published.append(entry)
    return published


def parse_tools_running(raw):
    """The claudeState payload -> how many tasks the session waits on, or None."""
    try:
        waited_on = json.loads(raw).get("tools_running")
    except (ValueError, TypeError, AttributeError):
        return None
    return waited_on if type(waited_on) is int and waited_on > 0 else None


def parse_teammates(raw):
    """The claudeState payload -> how many of those tasks are teammates, or None."""
    try:
        teammates = json.loads(raw).get("teammates")
    except (ValueError, TypeError, AttributeError):
        return None
    return teammates if type(teammates) is int and teammates > 0 else None


def parse_idle_since(raw):
    """The claudeState payload -> when the session last came to rest, or None."""
    try:
        return _epoch(json.loads(raw).get("idle_since"))
    except (ValueError, TypeError, AttributeError):
        return None


def parse_working_since(raw):
    """The claudeState payload -> when the turn under way began, or None."""
    try:
        return _epoch(json.loads(raw).get("working_since"))
    except (ValueError, TypeError, AttributeError):
        return None


#: Where the codex plugin keeps its jobs: one directory per workspace, each
#: with a state.json listing that workspace's last fifty jobs.
CODEX_JOBS_DIR = os.path.expanduser("~/.claude/plugins/data/codex-openai-codex/state")


def _iso_epoch(value):
    """An ISO 8601 time such as 2026-09-17T15:00:01.000Z -> epoch s, or None.

    Python 3.10, which iTerm2 runs this under, does not read a trailing Z."""
    if not isinstance(value, str):
        return None
    try:
        return round(datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


def parse_codex_state(raw):
    """A codex plugin state.json -> its jobs: [{id, session, kind, status,
    phase, pid, since, ended, thread}]. `session` is the Claude session that
    started the job, `thread` the Codex session the job runs in.

    Prompts, results and rendered reviews stay behind: they are the bulk of
    the file and nothing on a card needs them. A file of another version is
    skipped rather than guessed at.
    """
    try:
        doc = json.loads(raw)
    except (ValueError, TypeError):
        return []
    if not isinstance(doc, dict) or doc.get("version") != 1 or not isinstance(doc.get("jobs"), list):
        return []
    text = lambda value: value if isinstance(value, str) and value else None
    jobs = []
    for item in doc["jobs"]:
        if not isinstance(item, dict) or not (text(item.get("id")) and text(item.get("sessionId"))
                                              and text(item.get("status"))):
            continue
        pid = item.get("pid")
        jobs.append({"id": item["id"], "session": item["sessionId"], "kind": text(item.get("kindLabel")),
                     "status": item["status"], "phase": text(item.get("phase")),
                     "pid": pid if isinstance(pid, int) and not isinstance(pid, bool) else None,
                     "since": _iso_epoch(item.get("startedAt")) or _iso_epoch(item.get("createdAt")),
                     "ended": _iso_epoch(item.get("completedAt")),
                     "thread": text(item.get("threadId"))})
    return jobs


def codex_job_rows(jobs, session, turn_started, live_pids):
    """The session's Codex jobs as subagent entries, oldest first.

    A job is running while its status says so and its process, when it has
    one yet, is alive: a companion that died mid-job never writes its end.
    A job that ended is kept only when it ended after the latest prompt, as
    a finished subagent is.
    """
    listed = []
    for job in jobs:
        if job["session"] != session:
            continue
        active = job["status"] in ("queued", "running")
        running = active and (job["pid"] is None or job["pid"] in live_pids)
        ended_this_turn = (not active and turn_started is not None
                           and job["ended"] is not None and job["ended"] >= turn_started)
        if not (running or ended_this_turn):
            continue
        listed.append({"id": job["id"], "parent": None, "type": job["kind"], "since": job["since"],
                       "ended": None if running else job["ended"], "name": None, "model": None,
                       "provider": "codex", "phase": job["phase"]})
    return sorted(listed, key=lambda row: row["since"] or 0)


def merge_codex_rows(subagents, codex_rows):
    """Subagents as a tree plus the Codex rows, each placed at the top level
    before the first top-level subagent that started after it."""
    merged = list(subagents)
    for row in codex_rows:
        at = next((i for i, sub in enumerate(merged)
                   if sub["depth"] == 0 and (sub["since"] or 0) > (row["since"] or 0)), len(merged))
        merged.insert(at, {**row, "depth": 0})
    return merged


def parse_turn_started(raw):
    """The claudeState payload -> when its latest prompt arrived, or None."""
    try:
        return _epoch(json.loads(raw).get("turn_started"))
    except (ValueError, TypeError, AttributeError):
        return None


def read_codex_jobs():
    """Every job in every workspace the codex plugin has kept. [] without it."""
    try:
        with os.scandir(CODEX_JOBS_DIR) as it:
            stores = [os.path.join(e.path, "state.json") for e in it if e.is_dir()]
    except OSError:
        return []
    jobs = []
    for path in stores:
        try:
            with open(path, encoding="utf-8") as fh:
                jobs += parse_codex_state(fh.read())
        except OSError:
            continue
    return jobs


def parse_model(status):
    """user.claudeStatus -> a short model name, or None.

    Drops the "claude-" prefix, which is on every model and so carries no
    information in a 250px row. A session that has not resolved one reports
    the literal "unknown", which is worse than printing nothing.
    """
    if not status:
        return None
    found = MODEL.match(status.strip())
    if not found:
        return None
    name = found.group(1)
    if name == "unknown":
        return None
    return name[len("claude-"):] if name.startswith("claude-") else name


#: Where the statusline bridge drops each session's payload, one file per
#: claude pid. The bridge learns that pid for free: it is the $PPID of the
#: statusline process itself.
STATUS_DIR = os.path.expanduser("~/.claude/agents-sidebar-status")
#: In the status directory, what the activity report read of each log, so the
#: first read after a restart reads only the logs written since.
ACTIVITY_FILE = "activity.json"
#: Claude Code's user settings, whose statusLine.command must be the bridge
#: for any of the payload above to reach the panel.
CLAUDE_SETTINGS = os.path.expanduser("~/.claude/settings.json")
#: The bridge in this checkout, which is what install.sh points settings at.
BRIDGE = str(Path(__file__).resolve().parent / "plugin" / "statusline-bridge.sh")
#: Where task.py keeps each session's own note about its work, by session id.
TASKS_DIR = os.path.expanduser("~/.claude/agents-sidebar-tasks")


def read_task(session_id):
    """What the session last said it was doing, and when, or None.

    The note is the session's own claim, stamped by the reporting script;
    the page works the report's age out from the stamp on its own clock, so
    it can grey one nobody refreshed without the snapshot changing every
    tick to say so.
    """
    if not isinstance(session_id, str) or not _SESSION_FILE.match(session_id):
        return None
    try:
        with open(os.path.join(TASKS_DIR, f"{session_id}.json"), encoding="utf-8") as fh:
            note = json.load(fh)
    except (OSError, ValueError):
        return None
    if not isinstance(note, dict) or "task" not in note:
        return None
    ts, percent = note.get("ts"), note.get("percent")
    text = lambda key: note.get(key) if isinstance(note.get(key), str) else None
    # A JSON true is an int to Python and no number to a reader.
    return {"title": text("title"), "activity": text("activity"),
            "percent": percent if isinstance(percent, int) and not isinstance(percent, bool) else None,
            "done": bool(note.get("done")),
            "reported_at": ts if isinstance(ts, (int, float)) and not isinstance(ts, bool) else None}




#: How much of a transcript's end to read. These files reach megabytes and
#: this runs per session on every rebuild, so the answer is taken from the end,
#: where it is also the most current.
TRANSCRIPT_TAIL_BYTES = 64 * 1024


def transcript_marks(path):
    """An agent's transcript -> what it is called and whose team it is on.

    Two facts a terminal cannot supply, both stamped on every user, assistant
    and attachment record:

    `agentName` is the name the agent was spawned with -- "ctx-fix" -- where
    the pane title carries only its type, "general-purpose". A type names a
    kind, so two general-purpose agents are indistinguishable by it.

    `teamName` is the one honest sign that a pane is somebody's teammate and
    not a session in its own right. Measured across every live transcript on
    2026-09-08: both teammates carried a team, and all seven ordinary cs
    sessions carried none. `isSidechain` does not separate them -- it reads
    False on both -- so this had to be measured rather than assumed.

    Reads the tail only, and yields nothing for anything it cannot parse: a
    rotated or half-written transcript should cost one row its name, not the
    snapshot.
    """
    blank = {"agent": None, "team": None}
    if not path:
        return blank
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            start = max(0, size - TRANSCRIPT_TAIL_BYTES)
            fh.seek(start)
            chunk = fh.read()
    except OSError:
        return blank
    lines = chunk.split(b"\n")
    # A seek lands mid-line, so the first is a fragment -- but only when the
    # file was actually longer than the window.
    if start:
        lines = lines[1:]
    found = dict(blank)
    for line in reversed(lines):
        if b'"agentName"' not in line and b'"teamName"' not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue                    # the last line is written as we read
        for key, field in (("agent", "agentName"), ("team", "teamName")):
            value = record.get(field)
            if found[key] is None and isinstance(value, str) and value.strip():
                found[key] = value.strip()
        if all(found.values()):
            break
    return found


def parse_status(raw):
    """Claude Code's statusline payload -> the row's figures, identity and local folders.

    This payload is the only place Claude Code publishes the size of the
    context window. The model id loses its "[1m]" suffix before the request
    goes out, so a percentage cannot be computed from the transcript however
    carefully you read it -- 143k tokens is 14% of one window and 71% of
    another, and nothing on disk says which.

    A missing or unreadable payload leaves the row without figures. Only
    sessions reporting a scratchpad supply a scratchpad_dir.
    """
    blank = {"context": None, "model": None, "effort": None, "details": {},
             "transcript": None, "session": None, "directory": None, "vim": None}
    if not raw:
        return blank
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return blank
    if not isinstance(payload, dict):
        return blank

    def field(section, key):
        holder = payload.get(section)
        return holder.get(key) if isinstance(holder, dict) else None

    used = field("context_window", "used_percentage")
    name = field("model", "display_name")
    # A row carries its model only as text: the phone refuses a row whose
    # model is anything else, and model_use reads its family with str methods.
    # "Opus 5 (1M context)" -> "Opus 5". The window size is what the
    # percentage beside it is measured against, so printing both spends a
    # quarter of the row saying the same thing twice.
    if isinstance(name, str):
        name = name.split(" (", 1)[0].strip() or None
    else:
        name = None
    transcript = payload.get("transcript_path")
    session = payload.get("session_id")
    # Where the session was started, which a Bash tool's cd never moves.
    directory = field("workspace", "project_dir")
    vim = field("vim", "mode")
    scratch = payload.get("scratchpad_dir")
    return {**({"scratchpad_dir": scratch} if isinstance(scratch, str) and scratch else {}),
            "context": int(used) if isinstance(used, (int, float)) else None,
            "model": name,
            "effort": field("effort", "level"),
            "details": details(payload, field),
            "transcript": transcript if isinstance(transcript, str) else None,
            "session": session if isinstance(session, str) else None,
            "directory": directory if isinstance(directory, str) and directory else None,
            # Present only while vim mode is on: "INSERT", "NORMAL", and whatever other mode it names.
            "vim": vim if isinstance(vim, str) and vim else None}


def details(payload, field):
    """Everything the payload knows that a 250px row cannot hold.

    Absent fields stay absent rather than becoming zero: a session that has
    published nothing should show no panel, not a panel full of nulls.
    """
    def limit(section, key):
        holder = payload.get("rate_limits")
        holder = holder.get(section) if isinstance(holder, dict) else None
        value = holder.get(key) if isinstance(holder, dict) else None
        return value if isinstance(value, (int, float)) else None

    def percent(section):
        value = limit(section, "used_percentage")
        return round(value) if value is not None else None

    cache = payload.get("prompt_cache")
    cache = cache if isinstance(cache, dict) else {}
    ratio = cache.get("hit_ratio")

    money = field("cost", "total_cost_usd")
    found = {
        "model": field("model", "display_name"),
        "model_id": field("model", "id"),
        "effort": field("effort", "level"),
        "thinking": field("thinking", "enabled"),
        "output_style": field("output_style", "name"),
        "fast_mode": payload.get("fast_mode"),
        "beyond_200k": payload.get("exceeds_200k_tokens"),
        "version": payload.get("version"),
        "session_name": payload.get("session_name"),
        "five_hour": percent("five_hour"),
        "seven_day": percent("seven_day"),
        "cost": round(money, 2) if isinstance(money, (int, float)) else None,
        "lines_added": field("cost", "total_lines_added"),
        "lines_removed": field("cost", "total_lines_removed"),
        # When each window frees up. A percentage on its own says how much is
        # gone; with a reset it says whether to wait or move on.
        "five_hour_at": limit("five_hour", "resets_at"),
        "seven_day_at": limit("seven_day", "resets_at"),
        # What a cold cache would cost on the next turn. The strongest
        # act-now number the payload carries.
        "cache_hit": round(ratio * 100) if isinstance(ratio, (int, float)) else None,
        "cache_cold_at": cache.get("expires_at"),
        "recache": cache.get("recache_tokens_if_cold"),
    }
    return {k: v for k, v in found.items() if v is not None}


#: A status file this old was left by a session that has exited; a live one
#: is rewritten every few seconds.
STATUS_SWEEP_AFTER = 86400
#: Every file the bridge has ever written beside a session's payload: the
#: payload, the rendered line, the render lock, and the temp files of this
#: and earlier designs. `original-statusline` is the user's own and never
#: matches.
_STATUS_ENTRY = re.compile(r"^\d+\.(json|line|rendering)(\.(\d+|tmp))?$")


def stale_status_entries(entries, now):
    """Names among (name, mtime) pairs that belong to sessions long gone."""
    return [name for name, mtime in entries
            if _STATUS_ENTRY.match(name) and now - mtime > STATUS_SWEEP_AFTER]


def sweep_status_dir(now):
    """Remove what dead sessions left in the status directory.

    Nothing reads the directory as a whole, so the leftovers cost nothing
    but clutter; still, 470 of them for nine live sessions is a mess.
    """
    try:
        with os.scandir(STATUS_DIR) as it:
            found = [(e.name, e.stat().st_mtime, e.is_dir()) for e in it]
    except OSError:
        found = []
    stale = set(stale_status_entries([(n, m) for n, m, _ in found], now))
    for name, _, is_dir in found:
        if name not in stale:
            continue
        try:
            (os.rmdir if is_dir else os.remove)(os.path.join(STATUS_DIR, name))
        except OSError:
            pass
    # A task note outlives its session the same way; a day-old one is nobody's.
    # Its lock goes with it, but only once no fresh note stands beside it:
    # taking a lock never touches the file, so a live session's lock is old.
    try:
        with os.scandir(TASKS_DIR) as it:
            found = [(e.name, e.stat().st_mtime) for e in it]
    except OSError:
        return
    fresh = {name[:-len(".json")] for name, mtime in found
             if name.endswith(".json") and now - mtime <= STATUS_SWEEP_AFTER}
    for name, mtime in found:
        stem, ext = os.path.splitext(name)
        if ext in (".json", ".lock") and now - mtime > STATUS_SWEEP_AFTER and stem not in fresh:
            try:
                os.remove(os.path.join(TASKS_DIR, name))
            except OSError:
                pass


def read_status(pid, started_at):
    """The newest statusline payload for a claude process, by pid.

    `started_at` is when the process now holding that pid began (epoch s,
    whole seconds from ps), or None when no such process is running. macOS
    reuses pids and these files outlive the process they were named for, so
    a file written before this process began is another session's. Its age
    says nothing: Claude Code renders on events, and a session at rest
    leaves its file alone for as long as it rests.
    """
    if not pid or started_at is None:
        return parse_status(None)
    path = os.path.join(STATUS_DIR, f"{int(pid)}.json")
    try:
        if os.path.getmtime(path) < started_at:
            return parse_status(None)
        with open(path) as fh:
            return parse_status(fh.read())
    except (OSError, ValueError):
        return parse_status(None)


def read_editor_mode(path):
    """Claude Code's editor mode in its user settings at `path`, as /config saves it ("vim" or "normal"), or None
    when the file cannot be read or parsed. No file, or no editorMode in it, is Claude Code's default, "normal":
    Claude Code writes no settings at install."""
    try:
        with open(path, encoding="utf-8") as fh:
            settings = json.load(fh)
    except FileNotFoundError:
        return "normal"
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    mode = settings.get("editorMode", "normal")
    return mode if isinstance(mode, str) else None


def stroke_refusal(raw, tty, listing, editor_mode, *, stash=False):
    """A Claude session's claudeState, its terminal's processes and Claude Code's editor mode (read_editor_mode), all
    read right before a stroke -> why nothing may be typed now, or None. It types only on evidence: the agent's pid
    read from `raw`, listed in `listing` (ps of `tty`) on that terminal running Claude Code, in its foreground
    process group, and its prompt out of vim NORMAL mode. A waiting question (except for Stash), an exited agent, a
    fact missing (no state, no terminal, a ps that read nothing, the pid not on that terminal, its start), a pid
    another program now holds, another program in front, or a prompt in vim NORMAL mode by its statusline's latest
    payload each refuse. The agent's start comes from `listing`, as read_status takes it, so an agent started since
    the last rebuild is judged by its own payload. A payload that names no mode (none of the agent's own process, or
    vim mode off when it rendered) leaves it to `editor_mode`: vim, or settings that could not be read, refuse."""
    state = parse_state(raw)
    if state == "blocked" and not stash:
        return "it is waiting on you"
    if state == "exited":
        return "the agent has exited"
    if stash and state in (None, "unknown"):
        return "the agent's state could not be read"
    pid = parse_pid(raw)
    if pid is None:
        return "the agent's state could not be read"
    if not tty:
        return "the agent's terminal is not known"
    groups = parse_process_groups(listing)
    if not groups:
        return "the terminal could not be read"
    if pid not in groups or groups[pid][2] != tty:
        return "the agent is not on its terminal"
    args = parse_args(listing)
    # Claude Code's own binary, its native install's or a cs wrapper's copy: a pid it left that another program
    # took passes every other check here.
    if foreground_command(args.get(pid, "")) != "claude":
        return "the agent's process is not Claude Code"
    group, front, _ = groups[pid]
    if group != front:
        return f"{group_name(front, args)} is in front"
    began = parse_processes(listing)[1].get(pid)
    if began is None:
        return "the agent's start time could not be read"
    mode = read_status(pid, began)["vim"]
    if mode == "NORMAL":
        return VIM_NORMAL
    if mode is None and editor_mode is None:
        return "Claude Code's settings could not be read"
    if mode is None and editor_mode == "vim":
        return "vim mode is on and its prompt's mode is unknown"
    return None


def parse_context(status):
    """user.claudeStatus -> percent of context used, or None.

    The string is built for human eyes ("* claude-opus-5  --*-------  270k
    (27%)"), so read only the part that is unambiguous.
    """
    if not status:
        return None
    found = CONTEXT_PERCENT.search(status)
    return int(found.group(1)) if found else None


def git_dir(path):
    """The git directory of the repository a directory is in, or None: its
    `.git`, or the directory a `.git` file names."""
    if not path:
        return None
    here = Path(path)
    for folder in [here, *here.parents]:
        marker = folder / ".git"
        if not marker.exists():
            continue
        if not marker.is_file():
            return marker
        # A worktree or submodule: .git is a file pointing at the real dir,
        # by a path that may be relative to the folder it sits in.
        try:
            pointer = marker.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if not pointer.startswith("gitdir:"):
            return None
        return folder / pointer.split(":", 1)[1].strip()
    return None


def git_branch(path):
    """The branch a directory is on, or None.

    Reads .git/HEAD directly rather than shelling out to git: this runs for
    every session on every rebuild, and a subprocess per session per two
    seconds is a real cost for a string sitting in a file.
    """
    gitdir = git_dir(path)
    if gitdir is None:
        return None
    try:
        ref = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if ref.startswith("ref: refs/heads/"):
        return ref[len("ref: refs/heads/"):] or None
    # Detached: HEAD holds the commit itself, so show enough to recognise.
    return ref[:7] if ref else None


#: A commit id as git writes it in HEAD, a ref file and packed-refs: SHA-1, or
#: SHA-256 in a repository made with it.
COMMIT_ID = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def git_head(path):
    """(branch, commit) of the repository a directory is in, or None outside one.

    The branch is None on a detached HEAD, the commit None on a branch with no
    commit yet or a ref that could not be read. Read from git's own files, as
    git_branch reads HEAD; what is not a commit id never comes back as one, since
    a review's brief carries it into another session's prompt.
    """
    gitdir = git_dir(path)
    if gitdir is None:
        return None
    try:
        ref = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not ref.startswith("ref: "):
        return (None, ref) if COMMIT_ID.fullmatch(ref) else None
    name = ref[len("ref: "):]
    commit = ref_commit(gitdir, name) if name.startswith("refs/") and ".." not in name.split("/") else None
    return (name.removeprefix("refs/heads/"), commit if commit and COMMIT_ID.fullmatch(commit) else None)


def ref_commit(gitdir, name):
    """What a ref names, or None: its file in the worktree's git dir or in the
    common dir a linked worktree shares, else its line in packed-refs there."""
    try:
        common = gitdir / (gitdir / "commondir").read_text(encoding="utf-8").strip()
    except OSError:
        common = gitdir
    for folder in (gitdir, common):
        try:
            return (folder / name).read_text(encoding="utf-8").strip()
        except OSError:
            continue
    try:
        packed = (common / "packed-refs").read_text(encoding="utf-8")
    except OSError:
        return None
    # `<commit> <ref>` a line; a `^` line is the commit a tag above it peels to.
    rows = (line.partition(" ") for line in packed.splitlines())
    return next((commit for commit, _, ref_name in rows if ref_name == name), None)


def sibling_base(path):
    """`<dir>/<base>@<feature>` -> `<dir>/<base>`, or None for any other name."""
    if not path:
        return None
    here = Path(path)
    base = here.name.partition("@")[0]
    return str(here.with_name(base)) if "@" in here.name and base else None


def git_main_worktree(path):
    """The main worktree a linked worktree belongs to, or None.

    A linked worktree's `.git` is a file naming `<main>/.git/worktrees/<name>`.
    The main worktree, a submodule and a plain directory all answer None:
    only a session in a linked worktree has a session to be tied to.
    """
    gitdir = git_dir(path)
    # <main>/.git/worktrees/<name>
    if gitdir is None or gitdir.parent.name != "worktrees" or gitdir.parent.parent.name != ".git":
        return None
    return str(gitdir.parent.parent.parent.resolve())


#: The days a card's commit strip covers, today last: twelve weeks.
COMMIT_DAYS = 84
#: How long a reading of a project's commits stands before git is asked again.
COMMITS_READ_SECONDS = 60
#: How long a reading of a project's own slash commands stands before its folder is read again.
PROJECT_COMMANDS_READ_SECONDS = 60


def commit_days(path, today):
    """Commits per day in the repository holding `path`, oldest first, `today` last.

    Every commit reachable from any ref but a stash counts, whoever wrote it,
    on the day it was written in this machine's time. None when `path` is in
    no repository; a git that cannot be run, does not answer, or refuses the
    repository (a broken one, one owned by another user) raises.
    """
    first = today - datetime.timedelta(days=COMMIT_DAYS - 1)
    try:
        out = subprocess.run(
            # --no-show-signature: log.showSignature would add gpg's lines and run the repository's gpg.program.
            ["git", "-C", path, "log", "--no-show-signature", "--exclude=refs/stash", "--all",
             f"--since={first.isoformat()} 00:00", "--format=%ad", "--date=short-local"],
            capture_output=True, text=True, timeout=10, check=True).stdout
    except subprocess.CalledProcessError as refused:
        if "not a git repository" in refused.stderr:
            return None
        raise
    days = [0] * COMMIT_DAYS
    for line in out.split():
        # --since reads the committer's date and the day is the author's,
        # so a rebased commit can land outside the strip.
        index = (datetime.date.fromisoformat(line) - first).days
        if 0 <= index < COMMIT_DAYS:
            days[index] += 1
    return days


def session_colour(path):
    """A cs session directory -> the colour the user gave it, or None.

    cs stores it in .cs/local/state, which is machine-local and gitignored, so
    it is read live rather than cached.
    """
    if not path:
        return None
    state_file = Path(path) / ".cs" / "local" / "state"
    try:
        for line in state_file.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "claude_session_color":
                return value.strip() or None
    except OSError:
        return None
    return None


def heartbeat_frame(fresh):
    """A named event the page counts. Two missed in a row and it paints the
    whole list STALE rather than keep showing plausible old data.

    It carries a verdict because arriving is not the same as being right. The
    heartbeat runs on its own timer, so it kept beating through a stalled or
    failing iTerm2 refresh and the page read that as proof of freshness --
    every row and every permission badge looking current indefinitely, which
    is the exact failure the STALE banner exists to prevent.
    """
    return b'event: heartbeat\ndata: {"fresh": ' + (b"true" if fresh else b"false") + b'}\n\n'


def live_origin_allowed(head):
    """Does the request head come from the panel's own origin, or from no page
    at all? A WebSocket skips the browser's cross-origin rules, so a page on
    another origin that held the token could read the frames; the Origin
    header is the one thing a page cannot forge. A request without one is a
    script, not a page."""
    origin = host = None
    for line in head.split(b"\r\n")[1:]:
        name, _, value = line.partition(b":")
        if name.strip().lower() == b"origin":
            origin = value.strip()
        elif name.strip().lower() == b"host":
            host = value.strip()
    return origin is None or (host is not None and origin == b"http://" + host)


def rebuild_is_fresh(last_ok, now):
    """Has a rebuild succeeded recently enough to trust what is on screen?

    Pure, so the threshold is testable without a clock. `last_ok` is None until
    the first rebuild lands: a daemon that has never read iTerm2 has nothing to
    show, and an empty list is not the same as no sessions.

    Three poll intervals, so a single slow refresh on a busy iTerm2 does not
    flap the banner. Two consecutive misses is a stall.
    """
    if last_ok is None:
        return False
    return (now - last_ok) <= POLL_SECONDS * 3


class ReturnTrips:
    """Where to go back to once a session you were brought to is answered.

    One trip per brought-forward session, so chained blocks unwind in order.
    A trip is used once, and only while you are still on that session: if you
    moved somewhere yourself, that was deliberate and is left alone.
    """

    def __init__(self):
        self._from = {}

    def leave(self, session_id, active):
        """Note the session that was in front before `session_id` is brought."""
        if active and active != session_id:
            self._from[session_id] = active
        else:
            self._from.pop(session_id, None)

    def back(self, session_id, active):
        """`session_id` resumed. -> the session to return to, or None."""
        origin = self._from.pop(session_id, None)
        return origin if active == session_id else None


#: How much of a page error the daemon log keeps: the message and the
#: first frames of its stack.
PAGE_ERROR_LIMIT = 500

#: The keys of a page focus report, each always present: what happened, how long since the last press and key in the
#: page (None before the first), what kind of element holds the page's focus, and document.hasFocus().
PAGE_FOCUS_FIELDS = {"event", "since_pointer_ms", "since_key_ms", "target", "has_focus"}
#: The kinds of element page.html's focusTarget names; the page writes no other word into daemon.log.
PAGE_FOCUS_TARGETS = frozenset({"none", "body", "find-field", "rename-field", "answer-button", "port-chip", "menu",
                                "history-tab", "settings", "card-row", "card", "other"})
#: The longest gap a focus report may name, in ms: some 115 days of a page left open.
PAGE_FOCUS_MS_LIMIT = 10 ** 10
PAGE_FOCUS_REFUSAL = ("a focus report is exactly event, since_pointer_ms, since_key_ms, target and has_focus, "
                      "with the page's own values")
UNINSTALL_SCRIPT = Path(__file__).resolve().with_name("uninstall.sh")


class Uninstall:
    """An accepted removal keeps its log open until the answer reaches the page."""

    def __init__(self, keep_accounts):
        self.script = UNINSTALL_SCRIPT
        self.keep_accounts = keep_accounts
        if not self.script.is_file():
            raise ValueError(f"uninstall script is missing: {self.script}")
        self.output = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix="agents-sidebar-uninstall-",
                                                 suffix=".log", dir=os.environ.get("TMPDIR"), delete=False)
        self.process = None

    async def start(self):
        try:
            self.process = await asyncio.create_subprocess_exec(
                "/bin/bash", str(self.script), *(["--keep-accounts"] if self.keep_accounts else []),
                stdin=subprocess.DEVNULL,
                stdout=self.output, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as error:
            self.output.write(f"Could not start uninstall: {error}\n")
        finally:
            self.output.close()


#: The page's phone routes the gateway answers; the daemon forwards each, from a worker thread, and answers
#: /phone/tailscale itself.
GATEWAY_ROUTES = frozenset({("GET", "/phone"), ("POST", "/phone/pair"), ("POST", "/phone/allow"),
                            ("POST", "/phone/deny"), ("POST", "/phone/forget"), ("POST", "/phone/reset")})


class FromMac:
    """The asker of a request the Mac's own page made, on loopback with the page's token: always admitted."""

    def admits(self):
        return True

    def dispatch(self, coro):
        return asyncio.ensure_future(coro)


FROM_MAC = FromMac()


class Handoff(Enum):
    """Why the daemon moves the keyboard: one value for each thing that can take it from a pane."""
    FOCUS = "focus"                     # a card's click, or a phone's focus
    DRAFT = "draft"                     # a Mac answer held by unsent text
    BRING = "bring"                     # Bring it forward on a blocked session, or a click on a notice
    RETURN = "return"                   # Go back once it resumes
    RESUME = "resume"                   # Resume, on a card or a phone
    REOPEN = "reopen"                   # a History row reopened in a new tab
    RESTORE = "restore"                 # Restore, the windows iTerm2 closed
    SHOW_PATH = "show path"
    OPEN_PORT = "open port"             # a port chip's Open, in the browser
    GITHUB = "github"                   # the repository or releases page, in the browser
    TAILSCALE = "tailscale download"    # Tailscale's download page, in the browser
    CLOSE = "close"                     # a card's Close: iTerm2 hands the keyboard to a pane beside it


def handoff_line(move, cause, asker):
    """daemon.log's line for one keyboard hand-off the daemon makes: `move` is what it does, `cause` the Handoff that
    asked for it, and a phone's request says so."""
    if not isinstance(cause, Handoff):
        raise TypeError(f"a keyboard hand-off needs a Handoff, not {cause!r}")
    return f"keyboard: {move} for {cause.value}" + ("" if asker is FROM_MAC else " from a phone")


#: iTerm2's FocusChangedNotification.Window.WindowStatus -> its word in daemon.log.
WINDOW_FOCUS = {0: "window-key", 1: "window-current", 2: "window-resigned"}


def focus_line(change):
    """daemon.log's line for one FocusChangedNotification iTerm2 sent: where it says the keyboard went. Total, since
    it runs inside the iterm2 library's dispatch: a status or an event this version does not know still gets a line."""
    which = change.WhichOneof("event")
    if which == "application_active":
        return f"keyboard: iTerm2 app {'active' if change.application_active else 'inactive'}"
    if which == "window":
        status = change.window.window_status
        return f"keyboard: iTerm2 {WINDOW_FOCUS.get(status, f'window-status-{status}')} {change.window.window_id}"
    if which == "selected_tab":
        return f"keyboard: iTerm2 tab {change.selected_tab}"
    if which == "session":
        return f"keyboard: iTerm2 session {change.session[:8]}"
    return f"keyboard: iTerm2 {which or 'event'} unknown"


class PhoneAccessChanged(Exception):
    """The phone that asked lost its admission before an effect of its request ran."""


@dataclass(frozen=True)
class AdmissionCheck:
    """Called right before a write that sits behind a wait: raises
    PhoneAccessChanged once the asker is no longer admitted."""
    asker: object

    def __call__(self):
        if not self.asker.admits():
            raise PhoneAccessChanged


#: How long POST /action waits for an answer's keys to land before it answers 504. A set's longest answer is some
#: fifteen keys 50 ms apart, and the phone app waits 12 s for a route the daemon answers on its loop.
ANSWER_SECONDS = 5

#: How long before that bound the refusal after a cut-off prompt stops counting as heard (left_hold): the route's
#: wait starts before the daemon's own clock for the prompt, by as long as the loop is busy.
HEARD_MARGIN_SECONDS = 1

#: How long a key waits for iTerm2's reply to its write. iTerm2 answers a write within milliseconds; a
#: reply this late means its connection is stuck, and waiting on would hold what the pane types next for good. Longer
#: than ANSWER_SECONDS, so the route has said 504, still being typed, before the typing gives up.
ANSWER_KEY_SECONDS = 10

#: How long a prompt typed into a box whose mod checks its submit waits for the mod's verdict, from its Enter: Claude
#: Code's submit and the hooks beneath the mod. With the typing's second or so, a prompt answers within ANSWER_SECONDS
#: when no other prompt or answer held its pane (answer_locks); after such a wait the route may say 504 while the
#: typing and the wait go on. send.json, written right before the typing, expires ANSWER_SECONDS after it is written,
#: when the route has answered: the mod takes the Enter until then, however long the typing took, and refuses as too
#: late every queued submit that comes in the half minute after.
SEND_SECONDS = 3
PHOTO_BOX_SECONDS = 5
PHOTO_BOX_TIMEOUT = "the Mac did not find the photo in the prompt within 5 s"
PHOTO_DRAFT = "the prompt holds text typed at the Mac"
PHOTO_UNCHECKED = "the Mac could not check the prompt"
PHOTO_CLEARED = "the prompt no longer holds the photo"
PHOTO_ALREADY_THERE = "the prompt already held photos that were not sent"
PHOTO_BUSY = "a turn is running"
PHOTO_TURN_REFUSALS = (PHOTO_BUSY, "it is waiting on you")
#: How often that wait reads the session's folder for the verdict.
SEND_POLL_SECONDS = 0.02
#: The Enter of a prompt the mod checks: Claude Code's chat:queueSubmit chord, ctrl+x enter, in one write, so no key of
#: the person's lands between its two keys and completes another ctrl+x chord. Its submit says wait, as a plain Enter's
#: does not, which is how the mod tells the panel's Enter from the person's. The text before it stays a write of its
#: own: an Enter folded into the text's write goes into the box as a newline.
QUEUED_ENTER = "\x18\r"


class Landed:
    """How many of one typing's strokes are in the pane so far. type_keys counts each as iTerm2 answers it, so the
    caller reads the count however the typing ends, a cancelled task's included. `refused` is the status iTerm2
    answered the write that stopped the typing with, when one did. `unanswered` is a write sent whose reply has
    not come, cut off by a cancel or by ANSWER_KEY_SECONDS: its key may be in the pane."""

    def __init__(self):
        self.count = 0
        self.refused = None
        self.unanswered = False
        self.last_write = None

    def shortfall(self, total, malformed=None):
        """Why not all `total` strokes are known to be in the pane once type_keys has ended, or None when they are.
        `malformed` is the RPCException iTerm2 turned a stroke away with, when it did."""
        if self.unanswered:
            return AnswerRefused("unanswered", f"iTerm2 did not answer key {self.count + 1} of {total} within "
                                               f"{ANSWER_KEY_SECONDS} s: it may be in the pane", self.count + 1)
        if self.count == total:
            return None
        if malformed is None and self.refused is None:
            # Short of an iTerm2 refusal, type_keys stops early only once a phone's access changes.
            return AnswerRefused("access_changed", "phone access changed", self.count)
        typed = "no key was typed" if self.count == 0 else f"only {self.count} of {total} keys were typed"
        why = f"iTerm2 refused one: {malformed}" if malformed else f"iTerm2 answered {self.refused}"
        return AnswerRefused("iterm2_refused", f"{typed}: {why}", self.count)


class Replied:
    """One key's way to iTerm2, as iterm2.rpc reaches its connection: sets landed.unanswered as the write
    starts out and clears it once iTerm2's reply comes, so a cancel anywhere between, the send's own wait included,
    leaves it set, and so does a send that raises: the write may have left before it failed."""

    def __init__(self, connection, landed):
        self.connection, self.landed = connection, landed

    async def async_send_message(self, request):
        self.landed.last_write = time.time()
        self.landed.unanswered = True
        await self.connection.async_send_message(request)

    async def async_dispatch_until_id(self, request_id):
        reply = await self.connection.async_dispatch_until_id(request_id)
        self.landed.unanswered = False
        return reply



class Sidebar:
    """Request handling, independent of the socket that carried the request.

    Splitting it this way keeps auth and dispatch testable without a live
    iTerm2 or a real listener.
    """

    def __init__(self, token, page_path, snapshot_fn, action_fn,
                 settings_path=None, accounts_fn=None, update_fn=None, statusline_fn=None,
                 context_fn=None, link_fn=None, github_fn=None, untie_fn=None, review_fn=None, hand_over_fn=None,
                 past_fn=None, reopen_fn=None, stop_port_fn=None, open_port_fn=None, rebuild_fn=None, activity_fn=None,
                 photo_fn=None, restore_fn=None, dismiss_fn=None, shot_reply_fn=None, show_path_fn=None,
                 log_fn=lambda line: print(f"sidebar: {line}", flush=True),
                 keyboard_log_fn=lambda line: print(f"sidebar: {line}", flush=True)):
        self.token = token
        self.page_path = Path(page_path)
        self.snapshot_fn = snapshot_fn
        #: Read the card's progress at request time, including keys typed since the last rebuild.
        self.answered_fn = lambda session_id: None
        self.action_fn = action_fn
        self.settings_path = settings_path
        #: () -> the History Sessions tab's rows; (kind, path, conversation) -> opens one
        #: again, raising ValueError with the reason when it will not.
        self.past_fn = past_fn
        self.reopen_fn = reopen_fn
        #: asker -> what Restore did, the windows iTerm2 closed rebuilt; () -> drops their offer. Both raise
        #: layout.Refused when there is no offer.
        self.restore_fn = restore_fn
        self.dismiss_fn = dismiss_fn
        #: (pid, port, started_at, asker) -> SIGTERM to that listener's holder,
        #: and -> its page opened in the browser. Both raise ports.Refused with
        #: the reason when they will not.
        self.stop_port_fn = stop_port_fn
        self.open_port_fn = open_port_fn
        self.show_path_fn = show_path_fn
        #: days -> the activity report of the last that many days.
        self.activity_fn = activity_fn
        self.accounts_fn = accounts_fn
        #: check -> (ok, text): takes the release the panel was offered.
        self.update_fn = update_fn
        #: () -> the statusline it displaced; raises ValueError when it may not.
        self.statusline_fn = statusline_fn
        #: () -> how many cc-status hooks it took out; raises ValueError when it may not.
        self.hand_over_fn = hand_over_fn
        #: session id -> context_usage.parse()'s breakdown; raises context_usage.Refused.
        self.context_fn = context_fn
        #: (source pane, target pane) -> the link's frame; raises links.Refused.
        self.link_fn = link_fn
        #: pane -> None: ends that card's partnership; raises links.Refused.
        self.untie_fn = untie_fn
        #: pane -> None: hands that card's partner a review of its change; raises links.Refused.
        self.review_fn = review_fn
        #: (page name, check) -> None: opens that GitHub page; raises update.Refused when there is none.
        self.github_fn = github_fn
        #: () -> registers the panel again under a fresh URL, so iTerm2 builds
        #: its web view anew in every window.
        self.rebuild_fn = rebuild_fn
        #: async (session id, photo name, asker, optional folder parts) -> (status, payload): types that photo's path into that session.
        self.photo_fn = photo_fn
        self.shot_reply_fn = shot_reply_fn
        #: line -> None: where the page's own failures are written down.
        self.log_fn = log_fn
        #: line -> None: where a keyboard hand-off the routes see is written down, the page's focus reports included.
        self.keyboard_log_fn = keyboard_log_fn
        #: phone_networks as stored, in a list of one, when Turn on or Turn off last refused for it: said once.
        self._unreadable_networks_said = None
        self.phone_on = PhoneOnFlag(load_settings(settings_path)["phone_access"])
        #: The GatewayProxy the page's phone routes are forwarded through; main() sets it once the link exists.
        self.phone_proxy = None
        #: The bridge's taskmaster_duty.Duty; main() sets it once the bridge exists.
        self.duty = None
        self.push = phone_push.Notices(lambda: secrets.token_hex(16))
        self.uninstall_job = None

    def authorized(self, target):
        supplied = parse_qs(urlsplit(target).query).get("token", [""])[0]
        # Constant time: the token is the only thing between a local process
        # and an API that focuses terminals and types into them.
        return hmac.compare_digest(supplied, self.token)

    def handle(self, method, target, body):
        """-> (status, content_type, body bytes), or for an answer a coroutine of them."""
        if not self.authorized(target):
            return (403, "text/plain; charset=utf-8", b"forbidden")
        return self.route(method, target, body, FROM_MAC)

    def route(self, method, target, body, asker):
        """An admitted request -> (status, content_type, body bytes), or for an answer a coroutine of them."""
        try:
            return self._answer(method, target, body, asker)
        except PhoneAccessChanged:
            return self._json(503, {"error": "phone access changed"})

    def _effect(self, asker, fn, *args):
        """fn(*args), only while the asker is still admitted. Each effect of a
        POST route runs through here, at the last moment before it happens,
        since a phone can lose its admission with its request in flight."""
        self._admission_check(asker)()
        return fn(*args)

    @staticmethod
    def _settings_for(asker, settings):
        """The settings as `asker` sees them: a device is never told which networks the Mac listens on."""
        if asker is FROM_MAC:
            return settings
        return {key: value for key, value in settings.items() if key != "phone_networks"}

    @staticmethod
    def _admission_check(asker):
        """-> what a route hands an effect that waits before its write."""
        return AdmissionCheck(asker)

    def _answer(self, method, target, body, asker):
        path = urlsplit(target).path
        if (path == "/phone" or path.startswith("/phone/")) and asker is not FROM_MAC:
            return self._json(403, {"error": "pairing is managed on the Mac"})
        if method == "POST" and path == "/uninstall" and asker is not FROM_MAC:
            return self._json(403, {"error": "uninstall stays on the Mac"})
        if method == "POST" and path == "/page-focus" and asker is not FROM_MAC:
            return self._json(403, {"error": "the panel's focus is the Mac's to report"})
        if path == "/waiting" and isinstance(asker, FromGateway) and method in ("GET", "POST"):
            return self._waiting(method, body, asker)
        if path in ("/voice", "/waiting"):
            return self._json(404, {"error": "not found"})
        if method == "POST" and path == "/notice-answer" and isinstance(asker, FromGateway):
            request = self._body(body)
            if (not request or set(request) != {"notice", "pick"} or not phone_push.valid_id(request["notice"])
                    or not phone_push.valid_pick(request["pick"])):
                return self._json(400, {"error": "malformed body"})
            click = self.push.click(request["notice"], asker.pairing_id, request["pick"])
            if click is None:
                # No session in the line: the notice named none.
                self.keyboard_log_fn(f"answer refused {UNKNOWN_NOTICE.code}")
                return self._json(409, {"error": UNKNOWN_NOTICE.reason, "code": UNKNOWN_NOTICE.code, "typed": 0})
            action = self._effect(asker, self.action_fn, click.session_id, "answer", click, asker)
            return self._answered(action, asker, "answer")
        if method == "POST" and path in ("/type-photo", "/shot-reply", "/notice-answer"):
            # The gateway's own request on a lease, which Server.answer awaits; never the page's.
            return self._json(404, {"error": "not found"})
        if (method, path) in GATEWAY_ROUTES:
            if self.phone_proxy is None:
                return self._json(503, {"error": "phone access is not ready"})
            reply = self.phone_proxy.forward(method, path, body)
            return reply.status, reply.content_type, reply.body
        if method == "POST" and path in ("/phone/networks/on", "/phone/networks/off"):
            return self._phone_network(path, body)
        if (method, path) == ("POST", "/phone/tailscale"):
            self.keyboard_log_fn(handoff_line("browser", Handoff.TAILSCALE, asker))
            opened = tailscale_cli.open_download()
            if isinstance(opened, tailscale_cli.NotOpened):
                return self._json(409, {"error": opened.reason})
            return self._json(200, {"ok": True})
        if method == "POST" and path == "/taskmaster":
            return self._taskmaster(body, asker)
        if method == "GET" and path == "/taskmaster":
            return self._taskmaster_activity()
        if path == "/settings":
            if method == "POST":
                changes = self._body(body)
                if changes is None:
                    return self._json(400, {"error": "malformed body"})
                refusal = next((said for key, said in MAC_SETTINGS.items() if key in changes), None)
                if refusal and asker is not FROM_MAC:
                    return self._json(403, {"error": refusal})
                # Turn on asks the gateway first, so the list never changes through a plain save.
                if "phone_networks" in changes:
                    return self._json(400, {"error": "phone_networks changes only through /phone/networks/on and "
                                                     "/phone/networks/off"})
                if "taskmaster_prompt" in changes:
                    text = changes["taskmaster_prompt"]
                    if not isinstance(text, str):
                        return self._json(400, {"error": "malformed body"})
                    longest = SETTING_LONGEST["taskmaster_prompt"]
                    if len(_taskmaster_prompt(text)) > longest:
                        return self._json(400, {"error": f"the extra prompt holds {longest:,} characters at most"})
                if "taskmaster_left" in changes:
                    return self._json(400, {"error": "taskmaster_left changes only through /taskmaster"})
                try:
                    saved = self._effect(asker, save_settings, changes, self.settings_path)
                except OSError as err:
                    return self._settings_save_error(err)
                if "phone_access" in changes:
                    self.phone_on.value = saved["phone_access"]
                    if not self.phone_on.value:
                        self.push.update([], {})
                if "phone_access" in changes and self.phone_proxy is not None:
                    self.phone_proxy.say("switch")
                return self._json(200, self._settings_for(asker, saved))
            return self._json(200, self._settings_for(asker, load_settings(self.settings_path)))
        if method == "POST" and path == "/action":
            return self._action(body, asker)
        if method == "POST" and path == "/accounts":
            return self._accounts(body, asker)
        if method == "POST" and path == "/update":
            if self.update_fn is None:
                return self._json(400, {"error": "this daemon cannot update itself"})
            ok, text = self._effect(asker, self.update_fn, self._admission_check(asker))
            if ok:
                return self._json(200, {"ok": True})
            # The text is git's or install.sh's own: the panel shows its last
            # line, the console the whole of it.
            print(f"sidebar: update refused:\n{text}", flush=True)
            return self._json(409, {"error": text})

        if method == "POST" and path == "/statusline":
            if self.statusline_fn is None:
                return self._json(400, {"error": "this daemon cannot install the statusline bridge"})
            try:
                self._effect(asker, self.statusline_fn)
            except (ValueError, OSError) as refusal:
                print(f"sidebar: statusline bridge refused: {refusal}", flush=True)
                return self._json(409, {"error": str(refusal)})
            return self._json(200, {"ok": True})

        if method == "POST" and path == "/tab-status":
            if self.hand_over_fn is None:
                return self._json(400, {"error": "this daemon cannot hand the tab status over"})
            try:
                removed = self._effect(asker, self.hand_over_fn)
            except (ValueError, OSError) as refusal:
                print(f"sidebar: tab status hand-over refused: {refusal}", flush=True)
                return self._json(409, {"error": str(refusal)})
            return self._json(200, {"ok": True, "removed": removed})

        if method == "POST" and path == "/context":
            return self._context(body, asker)
        if method == "POST" and path in ("/closed-windows/restore", "/closed-windows/dismiss"):
            restore = path == "/closed-windows/restore"
            act = self.restore_fn if restore else self.dismiss_fn
            if act is None:
                return self._json(400, {"error": "this daemon cannot restore windows"})
            named = (self._body(body) or {}).get("offer")
            if not isinstance(named, str) or not layout.IDENTITY.fullmatch(named):
                return self._json(400, {"error": "a Restore or Dismiss names the offer it acts on"})
            try:
                done = self._effect(asker, act, asker, named) if restore else self._effect(asker, act, named)
            except layout.Refused as refusal:
                return self._json(409, {"error": str(refusal)})
            if restore and asker is not FROM_MAC and done:
                done = {key: value for key, value in done.items() if key != "window_ids"}
            return self._json(200, {"ok": True, **(done or {})})
        if method == "GET" and path == "/past":
            return self._json(200, {"rows": self.past_fn() if self.past_fn else []})
        if method == "POST" and path == "/reopen":
            return self._reopen(body, asker)
        if method == "POST" and path == "/stop-port":
            return self._port_act(self.stop_port_fn, body, asker)
        if method == "POST" and path == "/show-path":
            if asker is not FROM_MAC:
                return self._json(403, {"error": "showing a path stays on the Mac"})
            return self._show_path(body, asker)
        if method == "POST" and path == "/open-port":
            return self._port_act(self.open_port_fn, body, asker)
        if method == "GET" and path == "/activity":
            return self._activity(target)

        if method == "POST" and path == "/link":
            return self._link(body, asker)

        if method == "POST" and path == "/untie":
            return self._untie(body, asker)

        if method == "POST" and path == "/review":
            return self._review(body, asker)

        if method == "POST" and path == "/github":
            return self._github(body, asker)

        if method == "POST" and path == "/rebuild":
            if self.rebuild_fn is None:
                return self._json(400, {"error": "this daemon cannot rebuild the panel"})
            self._effect(asker, self.rebuild_fn)
            return self._json(200, {"ok": True})

        if method == "POST" and path == "/uninstall":
            request = self._body(body)
            if (request is None or set(request) - {"keep_accounts"} or
                    not isinstance(request.get("keep_accounts", False), bool)):
                return self._json(400, {"error": "expected only an optional boolean keep_accounts"})
            if self.uninstall_job is not None:
                return self._json(409, {"error": "uninstall already requested"})
            try:
                self.uninstall_job = Uninstall(request.get("keep_accounts", False))
            except (ValueError, OSError) as error:
                return self._json(409, {"error": str(error)})
            return self._json(202, {"log": self.uninstall_job.output.name})

        if method == "POST" and path == "/page-error":
            return self._page_error(body, asker)

        if method == "POST" and path == "/page-focus":
            return self._page_focus(body)

        # Read the page from disk per request, so editing it needs no restart.
        return (200, "text/html; charset=utf-8", self.page_path.read_bytes())

    def _settings_save_error(self, err):
        reason = f"could not save settings to {self.settings_path or SETTINGS_FILE}: {err.strerror}"
        self.log_fn(reason)
        return self._json(500, {"error": reason})

    def _taskmaster(self, body, asker):
        """What a card asks of the taskmaster: leave its folder's questions to the owner or take
        them back, or go back on an answer."""
        request = self._body(body) or {}
        op, pane = request.get("op"), request.get("session")
        if op == "leave" and isinstance(pane, str) and isinstance(request.get("on"), bool):
            return self._leave_folder(pane, request["on"], asker)
        if op == "go_back" and isinstance(pane, str) and isinstance(request.get("id"), str):
            return self._go_back(pane, request["id"], asker)
        return self._json(400, {"error": "malformed body"})

    async def _taskmaster_activity(self):
        try:
            return self._json(200, await asyncio.to_thread(self.duty.activity, time.time()))
        except taskmaster_duty.Left as why:
            return self._json(500, {"error": why.reason})

    def _leave_folder(self, pane, on, asker):
        folder = self.duty.folder(pane)
        if folder is None:
            return self._json(409, {"error": "the session has gone"})
        try:
            with SETTINGS_LOCK:
                left = load_settings(self.settings_path)["taskmaster_left"]
                if on and not taskmaster_duty.left_to_owner(folder, left):
                    left = left + [folder]
                elif not on:
                    left = [kept for kept in left if not taskmaster_duty.left_to_owner(folder, [kept])]
                self._effect(asker, save_settings, {"taskmaster_left": left}, self.settings_path)
        except OSError as err:
            return self._settings_save_error(err)
        self.duty.changed()
        return self._json(200, {"ok": True})

    async def _go_back(self, pane, answer, asker):
        try:
            text = await asyncio.to_thread(self.duty.go_back, pane, answer)
        except taskmaster_duty.Left as why:
            return self._json(409, {"error": why.reason})
        try:
            answering = self._effect(asker, self.action_fn, pane, "prompt", text + "\n", asker)
        except PhoneAccessChanged:
            return self._json(503, {"error": "phone access changed"})
        return await self._answered(answering, asker, "prompt")

    def _phone_network(self, path, body):
        """Turn on the local network the row showed, or Turn off one turned on: the Mac's page alone reaches
        here (_answer refuses /phone/* to anyone else). Turn on asks the gateway first, which refuses with 409
        unless the pair is still the network it reads; the settings file then keeps it, and the gateway reads it
        again at its /switch."""
        pair = phone_network.parse_pair(self._body(body))
        if pair is None:
            return self._json(400, {"error": "malformed body"})
        hardware, router = pair
        turning_on = path == "/phone/networks/on"
        if turning_on:
            # Turn on alone needs the gateway: Turn off only writes the file, so it works with the link down.
            if self.phone_proxy is None:
                return self._json(503, {"error": "phone access is not ready"})
            reply = self.phone_proxy.forward("POST", path, json.dumps({"hardware": hardware, "router": str(router)})
                                             .encode())
            if reply.status != 200:
                return reply.status, reply.content_type, reply.body
        try:
            with SETTINGS_LOCK:
                settings_file = self.settings_path or SETTINGS_FILE
                unreadable = _unreadable_phone_networks(settings_file)
                if unreadable is not None:
                    if unreadable != self._unreadable_networks_said:
                        self.log_fn(f"phone_networks in {settings_file} cannot be read, so Turn on and Turn off change "
                                    f"nothing until it is fixed: {unreadable[0]!r:.200}")
                    self._unreadable_networks_said = unreadable
                    return self._json(409, {"error": f"phone_networks in {settings_file} cannot be read: "
                                                     "fix or remove it first"})
                networks = list(load_settings(self.settings_path)["phone_networks"])
                named = [entry for entry in networks if (entry["hardware"], entry["router"]) == (hardware, str(router))]
                if turning_on and not named:
                    networks.append(phone_network.TurnedOn(hardware, router, int(time.time())).wire())
                elif not turning_on:
                    if not named:
                        return self._json(409, {"error": "no such network"})
                    networks = [entry for entry in networks if entry not in named]
                save_settings({"phone_networks": networks}, self.settings_path)
        except OSError as err:
            return self._settings_save_error(err)
        if self.phone_proxy is not None:
            self.phone_proxy.say("switch")
        return self._json(200, {"ok": True})

    @staticmethod
    def _body(body):
        """A request's JSON object, or None when the body is not one."""
        try:
            request = json.loads(body or b"{}")
        except (ValueError, RecursionError):
            return None
        return request if isinstance(request, dict) else None

    async def shot_reply(self, body):
        """POST /shot-reply on a gateway lease. The page has no route to this answer."""
        request = self._body(body)
        if (not request or set(request) != {"session_id", "photo"}
                or not all(isinstance(value, str) and value for value in request.values())):
            return self._json(400, {"error": "malformed body"})
        if self.shot_reply_fn is None:
            return self._json(404, {"error": "no such session"})
        return self._json(*await self.shot_reply_fn(request["session_id"], request["photo"]))

    async def type_photo(self, body, asker):
        """A gateway lease asks to type a photo, type a shot, or type and send a photo."""
        request = self._body(body)
        if not isinstance(request, dict) or not all(isinstance(request.get(k), str) and request[k]
                                                    for k in ("session_id", "photo")):
            return self._json(400, {"error": "malformed body"})
        extra = set(request) - {"session_id", "photo"}
        options = {}
        if extra == {"kind"} and request["kind"] == "shot":
            options["parts"] = phone_photo.SHOT_PARTS
        elif extra in ({"send"}, {"send", "words"}) and request["send"] is True:
            if "words" in request and (reason := phone_photo.check_words(request["words"])):
                return self._json(400, {"error": reason})
            options = {"send": True, "words": request.get("words", "")}
        elif extra:
            return self._json(400, {"error": "malformed body"})
        if self.photo_fn is None:
            return self._json(503, {"error": "this daemon cannot type a photo"})
        status, payload = await self.photo_fn(request["session_id"], request["photo"], asker, **options)
        return self._json(status, payload)

    def _action(self, body, asker):
        request = self._body(body)
        if request is None:
            return self._json(400, {"error": "malformed body"})
        verb = request.get("verb")
        session_id = request.get("session_id")
        text = request.get("text")
        if verb not in VERBS or not isinstance(session_id, str) or not session_id:
            return self._json(400, {"error": "unknown verb"})
        if text is not None and not isinstance(text, str):
            return self._json(400, {"error": "malformed body"})
        if verb == "prompt" and not text:
            return self._json(400, {"error": "a prompt needs its text"})
        if verb == "prompt":
            # Here, against the last rebuild, so the page hears why; act
            # checks again, since a notice's Reply reaches it directly.
            refusal = prompt_refusal_in(self.snapshot_fn(), session_id)
            if refusal:
                return self._json(409, {"error": refusal})

        action = self._effect(asker, self.action_fn, session_id, verb, text, asker)
        if verb in ("answer", "prompt", "send", "stash"):
            # Server.answer waits on the typing loop, so whatever refuses the keys, act's checks or type_keys, reaches
            # the caller.
            return self._answered(action, asker, verb)
        return self._json(200, {"ok": True})

    def _waiting(self, method, body, asker):
        rows = phone_voice.waiting(self.snapshot_fn())
        if method == "GET" and not body:
            waits = [phone_voice.describe(row, voice_question(row, self.answered_fn(row.get("session_id"))))
                     for row in rows]
            return self._json(200, {"waiting": waits})
        request = self._body(body)
        if method != "POST" or not phone_voice.valid_answer(request):
            return self._json(400, {"error": "malformed body"})
        # A reply to an earlier listing gets the card's refusal under the lock, even after a step was typed.
        matches = [row for row in rows
                   if phone_voice.describe(row, voice_question(row))["question"] == request["question"]]
        if len(matches) != 1:
            self.keyboard_log_fn(f"answer refused {NO_QUESTION.code}")
            return self._json(409, {"error": NO_QUESTION.reason, "code": NO_QUESTION.code, "typed": 0})
        row = matches[0]
        click = phone_voice.Click.for_row(row, request["answer"])
        if click is None:
            return self._json(400, {"error": "malformed body"})
        action = self._effect(asker, self.action_fn, row["session_id"], "answer", click, asker)
        return self._answered(action, asker, "answer", voice=True)

    async def _answered(self, answering, asker, verb, *, voice=False):
        """Wait for the dispatched act that types an answer, a stash, a new prompt or raw keys.

        None gives 200. AnswerRefused gives 409 with the reason and key count so the page can offer a click
        that typed nothing again, or 503 if the asking phone lost admission. A typing error gives 500.
        After ANSWER_SECONDS, return 504 and let the typing finish to avoid leaving partial input in the pane.
        The timeout and failure messages call a raw send an answer."""
        noun = verb if verb in ("prompt", "stash") else "answer"
        try:
            refusal = await asyncio.wait_for(asyncio.shield(answering), ANSWER_SECONDS)
        except asyncio.TimeoutError:
            return self._json(504, {"error": f"the {noun} was still being typed after {ANSWER_SECONDS} s"})
        except Exception as error:  # noqa: BLE001 -- answered, and logged: the client must not wait on a dead request
            # A send that raised, which may have typed its key: the click stays spent (Replied).
            if voice:
                self.keyboard_log_fn("answer refused typing_failed")
                return self._json(500, {"error": "typing the answer failed; look at the pane"})
            self.log_fn(f"{noun} failed: {error!r}")
            return self._json(500, {"error": f"typing the {noun} failed: {error}; look at the pane"})
        if refusal is None:
            return self._json(200, {"ok": True})
        if not asker.admits():
            return self._json(503, {"error": "phone access changed"})
        return self._json(409, {"error": refusal.reason, "code": refusal.code, "typed": refusal.typed,
                                **({} if refusal.step is None else {"step": refusal.step})})

    def _activity(self, target):
        """The activity report of the days the page names, one to activity.MOST_DAYS,
        and activity.DAYS when it names none."""
        if self.activity_fn is None:
            return self._json(400, {"error": "this daemon cannot read activity"})
        asked = parse_qs(urlsplit(target).query).get("days", [str(activity.DAYS)])[0]
        # ASCII digits only: int() would take "٣" too.
        if not re.fullmatch(r"-?[0-9]+", asked):
            return self._json(400, {"error": "days must be a whole number"})
        return self._json(200, self.activity_fn(min(max(int(asked), 1), activity.MOST_DAYS)))

    def _page_error(self, body, asker):
        """The page could not paint a frame. Its console cannot be read, so the
        error is written to the daemon's log: on one line, since the page is
        not allowed to start lines of its own there, and clipped."""
        error = (self._body(body) or {}).get("error")
        if not isinstance(error, str) or not self._encodable(error):
            return self._json(400, {"error": "a page error needs an error string"})
        self._effect(asker, self.log_fn, " | ".join(part.strip() for part in error.splitlines() if part.strip())[:PAGE_ERROR_LIMIT])
        return self._json(200, {"ok": True})

    def _page_focus(self, body):
        """The panel's web view took or lost the keyboard: one daemon.log line of the facts the page saw, never words
        of its own, so a body that is not exactly those facts is refused."""
        report = self._body(body)
        if (report is None or set(report) != PAGE_FOCUS_FIELDS or report["event"] not in ("focus", "blur")
                or not isinstance(report["target"], str) or report["target"] not in PAGE_FOCUS_TARGETS
                or not isinstance(report["has_focus"], bool)
                or not all(ms is None or (type(ms) is int and 0 <= ms <= PAGE_FOCUS_MS_LIMIT)
                           for ms in (report["since_pointer_ms"], report["since_key_ms"]))):
            return self._json(400, {"error": PAGE_FOCUS_REFUSAL})
        since = {key: "none" if report[key] is None else report[key] for key in ("since_pointer_ms", "since_key_ms")}
        self.keyboard_log_fn(f"keyboard: page {report['event']} target={report['target']} "
                             f"pointer={since['since_pointer_ms']} key={since['since_key_ms']} "
                             f"hasFocus={'true' if report['has_focus'] else 'false'}")
        return self._json(200, {"ok": True})

    @staticmethod
    def _encodable(text):
        """Whether `text` can be written out: a JSON escape can carry a lone surrogate."""
        try:
            text.encode()
        except UnicodeEncodeError:
            return False
        return True

    def _context(self, body, asker):
        request = self._body(body)
        if request is None:
            return self._json(400, {"error": "malformed body"})
        session_id = request.get("session_id")
        if not isinstance(session_id, str) or self.context_fn is None:
            return self._json(400, {"error": "a context read needs a session_id"})
        try:
            breakdown = self._effect(asker, self.context_fn, session_id)
        except context_usage.Refused as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True, "context": breakdown})

    def _reopen(self, body, asker):
        """Open a past row again. Its parts are checked for shape here and
        against the daemon's last reading in reopen_fn: a path or an id
        the page sends reaches a shell only as the list gave it."""
        request = self._body(body) or {}
        kind, path, conversation = request.get("kind"), request.get("path"), request.get("conversation")
        if (kind not in ("cs", "claude") or not isinstance(path, str) or not path
                or (kind == "cs") != (conversation is None)
                or (conversation is not None and not (isinstance(conversation, str)
                                                      and past.CONVERSATION.fullmatch(conversation)))
                or self.reopen_fn is None):
            return self._json(400, {"error": "unknown row"})
        try:
            self._effect(asker, self.reopen_fn, kind, path, conversation, asker)
        except ValueError as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _show_path(self, body, asker):
        request = self._body(body) or {}
        session_id, path = request.get("session_id"), request.get("path")
        if (not isinstance(session_id, str) or not session_id or not isinstance(path, str)
                or not os.path.isabs(path) or "\0" in path or self.show_path_fn is None):
            return self._json(400, {"error": "expected a session and an absolute path"})
        try:
            self._effect(asker, self.show_path_fn, session_id, path, asker)
        except ValueError as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _port_act(self, act, body, asker):
        """A Stop or an Open on one of a card's listeners. Its parts are checked
        for shape here and against the daemon's last reading in `act`: no pid
        the page sends reaches kill, and no port reaches a URL, unless a card
        showed it."""
        request = self._body(body) or {}
        pid, port, started_at = request.get("pid"), request.get("port"), request.get("started_at")
        whole = lambda value: isinstance(value, int) and not isinstance(value, bool)
        if (not (whole(pid) and whole(port) and whole(started_at)) or pid <= 1 or not 1 <= port <= 65535
                or act is None):
            return self._json(400, {"error": "unknown listener"})
        try:
            self._effect(asker, act, pid, port, started_at, asker)
        except ports.Refused as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _github(self, body, asker):
        page = (self._body(body) or {}).get("page")
        if not isinstance(page, str) or page not in update.GITHUB_PAGES or self.github_fn is None:
            return self._json(400, {"error": "a GitHub page is repository or releases"})
        try:
            self._effect(asker, self.github_fn, page, self._admission_check(asker))
        except update.Refused as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _link(self, body, asker):
        request = self._body(body)
        if (request is None or not isinstance(request.get("from"), str)
                or not isinstance(request.get("to"), str) or self.link_fn is None):
            return self._json(400, {"error": "a link needs from and to"})
        try:
            return self._json(200, {"ok": True, "link": self._effect(asker, self.link_fn, request["from"], request["to"])})
        except links.Refused as refusal:
            return self._json(409, {"error": str(refusal)})

    def _untie(self, body, asker):
        request = self._body(body)
        if request is None or not isinstance(request.get("pane"), str) or self.untie_fn is None:
            return self._json(400, {"error": "an untie needs a pane"})
        try:
            self._effect(asker, self.untie_fn, request["pane"])
        except links.Refused as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _review(self, body, asker):
        request = self._body(body)
        if request is None or not isinstance(request.get("pane"), str) or self.review_fn is None:
            return self._json(400, {"error": "a review needs a pane"})
        try:
            self._effect(asker, self.review_fn, request["pane"])
        except links.Refused as refusal:
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True})

    def _accounts(self, body, asker):
        request = self._body(body)
        if request is None:
            return self._json(400, {"error": "malformed body"})
        op = request.get("op")
        if op not in ACCOUNT_OPS or self.accounts_fn is None:
            return self._json(400, {"error": "unknown account op"})
        if op in ("switch", "rename") and not isinstance(request.get("account_id"), str):
            return self._json(400, {"error": f"{op} needs an account_id"})
        if op == "rename" and not isinstance(request.get("alias"), str):
            return self._json(400, {"error": "rename needs an alias"})
        try:
            result = self._effect(asker, self.accounts_fn, op, request, self._admission_check(asker))
        except (ValueError, accounts.KeychainError, accounts.SwitchRefused) as refusal:
            # A refusal the person can act on: nobody logged in, a locked
            # Keychain, a store the panel will not overwrite.
            return self._json(409, {"error": str(refusal)})
        return self._json(200, {"ok": True, "account": result})

    @staticmethod
    def _json(status, payload):
        return (status, "application/json", json.dumps(payload).encode())


HEARTBEAT_SECONDS = 4
#: How often the meter loop looks for due accounts. Each account still waits
#: its own poll interval; this only bounds how late a due reading starts.
ACCOUNT_TICK_SECONDS = 30
POLL_SECONDS = 2
#: How often the listening ports are read at most: lsof walks every
#: process's open files, 0.07 to 0.15 s of wall time measured on a busy Mac.
PORTS_READ_SECONDS = 5
#: How long after a Stop the ports are read again: a holder takes a moment
#: to close its socket once it has the signal.
STOP_READ_SECONDS = 1
#: How often the mirror is asked for a newer release.
RELEASE_CHECK_SECONDS = 24 * 60 * 60
#: How long a stopping daemon waits for its words to come off the tabs.
STOP_SECONDS = 2

#: The state the plugin hook writes, one variable per agent: Claude Code's,
#: Codex's, and omp's through its extension. Each is watched as well as read.
STATE_VARIABLES = ("user.claudeState", "user.codexState", "user.ompState")
#: A standing question, written beside the state for a session on another machine.
QUESTION_VARIABLE = "user.claudeQuestion"

#: Variables Bridge reads per session. `path` and `autoName` drive classify;
#: `jobName` is display only, and only on shell rows; `jobPid` and `tty` are
#: the process and terminal of an omp row read from its title alone; `tty` is
#: also every row's terminal outside tmux, which a script finds its pane by.
SESSION_VARIABLES = ("path", "autoName", "jobName", "jobPid", "tty", "name", "tmuxWindowPane",
                     *STATE_VARIABLES,
                     # Written by claude-status.
                     "user.claudeStatus",
                     QUESTION_VARIABLE)


#: How many frames may wait for one stream's reader. A frame is pushed when a rebuild changed the panel, at most
#: one each 2 s, and a heartbeat each 4 s, so a reader this far behind has read nothing for a minute or more;
#: at 40 KiB a frame, the most one stream holds is about 2.6 MiB.
STREAM_BACKLOG = 64


class StreamQueue(asyncio.Queue):
    """One stream's frames waiting for its reader, and the writer they go to."""

    def __init__(self, writer):
        super().__init__(maxsize=STREAM_BACKLOG)
        self.writer = writer


class Server:
    """The asyncio listener. A thin adapter over Sidebar.handle plus the one
    thing handle cannot express: a response that never ends (SSE, and the
    same frames over a WebSocket for the panel).
    """

    def __init__(self, sidebar, health_fn=lambda: True, restart_fn=lambda: None):
        self.sidebar = sidebar
        self.subscribers = set()
        #: Pane id -> recent shot names that may have landed, across conversation changes until the pane leaves AGENTS.
        self.typed_shots = {}
        #: Runs once a taken update has been answered; the process does not
        #: come back from it.
        self.restart_fn = restart_fn
        #: Whether the data behind a heartbeat is current. Late-bound the same
        #: way snapshot_fn is: Bridge needs the Server, so it cannot exist yet.
        self.health_fn = health_fn

    def broadcast(self, frame):
        """Queues `frame` for every stream. A stream whose reader is STREAM_BACKLOG frames behind is ended
        instead, and its connection dropped: a reader that stopped reading, such as a stopped gateway's, would
        otherwise hold every frame pushed from then on."""
        for queue in list(self.subscribers):
            try:
                queue.put_nowait(frame)
            except asyncio.QueueFull:
                print(f"sidebar: a stream fell {STREAM_BACKLOG} frames behind its reader and was ended", flush=True)
                self.subscribers.discard(queue)
                # Its write is waiting on a reader that reads nothing, so only the connection's end ends it.
                queue.writer.transport.abort()

    def end_stream(self, queue):
        """Ends one /live stream at once: it gets nothing more, not even what was queued and not yet written."""
        self.subscribers.discard(queue)
        while not queue.empty():
            queue.get_nowait()
        queue.put_nowait(None)

    async def _events(self, writer):
        queue = StreamQueue(writer)
        self.subscribers.add(queue)
        try:
            writer.write(b"HTTP/1.1 200 OK\r\n"
                         b"Content-Type: text/event-stream\r\n"
                         b"Cache-Control: no-store\r\n"
                         b"Connection: keep-alive\r\n\r\n")
            # Current state immediately, so a reconnecting page is never blank
            # while it waits for something to change.
            writer.write(sse_frame(self.sidebar.snapshot_fn()))
            # And whether it is current, rather than leave a stale reading
            # looking fresh until the first heartbeat. After the snapshot: the
            # page marks every snapshot fresh as it arrives.
            writer.write(heartbeat_frame(self.health_fn()))
            await writer.drain()
            print("sidebar: page connected", flush=True)
            while (frame := await queue.get()) is not None:
                writer.write(frame)
                await writer.drain()
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        finally:
            self.subscribers.discard(queue)

    async def _live(self, reader, writer, accept, extra_headers=b"", listen=None, queue=None):
        """The panel's stream: the frames _events writes, each as one text
        message. WebKit gives a host six HTTP connections, and an SSE stream
        held one for every window's panel; a WebSocket sits outside that pool.

        `listen(reader, writer, queue)` reads the other end and puts None on
        the queue to end the stream; _listen, the page's frames, unless given.
        `queue` is the caller's, when it must be able to end the stream itself.
        """
        if queue is None:
            queue = StreamQueue(writer)
        self.subscribers.add(queue)
        listening = asyncio.ensure_future((listen or self._listen)(reader, writer, queue))
        try:
            writer.write(b"HTTP/1.1 101 Switching Protocols\r\n"
                         b"Upgrade: websocket\r\n"
                         b"Connection: Upgrade\r\n"
                         b"Sec-WebSocket-Accept: " + accept + b"\r\n" + extra_headers + b"\r\n")
            writer.write(live_message(sse_frame(self.sidebar.snapshot_fn())))
            writer.write(live_message(heartbeat_frame(self.health_fn())))
            await writer.drain()
            print("sidebar: page connected", flush=True)
            while (frame := await queue.get()) is not None:
                writer.write(live_message(frame))
                await writer.drain()
            writer.write(live_message(b"", LIVE_CLOSE))
            await writer.drain()
        except (ConnectionResetError, BrokenPipeError, asyncio.CancelledError):
            pass
        finally:
            listening.cancel()
            self.subscribers.discard(queue)

    async def _listen(self, reader, writer, queue):
        """Answers the page's pings, and ends its stream at a close or the end
        of the connection, rather than at the next write that fails."""
        try:
            while True:
                opcode, payload = await read_live_frame(reader)
                if opcode == LIVE_CLOSE:
                    break
                if opcode == LIVE_PING:
                    # Undrained: a pong is never longer than the ping it answers.
                    writer.write(live_message(payload, LIVE_PONG))
        except (asyncio.IncompleteReadError, ConnectionResetError, ValueError):
            pass
        finally:
            self.end_stream(queue)

    async def _client(self, reader, writer):
        request = await read_request(reader)
        if isinstance(request, RequestClosed):
            writer.close()
            return
        if isinstance(request, RequestRefused):
            writer.write(request.response)
            await writer.drain()
            writer.close()
            return
        method, target, head, body = request.method, request.target, request.head, request.body
        hosts = []
        for line in head.decode("latin-1").split("\r\n")[1:]:
            name, separator, value = line.partition(":")
            if separator and name.lower() == "host":
                hosts.append(value.strip(" \t"))
        if hosts != [f"127.0.0.1:{self.port}"]:
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Type: text/plain; charset=utf-8\r\n"
                         b"Content-Length: 10\r\nConnection: close\r\n\r\nwrong host")
            await writer.drain()
            writer.close()
            return

        if urlsplit(target).path == "/events":
            if not self.sidebar.authorized(target):
                writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
                await writer.drain()
                writer.close()
                return
            await self._events(writer)
            writer.close()
            return

        if urlsplit(target).path == "/live":
            accept = live_accept(head)
            if not self.sidebar.authorized(target) or not live_origin_allowed(head):
                refusal = b"403 Forbidden"
            elif accept is None:
                refusal = b"400 Bad Request"
            else:
                await self._live(reader, writer, accept)
                writer.close()
                return
            writer.write(b"HTTP/1.1 " + refusal + b"\r\nContent-Length: 0\r\n\r\n")
            await writer.drain()
            writer.close()
            return

        await self.answer(method, target, body, writer, self.sidebar.handle, FROM_MAC)

    async def answer(self, method, target, body, writer, route, asker, headers=b"Cache-Control: no-store\r\n"):
        """Dispatch through the listener's admitted route, write its answer, then restart if requested."""
        path = urlsplit(target).path
        installing = None
        if method == "POST" and path == "/update":
            # Shielded: the install outlives a connection a Forget or a suspension cancels, and the restart
            # follows the install either way.
            installing = asyncio.ensure_future(asyncio.to_thread(route, method, target, body))
            try:
                status, content_type, payload = await asyncio.shield(installing)
            except asyncio.CancelledError:
                installing.add_done_callback(self._restart_if_installed)
                raise
        elif path in ("/accounts", "/update", "/context", "/github", "/past", "/stop-port", "/open-port", "/activity",
                      "/show-path", "/closed-windows/restore",
                      "/phone/tailscale", "/phone/networks/on",
                      "/phone/networks/off") or (method, path) in GATEWAY_ROUTES:
            # Account ops wait on the Keychain, Claude Code's locks and the
            # network, for seconds, an update on a pull and install.sh, a
            # context read on a fork of claude, a GitHub page and a port's
            # page and Tailscale's download page on `open`, a port's Stop on lsof
            # and ps, a cold activity report on every log of its window, the page's
            # phone routes on the gateway's answer, and a Restore on the loop's
            # window making and each new pane's shell; off the loop, the
            # heartbeat keeps going.
            status, content_type, payload = await asyncio.to_thread(
                route, method, target, body)
        elif (method, path) == ("POST", "/shot-reply") and isinstance(asker, FromGateway):
            status, content_type, payload = await self.sidebar.shot_reply(body)
        elif (method, path) == ("POST", "/type-photo") and isinstance(asker, FromGateway):
            # On the loop, under the lease's held tasks: the lease's end cancels the typing.
            status, content_type, payload = await self.sidebar.type_photo(body, asker)
        else:
            reply = route(method, target, body)
            # An answer's reply waits for its keys, typed on this loop (Sidebar._answered).
            status, content_type, payload = await reply if asyncio.iscoroutine(reply) else reply
        uninstall_job = self.sidebar.uninstall_job if path == "/uninstall" and status == 202 else None
        answered = False
        try:
            writer.write(f"HTTP/1.1 {status} OK\r\n"
                         f"Content-Type: {content_type}\r\n"
                         f"Content-Length: {len(payload)}\r\n".encode()
                         + headers + b"Connection: close\r\n\r\n" + payload)
            await writer.drain()
            answered = True
        finally:
            writer.close()
            if uninstall_job is not None and not answered:
                uninstall_job.output.close()
                self.sidebar.uninstall_job = None
            # A callback, so the answer is on the wire first: the page says "restarting" from it.
            if installing is not None:
                installing.add_done_callback(self._restart_if_installed)
        if uninstall_job is not None:
            await uninstall_job.start()

    async def serve_lease(self, request, reader, writer, asker):
        """One phone request the gateway forwarded, on its lease: routed as a phone's, answered as
        Server.answer answers, the lease kept open after the reply until every task held under it ends.

        The lease's end cancels every held task, the answer among them, so a request revoked before its reply
        gets none; an update that installed still restarts. Watched from the first turn, before the answer's
        task starts, so an end or a stray byte already read off the lease is seen before any route runs.

        Nothing more is read off the lease once its request is in: its end, or a byte the gateway never sends,
        is seen by peeking the asker's own descriptor when it turns readable, so a byte stays in the kernel,
        where every admission check's peek finds it too."""
        writer.transport.pause_reading()
        ending = asyncio.ensure_future(self._lease_end(reader, asker))
        loop = asyncio.get_running_loop()
        watched = asker.lease.fileno()

        def lease_readable():
            loop.remove_reader(watched)
            try:
                waiting = asker.lease.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
            except BlockingIOError:
                loop.add_reader(watched, lease_readable)
                return
            except OSError:
                waiting = b""
            Server._lease_over(waiting, asker)

        loop.add_reader(watched, lease_readable)
        route = lambda method, target, body: self.sidebar.route(method, target, body, asker)
        answering = asker.held.hold(asyncio.ensure_future(
            self.answer(request.method, request.target, request.body, LeaseReply(writer), route, asker)))
        try:
            await asker.held.drained()
        except asyncio.CancelledError:
            # Cancelled from outside, with work still held: it ends before the gateway hears the lease's end,
            # which it reads as that work having ended.
            asker.held.cancel_all()
            await asker.held.drained()
            raise
        finally:
            ending.cancel()
            loop.remove_reader(watched)
            # The asker's duplicate keeps the socket open past close(), so the gateway hears the end only
            # from the half close; write_eof sends it once the reply has left the buffer. A gateway whose
            # end is already closed has nothing left to hear it: the shutdown raises ENOTCONN.
            try:
                if not writer.is_closing():
                    writer.write_eof()
            except OSError:
                pass
            writer.close()
        if not answering.cancelled() and answering.exception() is not None:
            print(f"sidebar: lease answer failed: {answering.exception()!r}", flush=True)

    @staticmethod
    async def _lease_end(reader, asker):
        """What the reader already holds of the lease when its request has been read: its end, or a byte that
        came with the request."""
        try:
            stray = await reader.read(1)
        except ConnectionResetError:
            stray = b""
        Server._lease_over(stray, asker)

    @staticmethod
    def _lease_over(stray, asker):
        """The gateway's end of the lease came, as `stray` empty, or a byte did: what is held under the lease is
        cancelled. The gateway sends nothing after its request, so a byte is a protocol error that ends the
        lease too; the read side is shut, so no later peek can find the lease open."""
        if stray:
            # Recorded while the kernel still holds the byte, and only then taken off it: at no moment is the
            # byte in neither place, where a check on another thread would read the lease as open.
            asker.reader.strayed = True
            report_stray_lease_byte(stray)
            try:
                asker.lease.recv(65536, socket.MSG_DONTWAIT)
            except OSError:
                # Nothing waiting: the byte came with the request, and the reader already holds it.
                pass
            try:
                asker.lease.shutdown(socket.SHUT_RD)
            except OSError:
                # ENOTCONN: the gateway's end is closed, which a peek already reads as the end.
                pass
        asker.held.cancel_all()

    def _restart_if_installed(self, installing):
        """Restarts once the update's worker reports the install done, whether or not the connection that
        asked is still there: the new code is on disk."""
        if installing.cancelled():
            return
        error = installing.exception()
        if error is not None:
            self.sidebar.log_fn(f"update failed with no connection to answer: {error!r}")
        elif installing.result()[0] == 200:
            self.restart_fn()

    async def _heartbeat(self):
        while True:
            await asyncio.sleep(HEARTBEAT_SECONDS)
            self.broadcast(heartbeat_frame(self.health_fn()))

    async def start(self):
        """-> the OS-assigned port. Ephemeral is safe: re-registering the tool
        identifier with a new URL is proven to follow (spike, 2026-09-07).
        """
        self.listener = await asyncio.start_server(self._client, "127.0.0.1", 0, limit=REQUEST_HEAD_LIMIT)
        self.heartbeat_task = asyncio.ensure_future(self._heartbeat())
        self.port = self.listener.sockets[0].getsockname()[1]
        return self.port


class LeaseReply:
    """What Server.answer writes a lease's reply through. Its close() ends the reply, not the lease: the
    lease stays open until the tasks held under it end, since the gateway reads its close as "effects done"."""

    def __init__(self, writer):
        self._writer = writer

    def write(self, data):
        self._writer.write(data)

    async def drain(self):
        await self._writer.drain()

    def close(self):
        pass


def report_stray_lease_byte(stray):
    print(f"sidebar: lease protocol error, a byte after the request: {stray!r}", flush=True)


class PhoneOnFlag:
    """The daemon's own "the Mac said On": set by POST /settings before it answers, read by every
    FromGateway.admits(). The daemon owns this half of admission and the gateway owns who is admitted; the
    two meet at the read, and neither copies the other, so Off holds against a gateway that stopped.

    Written on the loop. Writing Off runs every function given to `when_off` before the write returns, so
    whatever must stop with the Mac's Off has stopped by the time the Off is answered."""

    def __init__(self, value):
        self._value = value
        self._off_fns = []

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, on):
        self._value = on
        if not on:
            for off_fn in self._off_fns:
                off_fn()

    def when_off(self, off_fn):
        self._off_fns.append(off_fn)


class HeldTasks:
    """The tasks dispatched under one lease, its answer among them. The lease's end cancels them all; the
    lease closes once its reply is written and none is left."""

    def __init__(self):
        self._tasks = set()

    def hold(self, task):
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    def cancel_all(self):
        for task in list(self._tasks):
            task.cancel()

    async def drained(self):
        while self._tasks:
            await asyncio.wait(set(self._tasks))


class LeaseReader(asyncio.StreamReader):
    """A daemon.sock connection's reader. `seal` marks the end of a lease's request: the gateway sends nothing
    after it, and a byte that arrives anyway is recorded here before it can be read, and stays recorded, so
    admission can refuse it once it is out of the kernel's buffer, where the peek can no longer see it. A byte
    already buffered at the seal needs no record: the lease's watcher reads it before any route can run."""

    def __init__(self, limit, loop):
        super().__init__(limit=limit, loop=loop)
        self._sealed = False
        self.strayed = False

    def seal(self):
        """The request has been read."""
        self._sealed = True

    def feed_data(self, data):
        if self._sealed:
            self.strayed = True
        super().feed_data(data)


class StrayLeaseByte(AssertionError):
    """A byte on a lease after its request, which a gateway never sends."""

    def __init__(self, waiting):
        super().__init__(f"the lease carried bytes after its request: {waiting!r}")
        self.waiting = waiting


@dataclass(frozen=True)
class FromGateway:
    """The asker of a phone request the gateway forwarded on a lease; only LeaseListener builds one, so no
    loopback caller can.

    `lease` is a socket made from os.dup() of the lease's descriptor. Nothing calls close() on it: every
    AdmissionCheck a worker thread holds keeps this asker, and so the socket, referenced, so its descriptor's
    number cannot be reused under a check that can still peek it; CPython closes it on the last reference."""
    lease: socket.socket
    held: HeldTasks
    phone_on: PhoneOnFlag
    reader: LeaseReader
    pairing_id: str | None = None

    def admits(self):
        """The Mac says On, and the gateway still holds the lease open. One non-blocking peek, from any
        thread, with no loop turn: nothing waiting means open, end of stream means revoked or the gateway
        gone. The gateway sends nothing after a request, so a byte is a bug in it: raised while the kernel
        holds it, and refused once the loop has moved it into the reader, which is read after the peek so
        that a byte moved between the two is seen."""
        if not self.phone_on.value:
            return False
        try:
            waiting = self.lease.recv(1, socket.MSG_PEEK | socket.MSG_DONTWAIT)
        except BlockingIOError:
            return not self.reader.strayed
        except OSError as error:
            print(f"sidebar: lease unreadable, not admitted: {errno.errorcode.get(error.errno, error.errno)} {error}",
                  flush=True)
            return False
        if waiting == b"":
            return False
        raise StrayLeaseByte(waiting)

    def dispatch(self, coro):
        return self.held.hold(asyncio.ensure_future(coro))


@dataclass(frozen=True)
class LinkListening:
    pass


@dataclass(frozen=True)
class LinkHeld:
    """Another panel holds daemon.lock, and serves phones."""


#: The longest presence message, its newline included. A message is a version, three numbers and a label of at
#: most 80 characters, which even with every character JSON-escaped stays well under it.
PRESENCE_LINE_LIMIT = 4096


@dataclass(frozen=True)
class PresenceState:
    """What the gateway says of itself and its row: its version, its protocol, the row's revision and the
    pending pairing request (its label and number, never the window's code), or None."""
    version: str
    protocol: int
    rev: int
    pending: dict | None


@dataclass(frozen=True)
class PresenceSkew:
    """A gateway that speaks another protocol: of its message only the version and the protocol are read."""
    version: str
    protocol: int


def parse_presence(line):
    """One presence message -> PresenceState, or PresenceSkew when it is of another protocol; ValueError
    naming what is wrong with it."""
    try:
        message = json.loads(line)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"not JSON: {error}") from None
    if not isinstance(message, dict):
        raise ValueError(f"not an object: {message!r}")
    protocol = message.get("protocol")
    if not isinstance(protocol, int) or isinstance(protocol, bool):
        raise ValueError(f"protocol is {protocol!r}")
    version = message.get("version")
    if not isinstance(version, str):
        raise ValueError(f"version is {version!r}")
    if protocol != phone_link.PROTOCOL:
        return PresenceSkew(version, protocol)
    if set(message) != {"version", "protocol", "rev", "pending"}:
        raise ValueError(f"keys are {sorted(message)}")
    rev, pending = message["rev"], message["pending"]
    if not isinstance(rev, int) or isinstance(rev, bool) or rev < 0:
        raise ValueError(f"rev is {rev!r}")
    if pending is not None and not (isinstance(pending, dict) and set(pending) == {"label", "number"}
                                    and all(isinstance(value, str) for value in pending.values())):
        raise ValueError("pending is not exactly a label and a number")
    return PresenceState(version, protocol, rev, pending)


class Presence:
    """The gateway's one long-lived connection to daemon.sock: newline-delimited JSON, one message on connect
    and one on every change of its row."""

    def __init__(self, changed_fn, log_fn):
        #: () -> None: on the connect, every message and the end.
        self.changed = changed_fn
        self.log = log_fn
        self._current = None
        #: The connection whose messages current() holds.
        self._writer = None

    def current(self):
        """-> the gateway's last message; None while no gateway is present."""
        return self._current

    async def serve(self, reader, writer):
        """Reads the gateway's messages until the connection ends or one breaks the protocol, which ends it.
        A second connection replaces the first: a restarted gateway can connect before the old one's end is
        read."""
        if self._writer is not None:
            self.log("link: a second presence connection replaces the first")
            self._writer.close()
        self._writer = writer
        self._current = None
        self.changed()
        try:
            while True:
                try:
                    line = await reader.readuntil(b"\n")
                    if len(line) > PRESENCE_LINE_LIMIT:
                        raise ValueError(f"a message longer than {PRESENCE_LINE_LIMIT} bytes")
                    state = parse_presence(line)
                except asyncio.IncompleteReadError as end:
                    if end.partial:
                        self.log(f"link: presence protocol error, it ended inside a message: {end.partial[:80]!r}")
                    return
                except asyncio.LimitOverrunError:
                    self.log(f"link: presence protocol error, a message longer than {PRESENCE_LINE_LIMIT} bytes; "
                             f"the connection ends")
                    return
                except ConnectionResetError:
                    return
                except ValueError as error:
                    self.log(f"link: presence protocol error, {error}; the connection ends")
                    return
                if self._writer is not writer:
                    return
                if isinstance(state, PresenceSkew) and not isinstance(self._current, PresenceSkew):
                    self.log(f"link: the gateway {state.version} speaks protocol {state.protocol}, "
                             f"this daemon {phone_link.PROTOCOL}")
                self._current = state
                self.changed()
        finally:
            writer.close()
            if self._writer is writer:
                self._writer = None
                self._current = None
                self.changed()


@dataclass(frozen=True)
class GatewayPidUnasked:
    """launchd has not been asked for the gateway's pid since the listener started."""


LINK_RETRY_SECONDS = 1


class LeaseListener:
    """daemon.sock: everything accepted on it is the gateway. GET /presence is its presence connection, GET
    /live a phone's stream, anything else one forwarded phone request on a lease of its own. The same request
    caps and deadlines as loopback; no token, Host or Origin, which guard against browsers, and no browser can
    open a Unix socket. The folder's mode, the peer's user id and the peer's pid, which must be the one launchd
    names for the gateway's job, stand in for them."""

    def __init__(self, server, presence, phone_on, log_fn, gateway_pid, folder=phone_link.LINK_DIR, uid=os.getuid()):
        self.server = server
        self.presence = presence
        self.phone_on = phone_on
        self.log = log_fn
        #: async () -> int | None: the pid launchd names for the gateway's job, None when it names none.
        self.gateway_pid = gateway_pid
        #: That answer as the last presence connection read it, which a lease's peer must have: a gateway launchd
        #: started again connects its presence first, under its new pid.
        self.gateway_answer = GatewayPidUnasked()
        self.folder = folder
        #: The user id every peer must have: this process's own.
        self.uid = uid
        self.listener = None
        self.lock = None
        self.held = False
        self._retry = None
        #: The queue of every /live stream open on a lease, which the Mac's Off ends.
        self.live_streams = set()
        phone_on.when_off(self._end_live_streams)

    def _end_live_streams(self):
        for queue in list(self.live_streams):
            self.server.end_stream(queue)

    async def start(self, on_listening=None):
        """-> LinkListening, or LinkHeld while another panel holds daemon.lock. While held, bind and remove
        nothing and retry once a second. Call on_listening once when serving, immediately or after takeover.
        Raises phone_link.LinkRefused when the folder is not this user's alone at startup."""
        folder = phone_link.checked_link_dir(self.folder)
        lock = phone_link.take_binder_lock(folder / phone_link.DAEMON_LOCK.name)
        if isinstance(lock, phone_link.BinderLockHeld):
            self.held = True
            self.log(f"link: {phone_link.DAEMON_LOCK.name} is held by another panel; phones are served there")
            self._retry = asyncio.create_task(self._take_over(on_listening))
            return LinkHeld()
        await self._bind(folder, lock)
        if on_listening is not None:
            on_listening()
        return LinkListening()

    async def _take_over(self, on_listening):
        """Only contention is transient. Log the operation that ended this background task on any failure."""
        operation = "retrying daemon.lock"
        try:
            while True:
                await asyncio.sleep(LINK_RETRY_SECONDS)
                folder = phone_link.checked_link_dir(self.folder)
                lock = phone_link.take_binder_lock(folder / phone_link.DAEMON_LOCK.name)
                if not isinstance(lock, phone_link.BinderLockHeld):
                    break
            operation = "taking over daemon.sock"
            await self._bind(folder, lock)
            self.held = False
            self.log("link: daemon.lock taken after another panel let it go; serving phones")
            if on_listening is not None:
                operation = "announcing daemon.sock"
                on_listening()
        except Exception as error:
            self.log(f"link: {operation} failed: {error}")

    async def _bind(self, folder, lock):
        self.lock = lock
        path = folder / phone_link.DAEMON_SOCK.name
        try:
            path.unlink(missing_ok=True)
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                sock.bind(str(path))
                loop = asyncio.get_running_loop()
                self.listener = await loop.create_unix_server(
                    lambda: asyncio.StreamReaderProtocol(LeaseReader(REQUEST_HEAD_LIMIT, loop), self._client, loop=loop),
                    sock=sock)
            except BaseException:
                sock.close()
                raise
        except BaseException:
            self.lock = None
            lock.release()
            raise

    async def stop(self):
        """End any lock retry first. Stop accepting, remove daemon.sock while the lock still says it is this
        daemon's, then let the lock go. Connections already accepted run on."""
        if self._retry is not None:
            self._retry.cancel()
            try:
                await self._retry
            except asyncio.CancelledError:
                pass
            self._retry = None
        if self.listener is not None:
            self.listener.close()
            await self.listener.wait_closed()
            (self.folder / phone_link.DAEMON_SOCK.name).unlink(missing_ok=True)
            self.listener = None
        if self.lock is not None:
            self.lock.release()
            self.lock = None

    async def _client(self, reader, writer):
        uid = phone_link.peer_uid(writer.get_extra_info("socket"))
        if uid != self.uid:
            self.log(f"link: refused a peer of uid {uid}")
            writer.close()
            return
        try:
            pid = phone_link.peer_pid(writer.get_extra_info("socket"))
        except OSError as error:
            if error.errno != errno.ENOTCONN:
                raise
            # The peer closed before it was served: the kernel keeps its user id but no longer answers its pid,
            # and there is no one left to answer.
            writer.close()
            return
        request = await read_request(reader)
        if isinstance(request, RequestClosed):
            writer.close()
            return
        opens_presence = not isinstance(request, RequestRefused) and urlsplit(request.target).path == "/presence"
        if opens_presence or isinstance(self.gateway_answer, GatewayPidUnasked):
            self.gateway_answer = await self.gateway_pid()
        if pid != self.gateway_answer:
            self.log(f"link: refused a peer of pid {pid}: launchd names no pid for the gateway's job"
                     if self.gateway_answer is None else
                     f"link: refused a peer of pid {pid}, not the gateway's pid {self.gateway_answer}")
            writer.close()
            return
        if isinstance(request, RequestRefused):
            await self._end_with(writer, request.response)
            return
        if opens_presence:
            await self.presence.serve(reader, writer)
            return
        present = self.presence.current()
        if not isinstance(present, PresenceState):
            # Neither end can vouch for what the other means by a request until the protocols agree, and they
            # agree only once the gateway has said its own: its first presence message comes before any lease.
            await self._refuse(writer, "the phone gateway speaks another protocol"
                               if isinstance(present, PresenceSkew) else "no gateway presence has said its protocol")
            return
        lease = socket.socket(fileno=os.dup(writer.get_extra_info("socket").fileno()))
        target = urlsplit(request.target)
        pairings = parse_qs(target.query).get("pairing", []) if target.path in ("/type-photo", "/notice-answer") else []
        pairing = pairings[0] if len(pairings) == 1 else None
        asker = FromGateway(lease, HeldTasks(), self.phone_on, reader, pairing)
        try:
            admitted = asker.admits()
        except StrayLeaseByte as stray:
            report_stray_lease_byte(stray.waiting)
            writer.close()
            return
        if not admitted:
            await self._refuse(writer, "phone access changed")
            return
        # After that check: a byte read along with the request is the lease watcher's to report, with no 503.
        reader.seal()
        if target.path == "/live":
            accept = live_accept(request.head)
            if accept is None:
                await self._end_with(writer, b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\n\r\n")
                return
            await self._live_lease(reader, writer, accept)
            writer.close()
            return
        await self.server.serve_lease(request, reader, writer, asker)

    async def _live_lease(self, reader, writer, accept):
        """A phone's /live stream on this lease. Its queue is known here before the stream's first write, and
        no turn of the loop passes between the admission above and that, so the Mac's Off finds every stream."""
        queue = StreamQueue(writer)
        self.live_streams.add(queue)
        try:
            await self.server._live(reader, writer, accept, listen=self._live_end, queue=queue)
        finally:
            self.live_streams.discard(queue)

    @staticmethod
    async def _end_with(writer, response):
        """Writes `response` and ends the connection; a gateway already gone has nothing left to hear it, and
        the wait collects the error its going left on the connection, which nothing else would."""
        writer.write(response)
        try:
            await writer.drain()
        except (ConnectionResetError, BrokenPipeError):
            pass
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionResetError, BrokenPipeError):
            pass

    async def _refuse(self, writer, error):
        """Answers a lease 503 with `error`, before any route runs, and ends it."""
        refusal = json.dumps({"error": error}).encode()
        await self._end_with(writer, status_line(503) + b"Content-Type: application/json\r\n"
                             + f"Content-Length: {len(refusal)}\r\nConnection: close\r\n\r\n".encode() + refusal)

    async def _live_end(self, reader, writer, queue):
        """A phone's /live on a lease ends at the lease's end. The gateway answers the phone's pings and its
        close itself and relays nothing after the head, so any byte is a protocol error that ends it too."""
        try:
            stray = await reader.read(1)
            if stray:
                self.log(f"link: live lease protocol error, a byte after its head: {stray!r}")
        except ConnectionResetError:
            pass
        finally:
            self.server.end_stream(queue)


class RowStatus(str, Enum):
    """The statuses of the Settings row only the daemon can make, since no gateway is there to say them; the
    value is the wire string."""
    GATEWAY_UNREACHABLE = "gateway_unreachable"
    GATEWAY_MISMATCH = "gateway_mismatch"
    LINK_HELD = "link_held"


#: What a route the daemon cannot forward answers, when it is not the row.
PROXY_REFUSALS = {RowStatus.GATEWAY_UNREACHABLE: "the phone gateway is unreachable",
                  RowStatus.GATEWAY_MISMATCH: "the phone gateway speaks another protocol",
                  RowStatus.LINK_HELD: "another panel serves phones"}
#: How long one exchange with the gateway may take in all: it answers from memory, but for Turn on, which reads the
#: local network first (milliseconds; at most phone_network.READ_SECONDS, past which the gateway's 409 names the slow
#: read, and nothing is saved).
PROXY_SECONDS = 5
#: The longest reply body the daemon relays: a row is a few KiB with its QR, and this leaves room for many phones.
PROXY_REPLY_LIMIT = 262144


@dataclass(frozen=True)
class Reply:
    status: int
    content_type: str
    body: bytes


@dataclass(frozen=True)
class GatewayUnanswered:
    """The gateway gave no usable reply; `reason` is the log's line."""
    reason: str


def parse_gateway_head(head):
    """A reply's head, without its blank line -> (status, content type, length), or GatewayUnanswered. The
    gateway's bytes are untrusted and its status and type reach the page's own reply head, so each is held to
    what that head can carry."""
    status_text, *field_lines = head.decode("latin-1").split("\r\n")
    if any("\r" in line or "\n" in line for line in (status_text, *field_lines)):
        return GatewayUnanswered("a bare CR or LF in the reply's head")
    parts = status_text.split(" ", 2)
    if len(parts) < 2 or not parts[0].startswith("HTTP/1.") or not re.fullmatch(r"[0-9]{3}", parts[1]):
        return GatewayUnanswered(f"not an HTTP reply: {status_text[:80]!r}")
    status = int(parts[1])
    if not 200 <= status <= 599:
        return GatewayUnanswered(f"a status of {status}")
    fields = {}
    for line in field_lines:
        name, _, value = line.partition(":")
        fields.setdefault(name.strip().lower(), []).append(value.strip())
    for name in ("content-type", "content-length"):
        if len(fields.get(name, [])) != 1:
            return GatewayUnanswered(f"{len(fields.get(name, []))} {name} headers in the reply")
    length = fields["content-length"][0]
    # By its digits first: int() refuses more than 4300 of them on Python 3.10.7 and later.
    if not (length.isascii() and length.isdigit()) or len(length.lstrip("0")) > len(str(PROXY_REPLY_LIMIT)):
        return GatewayUnanswered(f"a Content-Length of {length[:80]!r}")
    content_type = fields["content-type"][0]
    if not all(" " <= character <= "~" for character in content_type):
        return GatewayUnanswered(f"a Content-Type of {content_type[:80]!r}")
    return status, content_type, int(length)


class GatewayProxy:
    """What the page's /phone routes and POST /settings call: gateway.sock, from a worker thread, within a
    deadline. When no gateway can answer, the daemon answers for it."""

    def __init__(self, presence, listener, log_fn, folder=phone_link.LINK_DIR, seconds=PROXY_SECONDS):
        self.presence = presence
        self.listener = listener
        self.log = log_fn
        self.folder = folder
        self.seconds = seconds

    def forward(self, method, path, body):
        """One request of the page -> the gateway's Reply, or the daemon's own."""
        assert path.startswith("/") and "?" not in path, f"forward takes a path, never a target with its token: {path!r}"
        standing = self._standing()
        if standing is not None:
            return self._own_answer(method, path, standing)
        answered = self._exchange(method, path, body)
        if isinstance(answered, Reply):
            return answered
        self.log(f"link: no answer from the gateway to {method} {path}: {answered.reason}")
        return self._own_answer(method, path, RowStatus.GATEWAY_UNREACHABLE)

    def say(self, word):
        """Says "switch" (the setting changed) or "hello" (this daemon started) to the gateway from a thread of
        its own, and waits for nothing: the caller is on the loop, and the gateway may take the whole deadline.
        An unheard word is logged; the gateway reads the setting again at its next start, switch or hello."""
        said, failure = {"switch": (self.switch, "did not hear that the setting changed"),
                         "hello": (self.hello, "did not hear this daemon start")}[word]

        def tell():
            answered = said()
            if isinstance(answered, GatewayUnanswered):
                self.log(f"link: the gateway {failure}: {answered.reason}")

        threading.Thread(target=tell, name=f"gateway-{word}", daemon=True).start()

    def hello(self):
        """Tells the gateway this daemon started; it reads the settings file again. -> its Reply, or
        GatewayUnanswered."""
        answered = self._exchange("GET", "/hello", b"")
        if isinstance(answered, Reply) and answered.status != 200:
            return GatewayUnanswered(f"/hello answered {answered.status}")
        return answered

    def switch(self):
        """Tells the gateway the setting changed; it reads the settings file itself. -> its Reply, or
        GatewayUnanswered, which the caller logs: a lost switch heals on the gateway's next read of the file."""
        answered = self._exchange("POST", "/switch", b"")
        if isinstance(answered, Reply) and answered.status != 200:
            return GatewayUnanswered(f"/switch answered {answered.status}")
        return answered

    def _standing(self):
        """-> the status that says no request can be forwarded now, or None."""
        if self.listener.held:
            return RowStatus.LINK_HELD
        present = self.presence.current()
        if present is None:
            return RowStatus.GATEWAY_UNREACHABLE
        return RowStatus.GATEWAY_MISMATCH if isinstance(present, PresenceSkew) else None

    def post_notice(self, payload):
        if self._standing() is not None:
            return None
        reply = self._exchange("POST", "/notice", json.dumps(payload).encode())
        return reply if isinstance(reply, Reply) else None

    def _exchange(self, method, path, body):
        """-> the gateway's Reply, or GatewayUnanswered saying why there is none."""
        try:
            seconds = 40 if path == "/notice" else self.seconds
            return self._ask(method, path, body, seconds)
        except phone_link.LinkRefused as refusal:
            return GatewayUnanswered(str(refusal))
        except TimeoutError:
            return GatewayUnanswered(f"no answer within {seconds} s")
        except OSError as error:
            return GatewayUnanswered(str(error))

    def _ask(self, method, path, body, seconds):
        deadline = time.monotonic() + seconds

        def set_remaining():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            sock.settimeout(remaining)

        def more():
            set_remaining()
            return sock.recv(65536)

        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
            set_remaining()
            sock.connect(str(phone_link.checked_link_dir(self.folder) / phone_link.GATEWAY_SOCK.name))
            set_remaining()
            sock.sendall(f"{method} {path} HTTP/1.1\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
                         + body)
            received = b""
            while b"\r\n\r\n" not in received and len(received) <= REQUEST_HEAD_LIMIT:
                chunk = more()
                if not chunk:
                    return GatewayUnanswered("the connection ended inside the reply's head")
                received += chunk
            head, _, rest = received.partition(b"\r\n\r\n")
            if len(head) > REQUEST_HEAD_LIMIT:
                return GatewayUnanswered(f"a reply head over {REQUEST_HEAD_LIMIT} bytes")
            parsed = parse_gateway_head(head)
            if isinstance(parsed, GatewayUnanswered):
                return parsed
            status, content_type, length = parsed
            if length > PROXY_REPLY_LIMIT:
                return GatewayUnanswered(f"a reply of {length} bytes, over the limit of {PROXY_REPLY_LIMIT}")
            while len(rest) < length:
                chunk = more()
                if not chunk:
                    return GatewayUnanswered(f"the connection ended {length - len(rest)} bytes short of the reply")
                rest += chunk
            return Reply(status, content_type, rest[:length])

    @staticmethod
    def _own_answer(method, path, status):
        """GET /phone -> the row saying `status`, in the shape of PhoneSwitch.row(); anything else -> 503."""
        if (method, path) == ("GET", "/phone"):
            row = {"status": status.value, "detail": None, "window": None, "ended": None, "phones": [], "network": None}
            return Reply(200, "application/json", json.dumps(row).encode())
        return Reply(503, "application/json", json.dumps({"error": PROXY_REFUSALS[status]}).encode())


#: The phone gateway's LaunchAgent label when AGENTS_SIDEBAR_GATEWAY_LABEL names none, as install.sh names it.
GATEWAY_LABEL = "com.hexul.agents-sidebar.gateway"
#: The system's launchctl, never a shim on PATH.
LAUNCHCTL = "/bin/launchctl"
#: How long launchctl print may take before the daemon kills it and admits no gateway.
LAUNCHCTL_SECONDS = 5


async def launchd_job_pid(target, log_fn, launchctl=LAUNCHCTL, seconds=LAUNCHCTL_SECONDS):
    """-> the pid launchd names for the job `target` (gui/<uid>/<label>), read from `launchctl print` as install.sh
    reads it. None, its reason logged, when the print names no pid or more than one, exits non-zero, or takes
    longer than `seconds`, which kills it."""
    printing = await asyncio.create_subprocess_exec(launchctl, "print", target, stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        printed, err = await asyncio.wait_for(printing.communicate(), seconds)
    except asyncio.TimeoutError:
        printing.kill()
        await printing.wait()
        log_fn(f"link: {launchctl} print {target} took over {seconds} s")
        return None
    if printing.returncode:
        log_fn(f"link: {launchctl} print {target} exited {printing.returncode}: "
               f"{' '.join(err.decode(errors='replace').split())[:200]}")
        return None
    found = re.findall(r"^\s*pid = (\d+)$", printed.decode(errors="replace"), re.M)
    if len(found) != 1:
        log_fn(f"link: {launchctl} print {target} named {len(found)} pids")
        return None
    return int(found[0])


async def start_phone_link(server, changed_fn, log_fn, gateway_pid, folder=phone_link.LINK_DIR):
    """The daemon's end of the phone link: daemon.sock listening for the gateway's leases and presence, the
    page's phone routes forwarded to gateway.sock, and a nonblocking hello to the gateway once listening,
    whether at startup or after another panel releases daemon.lock.
    `changed_fn` runs on each presence connect, message and end; `gateway_pid` is LeaseListener's. -> the
    LeaseListener, which has bound nothing when another panel holds the link or the folder is not this user's alone."""
    presence = Presence(changed_fn, log_fn)
    listener = LeaseListener(server, presence, server.sidebar.phone_on, log_fn, gateway_pid, folder=folder)
    server.sidebar.phone_proxy = GatewayProxy(presence, listener, log_fn, folder=folder)
    try:
        await listener.start(on_listening=lambda: server.sidebar.phone_proxy.say("hello"))
    except phone_link.LinkRefused as refusal:
        log_fn(f"link: not started, so no phone is served: {refusal}")
        return listener
    return listener


@dataclass
class PhotoSubmit:
    """Only the mod's checked Enter can submit a phone photo."""
    asker: object

    def admits(self):
        return self.asker.admits()


@dataclass
class PhotoSendNotSent:
    reason: str
    at: float


@dataclass
class PendingPhotoSend:
    """A joined prompt needs every contributing phone's permission at every stroke."""
    pairing: str | None
    conversation: str | None
    words: str = ""
    leases: list = field(default_factory=list)
    photos: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)
    # A turn can start after a stroke but before the checked Enter.
    in_prompt: bool = False
    other_photo_ns: int | None = None

    def join(self, words, asker):
        self.words = " ".join(filter(None, (self.words, words)))
        # One open lease per contributing pairing leaves room for its other requests.
        if isinstance(asker, FromGateway) and asker.pairing_id and any(
                getattr(owner, "pairing_id", None) == asker.pairing_id for owner, _ in self.leases):
            return
        # A future keeps the daemon end of this request open after its reply.
        # Revocation cancels it and shuts the gateway end before the next key.
        held = asker.held.hold(asyncio.get_running_loop().create_future()) if isinstance(asker, FromGateway) else None
        self.leases.append((asker, held))

    def admits(self):
        return all((held is None or not held.done()) and asker.admits() for asker, held in self.leases)

    def release(self):
        for _, held in self.leases:
            if held is not None and not held.done():
                held.set_result(None)


class Bridge:
    """The only part that needs a live iTerm2. Deliberately without logic:
    read sessions, hand them to snapshot, push if the result changed.

    It polls rather than registering a VariableMonitor per session per
    variable. Per-session monitors would need teardown as sessions come and
    go, and a lifecycle bug there shows stale rows -- the exact failure this
    sidebar is built to avoid. Three watches that span every session make
    the common changes instant: LayoutChangeMonitor for window and tab churn,
    one all-sessions VariableMonitor per hook state variable, and the
    directory where a hook without a terminal files its state. The interval
    only bounds cwd and title drift, and whatever a watch that stopped misses.
    """

    def __init__(self, connection, server, meters=None):
        self.connection = connection
        self.server = server
        self.meters = meters
        self.app = None
        self.window_focus = {}
        self.hotkey_lock = asyncio.Lock()
        self.latest = {"groups": []}
        #: The default profile's font, read once at start: a profile edited
        #: later shows after the daemon restarts.
        self.terminal_font = None
        #: The front session's background, read each rebuild while the panel
        #: follows it; None when the last read failed.
        self.terminal_background = None
        #: The last failure to read it that was logged, so each kind is said once.
        self._background_failure = None
        self._last_pushed = None
        #: The last complete frame, used for phone and focus changes while a rebuild is under way.
        self._complete = None
        #: Whether latest holds a list a rebuild has not finished; a rebuild that raised leaves it so.
        self._frame_under_way = False
        #: When a rebuild last completed. None until the first one lands, so a
        #: daemon that has never reached iTerm2 reports unfresh rather than
        #: publishing its empty starting list as though it were an answer.
        self.last_ok = None
        #: When each model family was last in use, for held_models.
        self.models_seen = {}
        #: Set once a rebuild has run every step; start_serving waits on it.
        self.read_once = asyncio.Event()
        self._rebuilding = False
        self._rebuild_again = False
        #: (pid, kind) -> when that session last read heavy, for hold_heavy.
        self._heavy_seen = {}
        self.disk = disk_use.Disk()
        #: tmux connections that did not answer, by when they were last asked:
        #: each is said once and asked again only after TMUX_RETRY_SECONDS.
        self._tmux_unread = {}
        #: A tmux socket here a connection under this machine's name names -> (the pid of the server that
        #: answered there or None, when it was asked).
        self._tmux_answers = {}
        #: The hook session ids that have a card, which the state sweep spares.
        self.live_sessions = set()
        #: The History Sessions tab's rows as last read; a reopen is checked against them.
        self.past = []
        #: The last listener reading, (pid, port) -> what lsof listed then, as
        #: ports.by_card reads it; None when the last try failed or none was
        #: made yet, so no card shows a port the daemon cannot vouch for.
        self.listening = None
        #: When a reading was last tried (time.monotonic()); None makes the
        #: next rebuild try one.
        self.listening_at = None
        #: (pid, when it began) -> the agent its environment names, for the
        #: listeners outside every card's tree: each process is asked once.
        self.inherited = {}
        #: The reading's failure the log last said, so each is said once.
        self._listening_failure = None
        #: The cards' listeners as the last rebuild placed them, by (pid, port,
        #: started_at); a Stop and an Open are checked against them.
        self.ports = {}
        #: The listeners sent SIGTERM since the reading; another Stop of one
        #: waits for the next reading.
        self.stopped = set()
        #: The daemon's loop, set by main: a Stop runs on a request's thread
        #: and asks the loop to read the ports again.
        self.loop = None
        #: Each log's figures as the activity report last read them, and the
        #: lock that runs one report at a time over them. None until the first
        #: read of this daemon's life loads what the last one kept.
        self.activity_cache = None
        self.activity_lock = threading.Lock()
        self.trips = ReturnTrips()
        #: The rows of the last rebuild, which a resume and a context read
        #: re-check against.
        self.rows = []
        #: layout.json as last written, and the closed windows offered (a layout.Layout) or None. main()
        #: sets the offer at start; Restore and Dismiss take it.
        self.layout_keeper = layout.Keeper(Path(STATUS_DIR) / layout.LAYOUT_FILE, write_private)
        self.offer = None
        #: The last failure to read the layout that was logged, so each is said once.
        self._layout_failure = None
        #: The lines said of tabs saved without their minimized panes, so each is said once.
        self._minimized_said = set()
        #: Closed windows the start found but could not file as the offer (a layout.Layout), or None; the line
        #: that said why last, so each failure is said once.
        self.unfiled = None
        self._unfiled_said = None
        #: Held while the offer file and self.offer change: a Dismiss takes it from a server thread, a Restore and
        #: the filing of unfiled windows on the loop.
        self.offer_lock = threading.Lock()
        #: The layout read under way, if any.
        self._layout_task = None
        #: Session id -> (state, turn began, last rest) for agents that publish no clocks.
        self.clocks = {}
        #: Folder -> (when read, the day it was read for, its commit_days), for read_commits.
        self.commits = {}
        #: Folder -> (when read, its commands as the frame carries them), for read_project_commands.
        self.project_commands = {}
        #: How often each command was typed in each folder, read from Claude Code's prompt history, by which a card's
        #: commands are ordered; and the last failure to read it that was logged, so each is said once.
        self.command_use = command_use.CommandUse()
        self._command_use_failure = None
        self.context_reads = context_usage.Reads()
        #: The open links between cards: one session handing its result to another.
        self.links = links.Book()
        #: Pane and conversation pairs that passed both camera checks on the last rebuild.
        self.shot_ready_rows = set()
        #: The partnerships between Claude cards, and the tasks between them.
        self.partners = partners.Partners()
        for line in self.partners.load(time.time()) + self.partners.restart(time.time()):
            self.log(line)
        #: The state-file faults already logged, so each is said once.
        self.remote_faults = remote.Faults()
        #: Session id -> (when a resume was typed into it, the job it was typed
        #: at), until its agent reports; see still_resuming.
        self.resuming = {}
        #: session id -> the question last answered from its card.
        self.answered = {}
        if isinstance(server, Server):
            server.sidebar.answered_fn = lambda session_id: self.answered.get(session_id)
        #: Answers a waiting question with the option its agent recommended, in the owner's place.
        self.duty = taskmaster_duty.Duty(
            record=NOTIFIER_APP.parent / "taskmaster.jsonl", hook_state=HOOK_STATE_DIR, links_root=self.links.root,
            settings=load_settings, away=lambda: self.mac_presence.away(),
            standing=lambda pane: standing_question(find_row(self.latest, pane)), act=self.act,
            changed=lambda: asyncio.ensure_future(self.rebuild_or_report()),
            show=lambda said: self._set_on_frame(taskmaster=said), log=self.log)
        #: Session -> time Ctrl+S went out, at the hook's turn_started resolution.
        self.stashed = {}
        #: session id -> the lock that its card's answers, prompts, keys sent and phone photos take, so they type one at a
        #: time (answer_from_card).
        self.answer_locks = {}
        self.photo_locks = {}
        self.photo_sends = {}
        self.photo_send_tasks = {}
        #: The sessions whose prompt box may hold the text of a prompt or keys cut off before their Enter
        #: (type_into_box), each until the next prompt there is refused for it (left_hold) or a prompt goes in.
        self.cut_off = set()
        self.notifier_missing_said = False
        #: The mirror release newer than this checkout, or None; set by watch_releases.
        self.update = None
        #: This checkout's GitHub repository page, or None; set by watch_releases.
        self.repository = None
        self.notices = Notices()
        #: Decides each alert from successive rebuilds.
        self.watch = alerts.Watch()
        self.mac_presence = mac_presence.Presence(self.log)
        self.presence_read = None
        self.phone_posts = set()
        #: The sessions whose turn ended while you were looking elsewhere.
        self.unseen = alerts.Unseen()
        #: Puts Done into those sessions' panes and takes it back.
        self.marks = marks.Marker()
        #: Writes the status under each agent's tab title and takes it back.
        self.status = tabstatus.Writer(invoke=self.invoke_function)
        #: Paints each card's tab in its session colour and puts back what it replaced.
        self.tab_colours = tabcolour.Painter()
        #: Plays the panel's sounds; main() makes it before the server takes
        #: its first request, since making it writes the tone files.
        self.player = None
        #: Bumped whenever the gateway's presence connects, speaks or ends. The frame carries it, and the page
        #: fetches the Settings row again when it moves: frames also reach phones, and the row must not.
        self.phone_rev = 0
        #: Bumped when a rebuild finds the settings changed since the one before. The frame carries it, so the page
        #: and a phone's open settings read them again: each changes them, and neither hears of the other's save.
        self.settings_rev = 0
        self._settings_seen = None
        self._stop_task = None
        self._stop_parts = {}
        self._status_stop = None
        self._exit_requested = False

    def focused_session_id(self):
        """The pane with keyboard focus, only while iTerm2 is known to be frontmost."""
        return self.active_session_id() if getattr(self.app, "app_active", None) is True else None

    def frame(self):
        """Read focus at send time. Between rebuilds latest includes changes since the last one.
        During a rebuild use the last complete list, since latest then holds a half-built one."""
        snapshot = (self._complete or {"groups": []}) if self._frame_under_way else self.latest
        return {**snapshot, "focused_session_id": self.focused_session_id()}

    def _push_frame(self, *, frontmost_changed=False):
        """Queue a changed snapshot for both /events and /live. An app switch matters even with no current pane."""
        frame = sse_frame(self.frame())
        if frontmost_changed or frame != self._last_pushed:
            self._last_pushed = frame
            self.server.broadcast(frame)

    def _phone_changed(self):
        """The gateway's presence connected, spoke or ended, so the Settings row's phone access may have
        changed: the frame says so at once, with a number only."""
        self.phone_rev += 1
        self._set_on_frame(phone_rev=self.phone_rev)

    def _set_on_frame(self, **fields):
        """Put `fields` on the frame and push it without a rebuild. Between rebuilds that frame is latest, which
        holds what was set on it since the last one; during a rebuild it is the last complete frame, since
        latest then holds a half-built list. Not before the first rebuild lands, whose empty list would pass
        for an answer."""
        self.latest.update(fields)
        if self._complete is None:
            return
        self._complete = dict(self.latest) if not self._frame_under_way else {**self._complete, **fields}
        self._push_frame()

    async def invoke_function(self, name, args):
        """One iTerm2 function call -> its answer. The call's text is built by
        the iterm2 library, which defines its grammar and escapes its strings."""
        import iterm2
        import iterm2.util
        return await iterm2.async_invoke_function(self.connection, iterm2.util.invocation_string(name, args))

    async def stop(self):
        """SIGTERM: take every tab status back, then end the process. Bounded,
        so a call iTerm2 never answers cannot keep a stopping daemon alive."""
        self._begin_stop(exit_requested=True)
        await asyncio.shield(self._stop_task)

    async def stop_and_restart(self):
        self._begin_stop(exit_requested=False)
        await asyncio.shield(self._stop_task)

    def _begin_stop(self, exit_requested):
        self._exit_requested = self._exit_requested or exit_requested
        if exit_requested and self._status_stop is None:
            self._status_stop = asyncio.create_task(self.status.clear_all(self.log))
            self._stop_parts[self._status_stop] = "tab statuses not taken back"
        if self._stop_task is None:
            self._stop_task = asyncio.create_task(self._finish_stop())

    async def _finish_stop(self):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + STOP_SECONDS
        while self._stop_parts:
            done, _ = await asyncio.wait(tuple(self._stop_parts), timeout=max(0, deadline - loop.time()))
            for task in done:
                failure = self._stop_parts.pop(task)
                try:
                    task.result()
                except Exception as error:  # noqa: BLE001 -- report failures and still end the daemon
                    self.log(f"stopping: {failure}: {error!r}")
            if loop.time() >= deadline:
                break
        for task, failure in self._stop_parts.items():
            if not task.done():
                self.log(f"stopping: {failure} within {STOP_SECONDS:g} s")
                task.cancel()
        # Raised from a plain callback rather than this task, so SystemExit
        # leaves iterm2.run_forever with no unretrieved task behind it.
        if self._exit_requested:
            loop.call_soon(sys.exit, 0)
        else:
            try:
                restart()
            except OSError as error:
                self.log(f"restart failed: {error}")
                loop.call_soon(sys.exit, 1)

    def active_session_id(self):
        """The session in front of the key iTerm2 window, or None."""
        window = self.app.current_terminal_window
        tab = window.current_tab if window else None
        session = tab.current_session if tab else None
        return session.session_id if session else None

    async def read_sessions(self):
        # Two execs and a walk of the process table: in a thread, or the
        # heartbeat, the settings sheet and every focus click wait behind them.
        (shells, started, agent_colours, agent_parents), tmux_panes, resources, commands, args, groups = \
            await asyncio.to_thread(read_system)
        codex_jobs = await asyncio.to_thread(read_codex_jobs)
        here = local_host()
        connections = {tab.tmux_connection_id for window in self.app.terminal_windows
                       for tab in window.tabs} - {None}
        tables = await self.read_tmux_tables(connections) if connections else {}
        servers_here = await self.tmux_servers_here(tables, here, tmux_panes)
        rows, pids, live_sessions = [], [], set()
        for window_index, window in enumerate(self.app.terminal_windows, start=1):
            for tab_index, tab in enumerate(window.tabs, start=1):
                for pane_index, session in enumerate(tab_panes.of_tab(tab, self.rows), start=1):
                    # Issued together: each is a round trip to iTerm2.
                    # Unreadable is a real state, not an error to hide;
                    # classify renders it as "?".
                    read = await asyncio.gather(
                        *(session.async_get_variable(name) for name in SESSION_VARIABLES),
                        return_exceptions=True)
                    values = {name: None if isinstance(value, BaseException) else value
                              for name, value in zip(SESSION_VARIABLES, read)}
                    pane = tmux_pane(tab.tmux_connection_id, tables, values["tmuxWindowPane"],
                                     here, tmux_panes, servers_here)
                    # tmux's directory for its own pane over iTerm2's guess.
                    values["path"] = pane.get("path") or values["path"]
                    # tmux's terminal for its own pane over iTerm2's, which
                    # has none for a pane tmux drives.
                    tty = (pane.get("tty") or values["tty"] or "").removeprefix("/dev/")
                    raw, provider = agent_variable({"claude": values["user.claudeState"],
                                                    "openai": values["user.codexState"],
                                                    "omp": values["user.ompState"]},
                                                   job=values["jobName"] or pane.get("job"))
                    # A state from another machine filed its detail there: a
                    # file of its session id here would be another session's.
                    raw = raw if remote_host(raw, here) else with_detail(raw)
                    live_sessions.add(parse_session(raw))
                    # Codex opens its session at the first prompt, so a TUI
                    # waiting at its prompt has published nothing. The
                    # foreground job is then the only evidence that a person
                    # is sitting in front of an agent; a pane that has
                    # published state is left to speak for itself.
                    job = values["jobName"] or pane.get("job")
                    if (provider == "openai" and job == "codex"
                            and parse_state(raw) == "exited"):
                        # A Codex started again where one exited: the dead
                        # run's state is all the pane holds until the new one
                        # takes its first prompt, and it read EXITED over a
                        # live Codex. The running job speaks for the pane.
                        raw, provider = None, None
                    if provider is None and job == "codex":
                        codex_pids = [p for p, (_, _, _, on) in resources.items()
                                      if on == tty and commands.get(p) == "codex"]
                        if len(codex_pids) == 1:
                            filed = filed_codex_state(values["path"], started.get(codex_pids[0]),
                                                      jobs={job["thread"] for job in codex_jobs if job["thread"]})
                            if filed:
                                raw = json.dumps(dict(json.loads(filed), pid=codex_pids[0]))
                                provider = "openai"
                                live_sessions.add(parse_session(raw))
                    codex_tui = provider is None and job == "codex"
                    if codex_tui:
                        provider = "openai"
                    if (provider == "omp" and omp_title_state(values["autoName"])
                            and parse_state(raw) == "exited"):
                        # An omp started again where one was killed: the dead
                        # run's state stands until the new run's extension
                        # reports, and the live title speaks for it till then.
                        raw, provider = None, None
                    # omp without its extension reports through no hook: its
                    # title is its only word, and a pane that did publish
                    # state speaks for itself.
                    titled = omp_title_state(values["autoName"]) if provider is None else None
                    if titled:
                        provider = "omp"
                    pid = job_pid(values["jobPid"]) if titled else parse_pid(raw)
                    # A state published on another machine: its pid, its
                    # files and its folder are that machine's. Nothing of
                    # this machine's is looked up by them.
                    host = remote_host(raw, here) or pane.get("host")
                    transport = job in TRANSPORTS
                    # iTerm2's directory for the pane, this machine's even for a session on another, which
                    # layout.json keeps: the row's path below is that machine's.
                    local_path = values["path"]
                    if host:
                        pid = None
                        values["path"] = parse_cwd(raw) or (pane.get("path") if pane.get("host") else None)
                    doing = running = spawned = None
                    if host:
                        # Only what the state itself says. Its rollout, its
                        # session's notes and its commands are on the other
                        # machine; the same names here are someone else's.
                        status = dict(parse_status(None),
                                      model=parse_codex(raw)["model"] if provider == "openai" else None)
                    elif provider == "openai" and raw:
                        # Codex has no statusline: the hook names the model and
                        # the rollout has the rest.
                        published = parse_codex(raw)
                        status = dict(parse_status(None), model=published["model"],
                                      **await asyncio.to_thread(codex.read_session,
                                                                published["transcript_path"]))
                    elif provider == "omp":
                        # Its extension reports state alone; the rest is in
                        # omp's own files either way. tmux's terminal for its
                        # own pane over iTerm2's, which has none for a pane
                        # tmux drives.
                        told = await asyncio.to_thread(
                            omp.read_session, omp.TERMINALS_DIR,
                            pane.get("tty") or (resources.get(pid) or (None,) * 4)[3] or values["tty"])
                        status = dict(parse_status(None), model=told["model"], effort=told["effort"],
                                      context=told["context"],
                                      details={} if told["cost"] is None else {"cost": told["cost"]})
                        doing = told["doing"]
                        # omp runs its background commands itself, under no
                        # marker a process listing could match; its log names them.
                        home = os.path.expanduser("~") + "/"
                        running = [{"label": shell_label(command).replace(home, "~/"), "command": command}
                                   for command in told["jobs"]]
                        # omp names a subagent itself, and says what kind it is
                        # where a Claude subagent has its type.
                        spawned = [{**agent, "name": agent["id"], "provider": "omp", "depth": 0}
                                   for agent in told["agents"]]
                    else:
                        status = read_status(pid, started.get(pid))
                        # iTerm2's path is the last directory the pane was told
                        # it is in; once one is pushed it stops polling, so a
                        # push from anywhere in the pane sticks. Two live
                        # sessions carded as a third that way. The agent's own
                        # word on its directory outranks it, and tmux's.
                        values["path"] = status["directory"] or values["path"]
                    marks = transcript_marks(status.get("transcript"))
                    agent_state = titled or parse_state(raw, command_running=bool(shells.get(pid)),
                                                        remote=bool(host))
                    if host and raw and not transport:
                        # The variable outlives the link: with the transport
                        # gone from the foreground nothing says the session
                        # can still be reached.
                        agent_state = "unknown"
                    blocked_since = parse_blocked_since(raw)
                    question = remote_question(raw, values[QUESTION_VARIABLE]) if host else parse_question(raw)
                    if provider == "openai" and agent_state == "blocked":
                        if (blocked_since is not None and json.loads(raw).get("under_review") is True
                                and 0 <= time.time() - blocked_since < CODEX_REVIEW_HOLD):
                            agent_state = "working"
                            question = blocked_since = None
                        elif not host and approved_codex_command(question, blocked_since, args, started,
                                                               resources, commands):
                            # Answered: the command it asked for is running.
                            agent_state = "working"
                    rows.append({
                        "session_id": session.session_id,
                        "window_id": window.window_id,
                        "tab_id": tab.tab_id,
                        # Positions, not ids: tab_id is monotonic, so six tabs
                        # can read t27. Only an index is actionable.
                        "window_index": window_index,
                        "tab_index": tab_index,
                        "pane_index": pane_index,
                        "path": values["path"],
                        "local_path": local_path,
                        "auto_name": values["autoName"],
                        "session_name": values["name"],
                        "job_name": job,
                        "agent_job": codex_tui,
                        "provider": provider,
                        "agent_state": agent_state,
                        # The agent process and the pane's terminal, and what
                        # that terminal's foreground runs when it is not the
                        # agent: text typed into the pane would go there.
                        "agent_pid": pid,
                        "agent_tty": resources[pid][3] if pid in resources else None,
                        "tty": tty or None,
                        # The pane's id on this Mac's default tmux server, which a phone's terminal attaches to;
                        # None for a pane of another server, whose number names another pane there.
                        "tmux_pane": f"%{values['tmuxWindowPane']}" if pane.get("socket") else None,
                        # That server's socket, which the gateway attaches to: its own default server can be another.
                        "tmux_socket": pane.get("socket"),
                        # Where tmux puts a key typed into the session, whose synchronize-panes type_keys reads.
                        "tmux_seat": tmux_seat(tab.tmux_connection_id, values["tmuxWindowPane"], values["jobName"],
                                               values["tty"]),
                        # The machine the agent runs on when it is not this one, and why
                        # not even one key may be typed into its pane now.
                        "host": host,
                        "remote_refusal": (remote_key_refusal(
                            host, transport, parse_front(raw),
                            bool(values["autoName"]) and values["autoName"].startswith(AGENT_TITLE_MARKER))
                            or remote_question_refusal(question))
                        if host and raw else None,
                        "in_front": program_in_front(pid, tty, groups, args),
                        # The name the agent gave the conversation, where it keeps one.
                        "topic": (omp_title_topic(values["autoName"]) if provider == "omp"
                                  else codex.thread_name(parse_session(raw)) if provider == "openai" and not host
                                  else None),
                        "doing": doing,
                        "agents": parse_agents(raw) if spawned is None
                                  else sum(agent["ended"] is None for agent in spawned),
                        # A Codex job a Claude session started through the
                        # codex plugin runs outside its process tree, so the
                        # plugin's own job store is the only place it shows.
                        "subagents": spawned if spawned is not None else merge_codex_rows(
                            parse_subagents(raw), codex_job_rows(
                                codex_jobs, parse_session(raw), parse_turn_started(raw), resources)
                            if provider == "claude" and not host else []),
                        "blocked_since": blocked_since,
                        # The agent's last event, by the other machine's clock:
                        # the one sign of life a remote row has.
                        "reported_at": _reported_at(raw) if host else None,
                        "question": question,
                        "tasks": parse_tasks(raw),
                        "tasks_done": parse_tasks_done(raw),
                        "stop_error": parse_stop_error(raw),
                        "crons": parse_crons(raw),
                        "crons_at": parse_crons_at(raw),
                        "working_since": parse_working_since(raw),
                        "idle_since": parse_idle_since(raw),
                        "turn_started": parse_turn_started(raw),
                        "tools_running": parse_tools_running(raw),
                        "teammates": parse_teammates(raw),
                        "context": status["context"],
                        "vim": status["vim"],
                        "model": status["model"],
                        "effort": status["effort"],
                        "details": status["details"],
                        # Read here, not in snapshot: the transcript is IO and
                        # snapshot is the pure unit that the tests pin down.
                        "agent_name": marks["agent"],
                        "team": marks["team"],
                        "shells": shells.get(pid, []) if running is None else running,
                        "started_at": started.get(pid),
                        # A teammate wears the colour it was spawned with; a
                        # session wears the one cs gave its directory.
                        "colour": agent_colours.get(pid)
                                  or (None if host else session_colour(values["path"])),
                        "task": None if host else read_task(parse_session(raw)),
                        # Who spawned this pane, and which Claude session it
                        # is, so a teammate can be nested under its lead.
                        "parent_session": agent_parents.get(pid),
                        "claude_session": status["session"],
                        # The hook's own id for the conversation, which outlives
                        # the process: the statusline's dies with it.
                        "conversation": parse_session(raw),
                        "rollout": parse_codex(raw)["transcript_path"] if provider == "openai" and not host else None,
                        # A Claude session's transcript, for its partner's partner_read.
                        "transcript": status["transcript"] if provider == "claude" else None,
                        "scratchpad_dir": status.get("scratchpad_dir") if provider == "claude" else None,
                        # A remote folder can exist here too; nothing of this machine is read at it.
                        "branch": None if host else git_branch(values["path"]),
                        "worktree_of": None if host else git_main_worktree(values["path"]),
                    })
                    pids.append(pid)
        # After every row is known: a session's tree ends where another's begins.
        self.live_sessions = live_sessions - {None}
        settings, roots, now = load_settings(), set(pids), time.monotonic()
        self.resuming = still_resuming(self.resuming, rows, now)
        for row in rows:
            # Read only once the agent is gone: it is a walk of every project folder.
            row["saved"] = row["agent_state"] == "exited" and conversation_saved(
                row["provider"], row["conversation"], row["rollout"])
            row["resumable"] = resumable(row, rows, self.resuming)
        # omp publishes no clocks; the daemon's own watch of its state stands in.
        self.clocks, rows = observed_clocks(self.clocks, rows, time.time())
        self.rows = rows
        forget_heavy(self._heavy_seen, roots)
        for row, pid in zip(rows, pids):
            cpu, rss_kb = tree_usage(resources, pid, roots)
            row["heavy"] = hold_heavy(self._heavy_seen, heavy_on(cpu, rss_kb, settings), pid, now)
            hogs = tree_hogs(resources, commands, pid, roots) if row["heavy"] else {}
            row["usage"] = usage_shown(row["heavy"], cpu, rss_kb, hogs)
        await self.place_ports(rows, resources, started, args, codex_jobs)
        if settings["commit_heatmap"]:
            await self.read_commits(rows)
        else:
            self.commits = {}
        if settings["project_commands"] != "off":
            await self.read_project_commands(rows)
        else:
            self.project_commands = {}
        return rows

    async def read_commits(self, rows):
        """Each agent's project as commits per day, asked of git once a minute.

        A remote agent's folder is that machine's, so nothing is read for it.
        """
        today, now = datetime.date.today(), time.monotonic()
        wanted = {row["path"] for row in rows if row["provider"] and not row["host"] and row["path"]}
        readings = {path: known for path in wanted
                    if (known := self.commits.get(path)) and known[1] == today
                    and now - known[0] < COMMITS_READ_SECONDS}
        stale = sorted(wanted - readings.keys())
        # Side by side: one slow repository would otherwise hold up every
        # other folder's reading and the rest of the rebuild behind it.
        results = await asyncio.gather(*(asyncio.to_thread(commit_days, path, today) for path in stale),
                                       return_exceptions=True)
        for path, days in zip(stale, results):
            if isinstance(days, subprocess.CalledProcessError):
                self.log(f"commits of {path} not read: git said {days.stderr.strip()}")
                days = None
            elif isinstance(days, (OSError, subprocess.TimeoutExpired)):
                self.log(f"commits of {path} not read: {days}")
                days = None
            elif isinstance(days, BaseException):
                raise days
            readings[path] = (now, today, days)
        self.commits = readings
        for row in rows:
            known = readings.get(row["path"]) if row["provider"] and not row["host"] else None
            row["commits"] = known[2] if known else None

    async def read_project_commands(self, rows):
        """Each local Claude Code agent's project's own slash commands, read once a minute, most used in its folder
        first; commands used as often keep their order by name.

        A remote agent's folder is that machine's, and Codex and omp invoke a
        project's commands in ways not verified, so nothing is read for them.
        """
        now = time.monotonic()
        wanted = {row["path"] for row in rows if row["provider"] == "claude" and not row["host"] and row["path"]}
        readings = {path: known for path in wanted
                    if (known := self.project_commands.get(path)) and now - known[0] < PROJECT_COMMANDS_READ_SECONDS}
        stale = sorted(wanted - readings.keys())
        results = await asyncio.gather(*(asyncio.to_thread(project_commands.scan, path) for path in stale),
                                       return_exceptions=True)
        for path, commands in zip(stale, results):
            if isinstance(commands, OSError):
                self.log(f"commands of {path} not read: {commands}")
                commands = []
            elif isinstance(commands, BaseException):
                raise commands
            readings[path] = (now, [asdict(command) for command in commands])
        self.project_commands = readings
        try:
            unread = await asyncio.to_thread(self.command_use.read)
        except OSError as error:
            # The cards keep the order the counts had; a failure that repeats every rebuild is said once.
            line = f"command use not read from {self.command_use.path}: {error}"
            if line != self._command_use_failure:
                self.log(line)
            self._command_use_failure = line
        else:
            self._command_use_failure = None
            if unread:
                self.log(f"{unread} lines of {self.command_use.path} not read")
        for row in rows:
            known = readings.get(row["path"]) if row["provider"] == "claude" and not row["host"] else None
            if known:
                uses = self.command_use.uses(row["path"])
                row["commands"] = sorted(known[1], key=lambda command: -uses.get(command["name"], 0))
            else:
                row["commands"] = None

    def healthy(self):
        return rebuild_is_fresh(self.last_ok, time.monotonic())

    async def rebuild(self):
        """Read everything and push the result if it changed.

        Asked for while one is under way -- a tab opening fires several
        layout events -- it only marks that the running one should go round
        once more, so a burst costs two readings, not one each.
        """
        if self._rebuilding:
            self._rebuild_again = True
            return
        self._rebuilding = True
        try:
            while True:
                self._rebuild_again = False
                await self._rebuild_once()
                if not self._rebuild_again:
                    return
        finally:
            self._rebuilding = False

    async def _rebuild_once(self):
        await self.app.async_refresh()
        settings = load_settings()
        if self._settings_seen is not None and settings != self._settings_seen:
            self.settings_rev += 1
        self._settings_seen = settings
        sessions = await self.read_sessions()
        # What was set on the frame since the last rebuild stays in the frame a phone change pushes during this one.
        if self._complete is not None and not self._frame_under_way:
            self._complete = dict(self.latest)
        self._frame_under_way = True
        self.latest = snapshot(sessions, settings["order"],
                               settings["provider_mark"] == "groups",
                               hand_order=settings["hand_order"], pairs=self.partners.pairs(),
                               here=local_host())
        self.latest["version"] = version()
        self.latest["card_settings"] = {key: settings[key] for key in CARD_SETTINGS}
        self.latest["phone_rev"] = self.phone_rev
        self.latest["settings_rev"] = self.settings_rev
        self.latest["terminal_font"] = self.terminal_font
        label = os.environ.get("AGENTS_SIDEBAR_GATEWAY_LABEL", GATEWAY_LABEL)
        self.latest["gateway_installed"] = (Path.home() / "Library" / "LaunchAgents" / f"{label}.plist").is_file()
        if settings["follow_terminal"]:
            await self.read_terminal_background()
        else:
            self.terminal_background = None
        self.latest["terminal_background"] = self.terminal_background
        self.answered = still_answered(self.answered, self.latest)
        bridge_state = statusline.state(CLAUDE_SETTINGS, BRIDGE)
        if statusline_offer(bridge_state, settings):
            self.latest["statusline"] = "missing"
        if self.update:
            self.latest["update"] = self.update
        if self.repository:
            self.latest["repository"] = self.repository
        if self.meters is not None:
            self.latest["accounts"] = self.meters.snapshot()
        # A few file reads; kept off the loop like every other disk or Keychain read.
        self.latest["codex"] = await asyncio.to_thread(codex.read_limits, codex.SESSIONS_DIR, time.time())
        if self.latest["codex"] is not None:
            model = await asyncio.to_thread(codex.default_model)
            if model:
                self.latest["codex"]["model"] = model
        conversations = {row["session_id"]: row.get("conversation") for row in self.rows}
        self.alert(self.watch.step(self.latest, settings, conversations), settings)
        self.step_partners(settings["links"])
        self.step_links(settings["links"])
        await self.step_remote()
        # Read in this rebuild, the one that saw the turn end: read later, you
        # could have moved to it in between.
        looking_at = self.focused_session_id()
        self.unseen.step(self.watch.ended, self.watch.began, looking_at, self.watch.states)
        for group in self.latest["groups"]:
            for row in group["rows"]:
                if row["session_id"] in self.unseen.sids:
                    row["unseen"] = True
            if settings["finished_first"] and group["name"] == "AGENTS":
                group["rows"] = band(group["rows"], self.unseen.sids, settings["provider_mark"] == "groups")
        agent_rows = [row for group in self.latest["groups"] if group["name"] == "AGENTS" for row in group["rows"]]
        # Lifting a finished card can change which card is first in a shared project.
        self.disk.show(self.latest, agent_rows, sessions, settings, self.disk.free_bytes(self.log))
        await self.step_shots(agent_rows, conversations)
        await self.marks.step(self.app, agent_rows, self.unseen.sids, settings, self.log)
        hooks = statusline.cc_status(CLAUDE_SETTINGS)
        await self.status.step(self.app, agent_rows, self.unseen.sids, settings, hooks, self.log)
        await self.tab_colours.step(self.app, agent_rows, settings, self.log)
        if self.offer is not None:
            # The offer's identity names it in a Restore or Dismiss, so a click acts on the offer it saw.
            self.latest["closed_windows"] = {**layout.counts(self.offer), "offer": layout.identity(self.offer)}
        note = tabstatus.notice(settings, hooks, self.status.available)
        if note:
            self.latest["tab_status"] = note
        self.step_photo_sends(agent_rows)
        await self.duty.step(self.latest, agent_rows, sessions, settings)
        self._complete = dict(self.latest)
        self._frame_under_way = False
        self._push_frame()
        # Stamped only on the way out: a rebuild that raised at any step has
        # not produced anything worth calling current.
        self.last_ok = time.monotonic()
        self.read_once.set()
        if settings["phone_access"]:
            self.step_phone_push(agent_rows, conversations, settings)

    def step_phone_push(self, rows, conversations, settings):
        """Retire stale notices on this frame, even while a previous post is still in flight."""
        app = self.server.sidebar
        if not app.phone_on.value:
            return
        # A pane that stayed in front is a candidate until the hardware clock says who was there.
        if self.unseen.front is not None:
            rows = [dict(row, unseen=True) if row["session_id"] == self.unseen.front else row for row in rows]
        app.push.update(rows, conversations, settings)
        app.push.explain(self.duty.left(settings))
        if (app.phone_proxy and app.push.due(time.monotonic())
                and (self.presence_read is None or self.presence_read.done())):
            self.presence_read = asyncio.create_task(self.check_away())

    async def check_away(self):
        reading = await asyncio.to_thread(self.mac_presence.reading)
        if reading is None:
            return
        # The owner can take a question from the taskmaster while the reading is under way.
        self.server.sidebar.push.explain(self.duty.left(await asyncio.to_thread(load_settings)))
        for notice in self.server.sidebar.push.start(reading.away, time.monotonic(), last_input=reading.last_input):
            if notice.finished_at is not None and notice.session_id == self.unseen.front:
                self.unseen.sids.add(notice.session_id)
                row = find_row(self.latest, notice.session_id)
                if row and not row.get("unseen"):
                    row["unseen"] = True
                    self._push_frame()
            task = asyncio.create_task(self.post_notice(notice))
            self.phone_posts.add(task)
            task.add_done_callback(self.phone_posts.discard)

    async def post_notice(self, notice):
        app = self.server.sidebar
        if not app.phone_on.value or not app.push.holds(notice):
            notice.unreachable()
            return
        reply = await asyncio.to_thread(app.phone_proxy.post_notice, notice.payload())
        if reply is None:
            notice.unreachable()
            return
        receipt = app._body(reply.body) if reply.status == 200 else None
        if not phone_push.valid_receipt(receipt):
            self.log("phone notice failed", reply.status)
            notice.received([], True, time.monotonic())
            return
        if receipt["failed"]:
            self.log("phone notice failures", len(receipt["failed"]))
        notice.received(receipt["posted"], bool(receipt["failed"]), time.monotonic())

    def alert(self, decisions, settings):
        """Carry out what alerts.Watch decided, none of it awaited here: a
        sound or a notice must not hold up the next rebuild.

        A notice names a session, it does not touch one, so taking a stale
        one down works once its session has closed; a sound marks a moment
        that may already be over.
        """
        for verb, session_id, kind in decisions:
            if verb != "notify" or kind != "clear":
                self.log("alert", verb, session_id[:8], kind or "")
            if verb == "sound":
                asyncio.ensure_future(self.player.play(session_id, kind, settings))
            elif verb == "notify":
                asyncio.ensure_future(self.notify(session_id, kind))
            else:
                asyncio.ensure_future(self.act(session_id, verb, None, FROM_MAC))

    async def tmux_refusal(self, session_id):
        """Why no key may be typed into the session now that tmux would copy it to other panes, or None.

        Which pane the keys reach comes from the last rebuild; synchronize-panes
        is read here, right before the first stroke, since it can be turned on
        at any moment. A session known to be in tmux whose option cannot be read
        is refused too: its keys could reach every pane of a window.
        """
        row = next((row for row in self.rows if row["session_id"] == session_id), None)
        seat = row.get("tmux_seat") if row else None
        if seat is None:
            return None
        try:
            if isinstance(seat, IntegrationPane):
                synchronized = await self.integration_synchronized(seat)
            else:
                synchronized = await asyncio.to_thread(client_synchronized, seat.tty)
        except TmuxUnread as why:
            return AnswerRefused("tmux_unread", f"tmux's synchronize-panes could not be read: {why}")
        return TMUX_SYNCHRONIZED if synchronized else None

    async def integration_synchronized(self, seat):
        """Whether tmux copies a key typed into the IntegrationPane `seat` to every pane of its window, asked of its
        server over the connection iTerm2 types through, so a server on another machine answers too; TmuxUnread
        when iTerm2 holds no such connection or it does not answer within TMUX_TABLE_SECONDS."""
        import iterm2

        if not isinstance(seat.pane, int):
            raise TmuxUnread(f"iTerm2 named the pane {seat.pane!r}")
        try:
            connections = await asyncio.wait_for(iterm2.async_get_tmux_connections(self.connection),
                                                 TMUX_TABLE_SECONDS)
        except Exception as error:                   # noqa: BLE001 -- unread, so refused: the keys stay untyped
            raise TmuxUnread(f"iTerm2's tmux connections were not read: {error!r}") from error
        connection = next((one for one in connections if one.connection_id == seat.connection_id), None)
        if connection is None:
            raise TmuxUnread(f"iTerm2 has no tmux connection {seat.connection_id!r}")
        try:
            answer = await asyncio.wait_for(
                connection.async_send_command(f"display-message -p -t %{seat.pane} '{SYNC_FORMAT}'"),
                TMUX_TABLE_SECONDS)
        except Exception as error:                   # noqa: BLE001 -- unread, so refused: the keys stay untyped
            raise TmuxUnread(f"tmux connection {seat.connection_id!r} did not answer: {error!r}") from error
        return parse_synchronized(answer, f"%{seat.pane}")

    async def type_keys(self, session, session_id, strokes, asker, pause=0, landed=None, *, before_write=None):
        """Type into a pane -> how many of the strokes landed: all of them, or fewer once a phone caller loses
        admission between two; or AnswerRefused, with none typed, when a remote pane's rule (typing_refusal) or
        tmux (tmux_refusal) refuses them. `landed`, when given, counts them as they go out, for a caller whose task
        may be cancelled before this returns, and reads iTerm2's reply to each write: the first one iTerm2 did not take
        stops the typing, its status in landed.refused, and so does one it has not answered within
        ANSWER_KEY_SECONDS, left in landed.unanswered. `before_write` runs before every stroke, and the refusal it
        gives stops the typing there, counting the strokes already in the pane. The only place the daemon types, so
        the one place both refusals are asked: a remote pane's rule against the last frame, tmux's option at the
        stroke."""
        refusal = typing_refusal(find_row(self.latest, session_id), strokes)
        refusal = AnswerRefused("remote_pane", refusal) if refusal else await self.tmux_refusal(session_id)
        if refusal:
            self.log("typing refused", session_id[:8], refusal.reason)
            return refusal
        for index, stroke in enumerate(strokes):
            # A tmux read can take long enough for the box to empty. Ctrl+S would restore a stash there. The question
            # can go between two keys too.
            if before_write:
                refusal = await before_write()
                if refusal:
                    return replace(refusal, typed=index)
            if not asker.admits():
                self.log(f"phone typing stopped {session_id[:8]} after {index} of {len(strokes)} keys")
                return index
            if landed is None:
                # Only this pane, whatever broadcast input iTerm2 has on for its group.
                await session.async_send_text(stroke, suppress_broadcast=True)
            else:
                import iterm2.api_pb2
                import iterm2.rpc
                # Session.async_send_text drops iTerm2's reply, whose status says whether the write was typed.
                # Broadcast input suppressed: the answer is this pane's alone.
                try:
                    reply = await asyncio.wait_for(
                        iterm2.rpc.async_send_text(Replied(session.connection, landed), session.session_id, stroke,
                                                   suppress_broadcast=True),
                        ANSWER_KEY_SECONDS)
                except asyncio.TimeoutError:
                    self.log(f"typing stopped {session_id[:8]} after {index} of {len(strokes)} keys:"
                             f" iTerm2 did not answer within {ANSWER_KEY_SECONDS} s")
                    return index
                status = reply.send_text_response.status
                if status != iterm2.api_pb2.SendTextResponse.Status.OK:
                    landed.refused = iterm2.api_pb2.SendTextResponse.Status.Name(status)
                    return index
                landed.count += 1
            if pause:
                await asyncio.sleep(pause)
        return len(strokes)

    async def pane_refusal(self, session, session_id, *, terminal_changed="its terminal changed", require_idle=False,
                           stash=False):
        """A refusal (status, reason) for Stash, a phone's photo stroke or lone Enter, or None if the pane takes it."""
        import iterm2.rpc

        gone = (404, "the session has gone")
        row = find_row(self.latest, session_id)
        if session is None or row is None:
            return gone
        # The terminal's processes and Claude Code's settings first, off the loop, since ps may take seconds; then the
        # state right before the stroke, so a dialog that opened meanwhile is seen. The row is read again: a rebuild
        # meanwhile may have dropped it.
        tty = row.get("tty")
        listing = await asyncio.to_thread(read_tty_listing, tty) if tty else ""
        editor_mode = await asyncio.to_thread(read_editor_mode, CLAUDE_SETTINGS)
        try:
            raw = await session.async_get_variable("user.claudeState")
        except iterm2.rpc.RPCException as why:
            # A pane closed while ps ran is one iTerm2 no longer has.
            if str(why) == "SESSION_NOT_FOUND":
                return gone
            return 409, "the agent's state could not be read"
        row = find_row(self.latest, session_id)
        if row is None:
            return gone
        if row.get("tty") != tty:
            return 409, terminal_changed
        reason = stroke_refusal(raw, tty, listing, editor_mode, stash=stash)
        if not reason and require_idle:
            # A quiet working claim still rules out submitting a photo.
            state = parse_state(raw, command_running=True)
            if state == "working" or row.get("state") in ("working", "blocked"):
                return 409, PHOTO_BUSY
            if state != "idle":
                return 409, "the agent's state could not be read"
        return (409, reason) if reason else None

    async def type_photo(self, session_id, name, asker, parts=phone_photo.FOLDER_PARTS, *, send=False, words=""):
        # Other photos wait through the verdict. Answers can still land while the mod reports the box.
        async with self.photo_locks.setdefault(session_id, asyncio.Lock()):
            pending = self.photo_sends.get(session_id)
            conversation = self.conversation_of(session_id)
            status, reply = await self._type_photo(session_id, name, asker, parts, sending=send)
            if status != 200:
                return status, reply
            if not send:
                if isinstance(pending, PendingPhotoSend):
                    # The next idle rebuild can beat the mod's report of this stroke.
                    pending.other_photo_ns = time.time_ns()
                return status, reply
            if "reason" in reply:
                sent, reason = "no", reply.pop("reason")
            elif reply["typed"]:
                sent, reason = await self.submit_photo(session_id, words, conversation, asker)
            else:
                sent, reason = "turn end", None
            if sent == "turn end":
                if not isinstance(pending, PendingPhotoSend):
                    pending = PendingPhotoSend(getattr(asker, "pairing_id", None), conversation,
                                               in_prompt=reply["typed"])
                    self.photo_sends[session_id] = pending
                if not reply["typed"]:
                    pending.photos.append((name, parts))
                pending.join(words, asker)
            else:
                self.finish_photo_send(session_id, reason)
            reply["sent"] = sent
            if reason is not None:
                reply["reason"] = reason
            return 200, reply

    def photo_box(self, session_id, conversation):
        row = find_row(self.latest, session_id)
        checks = links.checks_sends(self.links.root, conversation, time.time())
        box = self.prompt_box(row, conversation, "prompt", checks)
        # A stale check marker can hide a photo in a draft or leave an empty box unable to submit.
        return "unchecked" if box in ("draft", "empty") and not checks else box

    async def submit_photo(self, session_id, words, conversation, asker):
        """Wait outside the answer lock, then check the pane and box together before the checked submit."""
        import iterm2.rpc

        deadline = time.monotonic() + PHOTO_BOX_SECONDS
        while True:
            if not asker.admits():
                return "no", "phone access changed"
            box = self.photo_box(session_id, conversation)
            if box == "photos":
                break
            if box == "draft":
                return "no", PHOTO_DRAFT
            if time.monotonic() >= deadline:
                if box == "unchecked" or not links.is_ready(self.links.root, conversation, time.time()):
                    return "no", PHOTO_UNCHECKED
                return "no", PHOTO_BOX_TIMEOUT
            await asyncio.sleep(SEND_POLL_SECONDS)
        async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
            session = self.app.get_session_by_id(session_id)
            refusal = await self.pane_refusal(session, session_id)
            if refusal:
                if refusal[1] == "it is waiting on you":
                    return "turn end", None
                return "no", refusal[1]
            try:
                state = parse_state(await session.async_get_variable("user.claudeState"), command_running=True)
            except iterm2.rpc.RPCException:
                return "no", "the agent's state could not be read"
            if state in ("working", "blocked"):
                return "turn end", None
            if state != "idle":
                return "no", "the agent has exited" if state == "exited" else "the agent's state could not be read"
            reason = photo_refusal_in(self.latest, session_id)
            if reason or self.conversation_of(session_id) != conversation:
                return "no", reason or "the session has changed"
            box = self.photo_box(session_id, conversation)
            if box in ("unchecked", "unknown"):
                return "no", PHOTO_UNCHECKED
            if box != "photos":
                return "no", PHOTO_DRAFT if box == "draft" else PHOTO_CLEARED
            strokes = [words, "\r"] if words else ["\r"]
            try:
                refusal = await self.type_prompt(session, session_id, strokes, PhotoSubmit(asker))
            except (OSError, links.Refused):
                return "no", PHOTO_UNCHECKED
            return ("no", refusal.reason) if refusal else ("now", None)

    def finish_photo_send(self, session_id, reason):
        pending = self.photo_sends.pop(session_id, None)
        if isinstance(pending, PendingPhotoSend):
            pending.release()
        if reason is not None:
            self.photo_sends[session_id] = PhotoSendNotSent(reason, time.time())

    def step_photo_sends(self, agents):
        """Check each held prompt and publish only its status, never its words or pairing."""
        rows = {row["session_id"]: row for row in agents}
        for row in agents:
            row.pop("photo_send", None)
        now = time.time()
        for sid, pending in list(self.photo_sends.items()):
            row = rows.get(sid)
            if isinstance(pending, PendingPhotoSend):
                reason = None
                if row is None or self.app.get_session_by_id(sid) is None:
                    reason = "the session has gone"
                elif row.get("state") == "exited":
                    reason = "the agent has exited"
                elif not pending.admits():
                    reason = "phone access changed"
                elif self.conversation_of(sid) != pending.conversation:
                    reason = "the session has changed"
                elif row.get("state") == "idle" and sid not in self.photo_send_tasks:
                    self.photo_send_tasks[sid] = asyncio.create_task(self.send_held_photo(sid, pending))
                if reason:
                    self.finish_photo_send(sid, reason)
                    pending = self.photo_sends[sid]
            if isinstance(pending, PhotoSendNotSent):
                if now - pending.at >= 600:
                    del self.photo_sends[sid]
                elif row is not None:
                    row["photo_send"] = {"state": "not sent", "reason": pending.reason}
            elif row is not None:
                row["photo_send"] = {"state": "waiting"}

    def held_photo_box(self, sid, pending):
        """Only a report after the last independent stroke can say that photo left the prompt."""
        fresh = True
        if pending.other_photo_ns is not None:
            # The mod replaces photo-box.json first and draft.json last, only when the box kind changes.
            # Check the final file before reading the box so a new timestamp cannot validate an old reading.
            try:
                folder = links.session_dir(self.links.root, pending.conversation)
                fresh = (folder / "draft.json").lstat().st_mtime_ns > pending.other_photo_ns
            except (OSError, links.Refused):
                fresh = False
        box = self.photo_box(sid, pending.conversation)
        return "stale" if box == "empty" and not fresh else box

    async def wait_for_photo_box(self, sid, asker):
        """Wait outside the pane lock for a settled prompt or the last reading at timeout."""
        pending = asker if isinstance(asker, PendingPhotoSend) else None
        deadline = time.monotonic() + PHOTO_BOX_SECONDS
        while asker.admits():
            box = self.held_photo_box(sid, pending) if pending else self.photo_box(sid, self.conversation_of(sid))
            if box in ("empty", "draft", "photos") or time.monotonic() >= deadline:
                return box
            await asyncio.sleep(SEND_POLL_SECONDS)

    async def photo_box_refusal(self, sid, pending):
        box = await self.wait_for_photo_box(sid, pending)
        if not pending.admits():
            return "phone access changed"
        return self.photo_box_reason(box, pending)

    @staticmethod
    def photo_box_reason(box, pending=None):
        """Only a hold can own photos already in the prompt."""
        if box == "draft":
            return PHOTO_DRAFT
        owns_photos = pending and pending.in_prompt and pending.other_photo_ns is None
        if box == "stale" or (box == "photos" and not owns_photos):
            return PHOTO_ALREADY_THERE
        if box not in ("empty", "photos"):
            return PHOTO_UNCHECKED
        if box == "empty" and pending and pending.in_prompt:
            return PHOTO_CLEARED
        return None

    async def place_held_photos(self, sid, pending):
        """Recheck the box next turn if this pass placed nothing and no held photo was cleared."""
        box_refusal = await self.photo_box_refusal(sid, pending)
        placed = False
        while pending.photos:
            if not pending.admits():
                return "phone access changed"
            name, parts = pending.photos[0]
            status, reply = await self._type_photo(sid, name, pending, parts, sending=True)
            if status != 200:
                if box_refusal and (placed or box_refusal == PHOTO_CLEARED) and reply["error"] in PHOTO_TURN_REFUSALS:
                    return box_refusal
                return reply["error"]
            pending.photos.pop(0)
            pending.in_prompt = True
            placed = True
            if not box_refusal:
                pending.other_photo_ns = None
        return box_refusal

    async def send_held_photo(self, sid, pending):
        try:
            async with self.photo_locks[sid]:
                if self.photo_sends.get(sid) is not pending:
                    return
                reason = await self.place_held_photos(sid, pending)
                if self.photo_sends.get(sid) is not pending:
                    return
                if reason in PHOTO_TURN_REFUSALS:
                    return
                if reason:
                    self.finish_photo_send(sid, reason)
                    return
                sent, reason = await self.submit_photo(sid, pending.words, pending.conversation, pending)
                if sent != "turn end" and self.photo_sends.get(sid) is pending:
                    self.finish_photo_send(sid, reason)
        except Exception as error:
            # A failed submit may already have reached the pane. Never retry it on the next rebuild.
            self.log("photo send failed", sid[:8], type(error).__name__)
            if self.photo_sends.get(sid) is pending:
                self.finish_photo_send(sid, "the Mac could not confirm the photo send")
        finally:
            self.photo_send_tasks.pop(sid, None)

    async def _type_photo(self, session_id, name, asker, parts, *, sending=False):
        """Types a phone's photo's path into a Claude Code session in one stroke -> (status, payload): an @ mention
        (phone_photo.stroke) for a photo of at most phone_photo.MENTION_BYTES, else a bracketed paste
        (phone_photo.paste).
        200 {"typed": false} for a deferred stroke, {"typed": true} once it landed; a refusal before the stroke or of a stroke
        iTerm2 answered it did not type, so the pane holds no path; or 504 when iTerm2 did not answer the stroke
        within ANSWER_KEY_SECONDS, which may be in the pane.
        The session's terminal, its state and its vim mode are read again right before it, since a dialog, an exit,
        another program or NORMAL mode may have come since the last rebuild, and the path would then go to a dialog,
        a shell or a program, or run as vim commands; it is typed only when they prove the agent holds its terminal
        (stroke_refusal). Those reads and the stroke wait for a prompt or answer typing into the pane (answer_locks)."""
        try:
            with phone_photo.PhotoFolder(make=False, parts=parts) as folder:
                present = phone_photo.is_photo(folder, name)
                size = os.stat(name, dir_fd=folder.fd, follow_symlinks=False).st_size if present else None
        except (phone_photo.FolderUnsafe, OSError):
            present = False
        if not present:
            return 409, {"error": "no such photo"}
        session = self.app.get_session_by_id(session_id)
        row = find_row(self.latest, session_id)
        if row is None or session is None:
            return 404, {"error": "the session has gone"}
        refusal = photo_refusal_in(self.latest, session_id)
        arriving = sending and not isinstance(asker, PendingPhotoSend)
        if arriving and refusal == "it is waiting on you":
            refusal = prompt_refusal({**row, "state": "idle"})
        if refusal:
            return 409, {"error": refusal}
        try:
            stroke = phone_photo.stroke if size <= phone_photo.MENTION_BYTES else phone_photo.paste
            text = stroke(name, parts)
        except phone_photo.Untypable as why:
            self.log("photo not typed", session_id[:8], str(why))
            return 500, {"error": "the photo folder's path cannot be typed"}
        if arriving and (row.get("state") in ("working", "blocked")
                         or isinstance(self.photo_sends.get(session_id), PendingPhotoSend)):
            return 200, {"typed": False}
        if arriving:
            await self.wait_for_photo_box(session_id, asker)
            if not asker.admits():
                return 503, {"error": "phone access changed"}
        # One prompt, answer or photo at a time per pane, so a photo never lands among a prompt's keys or before the
        # verdict on it.
        async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
            refusal = await self.pane_refusal(session, session_id, require_idle=sending,
                                              terminal_changed="its terminal changed; send the photo again")
            if refusal:
                status, reason = refusal
                if arriving and reason in PHOTO_TURN_REFUSALS:
                    return 200, {"typed": False}
                return status, {"error": reason}
            import iterm2.rpc
            landed = Landed()
            # Keep the pane's queue itself. A rebuild can retire it while typing awaits the terminal.
            names = None
            if parts == phone_photo.SHOT_PARTS:
                names = self.server.typed_shots.setdefault(session_id, deque(maxlen=SHOT_LIMIT))
            # A shot's report can arrive during the pane checks. Only this reading decides the submit.
            if arriving:
                box = self.photo_box(session_id, self.conversation_of(session_id))
                box_refusal = self.photo_box_reason(box)
            try:
                typed = await self.type_keys(session, session_id, [text], asker, landed=landed)
            except asyncio.CancelledError:
                if names is not None:
                    names.append(name)
                raise
            except iterm2.rpc.RPCException as error:
                # iTerm2 turned the write away as a malformed request: nothing is in the pane.
                self.log("photo refused", session_id[:8], str(error))
                return 409, {"error": f"iTerm2 refused the stroke: {error}"}
        if isinstance(typed, AnswerRefused):
            return 409, {"error": typed.reason}
        if names is not None and (landed.unanswered or typed == 1):
            names.append(name)
        if landed.unanswered:
            return 504, {"error": f"iTerm2 did not answer the stroke within {ANSWER_KEY_SECONDS} s; look at the pane"}
        if typed == 1:
            if arriving and box_refusal:
                return 200, {"typed": True, "reason": box_refusal}
            return 200, {"typed": True}
        if landed.refused == "SESSION_NOT_FOUND":
            return 404, {"error": "the session has gone"}
        if landed.refused:
            return 409, {"error": f"iTerm2 refused the stroke: {landed.refused}"}
        assert not asker.admits(), \
            f"type_keys typed nothing into {session_id[:8]} with no refusal and the asker admitted"
        return 503, {"error": "phone access changed"}

    async def prompt_refusal_now(self, session, session_id, strokes, asker):
        """Why the session takes no prompt as it stands now, logged, or None: its row's rules (prompt_refusal_in), and
        for a phone's lone Enter into Claude Code, the camera's Send, the pane itself, read once (pane_refusal). Asked
        once the prompt holds its pane's lock, after any wait for it: what typed meanwhile may have left the session
        waiting on you."""
        refusal = prompt_refusal_in(self.latest, session_id)
        if (refusal is None and isinstance(asker, FromGateway) and strokes == ["\r"]
                and find_row(self.latest, session_id).get("provider") in (None, "claude")):
            refused = await self.pane_refusal(session, session_id)
            refusal = refused[1] if refused else None
        if refusal:
            self.log("prompt refused", session_id[:8], refusal)
        return refusal

    def stash_refusal(self, session_id):
        row = agent_row(self.latest, session_id)
        if not row or row.get("provider") not in (None, "claude"):
            return AnswerRefused("not_claude", "only Claude Code can stash a draft")
        # A waiting question is exactly where Stash belongs. Keep the other foreground checks:
        # Ctrl+S can stop terminal output in a shell.
        reason = prompt_refusal({**row, "state": None} if row.get("state") == "blocked" else row)
        if reason:
            return AnswerRefused("takes_no_prompt", reason)
        if session_id in self.stashed:
            # Only the hook's UserPromptSubmit counts, never a clock inferred by observed_clocks.
            turn = row.get("turn_started")
            if session_id in self.clocks or turn is None or turn <= self.stashed[session_id]:
                return AnswerRefused("stash_held", "your earlier stash comes back after your next message")
        conversation = self.conversation_of(session_id)
        checks = links.checks_sends(self.links.root, conversation, time.time())
        if self.prompt_box(row, conversation, "prompt", checks) not in ("draft", "photos"):
            return AnswerRefused("nothing_to_stash", "no unsent text or photos confirmed in the prompt")
        return None

    async def stash(self, session, session_id, asker):
        """One Ctrl+S under the answer lock. A cancelled write can still have reached the pane."""
        if session is None:
            return AnswerRefused("session_gone", "the session has gone")

        async def before_write():
            refusal = self.stash_refusal(session_id)
            if refusal:
                return refusal
            pane = await self.pane_refusal(session, session_id, stash=True)
            if pane:
                return AnswerRefused("takes_no_prompt", pane[1])
            # The live reads yield to rebuilds and the box can empty while ps runs.
            return self.stash_refusal(session_id)

        landed = Landed()
        try:
            return await self.type_all(session, session_id, ["\x13"], asker, landed, before_write=before_write)
        finally:
            if landed.count or landed.unanswered:
                # The hook records milliseconds and publishes whole seconds. A tie proves no later submit.
                self.stashed[session_id] = round(round(landed.last_write, 3))

    async def act(self, session_id, verb, text, asker):
        """Does what the page or a phone asked of a session -> for an answer, a stash, a new prompt or raw keys, AnswerRefused
        when not all its keys were typed, or None once they were, which the route reports: DRAFT_HELD with none typed
        for keys sent to a Claude prompt that holds unsent text, and for a new prompt the verdict on it (type_prompt),
        or with none typed why the session takes no prompt now (takes_no_prompt) or that a cut-off one may still be in
        its box (left_hold); a banner's Reply posts a notice only for the code `draft`; nothing reads what another verb
        returns."""
        asked = time.monotonic()
        if not asker.admits():
            self.log(f"phone action dropped {session_id[:8]} {verb}")
            return AnswerRefused("access_changed", "phone access changed")
        # Before the pane is looked up, so a notice's Reply to a closed pane
        # is logged as refused too.
        if verb == "prompt":
            refusal = prompt_refusal_in(self.latest, session_id)
            if refusal:
                self.log("prompt refused", session_id[:8], refusal)
                return AnswerRefused("takes_no_prompt", refusal)
        session = self.app.get_session_by_id(session_id)
        if verb == "stash":
            async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
                refused = await self.stash(session, session_id, asker)
                if refused:
                    self.log("stash refused", session_id[:8], refused.reason)
                else:
                    self.log("stash", session_id[:8], repr("\x13"))
                return refused
        if verb == "send":
            strokes = keystrokes(text or "")
        if verb == "prompt":
            # prompt_refusal_in found the row among the agents.
            strokes = prompt_keystrokes(find_row(self.latest, session_id), text or "")
        if session is None:
            # A row can outlive the session it names: the page holds a
            # snapshot. Say so in the Script Console rather than pretending
            # the action worked.
            print(f"sidebar: {verb} on {session_id}: gone", flush=True)
            return AnswerRefused("session_gone", "the session has gone")
        if verb == "resume":
            await self.resume(session, session_id, asker)
            return
        if verb == "answer":
            return await self.answer_from_card(session, session_id, text, asker)
        if verb == "bring":
            self.trips.leave(session_id, self.active_session_id())
        if verb in ("focus", "bring"):
            cause = Handoff.FOCUS if verb == "focus" else Handoff.BRING
            refusal = await self.focus_session(session, cause, asker)
            if refusal:
                return refusal
        elif verb == "return":
            origin = self.app.get_session_by_id(
                self.trips.back(session_id, self.active_session_id()) or "")
            if origin is None:
                print(f"sidebar: return from {session_id}: stayed", flush=True)
                return
            await self.activate(origin, Handoff.RETURN, asker)
        elif verb == "send":
            # Keys sent to a prompt are an answer by another road: a card's Cmd+Enter, a banner's button. One at a time
            # per pane with prompts and answers, so they read the box the prompt before them left.
            async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
                row = find_row(self.latest, session_id)
                if answer_was_cut(standing_question(row), self.answered.get(session_id)):
                    return CUT_ANSWER
                held = self.draft_refusal(row, session, session_id, asker, verb)
                refused = held or await self.type_into_box(session, session_id, strokes, asker)
            if refused:
                return refused
        elif verb == "prompt":
            # One prompt or answer at a time per pane, so each reads the prompt box the one before it left, and the
            # session as it left it: the one before may have left it waiting on you.
            async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
                refusal = await self.prompt_refusal_now(session, session_id, strokes, asker)
                if refusal:
                    return AnswerRefused("takes_no_prompt", refusal)
                refused = (self.left_hold(session, session_id, strokes, asker, asked)
                           or await self.type_prompt(session, session_id, strokes, asker))
                if refused is None and strokes[-1:] == ["\r"]:
                    self.cut_off.discard(session_id)
            if refused:
                return refused
        elif verb == "close":
            # Forced: the page has already asked for a second click, and
            # iTerm2's own "a job is running" prompt would then ask a third
            # time, behind the panel, for every agent pane.
            self.log(handoff_line(f"close pane {session_id[:8]}", Handoff.CLOSE, asker))
            await session.async_close(force=True)
        print(f"sidebar: {verb} on {session_id}: ok", flush=True)

    async def focus_session(self, session, cause, asker):
        # Off with the click, not at the next poll two seconds on.
        self.unseen.seen(session.session_id)
        await self.reveal_hotkey_window(session, cause, asker)
        if not asker.admits():
            self.log(f"phone action dropped {session.session_id[:8]} {cause.value}")
            return AnswerRefused("access_changed", "phone access changed")
        await self.activate(session, cause, asker)
        await self.rebuild()

    async def focus_draft(self, session):
        """A slow handoff or a pane closing must not delay or replace the refusal or the banner."""
        try:
            await self.focus_session(session, Handoff.DRAFT, FROM_MAC)
        except Exception as error:  # noqa: BLE001 -- the answer stays held even when focus fails
            self.log(f"draft focus failed {session.session_id[:8]}: {error!r}")

    async def focus_changed(self, _connection, change):
        """iTerm2 says the keyboard moved: one daemon.log line, so a move with no cause line beside it was not the
        daemon's."""
        event = change.WhichOneof("event")
        if event == "window":
            window = change.window
            status = WINDOW_FOCUS.get(window.window_status)
            if status in ("window-key", "window-current"):
                self.window_focus[window.window_id] = "key"
            elif status == "window-resigned":
                self.window_focus[window.window_id] = "resigned"
        self.log(focus_line(change))
        # App handles this notification first. Publish its new focus without waiting for a layout change or poll.
        self._push_frame(frontmost_changed=event == "application_active")

    async def activate(self, session, cause, asker):
        """Give `session` the keyboard, its tab and window brought forward, after a daemon.log line naming the
        Handoff that asked: the one place the daemon activates a session."""
        self.log(handoff_line(f"activate {session.session_id[:8]}", cause, asker))
        await session.async_activate(select_tab=True, order_window_front=True)

    async def reveal_hotkey_window(self, session, cause, asker):
        """The key toggles the window. Only a resign on an auto-hiding window says it is hidden."""
        import iterm2
        window = session.tab.window if session.tab else None
        if window is None:
            self.log("hotkey skipped", session.session_id[:8], "no window")
            return
        wid = window.window_id
        async with self.hotkey_lock:
            if not await window.async_get_variable("isHotkeyWindow"):
                self.log("hotkey skipped", wid, "not a hotkey window")
                return
            focus = self.window_focus.get(wid, "unknown")
            if focus != "resigned":
                self.log("hotkey skipped", wid, focus)
                return
            profiles = await iterm2.PartialProfile.async_query(self.connection, properties=HOTKEY_FIELDS)
            hotkeys = [p.all_properties for p in profiles if p.all_properties.get("Has Hotkey")]
            if len(hotkeys) > 1:
                # The window flag alone cannot tell which profile's key would toggle it.
                self.log("hotkey skipped", wid, "multiple hotkey profiles")
                return
            if hotkeys and hotkeys[0].get("HotKey Window AutoHides") != 1:
                self.log("hotkey skipped", wid, "profile does not auto-hide")
                return
            argv = hotkey_summon(hotkeys)
            if argv is None:
                self.log("hotkey window hidden and no profile hotkey to press")
                return
            # A window can become key while the profile query is in flight.
            if self.window_focus[wid] != "resigned":
                self.log("hotkey skipped", wid, self.window_focus[wid])
                return
            if not asker.admits():
                return
            self.log(handoff_line("hotkey press", cause, asker))
            presser = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.DEVNULL,
                                                           stderr=asyncio.subprocess.PIPE)
            _, err = await presser.communicate()
            if presser.returncode:
                self.log("hotkey press refused", err.decode(errors="replace").strip()[:200])
                return
            self.window_focus[wid] = "key"
            # The window rolls in before the session can take the focus.
            await asyncio.sleep(0.3)

    async def resume(self, session, session_id, asker):
        """Type the resume command at the prompt of the pane the agent died in.

        Re-checked against the last rebuild, not the page's copy: the page
        can be seconds old, and a second click must find the first one held.
        """
        row = next((row for row in self.rows if row["session_id"] == session_id), None)
        if row is None or not resumable(row, self.rows, self.resuming):
            self.log("resume refused", session_id[:8])
            return
        command = resume_command(row["path"], row["provider"], row["conversation"])
        self.resuming[session_id] = (time.monotonic(), row["job_name"])
        typed = 0
        try:
            typed = await self.type_keys(session, session_id, [command + "\n"], asker)
            # type_keys said why in the log.
            typed = 0 if isinstance(typed, AnswerRefused) else typed
        finally:
            # A rebuild may already have dropped it.
            if not typed:
                self.resuming.pop(session_id, None)
        if not typed:
            return
        # In front, since the conversation the click asked for reopens in this pane.
        if asker.admits():
            await self.activate(session, Handoff.RESUME, asker)
        self.log("resume", session_id[:8], command)
        await self.rebuild()

    def read_past(self):
        """The History Sessions tab's rows: conversations written to lately that have no
        card now. Read on request, off the loop: it lists every project
        folder Claude Code keeps."""
        live_paths = {row["path"] for row in self.rows if row.get("path")}
        self.past = past.rows(past.PROJECTS_DIR, time.time(), live_paths, set(self.live_sessions))
        return self.past

    def read_activity(self, days):
        """The activity report of the last `days` days. Read on request, off the loop, one at
        a time: a cold week reads every transcript and rollout written in it, and an open
        that waits behind another then reads only what changed since. What it read is kept
        in ACTIVITY_FILE, so the first open after a restart reads only what changed too. Git
        is asked for commits on every read, and a git that failed is logged each time."""
        path = os.path.join(STATUS_DIR, ACTIVITY_FILE)
        with self.activity_lock:
            if self.activity_cache is None:
                self.activity_cache = self._kept_activity(path)
            read_at = {log: key for log, (key, _) in self.activity_cache.items()}
            out = activity.report(activity.PROJECTS_DIR, activity.SESSIONS_DIR, days, time.time(),
                                  self.activity_cache)
            for problem in out["commit_problems"]:
                self.log(f"activity: commits in {problem['path']} not counted, {problem['error']}")
            if {log: key for log, (key, _) in self.activity_cache.items()} != read_at:
                try:
                    write_private(path, activity.kept(self.activity_cache, activity.local_zone()))
                except OSError as failure:
                    self.log(f"activity: {path} not written: {failure}")
            return out

    def _kept_activity(self, path):
        """What the last daemon kept of each log: an empty cache when it kept nothing, and when
        this daemon cannot trust the file, which the log then says once, with the reason.
        Starting cold costs one slow read; figures counted another way would be wrong all week."""
        try:
            data = Path(path).read_bytes()
        except FileNotFoundError:
            return {}
        except OSError as failure:
            reason = f"cannot be read: {failure}"
        else:
            try:
                return activity.parse_kept(data, activity.local_zone())
            except ValueError as failure:
                reason = str(failure)
        self.log(f"activity: {path} not used, {reason}; reading every log again")
        return {}

    def reopen(self, kind, path, conversation, asker):
        """Open a past row again in a new tab: a cs session through cs, a
        conversation through claude. Refused with the reason, as ValueError,
        unless the row is in the last reading as the page got it."""
        row = next((r for r in self.past if r["kind"] == kind and r["path"] == path
                    and r["conversation"] == conversation), None)
        if row is None:
            raise ValueError("not in the last reading; open the fold again")
        if not os.path.isdir(path):
            raise ValueError("its directory is gone")
        command = CS_RESUME if kind == "cs" else resume_command(path, "claude", conversation)
        if command is None:
            raise ValueError("nothing to resume")
        asker.dispatch(self.open_tab_and_type(path, command, asker))

    async def place_ports(self, rows, table, started, args, codex_jobs):
        """Put on each row the TCP ports its card shows: the listeners its
        agent's process tree holds, and those its agent left running outside
        it. Every row gets the key; one with none has an empty list.

        A session's tree starts at its card's agent and at each Codex job its
        Claude session has running, which runs outside that tree. The agents'
        and the jobs' own sockets, and the daemon's, are not listed. lsof is
        read at most once every PORTS_READ_SECONDS, off the loop; each rebuild
        places that reading over its own process listing, so a listener whose
        process exited since leaves its card at once.
        """
        roots = {row["agent_pid"]: row["session_id"] for row in rows if row["agent_pid"]}
        by_conversation = {row["conversation"]: row["session_id"] for row in rows if row["conversation"]}
        for job in codex_jobs:
            if job["pid"] and job["status"] in ("queued", "running") and job["session"] in by_conversation:
                roots.setdefault(job["pid"], by_conversation[job["session"]])
        agents = set(roots)
        hidden = agents | {os.getpid()}
        trees = {pid: session for root, session in roots.items() for pid in tree_pids(table, root, agents)}
        now = time.monotonic()
        if self.listening_at is None or now - self.listening_at >= PORTS_READ_SECONDS:
            self.listening_at = now
            try:
                self.listening, self.inherited, unread = await asyncio.to_thread(
                    self.read_listeners, started, trees, hidden)
            except ports.Refused as failure:
                self.listening = None
                if str(failure) != self._listening_failure:
                    self._listening_failure = str(failure)
                    self.log("ports not read:", failure)
            else:
                self._listening_failure = None
                for pid, error in unread:
                    self.log(f"ports: could not read the environment of pid {pid}, so no card shows its ports:", error)
            self.stopped = set()
        reading = self.listening or {}
        processes = {pid: {"started_at": started[pid], "command": args[pid], "program": foreground_command(args[pid])}
                     for pid, _ in reading if pid in started and pid in args}
        cards = ports.by_card(reading, processes, trees,
                              {row["agent_pid"]: (row["session_id"], row["started_at"])
                               for row in rows if row["agent_pid"]}, hidden)
        self.ports = {(p["pid"], p["port"], p["started_at"]): p for listed in cards.values() for p in listed}
        for row in rows:
            row["ports"] = cards.get(row["session_id"], [])

    def read_listeners(self, started, trees, hidden):
        """-> (the listener reading place_ports keeps, the agents named by
        the environments it read, (pid, error) for each environment that
        could not be read). Runs on a worker thread.

        A listener's start comes off this rebuild's listing, taken just
        before; one that began after it waits for the next reading. Only a
        listener outside every card's tree has its environment read, and a
        process already asked is not asked again, so each failure is given
        once. A listener whose environment cannot be read names no agent; one
        whose process exited before it was read is left out. Raises
        ports.Refused when lsof cannot be run or read.
        """
        try:
            # lsof exits 1 when nothing matches, and also when it could not
            # inspect some process; what it printed is the reading either way.
            found = subprocess.run(ports.LISTENERS, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            raise ports.Refused(f"could not run lsof: {error}") from error
        try:
            listeners = ports.parse_listeners(found.stdout)
        except ValueError as error:
            raise ports.Refused(f"could not read lsof: {error}") from error
        reading, inherited, gone, unread = {}, {}, set(), []
        for (pid, port), listener in listeners.items():
            if pid in hidden or pid not in started:
                continue
            key = (pid, started[pid])
            if pid not in trees and key not in inherited and key not in gone:
                if key in self.inherited:
                    inherited[key] = self.inherited[key]
                else:
                    try:
                        inherited[key] = ports.inherited_agent(pid)
                    except (OSError, ValueError) as error:
                        # macOS says EINVAL alike for a pid that is gone and
                        # one it will not read; signal 0 tells them apart.
                        try:
                            os.kill(pid, 0)
                        except ProcessLookupError:
                            gone.add(key)
                            continue
                        except PermissionError:
                            pass
                        inherited[key] = None
                        unread.append((pid, error))
            if key in gone:
                continue
            reading[(pid, port)] = {**listener, "started_at": started[pid], "agent": inherited.get(key)}
        return reading, inherited, unread

    def labels(self):
        """Session id -> the name its card shows, as of the last frame."""
        return {row["session_id"]: row["label"] for group in self.latest.get("groups", []) for row in group["rows"]}

    def stop_port(self, pid, port, started_at, asker):
        """SIGTERM to the process holding `port`, once it is checked to be the
        one a card showed: a listener of the last reading not already sent a
        Stop, no card's agent since, still listening there, and started when
        it was. A pid is reused, so the start is what tells the same process
        from another. Raises ports.Refused with the reason for anything else;
        nothing escalates. The ports are read again STOP_READ_SECONDS later,
        and the frame that reading changes is pushed. The checks take seconds,
        so the asker's admission is read again at the kill.
        """
        key = (pid, port, started_at)
        listener = self.ports.get(key)
        if listener is None:
            raise ports.Refused("not in the last reading")
        if key in self.stopped:
            raise ports.Refused("already stopping")
        agent = next((r["session_id"] for r in self.rows if r.get("agent_pid") == pid), None)
        if agent is not None:
            label = self.labels().get(agent)
            raise ports.Refused(f"{label}'s agent" if label else "a card's agent")
        try:
            holder = subprocess.run(ports.holder_check(pid, port), capture_output=True, text=True, timeout=5)
            if not ports.holds(holder.stdout, pid):
                raise ports.Refused(f"no longer listening on :{port}")
            began = subprocess.run(["/bin/ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                                   timeout=5, env={**os.environ, "LC_ALL": "C"})
        except (OSError, subprocess.SubprocessError) as error:
            raise ports.Refused(f"could not check: {error}") from error
        start = process_start(began.stdout)
        if start is None:
            raise ports.Refused("already gone")
        if start != started_at:
            raise ports.Refused(f"pid {pid} is another program now")
        # kill(0) and kill(-1) signal whole groups; the route takes no such pid,
        # and this is the line that would send it.
        if pid <= 1:
            raise ports.Refused(f"pid {pid} is no single process")
        AdmissionCheck(asker)()
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError as error:
            raise ports.Refused("already gone") from error
        except PermissionError as error:
            raise ports.Refused("not yours to stop") from error
        self.stopped.add(key)
        self.log("stop-port", pid, f":{port}", listener["program"])
        self.loop.call_soon_threadsafe(self.loop.call_later, STOP_READ_SECONDS, self.read_ports_again)

    def read_ports_again(self):
        """Read the ports at the next rebuild, and run that rebuild now."""
        self.listening_at = None
        asyncio.ensure_future(self.rebuild_or_report())

    def show_path(self, session_id, path, asker):
        """Reveal only an entry named on this card in the last complete frame."""
        shown = (entry["path"] for group in self.frame()["groups"] for row in group["rows"]
                 if row["session_id"] == session_id
                 for entry in row.get("usage", {}).get("disk", {}).get("paths", ()))
        if path not in shown:
            raise ValueError("path not in the last reading")
        item = Path(path)
        try:
            mode = item.lstat().st_mode
        except FileNotFoundError:
            raise ValueError("no longer there") from None
        except OSError as error:
            raise ValueError(f"could not show {path}: {error}") from error
        # A hidden directory cannot be selected in its parent.
        if item.name.startswith(".") and not item.suffix and stat.S_ISDIR(mode):
            command = ["/usr/bin/open", "-a", "Finder", path]
        else:
            command = ["/usr/bin/open", "-R", path]
        self.log(handoff_line("Finder", Handoff.SHOW_PATH, asker))
        try:
            subprocess.run(command, check=True, timeout=update.OPEN_TIMEOUT, capture_output=True, text=True)
        except subprocess.CalledProcessError as failed:
            raise ValueError(f"could not show {path}: {failed.stderr.strip()}") from failed
        except (subprocess.TimeoutExpired, OSError) as failed:
            raise ValueError(f"could not show {path}: {failed}") from failed

    def open_port(self, pid, port, started_at, asker):
        """Open http://localhost:<port> in the default browser, for a listener a
        card showed in the last reading. The daemon builds the URL from the
        port it checked, so the URL is never the page's to choose."""
        if (pid, port, started_at) not in self.ports:
            raise ports.Refused("not in the last reading")
        url = f"http://localhost:{port}"
        self.log(handoff_line("browser", Handoff.OPEN_PORT, asker))
        try:
            subprocess.run(["open", url], check=True, timeout=update.OPEN_TIMEOUT, capture_output=True, text=True)
        except subprocess.CalledProcessError as failed:
            raise ports.Refused(f"could not open {url}: {failed.stderr.strip()}") from failed
        except (subprocess.TimeoutExpired, OSError) as failed:
            raise ports.Refused(f"could not open {url}: {failed}") from failed

    async def open_tab_and_type(self, path, command, asker):
        """A new tab in `path`, and the command typed once its shell is up.

        The profile sets the directory, so the path never crosses a shell.
        iTerm2 has no setting for text to type at start, so the daemon waits
        for the pane's job to be a shell, bounded: a shell that takes longer
        than SHELL_WAIT to appear gets nothing typed, and the log says so.
        """
        if not asker.admits():
            self.log(f"phone reopen dropped {path}")
            return
        import iterm2
        profile = directory_profile(path)
        window = self.app.current_terminal_window
        if window is None:
            self.log(handoff_line("new window", Handoff.REOPEN, asker))
            window = await iterm2.Window.async_create(self.connection, profile_customizations=profile)
            tab = window.current_tab if window else None
        else:
            self.log(handoff_line("new tab", Handoff.REOPEN, asker))
            tab = await window.async_create_tab(profile_customizations=profile)
        session = tab.current_session if tab else None
        if session is None:
            self.log("reopen failed: no tab", path)
            return
        typed = await self.type_at_shell(session, command, asker)
        if typed is None:
            self.log("reopen: no shell prompt after", f"{SHELL_WAIT:.0f}s in", path)
        elif isinstance(typed, AnswerRefused):
            self.log("reopen refused", path, typed.reason)
        elif typed:
            if asker.admits():
                await self.activate(session, Handoff.REOPEN, asker)
            self.log("reopen", path, command)

    async def type_at_shell(self, session, command, asker):
        """Type `command` and Enter into a new pane once its job is a shell -> how many strokes landed, AnswerRefused
        when type_keys refused them, or None when no shell showed within SHELL_WAIT. iTerm2 has no setting for text
        to type at start."""
        waited = 0.0
        while waited < SHELL_WAIT:
            job = await session.async_get_variable("jobName")
            if isinstance(job, str) and os.path.basename(job).lstrip("-") in SHELLS:
                # Through the one place the daemon types; a fresh pane has no
                # row yet, so no rule refuses it.
                return await self.type_keys(session, session.session_id, [command + "\n"], asker)
            await asyncio.sleep(SHELL_POLL)
            waited += SHELL_POLL
        return None

    def start_offer(self, open_now):
        """At start, before the first write of layout.json: offer the windows it saved none of whose panes is in
        `open_now`, and take the file as the Keeper's baseline. Windows the offer file could not take stay in
        layout.json, and file_unfiled() tries again at each rebuild."""
        self.offer, self.unfiled, lines = layout.offer_at_start(Path(STATUS_DIR), open_now, write_private)
        # offer_at_start's last line says why when windows were not filed.
        self._unfiled_said = lines[-1] if self.unfiled is not None else None
        for line in lines + self.layout_keeper.load(self.offer, self.unfiled):
            self.log(line)

    def file_unfiled(self):
        """File the closed windows the start could not offer, if any; a failure is said once per distinct error."""
        if self.unfiled is None:
            return
        with self.offer_lock:
            try:
                self.offer = layout.file_offer(Path(STATUS_DIR), self.offer, self.unfiled, write_private)
            except OSError as failure:
                line = layout.unfiled_line(Path(STATUS_DIR), self.unfiled, failure)
                if line != self._unfiled_said:
                    self.log(line)
                self._unfiled_said = line
                return
            self.layout_keeper.filed(self.unfiled)
            self.log(f"layout: {len(self.unfiled.windows)} closed windows filed as the offer")
            self.unfiled, self._unfiled_said = None, None

    async def keep_layout(self):
        """File the closed windows not yet offered, then read the windows as iTerm2 shows them and write
        layout.json when they changed. A read or a write that fails is said once and tried again at the next
        rebuild; the panel goes on either way."""
        self.file_unfiled()
        try:
            windows = await self.read_layout()
        # Any failure here, a window closing mid-read included, costs one rebuild's layout, never the panel.
        except Exception as error:               # noqa: BLE001
            line = f"layout: not read: {error!r}"
            if line != self._layout_failure:
                self.log(line)
            self._layout_failure = line
            return
        self._layout_failure = None
        line = self.layout_keeper.keep(windows, time.time(), time.monotonic())
        if line:
            self.log(line)

    async def read_layout(self):
        """The windows as layout.json keeps them: each tab's split tree from tab.root, each pane's size in cells
        and what the rebuild's row says of it, each window's frame. tab.root leaves out the panes a maximized pane
        hides; layout.tab_kept decides that tab's tree from the file."""
        rows = {row["session_id"]: row for row in self.rows}
        on_file = self.layout_keeper.on_file()

        def kept_tab(tab):
            kept, line = layout.tab_kept(node(tab.root), {session.session_id for session in tab.minimized_sessions},
                                         on_file)
            if line and line not in self._minimized_said:
                self._minimized_said.add(line)
                self.log(line)
            return tab.tmux_connection_id is not None, kept

        def node(item):
            import iterm2
            if isinstance(item, iterm2.session.Splitter):
                return layout.joined(item.vertical, [node(child) for child in item.children])
            return layout.pane_of(item.session_id, item.grid_size.width, item.grid_size.height,
                                  rows.get(item.session_id))

        windows = []
        for window in self.app.terminal_windows:
            frame, hotkey = await asyncio.gather(window.async_get_frame(),
                                                 window.async_get_variable("isHotkeyWindow"))
            kept = layout.window_of((frame.origin.x, frame.origin.y, frame.size.width, frame.size.height),
                                    bool(hotkey), [kept_tab(tab) for tab in window.tabs])
            if kept is not None:
                windows.append(kept)
        return tuple(windows)

    def take_offer(self, named, check=None):
        """The offer whose layout.identity() is `named`, taken for a Restore or a Dismiss, and its windows out of
        layout.json, under the offer lock; see _take."""
        with self.offer_lock:
            if check is not None:
                check()
            return self._take(named)

    def _take(self, named):
        """The offer whose layout.identity() is `named`, taken for a Restore or a Dismiss, and its windows out of
        layout.json.
        Raises layout.Refused when there is none, or when layout.json cannot be written (the offer stands, filed
        again), and layout.Changed when another stands, which the next frame offers instead."""
        try:
            offer = layout.take_offer(Path(STATUS_DIR), named)
        except layout.Changed as changed:
            self.offer = changed.current
            raise
        except layout.Refused:
            self.offer = None
            raise
        # Before any window opens or a Dismiss is answered: a restart from here on offers none of them again.
        try:
            self.layout_keeper.forget(offer)
        except OSError as failure:
            refusal = f"layout: {self.layout_keeper.path} not written, the offer stands: {failure}"
            try:
                layout.put_back(Path(STATUS_DIR), offer, write_private)
            except OSError as lost:
                # The offer is in no file now: its windows wait as unfiled ones do, kept in layout.json and filed
                # again at each rebuild.
                self.offer = None
                self.unfiled = offer if self.unfiled is None else layout.Layout(
                    offer.saved, offer.windows + self.unfiled.windows)
                self.layout_keeper.hold(offer)
                raise layout.Refused(f"{refusal}; it was not filed again, and each rebuild tries: {lost}") from None
            self.offer = offer
            raise layout.Refused(refusal) from None
        self.offer = None
        return offer

    def dismiss_windows(self, named):
        """Drop the offer of the windows iTerm2 closed, the one `named` names. Raises layout.Refused when there is
        none, or another."""
        offer = self.take_offer(named)
        self.log(f"restore: dismissed {layout.counts(offer)['windows']} closed windows")

    async def restore_windows(self, asker, named):
        """Rebuild the windows iTerm2 closed, as the offer saved them, and resume each agent pane's conversation
        -> what it did, for the page; the log gets the same. Raises layout.Refused when there is no offer: a
        second Restore, or one after Dismiss, opens nothing."""
        check = AdmissionCheck(asker)
        offer = self.take_offer(named, check)
        live = {row["conversation"] for row in self.rows
                if row.get("conversation") and row["agent_state"] not in ("exited", None)}
        planned = await asyncio.to_thread(layout.plan, offer.windows, live, str(Path.home()),
                                          resume_command, transcript_saved)
        screens = await self.read_screens()
        made, opened, stopped = [], [], None
        for window in offer.windows:
            try:
                await self.make_window(window, planned, screens, made, opened, check)
            except PhoneAccessChanged:
                stopped = "phone access changed"
                break
            # iTerm2 refusing a window, a split, a layout or a frame: what opened stays, is reported and typed
            # into, and the answer says where it stopped.
            except Exception as error:           # noqa: BLE001
                stopped = repr(error)
                break
        # One pane's failed RPC leaves that pane a shell, never the others unreported.
        typed = await asyncio.gather(*(self.type_at_shell(session, plan.command, asker)
                                       for session, _, plan in made if plan.command), return_exceptions=True)
        outcomes = iter(typed)
        resumed, shells = 0, []
        for _, pane, plan in made:
            because = plan.shell_because
            if plan.command:
                landed = next(outcomes)
                because = (f"typing failed: {landed!r}" if isinstance(landed, BaseException)
                           else f"no shell prompt after {SHELL_WAIT:.0f} s" if landed is None
                           else "typing refused" if isinstance(landed, AnswerRefused) or not landed else None)
                resumed += because is None
            if because:
                shells.append({"path": pane.path, "reason": because})
        done = {"windows": len(opened), "window_ids": opened, "panes": len(made), "resumed": resumed, "shells": shells,
                "stopped": stopped}
        self.log(f"restore: {done['windows']} windows, {done['panes']} panes, {resumed} agents resumed")
        for shell in shells:
            self.log(f"restore: {shell['path'] or 'a pane with no directory'} left a shell: {shell['reason']}")
        if stopped:
            self.log(f"restore stopped: {stopped}")
        return done

    async def make_window(self, window, planned, screens, made, opened, check):
        """One closed window again: its tabs in order, each split as saved, each pane in the directory its plan
        names and sized as saved, then its frame where a display still shows it. Adds the window's id to `opened`
        and (session, saved pane, its PanePlan) to `made` for each pane as soon as iTerm2 makes them, so a later
        failure loses none of them."""
        import iterm2
        created = None
        for tab_node in window.tabs:
            first = layout.panes(tab_node)[0]
            profile = directory_profile(planned[first.session].directory)
            check()
            if created is None:
                self.log(handoff_line("new window", Handoff.RESTORE, check.asker))
                created = await iterm2.Window.async_create(self.connection, profile_customizations=profile)
                if created is None:
                    raise RuntimeError("iTerm2 opened no window")
                opened.append(created.window_id)
                tab = created.current_tab
            else:
                tab = await created.async_create_tab(profile_customizations=profile)
            sessions, steps = [tab.current_session], layout.splits(tab_node)
            made.append((tab.current_session, first, planned[first.session]))
            for step in steps:
                check()
                sessions.append(await sessions[step.source].async_split_pane(
                    vertical=step.vertical, profile_customizations=directory_profile(planned[step.pane.session].directory)))
                made.append((sessions[-1], step.pane, planned[step.pane.session]))
            saved = [first, *(step.pane for step in steps)]
            sizes = {session.session_id: pane for session, pane in zip(sessions, saved)}
            await self.size_panes(tab.tab_id, sizes, check)
        if layout.on_display(window.frame, screens):
            x, y, width, height = window.frame
            check()
            await created.async_set_frame(iterm2.util.Frame(iterm2.util.Point(x, y), iterm2.util.Size(width, height)))

    async def size_panes(self, tab_id, saved, check):
        """Give each pane of the tab its saved columns and rows. `saved` maps a session id to its saved pane.
        Set on the tab as iTerm2 lists it after the splits, whose tree is what the layout update sends."""
        import iterm2
        await self.app.async_refresh()
        check()
        tab = self.app.get_tab_by_id(tab_id)
        for session in tab.root.sessions:
            pane = saved[session.session_id]
            session.preferred_size = iterm2.util.Size(pane.columns, pane.rows)
        await tab.async_update_layout()

    async def read_screens(self):
        """The displays now, as (x, y, width, height) from the bottom left of the main screen; [] when they could
        not be read, which the log says, and every window is then left to iTerm2 to place."""
        try:
            reader = await asyncio.create_subprocess_exec(
                "/usr/bin/osascript", "-l", "JavaScript", "-e", SCREENS_PROGRAM,
                stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            out, err = await asyncio.wait_for(reader.communicate(), SCREENS_TIMEOUT)
        except (OSError, asyncio.TimeoutError) as failure:
            self.log(f"restore: displays not read: {failure!r}")
            return []
        try:
            screens = json.loads(out)
            if reader.returncode or not isinstance(screens, list) or not all(isinstance(s, list) and len(s) == 4 and all(
                    isinstance(v, (int, float)) and not isinstance(v, bool) for v in s) for s in screens):
                raise ValueError(err.decode(errors="replace").strip()[:200] or out.decode(errors="replace")[:200])
        except ValueError as failure:
            self.log(f"restore: displays not read, osascript exited {reader.returncode}: {failure}")
            return []
        return [tuple(screen) for screen in screens]

    def read_context(self, session_id):
        """What fills the session's context, by /context on a fork. Blocks for
        seconds: the server runs it off the loop."""
        path, conversation = context_target(self.rows, session_id)
        self.log("context", session_id[:8], conversation[:8])
        return self.context_reads.run(session_id, path, conversation)

    def draft_refusal(self, row, session, session_id, asker, verb):
        """Return DRAFT_HELD and log it if an answer or keys sent to a prompt would join unsent text, else None.

        Claude Code holds a question while its prompt box has unsent text, and the keys would go into that text.
        Only the session's own mod can say what the box holds; without its report the keys are typed, and the
        log notes a missing report for answers. A Codex or omp row is never asked.
        """
        # Phone photos alone hold these keys as unsent text does, so whether the mod checks prompts is not asked.
        prompt_box = self.prompt_box(row, self.conversation_of(session_id), verb, checks=False)
        return self.draft_hold(prompt_box, session, session_id, asker, verb, after_photos=False)

    def conversation_of(self, session_id):
        """The Claude conversation the session runs, which names its links folder, or None when no row says."""
        return next((r.get("conversation") for r in self.rows if r["session_id"] == session_id), None)

    def prompt_box(self, row, conversation, verb, checks):
        """What the session's mod last said its prompt box holds (links.draft_state, phone photos alone only where
        `checks`), or None for keys Claude Code never holds (checks_draft): any key into a Codex or omp row, raw keys
        while no prompt waits."""
        if not checks_draft(row, verb):
            return None
        return links.draft_state(self.links.root, conversation, time.time(), checks)

    def draft_hold(self, prompt_box, session, session_id, asker, verb, after_photos):
        """DRAFT_HELD, logged, for keys that would join unsent text, else None: a draft holds every key, and phone
        photos alone hold every key but those that may go in after them (`after_photos`), a new prompt that is not a
        slash command, which type_prompt checks once it ends in Enter."""
        if prompt_box == "draft" or (prompt_box == "photos" and not after_photos):
            self.log("answer refused", session_id[:8], "draft")
            self.show_box(session, asker)
            return DRAFT_HELD
        if prompt_box == "unknown" and verb != "prompt":
            self.log(f"answer {session_id[:8]}: no draft report")
        return None

    def left_hold(self, session, session_id, strokes, asker, asked):
        """LEFT_HELD, logged, for a new prompt that may join the text of one cut off before its Enter, else None. What a
        Claude session's mod reports of its box is not asked: a report comes a moment after the box changes. The
        refusal is said once, so the prompt sent again goes in: you have been told to look, and nothing here can see
        that you did. It counts only while the phone that asked is admitted and its route still waits: well within
        ANSWER_SECONDS of `asked`. A phone whose connection drops before the reply reaches it still spends it. A lone
        Enter submits what the box holds, on purpose."""
        if session_id not in self.cut_off or strokes == ["\r"]:
            return None
        if asker.admits() and time.monotonic() - asked < ANSWER_SECONDS - HEARD_MARGIN_SECONDS:
            self.cut_off.discard(session_id)
        self.log("prompt refused", session_id[:8], LEFT_HELD.reason)
        self.show_box(session, asker)
        return LEFT_HELD

    def show_box(self, session, asker):
        """Brings a pane whose prompt box held keys back to the front when the Mac asked; a phone never moves the
        keyboard. Not awaited, so the refusal goes out first."""
        if asker is FROM_MAC:
            asyncio.ensure_future(self.focus_draft(session))

    async def type_all(self, session, session_id, strokes, asker, landed, *, before_write=None):
        """Types an answer's, a new prompt's or raw keys' strokes -> None once iTerm2 has answered that every one is
        in the pane, or why not: type_keys' refusal, with none typed, or what `landed`, which counts them, says of the
        rest (Landed.shortfall)."""
        import iterm2.rpc
        malformed = None
        try:
            typed = await self.type_keys(session, session_id, strokes, asker, pause=0.05, landed=landed,
                                         before_write=before_write)
            if isinstance(typed, AnswerRefused):
                return typed
        except iterm2.rpc.RPCException as error:
            # iTerm2 turned a stroke away as a malformed request: those before it stay in the pane.
            malformed = error
        refused = landed.shortfall(len(strokes), malformed)
        if refused and refused.code == "iterm2_refused":
            self.log("typing cut", session_id[:8], refused.reason)
        return refused

    async def type_into_box(self, session, session_id, strokes, asker):
        """type_all for a new prompt or raw keys. Text cut off before its Enter may stay in the prompt box, so the
        session joins self.cut_off however the typing ends, a cancel included. Keys sent to a question count too: it
        may have closed before they went in."""
        # A mod report can disappear between the photo's check and type_prompt's own read.
        if isinstance(asker, PhotoSubmit) and strokes[-1:] != [QUEUED_ENTER]:
            return AnswerRefused("takes_no_prompt", PHOTO_UNCHECKED)
        landed = Landed()
        try:
            return await self.type_all(session, session_id, strokes, asker, landed)
        finally:
            # Two strokes are a text and its Enter (keystrokes); one alone is an Enter, or text sent without one.
            if len(strokes) > 1 and landed.count < len(strokes) and (landed.count or landed.unanswered):
                self.cut_off.add(session_id)

    async def type_prompt(self, session, session_id, strokes, asker):
        """Types a new prompt -> None once typed, or why not: DRAFT_HELD before any key while the prompt box holds
        unsent text; for a box the session's mod checks, what checked_prompt answers; for any other, what type_all
        answers. Every prompt that submits goes
        through the check where the mod can make it but a slash command and a shell command ("!") into an empty box; a
        lone Enter into a box read empty submits nothing, so it is typed as it comes, and so is any prompt into a
        session whose mod cannot check."""
        row = find_row(self.latest, session_id)
        conversation = self.conversation_of(session_id)
        # Read once: the mod's word that it checks decides both how phone photos read and whether the prompt is checked.
        checks = links.checks_sends(self.links.root, conversation, time.time())
        prompt_box = self.prompt_box(row, conversation, "prompt", checks)
        # A slash command is never checked: one that runs as a fork raises no prompt.submit, so no verdict would come.
        # After phone photos it is no command but text, so the photos hold it as unsent text does.
        command = bool(strokes) and strokes[0].startswith("/")
        held = self.draft_hold(prompt_box, session, session_id, asker, "prompt", after_photos=not command)
        if held:
            return held
        # Nor is a prompt that starts with "!" into an empty box: Claude Code runs it as a shell command and raises no
        # prompt.submit. After phone photos it is plain text, checked as any.
        shell = prompt_box == "empty" and bool(strokes) and strokes[0].startswith("!")
        submits = strokes[-1:] == ["\r"] and not (prompt_box == "empty" and strokes == ["\r"])
        if not command and not shell and prompt_box in ("photos", "empty") and submits and checks:
            return await self.checked_prompt(session, session_id, conversation, strokes, asker)
        return await self.type_into_box(session, session_id, strokes, asker)

    async def checked_prompt(self, session, session_id, conversation, strokes, asker):
        """Types a prompt whose Enter the session's mod checks against send.json -> None once the mod says Claude Code
        took it; DRAFT_HELD's code and words, typed counting the strokes now in the pane, when the mod dropped it, as it
        drops a submit that holds more than these strokes after phone photos, the box then keeping their text; type_all's
        refusal, but for an Enter iTerm2 did not answer, which the mod's verdict judges as any other; or "unanswered"
        when no verdict lands within SEND_SECONDS of the Enter. send.json goes first,
        so a write that fails types nothing. It is taken back only where no Enter of this prompt can reach the mod
        unjudged: type_all stopped before the Enter, or a verdict that says sent. Every other way out leaves
        it for the mod to check an Enter that may still come: a verdict that says not sent, which may be on your own
        ctrl+x enter while the panel's is on its way, no verdict in time, and a cancel or an exception once type_keys
        is called, since a write may have reached the pane."""
        nonce = secrets.token_hex(16)
        links.write_send(self.links.root, conversation, nonce, "".join(strokes[:-1]), time.time() + ANSWER_SECONDS)
        strokes = strokes[:-1] + [QUEUED_ENTER]
        refused = await self.type_into_box(session, session_id, strokes, asker)
        if refused and refused.typed < len(strokes):
            links.clear_send(self.links.root, conversation, nonce)
            return refused
        deadline = time.time() + SEND_SECONDS
        while (verdict := links.send_verdict(self.links.root, conversation, nonce)) is None:
            if time.time() >= deadline:
                self.log("prompt unanswered", session_id[:8])
                return AnswerRefused("unanswered", f"the session's mod did not say within {SEND_SECONDS} s whether "
                                                   "Claude Code took the prompt; look at the pane", len(strokes))
            await asyncio.sleep(SEND_POLL_SECONDS)
        if verdict["sent"]:
            links.clear_send(self.links.root, conversation, nonce)
            return None
        self.log("prompt dropped", session_id[:8], verdict["reason"])
        self.show_box(session, asker)
        return AnswerRefused(DRAFT_HELD.code, DRAFT_HELD.reason, len(strokes))

    async def answer_from_card(self, session, session_id, text, asker):
        """Type the keys that pick the option clicked on a card, if its question still stands -> why its keys
        were not all typed, or None once they were.

        One answer at a time per session: the page offers a set's next step as soon as a step is clicked, and that
        click's arrows would land among the keys still being typed. It waits for the typing to end, past a reply
        the route gave up waiting for too, and is then checked against the question and step as they stand.
        """
        async with self.answer_locks.setdefault(session_id, asyncio.Lock()):
            return await self._answer_now(session, session_id, text, asker)

    async def _answer_now(self, session, session_id, text, asker):
        """answer_from_card once no other answer types into the session.

        Checked against the last rebuild, not the page's copy, and remembered,
        so a second click types nothing until a different question stands.
        """
        row = find_row(self.latest, session_id)
        standing = standing_question(row)
        click = text if isinstance(text, phone_push.Click) else None
        voice = text if isinstance(text, phone_voice.Click) else None
        voice_steps = [] if voice else None
        hand = asker if isinstance(asker, taskmaster_duty.Hand) else None

        async def check_voice():
            current = find_row(self.latest, session_id)
            if (not current or current.get("provider") != voice.provider
                    or voice_question(current) != voice.question):
                return AnswerRefused("replaced", "another question stands now")

        async def check_notice():
            # A rebuild may replace the question while tmux is answering.
            current = standing_question(find_row(self.latest, session_id))
            if not self.server.sidebar.push.holds(click.notice) or current != click.notice.question:
                return UNKNOWN_NOTICE
            if click.notice.spent:
                return ANSWERED_FROM_CARD

        if click:
            refusal = await check_notice()
            if refusal:
                self.log("answer refused", session_id[:8], refusal.code)
                return refusal
            text = click.text()
        if voice:
            refusal = await check_voice()
            if refusal:
                self.log("answer refused", session_id[:8], refusal.code)
                return refusal
        keys = answer_click(text, standing, self.answered.get(session_id), (row or {}).get("provider"),
                            hand=hand, voice_steps=voice_steps)
        # Asked before the click is remembered: a key a remote pane may not
        # take now leaves the question open to the next click.
        if isinstance(keys, AnswerRefused):
            self.log("answer refused", session_id[:8], keys.code)
            return keys
        refusal = typing_refusal(row, keys)
        if refusal:
            self.log("answer refused", session_id[:8], "remote_pane")
            return AnswerRefused("remote_pane", refusal)
        held = self.draft_refusal(row, session, session_id, asker, "answer")
        if held:
            return held
        # Remembered before the typing, as `resume` holds its click: each click
        # is its own task, and a second one lands in the pauses between strokes.
        before = self.answered.get(session_id)
        if (hand or voice) and "set" in standing:
            self.answered[session_id] = {**standing, "typed": len(standing["set"]) + 1}
        else:
            self.answered[session_id] = next_answered(standing, before)
        landed = Landed()

        async def check_hand():
            hand.typed = landed.count > 0
            await hand.check()

        try:
            check = check_voice if voice else check_notice if click else check_hand if hand else None
            refused = await self.type_all(session, session_id, keys, asker, landed, before_write=check)
        finally:
            if click and (landed.count or landed.unanswered):
                click.notice.spent = True
            if hand and (landed.count or landed.unanswered):
                hand.typed = True
                hand.whole = landed.count + landed.unanswered == len(keys)
            # Only a click that typed nothing is forgotten: keys already in the pane belong to this answer,
            # and a next click would type over them. Counted as they land, since a phone's Forget cancels
            # this task in a pause between two keys; a key sent and not yet answered may be in the pane too.
            # A Hand's walk cut short is forgotten as well: the card's first step goes back to the first question.
            forgotten = landed.count == 0 and not landed.unanswered or hand and "set" in standing and not hand.whole
            if forgotten and before is None:
                self.answered.pop(session_id, None)      # a rebuild may have dropped it meanwhile
            elif forgotten:
                self.answered[session_id] = before
            elif "options" in standing and not (hand and "set" in standing) and session_id in self.answered:
                # Only a complete step can be followed by another. Replaying a digit can undo a tick,
                # and skipping the rest of a step can submit a question with no pick.
                if not landed.unanswered and voice_steps and landed.count in voice_steps:
                    self.answered[session_id] = {**standing, "typed": voice_steps.index(landed.count) + 1}
                elif landed.unanswered or landed.count < len(keys):
                    self.answered[session_id]["cut_off"] = True
        if refused is None:
            self.log("answer", session_id[:8], "voice" if voice else "notice" if click else repr("".join(keys)))
        elif click or voice:
            self.log("answer refused", session_id[:8], refused.code)
        return refused

    async def tmux_servers_here(self, tables, here, local_panes):
        """The (socket, pid) of each tmux server on this machine: the default
        server, whose panes are `local_panes` (a pair whose socket is None,
        from a tmux too old to name it, as well), and each other one these
        connections name under this machine's name whose socket here answers
        with that pid. A socket's answer, a pid or none, holds for
        TMUX_SOCKET_SECONDS whatever pid a connection names, so a connection
        costs this machine one tmux client per socket per hold."""
        default = {(pane["socket"], pane["server"]) for pane in local_panes.values()}
        named = {table["socket"] for table in tables.values()
                 if table["host"] == here and table["socket"] is not None
                 and (table["socket"], table["server"]) not in default}
        now = time.monotonic()
        self._tmux_answers = {socket_path: (pid, asked) for socket_path, (pid, asked) in self._tmux_answers.items()
                              if now - asked < TMUX_SOCKET_SECONDS}
        for socket_path in named - self._tmux_answers.keys():
            self._tmux_answers[socket_path] = (await asyncio.to_thread(tmux_server_pid, socket_path), now)
        return default | {(socket_path, pid) for socket_path, (pid, _) in self._tmux_answers.items()
                          if pid is not None}

    async def read_tmux_tables(self, ids):
        """Each of these tmux connections' own pane table, asked through iTerm2.
        One that cannot be read is left out and said once."""
        import iterm2

        tables = {}
        try:
            connections = await iterm2.async_get_tmux_connections(self.connection)
        except Exception as error:                   # noqa: BLE001
            self.log("tmux connections not read:", repr(error))
            return tables
        now = time.monotonic()
        # One that did not answer is left alone for a while: a link that is
        # down would cost its limit on every rebuild, and every local card
        # would wait behind it.
        wanted = [one for one in connections if one.connection_id in ids
                  and now - self._tmux_unread.get(one.connection_id, -TMUX_RETRY_SECONDS) >= TMUX_RETRY_SECONDS]
        # Together: a slow link to another machine must not hold up the
        # others, and none may hold a rebuild longer than its own limit.
        answers = await asyncio.gather(
            *(asyncio.wait_for(one.async_send_command(TMUX_TABLE_COMMAND), TMUX_TABLE_SECONDS)
              for one in wanted), return_exceptions=True)
        for one, answer in zip(wanted, answers):
            if isinstance(answer, BaseException):
                if one.connection_id not in self._tmux_unread:
                    self.log(f"tmux connection {one.connection_id!r} not read: {answer!r}")
                self._tmux_unread[one.connection_id] = now
            else:
                self._tmux_unread.pop(one.connection_id, None)
                tables[one.connection_id] = parse_tmux_table(answer)
        self._tmux_unread = {one: at for one, at in self._tmux_unread.items() if one in ids}
        return tables

    async def read_terminal_font(self):
        """Keep the default profile's font for shell names that ask for it.
        On a failure the snapshot says None, and the settings sheet says it
        was not read."""
        try:
            profile = await iterm2.PartialProfile.async_get_default(self.connection, ["Normal Font"])
            self.terminal_font = terminal_font(profile.normal_font)
        except Exception as error:                   # noqa: BLE001
            self.log("terminal font not read:", repr(error))
            return
        if self.terminal_font is None:
            self.log("terminal font refused:", repr(profile.normal_font))

    async def read_terminal_background(self):
        """Keep the background of the session in front of the key window, for
        the panel to paint itself from. With no session in front the last one
        read stands; a failed read leaves None, never the colour before it,
        and each kind of failure is logged once."""
        session_id = self.active_session_id()
        if session_id is None:
            return
        try:
            profile = await self.app.get_session_by_id(session_id).async_get_profile()
            theme = (await self.app.async_get_theme()
                     if profile.use_separate_colors_for_light_and_dark_mode else ())
            self.terminal_background = terminal_background(profile, theme)
        except Exception as error:                   # noqa: BLE001
            self.terminal_background = None
            if repr(error) != self._background_failure:
                self._background_failure = repr(error)
                self.log("terminal background not read:", repr(error))
            return
        self._background_failure = None

    def link_end(self, pane):
        """One card as a link end: its frame row's facts plus the agent's own session id."""
        frame_row = next((r for g in self.latest.get("groups", []) if g["name"] == "AGENTS"
                          for r in g["rows"] if r["session_id"] == pane), None)
        inner = next((r for r in self.rows if r["session_id"] == pane), None)
        if frame_row is None or inner is None:
            return None
        return {"pane": pane, "agent": inner.get("conversation"), "provider": frame_row.get("provider") or "claude",
                "label": card_label(frame_row), "state": frame_row.get("state"),
                "depth": frame_row.get("depth", 0), "worktree_of": frame_row.get("worktree_of"),
                "in_front": frame_row.get("in_front"), "rollout": inner.get("rollout"), "colour": frame_row.get("colour"),
                "host": frame_row.get("host")}

    def link(self, source_pane, target_pane):
        """Two Claude cards become partners; any other two get a one-shot hand-off -> the frame; raises links.Refused."""
        if not load_settings()["links"]:
            raise links.Refused(LINKS_OFF)
        source, target = self.link_end(source_pane), self.link_end(target_pane)
        now = time.time()
        ready = lambda agent: links.is_ready(self.links.root, agent, now)
        partnered = self.partners.partnered()
        if source and target and source["provider"] == "claude" and target["provider"] == "claude":
            reason = partners.refusal(source, target, partnered, self.partners.labels(), ready)
            if reason:
                raise links.Refused(reason)
            made = self.partners.make(source, target, now)
            self.log(f"partner {made.id[:8]} made {source['label']} + {target['label']}")
            self.latest["partners"] = self.partners.frames()
            return {"partnership": next(f for f in self.partners.frames() if f["id"] == made.id)}
        for one in (source, target):
            if one and one["pane"] in partnered:
                raise links.Refused(partners.linked_with(one["label"], self.partners.labels()[one["pane"]]))
        reason = links.refusal(source, target, self.links.sources(), ready)
        if reason:
            raise links.Refused(reason)
        end = lambda e: links.End(e["pane"], e["agent"], e["provider"], e["label"], e.get("rollout"), e.get("colour"))
        made = self.links.open(end(source), end(target), now)
        self.log(f"link {made.id[:8]} asked {source['label']} -> {target['label']}")
        self.latest["links"] = self.links.frames()
        return next(f for f in self.links.frames() if f["id"] == made.id)

    def partner_end(self, pane):
        """A partnered card as partners.step reads it: link_end's facts plus what its partner's profile shows."""
        one = self.link_end(pane)
        inner = next((r for r in self.rows if r["session_id"] == pane), None)
        if one is None or inner is None:
            return None
        task = inner.get("task") or {}
        return {**one, "model": inner.get("model"), "cwd": inner.get("path"), "branch": inner.get("branch"),
                "task": task.get("title") if not task.get("done") else None,
                "todos": [t.get("subject") for t in inner.get("tasks") or [] if t.get("status") != "completed"],
                "context": inner.get("context"), "working_since": inner.get("working_since"),
                "idle_since": inner.get("idle_since"), "blocked_since": inner.get("blocked_since"),
                "transcript": inner.get("transcript")}

    def step_partners(self, on):
        """Moves each partnership on; with linking off, unties every one first."""
        ends = {pane: self.partner_end(pane) for pane in self.partners.partnered()}
        now = time.time()
        if not on:
            for upper, _ in self.partners.pairs():
                self.log(self.partners.untie(upper, now, LINKS_TURNED_OFF, ends))
        for line in self.partners.step(ends, now):
            self.log(line)
        self.latest["partners"] = self.partners.frames()

    def untie(self, pane):
        """Ends the partnership the card is in; raises links.Refused when it is in none."""
        self.log(self.partners.untie(pane, time.time()))
        self.latest["partners"] = self.partners.frames()

    def review(self, pane):
        """Hands the card's partner a review of the change in the card's folder; raises links.Refused when it
        cannot go."""
        if not load_settings()["links"]:
            raise links.Refused(LINKS_OFF)
        ends = {one: self.partner_end(one) for one in self.partners.partnered()}
        asker = ends.get(pane)
        head = git_head(asker["cwd"]) if asker else None
        self.log(self.partners.review(ends, pane, head, time.time()))
        self.latest["partners"] = self.partners.frames()

    async def shot_reply(self, pane, name):
        """Resolve the current AGENTS row on the loop, then read its own conversation off the loop."""
        row = next((r for g in self.latest["groups"] if g["name"] == "AGENTS"
                    for r in g["rows"] if r["session_id"] == pane), None)
        if row is None:
            return 404, {"error": "no such session"}
        conversation = next((r.get("conversation") for r in self.rows if r["session_id"] == pane), None)
        typed = tuple(self.server.typed_shots.get(pane, ()))
        if not conversation or row.get("provider") not in (None, "claude") or name not in typed:
            return 404, {"error": "no such shot"}
        return await asyncio.to_thread(read_shot_reply, self.links.root, conversation, typed, name)

    async def step_shots(self, agents, conversations):
        """Only this pane's own conversation can report its shots, even with Link cards off."""
        history = self.server.typed_shots
        for pane in history.keys() - {row["session_id"] for row in agents}:
            del history[pane]
        ready = set()
        now = time.time()
        for row in agents:
            if row.get("provider") not in (None, "claude"):
                continue
            pane = row["session_id"]
            conversation = conversations.get(pane)
            key = pane, conversation
            if conversation and await asyncio.to_thread(shot_ready, self.links.root, conversation, now):
                ready.add(key)
            # Either plain write may be incomplete. Never carry a held verdict into a second miss.
            row["shot_replies"] = key in ready or key in self.shot_ready_rows
            if not history.get(pane) or not conversation:
                continue
            shots = await asyncio.to_thread(read_shots, self.links.root, conversation, tuple(history[pane]))
            if shots:
                row["shots"] = shots
        self.shot_ready_rows = ready

    def step_links(self, on):
        """Moves each open link on from what its ends filed, and says on every card
        why it cannot link whatever the other card is. With linking off, every open
        link ends and every card says linking is off."""
        alive = {row.get("conversation") for row in self.rows if row.get("conversation")}
        if not on:
            for line in self.links.end_all(time.time(), LINKS_TURNED_OFF):
                self.log(line)
        for line in self.links.step(time.time(), alive, codex.asked_reply):
            self.log(line)
        self.latest["links"] = self.links.frames()
        now = time.time()
        ready = lambda agent: links.is_ready(self.links.root, agent, now)
        labels = self.partners.labels()
        for group in self.latest["groups"]:
            for frame_row in group["rows"]:
                pane = frame_row["session_id"]
                end = self.link_end(pane) if on and group["name"] == "AGENTS" else None
                if not on:
                    frame_row["link_refusal"] = LINKS_OFF
                elif pane in labels:
                    frame_row["link_refusal"] = partners.linked_with(card_label(frame_row), labels[pane])
                elif end:
                    frame_row["link_refusal"] = links.own_refusal(end, ready)
                else:
                    frame_row["link_refusal"] = "only Claude, Codex and omp sessions can link"

    async def step_remote(self):
        """Reads each Claude session's Remote Control off the loop and puts `remote` on every row: "on" while its
        bridge is connected, else None. What the card's mark shows."""
        pids = {row["session_id"]: row["agent_pid"] for row in self.rows
                if row.get("provider") == "claude" and row.get("agent_pid")}
        readings = await asyncio.to_thread(remote.read_all, remote.SESSIONS_DIR, pids, time.time())
        for line in self.remote_faults.new(readings, pids):
            self.log(line)
        for group in self.latest["groups"]:
            for row in group["rows"]:
                reading = readings.get(row["session_id"])
                row["remote"] = "on" if reading is not None and reading.state == "on" else None

    def log(self, *words):
        """Say it in the Script Console and in a file beside the status files.

        The console cannot be read from a shell, and a notice's life is a
        chain of processes whose failures are otherwise invisible.
        """
        line = " ".join(str(w) for w in words)
        print("sidebar: " + line, flush=True)
        try:
            with open(os.path.join(STATUS_DIR, "daemon.log"), "a", encoding="utf-8") as fh:
                fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
        except OSError:
            pass

    async def sweep_notices(self):
        """Take down every notice a previous daemon left standing.

        Their senders died with it, or die on their own once they notice, and
        a banner whose reply has nowhere to go is worse than none.
        """
        argv = notify_argv(NOTIFIER_APP, "ALL", "", "clear", None)
        if not os.access(argv[0], os.X_OK):
            return
        try:
            sweeper = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await sweeper.wait()
        except OSError as error:
            self.log(f"sweeping notices: {error!r}")

    async def notify(self, session_id, kind, not_answered=None):
        """Post one session's notice, or take a standing one down. `not_answered`, the reason a button of its
        last notice typed nothing, makes it a plain notice that says so.

        The sender stays alive until the notice is acted on and then prints
        what happened; that answer is turned into an action on the session.
        Silent when the bundle is not installed -- install.sh builds it, and
        a panel that works everywhere else should not stop because a notice
        cannot be sent. It says so once so the reason is findable in the
        Script Console.
        """
        if not notify_wanted(kind, session_id, self.active_session_id(),
                             self.app.app_active):
            return
        if kind == "clear":
            if self.notices.standing(session_id):
                self.log("notice down", session_id[:8])
            self.notices.clear(session_id)
            return
        row = find_row(self.latest, session_id) or {}
        if notifies_itself(row):
            return
        question = row.get("question")
        argv = notify_argv(NOTIFIER_APP, session_id, row.get("label", ""), kind, question,
                           remote=bool(row.get("host")), refusal=row.get("remote_refusal"), not_answered=not_answered)
        if argv is None:
            return
        if not os.access(argv[0], os.X_OK):
            if not self.notifier_missing_said:
                self.notifier_missing_said = True
                self.log(f"no notifier at {NOTIFIER_APP}; run install.sh")
            return
        await self.notices.retire(session_id)
        try:
            poster = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
        except OSError as error:
            self.log(f"notify {kind} on {session_id}: {error!r}")
            return
        self.notices.replace(session_id, poster, kind, question)
        self.log("notice up", session_id[:8], kind,
                 "not answered" if not_answered else "question" if question else "plain")
        asyncio.ensure_future(self.answer(session_id, poster))

    async def notify_switch(self, name, why):
        """Say that the daemon changed the login, since nobody clicked anything.

        The sender takes its notice down when it exits, so it is left running
        and reaped when the notice is dismissed.
        """
        argv = switch_notice_argv(NOTIFIER_APP, name, why)
        if not load_settings()["notify"] or not os.access(argv[0], os.X_OK):
            return
        try:
            poster = await asyncio.create_subprocess_exec(
                *argv,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL)
        except OSError as error:
            self.log(f"notify switch: {error!r}")
            return
        asyncio.ensure_future(poster.wait())

    async def answer(self, session_id, poster):
        """Read the sender's lines and act on each, for whichever notice.

        macOS hands every response for the bundle to one running sender, so
        a line may answer another session's notice; the id it names says
        which, and that notice's own sender is then taken down. The question
        is checked again against the row as it is NOW, not as it was when
        the notice went up: a button for a prompt the user has since
        answered in the terminal must send nothing. Nor does one pressed
        while a Claude prompt holds unsent text, which act refuses: a notice
        that says why takes its place.
        """
        while True:
            line = (await poster.stdout.readline()).decode("utf-8", "replace").strip()
            if not line:
                break
            target = response_target(line, session_id)
            asked = self.notices.asked_of(target, poster) if target == session_id else self.notices.asked(target)
            if asked is None:
                self.log("notice answered", target[:8], line, "but nothing stands for it")
                continue
            kind, question = asked
            if target != session_id:
                # Waited for: a notice posted for the target before its own sender has gone is taken down with it.
                await self.notices.retire(target)
            standing = standing_question(find_row(self.latest, target))
            if kind == "blocked" and standing != question:
                self.log("notice answered", target[:8], "but its question has gone")
                question = None
            verb, text = notify_response(line, kind, question)
            self.log("notice answered", target[:8], line, "->", verb, repr(text))
            if verb is None:
                continue
            try:
                refused = await self.act(target, verb, text, FROM_MAC)
                if refused is not None and refused.code == DRAFT_HELD.code:
                    await self.notify(target, kind, not_answered=refused.reason)
            except Exception as error:               # noqa: BLE001
                self.log(f"acting on a notice for {target}: {error!r}")
        await poster.wait()
        self.notices.forget(session_id, poster)

    async def watch_layout(self):
        import iterm2

        try:
            async with iterm2.LayoutChangeMonitor(self.connection) as monitor:
                while True:
                    await monitor.async_get()
                    await self.rebuild_or_report()
        except Exception as error:                   # noqa: BLE001
            # Losing this only costs instant window and tab updates -- poll
            # still runs -- but say so rather than dying at GC time with an
            # unretrieved task exception.
            print(f"sidebar: layout monitor stopped, falling back to polling "
                  f"every {POLL_SECONDS}s: {error!r}", flush=True)

    async def watch_state(self, variable):
        """Rebuild the moment a hook writes its state into any pane."""
        import iterm2

        try:
            async with iterm2.VariableMonitor(self.connection, iterm2.VariableScopes.SESSION,
                                              variable, "all") as monitor:
                while True:
                    await monitor.async_get()
                    # Not awaited: the monitor queues what arrives meanwhile,
                    # and a write taken only after the rebuild would cost a
                    # rebuild of its own rather than fold into one more.
                    asyncio.ensure_future(self.rebuild_or_report())
        except Exception as error:                   # noqa: BLE001
            print(f"sidebar: {variable} monitor stopped, falling back to polling "
                  f"every {POLL_SECONDS}s: {error!r}", flush=True)

    async def watch_filed_state(self, directory=None, *, filed=None):
        """Rebuild the moment a hook files a state: one that no terminal
        carries writes no variable, so no monitor sees it change."""
        directory = directory or HOOK_STATE_DIR
        try:
            # The hook makes the directory at its first filing, which may be
            # after the daemon starts.
            os.makedirs(directory, mode=0o700, exist_ok=True)
            handle = os.open(directory, os.O_RDONLY)
        except OSError as error:
            print(f"sidebar: cannot watch {directory}, falling back to polling "
                  f"every {POLL_SECONDS}s: {error!r}", flush=True)
            return
        queue = select.kqueue()
        changed = asyncio.Event()

        def woke():
            queue.control(None, 8, 0)
            changed.set()
        loop = asyncio.get_running_loop()
        try:
            queue.control([select.kevent(handle, filter=select.KQ_FILTER_VNODE,
                                         flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                                         fflags=select.KQ_NOTE_WRITE)], 0, 0)
            loop.add_reader(queue.fileno(), woke)
            # Compare against the stamps from before the first rebuild. A rename
            # during startup can already be in the first scan after registration.
            if filed is None:
                filed = {}
            while True:
                changed.clear()
                # The hook keeps each session's working state and lock here
                # too, rewritten on every event; only a filing is news.
                now = await asyncio.to_thread(filed_stamps, directory)
                if now != filed:
                    filed = now
                    await self.rebuild_or_report()
                await changed.wait()
        except Exception as error:                   # noqa: BLE001
            print(f"sidebar: {directory} watch stopped, falling back to polling "
                  f"every {POLL_SECONDS}s: {error!r}", flush=True)
        finally:
            loop.remove_reader(queue.fileno())
            queue.close()
            os.close(handle)

    def account_op(self, op, request, check):
        """Add the live login, switch to or rename a stored one, then read accounts now.

        Runs in the server's worker thread, not on the loop, so the reading
        that follows is made here directly.
        """
        if op == "read":
            # The reload button: a person asking for fresh figures wants a
            # fresh answer about releases too, not tomorrow's.
            self.check_release()
            return self.meters.read_now(time.time(), check)
        if op == "add":
            result = self.meters.add(time.time())
        elif op == "rename":
            result = self.meters.rename(request["account_id"], request["alias"])
        else:
            result = self.meters.switch(request["account_id"], time.time(), check)
        try:
            check()
        except PhoneAccessChanged:
            # The change above stands and is answered; only the reading after it is dropped.
            return result
        self.meters.tick(time.time(), False, *self.models_for_switching())
        return result

    def models_for_switching(self):
        """The families switching should count, and those a switch target is
        judged on, a superset: (None, None) before the first rebuild has said
        which sessions there are. Each call records what the sessions use
        now, which the hold measures from."""
        if self.last_ok is None:
            return None, None
        now = time.time()
        models, self.models_seen = held_models(model_use(self.latest, now), self.models_seen, now)
        return models, None if models is None else models | recent_models(self.models_seen, now)

    async def watch_disk(self):
        """Start with the first complete frame. Only the child walks the session folders."""
        await self.read_once.wait()
        while True:
            started = time.monotonic()
            try:
                await self.disk.refresh(self.log)
            except Exception as error:               # noqa: BLE001
                self.disk.warn(f"disk reading failed: {error!r}", self.log)
            await asyncio.sleep(max(0, started + disk_use.INTERVAL - time.monotonic()))

    async def watch_accounts(self):
        """Read account usage in the background; rebuild picks the result up.

        Every reading is Keychain and network IO that can take seconds, so it
        runs in a thread: on the event loop it would stall the heartbeat and
        flag the whole panel stale.
        """
        while True:
            try:
                auto = load_settings()["auto_switch"]
                events = await asyncio.to_thread(self.meters.tick, time.time(), auto, *self.models_for_switching())
                for event in events:
                    self.log(switch_log_line(event))
                    if event["kind"] == "switched":
                        await self.notify_switch(event["name"], event["why"])
            except Exception as error:               # noqa: BLE001
                print(f"sidebar: account meters failed: {error!r}", flush=True)
            await asyncio.sleep(ACCOUNT_TICK_SECONDS)

    async def sweep_status(self):
        """Clear dead sessions' status files, on the account loop's cadence."""
        while True:
            try:
                await asyncio.to_thread(sweep_status_dir, time.time())
                # Not before a rebuild has said which sessions have a card.
                if self.healthy():
                    await asyncio.to_thread(sweep_state_dir, time.time(),
                                            set(self.live_sessions), HOOK_STATE_DIR)
            except Exception as error:               # noqa: BLE001
                print(f"sidebar: status sweep failed: {error!r}", flush=True)
            await asyncio.sleep(ACCOUNT_TICK_SECONDS)

    async def rebuild_or_report(self):
        try:
            await self.rebuild()
        except Exception as error:               # noqa: BLE001
            # Reaches iTerm2's log via the webview "logger" handler is not
            # available here, so print -- the Script Console shows it.
            print(f"sidebar: rebuild failed: {error!r}", flush=True)
            return
        # After the rows it reads, and not awaited: a window read never holds up the next rebuild. One at a
        # time, since a burst of state changes asks after each rebuild.
        if self._layout_task is None or self._layout_task.done():
            self._layout_task = asyncio.ensure_future(self.keep_layout())

    async def poll(self):
        while True:
            await asyncio.sleep(POLL_SECONDS)
            await self.rebuild_or_report()

    def check_release(self):
        """Ask the mirror once, off the loop, and put the answer where the next
        page connect and the next rebuild both find it. A check that cannot
        answer offers nothing."""
        mirror = update.origin(VERSION_FILE.parent)
        self.repository = update.repository_page(mirror)
        self.update = update.offer(update.check(mirror=mirror) if mirror else None, version())
        if self.update:
            print(f"sidebar: release {self.update} is on the mirror", flush=True)
            self.latest["update"] = self.update
        else:
            self.latest.pop("update", None)

    async def watch_releases(self):
        """Once at start, then daily: is there a newer release on the mirror?
        The reload button asks in between.
        """
        while True:
            await asyncio.to_thread(self.check_release)
            await self.rebuild_or_report()
            await asyncio.sleep(RELEASE_CHECK_SECONDS)


async def start_serving(server, bridge, token, endpoint):
    """Listen, take the first reading, then say where at `endpoint`. -> the port.

    Said only once a reading has worked, so a script never takes the empty
    list a daemon starts with for "no sessions". When the first one fails,
    the first later rebuild that works says it.
    """
    port = await server.start()
    await bridge.rebuild_or_report()

    def say_where():
        try:
            write_endpoint(endpoint, port, token, os.getpid())
        except OSError as error:
            # The panel works without it; only a script waiting on a session cannot.
            print(f"sidebar: could not write {endpoint}: {error}", flush=True)

    async def say_where_once_read():
        await bridge.read_once.wait()
        say_where()

    if bridge.read_once.is_set():
        say_where()
    else:
        asyncio.ensure_future(say_where_once_read())
    return port


async def main(connection):
    import iterm2
    import iterm2.tool

    here = Path(__file__).resolve().parent
    token = secrets.token_urlsafe(24)

    claude_dir, claude_json = accounts.claude_paths(os.environ, str(Path.home()), os.path.exists)
    meters = accounts.AccountMeters(accounts.STORE_PATH, accounts.PANEL_SERVICE,
                                    accounts.live_item(), claude_json, claude_dir=claude_dir,
                                    log=lambda line: bridge.log(line))

    def open_github(page, check):
        # The browser that opens takes the keyboard.
        bridge.log(handoff_line("browser", Handoff.GITHUB, check.asker))
        return update.open_github(update.origin(here), page, check)

    sidebar = Sidebar(
        token=token,
        page_path=here / "page.html",
        snapshot_fn=lambda: bridge.frame(),
        action_fn=lambda session_id, verb, text, asker: asker.dispatch(
            bridge.act(session_id, verb, text, asker)),
        accounts_fn=lambda op, request, check: bridge.account_op(op, request, check),
        update_fn=lambda check: update.take(here, bridge.update, check),
        statusline_fn=lambda: statusline.install(CLAUDE_SETTINGS, BRIDGE, STATUS_DIR),
        hand_over_fn=lambda: statusline.drop_cc_status(CLAUDE_SETTINGS),
        context_fn=lambda session_id: bridge.read_context(session_id),
        past_fn=lambda: bridge.read_past(),
        activity_fn=lambda days: bridge.read_activity(days),
        reopen_fn=lambda kind, path, conversation, asker: bridge.reopen(kind, path, conversation, asker),
        stop_port_fn=lambda pid, port, started_at, asker: bridge.stop_port(pid, port, started_at, asker),
        open_port_fn=lambda pid, port, started_at, asker: bridge.open_port(pid, port, started_at, asker),
        show_path_fn=lambda session_id, path, asker: bridge.show_path(session_id, path, asker),
        link_fn=lambda source, target: bridge.link(source, target),
        untie_fn=lambda pane: bridge.untie(pane),
        review_fn=lambda pane: bridge.review(pane),
        github_fn=open_github,
        photo_fn=lambda session_id, name, asker, **options: bridge.type_photo(session_id, name, asker, **options),
        shot_reply_fn=lambda session_id, name: bridge.shot_reply(session_id, name),
        log_fn=lambda line: bridge.log("page error", line),
        keyboard_log_fn=lambda line: bridge.log(line),
        # Waits on the loop from the server's worker thread: the windows are made there.
        restore_fn=lambda asker, named: asyncio.run_coroutine_threadsafe(
            bridge.restore_windows(asker, named), bridge.loop).result(),
        dismiss_fn=lambda named: bridge.dismiss_windows(named),
    )
    server = Server(sidebar, health_fn=lambda: bridge.healthy(),
                    restart_fn=lambda: asyncio.ensure_future(bridge.stop_and_restart()))
    bridge = Bridge(connection, server, meters)
    sidebar.duty = bridge.duty
    bridge.loop = asyncio.get_running_loop()
    bridge.player = sound.Player.for_dir(os.path.join(STATUS_DIR, "tones"), bridge.log)
    bridge.app = await iterm2.async_get_app(connection)
    # Subscribe after App: the library awaits handlers in order, so app_active and the current pane are up to date.
    # Before the panel registers, so the keyboard moves its first reveal makes are in the log.
    await iterm2.notifications.async_subscribe_to_focus_change_notification(connection, bridge.focus_changed)
    # Before the first rebuild writes layout.json: the windows it saved that are not open now are what
    # iTerm2 closed, offered until Restore or Dismiss.
    open_now = {session.session_id for window in bridge.app.terminal_windows for tab in window.tabs
                for session in tab.all_sessions} | {session.session_id for session in bridge.app.buried_sessions}
    bridge.start_offer(open_now)
    await bridge.read_terminal_font()
    await tabunderline.put_back(os.path.join(STATUS_DIR, "tab-underline.json"), bridge.log)
    # The tab statuses come off before the daemon goes: a tab still saying
    # working after the panel has stopped is old news passed off as current.
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, lambda: asyncio.ensure_future(bridge.stop()))

    # A filing after this snapshot may miss the first reading in start_serving.
    filed = await asyncio.to_thread(filed_stamps, HOOK_STATE_DIR)
    port = await start_serving(server, bridge, token, ENDPOINT_FILE)
    gateway_job = f"gui/{os.getuid()}/{os.environ.get('AGENTS_SIDEBAR_GATEWAY_LABEL', GATEWAY_LABEL)}"
    await start_phone_link(server, bridge._phone_changed, bridge.log, lambda: launchd_job_pid(gateway_job, bridge.log))
    await bridge.sweep_notices()

    builds = 0

    async def register_panel():
        # A URL iTerm2 has not seen makes it build the web view anew in every
        # window, which is what a rebuild is for; the first one carries no mark.
        nonlocal builds
        mark = f"&build={builds}" if builds else ""
        reveal = True
        bridge.log(f"keyboard: panel registered, build {builds}, reveal {'on' if reveal else 'off'}")
        builds += 1
        await iterm2.tool.async_register_web_view_tool(
            connection, TOOL_DISPLAY_NAME, TOOL_IDENTIFIER, reveal,
            f"http://127.0.0.1:{port}/?token={token}{mark}")

    sidebar.rebuild_fn = lambda: asyncio.ensure_future(register_panel())
    await register_panel()
    print(f"sidebar: serving on 127.0.0.1:{port}", flush=True)

    asyncio.ensure_future(bridge.watch_layout())
    # The question of a session on another machine lands in a variable of its
    # own; watched too, so one that arrives after its state waits for no poll.
    for variable in (*STATE_VARIABLES, QUESTION_VARIABLE):
        asyncio.ensure_future(bridge.watch_state(variable))
    asyncio.ensure_future(bridge.watch_filed_state(filed=filed))
    asyncio.ensure_future(bridge.poll())
    asyncio.ensure_future(bridge.watch_accounts())
    asyncio.ensure_future(bridge.watch_disk())
    asyncio.ensure_future(bridge.sweep_status())
    asyncio.ensure_future(bridge.watch_releases())


def restart():
    """Replace this process with a fresh start of the same script, so the
    checkout just pulled is what runs. iTerm2 started this one through its
    AutoLaunch stub and relaunches nothing on its own. The stub's runpy put
    this checkout's sidebar.py in argv[0], so the new process runs that file
    directly, under the same wrapper; install.sh and uninstall.sh find the
    daemon by either form.
    """
    print("sidebar: restarting on the new release", flush=True)
    os.execv(sys.executable, [sys.executable, *sys.argv])


def run_daemon(run_forever):
    """Run the daemon's loop, and write why it ended to daemon.log on the
    way out. iTerm2 starts the daemon and starts it again only with
    itself, so a death between is silent otherwise; the log is what says
    whether one ever happens and what it looked like."""
    try:
        run_forever(main)
    except BaseException as error:
        _log_exit(repr(error))
        raise
    _log_exit("loop returned")


def _log_exit(reason):
    line = "daemon exit: " + reason
    print("sidebar: " + line, flush=True)
    try:
        with open(os.path.join(STATUS_DIR, "daemon.log"), "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    import iterm2
    run_daemon(iterm2.run_forever)
