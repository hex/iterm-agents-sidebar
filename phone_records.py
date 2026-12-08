# ABOUTME: Stores paired phone certificates with atomic replacement and directory durability.
# ABOUTME: Holds the exclusive daemon lock while opening and pruning the records file.
import fcntl
import json
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import phone

UNUSED_SECONDS = 90 * 86400
#: The records format this panel reads and writes.
VERSION = 3


class HeldLock:
    def __init__(self, fd: int):
        self.fd = fd

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


@dataclass(frozen=True)
class LockHeld:
    pass


@dataclass(frozen=True)
class LockFailed:
    error: str


def take_lock(path: Path) -> HeldLock | LockHeld | LockFailed:
    fd = None
    step = "create lock folder"
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        step = "open lock file"
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC, 0o600)
        step = "lock file"
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if fd is not None:
            os.close(fd)
        if isinstance(error, BlockingIOError):
            return LockHeld()
        return LockFailed(f"{step}: {error}")
    return HeldLock(fd)


@dataclass(frozen=True)
class Record:
    pairing_id: str
    certificate: phone.PhoneCertificate
    label: str
    created: int
    last_seen: int

    @property
    def pairing(self) -> phone.Pairing:
        return phone.Pairing(self.pairing_id, self.certificate.sha256)


@dataclass(frozen=True)
class EarlierFormat:
    """A records file of a format before VERSION: it holds no pairing this panel admits."""
    version: int


@dataclass(frozen=True)
class Landed:
    pass


@dataclass(frozen=True)
class NotWritten:
    error: str


@dataclass(frozen=True)
class Uncertain:
    error: str


class RecordsInvalid(ValueError):
    def __init__(self, path, cause):
        super().__init__(f"{path} is invalid: {cause}")


@dataclass(frozen=True)
class RecordsUnavailable:
    reason: str


@dataclass(frozen=True, init=False)
class OpenedRecords:
    lock: HeldLock
    path: Path
    records: list[Record]

    def __init__(self):
        raise TypeError("use open_records with a held lock")


def replace_earlier_format(lock: HeldLock, path: Path) -> EarlierFormat | RecordsUnavailable | None:
    """Replaces a records file of an earlier format by an empty one at once, under the lock, so the certificates
    it held leave the disk -> the format it held, why it could not be replaced, or None when it holds no earlier
    format. A file that cannot be read is left for open_records to report."""
    if not isinstance(lock, HeldLock) or lock.fd is None:
        raise ValueError("records require a held lock")
    try:
        loaded = load_records(path)
    except RecordsInvalid:
        return None
    if not isinstance(loaded, EarlierFormat):
        return None
    result = write_records(path, [])
    if not isinstance(result, Landed):
        return RecordsUnavailable(f"{path} could not be rewritten: {result.error}")
    return loaded


def open_records(lock: HeldLock, path: Path, wall: int,
                 forgotten: frozenset[str] = frozenset()) -> OpenedRecords | RecordsUnavailable:
    """The records under the lock, rewritten without those unused for 90 days and the pairing ids in
    `forgotten`: Forgets whose own write never landed. A file of an earlier format is replaced first by an
    empty one."""
    replaced = replace_earlier_format(lock, path)
    if isinstance(replaced, RecordsUnavailable):
        return replaced
    try:
        loaded = load_records(path)
    except RecordsInvalid as error:
        return RecordsUnavailable(str(error))
    assert not isinstance(loaded, EarlierFormat), "an earlier format was replaced under the lock just now"
    kept = [item for item in loaded if wall - item.last_seen <= UNUSED_SECONDS and item.pairing_id not in forgotten]
    if len(kept) != len(loaded):
        result = write_records(path, kept)
        if not isinstance(result, Landed):
            return RecordsUnavailable(f"{path} could not be rewritten: {result.error}")
    opened = object.__new__(OpenedRecords)
    object.__setattr__(opened, "lock", lock)
    object.__setattr__(opened, "path", path)
    object.__setattr__(opened, "records", kept)
    return opened


def _object(path, value, name, keys):
    if not isinstance(value, dict):
        raise RecordsInvalid(path, f"{name} must be an object")
    if value.keys() != keys:
        raise RecordsInvalid(path, f"{name} has unexpected keys")


def _string(path, value, name):
    if not isinstance(value, str) or not value:
        raise RecordsInvalid(path, f"{name} must be a nonempty string")


def load_records(path: Path) -> list[Record] | EarlierFormat:
    try:
        doc = json.loads(path.read_text())
    except FileNotFoundError:
        return []
    except (json.JSONDecodeError, UnicodeError):
        raise RecordsInvalid(path, "not JSON") from None
    except OSError as error:
        raise RecordsInvalid(path, f"read records: {error}") from None
    if not isinstance(doc, dict):
        raise RecordsInvalid(path, "document must be an object")
    version = doc.get("version")
    if type(version) is not int:
        raise RecordsInvalid(path, "version must be an integer")
    if version < VERSION:
        return EarlierFormat(version)
    if version > VERSION:
        raise RecordsInvalid(path, f"version {version} is later than this panel reads, {VERSION}")
    _object(path, doc, "document", {"version", "pairings"})
    if not isinstance(doc["pairings"], list):
        raise RecordsInvalid(path, "pairings must be an array")
    ids, hashes = set(), set()
    loaded = []
    for index, item in enumerate(doc["pairings"]):
        name = f"pairings[{index}]"
        _object(path, item, name, {"id", "certificate", "certificate_sha256", "label", "created", "last_seen"})
        for field in ("id", "label"):
            _string(path, item[field], f"{name}.{field}")
        if not isinstance(item["certificate"], str):
            raise RecordsInvalid(path, f"{name}.certificate must be a string")
        for field in ("created", "last_seen"):
            if type(item[field]) is not int:
                raise RecordsInvalid(path, f"{name}.{field} must be an integer")
            if item[field] < 0:
                raise RecordsInvalid(path, f"{name}.{field} must be nonnegative")
        digest = item["certificate_sha256"]
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise RecordsInvalid(path, f"{name}.certificate_sha256 must be 64 lowercase hex characters")
        certificate = phone.check_certificate(item["certificate"])
        if isinstance(certificate, phone.Refused):
            reason = json.loads(certificate.body)["error"]
            raise RecordsInvalid(path, f"{name}.certificate is refused: {reason}")
        if certificate.sha256.hex() != digest:
            raise RecordsInvalid(path, f"{name}.certificate_sha256 does not match its certificate")
        for field, seen in (("id", ids), ("certificate_sha256", hashes)):
            if item[field] in seen:
                raise RecordsInvalid(path, f"{name}.{field} is duplicated")
            seen.add(item[field])
        loaded.append(Record(item["id"], certificate, item["label"], item["created"], item["last_seen"]))
    return loaded


def write_records(path: Path, records: list[Record]) -> Landed | NotWritten | Uncertain:
    doc = {"version": VERSION, "pairings": [
        {"id": item.pairing_id, "certificate": item.certificate.pem,
         "certificate_sha256": item.certificate.sha256.hex(),
         "label": item.label, "created": item.created, "last_seen": item.last_seen}
        for item in records]}
    temporary = None
    step = "create temporary file"
    try:
        fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".phones-", suffix=".tmp")
        step = "write temporary file"
        with os.fdopen(fd, "w") as output:
            output.write(json.dumps(doc, indent=1, sort_keys=True) + "\n")
            step = "flush temporary file"
            output.flush()
            step = "fsync temporary file"
            os.fsync(output.fileno())
            step = "close temporary file"
        step = "replace records"
        os.replace(temporary, path)
    except OSError as error:
        message = f"{step}: {error}"
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError as cleanup:
                message += f"; remove temporary file: {cleanup}"
        return NotWritten(message)
    step = "open records folder"
    try:
        folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
        try:
            step = "fsync records folder"
            os.fsync(folder)
        finally:
            try:
                os.close(folder)
            except OSError:
                step = "close records folder"
                raise
    except OSError as error:
        return Uncertain(f"{step}: {error}")
    return Landed()
