# ABOUTME: Exercises the Mac's phone identity with real OpenSSL, files and held locks.
# ABOUTME: Checks private creation, stable public-key pins and explicit refusal states.
import hashlib
import json
import os
import ssl
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from test_phone import pairing_certificate


@pytest.fixture
def lock(tmp_path):
    import phone_records

    held = phone_records.take_lock(tmp_path / "phone.lock")
    assert isinstance(held, phone_records.HeldLock)
    try:
        yield held
    finally:
        held.release()


def openssl_script(tmp_path, source):
    binary = tmp_path / "openssl"
    binary.write_text(f"#!{sys.executable}\n" + source)
    binary.chmod(0o700)
    return binary


def existing_pair(folder):
    folder.mkdir(mode=0o700)
    cert = pairing_certificate(folder, ["basicConstraints=critical,CA:FALSE"])
    for path in (folder / "key.pem", cert):
        path.chmod(0o600)
    return folder


@pytest.mark.parametrize("mask", [0o022, 0o777])
def test_identity_creates_private_pair_with_named_curve_and_reopens_unchanged(tmp_path, lock, mask):
    import phone_identity

    folder = tmp_path / "identity"
    trace = tmp_path / "argv.jsonl"
    binary = openssl_script(tmp_path, 'import json, os, sys\n'
                            'from pathlib import Path\n'
                            'mask = os.umask(0o077)\nos.umask(mask)\n'
                            f'with Path({str(trace)!r}).open("a") as out:\n'
                            '    out.write(json.dumps({"argv": sys.argv[1:], "umask": mask}) + "\\n")\n'
                            'os.execv("/usr/bin/openssl", ["/usr/bin/openssl", *sys.argv[1:]])\n')
    previous = os.umask(mask)
    try:
        result = phone_identity.open_identity(lock, folder, openssl=binary)
    finally:
        os.umask(previous)

    assert isinstance(result, phone_identity.Identity)
    assert (result.folder, result.key_path, result.cert_path) == (folder, folder / "key.pem", folder / "cert.pem")
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert [stat.S_IMODE(path.stat().st_mode) for path in (result.key_path, result.cert_path)] == [0o600, 0o600]
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(result.cert_path, result.key_path)
    public = subprocess.run(["/usr/bin/openssl", "x509", "-pubkey", "-noout", "-in", str(result.cert_path)],
                            capture_output=True, check=True, timeout=5).stdout
    der = subprocess.run(["/usr/bin/openssl", "pkey", "-pubin", "-outform", "DER"], input=public,
                         capture_output=True, check=True, timeout=5).stdout
    assert len(der) == 91
    assert result.spki_sha256 == hashlib.sha256(der).digest()
    before = [(path.stat().st_ino, path.read_bytes()) for path in (result.key_path, result.cert_path)]
    assert phone_identity.open_identity(lock, folder, openssl=binary) == result
    assert [(path.stat().st_ino, path.read_bytes()) for path in (result.key_path, result.cert_path)] == before
    calls = [json.loads(line) for line in trace.read_text().splitlines()]
    key_tmp, cert_tmp = calls[0]["argv"][-3], calls[0]["argv"][-1]
    assert [Path(path).parent for path in (key_tmp, cert_tmp)] == [folder, folder]
    assert all(Path(path).name.startswith(".identity-") and Path(path).suffix == ".tmp" for path in (key_tmp, cert_tmp))
    assert key_tmp != cert_tmp
    assert calls == [
        {"argv": ["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1",
                  "-pkeyopt", "ec_param_enc:named_curve", "-nodes", "-days", "36500", "-subj",
                  "/CN=agents-sidebar", "-addext", "basicConstraints=critical,CA:FALSE",
                  "-keyout", key_tmp, "-out", cert_tmp], "umask": 0o077},
        {"argv": ["x509", "-pubkey", "-noout", "-in", str(result.cert_path)], "umask": mask},
        {"argv": ["x509", "-pubkey", "-noout", "-in", str(result.cert_path)], "umask": previous},
    ]
    assert sorted(path.name for path in folder.iterdir()) == ["cert.pem", "key.pem"]


@pytest.mark.parametrize("case", ["none", "wrong-type", "released"])
def test_identity_requires_a_live_held_lock(tmp_path, lock, case):
    import phone_identity

    if case == "released":
        lock.release()
    held = {"none": None, "wrong-type": object(), "released": lock}[case]
    with pytest.raises(ValueError) as caught:
        phone_identity.open_identity(held, tmp_path / "identity")

    assert str(caught.value) == "identity requires a held lock"
    assert not (tmp_path / "identity").exists()


@pytest.mark.parametrize("name", ["key.pem", "cert.pem"])
def test_identity_refuses_a_partial_pair_without_replacing_anything(tmp_path, lock, name):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    (folder / name).unlink()
    before = {path.name: path.read_bytes() for path in folder.iterdir()}

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(f"{name} missing")
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_identity_in_a_folder_with_neither_file_is_unreadable_and_makes_no_key(tmp_path, lock):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    (folder / "key.pem").unlink()
    (folder / "cert.pem").unlink()

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(
        "key.pem and cert.pem missing")
    assert list(folder.iterdir()) == []


def test_making_an_identity_replaces_the_pair_with_a_new_key(tmp_path, lock):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    old = phone_identity.open_identity(lock, folder)
    assert isinstance(old, phone_identity.Identity)

    made = phone_identity.make_identity(lock, folder)

    assert isinstance(made, phone_identity.Identity) and made.spki_sha256 != old.spki_sha256
    assert phone_identity.open_identity(lock, folder) == made
    assert sorted(path.name for path in folder.iterdir()) == ["cert.pem", "key.pem"]


def test_a_new_pair_that_cannot_be_made_leaves_neither_old_file_to_come_back_on(tmp_path, lock):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    binary = openssl_script(tmp_path, "import sys\nsys.exit(7)\n")

    made = phone_identity.make_identity(lock, folder, openssl=binary)

    assert made == phone_identity.IdentityUnreadable("make key and certificate: openssl exited 7")
    assert list(folder.iterdir()) == []


@pytest.mark.parametrize(("name", "mode", "expected"), [
    ("key.pem", 0o644, "key.pem mode is 644, not 600"),
    ("cert.pem", 0o640, "cert.pem mode is 640, not 600"),
    ("key.pem", 0o400, "key.pem mode is 400, not 600"),
    ("cert.pem", 0o1600, "cert.pem mode is 1600, not 600"),
    (".", 0o755, "folder mode is 755, not 700"),
    (".", 0o1700, "folder mode is 1700, not 700"),
])
def test_identity_refuses_modes_without_repairing_them(tmp_path, lock, name, mode, expected):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    path = folder / name
    path.chmod(mode)
    before = {path.name: path.read_bytes() for path in folder.iterdir()}

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(expected)
    assert stat.S_IMODE(path.stat().st_mode) == mode
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


@pytest.mark.parametrize(("name", "kind"), [
    ("key.pem", "directory"), ("cert.pem", "directory"),
    ("key.pem", "symlink"), ("cert.pem", "symlink"), ("key.pem", "dangling"),
])
def test_identity_requires_regular_files_without_following_links(tmp_path, lock, name, kind):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    path = folder / name
    target = tmp_path / "saved.pem"
    path.rename(target)
    if kind == "directory":
        path.mkdir(mode=0o600)
    else:
        path.symlink_to(target if kind == "symlink" else tmp_path / "absent.pem")

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(
        f"{name} is not a regular file")
    assert target.is_file()


@pytest.mark.parametrize("case", ["mismatched", "corrupt-key", "corrupt-cert"])
def test_identity_reports_ssl_failure_without_changing_the_pair(tmp_path, lock, case):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    if case == "mismatched":
        other = existing_pair(tmp_path / "other")
        (folder / "key.pem").write_bytes((other / "key.pem").read_bytes())
    else:
        (folder / ("key.pem" if case == "corrupt-key" else "cert.pem")).write_text("not PEM")
    before = {path.name: path.read_bytes() for path in folder.iterdir()}
    with pytest.raises(ssl.SSLError) as caught:
        ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(folder / "cert.pem", folder / "key.pem")

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(
        f"key and certificate do not load together: {caught.value}")
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_identity_removes_only_leftover_temporary_files_on_creation(tmp_path, lock):
    import phone_identity

    folder = tmp_path / "identity"
    folder.mkdir(mode=0o755)
    (folder / ".identity-leftover.tmp").write_text("interrupted")
    (folder / "keep.txt").write_text("keep")

    assert isinstance(phone_identity.make_identity(lock, folder), phone_identity.Identity)
    assert sorted(path.name for path in folder.iterdir()) == ["cert.pem", "keep.txt", "key.pem"]
    assert (folder / "keep.txt").read_text() == "keep"


@pytest.mark.parametrize("exists", [False, True])
def test_identity_missing_openssl_is_reported_without_temporary_files(tmp_path, lock, exists):
    import phone_identity

    folder = existing_pair(tmp_path / "identity") if exists else tmp_path / "identity"
    binary = tmp_path / "missing"
    before = {path.name: path.read_bytes() for path in folder.iterdir()} if exists else {}
    step = "read public key" if exists else "make key and certificate"

    assert phone_identity.open_identity(lock, folder, openssl=binary) == phone_identity.IdentityUnreadable(
        f"{step}: [Errno 2] No such file or directory: '{binary}'")
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


@pytest.mark.parametrize("exists", [False, True])
def test_identity_openssl_timeout_is_bounded_and_cleans_temporaries(tmp_path, lock, exists):
    import phone_identity

    folder = existing_pair(tmp_path / "identity") if exists else tmp_path / "identity"
    binary = openssl_script(tmp_path, "import time\ntime.sleep(10)\n")
    before = {path.name: path.read_bytes() for path in folder.iterdir()} if exists else {}
    step = "read public key" if exists else "make key and certificate"
    started = time.monotonic()

    result = phone_identity.open_identity(lock, folder, openssl=binary)

    assert time.monotonic() - started < 6
    assert result == phone_identity.IdentityUnreadable(f"{step}: openssl timed out after 5 s")
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


@pytest.mark.parametrize("exists", [False, True])
def test_identity_openssl_exit_is_reported_without_its_output(tmp_path, lock, exists):
    import phone_identity

    folder = existing_pair(tmp_path / "identity") if exists else tmp_path / "identity"
    binary = openssl_script(tmp_path, 'import sys\nprint("placeholder file contents", file=sys.stderr)\nsys.exit(7)\n')
    step = "read public key" if exists else "make key and certificate"
    before = {path.name: path.read_bytes() for path in folder.iterdir()} if exists else {}

    assert phone_identity.open_identity(lock, folder, openssl=binary) == phone_identity.IdentityUnreadable(
        f"{step}: openssl exited 7")
    assert {path.name: path.read_bytes() for path in folder.iterdir()} == before


def test_identity_refuses_a_public_key_other_than_named_curve_p256(tmp_path, lock):
    import phone_identity

    folder = tmp_path / "identity"
    folder.mkdir(mode=0o700)
    subprocess.run(["/usr/bin/openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt",
                    "ec_paramgen_curve:secp384r1", "-pkeyopt", "ec_param_enc:named_curve",
                    "-nodes", "-days", "1", "-subj", "/CN=agents-sidebar", "-addext",
                    "basicConstraints=CA:FALSE", "-keyout", str(folder / "key.pem"),
                    "-out", str(folder / "cert.pem")], capture_output=True, check=True, timeout=5, umask=0o077)

    assert phone_identity.open_identity(lock, folder) == phone_identity.IdentityUnreadable(
        "public key is 120 bytes, not a named-curve P-256 key")


@pytest.mark.parametrize("output", [b"", b"garbage", b"-----END PUBLIC KEY-----\n-----BEGIN PUBLIC KEY-----",
    b"-----BEGIN PUBLIC KEY-----\nYWJj\n-----END PUBLIC KEY-----\n" * 2,
    b"garbage-----BEGIN PUBLIC KEY-----\nYWJj\n-----END PUBLIC KEY-----"])
def test_identity_requires_one_public_key_pem_block(tmp_path, lock, output):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    binary = openssl_script(tmp_path, f'import sys\nsys.stdout.buffer.write({output!r})\n')

    assert phone_identity.open_identity(lock, folder, openssl=binary) == phone_identity.IdentityUnreadable(
        "public key output is not one PUBLIC KEY PEM block")


@pytest.mark.parametrize("body", [b"!!!!", b"garbage", b"\xff"])
def test_identity_requires_base64_public_key_bytes(tmp_path, lock, body):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    output = b"-----BEGIN PUBLIC KEY-----\n" + body + b"\n-----END PUBLIC KEY-----"
    binary = openssl_script(tmp_path, f'import sys\nsys.stdout.buffer.write({output!r})\n')

    assert phone_identity.open_identity(lock, folder, openssl=binary) == phone_identity.IdentityUnreadable(
        "public key PEM body is not base64")


@pytest.mark.parametrize("step", ["create identity folder", "replace cert.pem", "replace key.pem"])
def test_identity_filesystem_failure_names_the_step_and_cleans_its_pair(tmp_path, lock, step):
    import phone_identity

    folder = tmp_path / "identity"
    trace = tmp_path / "temporary-paths.json"
    if step == "create identity folder":
        folder.write_text("occupied")
        result = phone_identity.open_identity(lock, folder)
        assert result == phone_identity.IdentityUnreadable(
            f"{step}: [Errno 17] File exists: '{folder}'")
        assert folder.read_text() == "occupied"
        return
    name = step.removeprefix("replace ")
    binary = openssl_script(tmp_path, 'import json, subprocess, sys\n'
                            'from pathlib import Path\n'
                            'result = subprocess.run(["/usr/bin/openssl", *sys.argv[1:]], capture_output=True, timeout=5)\n'
                            'if result.returncode != 0:\n    sys.exit(result.returncode)\n'
                            f'Path({str(trace)!r}).write_text(json.dumps(sys.argv[1:]))\n'
                            f'Path({str(folder / name)!r}).mkdir(mode=0o700)\n')

    result = phone_identity.open_identity(lock, folder, openssl=binary)

    argv = json.loads(trace.read_text())
    source = argv[-1] if name == "cert.pem" else argv[-3]
    assert result == phone_identity.IdentityUnreadable(
        f"{step}: [Errno 21] Is a directory: '{source}' -> '{folder / name}'")
    assert sorted(path.name for path in folder.iterdir()) == [name]
    assert (folder / name).is_dir()


def test_identity_unsearchable_folder_reports_inspection_failure(tmp_path, lock):
    import phone_identity

    folder = existing_pair(tmp_path / "identity")
    folder.chmod(0o600)
    try:
        result = phone_identity.open_identity(lock, folder)
    finally:
        folder.chmod(0o700)

    assert result == phone_identity.IdentityUnreadable(
        f"inspect identity files: [Errno 13] Permission denied: '{folder / 'key.pem'}'")
