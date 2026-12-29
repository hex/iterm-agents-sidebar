#!/bin/bash
# ABOUTME: Copies an APNs signing key into the phone gateway's private push directory.
# ABOUTME: Records the key and team for one environment without losing the other.
set -euo pipefail
umask 077
exec python3 -I - "${BASH_SOURCE[0]}" "$@" <<'PY'
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def replace(path, data):
    stage = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with stage:
            stage.write(data)
        os.replace(stage.name, path)
    finally:
        Path(stage.name).unlink(missing_ok=True)


def install(script, args):
    if (len(args) not in (2, 4) or args[0] not in ("production", "sandbox")
            or (len(args) == 4 and args[2] != "--team")):
        sys.exit("usage: ./install-push-key.sh production|sandbox AuthKey_<key id>.p8 [--team <team id>]")
    environment, source = args[0], Path(args[1])
    match = re.fullmatch(r"AuthKey_([A-Za-z0-9]+)\.p8", source.name)
    if not match:
        sys.exit("Expected a file named AuthKey_<key id>.p8.")
    key_id = match[1]
    if len(args) == 4:
        team = args[3]
    else:
        config = Path(script).resolve().parent / "phone-app/Local.xcconfig"
        text = config.read_text() if config.is_file() else ""
        teams = re.findall(r"(?m)^[ \t]*DEVELOPMENT_TEAM[ \t]*=[ \t]*([A-Za-z0-9]+)[ \t]*(?://.*)?$", text)
        if not teams:
            sys.exit("Set DEVELOPMENT_TEAM in phone-app/Local.xcconfig or pass --team.")
        team = teams[-1]
    if not re.fullmatch(r"[A-Za-z0-9]+", team):
        sys.exit("Expected an alphanumeric team id.")

    key = source.read_bytes()
    public = subprocess.run(["openssl", "pkey", "-passin", "pass:", "-pubout", "-outform", "DER"],
                            input=key, capture_output=True, timeout=10)
    # SubjectPublicKeyInfo for id-ecPublicKey, prime256v1 and an uncompressed point.
    prefix = bytes.fromhex("3059 3013 06072a8648ce3d0201 06082a8648ce3d030107 03420004")
    if public.returncode or not public.stdout.startswith(prefix):
        sys.exit("Expected a P-256 private key.")

    push = Path.home() / ".config/agents-sidebar/push"
    push.mkdir(parents=True, mode=0o700, exist_ok=True)
    if push.is_symlink():
        sys.exit("The push directory cannot be a symbolic link.")
    push.chmod(0o700)
    index = push / "keys.json"
    records = json.loads(index.read_bytes()) if index.exists() else {}
    if not isinstance(records, dict) or set(records) - {"production", "sandbox"}:
        sys.exit("Unexpected format in push/keys.json.")
    records[environment] = {"file": source.name, "key_id": key_id, "team_id": team}
    replace(push / source.name, key)
    replace(index, (json.dumps(records) + "\n").encode())
    print(f"Installed the {environment} push key. Keep the original. Uninstall deletes the copy.")


try:
    install(sys.argv[1], sys.argv[2:])
except ValueError:
    sys.exit("Cannot read phone-app/Local.xcconfig or push/keys.json.")
except OSError as error:
    sys.exit(f"Cannot install push key: {error.strerror}")
except subprocess.TimeoutExpired:
    sys.exit("Timed out checking the push key.")
PY
