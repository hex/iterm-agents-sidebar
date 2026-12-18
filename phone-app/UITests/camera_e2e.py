# ABOUTME: Runs CameraUITests against the daemon and gateway with one idle agent on a stand-in pane.
# ABOUTME: Checks the two strokes separately and files a working shot and its marked answer for the phone.
"""Usage: python phone-app/UITests/camera_e2e.py <derived data> <log folder>

Build for testing first. The panel harness creates one Simulator and pairs it with the gateway on this Mac's LAN
address. Its teardown keeps the logs and removes the Simulator and the spare home, including the uploaded JPEG.
"""
import asyncio
import json
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

from panel_actions_e2e import (FRAME, Listeners, Panes, booted, isolated, jpeg_size, lan_address, link_up,
                               load_settled, new_simulator, pairing_link, photo_folders, run_ui_test, sample_load,
                               taken_down, watch_row)

import pytest

import phone_photo
import sidebar
from gateway_peer import TOKEN, StandInLaunchd, until
from gateway_process import free_port, launched_gateway, spare_home
from stand_in_agent import agent_on_a_terminal
from test_gateway_e2e import turned_on
from test_phone_switch import mac_status

PANE = "s-camera"
CONVERSATION = "camera"
STEPS = ("link", "typed", "sent", "working", "opened")
MARKS = [
    {"kind": "box", "x": .125, "y": .125, "w": .25, "h": .1875},
    {"kind": "arrow", "from": [.75, .5], "to": [.375, .25]},
    {"kind": "ring", "x": .1, "y": .1, "w": .3, "h": .25},
    {"kind": "box", "x": .9, "y": .1, "w": .2, "h": .1},  # Past the right edge.
]


async def report(bridge, row, photo=None, state=None):
    """Read the stand-in mod's files through the daemon, including its check that this pane got the shot."""
    root = bridge.links.root
    (root / CONVERSATION / "ready").write_text(CONVERSATION)
    if photo:
        shot = {"photo": photo, "turn": "turn-1", "state": state, "at": int(time.time()), "reason": None}
        if state == "answered":
            sidebar.links.write_file(root, CONVERSATION, f"shot-{Path(photo).stem}.json",
                                     {"photo": photo, "turn": shot["turn"], "text": "Look at the blue square.",
                                      "cut": False, "marks": MARKS})
        sidebar.links.write_file(root, CONVERSATION, "shots.json", {"shots": [shot]})
    await bridge.step_shots([row], {PANE: CONVERSATION})
    assert row["shot_replies"] is True, row
    if photo:
        assert row["shots"] == [{"photo": photo, "state": state, "at": shot["at"], "reason": None}], row
        bridge.server.broadcast(sidebar.sse_frame(bridge.frame()))


async def take_steps(env, steps, listeners, row, done):
    expected = []
    for name in STEPS:
        while not (steps / name).exists():
            await asyncio.sleep(.1)
        written = ""
        if name == "link":
            await turned_on(env)
            written = await pairing_link(env)
            listeners.say(f"gateway listening at {env.address}:{env.panel} and {env.address}:{env.pairing}")
        elif name == "typed":
            folder = env.home / "Library" / "Application Support" / "agents-sidebar" / "phone-shots"
            [path] = folder.glob("*.jpg")
            assert re.fullmatch(r"[a-z]{20}\.jpg", path.name), path
            expected.append((PANE, "typed", f'@"{path}" '))
            assert done == expected, done
            body = path.read_bytes()
            assert phone_photo.check_jpeg(body) is None, phone_photo.check_jpeg(body)
            assert jpeg_size(body) == (768, 1024), jpeg_size(body)
        elif name == "sent":
            # The daemon accepts /action before its Enter reaches the pane.
            await until(lambda: len(done) >= 2, 30)
            expected.append((PANE, "typed", "\r"))
            assert done == expected, done
            await report(env.bridge, row, path.name, "working")
        elif name == "working":
            await report(env.bridge, row, path.name, "answered")
        assert done == expected, done
        env.taken.append(name)
        (steps / f"{name}.done").write_text(written)
    return expected


async def main(derived, logs):
    logs.mkdir(parents=True, exist_ok=True)
    listeners = Listeners(logs / "listeners.log")
    done = []
    with (pytest.MonkeyPatch.context() as patch, spare_home() as home,
          agent_on_a_terminal(False) as (pid, tty)):
        folder = Path(tempfile.mkdtemp(prefix="camera-e2e-"))
        isolated(patch, folder)
        photo_folders(patch, home)
        env = SimpleNamespace(home=home, tmp=folder, logs=[], taken=[], address=lan_address(), last_qr=None,
                              udid=None, gateway=None, listener=None, port=None)
        env.settings = home / ".claude" / "agents-sidebar-settings.json"
        patch.setattr(sidebar, "SETTINGS_FILE", env.settings)
        env.bin = home / "bin"
        env.bin.mkdir()
        status = env.bin / "status.json"
        status.write_text(json.dumps(mac_status(str(env.address))))
        tailscale = env.bin / "tailscale"
        tailscale.write_text(f"#!/bin/sh\nexec /bin/cat '{status}'\n")
        tailscale.chmod(0o700)
        env.panel, env.pairing = free_port(), free_port()
        page = folder / "page.html"
        page.write_text("<h1>agents</h1>")
        env.app = sidebar.Sidebar(TOKEN, page, lambda: bridge.frame(),
                                  lambda pane, verb, text, asker: asker.dispatch(bridge.act(pane, verb, text, asker)),
                                  settings_path=env.settings)
        env.server = sidebar.Server(env.app)
        bridge = env.bridge = sidebar.Bridge(None, env.server)
        env.app.photo_fn = bridge.type_photo
        env.app.shot_reply_fn = bridge.shot_reply
        row = {"depth": 0, "label": "camera-e2e", "position": "t1", "remote": None, "session_id": PANE,
               "tab_id": "t1", "window_id": "w1", "state": "idle", "idle_since": int(time.time()) - 60,
               "model": "Opus 5", "link_refusal": "linking is off in Settings", "tty": tty}
        bridge.latest = json.loads(FRAME.read_text())
        bridge.latest["groups"] = [{"name": "AGENTS", "rows": [row]}]
        bridge.rows = [{"session_id": PANE, "conversation": CONVERSATION}]
        bridge.app = Panes(bridge.latest, done, pid)
        env.sampling = asyncio.create_task(sample_load(logs / "load.log"))
        tasks = []
        try:
            env.udid = new_simulator(listeners, name="camera-ui-e2e")
            await booted(env.udid)
            listeners.say(f"simulator {env.udid} booted")
            await load_settled(listeners)
            sidebar.links.write_file(bridge.links.root, CONVERSATION, "shot-tools.json",
                                     {"session": CONVERSATION, "tools": ["mcp__agents-sidebar__mark_photo"]})
            await report(bridge, row)
            env.port = await env.server.start()
            env.server.heartbeat_task.cancel()
            listeners.say(f"daemon page server listening at 127.0.0.1:{env.port}")
            env.launchd = StandInLaunchd(None)
            await link_up(env)
            env.gateway = launched_gateway(home, env.bin, env.panel, env.pairing, tailscale_status_file=status)
            env.launchd.pid = env.gateway.process.pid
            listeners.say(f"gateway started with pid {env.launchd.pid}")
            steps = folder / "steps"
            steps.mkdir()
            tasks.append(asyncio.create_task(watch_row(env, logs / "phone-row.log")))
            stepping = asyncio.create_task(take_steps(env, steps, listeners, row, done))
            tasks.append(stepping)
            result = await run_ui_test(env, derived, env.udid, steps, logs / "xcodebuild.log",
                                       only="AgentsSidebarUITests/CameraUITests")
            if stepping.done():
                stepping.result()
            assert result == 0, f"CameraUITests exited {result}. See {logs / 'xcodebuild.log'}"
            expected = await asyncio.wait_for(stepping, 5)
            assert env.taken == list(STEPS), env.taken
            assert done == expected, done
        finally:
            for task in tasks:
                task.cancel()
            await taken_down(env, logs, listeners)
    print("CAMERA-E2E: passed", flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    asyncio.run(main(Path(sys.argv[1]), Path(sys.argv[2])))
