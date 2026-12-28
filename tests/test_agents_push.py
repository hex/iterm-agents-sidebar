# ABOUTME: Checks the sender's offline output against a phone key and OpenSSL.
# ABOUTME: Only the sealed part may carry the notice, even when text has to be cut.
import base64
import json
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run(*args, data=b""):
    return subprocess.run(args, input=data, capture_output=True, check=True, timeout=90).stdout


@pytest.fixture(scope="module")
def binaries(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sender")
    for name, source in [("send", "assets/agents-push.swift"), ("open", "tests/push_opener.swift")]:
        run("swiftc", ROOT / source, "-o", folder / name)
    return folder


@pytest.fixture
def batch(tmp_path):
    signing, phone = tmp_path / "signing.p8", tmp_path / "phone.p8"
    for path in (signing, phone):
        run("openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-out", path)
    public = run("openssl", "pkey", "-in", phone, "-pubout", "-outform", "DER")
    notice = dict(kind="asks", notice="ab" * 16, session="test-session", question="cd" * 16,
                  title="Greenhouse", text="Transplant 茉莉花苗?",
                  buttons=[dict(pick="yes", label="Proceed"), dict(pick="no", label="取消操作")])
    push = dict(pairing="test-phone", device_token="af" * 32, topic="test.example.sidebar",
                seal_to=base64.b64encode(public[-65:]).decode(), collapse_id="group", notice=notice)
    return dict(environment="sandbox", key=str(signing), key_id="KEYTEST123", team_id="TESTTEAM12",
                token=None, pushes=[push])


def offline(binaries, batch):
    return json.loads(run(binaries / "send", "--offline", data=json.dumps(batch).encode()))


def opened(binaries, tmp_path, batch):
    entry, = offline(binaries, batch)["payloads"]
    assert entry["pairing"] == "test-phone"
    payload = entry["payload"]
    wire = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    assert len(wire.encode()) <= 4096
    for word in ("Greenhouse", "Transplant", "茉莉花苗", "Proceed", "取消操作"):
        assert word not in wire
    sealed = base64.b64decode(payload.pop("sealed"), validate=True)
    assert payload == {"aps": {"alert": {"title": "Agents Sidebar", "body": "A session needs you"},
                               "mutable-content": 1, "sound": "default"}}
    return json.loads(run(binaries / "open", tmp_path / "phone.p8", data=sealed))


def test_only_the_phone_opens_the_notice(binaries, tmp_path, batch):
    assert opened(binaries, tmp_path, batch) == batch["pushes"][0]["notice"]


def test_long_question_keeps_four_whole_options(binaries, tmp_path, batch):
    notice = batch["pushes"][0]["notice"]
    notice.update(text="茉莉花苗" * 300, buttons=[dict(pick=i, label=c * 60) for i, c in enumerate("春夏秋冬", 1)])
    result = opened(binaries, tmp_path, batch)
    text = result["text"]
    assert 1 < len(text) < 1200
    assert result == dict(notice, text=notice["text"][:len(text) - 1] + "…")


def segment(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def der_integer(raw):
    value = raw.lstrip(b"\0") or b"\0"
    if value[0] >= 128:
        value = b"\0" + value
    return bytes([2, len(value)]) + value


def test_provider_signature_and_reuse(binaries, tmp_path, batch):
    start = int(time.time())
    token = offline(binaries, batch)["token"]
    assert start <= token["made"] <= int(time.time())
    header, claims, signature = token["jwt"].split(".")
    assert json.loads(segment(header)) == {"alg": "ES256", "kid": "KEYTEST123"}
    assert json.loads(segment(claims)) == {"iss": "TESTTEAM12", "iat": token["made"]}
    raw = segment(signature)
    assert len(raw) == 64
    pair = der_integer(raw[:32]) + der_integer(raw[32:])
    sig = tmp_path / "signature.der"
    sig.write_bytes(bytes([48, len(pair)]) + pair)
    public = tmp_path / "public.pem"
    run("openssl", "pkey", "-in", batch["key"], "-pubout", "-out", public)
    assert run("openssl", "dgst", "-sha256", "-verify", public, "-signature", sig,
               data=f"{header}.{claims}".encode()) == b"Verified OK\n"
    batch.update(token=token, key=str(tmp_path / "absent"))
    assert offline(binaries, batch)["token"] == token


def test_unknown_field_discloses_only_its_name(binaries, batch):
    batch["pushes"][0]["notice"]["buttons"][0]["extra"] = "private"
    result = subprocess.run([binaries / "send", "--offline"], input=json.dumps(batch).encode(),
                            capture_output=True, timeout=10)
    assert (result.returncode, result.stdout, result.stderr) == (2, b"", b"invalid field: extra\n")
