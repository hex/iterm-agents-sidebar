# ABOUTME: How the Simulator drivers end a run: every teardown step attempted whatever the one before it did, with each
# ABOUTME: failure named at the end, a command that never outlives the wait for it, and a tmux server killed by socket.
import asyncio
import inspect
import os
import subprocess
import time


class TeardownFailed(Exception):
    """One teardown step or more failed; the message names each with its error."""


async def ran(argv, seconds):
    """Runs `argv` to its end -> what it printed. It fails when the command exits non-zero, with what it printed, or
    has not ended after `seconds`. A wait that is cancelled or runs out kills the command and waits for it to be gone
    first, so a teardown that follows never works beside it."""
    process = await asyncio.create_subprocess_exec(*argv, stdout=asyncio.subprocess.PIPE,
                                                   stderr=asyncio.subprocess.STDOUT)
    try:
        printed, _ = await asyncio.wait_for(process.communicate(), seconds)
    except BaseException as error:
        if process.returncode is None:
            process.kill()
        await process.wait()
        if isinstance(error, TimeoutError):
            raise AssertionError(f"{argv} had not ended after {seconds} s and was killed") from None
        raise
    printed = printed.decode(errors="replace")
    assert process.returncode == 0, f"{argv} exited {process.returncode}: {printed}"
    return printed


def kill_tmux_server(tmux, seconds=10):
    """Kills the scratch server `tmux` (a test_phone_terminal.Server) through its own socket and waits until nothing
    answers there and the process that answered is gone: kill-server returns before the server has gone -> the pid of
    the server it killed, None when none answered. A server that never started, or already went, is no failure. tmux
    leaves the socket's file behind, so the file says nothing."""
    pid = _answer(tmux, "display-message", "-p", "#{pid}")
    tmux.run("kill-server", check=False)
    deadline = time.monotonic() + seconds

    def left():
        return _answer(tmux, "list-sessions") is not None or (pid is not None and _runs(int(pid)))

    while left() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not left(), f"tmux server {tmux.name} (pid {pid}) still runs {seconds} s after kill-server"
    return None if pid is None else int(pid)


def _answer(tmux, *args):
    """What the server prints for a command -> None when no server answers at its socket."""
    asked = subprocess.run([*tmux.prefix, *args], capture_output=True, text=True, timeout=10, env=tmux.env)
    return None if asked.returncode else asked.stdout.strip()


def _runs(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


async def attempted(steps, say):
    """Takes each (name, step) of `steps` in order, a step being a function or a coroutine function of no arguments,
    whatever the steps before it did. A step that raises is said through `say` as it fails, and once every step has
    been taken TeardownFailed names them all."""
    failures = []
    for name, step in steps:
        try:
            result = step()
            if inspect.isawaitable(result):
                await result
        except Exception as error:
            failures.append(f"{name} ({type(error).__name__}: {error})")
            say(f"teardown: {name} failed: {type(error).__name__}: {error}")
    if failures:
        raise TeardownFailed(f"{len(failures)} of {len(steps)} teardown steps failed: {'; '.join(failures)}")
