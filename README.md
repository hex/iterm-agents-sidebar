<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/banner.svg" width="100%" alt="An iTerm2 window with the Agents panel docked on the right, Card anatomy Name first and Provider badge Tag by the name: the search field and its state chips, then one card per session, each with a Working, Waiting or Idle pill, a server a session runs as a port pill in its language's tint at the end of its card's report line, the one waiting on a question turning amber, a terminal running a command under Sessions, and under the cards the History fold, then Accounts, the taskmaster's hood and the release">

# Agents sidebar

A tool for the iTerm2 Toolbelt that lists every terminal session in every
window and tab, with the Claude Code, Codex and omp ones at the top, each showing what it's doing and whether it needs you. Click a row to focus that session.

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/get.sh | bash
```

That clones the repository to `~/.local/share/agents-sidebar/src` and runs
`install.sh` there. The bar at the foot names the release you run and, once
a newer one is out, offers it with an Update button. Running the same line
again on an installed machine stops with a pointer to that button. Or clone it anywhere yourself and run `./install.sh`: the
clone is the install, so leave it in place; the Update button updates it too.

It needs iTerm2 with its Python 3.10 runtime, which iTerm2 offers to download
the first time the script runs, and `git` and `python3` on your `PATH`, which
the Xcode Command Line Tools (`xcode-select --install`) provide. The panel
itself is one iTerm2 Basic script on iTerm2's Python module and the standard
library: no pip, no virtualenv. Mobile access needs an Apple silicon Mac, and
notifications need `swiftc`.

The install also sets up the phone gateway, the process behind Mobile access.
It's a LaunchAgent (`~/Library/LaunchAgents/com.hexul.agents-sidebar.gateway.plist`),
so launchd keeps it running from login on, and it opens no port until you turn
Mobile access on. No install flag skips it. The iPhone and iPad app that
Mobile access serves is not available yet.

It runs on its own Python. The first install downloads CPython 3.12 from
python-build-standalone's GitHub releases (about 25 MB, 73 MB unpacked),
checks it against the sha256 in `gateway-runtime.pin` and keeps it under
`~/.local/share/agents-sidebar/python`, so later installs don't download it
again. The gateway runs from a copy of its modules under
`~/.local/share/agents-sidebar/gateway`, so a pull never touches a running
gateway's files. When the copy changes, the gateway restarts on the new one the
next time the panel starts, or within 30 seconds when no panel is running. An
install also restarts a gateway with nothing listening on its socket, such as
one that could not start before a repair, and says so when it still does not
answer.

Only Apple silicon Macs get the gateway, Rosetta shells included. On an Intel
Mac the install skips it with a line saying so, and Mobile access has no gateway to reach.

The download and its check run before the install writes anything else. If
either fails, the install stops with the reason and changes nothing you had
installed, running gateway included. If launchd won't start the new
gateway, the install puts the previous one back and fails with launchd's
reason.

The install starts the daemon when iTerm2 is running. If a daemon already
runs, it leaves it alone and prints the path to `restart-daemon.sh`.
If iTerm2 isn't running,
open it and choose Scripts > AutoLaunch > `agents_sidebar` to start the panel.
A launch failure prints iTerm2's error and leaves the install in place.
View > Toolbelt > Agents opens the panel.

The install also points `statusLine.command` in `~/.claude/settings.json` at
`plugin/statusline-bridge.sh`, because that payload is the only place Claude
Code says how full the context is; the bridge publishes it and then renders
the statusline you had, so your line stays. The install backs the file up first.
If that command exits 127, the bridge shows `status line: <command or script> not found`
instead of keeping stale text. Other failures keep the last rendered line.
Without it, cards show no context %, model or effort, and the details card no cost,
limits or cache. Whenever `settings.json` lacks the bridge (installed with
`--no-statusline`, or replaced by another tool), the foot of the panel says so
and offers Install, which does the same step, or Not now; Settings > Rows >
Show the foot's offers again brings dismissed offers back.

If Codex CLI is on the machine, the install also adds the state hook to
`~/.codex/hooks.json`, keeping whatever other tools put there, and names a
writable directory in `~/.codex/config.toml`; Codex asks once to trust the
hook. It also registers the `agents-sidebar` MCP server with `codex mcp add`.
A Codex session reports its task line through that server's two tools, so no
command needs approving. If `codex` is not on your `PATH`, the install warns
and Codex sessions report through `task.py` commands instead. Without
Codex, nothing of that happens.

If omp is on the machine (on your `PATH`, or `~/.omp/agent` exists), the install
also writes `agents-sidebar.ts` into omp's extensions directory, so omp
sessions report their turns through the same hook. It never replaces a file
of that name it did not write.

```sh
./install.sh --no-statusline   # leave settings.json alone; cards show no context figure
./install.sh --no-codex        # leave Codex's files alone
./install.sh --codex           # install even when Codex is missing, creating ~/.codex
./install.sh --no-omp          # leave omp's directory alone
./install.sh --omp             # insist: fail if omp is not there or its extension cannot be written
```

Through the one-liner, a flag goes after `bash -s --`. See
[docs/integrations.md](docs/integrations.md) for the detail and how to undo
any of it. Run `agents-sidebar uninstall`, or choose **Uninstall the panel…**
at the bottom of Settings and confirm. Both stop the phone gateway and remove
its LaunchAgent, Python, copies and link folder and the photos phones sent,
then the script, the hook,
our entries from Codex's hooks, the `agents-sidebar` MCP server from Codex's config, the omp extension,
the notifier, `agents-push`, the `agents-sidebar` command, an `apiKeyHelper` the panel once put
in `~/.claude/settings.json` (another tool's stays, and uninstall says so), and the
panel's settings, state and account store with the Keychain items
behind it, the account logins and any saved API keys, by default. To keep saved logins, turn on **Keep my account logins**
in the confirmation, or run `agents-sidebar uninstall --keep-accounts`.
This keeps `~/.config/agents-sidebar/accounts.json` and its Keychain items;
the other panel data still goes. With or without it, uninstall deletes the
pairing records, this Mac's pairing key and the copies of your Apple push keys, so every device pairs again after
a reinstall. The exception is a gateway still loaded 10 seconds after
uninstall stops it: uninstall then leaves its LaunchAgent, Python, copies,
link folder and log, `agents-push`, the photos, the pairing records and the keys for another
uninstall, names most of them on its `gateway` line and exits with status 1. It leaves the checkout, the `.before-agents-sidebar` and
`.before-tab-status` backups and
the writable directory line in `~/.codex/config.toml`. The command prints a
quoted command to delete the checkout. Settings shows the uninstall log's path,
in `$TMPDIR`.
Uninstall restores your saved statusline unless its absolute script path is
missing; then it removes `statusLine` and warns with that path. You can also
run `./uninstall.sh` from the checkout, with `--keep-accounts` to keep logins.

Uninstall deletes the taskmaster's record, `taskmaster.jsonl`, and leaves its
snapshots, since they sit in your projects' own repositories. In each of those,
the first command lists them and the second deletes them:

```sh
git for-each-ref refs/agents-sidebar/taskmaster
git for-each-ref --format='delete %(refname)' refs/agents-sidebar/taskmaster | git update-ref --stdin
```

The record names each repository, as `root` under `snapshot`, so read it before
you uninstall if you want them gone. Git drops the files themselves later, when
it next clears out what nothing points at.

Notifications need `swiftc`, from the Xcode Command Line Tools
(`xcode-select --install`). Without it the panel works as usual and posts
nothing. With it, `install.sh` builds
`~/.local/share/agents-sidebar/Agents.app`, macOS asks once to allow its
notifications, and the app gets its own entry in System Settings where you set
its sound and banner style. It also builds
`~/.local/share/agents-sidebar/agents-push`, which sends a waiting question or a
finished turn to your phone once you [set that up](docs/usage.md#answering-from-a-notification).

## Using it

| Key | What it does |
| --- | --- |
| Down | Move to the next session |
| Up | Move to the previous session |
| Enter or Space | Focus the selected session |
| Cmd+Enter or Ctrl+Enter | Send a newline, to unblock an agent sitting at a prompt |

Click an empty part of the panel first to give it keyboard focus. Arrow keys
only; iTerm2 keeps the other combinations for itself. A redraw or a scroll
of the panel does not move the keyboard into it. A card that moves while the panel has the
keyboard keeps the focus. One that moves while you type in a pane, as when a
question lifts it to the top, leaves the keyboard with the pane. The exception
is a question that lands in the moment right after you switch to the pane,
before the panel learns it lost the keyboard: that one can still take it.

The search field above the cards keeps only the sessions whose name, terminal
title, folder, branch, model or task line holds every word you type. Its chips
show only the cards that need you, or only the working, idle or exited ones,
each with its count; a finish you have not seen counts only under All. Escape empties the field. See [Searching](docs/usage.md#searching).

A card that starts waiting on you, or asks something new while it waits, scrolls into
view when it sits out of sight; so does a card whose row under "Waiting on you" you click.

### What a card says

<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/card-states.svg" width="100%" alt="Five cards, Card anatomy Task first and Provider badge Group by provider, three naming their session on the first line over a task title and two with the name as the title, each wearing its agent's mark on the model: one amber with a Waiting for you pill, its question and a button per answer, one at work with a Working pill, its task as the title, how long since it reported and a bar with the percent, one grey with an Idle pill, one washed green with a Done badge and a full bar, and one at work for 25 minutes with a warm Long pill">

| State | How it looks |
| --- | --- |
| Waiting on you | The whole card amber, with a `Waiting for you` pill (`Waiting` under Name first) and what it asks: the question with a button per answer (a question that takes more than one answer gets a box per option and a Submit button), or the reason it gave, the tool and the first line of the command it wants to run, up to 200 characters, wrapped to three lines at most, with Yes and No. A token, key or password in a command shows as `***`, on the card and in its notice |
| Working | A green `Working` pill, the task as the title, and how long since it reported |
| Idle | A grey `Idle` pill, the title in grey |
| Finished while you looked elsewhere | The whole card washed green with a Done badge in place of Idle, lifted under any waiting card (By attention heads these cards Done, above Working and Idle), and the word Done as iTerm2's badge in its pane, until you look at that session |
| Working 20 minutes or more | A warm `Long 25m` pill, in case it has stalled |
| Exited | Faded, with an `Exited` pill and a Resume button: the agent's process died and the pane is back at its shell prompt |
| Unknown | A grey `No report` pill: a turn silent for five minutes with no command or tool running under it |

A conversation that is over and gone from the list is under **History** above the limits, on its Sessions tab: the last week's, with Resume in a new tab ([usage](docs/usage.md#sessions)).
What the agents did this week is on History's Activity tab: prompts and tokens a day, and the projects that used the most, from Claude Code's and Codex's own logs ([usage](docs/usage.md#activity)). History opens on the tab it showed last ([usage](docs/usage.md#history)).
A server a session runs shows on its card as a port pill, `:5173`, at the end of its report line, or of the line with its branch and model when the card reports nothing. The pill takes the colour of its server's language: violet for JavaScript (`node`, `bun` or `deno`), blue for Python, red for Ruby and grey for anything else. One grey `+N` pill stands for the rest. The pill opens each one's program, uptime and address, with Open and Stop ([usage](docs/usage.md#ports)).
In the list the pill opens, an amber globe marks an address the network can reach. A card waiting on you hides its pill while it shows its answers or Yes and No, and the pill comes back once you answer. Under about 300 px, Open and Stop show only their icons.

<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/card-anatomy.svg" width="100%" alt="A card, Card anatomy Task first and Provider badge Icon in the corner, with its session's name, agent mark, Working pill, task title, report age, branch, model, a busy teammate, context and CPU. A progress bar shows the reported percent and current activity, with a port it listens on at that line's end. Then a teammate, running and finished subagents, a Codex job, the task list, scheduled prompts and background shells. Lines join each part to its explanation.">

Card anatomy in Settings > Look offers Task first, with the session's name
over its task title (its folder after the name when the two differ), the state
pill and the update age, or Name first; new installs use Task first, while
saved settings keep Name first until changed.

Serenity, in Settings > Look, leaves the branch and the subagent, task,
scheduled-prompt and shell lists off the card at full width, and Details shows
them instead. A compact Serenity card has the usual compact Details.

With Name first, an agent reports its own task under the name: a title, then
`Reading code · 40s`, then ticks for how far it says it has got. The
percentage is the model's estimate, not a measurement, so a report older than
five minutes puts `Last:` before what it said with its age, and a finished
one reads `Complete`. The ticks show only while the session works on a fresh
report. A session at rest whose last words were `Waiting for you` says so in
the warning colour: no prompt is open, so the card stays Idle, but the next
move is yours. The compact card draws no activity line on an idle card, so
there the words do not show.

The line below carries the branch, shortened from its front so the last part
stays readable, the model with its effort letter (`[l]`,
`[m]`, `[h]`, `[xh]`, `[mx]`), the context percentage, a `CPU` or `Mem`
chip when the session's process tree is using a lot of the machine, and a
`Disk` chip when its folders took 5 GB or more in the last 24 hours. When the
line runs out of room, the branch goes first. Beside the context percentage or
one of those chips, the model and its effort letter go next, and Details keeps
both. While a chip shows, the details card adds a `CPU`,
`Memory` or `Disk` row with the figure and the program, folder or file behind
most of it. A click on `Disk` lists what took the space, each with its path,
its size and a button that shows it in Finder. When the Mac itself runs low on
disk space, the panel's foot says how much is free and which sessions wrote the
most: see [Disk space](docs/usage.md#disk-space). Details in a Claude card's right-click
menu opens a card with the session's colour, name, state and model, its
gauges, chips for effort, thinking, fast mode and `past 200k`, and one row of
counts: Up, Agents, Scheduled when it has any, Cost and Lines. Every row says on hover what its figure
means (Lines gives the exact counts past 1,000). It also offers Context breakdown, `/context` for that session
drawn as a bar ([usage](docs/usage.md#what-fills-the-context)). Details on a
Codex or omp card names the model and effort when the agent reports them. A Codex
card wears the OpenAI mark instead of the Claude one, and has no teammates and
no background-shell line. Codex opens its session at your first prompt, so
until then its card shows the name, the branch and a `Codex` mark, and no
state. Once Codex titles the conversation, the title its status line shows
sits under the card's name, in place of the title of any task it reports.
A Claude card whose session has Remote Control on shows a small grey
broadcast glyph after its name ([usage](docs/usage.md#remote-control)).
In a narrow panel, or at a large text size, an agent card shows its name
and its state, and the foot is one line ([usage](docs/usage.md#a-narrow-panel)).
The panel takes the background colour of the pane in front and draws its cards
in shades of it, light or dark as that colour is ([usage](docs/usage.md#the-terminals-background)).
Each agent's tab says the same under its title: `working`, `needs you` with
the question, `done`, or `idle`, in the panel's colours ([usage](docs/usage.md#the-status-under-a-tab)).
A cs session's tab takes a tint of the session's colour, 35% of it over the
pane's background, on by default. iTerm2 colours a tab from its active pane,
and a pane with a tab colour of its own keeps it
([usage](docs/usage.md#the-sessions-colour-on-its-tab)).

An omp session reports its state through the extension the install writes:
when a turn starts and ends, when an approval or a question waits on you, and
when the session ends. Without the extension the panel reads omp's tab title
instead: `π >` at your turn, `π !` while an approval or a question waits, and a
spinner while it works. Either way it takes the rest from omp's own
files under `~/.omp`: the model, the effort, the context figure and what the
session has cost. The name omp gave the session sits under the card's name, and
while omp works, what it says the running tool is for sits under that. Commands
omp sent to the background show as running commands do on a Claude Code card.
Subagents omp spawns with its `task` tool get a row each, under the name omp
gave them, with their model, context, spend, how long they have run and,
while they run, what their running tool is for. A finished one keeps its row
until your next prompt. The card has no task line. With the extension, a
waiting approval shows its tool and the start of its command, and a question
its text and options; you answer both in omp, so the card has no buttons for
them. From the title alone, a wait shows as blocked without its text, and
inside plain tmux the title never reaches iTerm2, so the row stays a plain
terminal. omp posts its own notifications, so the panel adds none for it.

Teammates nest inside the card, and while one of them is working the lead's
line carries the busy dots and a count, since a teammate runs in its own pane
and the lead's own badge stays about the lead. Running subagents get a row each, with the
model they reply with (until the first reply, the one they asked for) and how
long they have run. A subagent started by another
subagent sits one step in, under the one that started it. A Codex job started
through the codex plugin (a rescue or a review) gets a row too, with its phase.
A finished subagent keeps its row until your next prompt, and one still
running in the background stays through it. Past three of them,
they fold into one line ("30 finished") that opens on a click, and the ones
still running stay in sight.
A session's open tasks, the checklist it keeps
with TaskCreate or the open steps of a Codex plan, fold into one line
("27 open · 11 started · 40 done") that opens to the open items only.
Started tasks come first, each with a half-filled circle and what the session is doing on it; pending ones
follow with an empty ring. Codex plans have
no done count, so their head reads "6 tasks · 1 started".
Prompts a Claude session has scheduled with `/loop`, CronCreate or
ScheduleWakeup fold into the next line ("2 scheduled"), a row each with
when it runs: "every 10 min", "daily at 09:00", "once at 13:31". Claude Code
lists them when the session's turn ends, so a one-shot that has fired reads
"due" until then, and a resumed session can show its old list until its
first turn ends.
Background shells fold into
one line ("2 commands running") that opens on a click; a row shows a long
path by its last part, and clicking a shell shows the whole command with a
Copy button.

### Sessions on another machine

A pane that runs `ssh` or `et` (Eternal Terminal) to a machine with the hooks
installed gets a card for the Claude Code session there: its state, the host
it runs on, its folder, and a question you can answer from the card. Answer
a question whose options show previews in its pane, since picking there
takes Enter. A row
under the Accounts head then names each machine the panes reach, with its
agent count and whether a pane here holds its connection. Model, context,
tasks and replies wait for a later release. See
[docs/usage.md](docs/usage.md#sessions-on-another-machine).

### Answering from a banner

The banner can answer for you, so a session in another tab doesn't wait.

| On the banner | What it does |
| --- | --- |
| A click | Brings that session forward, tab and all. A hidden hotkey window gets its profile's hotkey first |
| A question's option button | Sends that option's number into the prompt, and Enter after it when the options show previews. A question that takes more than one answer gets no buttons and no Other |
| Other | Picks that option, then types your text. A question whose options show previews has no Other, so its banner has no reply field |
| Allow, on a permission gate | Answers Yes. It shows the command's first line and approves the whole command, so No stays in the terminal |
| Reply, on a finished turn | Your text becomes the session's next prompt. The panel types nothing if the session has closed or no agent runs in it, it has since started waiting on you, its agent has exited, another program is in front of its agent, its prompt is in vim `NORMAL` mode, it runs on another machine, its Claude Code prompt holds text you have not sent, an earlier prompt was cut off before its Enter and may still be in its box (refused once), or tmux would copy the keys to the other panes of its window (`synchronize-panes`) or the panel cannot read that option |

While a Claude Code prompt holds text you have not sent, an option button,
Other, Allow and Reply type nothing. The pane comes forward, and a banner
without buttons says why, unless you are looking at that session. Phone photos
alone in the prompt hold the buttons, Other and Allow too. A Reply goes in after
them when the session's plugin checks prompts.

### The taskmaster

While you're away, a question can hold a session up for hours. With the
taskmaster on, a Claude model looks at a Claude Code question that has waited
10 minutes, or as long as you set, and says whether you would take the option
the agent marked as recommended. When it's sure enough, the card lights that
option up in green for 0.7 seconds, then the panel picks it. It never picks another
one and never writes an answer of its own. Questions asked together get all their answers or none, and wait for you
once you've used their terminal. Set the wait to Instant and it answers at once, also
while you're at the Mac.

Pushes, releases, deletions, spending, credentials, messages in your name and
permission prompts stay with you. Its **Extra prompt** takes your own words, such as
"Prefer the smaller change. You may push feature branches.": a sentence that begins
with "You may" can allow one of these actions by its name, but never a permission prompt. Before each answer the panel saves the
project's files as a git commit, and the agent hears that the taskmaster
answered, not you. The card then says `Taskmaster answered 2`: click it for
each answer, the model's reason and **Go back**, which asks the agent to return
to where it stood and ask you again.

It starts off. The hooded monk beside the release number turns it on and off,
and so does Settings > Taskmaster. Right-click the monk for what it did in the
last 7 days: each question it answered or left to you, and why. While it's on, it
also sits on your list, on the card that asks or else on the first one, and turns its
face to the pointer.
A paired phone has the same switch, settings, list and **Go back**. See [docs/usage.md](docs/usage.md#taskmaster).

### Restoring closed windows

When iTerm2 quits or crashes with windows open, the panel offers them at its
next start, for example **6 sessions in 2 windows were open when iTerm2
closed**, with Restore and Dismiss. Restore opens each window again with its
tabs, splits, pane sizes and folders, and resumes each Claude Code, Codex or
cs session in its pane. Nothing opens without the click. See
[docs/usage.md](docs/usage.md#restoring-the-windows-iterm2-closed).

### Settings

<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/settings.svg" width="100%" alt="The settings drawer: Alerts, When a session waits for you, When one finishes, Taskmaster, Look, On a card, Rows, Experimental and Repository, then the Uninstall button. Every setting with its default and the note under it, On a card expanded, and greyed, the rows the defaults hide, the button that shows the foot's offers again among them">

The gear opens the drawer. On a card starts folded and remembers whether you
open it; the figure shows it expanded. Sound and notification options hide
while their switches in Alerts are off. Other indented settings hide while
the switch above them is off. The figure also draws, greyed, the options the
defaults hide, among them Show the foot's offers again, which shows only while
an offer stays dismissed.

| Card | Settings |
| --- | --- |
| Alerts | Play sounds, Volume, Show macOS notifications |
| When a session waits for you | Sound, Notification, Bring it forward; under it Go back once it resumes |
| When one finishes | Sound, Notification, Lift its card first, Green wash, Done as the pane's badge, Status under the tab title: see [The status under a tab](docs/usage.md#the-status-under-a-tab) |
| Taskmaster | Taskmaster, off until you turn it on; under it Model, How sure it must be, How long a question waits first, Extra prompt: see [Taskmaster](docs/usage.md#taskmaster) |
| Look | Card style, Card anatomy, Follow the terminal's background, Session colour on the tab, Text size, Shell names, Provider badge: see [Card style](docs/usage.md#card-style) and [The session's colour on its tab](docs/usage.md#the-sessions-colour-on-its-tab) |
| On a card | Branch, Task (under it What it is doing, How old the report is (Name first), Progress bar, Task list), Model, Subagents, Background shells (under it Start expanded) |
| Rows | Warn above, CPU heavy at, Memory heavy at, Disk heavy at, Low disk under, Order, Show the foot's offers again (while an offer stays dismissed) |
| Experimental | Link cards, Commit heatmap, Hand Codex Claude's memory index and Mobile access, each off until you turn it on; Project commands, Menu and card until you pick another place or Off: see [Linking two sessions](docs/usage.md#linking-two-sessions), [Commit heatmap](docs/usage.md#commit-heatmap), [Claude's memory index in Codex](docs/usage.md#claudes-memory-index-in-codex), [Mobile access](docs/usage.md#mobile-access) and [Project commands](docs/usage.md#project-commands) |
| Repository | Nothing to set: the GitHub repository the install updates from, and Release notes, each opening its page in your browser |

Some have limits the picture doesn't show:

| Setting | Range |
| --- | --- |
| How sure it must be, for a taskmaster answer | 60 to 95% |
| How long a question waits first, before the taskmaster looks at it | Instant, 5, 10, 15 or 30 minutes, 1 or 2 hours |
| Extra prompt, your own words for the taskmaster | 2,000 characters |
| Warn above, the context figure a row starts to show | 0 to 100% |
| CPU heavy at | 25 to 400%, of one core |
| Memory heavy at | 0.5 to 8 GB |
| Disk heavy at | 1 to 50 GB |
| Low disk under, the free space the foot starts to warn at | 10 to 200 GB |
| Text size | Minus and plus buttons over nine sizes, 0.8 to 1.6 times the size as designed |

<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/foot.svg" width="100%" alt="The panel's foot: two sessions waiting, one on a question and one on a Bash command, the History fold head, the Accounts head that folds it and the Auto-switch control with a chip naming the account it would switch to soon, the active account's 5-hour, weekly and Fable meters, the last switch, a second account with its Switch button, Codex's own limits, and the bar with the taskmaster switched on, the release, the Update button for a newer one, reload and the gear">

The foot lists the sessions waiting on you, oldest first, each with what it
asks: the question's header and text, or the tool and its command. While the Mac
runs low on disk space, the free space and the sessions that wrote the most come
next. Under them are the History fold, then your Claude account limits:
5-hour, weekly, and per-model weekly, with the time left
until each resets. The tick on a weekly bar marks where an even spend across
the week would be right now; a percentage turns warm 15 points past it, and the
row's hover says both figures. Store a login with **Add <your email>** and you can switch
between accounts from there. Auto-switch, off by default, spends first the
quota that resets soonest and leaves an account before a limit stops your
sessions. Only the limits of the models your sessions run, or ran in the last
ten minutes, decide when to leave an account, and a model
limit full on every account stops counting, since no switch frees it. Leaving an
account near its limit, Auto-switch judges the account it moves to on every
model used in the last two hours.
While Auto-switch is on, you have two or more accounts and a switch is near,
a chip reads the account's name and `soon`, or `near 100%` when every other
account is over 90% too, and gives the reason on hover; [docs/accounts.md](docs/accounts.md#switching-on-its-own)
lists its other readings.
Codex's own limits sit under them, read from
its session log: a 5-hour and a weekly window, or weekly alone, depending on
the plan, and a row for the fallback allowance while Codex draws on one, such
as Luna Reserve. A spent window stays at 100% until it resets, also while
Codex refuses every new session. Click **Accounts**, or its head outside Auto-switch and its
chip, to fold the lot to a tile per
account and Codex, each with its fullest window as one bar. An account's bar
passes over a model limit full on every account for the next limit with room,
and its hover says when that model returns. See [docs/accounts.md](docs/accounts.md).

The bar at the bottom names the release you run, and two buttons: reload and
the gear. Click the release to read the release notes on GitHub. Before the
release sits the [taskmaster](#the-taskmaster)'s switch, a hooded monk: grey
while it's off, green with an ON badge while it's on, with a light along its
visor while the model decides. A right-click on it lists what it did. A right-click on reload offers Rebuild the panel, which opens it afresh in every window, for a panel that stopped answering the pointer or stopped drawing. At start, once a day and on every reload press, the daemon lists
the releases on the repository it was cloned from; when one is
newer, the bar adds an Update button that names it in its tooltip. Pressing it takes that
release only if a release key the installed copy already trusts signed it,
then runs `install.sh` and restarts the daemon, after which the panel
needs reopening from View > Toolbelt. See
[docs/usage.md](docs/usage.md#updating).

<img src="https://raw.githubusercontent.com/hex/iterm-agents-sidebar/main/assets/menu.svg" width="100%" alt="An idle card, Card anatomy Name first and Provider badge Tag by the name, with its right-click menu open: Details, /compact and /rotate, then past a hairline /clear and Close">

Right-click an agent row, or press Shift+F10 on a selected one, for
Details, `/compact`, `/rotate`, `/clear` and Close. A card linked to a
partner also offers to ask its partner for a review, and Untie from its
partner. While the taskmaster is on, a Claude Code card on this Mac also has
**Leave its questions to me**. Details opens the row's
details card and keeps it open until Escape or a click elsewhere; nothing
else opens the card. Close and `/clear` ask for a second
click. The menu stays where it opened while the cards under it grow, shrink,
arrive or leave, and scrolling the list closes it. A Codex row gets Details, `/compact` and Close, since Codex has no `/rotate` or
`/clear`. An omp row gets Details, `/compact`, `/clear` and Close. A plain terminal's
row gets Close alone. A command is not typed while the session waits on you,
since the prompt would take it as your answer, after its agent has exited,
while another program (an editor, or the shell of a suspended agent) is in
front of the agent, while its prompt is in vim `NORMAL` mode, while a Claude
Code prompt holds text you have not sent, or when the session runs on another
machine. The card says why for a few seconds. For unsent text the pane comes
forward and the line stays, with **Stash**, which puts the text aside with Claude
Code's Ctrl+S. When an earlier prompt was cut off before its Enter, its text may
still be in the box, so the panel refuses the next command once and brings the
pane forward; click again once you have looked. Nor is a command typed
while tmux would copy the keys to the other panes of its window
(`synchronize-panes`), or when the panel cannot read that option; the card
says why as well, and `daemon.log` gets `typing refused` and the reason.

A Claude Code card also offers the slash commands its own project defines in
`.claude/commands` and `.claude/skills`, most used first: in its menu under
`/rotate`, and as chips under an idle card. A click types the command and
Return. Project commands, under Experimental in settings, picks the
places or turns it off. See
[docs/usage.md](docs/usage.md#project-commands).

Drag an agent card up or down to put it there. The drop switches Order to By
hand, which keeps the cards where you put them; see
[docs/usage.md](docs/usage.md#order).

With Link cards on under Experimental in settings (it starts off), hold a
dragged card still over another agent card for 0.4 s and let go to link the
two sessions. Two Claude Code sessions become partners, one card on
the panel: each can read the other's recent conversation and hand it a task,
getting the answer back. Either card's menu also asks the other for a
read-only review of its session's change, and the findings come back to that
session as a prompt. They stay partners through `/clear` until you untie
them from either card's menu, drag one card out of the pair, or turn Link
cards off. With Codex or omp in the pair, the dragged card's session writes
up its latest result and the session under it starts working on it, with
nothing typed in either terminal; Codex and omp take their part with your next prompt
there. See [docs/usage.md](docs/usage.md#linking-two-sessions).

### The phone camera

On a paired phone, open a local Claude Code card's tray and tap **Camera**.
Take a shot, draw on it or add text, then tap **Put in prompt**. The camera
stays open. Tap **Send** to send the prompt, or add words with the card's
**Reply**, at the Mac or in the phone's terminal. **Send** sends phone photos
alone: the panel refuses it once the prompt holds words you have not sent, and
in a session where it cannot check what Claude Code sends, such as one in vim
mode. When the plugin cannot write its report on the prompt, Claude Code shows
`The panel can't see this prompt's unsent text`. With no report to read, the
panel refuses nothing, and **Send** submits whatever the prompt holds.
The reply appears over the live view. Tap **Open photo** to see where
Claude pointed. See [Mobile access](docs/usage.md#mobile-access).

### From a script

The install links an `agents-sidebar` command into `~/.local/bin`, which
reads the running panel:

```sh
agents-sidebar status                          # session id, label, provider, state
agents-sidebar wait atlas                      # until atlas waits on you or is idle
agents-sidebar wait current --until done --timeout 600
```

`wait` exits 0 with the session's row as JSON once it reaches a state you
named, and 1 on a timeout, a closed session or no panel. See
[docs/usage.md](docs/usage.md#from-a-script) for the states and targets.

## What it reads, and where it goes

Everything stays on your Mac unless you store an account, turn on the
taskmaster, turn on Hand Codex
Claude's memory index, or turn on Mobile access. The daemon reads:

- iTerm2, through its API: every session's title, working directory and
  foreground job, the pane in front, and each window's frame, tabs, splits and
  pane sizes, kept in `layout.json` to restore the windows iTerm2 closed.
- On a Restore, each display's frame, through `osascript` and AppKit, to put
  a window back only where a display still shows it.
- What the hooks publish from Claude Code, Codex and omp: the state, the
  working directory, the tool names, the task line, its open tasks and subagents,
  the prompts a session has scheduled, and the question or the permission a session waits on. That
  text goes to the card, the macOS banner and the line under the tab. A
  token, key or password in a command or a scheduled prompt shows as `***`;
  free text in a question reads as the agent wrote it.
- The statusline payload: context, model, effort, cost and limits.
- For the camera, each local Claude Code session's readiness and shot states.
  When the phone asks for an answer, the daemon reads the reply and marks
  from that conversation's files under `~/.claude/agents-sidebar-links`.
- Right before it types an answer, keys or a prompt into a local Claude Code
  session, whether its prompt box holds text you have not sent, and whether
  that text is phone photos alone: two true or false values that the plugin's
  mod files as `draft.json` and `photo-box.json` in that conversation's folder
  under `~/.claude/agents-sidebar-links` whenever the box changes between
  empty, unsent text and photos alone, never the text itself. Before the daemon
  types a prompt into a session whose mod says it checks prompts, in a
  `checks-sends` file it rewrites beside `ready` each second while Ctrl+X
  Enter reaches Claude Code's queued submit there, it writes the
  text it types to `send.json` in that folder, except for a slash command or a
  `!` command into an empty prompt, and the mod answers in
  `sent-<nonce>.json` whether Claude Code took it. The daemon removes both once
  the answer says Claude Code took it, or when it stopped before typing the
  Enter; otherwise both stay until the next such prompt replaces `send.json`
  and removes every earlier answer. To know whether Ctrl+X Enter gets there, the
  mod reads Claude Code's `editorMode` setting and
  `~/.claude/keybindings.json` each second.
- Every couple of seconds, `~/.claude/settings.json`, each Claude session's file under
  `~/.claude/sessions` for Remote Control, the end of its transcript for its name and
  team, the codex plugin's job list, and a cs session's `.cs/local/state` for its
  colour.
- From Codex, its rollouts, `config.toml`, `models_cache.json` and the titles in
  `state_5.sqlite`, under `~/.codex`; from omp, its session files and `models.db`
  under `~/.omp`: the model, effort, context, limits, cost and titles.
- On a click on Context breakdown, `/context` from a copy of that session that
  `claude -p` opens and doesn't save.
- The first 64 KB of each transcript under `~/.claude/projects`, for
  History's **Sessions** tab: the directory and the first prompt, nothing after.
- `ps`, for each session's process tree, and each session's `.git/HEAD`, read
  as a file, for its branch, and for a review the commit that branch points at.
- For the `Disk` chip and its list, the names, sizes and change times of the
  files in each local agent session's project folder, in any repository a symlink
  directly in that folder points at, and for Claude Code in its scratchpad and the
  temporary folder Claude Code keeps for the project, at most every ten minutes
  and never what a file holds. At every refresh, the free space on the disk that
  holds your home folder.
- While Commit heatmap is on, `git log` in each local agent's folder, at most
  once a minute per folder, for the commits per day its card's Details shows.
- While Project commands is on, each local Claude Code card's
  `.claude/commands` and `.claude/skills` folders, at most once a minute per
  project, for the commands its card and menu offer.
- While Project commands is on, Claude Code's prompt history,
  `~/.claude/history.jsonl`, to count each command by the folder its session
  ran in. The daemon reads the whole file once, then at every refresh only the
  lines added since, and the whole file again when another file takes its place
  or it shrinks. It keeps those counts and nothing of the prompts.
- `tmux list-panes` on this Mac's default tmux server, for each pane's
  terminal and directory and the server's pid and socket, and over each tmux
  connection iTerm2 holds, another machine's too, for each pane's terminal and
  directory. For a tab of iTerm2's
  tmux integration under this Mac's name whose server is another, `tmux
  display-message` at the socket that server names, only one in your own tmux
  folder, at most once every 30 seconds per socket, never starting a server
  and handed none of the daemon's environment, to tell a second server here
  from a machine elsewhere with the same name.
- Right before it types into a session in tmux, that pane's
  `synchronize-panes`: for a tab of iTerm2's tmux integration, `tmux
  display-message` over that tab's own tmux connection; for a session with
  plain tmux in front, `tmux list-clients` at each socket in your own tmux
  folder, never starting a server and handed none of the daemon's environment.
- `lsof`, every 5 seconds at most and again a second after a Stop, for the
  ports on the cards: each listening
  TCP socket's address, port and the pid and name of the process that holds
  it. For a listener outside every card's process tree, the kernel's copy of
  its environment, from which it keeps `CLAUDE_PID` alone.
- Claude Code's transcripts under `~/.claude/projects` and Codex's rollouts
  under `~/.codex/sessions`, when History shows its **Activity** tab: each line's time,
  directory and token counts, which lines are prompts, the client that wrote
  them and a conversation's cost, and from Claude Code's, the lines each edit
  added and removed, the paths of the files it created and the pull request
  links it recorded. It keeps those figures, paths and links, and the path of
  each log it read, in `activity.json`, and none of the other text. Each time
  it also runs `git rev-parse`, `git config user.email`, `git log` and
  `git rev-list` in each folder those sessions ran in, for the commits per
  day by that repository's `user.email`.
- With Mobile access on, while a session waits for an answer, or has finished a
  turn, and that has not gone to your phones, the screen's lock and the time since the last keyboard or
  pointer input, never which key.
- While the taskmaster is on: the same lock and time once a Claude Code question
  has waited, but not on Instant, and then the whole question from the record its hook keeps, and that
  session's transcript, for your last three prompts, the agent's last text and
  when you last typed a prompt or answered a question there. For questions asked
  together, also when a program last read from their terminal, never which key, and
  whether Remote Control is on in that session. For a session it
  has answered in, or whose answer broke off when the panel or iTerm2 stopped,
  the daemon goes on reading what the transcript gains, also with the taskmaster
  off: to take the answers off the card at your next prompt, and to see whether
  that one landed.

The phone gateway, a process of its own beside the daemon, reads five things more:

- With Mobile access on, `tailscale status --json` every 30 seconds, of which it
  reads whether Tailscale is running and this Mac's Tailscale IPv4 address alone.
- With Mobile access on, `scutil` every 10 seconds: the IPv4 state of each
  network service, and `scutil --nwi` when two Wi-Fi or Ethernet services have
  a router, of which it reads the router's IP and hardware address and this
  Mac's IPv4 address beside it. The
  networks you turn on under Mobile access sit in the settings file as
  `phone_networks` ([docs/usage.md](docs/usage.md#mobile-access)).
- With Mobile access on and this Mac on a Wi-Fi or Ethernet network with a
  router, `scutil` for `Setup:/Network/HostNames` every 10 seconds and as it
  draws a pairing code, of which it reads this Mac's Local hostname alone, for
  the code and each paired device's live stream.
- While a paired device has a terminal open, `tmux display-message` and
  `list-clients` for that pane every second, of which it reads whether the pane is
  still there and whether the device's keys still go to it. Meanwhile it shows that
  pane alone in its window, and keeps the split it gives back in options named
  `@agents-sidebar-…`.
- As such a terminal opens and ends, and every 5 seconds while the gateway keeps
  a session it made for a device, also after you turn Mobile access off, `tmux list-sessions`,
  `list-panes` and `list-clients` on that tmux server, of which it reads each
  session's id, name, last use, `destroy-unattached`, `detach-on-destroy` and
  whether it carries the gateway's mark, its windows and panes, and each client's process id and whether it runs in
  control mode. It marks each session it makes with the session option
  `@agents-sidebar-phone`, ends only sessions with that mark, with `tmux kill-session`, and can attach to
  yours for a moment, so that tmux goes on naming yours for its panes
  ([docs/usage.md](docs/usage.md#mobile-access)).

The two keep their own files under `~/.claude/agents-sidebar-*`, `~/.config/agents-sidebar`,
`~/.local/share/agents-sidebar` and `~/Library/Application Support/agents-sidebar`. Their settings, records, keys, logs,
sockets and photos are readable by your user alone; the installed code and the gateway's Python, also under
`~/.local/share/agents-sidebar`, are ordinary files. The list is in
[docs/development.md](docs/development.md#what-the-panel-keeps-on-disk).
Outside them, the daemon also writes the uninstall log, Update's temporary
folder and, for as long as the taskmaster's model reads it, your extra prompt in `$TMPDIR`, `~/.claude/settings.json`, iTerm2's settings as below,
the Keychain, `~/.claude.json` and Claude Code's lock files on an account
switch ([docs/accounts.md](docs/accounts.md#switching)), and through Update,
the checkout and what `install.sh` writes. The taskmaster saves its snapshots in
each project's own git repository, as below.
An earlier release may have left `tab-underline.json`, its record of whether it
hid iTerm2's line under the selected tab. Where it did, the daemon puts that line
back once at its start, with `defaults write` or `defaults delete` on
`com.googlecode.iterm2`, unless you changed it since. Uninstall does the same
([docs/integrations.md](docs/integrations.md#uninstall)).
The daemon serves the panel on `127.0.0.1` behind a random token minted at
every start. It sends nothing anywhere, with five exceptions: the update
check fetches this repository from GitHub, and an update that changes the
gateway's pinned Python downloads it from GitHub's releases; an answer to a session on another
machine, and the `tmux` commands for a tab of iTerm2's tmux integration there, go over
the connection that pane already has; once you store an account, the panel keeps that login's
refresh token in its own Keychain item and calls Anthropic's token and usage
endpoints with it, which [docs/accounts.md](docs/accounts.md#before-you-store-anything)
explains before you do; while the taskmaster is on, a question it judges goes to
Claude, as below; and once a phone turns on **Answer from notifications**,
a session's question or permission prompt, or word that its turn finished or failed,
goes to Apple's push service with the session's name
while you are away from the Mac, sealed so that only your phone can read it
([docs/usage.md](docs/usage.md#answering-from-a-notification)).
The panel sends no telemetry.

The iPhone and iPad app is not available yet.
With Mobile access on, under Experimental and off until you turn it on, the
phone gateway also listens on two ports, 47821 and 47822, at this Mac's
address on the Wi-Fi or Ethernet network macOS uses first, while you have that
network turned on under Mobile access, and at its Tailscale
IPv4 address while Tailscale runs, never on any other address, over TLS with both ends pinned. Only a device holding
the certificate you paired gets the panel; 47822 is open only while a pairing
is waiting. The pairing QR code carries those addresses, this Mac's `.local`
hostname, both port numbers, the hash of this Mac's public key and a single-use
code; each paired device's live stream starts with the same addresses and
hostname once every one of them listens and a read gave the hostname, and
sends none until then, so the app follows an address that changes. While an
address on a local network listens, the gateway also advertises this Mac there
with Bonjour, as `_agents-sidebar._tcp` at 47821 under the hash of this Mac's
public key, a name any device on that network can see. The gateway hands each paired device's request to the daemon over a
Unix socket in `~/.local/share/agents-sidebar/link`, a folder only your user
can open. No device reaches the daemon any other way. A paired device may ask the daemon for what
the panel's own page asks, except Uninstall, Mobile access itself and showing a
path in Finder, which stay on this Mac. A paired device can also
open a terminal on a card whose session runs in a pane of this Mac's tmux, in a
tab of iTerm2's tmux integration: the
gateway runs a tmux client of that pane for it, and what the device types goes
straight into the pane ([docs/usage.md](docs/usage.md#mobile-access)). The app
shows the pane at the phone's size, with a key bar (Esc, ^C, Tab, Shift-Tab, the
arrows, Enter and next, which opens the next session's terminal) and a composer that sends a whole line at once. That
client is a full tmux client: tmux's own keys reach the server's other sessions
and panes too. The gateway keeps this Mac's pairing key, the paired devices and, for
notifications, each device's push token and keys and your Apple push key under
`~/.config/agents-sidebar` ([docs/usage.md](docs/usage.md#mobile-access)).
A paired device can also send a photo to a Claude Code session on this Mac,
with **Send photo** in the card's tray or the camera in the terminal's
composer. The phone takes the location and the rest of the metadata off first,
keeping only the photo's colour profile. The gateway keeps the photo in
`~/Library/Application Support/agents-sidebar/phone-photos` for 7 days, and
the daemon puts it into the session's prompt: an `@` mention of its path for a
photo of at most 256 KiB, which is what the phone sends unless you turn on
**Full size**, and a paste of the path for a larger one. The Mac then sends the
prompt with the message you typed in the photo menu, at once or when Claude's
turn ends; a photo it could not send stays in the prompt for **Reply** or the
Mac, and one it never typed, such as when the session closed, shows as not sent
on the card. Once sent, the image stays in Claude Code's
transcript after the file goes.

With **Answer from notifications** on, a question or a permission prompt that waits while you are
away from the Mac arrives as a notification, with its answers as buttons when it is one
question that takes one of up to four answers. Its
button works without opening the app, so anyone holding the unlocked phone can
answer. A question [the taskmaster](#the-taskmaster) leaves to you arrives once
more, with the reason. A turn that finishes while you are away arrives too, when the Mac's own
notifications of finished turns are on ([docs/usage.md](docs/usage.md#answering-from-a-notification)).

With **Answer by voice** on, a button beside "Needs you" reads out each question that waits and takes your
spoken answer, which it repeats before it sends. It needs iOS 26.4. The device turns speech into
text itself ([docs/usage.md](docs/usage.md#answering-by-voice)).

The **Camera** tile sends a JPEG with your drawing and text already in it.
The gateway keeps these shots in
`~/Library/Application Support/agents-sidebar/phone-shots` for 7 days.
The mod asks to register `mark_photo` in every Claude Code session. Only
while the session has the tool, the mod adds one line of context when you
submit a camera shot to an idle session. It names the camera and
`mcp__agents-sidebar__mark_photo`, says the reply appears on the phone and
gives positions as fractions of the photo from 0 to 1. The line goes to
the model without appearing in your prompt.

The gateway sends the reply's text and marks only to the phone that sent
the shot. Any session on the Mac running as your user can change what a
card's camera answer shows by writing to the same files.

Hand Codex Claude's memory index, under Experimental and off until you turn it
on, makes the Codex hook read the project's Claude Code memory index,
`MEMORY.md`, at the start of each Codex session. Codex gets up to 10 KB of it
and sends it to OpenAI with the rest of the session. It can also read the rest
of the file and the notes the index lists
([docs/usage.md](docs/usage.md#claudes-memory-index-in-codex)).

The taskmaster, off until you turn it on, asks Claude about each question it
judges, through `claude -p` and the login Claude Code uses. Claude gets your
last three prompts in that session, up to 2,500 characters of each, the agent's
last text, up to 3,000, the question with its options and their
descriptions, and your extra prompt. They go as written: a token or a password in them isn't masked.
With the switch off, it sends nothing.

It writes each decision, answered or left to you, to
`~/.local/share/agents-sidebar/taskmaster.jsonl`, readable by your user alone,
with the question, the project's folder, the transcript's path, the option, how sure the
model was, the effect it judged, its reason, the sentence of
your extra prompt that allowed it and where the snapshot is.
Around its key, it writes the answer and that sentence to a file under
`~/.claude/agents-sidebar-links`, where the plugin's hook reads them for its note to
the agent. A paired phone gets the decisions, the sentences and your extra prompt.
The snapshots are commits under `refs/agents-sidebar/taskmaster/` in each
project's own repository, the last 50 in each. Except a submodule's, they hold every file git doesn't
ignore, untracked ones too ([docs/usage.md](docs/usage.md#the-snapshot)).

## More

- [docs/usage.md](docs/usage.md): what every part of a card means
- [docs/accounts.md](docs/accounts.md): accounts, switching, the meters
- [docs/integrations.md](docs/integrations.md): the statusline bridge, Codex hooks, the omp extension and linked cards, and how to opt out
- [docs/troubleshooting.md](docs/troubleshooting.md): `STALE`, `?`, a white panel,
  tracing the statusline bridge
- [docs/development.md](docs/development.md): how it works, tests, releases, phone builds

The panel would rather show nothing than a believable wrong answer. Every row
dims behind a `STALE` banner when the list is no longer known to be true, and a
session iTerm2 can't report shows `?` rather than a guess.

## Licence

[MIT](LICENSE). The icons are others' work, credited in
[THIRD-PARTY-NOTICES](THIRD-PARTY-NOTICES).
