# ABOUTME: Stores one voice certificate per pairing, separate from the first and notification keys.
# ABOUTME: A failed read or write leaves no voice certificate admitted.
import json
import os
import tempfile

import phone
from phone_push_records import read_json


def certificate(pem):
    if not isinstance(pem, str) or isinstance(checked := phone.check_certificate(pem), phone.Refused):
        raise ValueError("invalid voice certificate")
    return checked


def load(path):
    try:
        doc = read_json(path.read_bytes())
    except FileNotFoundError:
        return {}
    if (not isinstance(doc, dict) or doc.keys() != {"version", "records"}
            or type(doc["version"]) is not int or doc["version"] != 1
            or not isinstance(doc["records"], dict) or "" in doc["records"]):
        raise ValueError("invalid voice records")
    records = {key: certificate(pem) for key, pem in doc["records"].items()}
    if len({item.sha256 for item in records.values()}) != len(records):
        raise ValueError("duplicate voice certificate")
    return records


def write(path, records):
    doc = {"version": 1, "records": {key: item.pem for key, item in records.items()}}
    output = tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False)
    try:
        with output:
            json.dump(doc, output, indent=1, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(output.name, path)
    except OSError:
        os.unlink(output.name)
        raise
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)


class VoiceRecords:
    def __init__(self, path, log_fn):
        self.path = path
        self.log = log_fn
        self.records = {}
        # A blocked file admits no voice peer, but its certificates cannot be issued another role.
        self.reserved = set()
        self.error = None

    def _block(self, message):
        if self.error != message:
            self.log(message)
        self.error = message
        self.records = {}

    def reconcile(self, live, reserved):
        try:
            records = load(self.path)
        except (ValueError, RecursionError, OSError):
            self._block("Cannot read phone-voice.json")
            return
        self.reserved = {item.sha256 for item in records.values()}
        if any(item.sha256 in reserved for key, item in records.items() if key in live):
            self._block("A voice certificate belongs to another role")
            return
        self.error = None
        self.records = records
        self._save({key: item for key, item in records.items() if key in live})

    def _save(self, records):
        if self.error or self.records == records:
            return
        try:
            write(self.path, records)
        except OSError:
            # A directory sync can fail after replacement. If the file cannot be read, either version may stand.
            try:
                self.reserved = {item.sha256 for item in load(self.path).values()}
            except (ValueError, RecursionError, OSError):
                self.reserved.update(item.sha256 for item in records.values())
            self._block("Cannot save phone-voice.json")
        else:
            self.records = records
            self.reserved = {item.sha256 for item in records.values()}

    def remove(self, pairing):
        self._save({key: item for key, item in self.records.items() if key != pairing})

    def register(self, pairing, body, reserved):
        if not isinstance(body, dict) or type(body.get("on")) is not bool:
            return 400, {"error": "invalid registration"}
        if body == {"on": False}:
            self.remove(pairing)
        elif body["on"] and body.keys() == {"on", "certificate"}:
            try:
                item = certificate(body["certificate"])
            except ValueError:
                return 400, {"error": "invalid registration"}
            if item.sha256 in reserved or any(key != pairing and other.sha256 == item.sha256
                                              for key, other in self.records.items()):
                return 409, {"error": "certificate already used", "code": "certificate_used"}
            self._save({**self.records, pairing: item})
        else:
            return 400, {"error": "invalid registration"}
        if self.error:
            return 503, {"error": self.error}
        return 200, {"on": body["on"]}
