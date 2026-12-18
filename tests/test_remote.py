# ABOUTME: Tests for remote.py: reading a session's Remote Control from its state file, and logging each fault in a
# ABOUTME: state file once. Values come from the spec.
import json
import os

import pytest

import remote

PID = 4242


def state_file(tmp_path, pid=PID, **fields):
    path = tmp_path / f"{pid}.json"
    path.write_text(json.dumps({"pid": pid, "sessionId": "s-1", "status": "idle", **fields}))
    return path


def test_a_string_bridge_reads_on_and_a_null_or_absent_one_off(tmp_path):
    assert remote.read_state(state_file(tmp_path, bridgeSessionId="session_01x"), PID, 5.0) == remote.Reading("on", 5.0)
    assert remote.read_state(state_file(tmp_path, bridgeSessionId=None), PID, 5.0) == remote.Reading("off", 5.0)
    assert remote.read_state(state_file(tmp_path), PID, 5.0) == remote.Reading("off", 5.0)


def test_a_missing_file_reads_unknown_with_no_fault(tmp_path):
    assert remote.read_state(tmp_path / "9.json", 9, 5.0) == remote.Reading("unknown", 5.0)


@pytest.mark.parametrize("text, fault", [
    ('{"pid": 4242, "bridgeSess', "not whole JSON"),
    ("[1, 2]", "not a JSON object"),
    ('{"pid": 77, "bridgeSessionId": "session_01x"}', "pid 77, not 4242"),
    ('{"pid": 4242, "bridgeSessionId": 3}', "bridgeSessionId 3"),
    ('{"pid": 4242, "bridgeSessionId": ""}', "bridgeSessionId ''"),
])
def test_a_file_claude_code_would_not_write_reads_unknown_and_names_the_fault(tmp_path, text, fault):
    (tmp_path / f"{PID}.json").write_text(text)
    assert remote.read_state(tmp_path / f"{PID}.json", PID, 5.0) == remote.Reading("unknown", 5.0, fault)


def test_a_symlinked_or_oversized_state_file_reads_unknown(tmp_path):
    real = state_file(tmp_path, pid=1, bridgeSessionId="session_01x")
    os.symlink(real, tmp_path / f"{PID}.json")
    assert remote.read_state(tmp_path / f"{PID}.json", PID, 5.0).state == "unknown"
    big = tmp_path / "8.json"
    big.write_text(json.dumps({"pid": 8, "pad": "x" * remote.STATE_MAX}))
    assert remote.read_state(big, 8, 5.0) == remote.Reading("unknown", 5.0, f"{big.stat().st_size} bytes, over {remote.STATE_MAX}")


def test_read_all_reads_each_panes_own_pid(tmp_path):
    state_file(tmp_path, pid=1, bridgeSessionId="session_01x")
    state_file(tmp_path, pid=2)
    assert remote.read_all(tmp_path, {"p1": 1, "p2": 2}, 5.0) == {"p1": remote.Reading("on", 5.0),
                                                                    "p2": remote.Reading("off", 5.0)}


def test_a_fault_is_logged_once_per_pid_and_fault():
    faults = remote.Faults()
    bad = {"p1": remote.Reading("unknown", 1.0, "not whole JSON")}
    line = f"remote control: {remote.SESSIONS_DIR}/{PID}.json: not whole JSON"
    assert faults.new(bad, {"p1": PID}) == [line]
    assert faults.new(bad, {"p1": PID}) == []
