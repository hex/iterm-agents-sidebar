# ABOUTME: Follows one waiting question set at a time, from its hook's event to its answer in the owner's place.
# ABOUTME: Keeps where each set stands, what the owner did since, and what a card says of the answers it got.
"""What the panel does with taskmaster.py's verdicts.

The panel hands Duty the frame at every rebuild. Duty takes up the set that has waited longest, asks the model about
each question, and types the recommendations through the card's own path. A walk needs an untouched terminal
and Remote Control off. Whatever stops it leaves the set to the owner.
"""
import asyncio
import datetime
import json
import os
import threading
import time
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

import links
import remote
import taskmaster
from phone_push import standing_question
from taskmaster import Left

#: How many answers a session gets in a row before its next question waits for the owner.
IN_A_ROW = 3
#: The card's refusals that say it shows another question, or none.
NOT_SHOWN = ("no_question", "replaced")
#: The reasons that only put a set off while no key is in: the owner is back, another prompt stands beside it, or its
#: card does not show it just now.
PUT_OFF = ("back", "prompt", "hidden")
#: How long a marker is safe from the sweep once its question is over: its hook closes the question before it reads
#: the marker, and waits 2 s for one that still says typing.
MARKER_SECONDS = 60
#: How long the transcript has, after the key, to show the question's answer. A busy Mac starts its hooks in seconds.
#: An answer that comes later is the owner's, whichever option it is.
CLOSE_SECONDS = 30
CLOSE_LOOK_SECONDS = 0.2
#: How long the card shows which option the taskmaster chose before the key goes in. An owner who acts in it wins.
CHOICE_SECONDS = 0.7
#: How long a set waits after another prompt was found beside it, or its card did not show it. The hook keeps an
#: approved command's prompt until the command ends, and meanwhile a set in another session has its turn.
LATER_SECONDS = 30
#: The codes the phone hears nothing of: a set that got its answer, what the owner chose for the taskmaster, and a key
#: that went in and may still land. What is in PUT_OFF leaves a set only after a key.
UNSAID = ("gone", "off", "folder", "unanswered", *PUT_OFF)
#: The record's code for a set put off right before its key, the one kind of line that does not end a set.
LATER = "later"
#: How far back the activity view looks.
ACTIVITY_DAYS = 7


class Stage(Enum):
    """Where a question set stands."""
    WAITING = "waiting"
    #: The model is asked.
    DECIDING = "deciding"
    #: The verdict is in, and kept while the set stands, so the owner's return does not pay for it twice.
    JUDGED = "judged"
    #: Answered, or left to the owner: not looked at again.
    SET_ASIDE = "set aside"


@dataclass
class QuestionSet:
    """The questions one card asks together, by the id their hook gave them."""
    id: str
    pane: str
    conversation: str
    since: float
    #: When to look at it again after another prompt stood beside it, or its card did not show it.
    later: float = 0
    stage: Stage = Stage.WAITING
    questions: tuple[taskmaster.Question, ...] = ()
    verdicts: list[taskmaster.Verdict] = field(default_factory=list)
    instructions: str = ""
    #: Why it is the owner's, once the taskmaster has left it for a reason the phone hears of.
    left: str | None = None
    #: The Hand that took it up last.
    hand: "Hand | None" = None

    @property
    def answers(self):
        return {question.question: question.label for question in self.questions}


@dataclass(frozen=True)
class Gate:
    """A question set as its hook files it, whole beside the clipped copy the card shows."""
    questions: list
    transcript: str
    cwd: str
    #: The tool call that asks, which names the marker's file and the record's line.
    tool: str
    #: The subagent that asks, or None for the session itself.
    agent: str | None
    at: float
    started: float | None

    def __post_init__(self):
        if not (isinstance(self.questions, list) and isinstance(self.transcript, str) and isinstance(self.cwd, str)
                and isinstance(self.tool, str) and links.SESSION.fullmatch(self.tool)
                and type(self.at) in (int, float)):
            raise ValueError("its hook filed no whole question set under a tool call's id")


def read_state(hook_state, conversation):
    """The state document a session's hook keeps. ValueError when it is not one."""
    if not links.SESSION.fullmatch(conversation):
        raise ValueError(f"conversation {conversation!r} names no state document")
    state = json.loads(Path(hook_state, conversation).read_text(encoding="utf-8"))
    if not (isinstance(state, dict) and all(isinstance(state.get(key), dict) for key in ("gates", "asks", "tool_calls"))
            and all(ask is None or isinstance(ask, dict) for ask in state["asks"].values())):
        raise ValueError(f"the state document of conversation {conversation!r} is damaged")
    return state


def gate_of(state, question):
    """The Gate of the question set with that id in its session's state document. ValueError when it holds none, or
    none whose tool call is known: the agent would take an answer filed under another call for the owner's."""
    whole = next((ask.get("whole") for ask in state["asks"].values() if ask and ask.get("id") == question), None)
    if not isinstance(whole, dict):
        raise ValueError("its hook filed no whole question set")
    running = state.get("running")
    started = running.get(whole.get("tool")) if isinstance(running, dict) else None
    gate = Gate(**whole, started=started if type(started) in (int, float) and 0 < started <= time.time() else None)
    if state["tool_calls"].get(gate.tool, {}).get("name") != "AskUserQuestion":
        raise ValueError("its hook cannot tell which tool call asks")
    return gate


def click(standing, questions):
    """One click for the whole walk, including review, or a lone option."""
    shown = standing.get("set") or [standing]
    if [len(one.get("options", ())) for one in shown] != [len(question.options) for question in questions]:
        raise Left("card", "The card does not show the whole question.")
    if len(questions) == 1:
        return {"pick": questions[0].recommended, "question": standing["question"]}
    return {"picks": [question.recommended for question in questions], "question": standing["question"]}


def left_to_owner(folder, left):
    """Whether `folder` is one of the folders `left` to the owner, or below one in the same checkout: without the
    statusline bridge a card's folder follows its pane's. A worktree or another repository below is its own folder."""
    for place in (Path(folder), *Path(folder).parents):
        if str(place) in left:
            return True
        if (place / ".git").exists():
            return False
    return False


def told(gate, asked, announced):
    """Each question, its option once the set qualifies, and what the model said once asked."""
    rows = [{"question": item["question"]} for item in gate.questions
            if isinstance(item, dict) and taskmaster.nonempty(item.get("question"))]
    for row, question in zip(rows, asked.questions):
        row["option"] = question.label
    for row, verdict in zip(rows, asked.verdicts):
        row.update(sure=verdict.sure, effect=verdict.effect, reason=verdict.reason)
        if verdict.rule and (announced or len(asked.questions) > 1):
            row["rule"] = verdict.rule
    return rows


def picked(entry):
    """The answers an entry's keys give, as the transcript has a question set's: question -> option."""
    return {row["question"]: row["option"] for row in entry.questions}


class Hand:
    """Who asks for an answer's key. Always admitted: `check` runs right before the key instead, and raises Left when it
    must not go in. `noted` is when the record announced the key, or None before that, and `typed` says whether it may be
    in the pane. An answer can take several keys: `typed` holds from the first, `whole` once the last may be in too."""

    def __init__(self, check):
        self.check, self.noted, self.typed, self.whole = check, None, False, False

    def admits(self):
        return True


@dataclass(frozen=True)
class Reply:
    """What a question set got, from whoever answered it."""
    at: float
    answers: dict


class OwnerActs:
    """What the owner did in one conversation, from its transcript. Each look reads only what the file gained. A question
    a script asks gets its line there only once the script ends, so `Duty.owner_acts` adds what the hook filed of it."""

    def __init__(self, path):
        self.path, self.read_to = path, 0
        #: When the owner last typed a prompt.
        self.prompted = 0.0
        #: Each answered question set's tool call -> its Reply.
        self.answered = {}

    def look(self):
        try:
            with open(self.path, "rb") as stream:
                if os.fstat(stream.fileno()).st_size < self.read_to:
                    self.read_to = 0
                stream.seek(self.read_to)
                for raw in stream:
                    if not raw.endswith(b"\n"):
                        break            # still being written
                    # Every line that can hold an act names one of these; most of a transcript names neither.
                    if b'"user"' in raw or b'"queued_command"' in raw:
                        self.take(json.loads(raw))
                    self.read_to += len(raw)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise Left("transcript", f"Could not read the conversation: {error}") from error

    def take(self, row):
        prompted = taskmaster.owner_prompt(row) is not None
        result = row.get("toolUseResult") if isinstance(row, dict) else None
        answered = isinstance(result, dict) and "questions" in result and "answers" in result
        if not prompted and not answered:
            return
        at = datetime.datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
        if prompted:
            self.prompted = max(self.prompted, at)
        if answered:
            self.answered.update({part["tool_use_id"]: Reply(at, result["answers"])
                                  for part in row["message"]["content"] if part.get("type") == "tool_result"})

    def last(self, given):
        """When the owner last prompted, or answered a question that is none of those `given` by the taskmaster."""
        return max([self.prompted, *(reply.at for tool, reply in self.answered.items() if tool not in given)])


class Duty:
    """The question sets that stand on the cards, and the one being answered.

    `settings` and `away` read the settings and the owner's absence, both off the loop. `standing` is the question on a
    pane's card now, `act` the panel's way to type into a pane, `changed` asks for a rebuild, `show` puts what the frame
    says of the taskmaster on the page at once, `log` writes to the daemon's log."""

    def __init__(self, *, record, hook_state, links_root, settings, away, standing, act, changed, show, log):
        self.record, self.hook_state, self.links_root = taskmaster.Record(record), hook_state, links_root
        self.settings, self.away, self.standing = settings, away, standing
        self.act, self.changed, self.show, self.log = act, changed, show, log
        self.binary = taskmaster.CLAUDE
        #: Question id -> its QuestionSet, for each set that stands in a Claude Code session on this Mac.
        self.sets = {}
        #: Pane -> the reading its card comes from, for those cards.
        self.cards = {}
        #: The one set under way, as a task, and its tool call: the task itself writes down what comes of that one.
        self.task, self.under_way = None, None
        #: What the last frame said of the taskmaster, and the option it chose for the set under way, as the page draws it.
        self.said_on_frame, self.choice = {}, None
        #: Conversation -> its OwnerActs, and its decisions as last read from the record's file at `stamp`.
        self.acts, self.decisions, self.stamp = {}, {}, None
        #: Held while either is read: a rebuild and the set under way look from their own threads.
        self.reading = threading.RLock()
        self.said = set()

    def once(self, line):
        if line not in self.said:
            self.said.add(line)
            self.log(line)

    async def step(self, frame, rows, sessions, settings):
        """Put the taskmaster on a frame whose agent cards are `rows`, read from `sessions`, and take up the set that
        has waited longest unless one is under way."""
        self.cards = {session["session_id"]: session for session in sessions
                      if session.get("provider") == "claude" and not session.get("host")
                      and session.get("conversation") and session.get("path")}
        cards = [(row, self.cards[row["session_id"]]) for row in rows if row["session_id"] in self.cards]
        shown = {}
        for row, card in cards:
            question = standing_question(row) or {}
            if "options" in question and question.get("id"):
                asked = shown[question["id"]] = self.sets.get(question["id"]) or QuestionSet(
                    question["id"], row["session_id"], card["conversation"], card.get("blocked_since") or 0)
                # A tmux tab that iTerm2 opens again is another pane, with the same question in it.
                asked.pane = row["session_id"]
        hidden = [asked for asked in self.sets.values() if asked.id not in shown]
        self.sets = shown | {asked.id: asked for asked in hidden if await asyncio.to_thread(self.stands, asked)}
        self.said_on_frame = {"on": settings["taskmaster"], "wait": settings["taskmaster_wait"], "deciding": next(
            (asked.pane for asked in self.sets.values() if asked.stage is Stage.DECIDING), None)}
        frame["taskmaster"] = self.on_frame()
        given = await asyncio.to_thread(lambda: [self.lines(card) for _, card in cards])
        for (row, card), answers in zip(cards, given):
            if answers:
                row["taskmaster"] = {"answers": answers}
            if left_to_owner(card["path"], settings["taskmaster_left"]):
                row["taskmaster_left"] = True
        if not settings["taskmaster"] or (self.task and not self.task.done()):
            return
        # A card has its question's time in whole seconds, so one asked just now can lie ahead of the clock.
        before = round(time.time() - settings["taskmaster_wait"] * 60)
        due = [asked for asked in shown.values() if asked.stage in (Stage.WAITING, Stage.JUDGED)
               and asked.since <= before and asked.later <= time.time() and not left_to_owner(self.folder(asked.pane), settings["taskmaster_left"])]
        if due:
            self.task = asyncio.ensure_future(self.follow(min(due, key=lambda asked: asked.since), settings))

    def left(self, settings):
        """Question id -> why the taskmaster left it to the owner, for the ones that still stand. An owner who has
        switched it off or keeps the folder's questions knows whose they are, and one with a key in it may yet get
        that answer."""
        if not settings["taskmaster"]:
            return {}
        return {asked.id: asked.left for asked in self.sets.values()
                if asked.left and not (asked.hand and asked.hand.typed) and (folder := self.folder(asked.pane))
                and not left_to_owner(folder, settings["taskmaster_left"])}

    def stands(self, asked):
        """Whether a set its card does not show still waits in its session: a newer prompt can cover it, and a session's
        state can go unread for a moment."""
        try:
            asks = read_state(self.hook_state, asked.conversation)["asks"]
        except FileNotFoundError:
            return False
        except (OSError, ValueError):
            return True
        return any(ask and ask.get("id") == asked.id for ask in asks.values())

    def folder(self, pane):
        """The folder a pane's card stands for, or None when no Claude Code session on this Mac runs there."""
        card = self.cards.get(pane)
        return card and card["path"]

    def go_back(self, pane, answer):
        """The prompt that sends the pane's session back to where it stood before one of the answers it got. Raises
        Left when the record holds none by that id."""
        card = self.cards.get(pane)
        entry = card and next((entry for entry in self.settled(card["conversation"], card.get("transcript"))
                               if entry.id == answer and entry.outcome == "answered"), None)
        if not entry:
            raise Left("gone", "no such answer in this session")
        return taskmaster.go_back(entry)

    async def follow(self, asked, settings):
        """Take one set as far as it goes now. A failure sets it aside and is logged: the panel goes on without it."""
        try:
            gate = await asyncio.to_thread(self.take_up, asked, settings)
            if gate:
                self.under_way = gate.tool
                await self.decide(asked, gate)
        except Exception as error:               # noqa: BLE001
            self.log(f"taskmaster set aside {asked.pane[:8]}: {error!r}")
            asked.left = error.reason if isinstance(error, Left) else f"The panel could not answer: {error!r}"
            self.move(asked, Stage.SET_ASIDE)
        finally:
            self.under_way = None
            if self.choice:
                self.choose(None)

    def on_frame(self):
        return self.said_on_frame | ({"choice": self.choice} if self.choice else {})

    def choose(self, choice):
        """Show `choice` on the card, or with None take it back. The page draws it from the frame, and a rebuild would
        reach it too late: the beat before the key counts from here, and a hook may close the question right after it."""
        self.choice = choice
        self.show(self.on_frame())

    def move(self, asked, stage):
        asked.stage = stage
        self.changed()

    def may_answer(self, settings):
        """Whether where the owner is leaves a question to the taskmaster. With a wait it stands in for an owner who is
        away. With none it answers at once, beside an owner at the Mac too."""
        return settings["taskmaster_wait"] == 0 or self.away()

    def take_up(self, asked, settings):
        """The set's Gate when it has waited as long as `settings` say, is the taskmaster's to judge and may be answered
        now, or None."""
        state = read_state(self.hook_state, asked.conversation)
        self.sweep(asked.conversation, state["asks"])
        gate = gate_of(state, asked.id)
        asked.since = gate.at
        if gate.at > time.time() - settings["taskmaster_wait"] * 60:
            return None
        # A subagent's question waits for the owner, and a set is judged once, whatever came of it.
        decided = next((entry for entry in self.entries(asked.conversation)
                        if entry.id == gate.tool and entry.code != LATER), None)
        if gate.agent is not None or decided:
            if decided and decided.code not in UNSAID:
                asked.left = decided.reason
            asked.stage = Stage.SET_ASIDE
            return None
        return gate if self.may_answer(settings) else None

    def sweep(self, conversation, asks):
        """Take back the markers no hook will read: those of questions no longer among the open `asks`. A question
        dismissed with Esc runs no hook, and one that waited too long for its marker leaves it behind."""
        for marker in links.session_dir(self.links_root, conversation).glob("taskmaster-*.json"):
            if marker.stem.removeprefix("taskmaster-") in asks:
                continue
            try:
                if time.time() - marker.lstat().st_mtime > MARKER_SECONDS:
                    marker.unlink()
            except FileNotFoundError:
                pass                     # its hook took it meanwhile

    async def decide(self, asked, gate):
        """Judge a set, then answer it or write down why it is left to the owner."""
        hand, snapshot = Hand(lambda: self.check(asked, gate, hand.typed)), None
        asked.hand = hand
        try:
            await hand.check()
            await asyncio.to_thread(self.check_box, asked)
            asked.questions = taskmaster.qualify(gate.questions)
            pick = click(self.shown(asked), asked.questions)
            await self.judge(asked, gate, hand)
            await hand.check()
            # The card shows the first question of a set.
            self.choose({"session": asked.pane, "question": asked.id, "pick": asked.questions[0].recommended, "typed": False})
            snapshot, _ = await asyncio.gather(
                asyncio.to_thread(taskmaster.take_snapshot, gate.cwd, asked.conversation, time.time()),
                asyncio.sleep(CHOICE_SECONDS))
            await self.answer(asked, gate, pick, hand, snapshot)
        except Exception as error:               # noqa: BLE001 -- whatever stops it before a key leaves the set
            if hand.typed and not isinstance(error, Left):
                raise
            await self.leave(asked, gate, hand, snapshot, error if isinstance(error, Left) else Left(
                "failed", f"The panel could not answer: {error!r}"))
            return
        try:
            await self.mark(asked, gate, asked.answers, "typed")
        finally:
            reply = await self.reply(asked, gate, hand.noted + CLOSE_SECONDS)
            if reply and reply.answers == asked.answers:
                self.log(f"taskmaster answered {asked.pane[:8]}")
                await self.write(asked, gate, "answered", snapshot)
            elif reply:
                await self.leave(asked, gate, hand, snapshot, Left("gone", "It got another answer."))
            else:
                await self.mark(asked, gate, asked.answers, "partial")
                await self.leave(asked, gate, hand, snapshot, Left(
                    "unanswered", "The key went in, but no answer came of it."))
        self.move(asked, Stage.SET_ASIDE)

    async def leave(self, asked, gate, hand, snapshot, why):
        """Leave a set to the owner and write down why. Before the key, what is in PUT_OFF only puts it off."""
        if why.code == "instructions" and not hand.typed:
            asked.verdicts.clear()
            if hand.noted:
                # Supersede the durable typing notice so a restart can retry the question.
                await self.write(asked, gate, "left", snapshot, code=why.code, reason=why.reason)
            self.move(asked, Stage.WAITING)
            return
        put_off = why.code in PUT_OFF and not hand.typed
        if put_off and why.code != "back":
            asked.later = time.time() + LATER_SECONDS
        if put_off and asked.stage is Stage.DECIDING:
            self.move(asked, Stage.WAITING)
        # One put off, or that somebody answered meanwhile, has nothing to say, unless the record announced its key.
        if hand.noted or not (put_off or why.code == "gone" or not await asyncio.to_thread(self.stands, asked)):
            if not put_off:
                self.log(f"taskmaster left {asked.pane[:8]}: {why.code}")
            await self.write(asked, gate, "left", snapshot, announced=hand.noted is not None,
                             code=LATER if put_off else why.code,
                             reason=why.reason)
        if not put_off:
            asked.left = None if why.code in UNSAID else why.reason
            self.move(asked, Stage.SET_ASIDE)

    async def judge(self, asked, gate, hand):
        """Check all the words before paying for any verdict. Stop at the first refusal."""
        settings = await asyncio.to_thread(self.settings)
        instructions = settings["taskmaster_prompt"]
        if asked.instructions != instructions:
            asked.verdicts.clear()
            asked.instructions = instructions
        for question in asked.questions:
            taskmaster.check_words(question, instructions)
        if len(asked.verdicts) < len(asked.questions):
            self.move(asked, Stage.DECIDING)
            said = await asyncio.to_thread(taskmaster.context, gate.transcript)
        for index, question in enumerate(asked.questions):
            if index == len(asked.verdicts):
                if index:
                    await hand.check()
                verdict = await asyncio.to_thread(
                    taskmaster.ask, settings["taskmaster_model"], question, said, self.binary, instructions=instructions)
                # Keep the judgment on refusal. Only settle can turn a quote into the owner's permission.
                asked.verdicts.append(replace(verdict, rule=""))
                settings = await asyncio.to_thread(self.settings)
                self.check_instructions(asked, settings)
            else:
                verdict = asked.verdicts[index]
            asked.verdicts[index] = taskmaster.settle(question, verdict, settings["taskmaster_sureness"], instructions)
        # The owner can raise the sureness while a later question is with the model.
        for question, verdict in zip(asked.questions, asked.verdicts):
            taskmaster.settle(question, verdict, settings["taskmaster_sureness"], instructions)
        if asked.stage is Stage.DECIDING:
            self.move(asked, Stage.JUDGED)

    async def answer(self, asked, gate, pick, hand, snapshot):
        """Click the recommended option on the card, the marker saying meanwhile whether its key is in. The record has
        the answer before the key, so one it cannot hold is not typed, and no restart types it again."""
        await asyncio.to_thread(self.check_box, asked)
        await hand.check()
        await self.write(asked, gate, "typing", snapshot)
        hand.noted = time.time()
        try:
            await self.mark(asked, gate, asked.answers, "typing")
            refused = await self.act(asked.pane, "answer", json.dumps(pick), hand)
            # A last key iTerm2 has not confirmed may be in all the same: the transcript says what came of it.
            if refused and not (refused.code == "unanswered" and hand.whole):
                hidden = refused.code in NOT_SHOWN and await asyncio.to_thread(self.stands, asked)
                over = refused.code in (*NOT_SHOWN, "answered")
                raise Left("hidden" if hidden else "gone" if over else refused.code, refused.reason)
            self.choose({**self.choice, "typed": True})
        except Exception:
            await self.mark(asked, gate, asked.answers, "partial" if hand.typed else None)
            raise

    async def reply(self, asked, gate, until):
        """What the set got `until` that moment, once its key was in, or None. That the question closed says nothing: Esc
        and the session's end close one too."""
        deadline = time.monotonic() + CLOSE_SECONDS
        while True:
            acts = await asyncio.to_thread(self.owner_acts, asked.conversation, gate.transcript)
            reply = acts.answered.get(gate.tool)
            if reply or time.monotonic() > deadline:
                # The deadline's clock stands still while the Mac sleeps, so the answer's own time decides.
                return reply if reply and reply.at <= until else None
            await asyncio.sleep(CLOSE_LOOK_SECONDS)

    async def check(self, asked, gate, typed):
        """Raises Left when the key must not go in now."""
        await asyncio.to_thread(self.check_owner, asked, gate, typed)
        self.shown(asked)

    @staticmethod
    def check_instructions(asked, settings):
        if asked.verdicts and asked.instructions != settings["taskmaster_prompt"]:
            raise Left("instructions", "The owner's instructions changed.")

    def check_owner(self, asked, gate, typed):
        settings = self.settings()
        # Stopping a set halfway leaves picks in it that nobody made. So once its first key is in, only what would take
        # the other keys elsewhere stops it.
        starts = not (typed and len(gate.questions) > 1)
        if starts:
            self.check_instructions(asked, settings)
        if starts and not settings["taskmaster"]:
            raise Left("off", "The taskmaster was switched off.")
        # The hook says whether the question is still open. The cards say it too, but as they were last drawn.
        if not self.stands(asked):
            raise Left("gone", "The question was answered or dismissed.")
        folder = self.folder(asked.pane)
        if folder is None:
            raise Left("hidden", "The panel could not read the session just now.")
        if starts and left_to_owner(folder, settings["taskmaster_left"]):
            raise Left("folder", "The card's questions are left to the owner.")
        if read_state(self.hook_state, asked.conversation)["gates"].keys() - {gate.tool}:
            raise Left("prompt", "Another prompt stands in the session, and the key could answer that one.")
        if starts and not self.may_answer(settings):
            raise Left("back", "The owner is back.")
        with self.reading:
            given = {entry.id: entry.at for entry in self.settled(asked.conversation, gate.transcript)
                     if entry.outcome == "answered"}
            acts = self.owner_acts(asked.conversation, gate.transcript)
            last = acts.last(given)
        if gate.tool in acts.answered:
            raise Left("gone", "The question was answered.")
        if starts and sum(at > last for at in given.values()) >= IN_A_ROW:
            raise Left("limit", f"The taskmaster has given {IN_A_ROW} answers in a row here.")
        if starts and len(gate.questions) > 1:
            self.check_set(self.cards.get(asked.pane) or {}, gate.started)

    @staticmethod
    def check_set(card, started):
        """Raises Left when the owner may have answered some of a set already. A pick over Remote Control leaves no trace
        on the terminal."""
        pid = card.get("agent_pid")
        state = remote.read_state(remote.SESSIONS_DIR / f"{pid}.json", pid, time.time()).state if pid else "unknown"
        if state == "on":
            raise Left("remote", "Remote Control is on, and an answer given there does not show here.")
        if state != "off":
            raise Left("remote", "The panel cannot tell whether Remote Control is on.")
        tty = card.get("agent_tty")
        unknown = "The panel cannot tell whether you have answered some."
        if not tty or tty != card.get("tty") or started is None:
            raise Left("begun", unknown)
        try:
            last_read = os.stat(f"/dev/{tty}").st_atime
        except OSError as error:
            raise Left("begun", unknown) from error
        if last_read >= started:
            raise Left("begun", "Its terminal was used after the questions came, so you may have answered some.")

    def check_box(self, asked):
        """Raises Left when nothing says what the session's prompt box holds. The owner sees the box before they
        click; nobody does here. A box that says it holds text is the answer path's to refuse."""
        if links.draft_state(self.links_root, asked.conversation, time.time(), checks=False) == "unknown":
            raise Left("box", "The panel cannot tell whether the prompt box holds unsent text.")

    def shown(self, asked):
        """The set as its card shows it. Raises Left when the card, as last drawn, shows something else."""
        standing = self.standing(asked.pane)
        if not standing or standing.get("id") != asked.id:
            raise Left("hidden", "The card does not show the question just now.")
        return standing

    async def mark(self, asked, gate, answers, state):
        """Say beside the session how far the answer's key got, for its hook to tell the agent who answered. No `state`
        takes the marker back."""
        name = f"taskmaster-{gate.tool}.json"
        if state is None:
            await asyncio.to_thread(lambda: (links.session_dir(self.links_root, asked.conversation) / name).unlink(
                missing_ok=True))
            return
        marker = {"state": state, "answers": answers, "sure": min(v.sure for v in asked.verdicts),
                  "at": time.time()}
        rules = list(dict.fromkeys(v.rule for v in asked.verdicts if v.rule))
        if state == "typed" and rules:
            marker["rules"] = rules
        await asyncio.to_thread(links.write_file, self.links_root, asked.conversation, name, marker)

    async def write(self, asked, gate, outcome, snapshot, *, announced=False, **why):
        announced = announced or outcome in ("typing", "answered")
        await asyncio.to_thread(self.record.append, taskmaster.Entry(
            id=gate.tool, at=time.time(), session=asked.conversation, outcome=outcome,
            questions=told(gate, asked, announced), snapshot=snapshot, transcript=gate.transcript,
            folder=self.folder(asked.pane), **why))

    def entries(self, conversation):
        """The record's decisions in one conversation, read again only once its file changed."""
        with self.reading:
            try:
                info = os.stat(self.record.path)
            except FileNotFoundError:
                return []
            if self.stamp != (info.st_mtime_ns, info.st_size):
                self.stamp, self.decisions = (info.st_mtime_ns, info.st_size), {}
            if conversation not in self.decisions:
                found, unread = self.record.entries(conversation)
                if unread:
                    self.once(f"taskmaster: {unread} lines of {self.record.path} not read")
                self.decisions[conversation] = found
            return self.decisions[conversation]

    def activity(self, now):
        """The last days' decisions as the activity view lists them, newest first: by the folder their session worked
        in, with the pane that stands for it now, and on each answer the pane that can still go back on it."""
        # Read before the record: the task lets go of its set only once the outcome is in there.
        cards, under_way = self.cards, self.under_way
        panes = {card["conversation"]: pane for pane, card in cards.items()}
        entries, unread = self.record.recent(now - ACTIVITY_DAYS * 86400)
        sessions = {}
        for entry in entries:
            if entry.outcome == "typing" and entry.id == under_way:
                continue
            pane = panes.get(entry.session)
            folder = (entry.folder or pane and cards[pane]["path"]
                      or entry.snapshot and entry.snapshot.root or None)
            session = sessions.setdefault(folder, {
                "folder": folder, "decisions": [],
                "pane": next((pane for pane, card in cards.items() if card["path"] == folder), None)})
            session["decisions"].append({
                "id": entry.id, "at": entry.at, "outcome": entry.outcome, "code": entry.code, "reason": entry.reason,
                "questions": entry.questions, "pane": pane if entry.outcome == "answered" else None})
        return {"days": ACTIVITY_DAYS, "unread": unread, "sessions": list(sessions.values())}

    def settled(self, conversation, transcript=None):
        """The record's decisions in one conversation, after a look in the transcript for each answer whose key a daemon
        announced and did not live to see land. One that got the typed option in time is written down as answered."""
        with self.reading:
            # Read before the record: the task lets go of its set only once the outcome is in there.
            under_way = self.under_way
            entries = self.entries(conversation)
            unseen = [entry for entry in entries if entry.outcome == "typing" and entry.id != under_way]
            if not unseen:
                return entries
            try:
                answered = self.owner_acts(conversation, transcript or unseen[-1].transcript).answered
            except Left:
                return entries               # whoever needs the transcript reads it too, and says why it cannot
            for entry in unseen:
                reply = answered.get(entry.id)
                if reply and reply.answers == picked(entry) and reply.at <= entry.at + CLOSE_SECONDS:
                    self.record.append(replace(entry, at=reply.at, outcome="answered", code=None, reason=None))
            return self.entries(conversation)

    def owner_acts(self, conversation, transcript=None):
        """The conversation's OwnerActs up to now, from `transcript`, or from where it was last read, and its hook."""
        with self.reading:
            acts = self.acts.get(conversation)
            if transcript and (acts is None or acts.path != transcript):
                acts = self.acts[conversation] = OwnerActs(transcript)
            if acts is None:
                raise Left("transcript", "The panel does not know where the conversation is kept.")
            acts.look()
            try:
                filed = read_state(self.hook_state, conversation).get("replies", {})
                acts.answered = {tool: Reply(reply["at"], reply["answers"]) for tool, reply in filed.items()} | acts.answered
            except FileNotFoundError:
                pass                         # the session is over, and its transcript has every answer
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                raise Left("transcript", f"Could not read the session's answers: {error}") from error
            return acts

    def lines(self, card):
        """The answers given in a card's conversation since the owner's last prompt there, as the card lists them."""
        try:
            given = [entry for entry in self.settled(card["conversation"], card.get("transcript"))
                     if entry.outcome == "answered"]
            if not given:
                return []
            try:
                since = self.owner_acts(card["conversation"], card.get("transcript") or given[-1].transcript).prompted
            except Left as why:
                # An answer shown too long is better than one the owner never sees.
                self.once(f"taskmaster: {card['session_id'][:8]} {why.reason}")
                since = 0
        except Exception as error:               # noqa: BLE001 -- the cards are drawn without what it says
            self.once(f"taskmaster: the record was not read: {error!r}")
            return []
        return [{"id": entry.id, "at": entry.at,
                 "questions": [{key: item[key] for key in ("question", "option", "sure", "rule") if key in item}
                               for item in entry.questions],
                 "reason": " ".join(item["reason"] for item in entry.questions)}
                for entry in given if entry.at > since]
