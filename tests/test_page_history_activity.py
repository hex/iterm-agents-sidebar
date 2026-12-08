# ABOUTME: Checks History's Activity tab in the panel foot: its head line and split, the day bars, the project rows and
# ABOUTME: their names, a day picked by a click and what a read says. Runs the page's own functions under Node.
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from page_source import function  # noqa: E402

PAGE = (ROOT / "page.html").read_text(encoding="utf-8")

# Elements as plain objects: enough for the builders to set text, classes,
# data and attributes and append children and text, and for `lines` and
# `bars` to read back what shows.
DOM = """
function node(tag) {
  const n = {tag, className: "", textContent: "", title: "", type: "", innerHTML: "", dataset: {}, children: [], attrs: {},
             append(...kids) { this.children.push(...kids); },
             focus() { document.activeElement = this; },
             setAttribute(name, value) { this.attrs[name] = value; }};
  n.classList = {add(...names) { n.className = [n.className, ...names].filter(Boolean).join(" "); }};
  return n;
}
const document = {createElement: node, createElementNS: (ns, tag) => node(tag)};
function on(el, type, handler) { (el._on ||= {})[type] = handler; }
const text = n => typeof n === "string" ? n : n.children.length ? n.children.map(text).join("") : n.textContent;
const words = n => typeof n === "string" ? [n] : n.children.length ? n.children.flatMap(words) : (n.textContent ? [n.textContent] : []);
// Each row, head and status line as the words it shows, in order; the head line as its text.
function lines(el, out = []) {
  if (typeof el === "string") return out;
  if (/act-head/.test(el.className)) out.push(text(el));
  else if (/act-(split|row|rest|nums|days)|acct-status/.test(el.className)) out.push(words(el));
  else el.children.forEach(child => lines(child, out));
  return out;
}
// A bar box as each bar's class and percent of the busiest day.
const bars = box => box.children.map(bar => [bar.className, bar.dataset.pct ?? null]);
// The tab's rows, and each one's name as its parts' classes and text.
const rowsOf = panel => panel.children[0].children.find(c => c.attrs.role === "list").children;
const named = row => row.children[0].children.map(part => [part.className, part.textContent]);
const every = n => typeof n === "string" ? [] : [n, ...n.children.flatMap(every)];
// The META_ICONS name an icon draws.
const icon = svg => Object.keys(META_ICONS).find(name => META_ICONS[name] === svg.innerHTML);
// History's Tokens toggle, its halves as their words and whether each is pressed.
const toggleOf = panel => every(panel).find(n => n.className === "act-cache");
const halves = panel => toggleOf(panel).children.map(b => [b.textContent, b.attrs["aria-pressed"]]);
let SETTINGS = null;
const pushed = [];
function push(change) { pushed.push(change); SETTINGS = {...SETTINGS, ...change}; }
"""

NAMES = ("metaIcon", "shortCount", "activitySummary", "activityView", "activityHead", "activityCacheToggle",
         "activitySplit", "activityNames", "activityName", "activityFacts", "activityRow", "activityRest", "activityBars",
         "activityPanel", "readActivity")


def run(body, state=""):
    for name in NAMES:
        assert f"\nfunction {name}(" in PAGE, f"page.html defines no {name}"
    setup = f"""{DOM}
const TOKEN = "t";
let lastSnapshot = {{groups: []}};
let painted = 0;
function paintBudget() {{ painted++; }}
{state}
"""
    # The weekday under each bar is in the machine's locale.
    page = [re.search(rf"\nconst {name} = .*;\n", PAGE).group(0) for name in ("ACTIVITY_ROWS",)]
    page.append(re.search(r"\nconst META_ICONS = \{.*?\n\};\n", PAGE, re.S).group(0))
    result = subprocess.run(["node", "-e", "\n".join([setup, *page, *(function(PAGE, name) for name in NAMES), body])],
                            capture_output=True, text=True, check=True, timeout=10,
                            env={**os.environ, "LC_ALL": "en_US.UTF-8"})
    return json.loads(result.stdout)


def claude(project, prompts, input=0, output=0, cache_read=0, cache_write=0, entrypoint="cli", scratch=False,
           added=0, removed=0, prs=0):
    return {"project": project, "scratch": scratch, "entrypoint": entrypoint, "conversations": 1, "prompts": prompts,
            "tokens": {"input": input, "output": output, "cache_read": cache_read, "cache_write": cache_write},
            "lines": {"added": added, "removed": removed}, "prs": prs}


def codex(project, turns, total, cached_input=0, scratch=False):
    """A Codex row, its total all input: cached input is inside it, as Codex counts."""
    return {"project": project, "scratch": scratch, "originator": "codex_exec", "rollouts": 1, "turns": turns,
            "tokens": {"input": total, "cached_input": cached_input, "output": 0, "reasoning_output": 0,
                       "total": total}}


def day(date, claude_rows=(), codex_rows=()):
    return {"date": date, "claude": list(claude_rows), "codex": list(codex_rows)}


def whole(report):
    """`report` with what the daemon gives beside the days, where it does not say: each project's week as its
    rows' conversations and rollouts and pull requests added up, as a week whose sessions and links fall on
    one day each has them, no commit counts, and no git that failed."""
    weeks = {}
    for d in report["days"]:
        for row in d["claude"] + d["codex"]:
            sessions, prs = weeks.get(row["project"], (0, 0))
            weeks[row["project"]] = (sessions + row.get("conversations", 0) + row.get("rollouts", 0),
                                     prs + row.get("prs", 0))
    return {"projects": [{"project": p, "sessions": s, "prs": n} for p, (s, n) in weeks.items()],
            "commits": [], "commit_problems": [], **report}


# Newest first, as the daemon answers: Thursday 5 November back to Friday 30 October. Cache reads and
# cached input are most of each busy row, as they are on a real week, and none of them counts: Thursday's
# 4.5B is 3B and 1B of Claude's and Codex's 800M less its 300M cached.
WEEK = {"generated_at": 1793880000, "conversations": [], "unread": [], "days": [
    day("2026-11-05",
        [claude("/work/shop/app", 500, input=10, output=990, cache_read=90_000_000_000, cache_write=2_999_999_000),
         claude("/work/shop/app", 100, output=1_000_000_000, cache_read=40_000_000_000, entrypoint="sdk-cli"),
         claude("/work/site", 0)],
        [codex("/work/shop/app", 100, 800_000_000, cached_input=300_000_000)]),
    day("2026-11-04", [claude("/work/tools/cli", 400, input=1_500_000_000, cache_read=60_000_000_000,
                              cache_write=500_000_000)]),
    day("2026-11-03"),
    day("2026-11-02"),
    day("2026-11-01", codex_rows=[codex("/work/site", 200, 1_600_000_000, cached_input=600_000_000)]),
    day("2026-10-31"),
    day("2026-10-30"),
]}


def state(report=WEEK, error=None, day=None, reads=0):
    return (f"let activityReport = {json.dumps(report and whole(report))}; let activityDay = {json.dumps(day)};"
            f" let activityError = {json.dumps(error)}; let activityReads = {reads};")


SHOW = "console.log(JSON.stringify(lines(activityPanel())));"


def test_a_count_is_shortened_to_a_decimal_under_ten_and_none_above_in_the_next_unit_up():
    counts = [0, 7, 999, 1000, 1049, 1234, 9949, 9950, 12_345, 999_499, 999_500, 84_000_000, 572_300_000,
              7_512_345_678, 1_000_000_000_000]
    assert run(f"console.log(JSON.stringify({json.dumps(counts)}.map(shortCount)));") == [
        "0", "7", "999", "1k", "1k", "1.2k", "9.9k", "10k", "12k", "999k", "1M", "84M", "572M", "7.5B", "1000B"]


def test_the_head_line_says_the_days_and_both_providers_prompts_and_tokens_with_the_numbers_bold():
    assert run("""
const head = activityHead(activityView(activitySummary(activityReport), activityDay));
console.log(JSON.stringify([text(head), head.children.filter(c => c.tag === "b").map(text)]));
""", state()) == ["7 days · 1.3k prompts · 7.5B tokens", ["7 days", "1.3k", "7.5B"]]


def test_one_of_each_is_said_in_the_singular():
    one = {"generated_at": 1, "conversations": [], "unread": [],
           "days": [day("2026-11-05", [claude("/work/app", 1, output=1)])]}
    assert run("console.log(JSON.stringify(text(activityHead(activityView(activitySummary(activityReport), activityDay)))));",
               state(report=one)) == "1 day · 1 prompt · 1 token"


def test_a_days_tokens_are_claudes_input_output_and_cache_writes_and_codexs_total_less_its_cached_input():
    """Cache reads, the conversation so far read again, are left out: 1 + 10 + 500 of Claude's and 200 - 50
    of Codex's."""
    both = {"generated_at": 1, "conversations": [], "unread": [], "days": [day(
        "2026-11-05", [claude("/work/app", 1, input=1, output=10, cache_read=100, cache_write=500)],
        [codex("/work/app", 1, 200, cached_input=50)])]}
    assert run("console.log(JSON.stringify(text(activityHead(activityView(activitySummary(activityReport), activityDay)))));",
               state(report=both)) == "1 day · 2 prompts · 661 tokens"


def test_the_tab_is_the_head_the_split_a_bar_a_day_oldest_first_then_the_projects_by_tokens():
    assert run(SHOW, state()) == [
        "7 days · 1.3k prompts · 7.5B tokens",
        ["Claude ", "6B", "Codex ", "1.5B"],
        ["0", "0", "1B", "0", "0", "2B", "4.5B"],
        ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Thu"],
        ["app", "4.5B", "3", " sessions"],
        ["cli", "2B", "1", " session"],
        ["site", "1B", "2", " sessions"],
    ]


def test_each_day_bar_stands_to_the_tallest_day_and_todays_is_marked():
    shown = run("""
const list = activityPanel().children[0];
console.log(JSON.stringify(bars(list.children.find(c => c.className === "act-week"))));
""", state())
    assert shown == [["zero", None], ["zero", None], ["", "22"], ["zero", None], ["zero", None],
                     ["", "44"], ["today", "100"]]


def test_a_day_with_any_tokens_keeps_a_bar_however_busy_the_rest_and_only_an_empty_one_is_a_hairline():
    assert run('console.log(JSON.stringify(bars(activityBars([0, 1, 500, 1000], "act-week"))));') == [
        ["zero", None], ["", "0"], ["", "50"], ["today", "100"]]


# Each fact a row can show. The app's week is 3 sessions and 1 pull request, where its days add up to 4
# and 2: one conversation ran on both days and linked the same one on each. Git counts the app's commits,
# one of them on a day it has no row, and the site is a checkout with none; the cli is no checkout.
FACTS = {"generated_at": 1, "conversations": [], "unread": [], "days": [
    day("2026-11-05", [claude("/work/shop/app", 3, output=3000, added=1200, removed=340, prs=1),
                       claude("/work/shop/app", 1, output=1000, entrypoint="sdk-cli")],
        [codex("/work/shop/app", 1, 500)]),
    day("2026-11-04", [claude("/work/shop/app", 1, output=600, added=1, prs=1), claude("/work/tools/cli", 2, output=2000),
                       claude("/work/site", 1, output=900)]),
    *(day(f"2026-11-0{n}") for n in (3, 2, 1)), day("2026-10-31"), day("2026-10-30")],
    "projects": [{"project": "/work/shop/app", "sessions": 3, "prs": 1},
                 {"project": "/work/tools/cli", "sessions": 1, "prs": 0},
                 {"project": "/work/site", "sessions": 1, "prs": 0}],
    "commits": [{"project": "/work/shop/app", "days": {"2026-11-05": 1, "2026-11-03": 1}},
                {"project": "/work/site", "days": {}}], "commit_problems": []}

ROWS = """
console.log(JSON.stringify(rowsOf(activityPanel()).map(row => [
  row.className, row.children.map(c => [c.className, words(c)]), row.attrs["aria-label"], row.title,
  row.children[2].children.map(fact => icon(fact.children[0]))])));
"""


def test_a_project_row_is_its_name_and_tokens_over_its_weeks_facts_all_said_to_a_screen_reader():
    """Line one is the folder's name and the tokens, with no provider marks and no bar. Line two is the
    week's sessions, each counted once however many days it ran, always; its commits where git counts
    them, none included; the lines its edits added and removed where there are any; and the pull
    requests it linked where there are any, each once. The whole path and every fact are the row's
    label for a screen reader, never a tooltip."""
    shown = run(ROWS, state(report=FACTS))
    assert shown == [
        ["act-row", [["act-name", ["app"]], ["act-tok", ["5.1k"]],
                     ["act-facts", ["3", " sessions", "2", " commits", "+1.2k", " ", "\u2212340", "1", " PR"]]],
         "/work/shop/app, 5.1k tokens, 3 sessions, 2 commits, 1.2k lines added and 340 removed, 1 PR", "",
         ["conversation", "branch", "lines", "link"]],
        ["act-row", [["act-name", ["cli"]], ["act-tok", ["2k"]], ["act-facts", ["1", " session"]]],
         "/work/tools/cli, 2k tokens, 1 session", "", ["conversation"]],
        ["act-row", [["act-name", ["site"]], ["act-tok", ["900"]], ["act-facts", ["1", " session", "0", " commits"]]],
         "/work/site, 900 tokens, 1 session, 0 commits", "", ["conversation", "branch"]],
    ]


def test_a_picked_days_rows_say_that_days_sessions_commits_lines_and_pull_requests():
    """A day's sessions are its conversations and rollouts; a day the app has a count for but made no
    commit on says 0, and an edit that only added says it removed none."""
    picked = [run(ROWS, state(report=FACTS, day=date)) for date in ("2026-11-05", "2026-11-04")]
    assert [[row[1][2][1] for row in rows] for rows in picked] == [
        [["3", " sessions", "1", " commit", "+1.2k", " ", "\u2212340", "1", " PR"]],
        [["1", " session"], ["1", " session", "0", " commits"], ["1", " session", "0", " commits", "+1", " ", "\u22120", "1", " PR"]],
    ]
    assert picked[1][2][2] == "/work/shop/app, 600 tokens, 1 session, 0 commits, 1 line added and 0 removed, 1 PR"


def test_the_tokens_toggle_counts_cache_reads_in_every_figure_and_saves_the_choice():
    """With cache reads Thursday is 93B and 41B of Claude's and Codex's whole 800M, and the week 198B; a
    click on the half in force changes nothing."""
    shown = run("""
let panel = activityPanel();
paintBudget = () => { painted++; panel = activityPanel(); };
const top = panel.children[0].children[0];
const before = [top.children.map(c => c.className), toggleOf(panel).attrs, lines(panel), halves(panel)];
toggleOf(panel).children[0]._on.click();
const idle = [pushed.length, painted];
toggleOf(panel).children[1]._on.click();
const after = [lines(panel), halves(panel), pushed.slice(), painted, SETTINGS];
toggleOf(panel).children[0]._on.click();
console.log(JSON.stringify([before, idle, after, [lines(panel)[0], halves(panel), pushed]]));
""", state())
    uncached = [["Uncached", "true"], ["+ cache", "false"]]
    assert shown == [
        [["act-head", "act-cache"], {"role": "group", "aria-label": "Tokens"}, [
            "7 days · 1.3k prompts · 7.5B tokens", ["Claude ", "6B", "Codex ", "1.5B"],
            ["0", "0", "1B", "0", "0", "2B", "4.5B"], ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Thu"],
            ["app", "4.5B", "3", " sessions"], ["cli", "2B", "1", " session"], ["site", "1B", "2", " sessions"]],
         uncached],
        [0, 0],
        [["7 days · 1.3k prompts · 198B tokens", ["Claude ", "196B", "Codex ", "2.4B"],
          ["0", "0", "1.6B", "0", "0", "62B", "135B"], ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Thu"],
          ["app", "135B", "3", " sessions"], ["cli", "62B", "1", " session"], ["site", "1.6B", "2", " sessions"]],
         [["Uncached", "false"], ["+ cache", "true"]], [{"activity_cache": True}], 1, {"activity_cache": True}],
        ["7 days · 1.3k prompts · 7.5B tokens", uncached, [{"activity_cache": True}, {"activity_cache": False}]],
    ]


def test_with_cache_reads_counted_a_project_whose_week_is_cache_reads_alone_gets_its_row():
    report = _report(("/work/app", 100))
    report["days"][0]["claude"].append(claude("/work/cached", 1, cache_read=5000))
    shown = [run(f"SETTINGS = {{activity_cache: {flag}}};" + SHOW, state(report=report)) for flag in ("false", "true")]
    assert [lines[3:] for lines in shown] == [
        [["app", "100", "1", " session"]],
        [["cached", "5k", "1", " session"], ["app", "100", "1", " session"]]]


def test_nothing_in_the_tab_has_a_hover_tooltip():
    unread = dict(WEEK, unread=[{"path": "/logs/a.jsonl", "error": "line 4 cannot be read"}])
    assert run("console.log(JSON.stringify(every(activityPanel()).filter(n => n.title).map(n => n.className)));",
               state(report=unread)) == []


def test_an_empty_week_names_the_log_folders_and_keeps_any_uncounted_log_below_it():
    empty = {"generated_at": 1, "conversations": [],
             "unread": [{"path": "/logs/a.jsonl", "error": "line 4 cannot be read"}],
             "days": [day(d["date"]) for d in WEEK["days"]]}
    empty["days"][0]["claude"].append(claude("/work/cached", 0, cache_read=5000))
    empty["days"][0]["codex"].append(codex("/work/cached", 0, 300, cached_input=300))
    shown = run("""
const list = activityPanel().children[0];
console.log(JSON.stringify([list.children.map(n => [n.className, text(n)]),
  every(list).filter(n => n.tag === "code").map(text)]));
""", state(report=empty))
    assert shown == [[
        ["fold-note", "No prompts or tokens in ~/.claude/projects or ~/.codex/sessions over the last 7 days."],
        ["acct-status past-error", "1 log not counted in full"]], ["~/.claude/projects", "~/.codex/sessions"]]


def _projects(n):
    return {"generated_at": 1, "conversations": [], "unread": [],
            "days": [day("2026-11-05", [claude(f"/work/p{i:02}", 1, output=100 - i) for i in range(n)])]}


def test_ten_projects_show_and_the_rest_are_one_quiet_line_with_their_tokens():
    shown = run(SHOW, state(report=_projects(12)))
    assert [line[0] for line in shown[3:]] == [f"p{i:02}" for i in range(10)] + ["+2 more projects"]
    assert shown[-1] == ["+2 more projects", "179"]
    assert run(SHOW, state(report=_projects(11)))[-1] == ["+1 more project", "90"]
    assert run(SHOW, state(report=_projects(10)))[-1] == ["p09", "91", "1", " session"]


def test_a_row_whose_log_names_no_directory_says_so_and_one_run_at_the_root_is_called_by_it():
    nowhere = {"generated_at": 1, "conversations": [], "unread": [],
               "days": [day("2026-11-05", [claude(None, 3, output=40), claude("/", 1, output=9)])]}
    shown = run("""
console.log(JSON.stringify(rowsOf(activityPanel()).map(row => [words(row), row.attrs["aria-label"], row.title])));
""", state(report=nowhere))
    assert shown == [[["(no directory)", "40", "1", " session"], "no directory in the log, 40 tokens, 1 session", ""],
                     [["/", "9", "1", " session"], "/, 9 tokens, 1 session", ""]]


def test_logs_the_report_could_not_read_in_full_are_counted_by_file_with_each_reason_said_to_a_screen_reader():
    unread = dict(WEEK, unread=[{"path": "/logs/a.jsonl", "error": "line 4 cannot be read"},
                                {"path": "/logs/a.jsonl", "error": "its token totals fell at line 9"},
                                {"path": "/logs/b", "error": "[Errno 13] Permission denied"}])
    shown = run("""
const last = activityPanel().children[0].children.at(-1);
console.log(JSON.stringify([words(last), last.className, last.attrs["aria-label"], last.title]));
""", state(report=unread))
    assert shown == [["2 logs not counted in full"], "acct-status past-error",
                     "/logs/a.jsonl: line 4 cannot be read\n/logs/a.jsonl: its token totals fell at line 9\n"
                     "/logs/b: [Errno 13] Permission denied", ""]


def test_the_tab_says_when_it_could_not_read():
    assert run(SHOW, state(report=None, error="days must be a whole number")) == [["days must be a whole number"]]


def test_the_first_read_reserves_the_head_split_week_and_three_project_rows_without_inventing_figures():
    for now, weekdays in [("2026-10-26T00:30:00Z", ["Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Mon"]),
                          ("2026-11-01T22:30:00Z", ["Tue", "Wed", "Thu", "Fri", "Sat", "Sun", "Mon"])]:
        shown = run("""
process.env.TZ = "Europe/Bucharest";
Date.now = () => Date.parse(NOW);
const asked = [];
function fetch(url) { asked.push(url); return new Promise(() => {}); }
readActivity();
const placeholder = activityPanel().children[0].children[0];
const parts = placeholder?.children ?? [];
console.log(JSON.stringify([asked, activityReads, placeholder?.attrs,
  parts.map(n => [n.className, n.children.length]),
  parts.find(n => n.className === "act-days")?.children.map(text),
  parts.find(n => n.className === "act-rows")?.children.map(n => n.children.map(c => c.className)),
  placeholder ? every(placeholder).filter(n => Object.keys(n.dataset).length || n._on || /zero|today|marks|spark/.test(n.className)).length : null,
  placeholder ? text(placeholder) : null]));
""", state(report=None) + f"const NOW = {json.dumps(now)};")
        assert shown == [["/activity?days=7&token=t"], 1, {"aria-hidden": "true"},
                         [["u-head", 1], ["act-split", 1], ["act-week", 7], ["act-nums", 7], ["act-days", 7],
                          ["act-rows", 3]], weekdays, [["name", "tok"]] * 3, 0, "".join(weekdays)]


FETCH = """
const asked = [];
function fetch(url) {
  asked.push(url);
  if (ANSWER === "offline") return Promise.reject(new Error("offline"));
  return Promise.resolve({ok: ANSWER.status === 200, status: ANSWER.status, json: async () => ANSWER.body});
}
const settle = then => setImmediate(() => setImmediate(then));
"""


def test_a_read_keeps_what_the_daemon_answers_and_paints_it():
    shown = run(FETCH + "readActivity(); settle(() => console.log(JSON.stringify([asked, activityReads, activityReport, painted])));",
                state(report=None) + "const ANSWER = {status: 200, body: {days: [], unread: []}};")
    assert shown == [["/activity?days=7&token=t"], 0, {"days": [], "unread": []}, 1]


def test_a_read_the_daemon_refuses_or_that_never_arrives_says_why():
    refused = run(FETCH + "readActivity(); settle(() => console.log(JSON.stringify([activityError, activityReport])));",
                  state(report=None) + 'const ANSWER = {status: 400, body: {error: "days must be a whole number"}};')
    silent = run(FETCH + "readActivity(); settle(() => console.log(JSON.stringify(activityError)));",
                 state(report=None) + "const ANSWER = {status: 502, body: {}};")
    offline = run(FETCH + "readActivity(); settle(() => console.log(JSON.stringify(activityError)));",
                  state(report=None) + 'const ANSWER = "offline";')
    assert (refused, silent, offline) == (["days must be a whole number", None], "read failed (502)",
                                          "Error: offline")


def test_a_picked_day_is_the_head_its_projects_alone_by_its_tokens_and_its_bars_marked_in_place_of_todays():
    shown = run("""
const list = activityPanel().children[0];
const week = list.children.find(c => c.className === "act-week");
const marked = cls => list.children.find(c => c.className === cls).children.map(s => s.className);
const rows = list.children.find(c => c.attrs.role === "list").children;
console.log(JSON.stringify([lines(activityPanel()), bars(week), marked("act-nums"), marked("act-days"),
                            rows.map(row => row.children.map(c => [c.className, words(c)]))]));
""", state(day="2026-11-04"))
    hair = ["zero", None]
    assert shown == [
        ["Wed, Nov 4 · 400 prompts · 2B tokens",
         ["0", "0", "1B", "0", "0", "2B", "4.5B"], ["Fri", "Sat", "Sun", "Mon", "Tue", "Wed", "Thu"],
         ["cli", "2B", "1", " session"]],
        [hair, hair, ["", "22"], hair, hair, ["sel", "44"], ["", "100"]],
        ["", "", "", "", "", "sel", ""],
        ["", "", "", "", "", "sel", ""],
        [[["act-name", ["cli"]], ["act-tok", ["2B"]], ["act-facts", ["1", " session"]]]],
    ]


def test_an_empty_picked_day_names_the_weekday_and_returns_to_the_week_without_reading():
    shown = run("""
let reads = 0;
function fetch() { reads++; throw new Error("unexpected read"); }
let panel = activityPanel();
// Where the focus goes after Show the week is the History fold's tab: test_page_history_fold checks it.
document.querySelector = () => ({focus() {}});
paintBudget = () => { painted++; panel = activityPanel(); };
const list = panel.children[0];
const note = list.children.find(n => n.className === "fold-note");
const button = note?.children.find(n => n.tag === "button");
const before = [text(list.children[0].children[0]), list.children.indexOf(note), note ? text(note) : null,
                button ? [button.tag, button.type, button.className] : null];
button._on.click();
console.log(JSON.stringify([before, activityDay, painted, reads, lines(panel)[0]]));
""", state(day="2026-11-03"))
    assert shown == [["Tue, Nov 3 · 0 prompts · 0 tokens", 4, "Nothing on Tuesday · Show the week",
                      ["button", "button", "fold-act"]], None, 1, 0, "7 days · 1.3k prompts · 7.5B tokens"]
    for prompts, tokens, head in [(1, 0, "Tue, Nov 3 · 1 prompt · 0 tokens"),
                                 (0, 1, "Tue, Nov 3 · 0 prompts · 1 token")]:
        report = dict(WEEK, days=[day("2026-11-03", [claude("/work/app", prompts, output=tokens)])])
        assert run("""
const list = activityPanel().children[0];
console.log(JSON.stringify([text(list.children[0].children[0]), list.children.filter(n => n.className === "fold-note").map(text)]));
""", state(report=report, day="2026-11-03")) == [head, []]


def test_a_picked_day_with_more_projects_than_show_folds_the_rest_as_the_week_does():
    many = _projects(12)
    many["days"][0]["claude"].append(claude("/work/alone", 1, output=5))
    assert run(SHOW, state(report=many, day=many["days"][0]["date"]))[-1] == ["+3 more projects", "184"]


def test_a_click_on_a_days_bar_number_or_name_picks_it_a_second_click_lets_it_go_and_each_repaints():
    assert run("""
const column = cls => activityPanel().children[0].children.find(c => c.className === cls).children[5];
const picks = [];
for (const cls of ["act-week", "act-nums", "act-days"]) {
  column(cls)._on.click();
  picks.push([activityDay, painted]);
  column(cls)._on.click();
  picks.push([activityDay, painted]);
}
console.log(JSON.stringify(picks));
""", state()) == [["2026-11-04", 1], [None, 2], ["2026-11-04", 3], [None, 4], ["2026-11-04", 5], [None, 6]]


def test_a_picked_day_that_the_next_report_no_longer_holds_reads_as_the_week():
    assert run(SHOW, state(day="2026-10-20"))[0] == "7 days · 1.3k prompts · 7.5B tokens"


def _report(*rows):
    """One day's report of Claude rows, each (project, tokens), or with a third item True for a Codex row."""
    return {"generated_at": 1, "conversations": [], "unread": [], "days": [day(
        "2026-11-05", [claude(row[0], 1, output=row[1]) for row in rows if len(row) == 2],
        [codex(row[0], 1, row[1]) for row in rows if len(row) == 3])]}


SPLIT = """
const split = panel => panel.children[0].children.filter(c => c.className === "act-split").map(line => {
  const bar = line.children[1];
  return [words(line), bar.attrs.role, bar.attrs["aria-label"], bars(bar)];
});
"""


def test_a_span_both_providers_worked_in_is_split_between_them_the_larger_from_the_left_each_named_at_its_end():
    shown = run(SPLIT + "console.log(JSON.stringify(split(activityPanel())));",
                state(report=_report(("/work/app", 100), ("/work/app", 300, True))))
    assert shown == [[["Codex ", "300", "Claude ", "100"], "img", "Codex 300 tokens, Claude 100 tokens",
                      [["by-codex", "75"], ["by-claude", "25"]]]]


def test_a_picked_day_is_split_by_its_own_tokens_and_a_span_only_one_provider_worked_in_has_no_split():
    shown = run(SPLIT + """
const picked = date => { activityDay = date; return split(activityPanel()).map(line => line[0]); };
console.log(JSON.stringify(["2026-11-05", "2026-11-04", "2026-11-01"].map(picked)));
""", state())
    assert shown == [[["Claude ", "4B", "Codex ", "500M"]], [], []]


def test_a_project_is_its_folders_name_and_two_whose_names_match_case_aside_get_the_parents_that_tell_them_apart():
    shown = run("console.log(JSON.stringify(rowsOf(activityPanel()).map(named)));", state(report=_report(
        ("/work/kiln/repo", 500), ("/work/moss/repo", 400), ("/u/.claude-sessions/ocean", 300),
        ("/u/.claude-sessions/ocean/Ocean", 200), ("/work/tools/cli", 100))))
    assert shown == [
        [["act-lead", "kiln/"], ["act-base", "repo"]],
        [["act-lead", "moss/"], ["act-base", "repo"]],
        [["act-lead", ".claude-sessions/"], ["act-base", "ocean"]],
        [["act-lead", "ocean/"], ["act-base", "Ocean"]],
        [["act-base", "cli"]],
    ]


def test_three_names_that_match_take_as_many_parents_as_tell_each_from_every_other():
    shown = run("console.log(JSON.stringify(rowsOf(activityPanel()).map(named)));", state(report=_report(
        ("/a/ash/apps/web", 300), ("/b/clay/apps/web", 200), ("/c/web", 100))))
    assert shown == [
        [["act-lead", "ash/apps/"], ["act-base", "web"]],
        [["act-lead", "clay/apps/"], ["act-base", "web"]],
        [["act-lead", "c/"], ["act-base", "web"]],
    ]


def test_a_name_that_matches_only_a_project_off_the_rows_still_takes_its_parents():
    report = _report(("/work/kiln/repo", 1000), *((f"/work/p{i:02}", 100 - i) for i in range(10)),
                     ("/work/moss/repo", 1))
    shown = run("console.log(JSON.stringify([named(rowsOf(activityPanel())[0]), lines(activityPanel()).at(-1)]));",
                state(report=report))
    assert shown == [[["act-lead", "kiln/"], ["act-base", "repo"]], ["+2 more projects", "92"]]


def test_a_picked_day_keeps_the_names_the_week_gives_its_projects():
    report = {"generated_at": 1, "conversations": [], "unread": [], "days": [
        day("2026-11-05", [claude("/work/kiln/repo", 1, output=50)]),
        day("2026-11-04", [claude("/work/moss/repo", 1, output=70)])]}
    shown = run("""
const week = rowsOf(activityPanel()).map(named);
activityDay = "2026-11-05";
console.log(JSON.stringify([week, rowsOf(activityPanel()).map(named)]));
""", state(report=report))
    assert shown == [[[["act-lead", "moss/"], ["act-base", "repo"]], [["act-lead", "kiln/"], ["act-base", "repo"]]],
                     [[["act-lead", "kiln/"], ["act-base", "repo"]]]]


def test_a_cs_variant_follows_the_name_and_a_scratch_dir_never_makes_a_name_match():
    report = _report(("/u/.claude-sessions/tundra@clean", 600), ("/u/.claude-sessions/tundra", 500),
                     ("/x/one/app@remote", 400), ("/x/two/app@remote", 300), ("/work/kiln/repo", 200))
    report["days"][0]["claude"].append(claude("/tmp/e2e/repo", 1, output=900, scratch=True))
    shown = run("console.log(JSON.stringify(rowsOf(activityPanel()).map(named)));", state(report=report))
    assert shown == [
        [["act-base", "tundra"], ["act-variant", "@clean"]],
        [["act-base", "tundra"]],
        [["act-lead", "one/"], ["act-base", "app"], ["act-variant", "@remote"]],
        [["act-lead", "two/"], ["act-base", "app"], ["act-variant", "@remote"]],
        [["act-base", "repo"]],
    ]


def test_scratch_dirs_get_no_row_but_one_dim_line_with_their_tokens_and_the_head_still_counts_them():
    """Eleven projects and two scratch dirs: ten rows, one more project of 90 tokens, and the scratch
    dirs' 7 and 5 as 12; the head's 1.1k is all 1057 of them."""
    report = _report(*((f"/work/p{i:02}", 100 - i) for i in range(11)))
    report["days"][0]["claude"].append(claude("/tmp/e2e", 1, output=7, scratch=True))
    report["days"][0]["codex"].append(codex("/private/var/folders/jw/x1/T/probe", 1, 5, scratch=True))
    shown = run("""
const panel = activityPanel();
const rests = panel.children[0].children.filter(c => c.className === "act-rest");
const paths = rowsOf(panel).map(row => row.attrs["aria-label"].split(",")[0]);
console.log(JSON.stringify([lines(panel), rests.length, paths]));
""", state(report=report))
    assert shown == [
        ["1 day · 13 prompts · 1.1k tokens", ["Claude ", "1.1k", "Codex ", "5"],
         ["1.1k"], ["Thu"],
         *([f"p{i:02}", str(100 - i), "1", " session"] for i in range(10)), ["+1 more project", "90"], ["2 scratch dirs", "12"]],
        2, [f"/work/p{i:02}" for i in range(10)]]


def test_one_scratch_dir_alone_is_said_in_the_singular_under_no_rows():
    report = _report()
    report["days"][0]["claude"].append(claude("/tmp", 1, output=7, scratch=True))
    assert run(SHOW, state(report=report)) == [
        "1 day · 1 prompt · 7 tokens", ["7"], ["Thu"], ["1 scratch dir", "7"]]


def test_naming_a_weeks_projects_takes_little_cpu_since_the_open_fold_draws_again_on_every_frame():
    """Three thousand projects, each of a thousand names three times over: two under parents
    that share their last part and one that does not. Naming them all takes well under the
    100 ms of CPU a frame could spare, and names them as the clash rule says."""
    shown = run("""
const paths = [];
for (let i = 0; i < 1000; i++) paths.push(`/a${i}/x/name${i}`, `/b${i}/x/name${i}`, `/c/name${i}`);
activityNames(paths);
const began = process.cpuUsage();
const names = activityNames(paths);
const spent = process.cpuUsage(began);
const ms = (spent.user + spent.system) / 1000;
console.log(JSON.stringify([ms < 100 || ms, names.size, ["/a7/x/name7", "/b7/x/name7", "/c/name7"].map(p => names.get(p))]));
""")
    assert shown == [True, 3001, [{"parents": "a7/x/", "name": "name7"}, {"parents": "b7/x/", "name": "name7"},
                                  {"parents": "c/", "name": "name7"}]]


def test_a_project_whose_week_is_cache_reads_alone_is_left_out_as_a_picked_day_leaves_it_out():
    """Eleven projects with tokens, one whose week is Claude cache reads alone, a Codex one whose
    total is all cached input, and two scratch dirs, one of them cache reads alone. The empty
    ones get no row, no place in +N more or the scratch line, and tell no name apart; their
    prompts still count in the head: 15 prompts, and 1000, 955 and 7 tokens."""
    report = _report(("/work/moss/repo", 1000), *((f"/work/p{i:02}", 100 - i) for i in range(10)))
    report["days"][0]["claude"] += [claude("/work/cached", 1, cache_read=5000),
                                    claude("/tmp/run", 1, output=7, scratch=True),
                                    claude("/tmp/cached", 1, cache_read=900, scratch=True)]
    report["days"][0]["codex"].append(codex("/work/kiln/repo", 1, 300, cached_input=300))
    shown = run("""
const panel = activityPanel();
console.log(JSON.stringify([lines(panel), named(rowsOf(panel)[0])]));
""", state(report=report))
    assert shown == [
        ["1 day · 15 prompts · 2k tokens", ["2k"], ["Thu"], ["repo", "1k", "1", " session"],
         *([f"p{i:02}", str(100 - i), "1", " session"] for i in range(9)), ["+1 more project", "91"], ["1 scratch dir", "7"]],
        [["act-base", "repo"]]]
