# ABOUTME: Tracks a question or an unseen finished turn for each conversation on the phone.
# ABOUTME: Only a phone acknowledged by the gateway can turn an offered button into a card click.
import copy
import json
import re
import time
from dataclasses import dataclass, field

RETRY_SECONDS = 30
#: A reason can carry all a failed command said, and the phone shows the question under it.
REASON_LENGTH = 200


def standing_question(row):
    # A row can keep its question once the wait is over: a Codex prompt
    # seen answered, an agent that exited while asking.
    return row.get("question") if row and row.get("state") == "blocked" else None


def one_line(reason):
    """`reason` on one line, cut to REASON_LENGTH."""
    words = " ".join(reason.split())
    return words if len(words) <= REASON_LENGTH else words[:REASON_LENGTH - 1] + "…"


def valid_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-fA-F]{32}", value) is not None


def valid_pick(value):
    return value in ("yes", "no") or type(value) is int and 1 <= value <= 4


def valid_receipt(value):
    if not isinstance(value, dict) or set(value) != {"posted", "failed"}:
        return False
    posted, failed = value["posted"], value["failed"]
    return (isinstance(posted, list) and all(isinstance(p, str) and p for p in posted)
            and isinstance(failed, list)
            and all(isinstance(f, dict) and set(f) == {"pairing", "reason"}
                    and isinstance(f["pairing"], str) and isinstance(f["reason"], str) for f in failed))


def buttons(row, asked):
    if (not valid_id(asked.get("id")) or row.get("provider") == "omp" or row.get("remote_refusal")
            or (row.get("host") and asked.get("preview"))
            or asked.get("multi") or asked.get("more") or "set" in asked):
        return []
    if "tool" in asked:
        return [{"pick": "yes", "label": "Yes"}, {"pick": "no", "label": "No"}]
    options = asked.get("options", [])
    if len(options) > 4 or "question" not in asked:
        return []
    return [{"pick": n, "label": label} for n, label in enumerate(options, 1)]


@dataclass(eq=False, repr=False)
class Notice:
    id: str
    session_id: str
    question: dict | None
    title: str
    buttons: list
    turn: float | None = None
    finished_at: float | None = None
    stop_error: str | None = None
    #: Why the taskmaster left the question to the owner, once it has, and whether a post has carried that.
    left: str | None = None
    told: bool = False
    pairings: set[str] = field(default_factory=set)
    sending: bool = False
    attempts: int = 0
    due_at: float | None = 0
    spent: bool = False

    def payload(self):
        asked = self.question or {}
        text = (asked.get("question") or asked.get("summary") or asked.get("reason") or asked.get("tool")
                or "Waiting for you")
        if self.finished_at is not None:
            text = f"Turn failed: {self.stop_error}" if self.stop_error else "Finished"
        elif self.left:
            text = f"Left to you: {one_line(self.left)}\n{text}"
        return {"kind": "finished" if self.finished_at is not None else "asks",
                "notice": self.id, "session": self.session_id, "title": self.title,
                "question": asked.get("id") if valid_id(asked.get("id")) else None,
                "text": text, "buttons": self.buttons}

    def due(self, now):
        return not self.spent and not self.sending and (
            self.untold() or self.due_at is not None and now >= self.due_at)

    def untold(self):
        return self.left is not None and not self.told

    def send(self):
        if self.untold():
            # The reason gets a delivery of its own, retry included, whatever came of the question's.
            self.told, self.due_at, self.attempts = True, 0, 0
        self.sending = True

    def unreachable(self):
        self.sending = False

    def received(self, posted, failed, now):
        self.sending = False
        self.pairings.update(posted)
        self.attempts += 1
        self.due_at = now + RETRY_SECONDS if failed and self.attempts == 1 else None


@dataclass(frozen=True, repr=False)
class Click:
    notice: Notice
    pick: str | int

    @property
    def session_id(self):
        return self.notice.session_id

    def text(self):
        asked = self.notice.question
        if "tool" in asked:
            return json.dumps({"gate": self.pick, "id": asked["id"]})
        return json.dumps({"pick": self.pick, "question": asked["question"]})


def finish_turn(row):
    """The prompt identifies the turn. For agents without a prompt clock, use the rest itself."""
    turn = row.get("turn_started")
    return turn if turn is not None else row.get("idle_since")


class Notices:
    def __init__(self, make_id):
        self.make_id = make_id
        self._standing = {}
        # A finish keeps its first timestamp and delivery receipt across a Stop command or muted alerts.
        self._finishes = {}

    def update(self, rows, conversations, settings=None):
        finishes = settings and settings["notify"] and settings["notify_done"]
        chosen = {}
        retained = {}
        for row in rows:
            sid = row["session_id"]
            conversation = conversations.get(sid)
            key = ("conversation", conversation) if conversation else ("pane", sid)
            if row.get("state") != "blocked":
                if not row.get("unseen") or row.get("state") not in ("idle", "working"):
                    continue
                finish = self._finishes.get(key)
                if finish and finish.turn == finish_turn(row):
                    retained[key] = finish
                if row["state"] != "idle" or row.get("idle_since") is None and not row.get("host"):
                    continue
            previous = self._standing.get(key)
            # A question takes precedence over a finish in another pane. Within a kind, keep
            # addressing the same pane when the panel changes its sort order.
            other = chosen.get(key)
            if (not other or row["state"] == "blocked" and other["state"] == "idle"
                    or row["state"] == other["state"] and previous and previous.session_id == sid):
                chosen[key] = row
        current = {}
        for key, row in chosen.items():
            previous = self._standing.get(key)
            asked = standing_question(row)
            sid = row["session_id"]
            title = row.get("label") or "Session"
            if row["state"] == "idle":
                turn = finish_turn(row)
                finish = retained.get(key)
                if finish is None or finish.turn != turn:
                    ended = time.time() if row.get("host") else row["idle_since"]
                    finish = Notice(self.make_id(), sid, None, title, [], turn=turn,
                                    finished_at=ended, stop_error=row.get("stop_error"))
                elif not finish.sending and not finish.attempts:
                    finish.session_id = sid
                    finish.title = title
                    finish.stop_error = row.get("stop_error")
                retained[key] = finish
                if finishes:
                    current[key] = finish
            elif previous and previous.finished_at is None and previous.session_id == sid and previous.question == asked:
                # Before the first post, a remote pane may gain or lose permission to take keys.
                if not previous.sending and not previous.attempts:
                    previous.buttons = buttons(row, asked or {})
                    previous.title = title
                current[key] = previous
            else:
                current[key] = Notice(self.make_id(), sid, copy.deepcopy(asked), title, buttons(row, asked or {}))
        self._finishes = retained
        self._standing = current

    def explain(self, left):
        """`left` says why the taskmaster left a question to the owner, by the question's id: that question's notice goes
        out once more, and takes the place of the first on the phone."""
        for notice in self._standing.values():
            # One in flight has its words already, so the reason waits for the next look.
            if not notice.sending:
                notice.left = left.get((notice.question or {}).get("id"))

    def due(self, now):
        return any(item.due(now) for item in self._standing.values())

    def start(self, away, now, *, last_input=None):
        ready = []
        for item in self._standing.values():
            if item.finished_at is not None:
                if last_input is None:
                    continue
                if item.finished_at <= last_input:
                    # Leaving later cannot make this turn eligible again.
                    item.due_at = None
                    continue
            if away and item.due(now):
                item.send()
                ready.append(item)
        return ready

    def holds(self, item):
        return item in self._standing.values()

    def click(self, notice_id, pairing, pick):
        for item in self._standing.values():
            if (item.id == notice_id and pairing in item.pairings and valid_pick(pick)
                    and any(button["pick"] == pick for button in item.buttons)):
                return Click(item, pick)
        return None
