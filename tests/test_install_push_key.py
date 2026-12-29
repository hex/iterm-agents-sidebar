# ABOUTME: Exercises push key installation in a private HOME with generated signing keys.
# ABOUTME: Checks both environments survive, originals stay intact and invalid inputs leave no copy.
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]


def install(tmp_path, environment, key, *args):
    script = shutil.copy(REPO / "install-push-key.sh", tmp_path)
    return subprocess.run([script, environment, key, *args], capture_output=True, text=True, timeout=10,
                          env={**os.environ, "HOME": str(tmp_path), "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"})


def generate(path, algorithm="EC"):
    options = ["-pkeyopt", "ec_paramgen_curve:prime256v1"] if algorithm == "EC" else []
    subprocess.run(["openssl", "genpkey", "-algorithm", algorithm, *options, "-out", path],
                   check=True, capture_output=True, timeout=15)


def test_push_keys_are_private_copies_with_a_team_per_environment(tmp_path):
    app = tmp_path / "phone-app"
    app.mkdir()
    (app / "Local.xcconfig").write_text("DEVELOPMENT_TEAM = TEAM000001\n")
    push = tmp_path / ".config/agents-sidebar/push"
    for environment, name, args in [("sandbox", "AuthKey_KEY0000001.p8", []),
                                    ("production", "AuthKey_KEY0000002.p8", ["--team", "TEAM000002"])]:
        source = tmp_path / name
        generate(source)
        original = source.read_bytes()
        result = install(tmp_path, environment, source, *args)
        assert (result.returncode, result.stdout, result.stderr) == (
            0, f"Installed the {environment} push key. Keep the original. Uninstall deletes the copy.\n", "")
        assert source.read_bytes() == original
        assert (push / name).read_bytes() == original
        assert stat.S_IMODE((push / name).stat().st_mode) == 0o600
    assert stat.S_IMODE(push.stat().st_mode) == 0o700
    assert stat.S_IMODE((push / "keys.json").stat().st_mode) == 0o600
    assert json.loads((push / "keys.json").read_text()) == {
        "sandbox": {"file": "AuthKey_KEY0000001.p8", "key_id": "KEY0000001", "team_id": "TEAM000001"},
        "production": {"file": "AuthKey_KEY0000002.p8", "key_id": "KEY0000002", "team_id": "TEAM000002"}}


def test_missing_team_and_rsa_are_refused_before_copying(tmp_path):
    key = tmp_path / "AuthKey_KEY0000001.p8"
    generate(key)
    missing = install(tmp_path, "production", key)
    assert (missing.returncode, missing.stdout, missing.stderr) == (
        1, "", "Set DEVELOPMENT_TEAM in phone-app/Local.xcconfig or pass --team.\n")
    generate(key, "RSA")
    rsa = install(tmp_path, "sandbox", key, "--team", "TEAM000001")
    assert (rsa.returncode, rsa.stdout, rsa.stderr) == (1, "", "Expected a P-256 private key.\n")
    assert not (tmp_path / ".config/agents-sidebar/push").exists()
