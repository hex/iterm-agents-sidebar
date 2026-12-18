# ABOUTME: A stand-in agent on a terminal of its own, for the daemon's photo stroke, which types only when ps shows
# ABOUTME: the agent's pid running Claude Code on its row's terminal, in that terminal's foreground group.
import os
import signal
import subprocess
import sys
from contextlib import contextmanager

#: A stand-in agent: it leads a session of its own on the terminal it is handed as stdin, and with "front" starts a
#: program in another process group and hands it the terminal's foreground, as a suspended agent's shell or an
#: editor takes it; then it prints "ready" and the front program's pid, and waits to be killed.
TERMINAL_HOLDER = """
import fcntl, os, signal, subprocess, sys, termios
fcntl.ioctl(0, termios.TIOCSCTTY, 0)
front = None
if sys.argv[1] == "front":
    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
    front = subprocess.Popen(["/bin/sleep", "60"], stdin=0, process_group=0)
    os.tcsetpgrp(0, front.pid)
print("ready", front.pid if front else 0, flush=True)
signal.pause()
"""


#: The first word of Claude Code's command line in ps, as its native installer puts it; a cs wrapper runs a copy at
#: another path that also ends in claude. The stand-in's interpreter runs under this name.
CLAUDE_CODE = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude")


@contextmanager
def agent_on_a_terminal(front, program=CLAUDE_CODE):
    """(the stand-in agent's pid, its terminal's name as a row carries it), the agent in its terminal's foreground
    unless `front`, its command line starting with `program`; both processes are killed at the end."""
    leader, follower = os.openpty()
    tty = os.ttyname(follower).removeprefix("/dev/")
    holder = subprocess.Popen([program, "-c", TERMINAL_HOLDER, "front" if front else "own"], executable=sys.executable,
                              stdin=follower, stdout=subprocess.PIPE, start_new_session=True)
    os.close(follower)
    try:
        said, front_pid = holder.stdout.readline().split()
        assert said == b"ready", said
        try:
            yield holder.pid, tty
        finally:
            if int(front_pid):
                os.killpg(int(front_pid), signal.SIGKILL)
    finally:
        os.killpg(holder.pid, signal.SIGKILL)
        holder.wait()
        holder.stdout.close()
        os.close(leader)
