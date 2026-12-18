# ABOUTME: The gateway's end of the phone link as the link's tests drive it: a daemon listening on daemon.sock in a
# ABOUTME: short folder, a blocking client of that socket, and the gateway's presence connection.
import asyncio
import json
import os
import socket
from contextlib import asynccontextmanager
from types import SimpleNamespace

import phone_link
import sidebar

TOKEN = "panel-token-placeholder"
VERSION = "2026.11.9"


def message(**changes):
    """One presence message of this daemon's protocol, its line ending included."""
    return json.dumps({"version": VERSION, "protocol": phone_link.PROTOCOL, "rev": 1, "pending": None,
                       **changes}).encode() + b"\n"


def refusal_of(error):
    """The 503 a lease is refused with before it is routed."""
    refusal = json.dumps({"error": error}).encode()
    return (f"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(refusal)}\r\nConnection: close\r\n\r\n").encode() + refusal


def connected(path):
    """A blocking client of daemon.sock, as the gateway's end of a lease."""
    client = socket.socket(socket.AF_UNIX)
    client.settimeout(5)
    client.connect(path)
    return client


async def read_to_end(client):
    """Everything the daemon writes until it ends the connection, read off the loop."""
    def read():
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
        return b"".join(chunks)
    return await asyncio.to_thread(read)


async def until(predicate, seconds=10):
    async def wait():
        while not predicate():
            await asyncio.sleep(0.01)
    await asyncio.wait_for(wait(), seconds)


async def presence_up(env, **changes):
    """A gateway's presence connection, its first message read."""
    client = connected(env.path)
    client.sendall(b"GET /presence HTTP/1.1\r\n\r\n")
    client.sendall(message(**changes))
    await until(lambda: env.presence.current() is not None)
    return client


class StandInLaunchd:
    """launchd as the link's tests stand it in: `pid` is the pid it names for the gateway's job, None for none. A
    test that starts its gateway in a process of its own sets it once the process is spawned, before it awaits."""

    def __init__(self, pid):
        self.pid = pid

    async def job_pid(self):
        return self.pid


@asynccontextmanager
async def daemon_at(folder, phone_on=True, uid=None, launchd_pid=os.getpid(), restart_fn=lambda: None, gateway=False,
                    **sidebar_fns):
    """A Sidebar and Server with the given route functions, and daemon.sock listening in `folder`. With `gateway`, a
    presence connection of this daemon's protocol is up for the whole block, as leases require. `env.launchd` names
    `launchd_pid` as the gateway's: by default this process, whose clients stand in for the gateway."""
    env = SimpleNamespace(folder=folder, logs=[], changes=[], built=[])
    page = folder / "page.html"
    page.write_text("<h1>agents</h1>")
    settings = folder / "settings.json"
    env.app = sidebar.Sidebar(TOKEN, page, lambda: {"groups": []}, sidebar_fns.pop("action_fn", lambda *args: None),
                              settings_path=settings, **sidebar_fns)
    env.server = sidebar.Server(env.app, restart_fn=restart_fn)
    env.presence = sidebar.Presence(lambda: env.changes.append(env.presence.current()), env.logs.append)
    env.phone_on = env.app.phone_on
    env.phone_on.value = phone_on
    env.launchd = StandInLaunchd(launchd_pid)
    env.listener = sidebar.LeaseListener(env.server, env.presence, env.phone_on, env.logs.append, env.launchd.job_pid,
                                         folder=folder, **({} if uid is None else {"uid": uid}))
    env.started = await env.listener.start()
    env.path = str(folder / "daemon.sock")
    presence = await presence_up(env) if gateway else None
    try:
        yield env
    finally:
        if presence is not None:
            presence.close()
            await until(lambda: env.presence.current() is None)
        await env.listener.stop()
