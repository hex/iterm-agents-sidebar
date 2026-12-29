# ABOUTME: Exercises the gateway's provider-token cache and per-environment input with a local executable.
# ABOUTME: Changes a registration while a delivery is pending to check which token a refusal removes.
import asyncio
import base64
import hmac
import json
import sys

import pytest

from phone_push_records import PushRecords
from phone_push_sender import Sender, valid_notice
from test_phone import pairing_certificate

NOTICE = dict(kind="asks", notice="ab" * 16, session="test", question="cd" * 16, title="Panel", text="Prompt",
              buttons=[{"pick": "yes", "label": "Yes"}, {"pick": "no", "label": "No"}])


def test_finished_notices_have_neither_question_nor_buttons():
    finished = dict(NOTICE, kind="finished", text="Finished", question=None, buttons=[])
    assert valid_notice(finished)
    assert not valid_notice(dict(finished, question=NOTICE["question"]))
    assert not valid_notice(dict(finished, buttons=NOTICE["buttons"]))


def stand_in(folder):
    script = folder / "agents-push"
    script.write_text(f"#!{sys.executable}\n" + """
import json, sys, time
from pathlib import Path
assert len(sys.argv) == 1
request = json.load(sys.stdin)
root = Path(__file__).parent
env = request["environment"]
(root / env).write_text(json.dumps(request))
for _ in range(500):
    if not (root / "hold").exists():
        break
    time.sleep(.01)
sys.stdout.write((root / (env + ".reply")).read_text())
""")
    script.chmod(0o700)
    return script


def registration(folder, env, token):
    cert_folder = folder / (env + "-certificate")
    cert_folder.mkdir()
    pem = pairing_certificate(cert_folder, ["basicConstraints=CA:FALSE"]).read_text()
    return dict(on=True, certificate=pem, device_token=token, environment=env, topic="test.example",
                seal_to=base64.b64encode(b"\x04" + bytes(range(64))).decode())


def answer(folder, env, pairing, token, status):
    result = dict(pairing=pairing, status=status, reason=None if status == 200 else "Unregistered")
    (folder / (env + ".reply")).write_text(json.dumps(dict(token=token, results=[result])))


@pytest.mark.asyncio
async def test_two_environments_reuse_only_their_own_unexpired_token(tmp_path):
    logs = []
    store = PushRecords(tmp_path / "phone-push.json", logs.append)
    keys = tmp_path / "push"
    keys.mkdir()
    metadata, expected = {}, {}
    phones = [("one", "sandbox", "ab"), ("two", "production", "cd")]
    for pairing, env, device in phones:
        body = registration(tmp_path, env, device)
        assert store.register(pairing, body, set()) == (200, {"on": True})
        metadata[env] = dict(file=f"AuthKey_{pairing}.p8", team_id="TEST", key_id=pairing)
        path = keys / metadata[env]["file"]
        path.touch()
        key = bytes.fromhex(json.loads(store.path.read_bytes())["collapse_key"])
        push = dict(pairing=pairing, device_token=device, topic="test.example", seal_to=body["seal_to"],
                    collapse_id=hmac.digest(key, b"test", "sha256").hex(), notice=NOTICE)
        expected[env] = dict(environment=env, key=str(path), key_id=pairing, team_id="TEST", pushes=[push])
    (keys / "keys.json").write_text(json.dumps(metadata))
    sender = Sender(store, logs.append, executable=stand_in(tmp_path), clock=lambda: now)
    for now in (100, 2499, 2500):
        for pairing, env, _ in phones:
            token = dict(jwt=env, made=100)
            expected[env]["token"] = token if now == 2499 else None
            answer(tmp_path, env, pairing, token, 200)
        assert await sender.send(NOTICE) == (200, {"posted": ["one", "two"], "failed": []})
        for env in expected:
            assert json.loads((tmp_path / env).read_text()) == expected[env]
    assert logs == []


@pytest.mark.asyncio
async def test_unregistered_removes_only_the_sent_token(tmp_path):
    store = PushRecords(tmp_path / "phone-push.json", lambda line: None)
    body = registration(tmp_path, "sandbox", "ab")
    assert store.register("one", body, set()) == (200, {"on": True})
    keys = tmp_path / "push"
    keys.mkdir()
    (keys / "AuthKey_one.p8").touch()
    (keys / "keys.json").write_text(json.dumps({"sandbox": dict(file="AuthKey_one.p8", team_id="TEST", key_id="one")}))
    sender = Sender(store, lambda line: None, executable=stand_in(tmp_path), clock=lambda: 100)
    answer(tmp_path, "sandbox", "one", dict(jwt="test", made=100), 410)
    hold = tmp_path / "hold"
    hold.touch()
    pending = asyncio.create_task(sender.send(NOTICE))
    try:
        for _ in range(300):
            if (tmp_path / "sandbox").exists():
                break
            await asyncio.sleep(.01)
        assert (tmp_path / "sandbox").exists()
        assert store.register("one", dict(body, device_token="cd"), set()) == (200, {"on": True})
    finally:
        hold.unlink()
    refused = (200, {"posted": [], "failed": [{"pairing": "one", "reason": "Unregistered"}]})
    assert await pending == refused
    assert store.records["one"].device_token == "cd"
    assert await sender.send(NOTICE) == refused
    assert PushRecords(store.path, lambda line: None).records == {}
