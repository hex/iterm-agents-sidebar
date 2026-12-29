# ABOUTME: Keeps the gateway's push registrations and keyed collapse ids separate from phone pairings.
# ABOUTME: A failed read blocks changes. Only the owner of the live pairings can prune registrations.
import base64
import hmac
import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path

import phone
from phone_records import Landed, NotWritten, Uncertain

ENVIRONMENTS = ("sandbox", "production")


def read_json(data):
    def unique(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate field")
        return fields
    return json.loads(data, object_pairs_hook=unique)


@dataclass(frozen=True)
class Record:
    device_token: str
    environment: str
    topic: str
    certificate: phone.PhoneCertificate
    seal_to: str

    def destination(self):
        return {"device_token": self.device_token, "topic": self.topic, "seal_to": self.seal_to}


def parse_registration(body) -> Record | None:
    if not isinstance(body, dict) or type(body.get("on")) is not bool:
        raise ValueError("expected on")
    if body == {"on": False}:
        return None
    if not body["on"] or body.keys() != {"on", "device_token", "environment", "topic", "certificate", "seal_to"}:
        raise ValueError("unexpected registration fields")
    if not all(isinstance(value, str) and value for name, value in body.items() if name != "on"):
        raise ValueError("expected nonempty registration strings")
    if not re.fullmatch("[0-9A-Fa-f]+", body["device_token"]):
        raise ValueError("invalid device token")
    if body["environment"] not in ENVIRONMENTS:
        raise ValueError("invalid environment")
    if not re.fullmatch("[A-Za-z0-9.-]+", body["topic"]):
        raise ValueError("invalid topic")
    public = base64.b64decode(body["seal_to"], validate=True)
    if len(public) != 65 or public[0] != 4 or base64.b64encode(public).decode() != body["seal_to"]:
        raise ValueError("invalid sealing key")
    certificate = phone.check_certificate(body["certificate"])
    if isinstance(certificate, phone.Refused):
        raise ValueError("invalid certificate")
    return Record(body["device_token"], body["environment"], body["topic"], certificate, body["seal_to"])


def _load(path):
    try:
        doc = read_json(path.read_bytes())
    except FileNotFoundError:
        return secrets.token_bytes(32), {}
    if (not isinstance(doc, dict) or doc.keys() != {"version", "collapse_key", "records"}
            or type(doc["version"]) is not int or doc["version"] != 1
            or not isinstance(doc["collapse_key"], str) or not re.fullmatch("[0-9a-f]{64}", doc["collapse_key"])
            or not isinstance(doc["records"], dict)):
        raise ValueError("invalid push records")
    records, hashes = {}, set()
    for pairing, item in doc["records"].items():
        if not pairing or not isinstance(item, dict) or "on" in item:
            raise ValueError("invalid stored registration")
        record = parse_registration({"on": True, **item})
        if record is None or record.certificate.sha256 in hashes:
            raise ValueError("invalid answer certificate")
        hashes.add(record.certificate.sha256)
        records[pairing] = record
    return bytes.fromhex(doc["collapse_key"]), records


def write_records(path: Path, collapse_key: bytes, records: dict[str, Record]) -> Landed | NotWritten | Uncertain:
    doc = {"version": 1, "collapse_key": collapse_key.hex(),
           "records": {pairing: dict(record.destination(), environment=record.environment,
                                     certificate=record.certificate.pem)
                       for pairing, record in records.items()}}
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
            temporary = output.name
            json.dump(doc, output, indent=1, sort_keys=True)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    except OSError as error:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError as cleanup:
                return NotWritten(f"{error.strerror}; remove temporary file: {cleanup.strerror}")
        return NotWritten(error.strerror)
    try:
        folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
    except OSError as error:
        return Uncertain(error.strerror)
    return Landed()


class PushRecords:
    def __init__(self, path: Path, log_fn):
        self.path = path
        self.log = log_fn
        self.changed = lambda: None
        # Only PhoneAccess, after opening phones.json, can retry against live pairings.
        self.recover = lambda: None
        self.error = None
        self.records = {}
        self.reload()

    def reload(self):
        """Read at startup or after a storage error. Leave unreadable files untouched."""
        try:
            self._key, self.records = _load(self.path)
        except (ValueError, RecursionError, OSError) as error:
            message = "Cannot read phone-push.json"
            if isinstance(error, OSError):
                message += f": {error.strerror}"
            self._block(message)
        else:
            self.error = None

    def _block(self, message):
        if message != self.error:
            self.log(message)
        self.error = message
        self.records = {}

    def reconcile(self, first, pending=()):
        """Only after phones.json opened can a missing pairing mean Forget."""
        self.reload()
        hashes = set(first.values())
        hashes.update(pending)
        if any(any(hmac.compare_digest(record.certificate.sha256, digest) for digest in hashes)
               for key, record in self.records.items() if key in first):
            self._block("An answer certificate is also a first certificate")
            return
        self.prune(first.keys())

    def collapse_id(self, session: str) -> str:
        return hmac.digest(self._key, session.encode(), "sha256").hex()

    def _save(self, records):
        if self.error or self.records == records:
            return
        result = write_records(self.path, self._key, records)
        if isinstance(result, Landed):
            self.records = records
        else:
            # Neither a failed revocation nor an uncertain registration may authorize a peer.
            self._block(f"Cannot save phone-push.json: {result.error}")
        self.changed()

    def prune(self, live_ids):
        self._save({pairing: item for pairing, item in self.records.items() if pairing in live_ids})

    def remove(self, pairing_id):
        self.prune(self.records.keys() - {pairing_id})

    def unavailable(self):
        if self.error:
            self.recover()
        if self.error:
            return 503, {"error": self.error}

    def register(self, pairing_id, body, first_hashes, ready=None):
        refusal = self.unavailable()
        if refusal:
            return refusal
        try:
            record = parse_registration(body)
        except ValueError:
            return 400, {"error": "invalid registration"}
        if record is None:
            self.remove(pairing_id)
        else:
            digest = record.certificate.sha256
            if (any(hmac.compare_digest(digest, first) for first in first_hashes)
                    or any(other != pairing_id and hmac.compare_digest(digest, item.certificate.sha256)
                           for other, item in self.records.items())):
                return 409, {"error": "certificate already used", "code": "certificate_used"}
            if ready is not None:
                refusal = ready(record.environment)
                if refusal is not None:
                    return refusal
            self._save({**self.records, pairing_id: record})
        if self.error:
            return 503, {"error": self.error}
        return 200, {"on": record is not None}
