# ABOUTME: Exercises one Tailscale status read through real executable scripts.
# ABOUTME: Checks output, inherited environment, errors and bounded process lifetime.
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def executable(tmp_path, source):
    binary = tmp_path / "tailscale"
    binary.write_text(f"#!{sys.executable}\n" + source)
    binary.chmod(0o700)
    return binary


def test_status_object_keeps_arguments_and_daemon_environment(tmp_path, monkeypatch):
    import tailscale_cli

    monkeypatch.setenv("SHLVL", "1")
    binary = executable(tmp_path, 'import json, os, sys\n'
                        'if os.environ.get("SHLVL") == "1":\n'
                        '    print(json.dumps({"argv": sys.argv[1:], "BackendState": "Running"}))\n'
                        'else:\n'
                        '    print("The Tailscale GUI failed to start")\n')

    assert tailscale_cli.read_status(binary) == {"argv": ["status", "--json"], "BackendState": "Running"}


@pytest.mark.parametrize(("stdout", "stderr", "first"), [
    ("The Tailscale GUI failed to start: The operation couldn\u2019t be completed. (Tailscale.CLIError error 3.)\nmore", "", "The Tailscale GUI failed to start: The operation couldn\u2019t be completed. (Tailscale.CLIError error 3.)"),
    ("[]", "", "[]"), ("null", "", "null"), ("broken", "", "broken"),
    ("", "no output\nmore", "no output"), ("", "", ""),
    ("x" * 201 + "\nmore", "", "x" * 200),
])
def test_status_requires_a_json_object_even_on_exit_zero(tmp_path, stdout, stderr, first):
    import tailscale_cli

    binary = executable(tmp_path, f'import sys\nsys.stdout.write({stdout!r})\nsys.stderr.write({stderr!r})\n')

    assert tailscale_cli.read_status(binary) == tailscale_cli.StatusUnread(
        f"{binary} printed no JSON object: {first}")


@pytest.mark.parametrize("stderr", ["status failed\nmore", "x" * 201, ""])
def test_status_error_exit_wins_over_valid_json(tmp_path, stderr):
    import tailscale_cli

    binary = executable(tmp_path, f'import sys\nprint("{{}}")\nsys.stderr.write({stderr!r})\nsys.exit(1)\n')
    first = "status failed" if stderr.startswith("status") else stderr[:200]

    assert tailscale_cli.read_status(binary) == tailscale_cli.StatusUnread(f"{binary} exited 1: {first}")


def test_a_status_that_does_not_end_within_the_bound_is_no_answer(tmp_path):
    import tailscale_cli

    binary = executable(tmp_path, "import time\ntime.sleep(10)\n")
    started = time.monotonic()

    result = tailscale_cli.read_status(binary, timeout=0.2)

    assert time.monotonic() - started < 1.2
    assert result == tailscale_cli.NoAnswer(f"{binary} timed out after 0.2 s")


def test_a_binary_that_does_not_run_is_no_answer_and_names_the_os_error(tmp_path):
    import tailscale_cli

    binary = tmp_path / "missing"

    assert tailscale_cli.read_status(binary) == tailscale_cli.NoAnswer(
        f"{binary} not run: [Errno 2] No such file or directory: '{binary}'")
