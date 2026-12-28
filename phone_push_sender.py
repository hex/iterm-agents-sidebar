# ABOUTME: Sends one notice to the gateway's registered phones, grouped by APNs environment.
# ABOUTME: Keeps provider tokens only in memory and removes a refused device token only while current.
import asyncio
import json
import os
import re
import time
from pathlib import Path

from phone_push_records import ENVIRONMENTS, PushRecords, read_json

SEND_SECONDS = 35
TOKEN_SECONDS = 40 * 60


def valid_pick(value):
    return value in ("yes", "no") or type(value) is int and 1 <= value <= 4


def valid_id(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-fA-F]{32}", value) is not None


def valid_notice(body):
    if not isinstance(body, dict) or body.keys() != {"kind", "notice", "session", "question", "title", "text", "buttons"}:
        return False
    if body["kind"] not in ("asks", "finished"):
        return False
    if body["kind"] == "finished" and (body["question"] is not None or body["buttons"]):
        return False
    if not valid_id(body["notice"]) or body["question"] is not None and not valid_id(body["question"]):
        return False
    buttons = body["buttons"]
    if not isinstance(buttons, list) or len(buttons) > 4 or (buttons and body["question"] is None):
        return False
    return (all(isinstance(body[name], str) for name in ("session", "title", "text"))
            and all(isinstance(item, dict) and item.keys() == {"pick", "label"}
                    and valid_pick(item["pick"]) and isinstance(item["label"], str) for item in buttons)
            and not re.search(r"[\ud800-\udfff]", json.dumps(body, ensure_ascii=False)))


def _keys(folder):
    try:
        index = read_json((folder / "keys.json").read_bytes())
    except FileNotFoundError:
        return {}
    if not isinstance(index, dict) or index.keys() - set(ENVIRONMENTS):
        raise ValueError("invalid push key index")
    keys = {}
    for env, item in index.items():
        if (not isinstance(item, dict) or item.keys() != {"key_id", "team_id", "file"}
                or not all(isinstance(item[name], str) and re.fullmatch("[A-Za-z0-9]+", item[name])
                           for name in ("key_id", "team_id"))
                or item["file"] != f'AuthKey_{item["key_id"]}.p8'):
            raise ValueError("invalid push key entry")
        path = folder / item["file"]
        if path.is_file():
            keys[env] = dict(key=str(path), key_id=item["key_id"], team_id=item["team_id"])
    return keys


def _reply(data, pairings):
    doc = read_json(data)
    if not isinstance(doc, dict) or doc.keys() != {"token", "results"}:
        raise ValueError("invalid sender reply")
    token, results = doc["token"], doc["results"]
    if (not isinstance(token, dict) or token.keys() != {"jwt", "made"}
            or not isinstance(token["jwt"], str) or not token["jwt"] or type(token["made"]) is not int
            or not isinstance(results, list) or len(results) != len(pairings)):
        raise ValueError("invalid sender token or result count")
    indexed = {}
    for item in results:
        if (not isinstance(item, dict) or item.keys() != {"pairing", "status", "reason"}
                or not isinstance(item["pairing"], str) or item["pairing"] not in pairings
                or item["pairing"] in indexed or type(item["status"]) is not int
                or not (item["reason"] is None if item["status"] == 200 else isinstance(item["reason"], str))):
            raise ValueError("invalid sender result")
        indexed[item["pairing"]] = item
    return token, indexed


class Sender:
    def __init__(self, store: PushRecords, log_fn, executable=None, clock=time.time):
        self.store = store
        self.log = log_fn
        self.executable = executable or Path.home() / ".local/share/agents-sidebar/agents-push"
        self.clock = clock
        self.enabled = lambda: True
        self._tokens = {}
        self._lock = asyncio.Lock()
        self._error = None

    def _installed(self):
        return self.executable.is_file() and os.access(self.executable, os.X_OK)

    def _available(self):
        try:
            return _keys(self.store.path.parent / "push")
        except (ValueError, RecursionError, OSError):
            self._error = "Cannot read push/keys.json"
            return {}

    def row(self):
        return {"phones": len(self.store.records), "keys": sorted(self._available()),
                "sender": self._installed(), "error": self.store.error or self._error}

    def ready(self, environment, keys=None):
        if self.store.error:
            return 503, {"error": self.store.error}
        if not self._installed():
            return 409, {"error": "The Mac has no agents-push. Run install.sh there again. "
                                  "It needs swiftc, from Xcode's command line tools.", "code": "no_sender"}
        if environment not in (self._available() if keys is None else keys):
            return 409, {"error": f"The Mac has no {environment} push key. Add one there with install-push-key.sh.",
                         "code": "no_key"}
        return None

    async def send(self, notice):
        if not valid_notice(notice):
            return 400, {"error": "invalid notice"}
        if not self.enabled():
            return 409, {"error": "phone access is off", "code": "off"}
        deadline = asyncio.get_running_loop().time() + SEND_SECONDS
        # Serialize batches so simultaneous notices cannot mint competing provider tokens.
        try:
            await asyncio.wait_for(self._lock.acquire(), SEND_SECONDS)
        except asyncio.TimeoutError:
            self._error = "agents-push timed out"
            self.log(self._error)
            return 200, {"posted": [], "failed": [{"pairing": key, "reason": self._error}
                                                 for key in self.store.records]}
        try:
            if not self.enabled():
                return 409, {"error": "phone access is off", "code": "off"}
            refusal = self.store.unavailable()
            if refusal:
                return refusal
            groups = {}
            for pairing, record in self.store.records.items():
                groups.setdefault(record.environment, {})[pairing] = record
            keys = self._available()
            for env in groups:
                refusal = self.ready(env, keys)
                if refusal:
                    self._error = refusal[1]["error"]
                    return refusal
            collapse = self.store.collapse_id(notice["session"])
            replies = await asyncio.gather(*(self._deliver(env, keys[env], records, notice, collapse, deadline)
                                             for env, records in groups.items()))
            posted, failed = [], []
            for records, results in zip(groups.values(), replies):
                for pairing, record in records.items():
                    result = results[pairing]
                    status, reason = result["status"], result["reason"]
                    if status == 200:
                        posted.append(pairing)
                        continue
                    failed.append({"pairing": pairing, "reason": reason})
                    self.log(f"push failed with status {status}")
                    if status == 410 or (status == 400 and reason == "BadDeviceToken"):
                        current = self.store.records.get(pairing)
                        if current and current.device_token == record.device_token and self.enabled():
                            self.store.remove(pairing)
            self._error = failed[-1]["reason"] if failed else None
            return 200, {"posted": posted, "failed": failed}
        finally:
            self._lock.release()

    async def _deliver(self, env, key, records, notice, collapse, deadline):
        # A late environment must not erase the other environment's successful deliveries.
        remaining = deadline - asyncio.get_running_loop().time()
        try:
            return await asyncio.wait_for(self._run(env, key, records, notice, collapse), remaining)
        except asyncio.TimeoutError:
            return {pairing: {"status": 0, "reason": "agents-push timed out"} for pairing in records}

    async def _run(self, env, key, records, notice, collapse):
        cached = self._tokens.get(env)
        token = None
        if cached and cached[0] == key and 0 <= self.clock() - cached[1]["made"] < TOKEN_SECONDS:
            token = cached[1]
        else:
            self._tokens.pop(env, None)
        pushes = [dict(record.destination(), pairing=pairing, collapse_id=collapse, notice=notice)
                  for pairing, record in records.items()]
        request = dict(key, environment=env, token=token, pushes=pushes)
        try:
            process = await asyncio.create_subprocess_exec(
                self.executable, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL)
            try:
                # Spawning yields to the loop. A Forget or replacement may have landed meanwhile.
                if not self.enabled() or any(self.store.records.get(p) != record for p, record in records.items()):
                    return {p: {"status": 0, "reason": "registration changed"} for p in records}
                output, _ = await process.communicate(json.dumps(request).encode())
            finally:
                if process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass  # The child exited between the returncode check and kill.
                    await process.wait()
            if process.returncode:
                raise ValueError("sender failed")
            token, results = _reply(output, records)
        except (OSError, ValueError, RecursionError):
            return {pairing: {"status": 0, "reason": "agents-push failed"} for pairing in records}
        self._tokens[env] = key, token
        return results
