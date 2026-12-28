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
        "push", "settingsBody", "syncSettings", "settingCard", "settingRow",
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
