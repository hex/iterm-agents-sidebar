# ABOUTME: Checks the narrow answer format shared by the gateway and the daemon.
# ABOUTME: Projects only what a phone can read aloud and binds a reply to the whole question.
import copy
import hashlib
import json
import re
from dataclasses import dataclass


def valid_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-fA-F]{32}", value) is not None


def valid_answer(body):
    if not isinstance(body, dict) or body.keys() != {"question", "answer"} or not valid_id(body["question"]):
        return False
    answer = body["answer"]
    if isinstance(answer, str):
        return answer in ("allow", "deny")
    return (isinstance(answer, list) and bool(answer)
            and all(isinstance(step, list) and step and all(type(n) is int and n >= 1 for n in step)
                    and len(step) == len(set(step)) for step in answer))


def waiting(snapshot):
    rows = (row for group in snapshot.get("groups", []) for row in group.get("rows", [])
            if row.get("state") == "blocked")
    return sorted(rows, key=lambda row: row["blocked_since"] if row.get("blocked_since") is not None else float("inf"))


def describe(row, question):
    label = row.get("label") or "Session"
    if question is None:
        return {"question": None, "session": label, "kind": "screen"}
    if "tool" in question:
        text = question.get("summary") or ""
        part = question["tool"] != "Bash" or not text.strip() or text.endswith("…") or "***" in text
        spoken = dict(kind="permission", part=part, tool=question["tool"],
                      reason=question.get("reason") or "", text=text)
    else:
        asked = [{"text": one.get("question") or one.get("header"), "options": one["options"],
                  "several": bool(one.get("multi"))} for one in question.get("set") or [question]]
        spoken = dict(kind="choice", asked=asked)
    # An open gate can keep its hook id while what it asks changes. Renaming a session changes no answer.
    identity = json.dumps([row["session_id"], question["id"], spoken], sort_keys=True, separators=(",", ":"))
    return {"question": hashlib.sha256(identity.encode()).hexdigest()[:32], "session": label, **spoken}


@dataclass(frozen=True)
class Click:
    question: dict
    provider: str | None
    answer: str | list

    @classmethod
    def for_row(cls, row, answer):
        question = copy.deepcopy(row["question"])
        if "tool" in question:
            if not isinstance(answer, str):
                return None
        else:
            questions = question.get("set") or [question]
            if (not isinstance(answer, list) or len(answer) != len(questions)
                    or any((not one.get("multi") and len(step) != 1) or max(step) > len(one["options"])
                           for one, step in zip(questions, answer))):
                return None
        return cls(question, row.get("provider"), answer)

    def request(self):
        if isinstance(self.answer, str):
            return {"gate": "yes" if self.answer == "allow" else "no", "id": self.question["id"]}
        if "set" in self.question:
            return {"question": self.question["question"], "picks": self.answer}
        pick = self.answer[0] if self.question.get("multi") else self.answer[0][0]
        return {"question": self.question["question"], "pick": pick}
