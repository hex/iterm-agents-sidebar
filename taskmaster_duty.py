# ABOUTME: Follows one waiting question set at a time, from its hook's event to its answer in the owner's place.
# ABOUTME: Keeps where each set stands, what the owner did since, and what a card says of the answers it got.
"""What the panel does with taskmaster.py's verdicts.

The panel hands Duty the frame at every rebuild. Duty takes up the set that has waited longest, asks the model about
it, and picks the recommended option through the card's own path, with a check of its own right before the key. Whatever
stops it leaves the set to the owner.
"""
import asyncio
import datetime
import json
import os
import threading
import time
from dataclasses import dataclass, replace
from enum import Enum
from pathlib import Path

import links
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
#: How long a set waits after another prompt was found beside it, or its card did not show it. The hook keeps an
#: approved command's prompt until the command ends, and meanwhile a set in another session has its turn.
LATER_SECONDS = 30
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
    verdict: taskmaster.Verdict | None = None
    instructions: str = ""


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
    gate = Gate(**whole)
    if state["tool_calls"].get(gate.tool, {}).get("name") != "AskUserQuestion":
        raise ValueError("its hook cannot tell which tool call asks")
    return gate


def click(standing, question):
    """The click on the card that picks the recommended option."""
    if len(standing.get("options", ())) != len(question.options):
        raise Left("card", "The card does not show the whole question.")
    return {"pick": question.recommended, "question": standing["question"]}


def left_to_owner(folder, left):
    """Whether `folder` is one of the folders `left` to the owner, or below one in the same checkout: without the
    statusline bridge a card's folder follows its pane's. A worktree or another repository below is its own folder."""
    for place in (Path(folder), *Path(folder).parents):
        if str(place) in left:
            return True
        if (place / ".git").exists():
            return False
    return False


def told(gate, question, verdict, announced):
    """The set as the record keeps it: each question, and for one that qualified alone its recommended option, then
    what the model said of it once it was asked."""
    rows = [{"question": item["question"]} for item in gate.questions
            if isinstance(item, dict) and taskmaster.nonempty(item.get("question"))]
    if question:
        rows[0]["option"] = question.label
    if verdict:
        rows[0].update(sure=verdict.sure, effect=verdict.effect, reason=verdict.reason)
        if verdict.rule and announced:
            rows[0]["rule"] = verdict.rule
    return rows


def picked(entry):
    """The answers an entry's keys give, as the transcript has a question set's: question -> option."""
    return {row["question"]: row["option"] for row in entry.questions}


class Hand:
    """Who asks for an answer's key. Always admitted: `check` runs right before the key instead, and raises Left when it
    must not go in. `noted` is when the record announced the key, or None before that, and `typed` says whether it may be
    in the pane."""

    def __init__(self, check):
        self.check, self.noted, self.typed = check, None, False

    def admits(self):
        return True


@dataclass(frozen=True)
class Reply:
    """What a question set got, from whoever answered it."""
    at: float
    answers: dict


class OwnerActs:
    """What the owner did in one conversation, from its transcript. Each look reads only what the file gained."""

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
    pane's card now, `act` the panel's way to type into a pane, `changed` asks for a rebuild, `log` writes to the
    daemon's log."""

    def __init__(self, *, record, hook_state, links_root, settings, away, standing, act, changed, log):
        self.record, self.hook_state, self.links_root = taskmaster.Record(record), hook_state, links_root
        self.settings, self.away, self.standing = settings, away, standing
        self.act, self.changed, self.log = act, changed, log
        self.binary = taskmaster.CLAUDE
        #: Question id -> its QuestionSet, for each set that stands in a Claude Code session on this Mac.
        self.sets = {}
        #: Pane -> the reading its card comes from, for those cards.
        self.cards = {}
        #: The one set under way, as a task, and its tool call: the task itself writes down what comes of that one.
        self.task, self.under_way = None, None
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
        frame["taskmaster"] = {"on": settings["taskmaster"], "wait": settings["taskmaster_wait"], "deciding": next(
            (asked.pane for asked in self.sets.values() if asked.stage is Stage.DECIDING), None)}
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
            self.move(asked, Stage.SET_ASIDE)
        finally:
            self.under_way = None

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
        if gate.agent is not None or any(entry.id == gate.tool and entry.code != LATER
                                         for entry in self.entries(asked.conversation)):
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
        hand, question, snapshot = Hand(lambda: self.check(asked, gate)), None, None
        try:
            await hand.check()
            await asyncio.to_thread(self.check_box, asked)
            question, = taskmaster.qualify(gate.questions)
            pick = click(self.shown(asked), question)
            await self.judge(asked, gate, question)
            await hand.check()
            snapshot = await asyncio.to_thread(taskmaster.take_snapshot, gate.cwd, asked.conversation, time.time())
            await self.answer(asked, gate, question, pick, hand, snapshot)
        except Exception as error:               # noqa: BLE001 -- whatever stops it before a key leaves the set
            if hand.typed and not isinstance(error, Left):
                raise
            await self.leave(asked, gate, question, hand, snapshot, error if isinstance(error, Left) else Left(
                "failed", f"The panel could not answer: {error!r}"))
            return
        try:
            await self.mark(asked, gate, question, "typed")
        finally:
            reply = await self.reply(asked, gate, hand.noted + CLOSE_SECONDS)
            if reply and reply.answers == {question.question: question.label}:
                self.log(f"taskmaster answered {asked.pane[:8]}")
                await self.write(asked, gate, question, "answered", snapshot)
            elif reply:
                await self.leave(asked, gate, question, hand, snapshot, Left("gone", "It got another answer."))
            else:
                await self.mark(asked, gate, question, "partial")
                await self.leave(asked, gate, question, hand, snapshot, Left(
                    "unanswered", "The key went in, but no answer came of it."))
        self.move(asked, Stage.SET_ASIDE)

    async def leave(self, asked, gate, question, hand, snapshot, why):
        """Leave a set to the owner and write down why. Before the key, what is in PUT_OFF only puts it off."""
        if why.code == "instructions" and not hand.typed:
            asked.verdict = None
            if hand.noted:
                # Supersede the durable typing notice so a restart can retry the question.
                await self.write(asked, gate, question, "left", snapshot, code=why.code, reason=why.reason)
            self.move(asked, Stage.WAITING)
            return
        put_off = why.code in PUT_OFF and not hand.typed
        if put_off and why.code != "back":
            asked.later = time.time() + LATER_SECONDS
        # One put off, or that somebody answered meanwhile, has nothing to say, unless the record announced its key.
        if hand.noted or not (put_off or why.code == "gone" or not await asyncio.to_thread(self.stands, asked)):
            if not put_off:
                self.log(f"taskmaster left {asked.pane[:8]}: {why.code}")
            await self.write(asked, gate, question, "left", snapshot, announced=hand.noted is not None,
                             code=LATER if put_off else why.code,
                             reason=why.reason)
        if not put_off:
            self.move(asked, Stage.SET_ASIDE)

    async def judge(self, asked, gate, question):
        """The model's verdict on the question, asked for once. Raises Left when it is the owner's."""
        settings = await asyncio.to_thread(self.settings)
        instructions = settings["taskmaster_prompt"]
        if asked.instructions != instructions:
            asked.verdict = None
            asked.instructions = instructions
        taskmaster.check_words(question, instructions)
        if asked.verdict is None:
            self.move(asked, Stage.DECIDING)
            said = await asyncio.to_thread(taskmaster.context, gate.transcript)
            asked.verdict = await asyncio.to_thread(
                taskmaster.ask, settings["taskmaster_model"], question, said, self.binary, instructions=instructions)
            settings = await asyncio.to_thread(self.settings)
            self.check_instructions(asked, settings)
        asked.verdict = taskmaster.settle(question, asked.verdict, settings["taskmaster_sureness"], instructions)
        if asked.stage is Stage.DECIDING:
            self.move(asked, Stage.JUDGED)

    async def answer(self, asked, gate, question, pick, hand, snapshot):
        """Click the recommended option on the card, the marker saying meanwhile whether its key is in. The record has
        the answer before the key, so one it cannot hold is not typed, and no restart types it again."""
        await asyncio.to_thread(self.check_box, asked)
        await hand.check()
        await self.write(asked, gate, question, "typing", snapshot)
        hand.noted = time.time()
        try:
            await self.mark(asked, gate, question, "typing")
            refused = await self.act(asked.pane, "answer", json.dumps(pick), hand)
            # A key iTerm2 has not confirmed may be in all the same: the transcript says what came of it.
            if refused and refused.code != "unanswered":
                hidden = refused.code in NOT_SHOWN and await asyncio.to_thread(self.stands, asked)
                over = refused.code in (*NOT_SHOWN, "answered")
                raise Left("hidden" if hidden else "gone" if over else refused.code, refused.reason)
        except Exception:
            await self.mark(asked, gate, question, "partial" if hand.typed else None)
            raise

    async def reply(self, asked, gate, until):
        """What the set got `until` that moment, once its key was in, from the transcript, or None. The hook's state only
        says that a question closed, which Esc and the session's end do too."""
        deadline = time.monotonic() + CLOSE_SECONDS
        while True:
            acts = await asyncio.to_thread(self.owner_acts, asked.conversation, gate.transcript)
            reply = acts.answered.get(gate.tool)
            if reply or time.monotonic() > deadline:
                # The deadline's clock stands still while the Mac sleeps, so the answer's own time decides.
                return reply if reply and reply.at <= until else None
            await asyncio.sleep(CLOSE_LOOK_SECONDS)

    async def check(self, asked, gate):
        """Raises Left when the key must not go in now."""
        await asyncio.to_thread(self.check_owner, asked, gate)
        self.shown(asked)

    @staticmethod
    def check_instructions(asked, settings):
        if asked.verdict is not None and asked.instructions != settings["taskmaster_prompt"]:
            raise Left("instructions", "The owner's instructions changed.")

    def check_owner(self, asked, gate):
        settings = self.settings()
        self.check_instructions(asked, settings)
        if not settings["taskmaster"]:
            raise Left("off", "The taskmaster was switched off.")
        # The hook says whether the question is still open. The cards say it too, but as they were last drawn.
        if not self.stands(asked):
            raise Left("gone", "The question was answered or dismissed.")
        folder = self.folder(asked.pane)
        if folder is None:
            raise Left("hidden", "The panel could not read the session just now.")
        if left_to_owner(folder, settings["taskmaster_left"]):
            raise Left("folder", "The card's questions are left to the owner.")
        if read_state(self.hook_state, asked.conversation)["gates"].keys() - {gate.tool}:
            raise Left("prompt", "Another prompt stands in the session, and the key could answer that one.")
        if not self.may_answer(settings):
            raise Left("back", "The owner is back.")
        with self.reading:
            given = {entry.id: entry.at for entry in self.settled(asked.conversation, gate.transcript)
                     if entry.outcome == "answered"}
            acts = self.owner_acts(asked.conversation, gate.transcript)
            last = acts.last(given)
        if gate.tool in acts.answered:
            raise Left("gone", "The question was answered.")
        if sum(at > last for at in given.values()) >= IN_A_ROW:
            raise Left("limit", f"The taskmaster has given {IN_A_ROW} answers in a row here.")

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

    async def mark(self, asked, gate, question, state):
        """Say beside the session how far the answer's key got, for its hook to tell the agent who answered. No `state`
        takes the marker back."""
        name = f"taskmaster-{gate.tool}.json"
        if state is None:
            await asyncio.to_thread(lambda: (links.session_dir(self.links_root, asked.conversation) / name).unlink(
                missing_ok=True))
            return
        marker = {"state": state, "answers": {question.question: question.label}, "sure": asked.verdict.sure,
                  "at": time.time()}
        if state == "typed" and asked.verdict.rule:
            marker["rule"] = asked.verdict.rule
        await asyncio.to_thread(links.write_file, self.links_root, asked.conversation, name, marker)

    async def write(self, asked, gate, question, outcome, snapshot, *, announced=False, **why):
        announced = announced or outcome in ("typing", "answered")
        await asyncio.to_thread(self.record.append, taskmaster.Entry(
            id=gate.tool, at=time.time(), session=asked.conversation, outcome=outcome,
            questions=told(gate, question, asked.verdict, announced), snapshot=snapshot, transcript=gate.transcript,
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
        """The conversation's OwnerActs up to now, from `transcript`, or from where it was last read."""
        with self.reading:
            acts = self.acts.get(conversation)
            if transcript and (acts is None or acts.path != transcript):
                acts = self.acts[conversation] = OwnerActs(transcript)
            if acts is None:
                raise Left("transcript", "The panel does not know where the conversation is kept.")
            acts.look()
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
