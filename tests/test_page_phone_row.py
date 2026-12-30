# ABOUTME: Draws Settings' phone access row in the real panel: WebKit loads page.html from a real daemon.
# ABOUTME: Each state from fixture JSON, as a person sees it: words, buttons, the QR's drawn size, the countdown.
"""The row's contract answers come from /phone, which these tests hold at the
page's fetch so a state can be named and the clock frozen; everything below
that, the settings sheet, the morph, the frames and the buttons, is the page
itself in a WKWebView, the probe tests/test_panel_webkit.py builds. The one
exception is the first reading, where the daemon answers /phone itself."""
import asyncio
import base64
import ipaddress
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import phone_qr  # noqa: E402
from sidebar import Server, Sidebar  # noqa: E402
from test_page_serenity import probe_path  # noqa: E402,F401

TOKEN = "phone-row-token-not-a-real-secret"
NOW = 1794209898
OFF_NOTE = "Use this panel and a session's terminal from your iPhone or iPad, on networks you turn on or over Tailscale."


@pytest.fixture(scope="module")
def qr():
    """A real pairing QR, drawn by the code that draws the daemon's."""
    image = phone_qr.qr_png(phone_qr.pairing_string(
        local=None, hostname=None, tailnet=ipaddress.IPv4Address("100.64.0.1"), panel_port=47821, pairing_port=47822,
        key_sha256=bytes(range(32)), code="paWlpaWlpaWlpaWlpaWlpQ"))
    assert isinstance(image, phone_qr.QrImage), image
    return base64.b64encode(image.png).decode(), image.side


def status(name, detail=None):
    return {"status": name, "detail": detail, "window": None, "ended": None, "phones": []}


def ready(window=None, ended=None, phones=()):
    return {"status": "ready", "detail": None, "window": window, "ended": ended, "phones": list(phones),
            "push": {"phones": 0, "keys": [], "sender": False, "error": None}}


def request(state="pending"):
    return {"pending": "p-7f3a", "label": "Work iPhone", "number": "482913", "state": state}


def asking(state="pending"):
    return {"qr": None, "closes_at": NOW + 102, "request": request(state)}


HARDWARE = "02:00:5e:10:00:01"
LOCAL_OFF = {"router": "192.0.2.30", "hardware": HARDWARE, "address": "192.0.2.40", "on": False}
#: Turned on at noon UTC, so the date reads the same in any time zone the test runs in.
TURNED_ON = {"hardware": HARDWARE, "router": "192.0.2.30", "since": 1796126400}
OTHER_ON = {"hardware": "02:00:5e:10:00:02", "router": "198.51.100.31", "since": 1793534400}
THIRD_ON = {"hardware": "02:00:5e:10:00:03", "router": "198.51.100.32", "since": 1790942400}


def network(local=LOCAL_OFF, tailnet="100.64.0.1", networks=(), cause=None, unread=None, tailnet_cause=None,
            listening=None, refused=(), bonjour=None, held=None):
    """The answer's network part: the local network read, or why none was, the tailnet address read, or why none was,
    the hold that address is kept under while Tailscale gives no answer, the addresses that listen (by default the tailnet one alone), each refused bind, the networks turned on, why
    they could not be read, and the Bonjour record's reading while the local address listens."""
    return {"local": local, "local_cause": cause, "tailnet": tailnet, "tailnet_cause": tailnet_cause, "tailnet_held": held,
            "listening": {"local": None, "tailnet": tailnet} if listening is None else listening,
            "refused": list(refused), "networks": list(networks), "networks_unread": unread, "bonjour": bonjour}


NOWHERE = {"local": None, "tailnet": None}
#: A made-up key hash, 43 characters of base64url as the instance name holds one.
INSTANCE = "bWFkZS11cC1rZXktaGFzaC1mb3ItdGhlLXJvdy10ZXN0"[:43]
BONJOUR_CAUSE = "DNSServiceProcessResult answered kDNSServiceErr_ServiceNotRunning (-65563)"
UNREACHABLE = {"status": "tailscale_unreachable", "detail": {"reason": "backend stopped"}}
MISSING = {"status": "tailscale_missing", "detail": None}
NO_LOCAL = "no Wi-Fi or Ethernet interface is up, only utun8"
NO_ADDRESS = "No device can reach this Mac."
# The ways in, each a line: this network (its router, the chip, its state, its one action), then Tailscale.
THIS_OFF = ["Router 192.0.2.30", "This network", "Off for devices", "Turn on"]
THIS_ON = ["Router 192.0.2.30", "This network", "On · listening at 192.0.2.40", "Turn off"]
NO_LOCAL_WAY = ["No local network", NO_LOCAL]
TAILNET_AT = ["Tailscale", "Listening at 100.64.0.1"]
TAILNET_UNREACHABLE = ["Tailscale", "Signed out or disconnected · open Tailscale (backend stopped)"]
NO_ANSWER = "/usr/local/bin/tailscale timed out after 5 s"


PHONES = [
    {"pairing": "a-11c2", "label": "Personal iPhone", "last_seen": NOW - 900, "verified": True, "forgetting": NOW - 120},
    {"pairing": "a-52e9", "label": "Work iPhone", "last_seen": None, "verified": False, "forgetting": False},
    {"pairing": "a-90bb", "label": "Old iPhone", "last_seen": NOW - 30, "verified": True, "forgetting": False},
]

# name: (the /phone answer, the row's words, its buttons as [text, enabled]).
PAIR = ["Pair another device", True]
RESET_ASK = "Reset this Mac's identity…"
RESET = [RESET_ASK, True]


def registered_phone(*warning, sender=True, keys=("sandbox",), error=None):
    state = ready(phones=PHONES[2:])
    state["push"] = {"phones": 1, "keys": list(keys), "sender": sender, "error": error}
    words = ["Old iPhone", "· Seen just now", "Forget", *warning, "Pair another device", RESET_ASK]
    return state, words, [["Forget", True], PAIR, RESET]


NO_SENDER = ["No notifications to your devices: agents-push is not installed.",
             "Run ./install.sh again. It needs swiftc, from Xcode's command line tools."]
STATES = {
    "off": (status("off"), [OFF_NOTE], []),
    "checking": (status("checking"), [], []),
    # A reading that failed outright: the row says so until one lands.
    "checking_failed": (status("checking", {"reason": "OSError('the settings file went mid-read')"}),
                        ["The last reading of the networks failed. Reading again every 10 seconds.",
                         "OSError('the settings file went mid-read')"], []),
    # No address to listen on: the headline says so, and each way's line says why it gives none.
    "no_address_missing": ({**status("no_address"), "network": network(None, tailnet=None, cause=NO_LOCAL,
                                                                       tailnet_cause=MISSING, listening=NOWHERE)},
                           [NO_ADDRESS, *NO_LOCAL_WAY, "Tailscale", "Not installed", "tailscale.com/download"],
                           [["tailscale.com/download", True]]),
    "no_address_unreachable": ({**status("no_address"), "network": network(None, tailnet=None, cause=NO_LOCAL,
                                                                           tailnet_cause=UNREACHABLE, listening=NOWHERE)},
                               [NO_ADDRESS, *NO_LOCAL_WAY, *TAILNET_UNREACHABLE], []),
    "no_address_no_ipv4": ({**status("no_address"), "network": network(
                               None, tailnet=None, cause=NO_LOCAL, tailnet_cause={"status": "no_ipv4", "detail": None},
                               listening=NOWHERE)},
                           [NO_ADDRESS, *NO_LOCAL_WAY, "Tailscale", "No IPv4 address on this Mac"], []),
    "port_held": (status("port_held", {"port": 47821, "address": "100.64.0.1"}),
                  ["Port 47821 at 100.64.0.1 is held by another process."], []),
    "identity_unreadable": (status("identity_unreadable", {"reason": "key file missing"}),
                            ["This Mac's pairing identity is unreadable.", "key file missing", RESET_ASK], [RESET]),
    "bind_failed": (status("bind_failed", {"port": 47821, "address": "100.64.0.1", "reason": "can't assign requested address"}),
                    ["Port 47821 at 100.64.0.1 could not be bound.", "can't assign requested address"], []),
    "records_unreadable": (status("records_unreadable", {"reason": "phones.json is invalid: not JSON"}),
                           ["The pairing records cannot be read.", "phones.json is invalid: not JSON"], []),
    "lock_held": (status("lock_held"), ["Another panel holds mobile access."], []),
    "gateway_unreachable": (status("gateway_unreachable"), ["The phone gateway is not running."], []),
    "gateway_mismatch": (status("gateway_mismatch"),
                         ["The phone gateway and the panel are of different versions."], []),
    "link_held": (status("link_held"), ["Another panel serves mobile devices."], []),
    "suspended_records": (status("suspended", {"cause": "records not saved", "since": NOW - 120}),
                          ["Suspended: the pairing records were not saved.",
                           "Retrying for 2 min. A device you forgot may stay on disk until a write lands."], []),
    "suspended_stopping": (status("suspended", {"cause": "stopping"}), ["Suspended: the phone gateway is stopping."], []),
    "suspended_resetting": (status("suspended", {"cause": "resetting", "since": NOW - 120}),
                            ["Suspended: resetting this Mac's identity.", "Started 2 min ago."], []),
    "suspended_phones": ({**status("suspended", {"cause": "records not saved", "since": NOW - 120}), "phones": PHONES[:1]},
                         ["Suspended: the pairing records were not saved.",
                          "Retrying for 2 min. A device you forgot may stay on disk until a write lands.",
                          "Personal iPhone", "· Seen 15 min ago", "Forget not saved, retrying for 2 min", "Forget"],
                         [["Forget", False]]),
    "suspended_other": (status("suspended", {"cause": "the disk fell off"}), ["Suspended: the disk fell off."], []),
    "ready_no_phones": (ready(), ["Pair a device"], [["Pair a device", True]]),
    "voice": (ready(phones=[dict(PHONES[2], voice=True)]),
              ["Old iPhone", "· Seen just now", "Answers by voice, also while locked", "Forget",
               "Pair another device", RESET_ASK], [["Forget", True], PAIR, RESET]),
    "push_no_sender": registered_phone(*NO_SENDER, sender=False),
    "push_no_key": registered_phone("No notifications to your devices: this Mac has no push key.",
                                    "Add one with ./install-push-key.sh.", keys=()),
    "push_failed": registered_phone("The last notification could not be sent.", "InvalidProviderToken",
                                    error="InvalidProviderToken"),
    "push_no_sender_and_error": registered_phone(*NO_SENDER, sender=False, error="InvalidProviderToken"),
    "push_ready": registered_phone(),
    "unmade_qr": (ready({"qr": {"unmade": "CoreImage drew nothing"}, "closes_at": NOW + 102, "request": None}),
                  ["The pairing code could not be drawn: CoreImage drew nothing", "Closes in 1:42"], []),
    "request": (ready(asking()), ["Work iPhone asks to pair", "482 913", "Allow only if this number matches your device",
                                  "Deny", "Allow", "Closes in 1:42"], [["Deny", True], ["Allow", True]]),
    "allowed": (ready(asking("allowed")), ["Work iPhone asks to pair", "482 913", "Saving this device.",
                                           "Closes in 1:42"], []),
    "ended_denied": (ready(ended={"why": "denied"}), ["Pairing denied.", "Pair another device"], [PAIR]),
    "ended_expired": (ready(ended={"why": "expired"}), ["Pairing timed out.", "Pair another device"], [PAIR]),
    "ended_not_saved": (ready(ended={"why": "not_saved"}),
                        ["Allowed, but the pairing was not saved.", "Pair another device"], [PAIR]),
    "ended_port_held": (ready(ended={"why": "port_held", "port": 47822, "address": "100.64.0.1"}),
                        ["Port 47822 at 100.64.0.1 is held by another process, so pairing stopped.", "Pair another device"],
                        [PAIR]),
    "ended_bind_failed": (ready(ended={"why": "bind_failed", "port": 47822, "address": "100.64.0.1",
                                       "reason": "can't assign requested address"}),
                          ["Port 47822 at 100.64.0.1 could not be bound, so pairing stopped.", "can't assign requested address",
                           "Pair another device"], [PAIR]),
    "phones": (ready(phones=PHONES), [
        "Personal iPhone", "· Seen 15 min ago", "Forget not saved, retrying for 2 min", "Forget",
        "Work iPhone", "Saved, waiting for the device", "Forget",
        "Old iPhone", "· Seen just now", "Forget",
        "Pair another device", RESET_ASK],
        [["Forget", False], ["Forget", True], ["Forget", True], PAIR, RESET]),
    "network_off_tailnet": ({**ready(), "network": network()},
                            ["Pair a device", *THIS_OFF, *TAILNET_AT], [["Pair a device", True], ["Turn on", True]]),
    # Tailscale gave no answer and its last address is kept: the line says the address was not read now, and how
    # long ago it was.
    "tailnet_held": ({**ready(), "network": network(held={"since": NOW - 40, "reason": NO_ANSWER})},
                     ["Pair a device", *THIS_OFF, "Tailscale",
                      f"Listening at 100.64.0.1 · Tailscale did not answer, address read under a minute ago ({NO_ANSWER})"],
                     [["Pair a device", True], ["Turn on", True]]),
    "tailnet_held_longer": ({**ready(), "network": network(held={"since": NOW - 95, "reason": NO_ANSWER})},
                            ["Pair a device", *THIS_OFF, "Tailscale",
                             f"Listening at 100.64.0.1 · Tailscale did not answer, address read 1 min ago ({NO_ANSWER})"],
                            [["Pair a device", True], ["Turn on", True]]),
    # Paired devices with the ways in: Reset is the row's foot, under both lists.
    "network_phones": ({**ready(phones=PHONES[2:]), "network": network()},
                       ["Old iPhone", "· Seen just now", "Forget", "Pair another device", *THIS_OFF, *TAILNET_AT, RESET_ASK],
                       [["Forget", True], PAIR, ["Turn on", True], RESET]),
    # A network not turned on and no Tailscale: nothing to listen on; each way's line says why.
    "network_off_alone": ({**status("no_address"), "network": network(tailnet=None, tailnet_cause=UNREACHABLE,
                                                                      listening=NOWHERE)},
                          [NO_ADDRESS, *THIS_OFF, *TAILNET_UNREACHABLE], [["Turn on", True]]),
    # This network's own line carries its Turn off; the other network turned on folds under one line.
    "network_on": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON, OTHER_ON],
                                                  listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})},
                   ["Pair a device", *THIS_ON, *TAILNET_AT, "1 other network turned on"],
                   [["Pair a device", True], ["Turn off", True], ["1 other network turned on", True]]),
    "network_none": ({**ready(), "network": network(None, cause=NO_LOCAL)},
                     ["Pair a device", *NO_LOCAL_WAY, *TAILNET_AT], [["Pair a device", True]]),
    # With no local network every network turned on is another one.
    "network_none_turned_on": ({**ready(), "network": network(None, cause=NO_LOCAL, networks=[TURNED_ON, OTHER_ON])},
                               ["Pair a device", *NO_LOCAL_WAY, *TAILNET_AT, "2 networks turned on"],
                               [["Pair a device", True], ["2 networks turned on", True]]),
    # A tailnet address read, but nothing listens at it while the port is held.
    "network_off_held": ({**status("port_held", {"port": 47821, "address": "100.64.0.1"}), "network": network(
                              listening=NOWHERE, refused=[{"address": "100.64.0.1", "port": 47821, "reason": None}])},
                         ["Port 47821 at 100.64.0.1 is held by another process.", *THIS_OFF,
                          "Tailscale", "Not listening at 100.64.0.1"], [["Turn on", True]]),
    # The list unread says so under this network's line, whose on or off it decides.
    "networks_unread": ({**ready(), "network": network(unread="settings.json holds phone_networks as '192.0.2.30'")},
                        ["Pair a device", *THIS_OFF, "The networks turned on for mobile access cannot be read.",
                         "settings.json holds phone_networks as '192.0.2.30'", *TAILNET_AT],
                        [["Pair a device", True], ["Turn on", True]]),
    # The local address refused while the tailnet one listens: the row is ready and names the refusals on this
    # network's line.
    "refused_local": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON], refused=[
                          {"address": "192.0.2.40", "port": 47821, "reason": None},
                          {"address": "192.0.2.40", "port": 47822, "reason": "can't assign requested address"}])},
                      ["Pair a device", "Router 192.0.2.30", "This network", "On · not listening at 192.0.2.40", "Turn off",
                       "Port 47821 at 192.0.2.40 is held by another process.",
                       "Port 47822 at 192.0.2.40 could not be bound.", "can't assign requested address", *TAILNET_AT],
                      [["Pair a device", True], ["Turn off", True]]),
    # The pairing port refused at the tailnet address alone: named on Tailscale's line.
    "refused_tailnet": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                                       listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"},
                                                       refused=[{"address": "100.64.0.1", "port": 47822,
                                                                 "reason": "can't assign requested address"}])},
                        ["Pair a device", *THIS_ON, *TAILNET_AT, "Port 47822 at 100.64.0.1 could not be bound.",
                         "can't assign requested address"],
                        [["Pair a device", True], ["Turn off", True]]),
    # A bind refused at an address that is neither this network's nor the tailnet's: named after the ways in.
    "refused_elsewhere": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                                         listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"},
                                                         refused=[{"address": "192.0.2.99", "port": 47822, "reason": None}])},
                          ["Pair a device", *THIS_ON, *TAILNET_AT, "Port 47822 at 192.0.2.99 is held by another process."],
                          [["Pair a device", True], ["Turn off", True]]),
    "network_on_others": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON, OTHER_ON, THIRD_ON],
                                                         listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})},
                          ["Pair a device", *THIS_ON, *TAILNET_AT, "2 other networks turned on"],
                          [["Pair a device", True], ["Turn off", True], ["2 other networks turned on", True]]),
    # Tailscale gone while the local address listens: the row is ready and Tailscale's line names its trouble.
    "local_alone": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, tailnet=None, networks=[TURNED_ON],
                                                   tailnet_cause=UNREACHABLE,
                                                   listening={"local": "192.0.2.40", "tailnet": None})},
                    ["Pair a device", *THIS_ON, *TAILNET_UNREACHABLE],
                    [["Pair a device", True], ["Turn off", True]]),
    # The Bonjour record refused while the local address listens: the row is ready and says the app still finds the Mac.
    "bonjour_refused": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                                       listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"},
                                                       bonjour={"state": "refused", "renamed": None, "cause": BONJOUR_CAUSE})},
                        ["Pair a device", *THIS_ON,
                         "Bonjour could not register; devices still find this Mac at its saved addresses and hostname.",
                         BONJOUR_CAUSE, *TAILNET_AT],
                        [["Pair a device", True], ["Turn off", True]]),
    # Another device registered the Mac's name first, so mDNS gave the Mac a suffixed one.
    "bonjour_renamed": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                                       listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"},
                                                       bonjour={"state": "registered", "cause": None,
                                                                "renamed": f"{INSTANCE} (2)"})},
                        ["Pair a device", *THIS_ON, "Another device advertises this Mac's name on this network.",
                         f"Bonjour advertises this Mac as {INSTANCE} (2).", *TAILNET_AT],
                        [["Pair a device", True], ["Turn off", True]]),
    # Registered under its own name, or still registering: nothing to say.
    "bonjour_registered": ({**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                                          listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"},
                                                          bonjour={"state": "registered", "cause": None, "renamed": None})},
                           ["Pair a device", *THIS_ON, *TAILNET_AT],
                           [["Pair a device", True], ["Turn off", True]]),
    # Suspended with both addresses still bound: each way's line says suspended beside the address still bound, and
    # Reset waits for ready.
    "suspended_network": ({**status("suspended", {"cause": "records not saved", "since": NOW - 120}), "phones": PHONES[2:],
                           "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                              listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})},
                          ["Suspended: the pairing records were not saved.",
                           "Retrying for 2 min. A device you forgot may stay on disk until a write lands.",
                           "Old iPhone", "· Seen just now", "Forget",
                           "Router 192.0.2.30", "This network", "Suspended · listening at 192.0.2.40", "Turn off",
                           "Tailscale", "Suspended · listening at 100.64.0.1"],
                          [["Forget", True], ["Turn off", True]]),
    # Nothing to listen on with phone access built: the request is still decided and the phones still forgotten here.
    "trouble_phones": ({**status("no_address"), "window": asking(), "phones": PHONES[2:]},
                       [NO_ADDRESS, "Work iPhone asks to pair", "482 913", "Allow only if this number matches your device",
                        "Deny", "Allow", "Closes in 1:42", "Old iPhone", "· Seen just now", "Forget"],
                       [["Deny", True], ["Allow", True], ["Forget", True]]),
}

SCRIPT = """(async () => {
  const post = line => window.webkit.messageHandlers.result.postMessage(line);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const until = async (what, done) => {
    for (let i = 0; !done(); i++) {
      if (i > 150) throw new Error(`${what} never came`);
      await pause(20);
    }
  };
  // A task without a timer: WebKit throttles the timers of a page nothing looks
  // at to one a second, which a run through every state cannot afford.
  const tick = () => new Promise(resolve => {
    const channel = new MessageChannel();
    channel.port1.onmessage = resolve;
    channel.port2.postMessage(0);
  });
  const settle = async done => {
    for (let i = 0; i < 400 && !done(); i++) await tick();
    for (let i = 0; i < 20; i++) await tick();
  };
  const q = selector => document.querySelector(selector);
  try {
    await until("the settings", () => SETTINGS && q("#gear") && q("#set-phone"));
    events.onclose = null;
    events.close();
    SETTINGS.phone_access = true;
    syncSettings();
    const seen = {};
    const words = () => q("#set-phone").hidden ? [] : q("#set-phone").innerText.split("\\n").map(s => s.trim()).filter(Boolean);
    const buttons = () => [...q("#set-phone").querySelectorAll("button")].map(b => [b.textContent, !b.disabled]);
    const toggle = () => q('.phone-row .sw');
    q("#gear").click();
    await until("the daemon's own answer", () => words().length);
    const opening = {words: words(), buttons: buttons()};
    const answers = {reply: null, posted: [], gets: 0, post: {status: 200, body: {ok: true}}};
    const respond = ({status, body}) => new Response(JSON.stringify(body), {status});
    const real = window.fetch;
    window.fetch = (url, init) => {
      const path = String(url).split("?")[0];
      if (path === "/phone") {
        answers.gets++;
        return Promise.resolve(answers.held ? answers.held : respond(answers.reply));
      }
      if (path.startsWith("/phone/")) {
        answers.posted.push([path, init.body]);
        return Promise.resolve(respond(answers.post));
      }
      if (path === "/settings" && init?.method === "POST") {
        answers.posted.push([path, init.body]);
        return Promise.resolve(respond({status: 200, body: {...SETTINGS, ...JSON.parse(init.body)}}));
      }
      return real.call(window, url, init);
    };
    let clock = NOW_MS;
    Date.now = () => clock;
    let rev = 0;
    // The sheet's close waits for its animation, which a page nothing looks at never finishes.
    const closeDrawer = async () => {
      q("#gear").click();
      document.getAnimations().forEach(a => a.finish());
      await settle(() => q("#settings").hidden);
    };
    const show = async (answer, status = 200) => {
      answers.reply = {status, body: answer};
      const gets = answers.gets;
      onSnapshot(JSON.stringify({groups: [], phone_rev: ++rev}));
      await settle(() => answers.gets > gets);
    };
    BODY
    post(JSON.stringify(seen));
  } catch (err) {
    post("ERROR " + err.message + " " + err.stack);
  }
  post("DONE");
})(); undefined;"""


def drive(probe_path, folder, body):
    """Opens the panel with its Settings drawer, runs body and returns the one JSON the script posts."""
    settings = folder / "settings.json"
    settings.write_text("{}")

    async def run():
        sidebar = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: {"groups": []},
                          action_fn=lambda *a: None, settings_path=settings)
        port = await Server(sidebar).start()
        probe = await asyncio.create_subprocess_exec(
            str(probe_path), f"http://127.0.0.1:{port}/?token={TOKEN}", "1",
            SCRIPT.replace("NOW_MS", str(NOW * 1000)).replace("BODY", body),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        try:
            out, err = await asyncio.wait_for(probe.communicate(), timeout=30)
        finally:
            if probe.returncode is None:
                probe.kill()
                await probe.wait()
        return probe.returncode, out.decode().splitlines(), err.decode()

    code, lines, err = asyncio.run(run())
    assert code == 0, (lines, err[-2000:])
    readings = [line for line in lines if line.startswith("{")]
    assert len(readings) == 1, lines
    return json.loads(readings[0])


@pytest.fixture(scope="module")
def states(probe_path, tmp_path_factory, qr):
    png, side = qr
    fixtures = {name: answer for name, (answer, _, _) in STATES.items()}
    fixtures["window"] = ready({"qr": {"png": png}, "closes_at": NOW + 102, "request": None})
    return drive(probe_path, tmp_path_factory.mktemp("phone-row"), """
    seen.unreachable = opening;
    for (const [name, answer] of Object.entries(FIXTURES)) {
      SETTINGS.phone_access = name !== "off";
      syncSettings();
      await show(answer);
      const img = q("#set-phone img");
      seen[name] = {words: words(), buttons: buttons(), checked: toggle().getAttribute("aria-checked"),
                    hidden: q("#set-phone").hidden, ticking: phoneClock !== null,
                    slot: q("#set-phone").getBoundingClientRect().width,
                    qr: img && {drawn: img.getBoundingClientRect().width, tall: img.getBoundingClientRect().height,
                                natural: img.naturalWidth,
                                rendering: getComputedStyle(img).imageRendering,
                                complete: img.complete}};
    }
    """.replace("FIXTURES", json.dumps(fixtures)))


def test_the_daemons_own_refusal_of_phone_is_a_line_in_the_row(states):
    assert states["unreachable"] == {
        "words": ["Mobile access could not be read: phone access is not ready"], "buttons": []}


@pytest.mark.parametrize("name", list(STATES))
def test_each_state_shows_its_words_and_its_buttons(states, name):
    _, words, buttons = STATES[name]
    assert states[name]["words"] == words
    assert states[name]["buttons"] == buttons


def test_a_state_with_nothing_to_act_on_takes_no_room(states):
    assert states["checking"]["hidden"] is True


def test_off_paints_the_switch_off_and_on_states_paint_it_on(states):
    assert states["off"]["checked"] == "false"
    assert states["port_held"]["checked"] == "true"


def test_the_open_window_draws_the_qr_as_wide_as_whole_modules_fit_with_its_countdown(states, qr):
    _, side = qr
    modules = side // 8
    window = states["window"]
    assert window["words"] == ["Scan with the mobile app · closes in 1:42"]
    assert window["qr"]["complete"] is True
    assert window["qr"]["natural"] == side
    # The 334 px slot fits five px per module of the 57-module code: 285 px, square.
    assert (window["slot"], modules) == (334, 57)
    # Chrome gives a box's size as the difference of two positions, off by 0.0001 px far down the sheet.
    assert round(window["qr"]["drawn"], 2) == 285
    assert round(window["qr"]["tall"], 2) == 285
    assert window["qr"]["rendering"] == "pixelated"
    assert window["ticking"] is True


def test_a_resting_state_runs_no_clock(states):
    assert states["phones"]["ticking"] is False
    assert states["network_off_tailnet"]["ticking"] is False


def test_a_held_tailnet_address_runs_the_clock_its_age_reads(states):
    assert states["tailnet_held"]["ticking"] is True


def test_the_qr_keeps_whole_modules_at_a_larger_text_size(probe_path, tmp_path, qr):
    png, side = qr
    answer = ready({"qr": {"png": png}, "closes_at": NOW + 102, "request": None})
    seen = drive(probe_path, tmp_path, """
    await show(ANSWER);
    const img = q("#set-phone img");
    const base = img.getBoundingClientRect().width;
    applyScale(1.3);
    syncSettings();
    await pause(40);
    seen.base = base;
    seen.scaled = {rect: img.getBoundingClientRect().width, same: q("#set-phone img") === img};
    """.replace("ANSWER", json.dumps(answer)))
    # Zoom leaves the slot's on-screen width alone, so the code keeps five on-screen px per module.
    assert side // 8 == 57
    assert seen["base"] == 285
    assert seen["scaled"]["same"] is True
    assert seen["scaled"]["rect"] == pytest.approx(285, abs=.5)


def test_a_code_of_another_size_redraws_at_its_own_whole_modules(probe_path, tmp_path, qr):
    png, _ = qr
    larger = phone_qr.qr_png("x" * 300)
    assert isinstance(larger, phone_qr.QrImage), larger
    seen = drive(probe_path, tmp_path, """
    await show(FIRST);
    seen.first = q("#set-phone img").getBoundingClientRect().width;
    await show(SECOND);
    seen.second = q("#set-phone img").getBoundingClientRect().width;
    """.replace("FIRST", json.dumps(ready({"qr": {"png": png}, "closes_at": NOW + 102, "request": None})))
       .replace("SECOND", json.dumps(ready({"qr": {"png": base64.b64encode(larger.png).decode()},
                                            "closes_at": NOW + 102, "request": None}))))
    # 57 modules fit five px each in the 334 px slot (285); 77 modules fit four (308).
    assert larger.side // 8 == 77
    assert seen == {"first": 285, "second": 308}


def test_the_countdown_runs_only_while_the_window_shows_and_stops_with_the_drawer(probe_path, tmp_path, qr):
    png, _ = qr
    answer = ready({"qr": {"png": png}, "closes_at": NOW + 5, "request": None})
    seen = drive(probe_path, tmp_path, """
    await show(ANSWER);
    const line = () => q("#set-phone .phone-tick").textContent;
    seen.start = line();
    const img = q("#set-phone img");
    clock += 3000;
    await pause(1100);
    seen.after = line();
    seen.sameImage = q("#set-phone img") === img;
    clock += 60000;
    await pause(1100);
    seen.past = line();
    await closeDrawer();
    const gets = answers.gets;
    await pause(1100);
    seen.closed = {ticking: phoneClock !== null, gets: answers.gets - gets};
    """.replace("ANSWER", json.dumps(answer)))
    assert seen["start"] == "Scan with the mobile app · closes in 0:05"
    assert seen["after"] == "Scan with the mobile app · closes in 0:02"
    assert seen["sameImage"] is True
    assert seen["past"] == "Scan with the mobile app · closes in 0:00"
    assert seen["closed"] == {"ticking": False, "gets": 0}


def test_a_new_phone_rev_fetches_again_and_a_repeated_one_does_not(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(READY);
    const after = answers.gets;
    onSnapshot(JSON.stringify({groups: [], phone_rev: rev}));
    await pause(60);
    seen.repeat = answers.gets - after;
    await show(PHONES);
    seen.fresh = words();
    await closeDrawer();
    const closedAt = answers.gets;
    onSnapshot(JSON.stringify({groups: [], phone_rev: ++rev}));
    await pause(60);
    seen.whileClosed = answers.gets - closedAt;
    q("#gear").click();
    await until("the drawer's open", () => !q("#settings").hidden);
    await pause(60);
    seen.onOpen = answers.gets - closedAt;
    """.replace("READY", json.dumps(ready())).replace("PHONES", json.dumps(ready(phones=PHONES))))
    assert seen["repeat"] == 0
    assert seen["fresh"][0].startswith("Personal iPhone")
    assert seen["whileClosed"] == 0
    assert seen["onOpen"] == 1


def test_a_reply_outrun_by_a_later_one_is_dropped(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    let finish;
    answers.held = new Promise(resolve => finish = resolve);
    onSnapshot(JSON.stringify({groups: [], phone_rev: ++rev}));
    await pause(40);
    answers.held = null;
    await show(PORT);
    seen.latest = words();
    finish(new Response(JSON.stringify(READY_ANSWER), {status: 200}));
    await pause(60);
    seen.afterOld = words();
    """.replace("PORT", json.dumps(status("port_held", {"port": 47821, "address": "100.64.0.1"})))
       .replace("READY_ANSWER", json.dumps(ready())))
    assert seen["latest"] == ["Port 47821 at 100.64.0.1 is held by another process."]
    assert seen["afterOld"] == ["Port 47821 at 100.64.0.1 is held by another process."]


@pytest.mark.parametrize(("answer", "status_code", "line"), [
    ({"error": "phone access is not ready"}, 503, "Mobile access could not be read: phone access is not ready"),
    ({}, 500, "Mobile access could not be read: the daemon answered 500"),
    ({**status("bright_new_state")}, 200, 'Mobile access could not be read: unknown state "bright_new_state"'),
    ({**status("suspended", {"cause": "records not saved"})}, 200,
     "Mobile access could not be read: suspended without the time its retries began"),
    ({**ready(ended={"why": "bored"})}, 200, 'Mobile access could not be read: unknown pairing outcome "bored"'),
    (status("port_held"), 200, "Mobile access could not be read: port_held without a port or an address"),
    (status("port_held", {"port": 47821}), 200, "Mobile access could not be read: port_held without a port or an address"),
    (status("identity_unreadable"), 200, "Mobile access could not be read: identity_unreadable without a reason"),
    (status("suspended"), 200, "Mobile access could not be read: suspended without a cause"),
    (status("suspended", {"cause": "resetting"}), 200,
     "Mobile access could not be read: suspended without the time its reset began"),
    (status("bind_failed", {"port": 47821, "address": "100.64.0.1"}), 200,
     "Mobile access could not be read: bind_failed without a port, an address or a reason"),
    (status("records_unreadable"), 200, "Mobile access could not be read: records_unreadable without a reason"),
    (ready(ended={"why": "port_held", "port": 47822}), 200,
     "Mobile access could not be read: a port_held ending without a port or an address"),
    (ready(ended={"why": "bind_failed", "port": 47822, "address": "100.64.0.1"}), 200,
     "Mobile access could not be read: a bind_failed ending without a port, an address or a reason"),
    ({**status("suspended", {"cause": "stopping"}), "phones": None}, 200,
     "Mobile access could not be read: suspended without a list of phones"),
    ({**ready(), "phones": None}, 200, "Mobile access could not be read: ready without a list of phones"),
    ({**status("port_held", {"port": 47821, "address": "100.64.0.1"}), "phones": None}, 200,
     "Mobile access could not be read: port_held without a list of phones"),
    ({**status("no_address"), "window": {"qr": None, "closes_at": NOW + 102, "request": None}}, 200,
     "Mobile access could not be read: a pairing window with no request outside ready"),
    (ready({"qr": None, "closes_at": None, "request": None}), 200,
     "Mobile access could not be read: a pairing window without closes_at"),
    (ready({"qr": None, "closes_at": NOW + 102, "request": {**request(), "number": 482913}}), 200,
     "Mobile access could not be read: a request without a label, a six-digit number or an id"),
    (ready(phones=[{**PHONES[0], "forgetting": True}]), 200, "Mobile access could not be read: a forgetting of true"),
    ({**ready(), "network": {**network(), "listening": None}}, 200, "Mobile access could not be read: listening at null"),
    # Tailscale's trouble is a cause under the network, never the row's state.
    (status("tailscale_missing"), 200, 'Mobile access could not be read: unknown state "tailscale_missing"'),
    ({**ready(), "network": network(refused=[{"address": "192.0.2.40", "reason": None}])}, 200,
     "Mobile access could not be read: a refused bind without its address, its port or its reason"),
    ({**ready(), "network": network(tailnet_cause={"status": "port_held", "detail": None})}, 200,
     'Mobile access could not be read: a tailnet cause of {"status":"port_held","detail":null}'),
    (status("checking", {"cause": "the settings file went"}), 200,
     "Mobile access could not be read: checking with a detail but no reason"),
    # A name every object inherits is no state, outcome or cause of the row's own.
    (status("toString"), 200, 'Mobile access could not be read: unknown state "toString"'),
    (ready(ended={"why": "constructor"}), 200,
     'Mobile access could not be read: unknown pairing outcome "constructor"'),
    ({**ready(), "network": network(tailnet_cause={"status": "constructor", "detail": None})}, 200,
     'Mobile access could not be read: a tailnet cause of {"status":"constructor","detail":null}'),
    ({**ready(), "network": network(bonjour={"state": "refused", "cause": None, "renamed": None})}, 200,
     'Mobile access could not be read: a Bonjour reading of {"state":"refused","cause":null,"renamed":null}'),
    ({**ready(), "network": {k: v for k, v in network().items() if k != "bonjour"}}, 200,
     "Mobile access could not be read: a Bonjour reading of undefined"),
    ({**ready(), "network": {k: v for k, v in network().items() if k != "tailnet_held"}}, 200,
     "Mobile access could not be read: a held tailnet address of undefined"),
    # A hold is of an address: with none, there is nothing held.
    ({**status("no_address"), "network": network(tailnet=None, tailnet_cause=UNREACHABLE, listening=NOWHERE,
                                                 held={"since": NOW - 40, "reason": NO_ANSWER})}, 200,
     'Mobile access could not be read: a held tailnet address of {"since":1794209858,"reason":"/usr/local/bin/tailscale timed out after 5 s"}'),
    # Tailscale either gave an address or said why it gave none.
    ({**ready(), "network": network(tailnet=None, listening=NOWHERE)}, 200,
     "Mobile access could not be read: no tailnet address and no cause for it"),
])
def test_a_refused_or_unreadable_answer_is_a_line_never_a_blank_row(probe_path, tmp_path, answer, status_code, line):
    seen = drive(probe_path, tmp_path, f"""
    await show({json.dumps(answer)}, {status_code});
    seen.words = words();
    """)
    assert seen["words"] == [line]


def test_a_failed_fetch_is_a_line(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    window.fetch = () => Promise.reject(new Error("connection refused"));
    onSnapshot(JSON.stringify({groups: [], phone_rev: ++rev}));
    await pause(60);
    seen.words = words();
    """)
    assert seen["words"] == ["Mobile access could not be read: connection refused"]


def test_off_hides_a_failed_fetch_behind_its_note(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    SETTINGS.phone_access = false;
    syncSettings();
    await show({error: "phone access is not ready"}, 503);
    seen.words = words();
    """)
    assert seen["words"] == [OFF_NOTE]


# (the button to press, the answer it presses on, the POST it makes).
ACTIONS = [
    ("Allow", ready(asking()), "/phone/allow", '{"pending":"p-7f3a"}'),
    ("Deny", ready(asking()), "/phone/deny", '{"pending":"p-7f3a"}'),
    ("Pair another device", ready(ended={"why": "denied"}), "/phone/pair", "{}"),
    ("Pair a device", ready(), "/phone/pair", "{}"),
    ("Turn on", {**ready(), "network": network()}, "/phone/networks/on",
     '{"hardware":"02:00:5e:10:00:01","router":"192.0.2.30"}'),
    ("Turn off", {**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON])}, "/phone/networks/off",
     '{"hardware":"02:00:5e:10:00:01","router":"192.0.2.30"}'),
]


@pytest.mark.parametrize(("text", "answer", "path", "body"), ACTIONS)
def test_a_button_posts_its_route_and_holds_until_the_state_arrives(probe_path, tmp_path, text, answer, path, body):
    seen = drive(probe_path, tmp_path, """
    await show(ANSWER);
    const button = () => [...q("#set-phone").querySelectorAll("button")].find(b => b.textContent === TEXT);
    button().click();
    button().click();
    await pause(40);
    seen.held = !button().disabled;
    seen.posted = answers.posted;
    await show(ANSWER);
    seen.released = !button().disabled;
    """.replace("ANSWER", json.dumps(answer)).replace("TEXT", json.dumps(text)))
    assert seen == {"held": False, "posted": [[path, body]], "released": True}


def test_the_download_button_asks_the_daemon_to_open_the_page_and_comes_back_at_once(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(MISSING);
    const button = () => q("#set-phone button");
    button().click();
    await pause(40);
    seen.posted = answers.posted;
    seen.enabled = !button().disabled;
    seen.links = q("#set-phone a") !== null;
    """.replace("MISSING", json.dumps({**status("no_address"), "network": network(
        None, tailnet=None, cause=NO_LOCAL, tailnet_cause=MISSING, listening=NOWHERE)})))
    assert seen == {"posted": [["/phone/tailscale", "{}"]], "enabled": True, "links": False}


RESET_ASKS = "This removes every paired device and gives this Mac a new key, so every device pairs again."


@pytest.mark.parametrize(("answer", "before", "around"), [
    (ready(phones=[PHONES[2]]), ["Old iPhone", "· Seen just now", "Forget", "Pair another device"], [["Forget", True], PAIR]),
    # With the ways in drawn, the confirm still takes the foot's place, under both lists.
    ({**ready(phones=[PHONES[2]]), "network": network()},
     ["Old iPhone", "· Seen just now", "Forget", "Pair another device", *THIS_OFF, *TAILNET_AT],
     [["Forget", True], PAIR, ["Turn on", True]]),
    (status("identity_unreadable", {"reason": "key file missing"}),
     ["This Mac's pairing identity is unreadable.", "key file missing"], []),
])
def test_reset_asks_first_and_only_its_red_reset_posts(probe_path, tmp_path, answer, before, around):
    seen = drive(probe_path, tmp_path, """
    await show(ANSWER);
    const find = text => [...q("#set-phone").querySelectorAll("button")].find(b => b.textContent === text);
    find(RESET_ASK).click();
    await pause(40);
    seen.asked = {words: words(), buttons: buttons(), posted: answers.posted.length,
                  red: find("Reset").classList.contains("danger")};
    find("Cancel").click();
    await pause(40);
    seen.cancelled = {words: words(), posted: answers.posted.length};
    find(RESET_ASK).click();
    await pause(40);
    find("Reset").click();
    await pause(40);
    seen.posted = answers.posted;
    seen.held = buttons().every(([, enabled]) => !enabled);
    await show(ANSWER);
    seen.after = words();
    """.replace("ANSWER", json.dumps(answer)).replace("RESET_ASK", json.dumps(RESET_ASK)))
    rest = before + [RESET_ASK]
    assert seen == {
        "asked": {"words": before + [RESET_ASKS, "Cancel", "Reset"],
                  "buttons": around + [["Cancel", True], ["Reset", True]], "posted": 0, "red": True},
        "cancelled": {"words": rest, "posted": 0},
        "posted": [["/phone/reset", "{}"]], "held": True, "after": rest}


def test_forget_posts_its_own_phone(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(PHONES);
    const forget = q('#set-phone [data-key="a-90bb"] button');
    forget.click();
    seen.posted = answers.posted;
    """.replace("PHONES", json.dumps(ready(phones=PHONES))))
    assert seen["posted"] == [["/phone/forget", '{"pairing":"a-90bb"}']]


def test_each_way_acts_on_its_own_network_and_the_others_open_under_their_line(probe_path, tmp_path):
    off = {**ready(), "network": network(networks=[OTHER_ON])}
    on = {**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON, OTHER_ON],
                                        listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})}
    seen = drive(probe_path, tmp_path, """
    const find = text => [...q("#set-phone").querySelectorAll("button")].find(b => b.textContent === text);
    await show(OFF);
    seen.off = words();
    const named = () => [...q("#set-phone").querySelectorAll("button[aria-label]")].map(b => [b.textContent, b.getAttribute("aria-label")]);
    seen.offNames = named();
    find("Turn on").click();
    await pause(40);
    await show(ON);
    find("Turn off").click();
    await pause(40);
    await show(ON);
    seen.shut = find("1 other network turned on").getAttribute("aria-expanded");
    find("1 other network turned on").click();
    await pause(40);
    seen.open = {expanded: find("1 other network turned on").getAttribute("aria-expanded"), words: words(), names: named()};
    q('#set-phone [data-key="02:00:5e:10:00:02 198.51.100.31"] button').click();
    await pause(40);
    await show(ON);
    find("1 other network turned on").click();
    await pause(40);
    seen.closed = words();
    seen.posted = answers.posted;
    """.replace("OFF", json.dumps(off)).replace("ON", json.dumps(on)))
    here = '{"hardware":"02:00:5e:10:00:01","router":"192.0.2.30"}'
    assert seen == {
        "off": ["Pair a device", *THIS_OFF, *TAILNET_AT, "1 other network turned on"],
        "offNames": [["Turn on", "Turn on router 192.0.2.30"]],
        "shut": "false",
        "open": {"expanded": "true",
                 "words": ["Pair a device", *THIS_ON, *TAILNET_AT, "1 other network turned on",
                           "Router 198.51.100.31", "· since 1 Nov 2026", "Turn off"],
                 "names": [["Turn off", "Turn off router 192.0.2.30"], ["Turn off", "Turn off router 198.51.100.31"]]},
        "closed": ["Pair a device", *THIS_ON, *TAILNET_AT, "1 other network turned on"],
        "posted": [["/phone/networks/on", here], ["/phone/networks/off", here],
                   ["/phone/networks/off", '{"hardware":"02:00:5e:10:00:02","router":"198.51.100.31"}']]}


def test_the_download_button_keeps_focus_while_the_local_network_comes_and_goes(probe_path, tmp_path):
    none = {**status("no_address"), "network": network(None, tailnet=None, cause=NO_LOCAL, tailnet_cause=MISSING,
                                                       listening=NOWHERE)}
    here = {**status("no_address"), "network": network(LOCAL_OFF, tailnet=None, tailnet_cause=MISSING, listening=NOWHERE)}
    seen = drive(probe_path, tmp_path, """
    const download = () => [...q("#set-phone").querySelectorAll("button")].find(b => b.textContent === "tailscale.com/download");
    await show(NONE);
    const button = download();
    button.focus();
    await show(HERE);
    seen.arrived = {focused: document.activeElement === button, same: download() === button};
    await show(NONE);
    seen.gone = {focused: document.activeElement === button, same: download() === button};
    """.replace("NONE", json.dumps(none)).replace("HERE", json.dumps(here)))
    assert seen == {"arrived": {"focused": True, "same": True}, "gone": {"focused": True, "same": True}}


def test_the_fold_draws_shut_again_once_nothing_is_under_it_or_the_row_was_off(probe_path, tmp_path):
    on = {**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON, OTHER_ON],
                                        listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})}
    alone = {**ready(), "network": network({**LOCAL_OFF, "on": True}, networks=[TURNED_ON],
                                           listening={"local": "192.0.2.40", "tailnet": "100.64.0.1"})}
    seen = drive(probe_path, tmp_path, """
    const fold = () => q("#set-phone .phone-fold");
    await show(ON);
    fold().click();
    await pause(40);
    seen.opened = fold().getAttribute("aria-expanded");
    await show(ALONE);
    seen.alone = fold() === null;
    await show(ON);
    seen.back = fold().getAttribute("aria-expanded");
    if (fold().getAttribute("aria-expanded") === "false") fold().click();
    await pause(40);
    seen.reopened = fold().getAttribute("aria-expanded");
    SETTINGS.phone_access = false;
    syncSettings();
    SETTINGS.phone_access = true;
    syncSettings();
    await show(ON);
    seen.afterOff = fold().getAttribute("aria-expanded");
    """.replace("ALONE", json.dumps(alone)).replace("ON", json.dumps(on)))
    assert seen == {"opened": "true", "alone": True, "back": "false", "reopened": "true", "afterOff": "false"}


def test_a_refusal_shows_in_place_and_the_buttons_come_back(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(ASK);
    answers.post = {status: 409, body: {error: "no such request"}};
    q("#set-phone button.primary").click();
    await pause(40);
    seen.words = words();
    seen.buttons = buttons();
    await show(ASK);
    seen.sameState = words();
    await show(PORT);
    seen.gone = words();
    """.replace("ASK", json.dumps(ready(asking()))).replace("PORT", json.dumps(status("port_held", {"port": 47821, "address": "100.64.0.1"}))))
    words = ["Work iPhone asks to pair", "482 913", "Allow only if this number matches your device",
             "Deny", "Allow", "Closes in 1:42", "no such request"]
    assert seen["words"] == words
    assert seen["buttons"] == [["Deny", True], ["Allow", True]]
    assert seen["sameState"] == words
    assert seen["gone"] == ["Port 47821 at 100.64.0.1 is held by another process."]


def test_a_refused_post_without_a_body_names_its_status(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(ASK);
    window.fetch = (url, init) => String(url).includes("/phone/allow")
      ? Promise.resolve(new Response("nope", {status: 500})) : Promise.reject(new Error("unused"));
    q("#set-phone button.primary").click();
    await pause(40);
    seen.last = words().pop();
    window.fetch = () => Promise.reject(new Error("connection refused"));
    q("#set-phone button.primary").click();
    await pause(40);
    seen.lost = words().pop();
    """.replace("ASK", json.dumps(ready(asking()))))
    assert seen == {"last": "the daemon answered 500", "lost": "connection refused"}


def test_the_switch_writes_the_setting_and_keeps_the_row_a_plain_row(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(READY);
    toggle().click();
    await pause(40);
    seen.posted = answers.posted;
    seen.note = words();
    seen.state = toggle().getAttribute("aria-checked");
    q("#set-phone").querySelector("span").click();
    await pause(40);
    seen.afterNote = answers.posted.length;
    """.replace("READY", json.dumps(ready())))
    assert seen == {"posted": [["/settings", '{"phone_access":false}']],
                    "note": [OFF_NOTE], "state": "false", "afterNote": 1}


def test_a_label_from_the_phone_stays_text(probe_path, tmp_path):
    seen = drive(probe_path, tmp_path, """
    await show(LABEL);
    seen.words = words();
    seen.injected = q("#set-phone img, #set-phone .bad") !== null;
    """.replace("LABEL", json.dumps(ready(asking("allowed")))
                .replace("Work iPhone", "<img class=bad src=x onerror=alert(1)>")))
    assert seen["words"][0] == "<img class=bad src=x onerror=alert(1)> asks to pair"
    assert seen["injected"] is False
