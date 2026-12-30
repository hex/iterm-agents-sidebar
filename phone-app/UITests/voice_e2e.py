# ABOUTME: Runs VoiceUITests on one Simulator: agents wait, the phone reads them out, and the answers typed in place of speech go
# ABOUTME: through the real gateway into stand-in panes; checks what the phone showed and said, and the exact keys typed.
"""Usage: python phone-app/UITests/voice_e2e.py <derived data> <log folder>

The app and its UI tests must be built for testing into <derived data> first, with signing on. The run uses the
machinery of panel_actions_e2e.py: the daemon's real classes in this process over stand-in iTerm2 panes, the gateway as
a real process at this Mac's LAN address, and one Simulator, which boots and settles before anything listens. The app
runs with -typedVoice, so it asks for no microphone, loads no speech model and makes no sound.

The UI test turns on "Answer by voice" and holds four conversations: a question and a permission it answers, a question
it takes back with a no and answers by taps, a question that ends at the Mac before the yes, and one during which the
Mac goes out of reach. It reads each option from the screen and knows none of the words, which carry one made up for the
run. The run checks what the phone showed and every line it said, each answer the daemon received with its status, and
that exactly the answers' keys were typed, each into its own pane. Everything the run makes goes when it ends; <log
folder> keeps the listeners' starts and stops, the load, the UI test's log, what the phone showed, what reached the
daemon, and the gateway's and the daemon's logs."""
import asyncio
import json
import secrets
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

from panel_actions_e2e import (FRAME, Listeners, Panes, booted, isolated, link_up, load_settled, mac_up,  # noqa: E402
                               new_simulator, pairing_link, panel_down, photo_folders, record_requests, run_ui_test,
                               sample_load, stand_in_mac, taken_down, watch_row)
from notice_e2e import made_up_word, moves, staged  # noqa: E402

import pytest  # noqa: E402

import mac_presence  # noqa: E402
import sidebar  # noqa: E402
from gateway_peer import TOKEN, until  # noqa: E402
from gateway_process import spare_home  # noqa: E402
from stand_in_agent import agent_on_a_terminal  # noqa: E402
from test_gateway_e2e import turned_on  # noqa: E402


@dataclass(frozen=True)
class Asked:
    """A session that waits, and what it asks."""
    session_id: str
    label: str
    question: dict


def asked(word):
    """What the sessions ask, by name. The daemon offers a question to the voice only with an id of 32 hex characters."""
    def choice(name, place, text, *options):
        return Asked(f"s-{name}", f"{place}-{word}", {
            "id": secrets.token_hex(16), "header": name.title(), "question": f"{text} for {word}?",
            "options": [f"{option} {word}" for option in options], "multi": False, "more": 0})

    def permission(name, place, command):
        return Asked(f"s-{name}", f"{place}-{word}", {"id": secrets.token_hex(16), "tool": "Bash", "summary": command})

    return SimpleNamespace(
        paint=choice("paint", "harbor", "Which paint", "Copper", "Indigo", "Saffron"),
        command=permission("command", "lantern", f"make deploy-{word}"),
        seed=choice("seed", "meadow", "Which seed", "Barley", "Clover", "Fescue"),
        stone=choice("stone", "quarry", "Which stone", "Granite", "Marble"),
        push=permission("push", "orchard", f"git push origin {word}"),
        boots=choice("boots", "tundra", "Which boots", "Felt", "Rubber"))


def readings(word):
    """What the phone must show and have said at each reading of the UI test."""
    paint = f"harbor-{word} asks: Which paint for {word}? One, Copper {word}. Two, Indigo {word}. Three, Saffron {word}."
    seed = f"meadow-{word} asks: Which seed for {word}? One, Barley {word}. Two, Clover {word}. Three, Fescue {word}."
    stone = f"quarry-{word} asks: Which stone for {word}? One, Granite {word}. Two, Marble {word}."
    boots = f"tundra-{word} asks: Which boots for {word}? One, Felt {word}. Two, Rubber {word}."
    return {
        "question": {"session": f"harbor-{word}", "question": f"Which paint for {word}?",
                     "choices": [f"1, Copper {word}", f"2, Indigo {word}", f"3, Saffron {word}"],
                     "said": [f"Two agents wait. {paint}"]},
        "command": {"session": f"lantern-{word}", "question": "Run a command?", "command": f"make deploy-{word}",
                    "choices": ["Go ahead", "Decline"],
                    "said": [f"Two agents wait. {paint}", f"Two, Indigo {word}. Send it?", "Sent.",
                             f"lantern-{word} wants to run a command: make deploy-{word}. Go ahead, or decline?"]},
        "again": {"session": f"meadow-{word}", "question": f"Which seed for {word}?",
                  "choices": [f"1, Barley {word}", f"2, Clover {word}", f"3, Fescue {word}"],
                  "said": [f"One agent waits. {seed}", f"One, Barley {word}. Send it?", seed]},
        "late": {"session": f"orchard-{word}", "question": "Run a command?", "command": f"git push origin {word}",
                 "choices": ["Go ahead", "Decline"],
                 "said": [f"Two agents wait. {stone}", f"One, Granite {word}. Send it?",
                          "Not sent. The question was answered or changed.",
                          f"orchard-{word} wants to run a command: git push origin {word}. Go ahead, or decline?"]},
        "reached": {"session": f"tundra-{word}", "question": f"Which boots for {word}?",
                    "choices": [f"1, Felt {word}", f"2, Rubber {word}"], "said": [f"One agent waits. {boots}"]},
    }


def ask(env, *waiting):
    """Each session waits with its question, the first the longest, pushed as a rebuild pushes a frame."""
    now = int(time.time())
    for place, one in enumerate(waiting):
        moves(env, one.session_id, state="blocked", blocked_since=now - 60 + place, question=one.question)


def works_on(app, env, done):
    """A session answered by voice goes on with its work before the phone hears so, as its agent does: the phone's next
    read of what waits must not find it."""
    route = app.route

    def routed(method, target, body, asker):
        answered = route(method, target, body, asker)
        if (method, urlsplit(target).path) != ("POST", "/waiting") or not asyncio.iscoroutine(answered):
            return answered

        async def once_typed():
            reply = await answered
            if reply[0] == 200:
                moves(env, done[-1][0], state="working", working_since=int(time.time()))
            return reply
        return once_typed()

    app.route = routed


async def take_steps(env, steps, sessions, word, listeners, done):
    """Takes each step the UI test asks for, in its order."""
    typed = []

    async def asked_for(name):
        while not (steps / name).exists():
            await asyncio.sleep(0.1)

    def taken(name, written=""):
        (steps / f"{name}.done").write_text(written)

    async def compared(name):
        await asked_for(f"read-{name}")
        shown = json.loads((steps / f"read-{name}.json").read_text())
        assert shown == readings(word)[name], f"at {name} the phone shows {shown}, not {readings(word)[name]}"
        taken(f"read-{name}")

    async def answered(name, *keys):
        await asked_for(name)
        typed.extend((one.session_id, "typed", key) for one, key in keys)
        assert done == typed, f"at {name} the daemon had done {done}, not {typed}"
        taken(name)

    await asked_for("link")
    await turned_on(env)
    link = await pairing_link(env)
    listeners.say(f"gateway listening at {env.address}:{env.panel} and {env.address}:{env.pairing}: its QR read")
    taken("link", link)

    await asked_for("switched-on")
    records = json.loads((env.home / ".config" / "agents-sidebar" / "phone-voice.json").read_text())["records"]
    assert len(records) == 1, f"the gateway holds {len(records)} voice registrations"
    taken("switched-on")

    await asked_for("ask-both")
    ask(env, sessions.paint, sessions.command)
    taken("ask-both")
    await compared("question")
    await compared("command")
    # The keys a card's click types for the same answers, as tests/test_answer.py has them.
    await answered("answered-both", (sessions.paint, "2"), (sessions.command, "1"))

    await asked_for("ask-again")
    ask(env, sessions.seed)
    taken("ask-again")
    await compared("again")
    await answered("answered-again", (sessions.seed, "3"))

    await asked_for("ask-late")
    ask(env, sessions.stone, sessions.push)
    taken("ask-late")
    await asked_for("answer-elsewhere")
    moves(env, sessions.stone.session_id, state="working", working_since=int(time.time()))
    taken("answer-elsewhere")
    await compared("late")
    await answered("answered-late", (sessions.push, "\x1b"))

    await asked_for("ask-reach")
    ask(env, sessions.boots)
    taken("ask-reach")
    await asked_for("panel-off")
    await panel_down(env)
    await until(lambda: env.presence.current() is None, 20)
    taken("panel-off")
    await asked_for("panel-on")
    await link_up(env)
    await until(lambda: env.presence.current() is not None, 20)
    taken("panel-on")
    await compared("reached")
    await answered("left")


async def main(derived, logs):
    logs.mkdir(parents=True, exist_ok=True)
    listeners = Listeners(logs / "listeners.log")
    word = made_up_word()
    sessions = asked(word)
    done, received = [], []
    with (pytest.MonkeyPatch.context() as patch, spare_home() as home,
          agent_on_a_terminal(False) as (agent_pid, _)):
        folder = Path(tempfile.mkdtemp(prefix="voice-e2e-"))
        isolated(patch, folder)
        photo_folders(patch, home)
        env = stand_in_mac(patch, home, folder)
        app = sidebar.Sidebar(TOKEN, env.page, lambda: bridge.frame(),
                              lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text,
                                                                                              asker)),
                              settings_path=env.settings)
        env.app, env.server = app, sidebar.Server(app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        bridge.rows = []
        bridge.latest = staged(json.loads(FRAME.read_text()), list(vars(sessions).values()))
        bridge.app = Panes(bridge.latest, done, agent_pid)
        bridge.mac_presence = SimpleNamespace(reading=lambda: mac_presence.Reading(away=False, last_input=0.0))
        works_on(app, env, done)
        record_requests(app, received)
        env.sampling = asyncio.ensure_future(sample_load(logs / "load.log"))
        try:
            env.udid = new_simulator(listeners, name="voice-ui-e2e")
            await booted(env.udid)
            listeners.say(f"simulator {env.udid} booted")
            await load_settled(listeners)
            await mac_up(env, listeners)
            watching = asyncio.ensure_future(watch_row(env, logs / "phone-row.log"))
            steps = folder / "steps"
            steps.mkdir()
            stepping = asyncio.ensure_future(take_steps(env, steps, sessions, word, listeners, done))
            status = await run_ui_test(env, derived, env.udid, steps, logs / "ui-test.log",
                                       only="AgentsSidebarUITests/VoiceUITests")
            if stepping.done() and stepping.exception() is not None:
                raise stepping.exception()
            assert status == 0, f"VoiceUITests exited {status}; see {logs / 'ui-test.log'}"
            await asyncio.wait_for(stepping, 5)
            watching.cancel()
            check(sessions, done, received)
            print("VOICE-E2E: passed", flush=True)
        finally:
            def keep_readings():
                for kept in (folder / "steps").glob("*.json"):
                    shutil.copy(kept, logs / kept.name)
                (logs / "reached.json").write_text(json.dumps({"received": received, "done": done}, indent=1))

            await taken_down(env, logs, listeners, own=[("keep what was read and sent", keep_readings)])


def check(sessions, done, received):
    """Every answer that reached the daemon, whole and in order, and every key it typed."""
    answers = [(path, sorted(body), body["answer"], status) for method, path, body, status in received if method == "POST"]
    fields = ["answer", "question"]
    assert answers == [
        ("/waiting", fields, [[2]], 200), ("/waiting", fields, "allow", 200),
        ("/waiting", fields, [[3]], 200),
        ("/waiting", fields, [[1]], 409), ("/waiting", fields, "deny", 200),
    ], f"the daemon received {received}"
    assert done == [
        (sessions.paint.session_id, "typed", "2"), (sessions.command.session_id, "typed", "1"),
        (sessions.seed.session_id, "typed", "3"),
        (sessions.push.session_id, "typed", "\x1b"),
    ], f"the daemon did {done}"


if __name__ == "__main__":
    asyncio.run(main(*map(Path, sys.argv[1:])))
