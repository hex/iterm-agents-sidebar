# ABOUTME: Checks what the Simulator drivers share to end a run: every teardown step attempted whatever the one before it
# ABOUTME: did, each failure named at the end, a command that ends with the wait for it, and a tmux server killed by socket.
import asyncio
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "phone-app" / "UITests"))

from e2e_teardown import TeardownFailed, attempted, kill_tmux_server, ran  # noqa: E402
from gateway_peer import until  # noqa: E402
from test_phone_terminal import CLEAN_ENV, Server  # noqa: E402


async def test_every_step_is_attempted_in_order_and_each_failure_is_named_at_the_end():
    taken, said = [], []

    def gateway():
        taken.append("gateway")
        raise RuntimeError("its group outlived the kill")

    async def simulator():
        taken.append("simulator")

    async def tmux():
        taken.append("tmux")
        raise AssertionError("it still runs")

    def folders():
        taken.append("folders")

    with pytest.raises(TeardownFailed) as failed:
        await attempted([("stop the gateway", gateway), ("delete the Simulator", simulator),
                         ("kill the tmux server", tmux), ("remove the folders", folders)], said.append)
    assert taken == ["gateway", "simulator", "tmux", "folders"]
    assert str(failed.value) == ("2 of 4 teardown steps failed: stop the gateway (RuntimeError: its group outlived the "
                                 "kill); kill the tmux server (AssertionError: it still runs)")
    assert said == ["teardown: stop the gateway failed: RuntimeError: its group outlived the kill",
                    "teardown: kill the tmux server failed: AssertionError: it still runs"]


async def test_steps_that_all_hold_raise_nothing():
    taken, said = [], []
    await attempted([("stop the gateway", lambda: taken.append("gateway"))], said.append)
    assert (taken, said) == (["gateway"], [])


async def test_a_command_whose_wait_is_cancelled_has_ended_when_the_cancel_goes_on(tmp_path):
    noted = tmp_path / "pid"
    waiting = asyncio.ensure_future(ran(["/bin/sh", "-c", f"echo $$ > {noted}; exec sleep 60"], 120))
    await until(lambda: noted.exists() and noted.read_text().strip())
    pid = int(noted.read_text())
    os.kill(pid, 0)
    waiting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiting
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


async def test_a_command_that_fails_or_outlasts_its_seconds_says_which_and_what_it_printed(tmp_path):
    assert await ran(["/bin/sh", "-c", "echo booted"], 10) == "booted\n"
    with pytest.raises(AssertionError) as failed:
        await ran(["/bin/sh", "-c", "echo no such device; exit 3"], 10)
    assert str(failed.value) == "['/bin/sh', '-c', 'echo no such device; exit 3'] exited 3: no such device\n"
    noted = tmp_path / "pid"
    with pytest.raises(AssertionError) as failed:
        await ran(["/bin/sh", "-c", f"echo $$ > {noted}; exec sleep 60"], 0.5)
    assert str(failed.value) == (f"['/bin/sh', '-c', 'echo $$ > {noted}; exec sleep 60'] had not ended after 0.5 s "
                                 "and was killed")
    with pytest.raises(ProcessLookupError):
        os.kill(int(noted.read_text()), 0)


def test_a_tmux_server_is_killed_by_its_socket_with_no_pid_handed_in():
    # A Unix socket's path has about 104 bytes, so the server's folder sits directly under /private/tmp.
    folder = Path(tempfile.mkdtemp(prefix="te-", dir="/private/tmp"))
    tmux = Server(env={**CLEAN_ENV, "TMUX_TMPDIR": str(folder)})
    try:
        tmux.run("new-session", "-d", "-s", "main", "sleep 60")
        pid = int(tmux.run("display-message", "-p", "#{pid}"))
        assert kill_tmux_server(tmux) == pid
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)
        # A server already gone is no failure: the step runs whether or not the server ever started.
        assert kill_tmux_server(tmux) is None
    finally:
        tmux.run("kill-server", check=False)
        shutil.rmtree(folder)

