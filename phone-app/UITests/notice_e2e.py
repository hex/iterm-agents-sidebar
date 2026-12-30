# ABOUTME: Runs NoticeUITests on one Simulator: sessions ask while nobody is at the Mac, each question goes out through the real
# ABOUTME: gateway and Apple's sandbox, and its notification's button answers it; checks what was shown, typed and reachable.
"""Usage: python phone-app/UITests/notice_e2e.py <derived data> <log folder> <exchange folder>

The app and its UI tests must be built for testing into <derived data> first, with signing on, and notice_relay.py must
follow <exchange folder> on this Mac from the Mac that holds the push key; the run waits 10 minutes for it. The run
reuses panel_actions_e2e.py's machinery: one Simulator created and booted, the wait for the Mac's load to settle, the
daemon's real classes in this process, the real gateway at this Mac's LAN address, and the pairing. It gives the gateway
a stand-in for agents-push that hands each request to the relay, and says that nobody is at the Mac, since somebody may
be; everything else the daemon decides itself, stepped at its own pace.

The UI test turns on "Answer from notifications", then reads each notification and taps a button of it: it writes what
it reads and knows none of the words, which carry one made up for the run. The run checks that each notification showed
its session, its question and exactly its options in order; that each answer typed its one key into its own pane, and
one to a question that had ended typed nothing and said so on the phone; that exactly the pushes the questions make went
out; and that the notification extension reaches the sealing key and nothing else of what the app keeps. Everything the
run makes goes when it ends; <log folder> keeps the listeners' starts and stops, the load, the UI test's log, what each
notification showed, the pushes, both lists of what is reachable, and the app's, the gateway's and the daemon's logs."""
import asyncio
import copy
import json
import secrets
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from panel_actions_e2e import (FRAME, Listeners, Panes, booted, isolated, load_settled, mac_up, new_simulator,  # noqa: E402
                               pairing_link, photo_folders, record_requests, run_ui_test, sample_load, stand_in_mac,
                               taken_down, watch_row)

import pytest  # noqa: E402

import mac_presence  # noqa: E402
import sidebar  # noqa: E402
from e2e_teardown import ran  # noqa: E402
from gateway_peer import TOKEN, until  # noqa: E402
from gateway_process import spare_home  # noqa: E402
from stand_in_agent import agent_on_a_terminal  # noqa: E402
from test_gateway_e2e import turned_on  # noqa: E402

BUNDLE = "com.hexul.agents-sidebar"
APP_GROUP = f"group.{BUNDLE}"
#: What a push says in clear, which iOS shows when it did not run the extension or the extension opened no seal.
PLAIN = ("Agents Sidebar", "A session needs you")
#: The rounds ask questions, so no turn that ends between them may send a push of its own.
QUESTIONS_ONLY = {"notify": False, "notify_done": False, "taskmaster": False}
#: What the notification extension must reach in the Keychain: the key that opens a notice, and nothing else.
SEALING_KEY = "generic password agents-sidebar.notice sealing-key"
#: What the app's own list must hold for the extension's to say anything: the key that answers and its certificate.
ANSWERING = {"key agents-sidebar.notice.answer", "certificate agents-sidebar.notice.answer.certificate"}
#: The App Group's one file besides the two lists: iOS's own record of the container, which every container has.
CONTAINER_FILES = [".com.apple.mobile_container_manager.metadata.plist"]
RELAY_SECONDS = 10 * 60

#: The gateway's agents-push in a run: it hands its input to notice_relay.py through the exchange folder and prints the
#: answer the relay leaves there. It writes down each push's notice and how it ended, and nothing of the phone's address.
HAND_OVER = """#!{python}
import json, secrets, sys, time
from pathlib import Path
exchange, pushes = Path({exchange!r}), Path({pushes!r})
given = json.load(sys.stdin)
def note(**what):
    with pushes.open("a") as stream:
        stream.write(json.dumps(what) + "\\n")
note(handed=[push["notice"] for push in given["pushes"]])
name = secrets.token_hex(16)
part, request, answer = (exchange / (name + end) for end in (".part", ".request", ".answer"))
part.touch(mode=0o600)
part.write_text(json.dumps(given))
part.rename(request)
while not answer.exists():
    time.sleep(0.05)
said = json.loads(answer.read_text())
# The request first: the relay takes one with no answer for one not sent yet.
request.unlink()
answer.unlink()
if "refused" in said:
    note(refused=said["refused"])
    sys.exit(2)
note(answered=[[result["status"], result["reason"]] for result in said["results"]])
print(json.dumps(said))
"""


@dataclass(frozen=True)
class Asked:
    """One round: the session that asks, what it asks, and what its notification must show."""
    #: Names the round's steps and readings.
    name: str
    session_id: str
    label: str
    question: dict
    text: str
    buttons: list
    #: What the tapped button sends, and the key it types; none when the question ends before the tap, and the phone then
    #: says `refused` in a second notification.
    pick: int | str
    key: str | None
    refused: str | None = None

    def notice(self):
        """The notice as the daemon makes it, its own id aside."""
        return {"kind": "asks", "session": self.session_id, "question": self.question["id"], "title": self.label, "text": self.text,
                "buttons": self.buttons}

    def shown(self):
        return {"title": self.label, "text": self.text, "buttons": [button["label"] for button in self.buttons]}


def made_up_word():
    """Six letters no earlier run's notification has."""
    return "".join(secrets.choice("bdfgklmnprstvz") + secrets.choice("aeiou") for _ in range(3))


def rounds(word):
    """What the sessions ask, in order. A question's id is 32 hex characters, or it gets no buttons."""
    options = [f"Copper {word}", f"Indigo {word}", f"Saffron {word}"]
    command = f"make deploy-{word}"
    seeds = [f"Barley {word}", f"Clover {word}"]
    return [
        Asked("options", "s-options", f"harbor-{word}",
              {"id": secrets.token_hex(16), "header": "Paint", "question": f"Which paint for {word}?",
               "options": options, "multi": False, "more": 0},
              f"Which paint for {word}?", [{"pick": n, "label": label} for n, label in enumerate(options, 1)], 2, "2"),
        # The key a card's Yes types for a Claude Code permission, as tests/test_answer.py has it.
        Asked("permission", "s-permission", f"lantern-{word}",
              {"id": secrets.token_hex(16), "tool": "Bash", "summary": command}, command,
              [{"pick": "yes", "label": "Yes"}, {"pick": "no", "label": "No"}], "yes", "1"),
        Asked("late", "s-late", f"meadow-{word}",
              {"id": secrets.token_hex(16), "header": "Seed", "question": f"Which seed for {word}?",
               "options": seeds, "multi": False, "more": 0},
              f"Which seed for {word}?", [{"pick": n, "label": label} for n, label in enumerate(seeds, 1)], 1, None,
              refused="Answer not sent: this notification is out of date"),
    ]


def staged(fixture, asking):
    """The fixture frame with one idle card for each session that will ask, and one that never does."""
    frame = copy.deepcopy(fixture)
    names = [(asked.session_id, asked.label) for asked in asking] + [("s-bystander", "bystander")]
    frame["groups"] = [{"name": "AGENTS", "rows": [
        {"depth": 0, "label": label, "position": f"t{n}", "remote": None, "session_id": session_id, "tab_id": f"t{n}",
         "window_id": "w1", "state": "idle", "idle_since": int(time.time()) - 60, "model": "Opus 5",
         "link_refusal": "linking is off in Settings"} for n, (session_id, label) in enumerate(names, 1)]}]
    return frame


def agent_rows(env):
    [group] = env.bridge.latest["groups"]
    return group["rows"]


def moves(env, session_id, **state):
    """The session's row in its next state, pushed to the phone and to the daemon's notices as a rebuild does both."""
    [row] = [row for row in agent_rows(env) if row["session_id"] == session_id]
    for name in ("state", "idle_since", "blocked_since", "working_since", "question"):
        row.pop(name, None)
    row.update(state)
    env.bridge.app.panes[session_id].state = row["state"]
    env.server.broadcast(sidebar.sse_frame(env.bridge.latest))
    env.bridge.step_phone_push(agent_rows(env), {}, QUESTIONS_ONLY)


async def step_notices(env):
    """Steps the daemon's notices at its own pace, for the retries and the second looks only a later rebuild takes."""
    while True:
        env.bridge.step_phone_push(agent_rows(env), {}, QUESTIONS_ONLY)
        await asyncio.sleep(sidebar.POLL_SECONDS)


def hand_over_pushes(env, exchange):
    """What install-push-key.sh and install.sh put under a HOME, with placeholders for the key and its ids, which
    notice_relay.py knows, and HAND_OVER as agents-push."""
    env.pushes = env.tmp / "pushes.jsonl"
    env.pushes.touch()
    keys = env.home / ".config" / "agents-sidebar" / "push"
    keys.mkdir(parents=True)
    (keys / "AuthKey_PLACEHOLDER.p8").touch(mode=0o600)
    (keys / "keys.json").write_text(json.dumps({"sandbox": {
        "file": "AuthKey_PLACEHOLDER.p8", "key_id": "PLACEHOLDER", "team_id": "PLACEHOLDER"}}))
    program = env.home / ".local" / "share" / "agents-sidebar" / "agents-push"
    program.parent.mkdir(parents=True, exist_ok=True)
    program.write_text(HAND_OVER.format(python=sys.executable, exchange=str(exchange), pushes=str(env.pushes)))
    program.chmod(0o700)


async def comes(predicate, seconds, otherwise):
    """Waits until `predicate` holds, and fails with the words of `otherwise` when it has not after `seconds`."""
    try:
        await until(predicate, seconds)
    except TimeoutError:
        raise AssertionError(f"{otherwise()} within {seconds} s") from None


async def relay_follows(exchange, seconds):
    """Waits until notice_relay.py follows the exchange folder: it touches relay-alive there several times a second."""
    alive = exchange / "relay-alive"

    def fresh():
        try:
            return time.time() - alive.stat().st_mtime < 5
        except FileNotFoundError:
            return False
    await comes(fresh, seconds, lambda: f"no notice_relay.py followed {exchange}")


def push_records(env):
    return json.loads((env.home / ".config" / "agents-sidebar" / "phone-push.json").read_text())["records"]


def pushed(env, what):
    """Every `what` HAND_OVER wrote down, in order."""
    return [line[what] for line in map(json.loads, env.pushes.read_text().splitlines()) if what in line]


async def simulator_log(env, predicate):
    return await ran(["xcrun", "simctl", "spawn", env.udid, "log", "show", "--last", "30m", "--info", "--style", "compact",
                      "--predicate", predicate], 180)


async def check_shown(env, steps, name, expected):
    """What the UI test read in the notification `name` against what it must show."""
    shown = json.loads((steps / f"read-{name}.json").read_text())
    if (shown["title"], shown["text"]) == PLAIN:
        refused = await simulator_log(env, 'eventMessage CONTAINS "Client not authorized"')
        raise AssertionError(
            f"the notification of {name} shows the plain sentence: "
            + ("iOS could not start the extension (the Simulator logged \"Client not authorized\"), which a restart of "
               "the Simulator cures" if "Client not authorized" in refused else
               "the extension did not open its seal; its own words are in notices.log"))
    assert shown == expected, f"the notification of {name} shows {shown}, not {expected}"


async def take_steps(env, steps, asking, listeners, done, received):
    """Takes each step the UI test asks for: the pairing link, a look at the push record once the switch is on, and for
    each round the question, the reading of its notification and the wait for its answer. The app is out of sight from
    the first question on, so it holds no live stream before a question nor after its answer."""
    async def asked_for(name):
        while not (steps / name).exists():
            await asyncio.sleep(0.1)

    def taken(name, written=""):
        (steps / f"{name}.done").write_text(written)

    await asked_for("link")
    await turned_on(env)
    link = await pairing_link(env)
    listeners.say(f"gateway listening at {env.address}:{env.panel} and {env.address}:{env.pairing}: its QR read")
    taken("link", link)

    await asked_for("switched-on")
    held = [(record["environment"], record["topic"]) for record in push_records(env).values()]
    assert held == [("sandbox", BUNDLE)], f"the gateway holds the push records {held}"
    assert pushed(env, "handed") == [], "a notice went out before any session asked"
    taken("switched-on")

    typed = []
    for answers, asked in enumerate(asking, 1):
        await asked_for(f"ask-{asked.name}")
        await comes(lambda: not env.listener.live_streams, 30, lambda: "the app out of sight kept its live stream")
        moves(env, asked.session_id, state="blocked", blocked_since=int(time.time()), question=asked.question)
        taken(f"ask-{asked.name}")
        await asked_for(f"read-{asked.name}")
        await check_shown(env, steps, asked.name, asked.shown())
        if asked.refused is not None:
            moves(env, asked.session_id, state="working", working_since=int(time.time()))
        taken(f"read-{asked.name}")
        if asked.refused is None:
            typed.append((asked.session_id, "typed", asked.key))
        else:
            await asked_for("read-refusal")
            await check_shown(env, steps, "refusal", {"title": asked.label, "text": asked.refused, "buttons": []})
            taken("read-refusal")
        await asked_for(f"tapped-{asked.name}")
        # Recorded once its keys are typed.
        await comes(lambda: len([method for method, *_ in received if method == "POST"]) == answers, 40,
                    lambda: f"the answer to {asked.name} did not reach the daemon, which received {received},")
        assert done == typed, f"after the tap on {asked.name} the daemon had done {done}, not {typed}"
        for _ in range(50):
            assert not env.listener.live_streams, f"the tap on {asked.name} had the app open its live stream"
            await asyncio.sleep(0.1)
        moves(env, asked.session_id, state="working", working_since=int(time.time()))
        taken(f"tapped-{asked.name}")


async def keep_simulator_logs(env, logs):
    """What only the Simulator holds, before it goes: the app's and the extension's own log lines, and the lists of what
    each reaches, which ReachProbe.swift leaves in the App Group's container."""
    (logs / "notices.log").write_text(await simulator_log(env, 'subsystem == "agents-sidebar.phone"'))
    container = Path((await ran(["xcrun", "simctl", "get_app_container", env.udid, BUNDLE, APP_GROUP], 60)).strip())
    for listed in container.glob("reach-*.json"):
        shutil.copy(listed, logs / listed.name)


async def main(derived, logs, exchange):
    logs.mkdir(parents=True, exist_ok=True)
    listeners = Listeners(logs / "listeners.log")
    await relay_follows(exchange, RELAY_SECONDS)
    asking = rounds(made_up_word())
    done, received = [], []
    with (pytest.MonkeyPatch.context() as patch, spare_home() as home,
          agent_on_a_terminal(False) as (agent_pid, _)):
        folder = Path(tempfile.mkdtemp(prefix="notice-e2e-"))
        isolated(patch, folder)
        photo_folders(patch, home)
        env = stand_in_mac(patch, home, folder)
        hand_over_pushes(env, exchange)
        app = sidebar.Sidebar(TOKEN, env.page, lambda: bridge.frame(),
                              lambda session_id, verb, text, asker: asker.dispatch(bridge.act(session_id, verb, text,
                                                                                              asker)),
                              settings_path=env.settings)
        record_requests(app, received)
        env.app, env.server = app, sidebar.Server(app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        bridge.rows = []
        bridge.latest = staged(json.loads(FRAME.read_text()), asking)
        bridge.app = Panes(bridge.latest, done, agent_pid)
        # Somebody may be at this Mac; the two reads behind the answer are tests/test_mac_presence.py's.
        bridge.mac_presence = SimpleNamespace(reading=lambda: mac_presence.Reading(away=True, last_input=0.0))
        env.sampling = asyncio.ensure_future(sample_load(logs / "load.log"))
        try:
            env.udid = new_simulator(listeners, name="notice-ui-e2e")
            await booted(env.udid)
            listeners.say(f"simulator {env.udid} booted")
            await load_settled(listeners)
            await relay_follows(exchange, 10)
            await mac_up(env, listeners)
            watching = asyncio.ensure_future(watch_row(env, logs / "phone-row.log"))
            stepping_notices = asyncio.ensure_future(step_notices(env))
            steps = folder / "steps"
            steps.mkdir()
            stepping = asyncio.ensure_future(take_steps(env, steps, asking, listeners, done, received))
            try:
                status = await run_ui_test(env, derived, env.udid, steps, logs / "ui-test.log",
                                           only="AgentsSidebarUITests/NoticeUITests")
                if stepping.done() and stepping.exception() is not None:
                    raise stepping.exception()
                assert status == 0, f"NoticeUITests exited {status}; see {logs / 'ui-test.log'}"
                await asyncio.wait_for(stepping, 5)
            finally:
                await keep_simulator_logs(env, logs)
            # A step that raised has stepped nothing since: its error, not a push that never came, is what failed.
            assert not stepping_notices.done(), stepping_notices.exception()
            stepping_notices.cancel()
            watching.cancel()
            check(env, asking, done, received,
                  {who: json.loads((logs / f"reach-{who}.json").read_text()) for who in ("app", "extension")})
            print("NOTICE-E2E: passed", flush=True)
        finally:
            def keep_readings():
                for kept in [*(folder / "steps").glob("*.json"), *(folder / "steps").glob("springboard-*")]:
                    shutil.copy(kept, logs / kept.name)
                shutil.copy(env.pushes, logs / "pushes.jsonl")
                (logs / "reached.json").write_text(json.dumps({"received": received, "done": done}, indent=1))

            await taken_down(env, logs, listeners, own=[("keep what was read and sent", keep_readings)])


def check(env, asking, done, received, lists):
    """What went out, what reached the daemon from the phone, whole and in order, what the daemon did to each pane, and
    what the notification extension can reach."""
    notices = [notice for batch in pushed(env, "handed") for notice in batch]
    assert [{name: value for name, value in notice.items() if name != "notice"} for notice in notices] == [
        asked.notice() for asked in asking], f"the gateway sent {notices}"
    assert pushed(env, "answered") == [[[200, None]]] * len(asking), env.pushes.read_text()
    assert pushed(env, "refused") == [], env.pushes.read_text()
    [pairing] = push_records(env)
    assert [asked for asked in received if asked[0] == "POST"] == [
        ("POST", f"/notice-answer?pairing={pairing}", {"notice": notice["notice"], "pick": asked.pick},
         200 if asked.refused is None else 409) for notice, asked in zip(notices, asking)], f"the daemon received {received}"
    # Opening the settings sheet for the switch reads the Mac's settings.
    assert {asked for asked in received if asked[0] == "GET"} == {("GET", "/settings", None, 200)}, received
    assert done == [(asked.session_id, "typed", asked.key) for asked in asking if asked.refused is None], \
        f"the daemon did {done}"
    assert ANSWERING | {SEALING_KEY} <= set(lists["app"]["keychain"]), f"the app reaches {lists['app']}"
    assert lists["extension"]["keychain"] == [SEALING_KEY], f"the extension reaches {lists['extension']}"
    assert lists["extension"]["appGroup"] == CONTAINER_FILES, f"the App Group holds {lists['extension']['appGroup']}"


if __name__ == "__main__":
    asyncio.run(main(*map(Path, sys.argv[1:])))
