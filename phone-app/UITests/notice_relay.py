# ABOUTME: On the Mac that holds the push key: sends what notice_e2e.py's runs on another Mac hand over to Apple's sandbox, through
# ABOUTME: the real agents-push, built here, and hands back what Apple said without the key or the token signed with it.
"""Usage: python phone-app/UITests/notice_relay.py <ssh host> <exchange folder there> <most pushes> <key .p8> <xcconfig>

The gateway of a run writes each agents-push request to the exchange folder as <id>.request, with placeholders for the
key, its ids and its token. This relay follows the folder over ssh, puts the real ones in, runs agents-push and leaves
its answer as <id>.answer. Neither the key nor the signed token leaves this Mac: the answer carries a placeholder. The
key's id is read from the file's name, the team's id from the xcconfig's DEVELOPMENT_TEAM, and none of them is printed,
nor a device token.

It makes the exchange folder, which must not be there yet, and takes it away at its end. One relay serves every run
until it is stopped (SIGTERM or Ctrl-C), its folder is removed, or 3 hours have passed: Apple refuses a provider that signs a new
token within 20 minutes, so the token is kept here and given to each run's gateway, and signed again only once it is 40
minutes old. It answers a request it will not send with why: another service than the sandbox, another app, more than
the most pushes, or any push after Apple refused one."""
import json
import platform
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOPIC = "com.hexul.agents-sidebar"
#: What a run holds in place of the signed token.
PLACEHOLDER = "kept-by-notice-relay"
#: As old as the gateway lets its token grow (phone_push_sender.TOKEN_SECONDS).
TOKEN_SECONDS = 40 * 60
RELAY_SECONDS = 3 * 60 * 60
#: How often a dropped connection is made again before the relay gives up, so that a short break costs no token.
RECONNECTS = 5
GONE = 3

# Prints each request with no answer yet once, as one line, its id and a tab first. A request its gateway stopped waiting
# for is dropped, never sent late. The file it touches tells a run that a relay follows; the empty lines end this loop once
# nobody reads them, since ssh leaves a command running when it goes.
FOLLOW = f"""
cd "$1" 2>/dev/null || exit {GONE}
printed=
while touch relay-alive 2>/dev/null; do
  for ready in *.request; do
    [ -e "$ready" ] || continue
    id="${{ready%.request}}"
    [ ! -e "$id.answer" ] || continue
    if [ $(( $(date +%s) - $(/usr/bin/stat -f %m "$ready") )) -ge 30 ]; then rm -f "$ready"; continue; fi
    case "$printed" in *"$id"*) continue ;; esac
    printed="$printed $id"
    printf '%s\\t' "$id"; cat "$ready"; echo
  done
  echo
  sleep 0.1
done
exit {GONE}
"""


def say(words):
    print(f"{time.strftime('%H:%M:%S')} {words}", flush=True)


def remote(host, script, *arguments):
    return ["ssh", "-o", "BatchMode=yes", "-o", "ForwardAgent=no", "-o", "ConnectTimeout=5", "-o", "ServerAliveInterval=5",
            host, shlex.join(["bash", "-c", script, "relay", *arguments])]


def requests(host, folder):
    """Each (id, request) the runs leave, until the folder is gone."""
    broken = 0
    while True:
        follow = subprocess.Popen(remote(host, FOLLOW, folder), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
        try:
            for line in follow.stdout:
                broken = 0
                if line.strip():
                    name, _, words = line.partition("\t")
                    if not re.fullmatch("[0-9a-f]{32}", name):
                        raise SystemExit(f"a request with an id of {len(name)} characters, not 32 hex digits")
                    yield name, json.loads(words)
            status = follow.wait()
        finally:
            follow.terminate()
        if status == GONE:
            say("the exchange folder is gone")
            return
        broken += 1
        if broken > RECONNECTS:
            raise SystemExit(f"the connection ended {broken} times in a row, last with {status}")
        say(f"the connection ended with {status}; connecting again")
        time.sleep(2)


class Sender:
    """agents-push with the key, the one provider token, and what it may still send."""

    def __init__(self, program, key, team, most):
        self.program, self.most = program, most
        named = re.fullmatch("AuthKey_([A-Z0-9]+)[.]p8", key.name)
        if named is None or not key.is_file():
            raise SystemExit("the key must be a file named AuthKey_<id>.p8")
        self.real = {"key": str(key), "key_id": named[1], "team_id": team}
        self.token, self.signed, self.pushed, self.closed = None, 0, 0, None

    def refusal(self, request):
        """Why this request is not sent, or None."""
        pushes = request["pushes"]
        if self.closed:
            return self.closed
        if request["environment"] != "sandbox":
            return "the relay sends to Apple's sandbox alone"
        if any(push["topic"] != TOPIC for push in pushes):
            return f"the relay sends to {TOPIC} alone"
        if request["token"] is not None and request["token"]["jwt"] != PLACEHOLDER:
            return "the relay takes no token but its own placeholder"
        if self.pushed + len(pushes) > self.most:
            return f"{len(pushes)} more would pass the {self.most} pushes this relay may send"
        return None

    def answer(self, request):
        """What the run gets back: agents-push's own answer with a placeholder token, or why nothing was sent."""
        refusal = self.refusal(request)
        if refusal is not None:
            say(f"refused: {refusal}")
            return {"refused": refusal}
        fresh = self.token is not None and time.time() - self.token["made"] < TOKEN_SECONDS
        # Counted before it is sent: a push whose answer is lost may have gone out.
        self.pushed += len(request["pushes"])
        sent = subprocess.run([self.program], capture_output=True, text=True, timeout=30, input=json.dumps(
            {**request, **self.real, "token": self.token if fresh else None}))
        if sent.returncode:
            # agents-push names the field at fault and nothing else.
            say(f"agents-push exited {sent.returncode}: {sent.stderr.strip()}")
            return {"refused": f"agents-push exited {sent.returncode}"}
        said = json.loads(sent.stdout)
        if self.token != said["token"]:
            self.token = said["token"]
            self.signed += 1
            say(f"signed a provider token, {self.signed} so far")
        for result in said["results"]:
            status, reason = result["status"], result["reason"]
            say(f"push {self.pushed} of at most {self.most}: {status} {reason or ''}".rstrip())
            if status not in (200, 0):
                self.closed = f"Apple refused a push with {status} {reason}, so nothing more is sent"
        return {"token": {"jwt": PLACEHOLDER, "made": said["token"]["made"]}, "results": said["results"]}


def team_of(xcconfig):
    found = re.findall(r"^\s*DEVELOPMENT_TEAM\s*=\s*([A-Z0-9]+)\s*$", xcconfig.read_text(), re.M)
    if len(found) != 1:
        raise SystemExit(f"{xcconfig} sets DEVELOPMENT_TEAM {len(found)} times, not once")
    return found[0]


def main():
    host, folder, most, key, xcconfig = sys.argv[1:]

    def stopped(number, _):
        raise SystemExit(f"stopped by {signal.Signals(number).name}")

    for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGALRM):
        signal.signal(number, stopped)
    signal.alarm(RELAY_SECONDS)
    with tempfile.TemporaryDirectory(prefix="notice-relay-") as built:
        program = Path(built) / "agents-push"
        # As install.sh builds it.
        subprocess.run(["swiftc", "-O", "-target", f"{platform.machine()}-apple-macosx14.0", "-o", str(program),
                        str(ROOT / "assets" / "agents-push.swift")], check=True, timeout=300)
        sender = Sender(program, Path(key).expanduser(), team_of(Path(xcconfig)), int(most))
        subprocess.run(remote(host, 'mkdir -m 700 "$1"', folder), check=True, timeout=30, stdin=subprocess.DEVNULL)
        say(f"following {folder}")
        answered = {}
        try:
            for name, request in requests(host, folder):
                # A connection made again names a request whose answer it lost once more: it is never sent twice.
                if name not in answered:
                    answered[name] = sender.answer(request)
                left = subprocess.run(remote(host, 'cat > "$1/$2.part" && mv "$1/$2.part" "$1/$2.answer"', folder, name),
                                      input=json.dumps(answered[name]), text=True, timeout=30, check=False)
                if left.returncode:
                    say(f"the answer to push {sender.pushed} was not left: ssh exited {left.returncode}")
        finally:
            signal.alarm(0)
            subprocess.run(remote(host, 'rm -rf "$1"', folder), timeout=30, check=False, stdin=subprocess.DEVNULL)
            say(f"ended: {sender.pushed} pushes sent, {sender.signed} provider tokens signed")


if __name__ == "__main__":
    main()
