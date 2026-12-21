# ABOUTME: Drives the real panel in a WKWebView beside a text view standing in for the terminal pane.
# ABOUTME: A frame or a scroll that moves what has the page's focus never takes the keys from the terminal.
"""A focus() in a web view that is not first responder makes it first responder,
so a repaint that puts the focus back on a card the morph moved, or on the pill
of a port popover a frame or a scroll closed, took the keys from the pane the
owner was typing in. This builds a window with a text view and the panel, puts
the page's focus on a card with real arrow keys or in a popover with a click,
gives the text view the keyboard, and reads which view holds it after a
question lifts the card or the list scrolls.

The window sits off every screen and is never made key: it only says it is key,
as the terminal window the owner types in is, which is what WebKit reads to
decide whether the page has the focus. Nothing of the owner's loses the keys."""
import asyncio
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sidebar import Server, Sidebar, band  # noqa: E402
from test_page_port_chip import frame as ports_frame  # noqa: E402
from test_panel_webkit import scroll_by, skip_if_hidden, skip_if_screen_locked, window_server  # noqa: E402

TOKEN = "keyboard-token-not-a-real-secret"

PROBE = r"""
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

@interface KeyWindow : NSWindow
@end
@implementation KeyWindow
- (BOOL)isKeyWindow { return YES; }
@end

// WebKit's own switch for its tests, in no public header.
@interface WKWebView (OcclusionDetection)
- (void)_setWindowOcclusionDetectionEnabled:(BOOL)enabled;
@end

// argv: url, script, optionally "visible". The script asks through "native": "panel" and "text" give
// that view the keyboard, "down" presses the down arrow, "read" says who holds
// the keyboard. Any other message is printed; DONE ends the probe.
@interface Probe : NSObject <WKScriptMessageHandlerWithReply, WKNavigationDelegate>
@property(strong) NSWindow *window;
@property(strong) NSTextView *text;
@property(strong) WKWebView *panel;
@property(strong) NSString *script;
@end

@implementation Probe
- (NSString *)holder {
    NSResponder *first = self.window.firstResponder;
    if (first == self.text) return @"text";
    if ([first isKindOfClass:NSView.class] && [(NSView *)first isDescendantOf:self.panel]) return @"panel";
    return NSStringFromClass(first.class);
}
- (void)userContentController:(WKUserContentController *)controller didReceiveScriptMessage:(WKScriptMessage *)message
                 replyHandler:(void (^)(id, NSString *))reply {
    NSString *line = [message.body description];
    if ([line isEqualToString:@"panel"]) [self.window makeFirstResponder:self.panel];
    else if ([line isEqualToString:@"text"]) [self.window makeFirstResponder:self.text];
    else if ([line isEqualToString:@"down"]) {
        unichar key = NSDownArrowFunctionKey;
        NSString *chars = [NSString stringWithCharacters:&key length:1];
        NSEventType types[] = {NSEventTypeKeyDown, NSEventTypeKeyUp};
        for (int i = 0; i < 2; i++) {
            [self.window sendEvent:[NSEvent keyEventWithType:types[i] location:NSZeroPoint
                                               modifierFlags:NSEventModifierFlagFunction | NSEventModifierFlagNumericPad
                                                   timestamp:NSProcessInfo.processInfo.systemUptime
                                                windowNumber:self.window.windowNumber context:nil characters:chars
                                 charactersIgnoringModifiers:chars isARepeat:NO keyCode:125]];
        }
    } else if (![line isEqualToString:@"read"]) {
        printf("%s\n", line.UTF8String);
        fflush(stdout);
        if ([line isEqualToString:@"DONE"]) exit(0);
    }
    reply([self holder], nil);
}
- (void)webView:(WKWebView *)panel didFinishNavigation:(WKNavigation *)navigation {
    [panel evaluateJavaScript:self.script completionHandler:^(id result, NSError *error) {
        if (error) { printf("script failed: %s\n", error.description.UTF8String); exit(3); }
    }];
}
- (void)webView:(WKWebView *)panel didFailProvisionalNavigation:(WKNavigation *)navigation withError:(NSError *)error {
    printf("load failed: %s\n", error.description.UTF8String);
    exit(4);
}
@end

int main(int argc, char **argv) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
        Probe *probe = [Probe new];
        probe.script = [NSString stringWithUTF8String:argv[2]];
        // Borderless so it can never be made key. Only the scroll anchor test
        // needs it on screen, where WebKit lets the cards finish moving.
        CGFloat origin = argc > 3 ? 100 : -20000;
        probe.window = [[KeyWindow alloc] initWithContentRect:NSMakeRect(origin, origin, 780, 600)
                                                    styleMask:NSWindowStyleMaskBorderless
                                                      backing:NSBackingStoreBuffered defer:NO];
        probe.text = [[NSTextView alloc] initWithFrame:NSMakeRect(0, 0, 400, 600)];
        WKWebViewConfiguration *config = [WKWebViewConfiguration new];
        [config.userContentController addScriptMessageHandlerWithReply:probe contentWorld:WKContentWorld.pageWorld
                                                                  name:@"native"];
        probe.panel = [[WKWebView alloc] initWithFrame:NSMakeRect(400, 0, 380, 600) configuration:config];
        probe.panel.navigationDelegate = probe;
        // WebKit runs no animation frame in a window another app covers, so on screen it is told not to look.
        if (argc > 3) [probe.panel _setWindowOcclusionDetectionEnabled:NO];
        [probe.window.contentView addSubview:probe.text];
        [probe.window.contentView addSubview:probe.panel];
        [probe.window makeFirstResponder:probe.text];
        [probe.panel loadRequest:[NSURLRequest requestWithURL:[NSURL URLWithString:[NSString stringWithUTF8String:argv[1]]]]];
        [probe.window orderFront:nil];
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 25 * NSEC_PER_SEC), dispatch_get_main_queue(), ^{
            puts("TIMEOUT");
            exit(2);
        });
        [NSApp run];
    }
    return 0;
}
"""

ASKED = {"header": "Scope", "question": "Which branch?", "options": ["main", "dev"], "multi": False, "more": 0}


def cards(asking=None):
    """Three agent cards, x, y and z, as the daemon orders them: one asking is lifted to the top."""
    now = time.time()

    def row(sid, state):
        if sid == asking:
            return {"session_id": sid, "label": f"{sid}-agent", "state": "blocked", "blocked_since": now - 5,
                    "question": ASKED, "depth": 0}
        return {"session_id": sid, "label": f"{sid}-agent", "state": state, f"{state}_since": now - 60, "depth": 0}

    return {"groups": [{"name": "AGENTS", "rows": band([row("x", "idle"), row("y", "working"), row("z", "idle")],
                                                       set(), False)}]}


def listening(asking=None):
    """The port pill tests' cards with eight more under alpha's, so the list scrolls: bravo's pill sits low."""
    now = int(time.time())
    payload = ports_frame(now)
    rows = payload["groups"][0]["rows"]
    fillers = [{"session_id": f"f{i}", "label": f"filler{i}", "state": "idle", "idle_since": now - 60,
                "model": "opus", "task": {"title": "Wait", "activity": "Waiting", "reported_at": now - 30}}
               for i in range(8)]
    rows = [{"depth": 0, **row} for row in rows[:4] + fillers + rows[4:]]
    for row in rows:
        if row["session_id"] == asking:
            row.update(state="blocked", blocked_since=now - 5, question=ASKED)
    payload["groups"][0]["rows"] = band(rows, set(), False)
    return payload


# The panel takes the keyboard, as a click in the Toolbelt gives it. SETUP puts
# the page's focus somewhere, STEPS may give the text view the keyboard, and
# ACT moves things: a frame as /live delivers one, or a scroll of the list.
SCRIPT = """(async () => {
  const native = what => window.webkit.messageHandlers.native.postMessage(what);
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  const q = selector => document.querySelector(selector);
  const li = sid => q('#groups li.line.card[data-key="' + sid + '"]');
  const read = async () => {
    const at = document.activeElement;
    return {holder: await native("read"),
            active: at === document.body ? "BODY" : at.dataset.sessionId ?? (at.className || at.textContent),
            top: q("#groups li.line.card").dataset.key, popover: !!q(".port-pop")};
  };
  try {
    for (let i = 0; !(SETTINGS && q("#groups li.line.card")); i++) {
      if (i > 200) throw new Error("the panel never painted");
      await pause(50);
    }
    await native("panel");
    SETUP
    STEPS
    // A pane takes the keyboard seconds before a question comes, and the page
    // hears it lost the focus a moment after the window moves it.
    await pause(200);
    const before = await read();
    ACT
    await pause(300);
    native(JSON.stringify({before, after: await read()}));
  } catch (err) {
    native("ERROR " + err.message);
  }
  native("DONE");
})(); undefined;"""

# The down arrow twice puts the focus on y's card. A key reaches the page after
# the press returns, and its focus() reaches the window after that.
ARROWS_TO_Y = """
    await native("down");
    await native("down");
    for (let i = 0; document.activeElement.dataset.sessionId !== "y"; i++) {
      if (i > 100) throw new Error("the arrows never reached y");
      await pause(20);
    }
    await pause(100);"""

# A click on bravo's pill, low in the list, opens its popover with the focus on its first Open.
BRAVOS_POPOVER = """
    const list = q("#groups");
    list.scrollTop += li("b1").querySelector(".port-slot").getBoundingClientRect().top - (list.getBoundingClientRect().bottom - 60);
    await pause(100);
    li("b1").querySelector(":scope > .port-chip").click();
    await pause(100);"""

TO_THE_PANE = 'await native("text");'

# Settings open on the uninstall confirmation, its Cancel focused, as its button opens it.
UNINSTALL_ASKS = """
    gear.click();
    q("#set-uninstall > button").click();
    await pause(100);"""

# Uninstall is confirmed and the daemon refuses it, its refusal arriving after
# the pane took the keyboard back.
UNINSTALL_REFUSED = """
    q("#set-uninstall .uninstall-confirm").click();
    for (let i = 0; !q("#set-uninstall .uninstall-error"); i++) {
      if (i > 100) throw new Error("the refusal never showed");
      await pause(20);
    }"""


def frame_comes(payload):
    return f"onSnapshot({json.dumps(json.dumps(payload))});"


@pytest.fixture(scope="module")
def probe_path(tmp_path_factory):
    if sys.platform != "darwin":
        pytest.skip("WKWebView is macOS only")
    if shutil.which("clang") is None:
        pytest.skip("no clang to build the probe")
    if not window_server():
        pytest.skip("no window server for the panel")
    folder = tmp_path_factory.mktemp("keyboard-probe")
    (folder / "probe.m").write_text(PROBE)
    built = subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa", "-framework", "WebKit",
                            str(folder / "probe.m"), "-o", str(folder / "probe")], capture_output=True, text=True)
    assert built.returncode == 0, built.stderr
    return folder / "probe"


def drive(probe_path, folder, first, setup, steps, act, uninstall_job=None):
    """Loads the panel on the first frame and runs the script -> the readings before and after act.

    An uninstall_job stands for a run already under way, so the daemon refuses another."""
    script = SCRIPT.replace("SETUP", setup).replace("STEPS", steps).replace("ACT", act)
    return run_probe(probe_path, folder, first, script, uninstall_job=uninstall_job)


def run_probe(probe_path, folder, first, script, *, visible=False, uninstall_job=None):
    """Run a script against the real panel and return its one JSON reading."""
    (folder / "settings.json").write_text(json.dumps({"card_anatomy": "name", "card_style": "cards"}))

    async def run():
        sidebar = Sidebar(token=TOKEN, page_path=ROOT / "page.html", snapshot_fn=lambda: first,
                          action_fn=lambda *a: None, settings_path=folder / "settings.json")
        sidebar.uninstall_job = uninstall_job
        port = await Server(sidebar).start()
        probe = await asyncio.create_subprocess_exec(
            str(probe_path), f"http://127.0.0.1:{port}/?token={TOKEN}", script,
            *(["visible"] if visible else []),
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
    if not visible:
        skip_if_hidden(lines)
    readings = [line for line in lines if line.startswith("{")]
    assert len(readings) == 1, lines
    return json.loads(readings[0])


def test_a_question_that_lifts_the_card_the_keyboard_left_leaves_the_keys_with_the_terminal(probe_path, tmp_path):
    """Enter on y's card opens y's pane, which takes the keyboard; y then asks."""
    seen = drive(probe_path, tmp_path, cards(), ARROWS_TO_Y, TO_THE_PANE, frame_comes(cards(asking="y")))
    assert seen == {"before": {"holder": "text", "active": "y", "top": "x", "popover": False},
                    "after": {"holder": "text", "active": "BODY", "top": "y", "popover": False}}


def test_a_card_lifted_while_the_panel_holds_the_keyboard_keeps_its_focus(probe_path, tmp_path):
    """Someone moving through the cards with the arrows keeps their place when the card moves."""
    seen = drive(probe_path, tmp_path, cards(), ARROWS_TO_Y, "", frame_comes(cards(asking="y")))
    assert seen == {"before": {"holder": "panel", "active": "y", "top": "x", "popover": False},
                    "after": {"holder": "panel", "active": "y", "top": "y", "popover": False}}


def test_a_question_on_the_card_whose_popover_was_left_open_leaves_the_keys_with_the_terminal(probe_path, tmp_path):
    """A popover clicked open stays open when you go back to the pane; its card then asks, which closes it."""
    seen = drive(probe_path, tmp_path, listening(), BRAVOS_POPOVER, TO_THE_PANE, frame_comes(listening(asking="b1")))
    assert seen == {"before": {"holder": "text", "active": "port-act", "top": "a1", "popover": True},
                    "after": {"holder": "text", "active": "BODY", "top": "b1", "popover": False}}


def test_a_scroll_that_takes_an_open_popovers_pill_out_of_view_leaves_the_keys_with_the_terminal(probe_path, tmp_path):
    """The list scrolls under a pointer resting on the panel, or to show a card that asks, while you type in a pane."""
    skip_if_screen_locked()
    seen = drive(probe_path, tmp_path, listening(), BRAVOS_POPOVER, TO_THE_PANE, scroll_by(-100))
    assert seen == {"before": {"holder": "text", "active": "port-act", "top": "a1", "popover": True},
                    "after": {"holder": "text", "active": "BODY", "top": "a1", "popover": False}}


def test_an_uninstall_refusal_that_arrives_while_you_type_in_a_pane_leaves_the_keys_there(probe_path, tmp_path):
    """The refusal is said in the panel and takes the focus only if the panel has the keyboard."""
    seen = drive(probe_path, tmp_path, cards(), UNINSTALL_ASKS, TO_THE_PANE, UNINSTALL_REFUSED,
                 uninstall_job="already under way")
    assert seen == {"before": {"holder": "text", "active": "Cancel", "top": "x", "popover": False},
                    "after": {"holder": "text", "active": "BODY", "top": "x", "popover": False}}


def test_an_uninstall_refusal_takes_the_focus_while_the_panel_holds_the_keyboard(probe_path, tmp_path):
    """Someone confirming with the keyboard hears the refusal read out where they are."""
    seen = drive(probe_path, tmp_path, cards(), UNINSTALL_ASKS, "", UNINSTALL_REFUSED, uninstall_job="already under way")
    assert seen == {"before": {"holder": "panel", "active": "Cancel", "top": "x", "popover": False},
                    "after": {"holder": "panel", "active": "uninstall-error", "top": "x", "popover": False}}
