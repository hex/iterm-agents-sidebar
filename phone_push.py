# ABOUTME: Tracks one standing phone notice per blocked conversation, independent of Mac alerts.
# ABOUTME: Only a phone acknowledged by the gateway can turn an offered button into a card click.
import copy
import json
import re
from dataclasses import dataclass, field

RETRY_SECONDS = 30


def standing_question(row):
    # A row can keep its question once the wait is over: a Codex prompt
    # seen answered, an agent that exited while asking.
    return row.get("question") if row and row.get("state") == "blocked" else None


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
    pairings: set[str] = field(default_factory=set)
    sending: bool = False
    attempts: int = 0
    due_at: float | None = 0
    spent: bool = False

    def payload(self):
        asked = self.question or {}
        text = asked.get("question") or asked.get("summary") or asked.get("reason") or asked.get("tool")
        return {"notice": self.id, "session": self.session_id, "title": self.title,
                "question": asked.get("id") if valid_id(asked.get("id")) else None,
                "text": text or "Waiting for you", "buttons": self.buttons}

    def due(self, now):
        return not self.spent and not self.sending and self.due_at is not None and now >= self.due_at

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


class Notices:
    def __init__(self, make_id):
        self.make_id = make_id
        self._standing = {}

    def update(self, rows, conversations):
        chosen = {}
        for row in rows:
            if row.get("state") != "blocked":
                continue
            sid = row["session_id"]
            conversation = conversations.get(sid)
            key = ("conversation", conversation) if conversation else ("pane", sid)
            previous = self._standing.get(key)
            # Keep addressing the same pane when the panel changes its sort order.
            if key not in chosen or previous and previous.session_id == sid:
                chosen[key] = row
        current = {}
        for key, row in chosen.items():
            previous = self._standing.get(key)
            asked = standing_question(row)
            sid = row["session_id"]
            if previous and previous.session_id == sid and previous.question == asked:
                # Before the first post, a remote pane may gain or lose permission to take keys.
                if not previous.sending and not previous.attempts:
                    previous.buttons = buttons(row, asked or {})
                    previous.title = row.get("label") or "Session"
                current[key] = previous
            else:
                current[key] = Notice(self.make_id(), sid, copy.deepcopy(asked), row.get("label") or "Session",
                                      buttons(row, asked or {}))
        self._standing = current

    def due(self, now):
        return any(item.due(now) for item in self._standing.values())

    def start(self, away, now):
        ready = [item for item in self._standing.values() if away and item.due(now)]
        for item in ready:
            item.sending = True
        return ready

    def holds(self, item):
        return item in self._standing.values()

    def click(self, notice_id, pairing, pick):
        for item in self._standing.values():
            if (item.id == notice_id and pairing in item.pairings and valid_pick(pick)
                    and any(button["pick"] == pick for button in item.buttons)):
                return Click(item, pick)
        return None
