# ABOUTME: Exercises phone records on real files and locks across process boundaries.
# ABOUTME: Checks exact disk contents and failures before and after atomic replacement.
import json
import os
import stat
import subprocess
import sys
from dataclasses import replace

import pytest

import phone
from test_phone import pairing_certificate


@pytest.fixture
def certificate(tmp_path):
    folder = tmp_path / "certificate"
    folder.mkdir()
    result = phone.check_certificate(pairing_certificate(folder, ["basicConstraints=CA:FALSE"]).read_text())
    assert isinstance(result, phone.PhoneCertificate)
    return result


def sample_record(certificate):
    import phone_records as records

    return records.Record("pairing-placeholder", certificate, "phone", 100, 200)


def document(certificate):
    return {"version": 3, "pairings": [{"id": "pairing-placeholder", "certificate": certificate.pem,
            "certificate_sha256": certificate.sha256.hex(), "label": "phone", "created": 100, "last_seen": 200}]}


def test_records_round_trip_with_private_exact_contents(tmp_path, certificate):
    import phone_records as records

    path = tmp_path / "phones.json"
    assert records.load_records(path) == []
    record = sample_record(certificate)
    assert records.write_records(path, [record]) == records.Landed()
    assert path.read_text() == json.dumps(document(certificate), indent=1, sort_keys=True) + "\n"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert records.load_records(path) == [record]
    assert record.pairing == phone.Pairing(record.pairing_id, certificate.sha256)


@pytest.mark.parametrize(("field", "value", "cause"), [
    ("document", "{", "not JSON"), ("document", "[]", "document must be an object"),
    ("version", True, "version must be an integer"), ("version", "3", "version must be an integer"),
    ("extra", None, "document has unexpected keys"), ("missing", None, "version must be an integer"),
    ("pairings", {}, "pairings must be an array"), ("record", [], "pairings[0] must be an object"),
    ("record-extra", None, "pairings[0] has unexpected keys"),
    ("record-missing", None, "pairings[0] has unexpected keys"),
    ("id", "", "pairings[0].id must be a nonempty string"),
    ("label", 2, "pairings[0].label must be a nonempty string"),
    ("created", True, "pairings[0].created must be an integer"),
    ("created", 1.5, "pairings[0].created must be an integer"),
    ("last_seen", -1, "pairings[0].last_seen must be nonnegative"),
    ("certificate_sha256", "AB" * 32, "pairings[0].certificate_sha256 must be 64 lowercase hex characters"),
    ("certificate_sha256", "a" * 63, "pairings[0].certificate_sha256 must be 64 lowercase hex characters"),
    ("certificate_sha256", 5, "pairings[0].certificate_sha256 must be 64 lowercase hex characters"),
    ("duplicate-id", None, "pairings[1].id is duplicated"),
    ("duplicate-hash", None, "pairings[1].certificate_sha256 is duplicated"),
])
def test_invalid_records_report_the_field_without_values(tmp_path, certificate, field, value, cause):
    import phone_records as records

    doc = document(certificate)
    item = doc["pairings"][0]
    if field == "extra":
        doc["extra"] = None
    elif field == "missing":
        del doc["version"]
    elif field in ("version", "pairings"):
        doc[field] = value
    elif field == "record":
        doc["pairings"][0] = value
    elif field == "record-extra":
        item["extra"] = None
    elif field == "record-missing":
        del item["id"]
    elif field.startswith("duplicate-"):
        duplicate = dict(item)
        if field == "duplicate-id":
            other = tmp_path / "other"
            other.mkdir()
            cert = phone.check_certificate(pairing_certificate(other, ["basicConstraints=CA:FALSE"]).read_text())
            duplicate.update(certificate=cert.pem, certificate_sha256=cert.sha256.hex())
        else:
            duplicate["id"] = "another-id"
        doc["pairings"].append(duplicate)
    elif field != "document":
        item[field] = value
    path = tmp_path / "phones.json"
    path.write_text(value if field == "document" else json.dumps(doc))
    before = path.read_bytes()
    with pytest.raises(records.RecordsInvalid) as caught:
        records.load_records(path)
    assert str(caught.value) == f"{path} is invalid: {cause}"
    assert path.read_bytes() == before


@pytest.mark.parametrize(("failure", "step", "uncertain"), [
    ("replace", "replace records", False), ("file-fsync", "fsync temporary file", False),
    ("folder-fsync", "fsync records folder", True),
    ("folder-close", "close records folder", True),
])
def test_atomic_write_failure_preserves_the_correct_disk_version(tmp_path, monkeypatch, certificate, failure, step, uncertain):
    import phone_records as records

    path = tmp_path / "phones.json"
    path.write_bytes(b"previous bytes\n")
    fsync = os.fsync
    close = os.close

    def fail_replace(*args):
        raise OSError("disk failure")

    def fail_fsync(fd):
        folder = stat.S_ISDIR(os.fstat(fd).st_mode)
        if folder == (failure == "folder-fsync"):
            raise OSError("disk failure")
        fsync(fd)

    def fail_close(fd):
        close(fd)
        raise OSError("disk failure")

    operation, replacement = ("replace", fail_replace) if failure == "replace" else (
        ("close", fail_close) if failure == "folder-close" else ("fsync", fail_fsync))
    monkeypatch.setattr(os, operation, replacement)
    result = records.write_records(path, [sample_record(certificate)])
    assert result == (records.Uncertain if uncertain else records.NotWritten)(step + ": disk failure")
    expected = (json.dumps(document(certificate), indent=1, sort_keys=True) + "\n").encode() if uncertain else b"previous bytes\n"
    assert path.read_bytes() == expected
    assert sorted(p.name for p in tmp_path.iterdir()) == ["certificate", "phones.json"]


def test_read_only_folder_refuses_a_write(tmp_path):
    import phone_records as records

    tmp_path.chmod(0o500)
    try:
        result = records.write_records(tmp_path / "phones.json", [])
        assert isinstance(result, records.NotWritten)
        assert result.error.startswith("create temporary file: [Errno 13] Permission denied:")
        assert list(tmp_path.iterdir()) == []
    finally:
        tmp_path.chmod(0o700)


def test_lock_excludes_other_owners_and_releases(tmp_path):
    import phone_records as records

    path = tmp_path / "private" / "phones.lock"
    held = records.take_lock(path)
    assert isinstance(held, records.HeldLock)
    try:
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert records.take_lock(path) == records.LockHeld()
        child = subprocess.run([sys.executable, "-c", "import pathlib,sys,phone_records as r; print(type(r.take_lock(pathlib.Path(sys.argv[1]))).__name__)", str(path)],
                               capture_output=True, text=True, timeout=5)
        assert (child.returncode, child.stdout, child.stderr) == (0, "LockHeld\n", "")
    finally:
        held.release()
    again = records.take_lock(path)
    assert isinstance(again, records.HeldLock)
    again.release()


def test_exec_does_not_keep_the_parent_lock(tmp_path):
    import phone_records as records

    path = tmp_path / "phones.lock"
    held = records.take_lock(path)
    child = subprocess.Popen([sys.executable, "-c", "import sys; print('ready', flush=True); sys.stdin.read()"],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, close_fds=False)
    try:
        assert child.stdout.readline() == "ready\n"
        held.release()
        again = records.take_lock(path)
        assert isinstance(again, records.HeldLock)
        again.release()
        assert child.poll() is None
    finally:
        held.release()
        stdout, stderr = child.communicate("", timeout=5)
    assert (child.returncode, stdout, stderr) == (0, "", "")


def test_lock_failure_names_the_step(tmp_path):
    import phone_records as records

    parent = tmp_path / "file"
    parent.write_text("file")
    result = records.take_lock(parent / "phones.lock")
    assert result == records.LockFailed(f"create lock folder: [Errno 17] File exists: '{parent}'")


@pytest.mark.parametrize("case", ["prune", "unchanged", "invalid", "rewrite-failed"])
def test_open_records_under_lock(tmp_path, monkeypatch, certificate, case):
    import phone_records as records

    path = tmp_path / "phones.json"
    kept = sample_record(certificate)
    stale_folder = tmp_path / "stale"
    stale_folder.mkdir()
    stale_cert = phone.check_certificate(pairing_certificate(stale_folder, ["basicConstraints=CA:FALSE"]).read_text())
    stale = replace(kept, pairing_id="stale", certificate=stale_cert, last_seen=199)
    contents = [kept] if case == "unchanged" else [kept, stale]
    assert records.write_records(path, contents) == records.Landed()
    if case == "invalid":
        path.write_bytes(b"{")
    before = path.read_bytes()
    inode = path.stat().st_ino
    if case == "rewrite-failed":
        def fail_replace(*args):
            raise OSError("disk failure")
        monkeypatch.setattr(os, "replace", fail_replace)
    lock = records.take_lock(tmp_path / "phones.lock")
    try:
        opened = records.open_records(lock, path, 200 + 90 * 86400)
        if case == "invalid":
            assert opened == records.RecordsUnavailable(f"{path} is invalid: not JSON")
        elif case == "rewrite-failed":
            assert opened == records.RecordsUnavailable(f"{path} could not be rewritten: replace records: disk failure")
        else:
            assert isinstance(opened, records.OpenedRecords)
            assert (opened.lock, opened.path, opened.records) == (lock, path, [kept])
            assert records.load_records(path) == [kept]
        if case != "prune":
            assert path.read_bytes() == before
            assert path.stat().st_ino == inode
    finally:
        lock.release()


@pytest.mark.parametrize(("value", "cause"), [(None, "pairings[0].certificate must be a string"),
    ("", "pairings[0].certificate is refused: expected exactly one certificate"),
    ("garbage", "pairings[0].certificate is refused: expected exactly one certificate"),
    ("ca", "pairings[0].certificate is refused: certificate can vouch for others")])
def test_records_refuse_unusable_certificates(tmp_path, certificate, value, cause):
    import phone_records as records

    doc = document(certificate)
    if value == "ca":
        folder = tmp_path / "ca"
        folder.mkdir()
        value = pairing_certificate(folder, ["basicConstraints=critical,CA:TRUE"]).read_text()
    doc["pairings"][0]["certificate"] = value
    path = tmp_path / "phones.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(records.RecordsInvalid) as caught:
        records.load_records(path)
    assert str(caught.value) == f"{path} is invalid: {cause}"


def test_records_refuse_a_certificate_swapped_without_its_hash(tmp_path, certificate):
    import phone_records as records

    doc = document(certificate)
    folder = tmp_path / "other"
    folder.mkdir()
    doc["pairings"][0]["certificate"] = pairing_certificate(folder, ["basicConstraints=CA:FALSE"]).read_text()
    path = tmp_path / "phones.json"
    path.write_text(json.dumps(doc))
    with pytest.raises(records.RecordsInvalid) as caught:
        records.load_records(path)
    assert str(caught.value) == f"{path} is invalid: pairings[0].certificate_sha256 does not match its certificate"


@pytest.mark.parametrize("version", [1, 2])
def test_an_earlier_format_opens_as_no_pairings_and_is_replaced_at_once_by_an_empty_one(tmp_path, certificate, version):
    import phone_records as records

    path = tmp_path / "phones.json"
    path.write_text(json.dumps({"version": version, "pairings": [
        {"id": "pairing-placeholder", "certificate": certificate.pem, "certificate_sha256": certificate.sha256.hex(),
         "node_id": "nPHONEnodeCNTRL", "label": "phone", "created": 100, "last_seen": 200,
         "scope": {"owner_user_id": "1001", "tailnet": "jane.roe@example.com",
                   "node_id": "nMACnodeCNTRL", "node_name": "mac.tail1234.ts.net"}}]}))
    lock = records.take_lock(tmp_path / "phones.lock")
    try:
        opened = records.open_records(lock, path, 300)
        assert isinstance(opened, records.OpenedRecords)
        assert opened.records == []
        assert path.read_text() == '{\n "pairings": [],\n "version": 3\n}\n'
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    finally:
        lock.release()


def test_a_later_format_fails_the_open_naming_its_version_and_leaves_the_file(tmp_path, certificate):
    import phone_records as records

    doc = document(certificate)
    doc["version"] = 4
    path = tmp_path / "phones.json"
    path.write_text(json.dumps(doc))
    before = path.read_bytes()
    lock = records.take_lock(tmp_path / "phones.lock")
    try:
        assert records.open_records(lock, path, 300) == records.RecordsUnavailable(
            f"{path} is invalid: version 4 is later than this panel reads, 3")
        assert path.read_bytes() == before
    finally:
        lock.release()
