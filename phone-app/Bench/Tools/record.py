#!/usr/bin/env python3
# ABOUTME: Records the bytes a phone's tmux client receives while a scripted scenario drives a scratch tmux pane.
# ABOUTME: Writes the stream, its timing, and tmux's own rendering of the pane at each named mark.
"""Record one scenario for the terminal benchmark.

A scratch tmux server (its own socket, a config of its own) runs the scenario's program in one pane.
A tmux client attaches to it on a PTY of the phone's grid, as the gateway's attach does, and every
byte that client writes is kept with its arrival time. tmux send-keys drives the program. At each
mark the recorder waits for the stream to go quiet, then keeps the stream's length and the pane as
tmux rendered it (capture-pane), which is the reference screen the engines are compared against.

The user name, home folder name and host name are replaced in the stream and the screens by
placeholders of the same length, so the recordings carry no identity and the grid is unchanged; a
recording that still holds one of them, or any e-mail address, is refused.
"""
import argparse
import fcntl
import json
import os
import pty
import pwd
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import threading
import time
import zlib
from pathlib import Path

SOCKET = "termbench-rec"
TMUX_CONFIG = """set -g status-right ''
set -g history-limit 2000
set -g escape-time 10
set -g remain-on-exit on
"""
EMAIL = re.compile(rb"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


class Recorder:
    def __init__(self, cols, rows, cwd, command, extra_env):
        self.cols, self.rows = cols, rows
        self.chunks = []
        self.lock = threading.Lock()
        self.marks = []
        self.config = tempfile.NamedTemporaryFile("w", suffix=".conf", delete=False)
        self.config.write(TMUX_CONFIG)
        self.config.close()
        self.env = {
            "HOME": os.environ["HOME"], "PATH": os.environ["PATH"], "USER": os.environ["USER"],
            "LOGNAME": os.environ["USER"], "SHELL": "/bin/sh", "LANG": "en_US.UTF-8",
            "TERM": "xterm-256color",
        }
        session_env = [arg for key, value in extra_env.items() for arg in ("-e", f"{key}={value}")]
        self.tmux(["-f", self.config.name, "new-session", "-d", "-s", "app", "-x", str(cols),
                   "-y", str(rows - 1), "-c", cwd, *session_env, "--", *command])
        self.start = time.monotonic()
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
            os.execvpe("tmux", ["tmux", "-L", SOCKET, "-u", "attach-session", "-t", "app"], self.env)
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def tmux(self, args, check=True):
        return subprocess.run(["tmux", "-L", SOCKET, *args], env=self.env, check=check,
                              capture_output=True, text=True, timeout=10)

    def read(self):
        while True:
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                return
            if not data:
                return
            with self.lock:
                self.chunks.append((time.monotonic() - self.start, data))

    def size(self):
        with self.lock:
            return sum(len(data) for _, data in self.chunks)

    def last_arrival(self):
        with self.lock:
            return self.chunks[-1][0] if self.chunks else 0.0

    def screen(self):
        return self.tmux(["capture-pane", "-p", "-t", "app"]).stdout.split("\n")[: self.rows - 1]

    def keys(self, *keys):
        self.tmux(["send-keys", "-t", "app", *keys])

    def text(self, text):
        self.tmux(["send-keys", "-t", "app", "-l", text])

    def wait_for(self, pattern, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if re.search(pattern, "\n".join(self.screen())):
                return
            time.sleep(0.2)
        raise TimeoutError(f"no {pattern!r} on the pane within {timeout} s; the pane reads:\n"
                           + "\n".join(self.screen()))

    def quiet(self, seconds):
        while time.monotonic() - self.start - self.last_arrival() < seconds:
            time.sleep(0.1)

    def mark(self, name, quiet=1.5):
        self.quiet(quiet)
        cursor = self.tmux(["display-message", "-p", "-t", "app", "#{cursor_x},#{cursor_y}"]).stdout
        x, y = (int(v) for v in cursor.strip().split(","))
        self.marks.append({"name": name, "offset": self.size(), "cursor": [x, y], "screen": self.screen()})
        print(f"mark {name}: {self.size()} bytes", file=sys.stderr)

    def close(self):
        self.tmux(["kill-server"], check=False)
        os.waitpid(self.pid, 0)
        self.reader.join(timeout=5)
        os.unlink(self.config.name)


def claude(rec):
    rec.wait_for(r"(?m)^❯", 60)
    rec.mark("prompt")
    # The slash-command list: a menu that only reads. A menu that picks something (/model, /config)
    # saves the pick to the owner's user settings even under --setting-sources project.
    rec.text("/")
    rec.wait_for(r"/add-dir", 10)
    rec.mark("menu")
    rec.keys("BSpace")
    rec.wait_for(r"(?m)^❯\s*(Try.*)?$", 20)
    rec.quiet(1.0)
    rec.text("first line of a multiline edit\\")
    rec.keys("Enter")
    rec.text("second line\\")
    rec.keys("Enter")
    rec.text("third line")
    rec.keys("Up", "Home")
    rec.text("EDITED ")
    rec.wait_for(r"EDITED second line", 10)
    rec.mark("multiline")
    rec.keys("C-c")
    rec.wait_for(r"(?m)^❯\s*(Try.*)?$", 20)
    rec.mark("cleared")
    rec.text("Print the integers from 1 to 80, one per line, and nothing else.")
    rec.keys("Enter")
    rec.wait_for(r"(?m)^\W*80\s*$", 120)
    rec.mark("streaming", quiet=4.0)


def codex(rec):
    rec.wait_for(r"for shortcuts", 60)
    rec.mark("prompt", quiet=3.0)


def shell(rec, out):
    rec.wait_for(r"(?m)\$$", 20)
    rec.mark("prompt")
    raw = out / "heavy-raw.stream"
    raw.unlink(missing_ok=True)
    rec.tmux(["pipe-pane", "-t", "app", "-o", f"cat > {raw}"])
    rec.text("seq 1 200000")
    rec.keys("Enter")
    rec.wait_for(r"(?m)^200000\n.*\$$", 120)
    rec.mark("heavy", quiet=2.0)
    rec.tmux(["pipe-pane", "-t", "app"])


# Each scenario: its command, extra environment, and whether its read timing is kept (paced replay).
SCENARIOS = {
    "claude": (["claude", "--model", "haiku", "--setting-sources", "project",
                "--settings", '{"disableAllHooks": true}'], {}, True),
    "codex": (["codex", "--disable", "hooks", "-c", "check_for_update_on_startup=false"], {}, True),
    "shell": (["/bin/sh"], {}, False),
}


def deflate(data):
    """Raw DEFLATE, which Foundation's NSData.decompressed(using: .zlib) reads."""
    compressor = zlib.compressobj(9, zlib.DEFLATED, -15)
    return compressor.compress(data) + compressor.flush()


def identities():
    """The strings that name this user or Mac, each paired with a placeholder of the same length."""
    names = {pwd.getpwuid(os.getuid()).pw_name, Path.home().name, socket.gethostname(),
             socket.gethostname().split(".")[0]}
    return [(name.encode(), ("someone-at-example-host" * 4)[: len(name)].encode())
            for name in sorted(names, key=len, reverse=True) if len(name) >= 3]


def scrub(data, pairs):
    for name, placeholder in pairs:
        data = data.replace(name, placeholder)
    return data


def refuse_identity(label, data, pairs):
    for name, _ in pairs:
        if name.lower() in data.lower():
            raise SystemExit(f"{label} still holds an identity after scrubbing; nothing written")
    found = EMAIL.search(data)
    if found:
        raise SystemExit(f"{label} holds an e-mail address at byte {found.start()}; nothing written")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("scenario", choices=sorted(SCENARIOS))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cwd", required=True, help="the folder the program starts in")
    parser.add_argument("--cols", type=int, default=60)
    parser.add_argument("--rows", type=int, default=32)
    args = parser.parse_args()
    if shutil.which("tmux") is None:
        raise SystemExit("tmux is not on PATH")
    args.out.mkdir(parents=True, exist_ok=True)
    command, extra_env, paced = SCENARIOS[args.scenario]
    if args.scenario == "codex":
        # Trust the folder for this run only, so Codex starts at its prompt and its config is not written.
        command = [*command, "-c", f'projects."{args.cwd}".trust_level="trusted"']
    rec = Recorder(args.cols, args.rows, args.cwd, command, extra_env)
    try:
        if args.scenario == "shell":
            shell(rec, args.out)
        else:
            globals()[args.scenario](rec)
    finally:
        rec.close()
    pairs = identities()
    stream = scrub(b"".join(data for _, data in rec.chunks), pairs)
    refuse_identity("the stream", stream, pairs)
    marks = []
    for mark in rec.marks:
        screen = [scrub(row.encode(), pairs).decode() for row in mark["screen"]]
        refuse_identity(f"mark {mark['name']}", "\n".join(screen).encode(), pairs)
        marks.append({**mark, "screen": screen})
    raw = args.out / "heavy-raw.stream"
    if args.scenario == "shell":
        raw_bytes = raw.read_bytes()
        refuse_identity("the raw heavy stream", raw_bytes, pairs)
        (args.out / "heavy-raw.stream.z").write_bytes(deflate(raw_bytes))
        raw.unlink()
    version = subprocess.run(["tmux", "-V"], capture_output=True, text=True, check=True).stdout.strip()
    (args.out / f"{args.scenario}.stream.z").write_bytes(deflate(stream))
    chunks = [[round(t * 1000, 3), len(data)] for t, data in rec.chunks] if paced else []
    (args.out / f"{args.scenario}.json").write_text(json.dumps({
        "scenario": args.scenario, "cols": args.cols, "rows": args.rows, "term": "xterm-256color",
        "tmux": version, "command": command[0], "chunks": chunks, "marks": marks,
    }, indent=1) + "\n")
    print(f"{args.scenario}: {len(stream)} bytes, {len(rec.chunks)} chunks, {len(marks)} marks", file=sys.stderr)


if __name__ == "__main__":
    main()
