# ABOUTME: A damaged file cannot silently turn into an empty set of notification registrations.
# ABOUTME: Both a registration change and a send must leave the file for repair.
import json

import pytest

from phone_push_records import PushRecords
from phone_push_sender import Sender
from test_phone_pairing import access_at, confirmed_phone
from test_phone_push_sender import registration, stand_in


@pytest.mark.asyncio
async def test_unreadable_records_stay_on_disk(tmp_path):
    path = tmp_path / "phone-push.json"
    path.write_bytes(b'{"version":1,')
    logs = []
    store = PushRecords(path, logs.append)
    error = "Cannot read phone-push.json"
    assert logs == [error]
    store.prune(set())
    assert store.register("one", {"on": False}, set()) == (503, {"error": error})
    notice = dict(kind="asks", notice="ab" * 16, session="test", question=None, title="Panel", text="Waiting", buttons=[])
    assert await Sender(store, logs.append).send(notice) == (503, {"error": error})
    assert path.read_bytes() == b'{"version":1,'


@pytest.mark.asyncio
async def test_registration_recovers_after_a_failed_write_and_prunes_a_failed_forget(tmp_path, monkeypatch):
    async with access_at(tmp_path, monkeypatch) as env:
        access = env.access
        one = await confirmed_phone(env)
        two = await confirmed_phone(env)
        first = registration(tmp_path, "sandbox", "ab")
        second = registration(tmp_path, "production", "cd")
        access.sender.executable = stand_in(tmp_path)
        folder = tmp_path / "push"
        folder.mkdir()
        index = {}
        for environment in ("sandbox", "production"):
            filename = f"AuthKey_{environment}.p8"
            (folder / filename).touch()
            index[environment] = dict(file=filename, key_id=environment, team_id="TEST")
        (folder / "keys.json").write_text(json.dumps(index))
        store = access.sender.store

        def registered():
            return set(json.loads(store.path.read_bytes())["records"])

        ok = (200, {"on": True})
        assert access.register(one, first) == ok
        error = "Cannot save phone-push.json: Permission denied"
        tmp_path.chmod(0o500)
        try:
            assert access.register(two, second) == (503, {"error": error})
            assert env.logs[-1] == error
            assert registered() == {one}
            assert store.records == {}
        finally:
            tmp_path.chmod(0o700)
        assert access.register(two, second) == ok
        assert registered() == {one, two}
        assert set(store.records) == {one, two}
        tmp_path.chmod(0o500)
        try:
            assert access.forget(one) is True
            assert store.error == error
            assert registered() == {one, two}
        finally:
            tmp_path.chmod(0o700)
        assert access.register(two, second) == ok
        assert registered() == {two}
        assert set(store.records) == {two}
