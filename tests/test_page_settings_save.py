# ABOUTME: Checks that refused settings saves restore the stored controls and show the daemon's error.
# ABOUTME: Executes the page's settings functions under Node with controlled fetch responses.
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from page_source import function  # noqa: E402

PAGE = (ROOT / "page.html").read_text(encoding="utf-8")


def test_refused_settings_save_restores_the_sheet_and_shows_the_error():
    setup = """
class Element {
  constructor() { this.children = []; this.attributes = {}; this.dataset = {}; this.textContent = ''; }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  setAttribute(key, value) { this.attributes[key] = value; }
  addEventListener() {}
  insertAdjacentHTML() {}
}
const drawer = new Element();
const document = {getElementById: () => drawer, createElement: () => new Element()};
const TOKEN = 't &';
let settingsSaves = 0, settingsAnswered = 0, settingsRevSeen;
const CLOSE_MARK = '';
const LATEST = {};
const SETTING_ROWS = [{head: 'Alerts'}, {k: 'sound', label: 'Play sounds'}];
let SETTINGS = {sound: false, ui_scale: 1};
let settingsNotice = '';
let SETTING_SYNC = [];
let UNINSTALL = {state: 'idle'};
const scales = [];
const rendered = [];
const logs = [];
const requests = [];
const error = 'could not save settings to /settings.json: Permission denied';
const applyScale = scale => scales.push(scale);
const render = () => rendered.push({...SETTINGS});
console.log = (...args) => logs.push(args.map(String));
const replies = [
  {ok: false, status: 500, json: async () => ({error})},
  {ok: true, status: 200, json: async () => ({sound: false, ui_scale: 1})},
];
const fetch = async (url, options = {}) => {
  requests.push({url, method: options.method || 'GET', body: options.body || null});
  if (!replies.length) throw new Error('unexpected request');
  return replies.shift();
};
"""
    functions = "\n".join(function(PAGE, name) for name in (
        "push", "adoptSettings", "followSettings", "settingsBody", "syncSettings", "settingCard", "settingRow",
        "settingSwitch", "repositoryCard", "githubRow", "paintRepository", "uninstallRow", "paintUninstall",
    ))
    body = """
settingsBody();
push({sound: true, ui_scale: 1.2});
const optimistic = {...SETTINGS};
setImmediate(() => {
  const descendants = node => [node, ...node.children.flatMap(descendants)];
  const nodes = descendants(drawer);
  const control = nodes.find(node => node.attributes.role === 'switch');
  const notice = nodes.find(node => node.attributes.role === 'status');
  process.stdout.write(JSON.stringify({
    settings: SETTINGS, optimistic, scales, rendered, requests, logs,
    checked: control.attributes['aria-checked'],
    notice: notice ? {text: notice.textContent, hidden: notice.hidden} : null,
  }));
});
"""
    result = subprocess.run(["node", "-e", "\n".join([setup, functions, body])],
                            capture_output=True, text=True, check=True, timeout=10)
    assert result.stderr == ""
    got = json.loads(result.stdout)
    assert got["settings"] == {"sound": False, "ui_scale": 1}
    assert got["optimistic"] == {"sound": True, "ui_scale": 1.2}
    assert got["checked"] == "false"
    assert got["notice"] == {
        "text": "could not save settings to /settings.json: Permission denied", "hidden": False,
    }
    assert got["scales"] == [1]
    assert got["rendered"] == [{"sound": True, "ui_scale": 1.2}, {"sound": False, "ui_scale": 1}]
    assert got["requests"] == [
        {"url": "/settings?token=t%20%26", "method": "POST", "body": '{"sound":true,"ui_scale":1.2}'},
        {"url": "/settings?token=t%20%26", "method": "GET", "body": None},
    ]
    assert got["logs"] == [["sidebar: settings save failed",
                            "could not save settings to /settings.json: Permission denied"]]


#: The page's settings over a daemon the test answers for: each request waits in `requests` for its `answer`.
FOLLOWING = """
const TOKEN = 't';
let LATEST = {};
let SETTINGS = {taskmaster: false};
let settingsNotice = '';
let settingsSaves = 0;
let settingsAnswered = 0;
let settingsRevSeen;
const painted = [];
const requests = [];
const logs = [];
console.log = (...args) => logs.push(args.map(String));
const applyScale = () => {};
const syncSettings = () => {};
const render = () => painted.push(SETTINGS.taskmaster);
const fetch = (url, {method = 'GET'} = {}) => new Promise(resolve => {
  requests.push({method, answer: s => resolve({ok: true, status: 200, json: async () => s}),
                 refuse: () => resolve({ok: false, status: 503})});
});
const settled = () => new Promise(setImmediate);
const frame = rev => { LATEST = {settings_rev: rev}; followSettings(LATEST); };
const asked = () => requests.map(r => r.method);
"""


def following(steps):
    script = "\n".join([FOLLOWING, *(function(PAGE, name) for name in ("push", "followSettings", "adoptSettings")),
                        f"(async () => {{ const seen = []; {steps} process.stdout.write(JSON.stringify(seen)); }})();"])
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True, timeout=10)
    assert result.stderr == ""
    return json.loads(result.stdout)


def test_a_setting_saved_on_a_phone_shows_on_the_page():
    """The first frame's number is the one the page's own first read already covers."""
    assert following("""
        frame(3); frame(3);
        seen.push(asked());
        frame(4); frame(4);
        seen.push(asked());
        requests[0].answer({taskmaster: true});
        await settled();
        seen.push(SETTINGS.taskmaster, painted);
    """) == [[], ["GET"], True, [True]]


def test_a_read_never_undoes_a_save_that_has_no_answer_yet():
    """A frame that moves the number while a save is out waits for the save's answer, then reads: an older sheet
    would turn the switch back under the click."""
    assert following("""
        frame(3);
        push({taskmaster: true});
        frame(4);
        seen.push(asked());
        requests[0].answer({taskmaster: true});
        await settled();
        seen.push(asked());
        requests[1].answer({taskmaster: true});
        await settled();
        seen.push(SETTINGS.taskmaster, painted.includes(false));
    """) == [["POST"], ["POST", "GET"], True, False]


def test_a_read_a_save_overtook_is_dropped():
    assert following("""
        frame(3); frame(4);
        push({taskmaster: true});
        requests[0].answer({taskmaster: false});
        await settled();
        seen.push(SETTINGS.taskmaster);
        requests[1].answer({taskmaster: true});
        await settled();
        seen.push(SETTINGS.taskmaster, asked());
    """) == [True, True, ["GET", "POST"]]


def test_a_read_that_failed_is_tried_again_at_the_next_frame():
    assert following("""
        frame(3); frame(4);
        requests[0].refuse();
        await settled();
        seen.push(logs);
        frame(4);
        seen.push(asked());
        requests[1].answer({taskmaster: true});
        await settled();
        frame(4);
        seen.push(SETTINGS.taskmaster, asked());
    """) == [[["sidebar: settings read failed", "Error: settings read failed (503)"]], ["GET", "GET"], True, ["GET", "GET"]]


def test_a_slider_under_the_pointer_keeps_its_place_until_it_is_let_go():
    """A setting saved elsewhere repaints the sheet. The slider being dragged holds the pointer's value, then shows what
    is stored; one that is not held follows at once."""
    script = "\n".join(["""
class Element {
  constructor() { this.children = []; this.listeners = {}; this.style = {setProperty() {}}; this.className = ''; }
  append(...children) { this.children.push(...children); }
  setAttribute() {}
  addEventListener(kind, run) { this.listeners[kind] = run; }
  removeEventListener(kind) { delete this.listeners[kind]; }
  querySelector() { return this; }
}
const document = {createElement: () => new Element()};
const window = new Element();
let SETTINGS = {context_threshold: 40};
const SETTING_SYNC = [];
const pushed = [];
const push = change => { pushed.push(change); SETTINGS = {...SETTINGS, ...change}; sync(); };
const sync = () => SETTING_SYNC.forEach(run => run());
const later = () => new Promise(done => setTimeout(done, 5));
""", function(PAGE, "settingRow"), """
(async () => {
  const seen = [];
  const line = settingRow({k: "context_threshold", label: "Warn above", range: [10, 90, 5], pct: true}, "line");
  const slider = line.children.find(part => part.className === "rail").children.at(-1);
  const stored = value => { SETTINGS = {context_threshold: value}; sync(); };
  sync(); seen.push(slider.value);
  stored(50); seen.push(slider.value);
  slider.listeners.pointerdown();
  slider.value = 70; slider.listeners.input();
  stored(20); seen.push(slider.value);
  window.listeners.pointerup(); slider.listeners.change();
  await later(); seen.push(slider.value, pushed);
  slider.listeners.pointerdown();
  stored(30); seen.push(slider.value);
  window.listeners.pointerup();
  await later(); seen.push(slider.value);
  process.stdout.write(JSON.stringify(seen));
})();
"""])
    result = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False, timeout=10)
    assert result.stderr == ""
    assert json.loads(result.stdout) == [40, 50, 70, 70, [{"context_threshold": 70}], 70, 30]
