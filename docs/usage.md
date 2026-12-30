# Using the panel

The reference for what each part of a card means. The README covers the parts
you need on day one.

The install starts the panel when iTerm2 is running. If it already runs,
the install prints a restart command and leaves it running. Open it through
View > Toolbelt > Agents. With iTerm2 closed during install, start it from
Scripts > AutoLaunch > `agents_sidebar` after opening iTerm2.

## Which group a session lands in

A session running Claude Code, Codex or omp goes in `AGENTS`. The panel
knows one by the agent's mark in the tab title, the state it reports, or its
process. A terminal that only sits in a `cs` session directory is not enough.
Everything else goes in `SESSIONS`. A Codex
terminal counts from the moment it opens, which the panel reads from the
foreground process, since Codex itself says nothing until the first prompt.

A screen reader reads a row's position out with its name: `t3` for the third
tab, `t3·2` for the second pane of a split tab, and `w2·t3` once there is a
second window. The row itself does not show it. The number is a position you
can count to, not iTerm2's internal tab id.

## What keeps a session working

A session whose turn has ended stays working while a background shell,
subagent or workflow it started is still running, because that task's end wakes it. A background command that never ends keeps it working until
your next prompt. A monitor does not: it only waits for something outside to
happen, and the watcher Claude Code arms when a session publishes an Artifact
stays open for as long as the session does. A teammate is listed until it is
shut down, idle or not, so a lead that only its teammates hold reads idle on
the panel once every teammate it counts is carded under it and idle; one
still working, waiting on you, or not carded at all keeps the lead working.

The hook stamps the time your prompt started the turn, which is what the
`Long 25m` pill counts from.

A turn that ends in a `StopFailure` goes idle as after any other turn, and the
card's line names the error: `Turn failed: billing_error`. The next prompt
clears it.

## Order

Order, under Rows in settings, picks how the cards are arranged, inside each
agent's group while cards are grouped by provider (the default):

| Choice | What you get |
|---|---|
| Follow the terminals | iTerm2's own order of windows, tabs and panes. A card sits where its tab does and nothing a session does moves it, with one exception: while Lift its card first is on (see [A finish you have not seen](#a-finish-you-have-not-seen)) a card that waits on you or finished unseen is lifted to the top of its group until you answer or look. A pane that a maximized one hides keeps its card in its place. The default |
| By name | Alphabetical |
| By attention | The working cards first, the longest turn at the top, under a `Working` head; then every other card (at rest, exited, or not yet heard from), the longest rest at the top and the ones without a time last, under `Idle`. While Lift its card first is on, a card that waits on you sits above every head, and the ones that finished unseen come next under a `Done` head; with it off they stay in `Working` and `Idle`. The `Idle` head counts only the cards under it that the Idle chip counts, so a finish you have not seen, an exited card and one not yet heard from sit under it uncounted. A card at rest for ten minutes is washed toward the background, and more after thirty: the sessions that slipped your mind. The heads appear only while a group holds more than one kind |
| By hand | The order you dragged the cards into. A new session goes to the bottom of its group, and a closed one keeps its place for when it comes back |

Drag an agent card up or down to put it there; its teammates and docked
worktree cards come with it, and while cards are grouped by provider it stays
inside its agent's group. While you drag, a see-through copy of the card
follows the pointer anywhere in the list, and the card itself waits, faded, in
the place it would drop. A card steps aside once the pointer has passed over
it. With Link cards on, hold the copy still over another card and the two
link instead (see [Linking two sessions](#linking-two-sessions)). The first drop switches Order
to By hand, starting from the order on screen, so only the card you dragged
moves. A press that moves 5 px or less up
or down is still a click, and a Control-press opens the menu as a right click
does. Escape, or letting go outside the panel, puts the card back. The panel
remembers a card by its name, so the order survives an iTerm2 restart; two
cards with one name share a place, so dragging one past the other changes
nothing. Shell cards, worktree cards and teammate lines do not drag on their
own.

By attention moves a card only once its new state has held for thirty
seconds: a tool pause that reads as idle, or a turn that just ended, leaves it
where it was, and a turn or a rest shorter than that never moves it at all. A
card waiting on a prompt counts as working and goes there at once, without the
wait; the foot's Waiting on you is where the ask itself shows. omp without its extension publishes no times, so the panel times those cards from when it
saw each state begin. Whatever the order, a teammate stays under its
lead and a worktree card stays docked to its session, because each card
travels with the rows under it.

## Searching

A search field sits above the cards and stays there while the list scrolls.
Type into it to keep only the cards that hold every word you typed, in any
order and any case, in a session's name, folder, branch, model or task title. The
folder counts by its own name, not by the folders above it. A
teammate's name keeps its whole card. The search covers plain terminals under
`SESSIONS` the same way, by their name and tab title.

Under the field, one chip per state picks which cards show, from All through
Needs you, Working and Idle to Exited.
Needs you holds every card where the session or one of its teammates waits on
you. A finish you have not seen answers to no state chip, since its pill reads
Done, so only All counts it. A picked chip keeps only
the agent cards in that state and hides the plain terminals; clicking it
again goes back to All. Each chip counts the agent cards your text matches in
its state, whichever chip you picked. Each chip's tooltip names its state, its
count and what the state means. When the panel is too narrow for the words,
the chips keep their dot and count.

Escape in the field empties it; Escape in an empty field puts the chips back
to All. With nothing left to show, the list says `No session matches.` The
field and chips only change what the list shows: the waiting queue in the
foot, sounds and banners still cover every session. A reload starts with the
field empty and All picked. Below 120px wide, the panel hides the field.

## Linking two sessions

Linking is experimental and starts off: turn on Link cards under Experimental
in settings. While off, a card held over another only moves, no card links,
and the panel refuses a link asked for any other way. Turning it off unties
every pair of partners and ends every hand-off still open. A task a partner
had then answers `could not finish the task: linking was turned off`.

Drag an agent card, hold it still over another agent card for 0.4 s, and let
go. Two Claude Code cards become [partners](#partners) until you untie them.
Any other two, a Claude Code card with a Codex or omp one, or two of those, get
a one-shot hand-off: the first session writes up its latest result for the
second one, and the second one starts working on it. You type nothing in
either terminal.

As you drag a card toward another, the two reach for each other like two
drops of water, and a link badge on the dragged card's leading edge grows as
the card goes deeper over the other, full once it covers half the shorter
card. Once the link is ready they fuse into one card, its outline shading
from one card's colour to the other's. Let go and the badge bounces once
while two quiet rings in the dragged card's colour leave it. Move off the
card and they spring apart, and the drag goes on as a reorder. Escape, or letting go outside the panel, cancels it. A link puts the list back in its old order
and saves no order.

The first session's agent writes the message; the panel only asks it to. It
asks for the latest result, written for the other session to act on, as the
whole reply. If a Stop hook sends that turn on after it replied (a notes
check, say), the reply it stopped with is what goes, not its answer to the
hook. The second session gets that reply in a fenced block, after a
line that calls it a report from another session and not an instruction from
you. It acts on it with its own permissions, the same as if you had pasted the
first session's output into it yourself.

When each end acts depends on its agent:

| Agent | Writes its result | Gets the other's result |
|---|---|---|
| Claude Code | at once when idle, else when its turn ends | at once when idle, else when its turn ends |
| Codex, omp | with your next prompt in that session | with your next prompt in that session |

A hand-off waits for your next prompt in its Codex or omp session.

The cards say how it goes. The first card shows `Asked to send to “bravo”`,
then `Sent`, then `Delivered to “bravo”`, and the second one shows
`From “alpha”` once it has started. Right after you let go, the second card
shows `Sent · from “alpha”` for 2 s. A line waiting on a Codex or omp prompt
says so (`Sent; waits for your next prompt in “bravo”`). A link that fails
shows `Refused:` and the reason. One that the waiting session has not picked
up 30 minutes after the ask shows `Expired`. The lines go 10 s after the link ends.

In a Claude Code terminal, both sessions also show the link in a band on the
right above the prompt: each session's name on a chip in its panel colour
(grey when it has none), joined by a link mark, then the state. While the first session writes, the link flows
and a spinner turns; it locks with a tick at `sent`, or `delivered` in the
second session. The band goes 10 s after the link ends. The VS Code chat
panel and `claude -p` draw no band, so there the cards are the only place to
look.

Each Claude Code session also shows a toast as the link moves on: the first
session when it starts writing and when it has sent, the second when the
hand-off starts there, and either one with the reason when its part fails.
Codex and omp sessions show no toast.

A prompt you type in the first Claude Code session while it writes the
hand-off goes back into the prompt box, with a note to send it when the
hand-off ends. It never mixes into the reply and keeps its `@` mentions. The
box takes text alone, so you add an attached image again, and the note says
so.

A card that cannot link says why under the pointer and never lights up:

| Reason | When |
|---|---|
| `only Claude, Codex and omp sessions can link` | a shell card |
| `“bravo” is not known to the panel yet` | an agent that has not reported its session yet |
| `“bravo” can’t link yet: run /reload-plugins there` | a Claude Code session started before the install; also Claude Code older than 2.1.287, or mods turned off (`disableAllHooks`, `--safe-mode`, an organization's `allowManagedModsOnly`) |
| `“bravo” has exited` | its agent has exited |
| `“bravo” is linked with “alpha”: untie it first` | the card is already one of two partners |

A worktree card never lights up, and over a teammate line the card it sits in
is the one you hold over.

When you let go, the panel checks both sessions once more, and the dragged
card shows `not linked:` and the reason for 4 s. For a hand-off: the first
session waits on you, a program is in front of it, or it already has a
hand-off open. For either kind: its agent has exited, or the two cards are
panes showing one session (`a card cannot link to itself`). A session sends
one hand-off at a time, from any of its panes.

Linking needs nothing set up. The Claude Code side is a mod inside the panel's
plugin, so it runs in every Claude Code 2.1.287 or newer (2.1.286 in the
desktop app) where mods are on.

### Partners

Two Claude Code cards linked this way stay linked: they draw as one card
where the card you dropped on was, the dragged card on top and no other card
moved, with a link badge on the join whose ring is half in
each session's colour. Each session knows who the other is and what it is
doing, can read the other's recent conversation, and can hand the other a
task and get the answer back. The agents decide on their own when to read
or hand over.

Each session hears of its partner on its next prompt, typed or a partner's
task. That prompt carries an introduction with what the panel knows of the
other (name, model,
folder and branch, whether it is working, idle or waiting on you, its task
line and open task list, how full its context is, and the first 300
characters of its last reply to you, marked as its words and not an
instruction). After that, a prompt carries the profile again only when it has
changed; time passing alone is not a change. A `/clear` starts a new
conversation, which gets the introduction again. Nothing goes into the system
prompt.

The two tools, which the model loads with ToolSearch:

| Tool | What it does |
|---|---|
| `mcp__agents-sidebar__partner_read` | the partner's last few exchanges (3 by default, at most 10), at most 16 000 characters, read from the last 2 MB of its transcript |
| `mcp__agents-sidebar__partner_delegate` | hands the partner a task and waits for its answer, which comes back as the tool's result |

While linking is off, either tool answers that it is off and where to turn it
on. Only the main conversation can use either tool; a subagent gets a
refusal.

Claude Code runs a plugin's tool without asking in any mode, and the panel
adds no question of its own: either tool runs when the model calls it,
whatever the session's permission mode.

A task waits behind whatever the partner is doing; if the partner waits on
you, the task is not handed over. The asking session's turn runs while it
waits, as for any long tool call. A toast says when the
partner is busy. Past ten minutes the tool gives up waiting and the answer
comes later as a message; Escape does the same, and the task goes on in the
partner. The answer is the partner's reply at its first Stop, never its
answer to a Stop hook that sent the turn on. One task is open between two
partners at a time, either way, so the two can never hand work back and
forth in a loop. A task the partner has not started in 30 minutes comes back
as not started. One it took comes back as not finished once the partner has
sat idle for a minute without answering, as when a plugin reload cut its
turn. A prompt you type in the partner during its task
goes back to the prompt box, as during a hand-off.

The card that asked shows `Asked “bravo”: …` while the task is open, then
`“bravo” answered` or `“bravo” could not finish:` and the reason, or
`Not handed over:` and the reason when the panel refused it; the line goes 10 s
after. While a task is open the badge breathes; when it lands in the partner,
and when the answer lands back, the ring turns half way so the sender's
colour lands on the receiver's side, two quiet rings leave it, and it turns
home. Both sessions show a toast at each hand-off, and the band above the
prompt shows `“alpha” 🔗 “bravo” · asked`, then `answered`.

To have a partner look over your change, pick `Ask “bravo” to review` from
the card's menu, beside Untie. The menu shows it only while no task is open
between the two and the session is not working. The partner gets a task
that names the session's folder, branch and commit, and the `git status`,
`git diff HEAD` and `git log` commands that show what is not committed or not
pushed yet. The change itself never goes with it, so the partner reads it as
it stands. In that turn the partner's own session refuses every call that
Claude Code does not mark as a read, every subagent and every task handed
back, so the review changes nothing; only the panel's own tools for reading
the partner and reporting the task line still run. Of the commands Claude
Code does not mark as a read, the partner may run only a git read of the
session's folder written as the task writes it, such as
`git -C '/work/app' diff HEAD`. The card shows
`Asked “bravo”: “review of main”` while it runs. The reply comes back to the
session as a prompt that starts `“bravo”'s review of main:`, or says why the
review did not finish, and the turn that prompt starts cannot hand the
partner a task. A review the panel refuses shows `not asked:` and the reason
on the card, for example when the partner waits on you or the folder is not
in a git repository. An earlier release of the panel cannot read the
partnership record while any task is open, and starts with no partners.

The review's read-only guard and the answer turn's ban on handing back a task
survive a plugin reload. An unknown turn keeps those restrictions in place.
A failed read-only check denies the tool call.

Untie from either card's menu (`Untie from “bravo”`), or drag one card out
of the pair and drop it anywhere else; Escape, or letting go where it was,
keeps the pair. A partnership survives `/clear`, a resume and a panel
restart, and ends when a pane closes or its agent exits. A panel restart
answers an open task as cut off.

What a partner whose model picked up hostile text (a README, a web page, a
tool output) can do through this, and could not before:

- make the other session act, unattended: each task runs at once with the
  partner's permissions, so a default-mode session can drive a bypass-mode
  partner in another repository, and nothing asks you first. The fence
  around a task frames it as the partner's request, not yours; it is not a
  boundary. The toasts show each hand-off, and untie stops it.
- reach the other's context when the profile changes: the partner's last
  reply rides in it, fenced and marked as its words.
- read the other's recent conversation, which may hold pasted secrets or
  command output. Nothing asks you first, in any mode.
- pass injected text both ways: a task's answer returns to the asker.

Partners are Claude Code with Claude Code only, and a worktree card cannot be
partnered: it stays docked inside its session's card.

## Remote control

A Claude Code card whose session has Remote Control on shows a small
broadcast glyph after its name. The panel reads that from the session's own
state file, so the glyph shows whatever turned Remote Control on, and goes
away with it.

Switching accounts drops Remote Control in every Claude Code session that
had it: Claude Code turns it off when the login changes. Run `/remote-control`
in the session to turn it on again.

## Commit heatmap

Commit heatmap, under Experimental in settings, adds a calendar of the
project's commits to an agent card's Details (right-click the card, then
Details): twelve weeks drawn as GitHub draws a year, a column a week with
Sunday at the top and today the last day drawn, in its weekday's row of the
last column, under the line `Commits, 12 weeks` and the total. A day's green says how many commits the
project got that day: none, 1 to 4, 5 to 14, 15 to 39, or 40 and more. The
steps are the same on every card, so two cards compare. Hover a day for its
date and count. The card itself shows nothing of it.

Every commit reachable from a branch, a remote branch or a tag counts,
whoever wrote it, on its author's date in this Mac's time; a stash does not. The panel asks git at most once a minute per project folder, and not at
all while the setting is off, which is how it starts. History's Activity tab
asks git for its own commit counts whatever this setting says. A card on another
machine, a card whose folder is in no repository, and a teammate nested
under its lead have no calendar.

## Project commands

A Claude Code card offers the slash commands its project defines, most used
first, and a click types one into that session. Project commands, under
Experimental in settings, picks the places, Menu and card to start with, or In
the card's menu, On the card, or Off. Off, the panel reads no project folder and
no prompt history.

The commands are the project's own, read from the card's project folder:

- Each `.md` file under `.claude/commands`, named by its path as Claude Code
  names it, one colon per folder: `commands/db/migrate.md` is `/db:migrate`.
- Each skill in `.claude/skills/<name>/SKILL.md`, as `/<name>`, unless its
  front matter sets `user-invocable` to `false`, `no`, `off` or `0`, in any
  letter case and quoted or not, as Claude Code reads a boolean.

A `name:` field in the file changes neither name, as in Claude Code. Your own
commands in `~/.claude` and the commands of plugins are the same on every card,
so no card lists them.

The panel counts each command in Claude Code's prompt history,
`~/.claude/history.jsonl`, and puts the ones used most in the card's folder
first. A command you typed in the pane and one the panel typed count alike. A
use counts for the folder its session runs in, so a session in another folder,
a worktree included, counts apart. Commands used as often keep their order by
name. The panel reads the whole history once, then at every refresh only what
Claude Code added since, and keeps only the counts. It notes in `daemon.log`
how many lines it could not read, never their text.

In the card's menu the commands sit under `/rotate`, above the hairline that
guards `/clear` and Close, under the card's name. Past six, one item, Commands
and the count, stands for them all and opens them as a list in the menu's
place; the list's first item goes back, and a Filter field under it takes your
typing. On the card, an idle card shows the first of them as chips under it: up
to three, or the first two and a `+` count that opens the whole list. A working card shows none, since a command typed then waits behind
the turn. Hover a command for its description.

The Filter field keeps the commands whose name or description holds what you
type, in any letter case and in their order, and says No command matches when
none does. Return types the first command it keeps; in an empty field it types
nothing. ArrowDown moves to that first command. Escape empties the field, and
Escape in an empty field closes the menu.

A click types `/<name>` and Return at once, also for a command that takes
arguments. To give it some, type the command in its pane.

The daemon refuses a command as it refuses `/compact`: while the session waits on you, after
its agent has exited, while another program is in front of the agent, and while its
prompt is in vim NORMAL mode or holds text or phone photos you have not sent. It
also refuses one while tmux would copy the keys to other panes, and once after an
earlier prompt stopped short of its Enter. The card says why: for text, photos or
a prompt cut short until its state changes, with **Stash** beside it
([A waiting card](#a-waiting-card)), and for any other reason for a few seconds, as it does
when the daemon answers that it did not take a command. A
command that gets no answer at all, as when the daemon has stopped, is only
logged, and the card shows nothing.

The panel reads each project's folders at most once a minute. It shows what is
on disk, and a session that started before someone added a command may not have
loaded it; Claude Code then answers the click itself. It leaves out:

- A name with anything but ASCII letters, digits, `-` and `_` between the
  colons, or longer than 64 characters. The panel drops such a name and never changes it.
- A command named `compact`, `rotate` or `clear`, which the menu already has.
- A name Claude Code keeps for itself: an alias of one of its commands or
  bundled skills, such as `/checkup` or `/cost`; `ship`, `ship-local` and
  `steward`; a skill folder named `synced`; and `anthropic-skills` and the
  names under it. The panel matches these names and those of the menu in any
  letter case, as Claude Code compares names, and lists any other name in its
  own case. A project's own `/doctor` or `/model` replaces Claude Code's
  and has its chip.
- A file over 64 KB, one that is not UTF-8, one more than three folders down,
  and anything reached through a link that leads out of the project.
- Past 64 commands, the rest: the panel keeps the first 64 by name, then puts
  them in order of use.

Codex and omp cards, a card on another machine, a plain terminal and a teammate
nested under its lead show no project commands.

## Claude's memory index in Codex

Hand Codex Claude's memory index, under Experimental in settings, gives a new
Codex session the index of what Claude Code remembers about the same project:
`MEMORY.md`, one line for each memory note. Codex gets it when a session starts
and after `/clear`, under a first line that names the file, its last change and
its size. A resumed session, a Codex subagent and Claude Code itself get
nothing from it.

The Codex hook looks for the file where Claude Code keeps the project's memory.
The project is the main checkout, so a worktree reads the memory of the
checkout it belongs to. The folder is the one `autoMemoryDirectory` names in the
checkout's `.claude/settings.local.json`, then its `.claude/settings.json`, then
`~/.claude/settings.json`. With none of them set, the folder is
`~/.claude/projects/<project>/memory`, where Claude Code keeps memory by
default. The hook sends nothing when the setting names a relative folder, or
when the file is missing, is a link or is over 256 KB.

Codex keeps a hook's text whole up to 10,000 bytes and cuts the middle out of
anything longer. The hook sends the index's first lines up to that, and a last
line that says how many it left out. The first line names the file, so Codex
can read the rest of it, and the notes it lists, with its own tools. On Codex
0.166 it ran `cat` on the file to quote a line the hook left out. What Codex
reads goes to OpenAI with the rest of the session, so the setting starts off.

## Mobile access

Mobile access, under Experimental in settings, lets the iPhone and iPad app reach this
panel on the local networks you turn on and over your tailnet. The gateway listens
at this Mac's address on a network you turned on, and at its Tailscale address
while Tailscale runs, at both at once when there are both, and nowhere else. Turned
off, nothing listens beyond `127.0.0.1` and Tailscale is never asked. A process of its own, the phone gateway, serves the
devices and keeps the pairings, and this row shows its state. launchd keeps the
gateway running from login on. The install sets it up on Apple silicon Macs
only; on another Mac this row reads that the gateway is not running.
The iPhone and iPad app is not available yet: no public TestFlight link or App
Store page offers it.
On iPhone and iPad, the app follows the device's light or dark appearance
regardless of the Mac panel's background colour. Its text follows the device's
text size; the cards and the settings never go under their default size.

Turning it on with no device paired opens a pairing window by itself: a QR code
with a countdown of five minutes. A gateway that starts with the setting already
on opens none; **Pair a device** opens one. Scan it from the app, and the row asks you to
allow the device, with its name and a six-digit number. Allow only if the number
matches the one your device shows. The device then reads as saved and waiting,
until its first request reaches the panel. **Pair another device** opens a new
window, and each device has its own **Forget**.

On iPhone and iPad, the slim bar at the top of the list shows how many agent
cards match your [search](#searching) and how many of those need you. From
iOS 26 the cards blur as they scroll under it. On every iOS they blur under the bar at the foot. The top bar counts
before filtering by state and leaves out plain terminals.

At the foot of the list, tap **Filter** to see counts for All, Needs you,
Working, Idle and Exited. A checkmark marks the current choice. Choose a
state to narrow the list. Tap the × beside its name to return to All.
**Search sessions** has its own × to clear the words. Escape clears the
words first, then the state when the field is empty. The bar stays above
the keyboard, with [the taskmaster](#on-a-phone)'s hood and **Settings** on the
right. On iPad it sits in the sidebar.
Each device keeps its own search. Relaunching starts with an empty field and All.

A paired device may ask the panel for what the app's screens offer, such as a
card's actions and answers, a settings save, an account change, an update, and
the History and activity readings. Uninstall and showing a path in Finder stay
on this Mac, and so does Mobile access itself: the panel refuses a settings save from a device that names
`phone_access` or `phone_networks`. A device may also turn the
[taskmaster](#on-a-phone) on and off, change how it decides, leave a folder's
questions to you and send **Go back**.

A paired device can open a terminal on a card whose session runs in a pane of
this Mac's own tmux server, in a tab of iTerm2's tmux integration
(`tmux -CC`); plain tmux inside a session, a pane of a tmux server on another
machine, or a session outside tmux, offers none. The gateway starts a tmux client of that
pane's window for the device, sized to the device, so while the device holds
the terminal open the window on the Mac takes the device's size, and it returns
to full width when the device leaves. A pane that shares its tab with others,
as Claude Code beside Codex, has the whole window meanwhile (tmux calls it
zoom): the tab on the Mac shows that pane alone, and the split comes back at its
sizes when the device leaves, or at sizes tmux picks when a pane of the tab opened
or closed meanwhile, or you ended the zoom yourself. The hidden pane's program runs on and its card
stays. A pane you maximized yourself stays maximized, and tmux picks the split's sizes when
you go to another pane of it meanwhile; for a device on another pane of that
tab, the tab goes back to its split. When a pane opens or closes in the tab without you
going to it, as an agent's teammate does, the device's pane has the tab to itself again
within about a second. A device shows
the split when you end the zoom on the Mac or in tmux, until it opens the terminal again.
When you go to another pane of the tab on the Mac, another device opens one, or the device's own
keys leave the pane (tmux's `C-b n`, say), the device's terminal closes and says so;
**Open again** goes back to its own pane. It closes in the same way when a tab opens or moves in front of
the pane's own, since tmux then shows the device another tab. The gateway looks once a second, so
what you type on the device in about the last second before its terminal closes can reach the other
pane, also when the pane ended with its tab and tmux went to the next one. iTerm2 can show you the
hidden pane without telling tmux: then the device keeps its terminal and its keys go on to its own
pane. When the device leaves, the pane that was active before is active again, unless you picked
another one. The split's sizes can change when you move the device's pane to another tab meanwhile,
or go to another pane and back within that second. Each device holds at most four terminals,
and the gateway ends a terminal the device does not open within 30 seconds, or sooner when a fifth needs
its place. The terminal closes when
its pane ends (the gateway looks for the pane every second), when the device
leaves, and on that device's **Forget**, a suspension, **Reset**, turning mobile
access off or the gateway stopping; another device's **Forget** leaves it open. Closing it
ends only the device's tmux client, never the pane or the tmux server. The
tmux session the gateway made for the device, `phone-` and 12 characters in
`tmux ls` and marked with the session option `@agents-sidebar-phone`, goes with it, unless iTerm2 shows that session's windows through
`tmux -CC`: tmux would then tell iTerm2 that the windows closed, and their tabs
would go. The gateway keeps the session for the next terminal instead, and
removes it within about 5 seconds once iTerm2 shows none of its windows, because
it detached or you ended the pane's own session. Until then, programs of a
session you ended with `kill-session` still run.

While the gateway keeps such a session:

- Leave it alone. Ending it yourself closes those tabs in iTerm2, and so does
  `kill-session -a`.
- Name your session when you attach (`tmux attach -t main`). A plain
  `tmux attach` prefers a session without a client, so it can open the kept one. It can
  also open the session of that group the gateway attached to for a moment, rather than
  the one you used last.
- tmux runs your `client-attached` and `client-session-changed` hooks for the device's
  terminal, and those and `client-detached`, at times more than once, for a moment's attach the
  gateway makes to your own session, which runs `client-active` too. The device's own session
  has a `client-detached` hook of the gateway's, which gives the split back, so yours does not
  run as the device leaves. It runs `alert-bell`, `alert-activity` and `alert-silence` once for each session
  with the window.
- That moment's attach can give the window iTerm2 shows the size of another client of that
  tmux group: an ordinary `tmux attach`, or a second iTerm2 window, on your session or on
  another session of the group. Pick the tab again in iTerm2 to get its size back.
- tmux keeps a session's last use in whole seconds. When you used two of your sessions in
  that group in the same second, the pane can go on naming the other one.

The gateway keeps no session, so the tabs in iTerm2 go as the device's terminal closes, in
three cases. When one of the first two starts while the gateway keeps a session, the tabs go
within about 5 seconds. Detach iTerm2 within those seconds after turning on `keep-last` or
`keep-group`, and tmux ends your session; the gateway then removes the kept one, and the
programs in their windows end.

- `detach-on-destroy` is not `on`, or `destroy-unattached` is `keep-last` or `keep-group`,
  for your session, set on it or, when it has none of its own, on the whole server. tmux would move you onto a kept session, or end your
  own beside it. The device's session has that effect while its terminal is open. With
  `keep-last` or `keep-group`, your session ends when you detach from it then, and its
  programs end when the terminal closes. With `detach-on-destroy off`, ending your session
  then moves iTerm2 onto the device's. That one ends, with its programs, after the terminal
  closes and iTerm2 leaves.
- A session of yours outside the pane's tmux group shows one of its windows too
  (`link-window`). A kept session would go on running the programs of a session you ended.
- tmux takes over a second to answer as the device's terminal opens, so the gateway cannot
  tell whether keeping is safe.

If iTerm2 attaches at the instant the gateway removes a session, its tabs can still close.

A gateway that stops leaves a kept session behind, and the session of a terminal it ends then
when tmux takes over a second to answer. A crashed one leaves the session of every open terminal
but one it opened while tmux took over a second to answer, or beside a setting that rules out
keeping one. The gateway looks at them again only when the next
terminal on that tmux server closes. Until then, a session you end keeps its programs
running in the one left behind, and tmux can name a crashed one's session in your panes.

A device that stops answering, off the network
or asleep, loses its terminal within 35 seconds, and the window returns to full
width. The
gateway runs the tmux at `/opt/homebrew/bin`, `/usr/local/bin`, `/opt/local/bin`
(MacPorts) or `/usr/bin`, the first it finds each time it opens its ports, the
same tmux the panel lists panes from. It reaches the tmux server the panel
listed the pane from, by that server's socket, and never starts a tmux server:
when that server has gone, the terminal shows tmux's error line and closes.
The terminal is a full tmux client on that server, not a fence around the
pane: tmux's own keys reach the server's other sessions, windows and panes, and
its command prompt, as they do on the Mac. A paired device can already type
into your panes, so the gateway filters no keys.

In the app, a card whose session runs in such a pane offers **Open terminal**
in its tray; a card without one says "No terminal: this session does not run
in a pane of this Mac's tmux." The terminal view shows the pane at the phone's
size and sends the new size whenever the view changes, as when the keyboard
comes up or the phone turns. Above the keyboard sit a key bar in two rows (Esc, ^C, Tab,
Shift-Tab and **next**, then the four arrows and Enter) and a composer, a text
field where autocorrect and dictation work. **Send** types its whole text into
the pane at once, then Enter. Text of more than one line goes to tmux as one
bracketed paste. A program that asked for bracketed paste gets the lines as
one input, with the Enter after it. For a program that did not, tmux takes the
paste's brackets away, so the program reads each line break as Enter.

**Next** closes this terminal and opens the next session's: Claude Code, then the
Codex beside it, then the next tab's, and from the last one to the first. The order
is the Mac's list as it stood when you opened the first terminal; sessions
that came since are at the end. The name at the top, the state beside it and the camera
are always those of the session on screen, and text you did not send waits with its session until
you tap **Done**. Next also works while a terminal opens or once it has ended, but not when
no other session has a terminal.

While the terminal opens, or once it has ended, the other keys and
**Send** are off and the composer keeps its text. Leaving the view, locking
the phone or switching apps closes the terminal at once, so the window on the
Mac returns to full width right away. When the terminal ends, the view keeps
its last screen, says why, and offers **Open again**, which opens a new
terminal.

The row says what stands in the way:

| The row says | What it means |
|---|---|
| `The last reading of the networks failed. Reading again every 10 seconds.` | The gateway's last reading of Tailscale and the local network failed outright, and the error shows under the line; every address's ports close, the paired devices stay listed, and it reads again every 10 seconds. A first reading shows no line while it runs. A local network read that fails reads as no local network instead, so only that address's ports close |
| `No device can reach this Mac.` | No network you turned on is here and Tailscale gives no address; the line of each way in says why it gives none. Nothing suspends: the paired devices stay listed with **Forget**, and you can still Allow or Deny a device that asked to pair. A pairing window no device has used closes, and **Pair another device** comes back once an address listens |
| `Port 47821 at <address> is held by another process.` | Another process holds 47821 at that address, and no other address listens; it tries the bind again every 10 seconds, and the paired devices stay listed meanwhile |
| `Port 47821 at <address> could not be bound.` | Binding 47821 at that address failed for another reason, which the row gives in the system's words, and no other address listens; it tries again every 10 seconds |
| `This Mac's pairing identity is unreadable.` | The key or certificate is missing, damaged or has the wrong permissions, or reading it failed, as the line under it says, and nothing listens. The gateway reads it again at every turn on and every start, so turning the setting off and on picks up permissions you fixed by hand; a missing or damaged key or certificate needs **Reset this Mac's identity…** |
| `The pairing records cannot be read.` | The gateway could not open `phones.json` or `phones.lock` in `~/.config/agents-sidebar`, for the reason shown; it reads a records file again every 10 seconds, and a lock file at the next turn on |
| `Another panel holds mobile access.` | Another process holds `phones.lock` in `~/.config/agents-sidebar`; turn the setting off and on once it has gone |
| `The last notification could not be sent.` | Apple's push service refused the last [notification](#answering-from-a-notification) or did not answer, or this Mac could not send it, for the reason under the line; the line goes once one gets through |
| `No notifications to your devices: this Mac has no push key.` | A device has Answer from notifications on, and `~/.config/agents-sidebar/push` holds no key; run `./install-push-key.sh` |
| `No notifications to your devices: agents-push is not installed.` | A device has Answer from notifications on, and the program that sends them is missing; run `./install.sh` again, which needs `swiftc` |
| `The phone gateway is not running.` | The panel cannot reach the phone gateway, so it serves no device; the row comes back by itself when the gateway starts |
| `The phone gateway and the panel are of different versions.` | The two do not speak the same protocol, and the panel refuses every device's request until they do |
| `Another panel serves mobile devices.` | A second panel is running and holds the link to the phone gateway; this one serves no device. It tries to take the link over every second, and once the other panel exits it serves devices and the line clears by itself. If the takeover fails, `daemon.log` says why |
| `Suspended: the pairing records were not saved.` | A write of the pairing records failed. No device gets through, but the panel port stays held and the paired devices stay listed; the gateway tries the write again every 10 seconds, the row says for how long, and mobile access comes back by itself once a write lands |
| `Suspended: resetting this Mac's identity.` | A Reset is under way: it has closed every port and forgotten every paired device, and the row reads so until the records save; see **Reset this Mac's identity…** below |
| `Suspended: the phone gateway is stopping.` | The phone gateway is stopping and closes its ports. A stop that did not finish holds this line, with no device listed, until the next turn on |
| `Pairing denied.`, `Pairing timed out.`, `Allowed, but the pairing was not saved.`, or a line that ends `so pairing stopped.` | The last window ended denied, expired or not saved, or at every address that listens another process held 47822 or binding it failed; **Pair another device** tries again |

While mobile access is on, the row also shows the local network of this Mac's
Wi-Fi or Ethernet. The gateway knows a network by its router's hardware and IP
address together, and reads them every 10 seconds from macOS's network
configuration with `scutil`, within 2 seconds: the Wi-Fi or Ethernet service whose
network signature names its router, and this Mac's address beside it. With two,
it reads the one `scutil --nwi` lists first. It skips a service it cannot read;
when it finds none to read, the row gives each Wi-Fi or Ethernet service's reason. It does not run `arp`: on one Mac,
`arp` printed an empty table to any process started from Python, which the
gateway is, and why is not yet known.
Behind a VPN that carries every route, the row still shows that network;
whether a device on it reaches this Mac while the VPN is on depends on the VPN,
and the panel does not tell. Under the devices and **Pair**, the row lists the
ways a device reaches this Mac, each on a line of its own. This network comes
first: its router's address, marked **This network**, with Off for devices under
it and **Turn on** at the line's end, or On and the address the gateway listens
at there, with **Turn off**. Turn on reads the
network again before it saves: if the Mac has moved to another network since
the row showed it, Turn on refuses and the row draws the new one; if it finds no network, or the read runs out of time, Turn on refuses saying why. Tailscale
comes next. The other networks you turned on fold under one line, such as
1 other network turned on; open it for each one's router's address, the date
and **Turn off**. When the gateway finds no local
network, as with no Wi-Fi or Ethernet up or none that names a router, the first
line reads No local network and says why. The
settings file keeps the list under `phone_networks`. Only Turn on and Turn off
on this Mac's panel change it: the panel refuses a settings save that names
it, a paired device's settings never include it, and turning mobile access off keeps it. If the gateway cannot read the list
in the file, the row says so under this network's line and treats every network as off. The file then keeps the list unchanged until you fix it: a save of another setting leaves it, and Turn on and Turn off refuse.

Each way's line also says where the gateway listens: at this Mac's address on the
current network while you have it turned on, and at its Tailscale address while
Tailscale runs. While the row reads suspended, a line whose address still holds
its port reads Suspended beside that address: the port serves no device then. Each address has listeners of its own. When one goes, as on Turn
off, a move to another network, a failed read or Tailscale stopping, its ports
close and every connection that came to it ends, a device's live view and
terminals included; the other address keeps serving, and the work the panel was
doing for a device goes on. The row names a bind refused at one address under
that address's line, and the other address keeps listening; the gateway
tries a refused panel port again every 10 seconds, and a refused pairing port at
the next pairing window. With Tailscale stopped or unreadable while the local
address listens, the row stays ready and Tailscale's line names its trouble, in
the warning colour. Tailscale gives no address when:

- **Tailscale is not installed:** the gateway finds no `tailscale` in
  `/usr/bin`, `/bin`, `/usr/sbin`, `/sbin`, `/opt/homebrew/bin` or
  `/usr/local/bin`, and no Tailscale app in `/Applications`. The gateway
  looks again every 30 seconds, and the
  **tailscale.com/download** button at the end of Tailscale's line has the
  daemon open Tailscale's download page.
- **Tailscale is signed out or disconnected:** Tailscale is stopped, signed out,
  exited with an error, or printed a status the gateway cannot read, whose words the
  row gives. The gateway reads it again every 30 seconds.
- **This Mac has no Tailscale IPv4 address.**

In each case only the ports at the Tailscale address close; nothing suspends.

A read that Tailscale does not answer within 5 seconds, or that cannot run, as
on a busy Mac, closes nothing at first. The gateway keeps the address it read
last, its ports and every connection on them, and Tailscale's line reads
**Listening at** that address **· Tailscale did not answer, address read … ago**
with the read's words, in the warning colour. The third such read in a row,
about 60 to 75 seconds after the first, closes the ports as a signed-out Tailscale
does. Any read that Tailscale answers ends the hold: a good one goes back to
**Listening at** alone, at the new address if it changed, and one with no
address closes the ports at once. A hold never opens a port: with nothing
listening at the Tailscale address, an unanswered read gives no address.
Each address holds at most 16 connections that have not yet shown a
paired certificate, and one device's address at most 4 of them; on the pairing
port a request holds its place until its body has arrived. In a pairing window,
5 failed attempts from one address end that address's turn in the window; other
devices can still pair in it.

While this Mac's address on a network you turned on listens, the gateway also
advertises this Mac there with Bonjour: the service `_agents-sidebar._tcp` at
47821, named for the hash of this Mac's public key, on that network's interface
alone, never over Tailscale. The record goes whenever that address's ports
close (Turn off, a move to another network, a failed read, turning mobile access
off or a Reset) and comes back when the address listens again. When Bonjour
refuses the record, the row says Bonjour could not register, that devices still
find this Mac at its saved addresses and hostname, and why. The gateway tries
the record again at every network read, every 10 seconds, and logs a refusal
once until its cause changes or the record registers. When the address stays but moves to another
interface, the record moves with it. When another
device on the network already advertises that name, Bonjour gives this Mac the
name followed by a number: the row says another device advertises this Mac's
name on this network, and the log names both.

The pairing code carries every address whose pairing port listens: this Mac's
address on the network you turned on, with its `.local` hostname, and its
Tailscale address. It also carries both port numbers, the hash of this Mac's
public key and a single-use code. The hostname is the Local hostname macOS
keeps for this Mac, read again every 10 seconds while the window is open; when
the gateway cannot read it, or reads one that is not a valid hostname, the row
draws no code, says why and tries again at the next read; a code already drawn
stays only while it carries exactly the addresses that listen. A hostname
renamed while the window is open draws the code again with the same code. When
an address joins or goes, the row draws the code again with the new addresses
and the same code; the code drawn before stays while every address on it still
listens, until the row draws the new one or the hostname read for it fails.
When no address left has the pairing port, a window no device has used ends,
and the row names the port and address refused; a window holding a request stays until the
request's own deadline. The app saves every address in the code. The panel
looks for this Mac at every one, at its `.local` hostname and at the devices
Bonjour finds under this Mac's name, all at once: the one named exactly so, and
up to 3 that Bonjour gave a number. The first to answer with this Mac's public
key wins, and the app drops the others; a device Bonjour finds counts only at
the panel port, 47821. When no address answers with this Mac's key and iOS
refused the Bonjour look or any one dial for Local Network access, the app says
Local Network access is off; while you pair, that counts as no reply, and the
checks for your answer go on until the request's deadline. Bonjour looks for 5
seconds, or 30 while a dial on this Mac's network waits on iOS's Local
Network prompt, and a look that finds no Mac ends once that time is up, or
sooner once Bonjour and every dial have ended. Pairing never uses Bonjour:
it has the code you scanned. Each dial has 5 seconds to connect, except while iOS
shows its Local Network prompt, which the app's first dial on this Mac's network
raises: those dials wait up to 30 seconds for your answer. Every dial has 5
seconds once a dial on this Mac's network has
connected, or iOS has refused one for Local Network access; until then, a look
that finds no Mac takes up to 30 seconds. With Local Network access denied,
the app says the access is off and points to Settings, Privacy & Security, Local
Network. Once connected, this Mac sends the addresses it listens on, once every
address it reads listens and, when one is on a local network, its latest read
of the hostname succeeded, and the app saves them
in place of those it had, so it learns an address that changed the next time it
reaches this Mac at any of them. When no address answers
with this Mac's public key, the app reads Mac not found, adds that on a guest or
IoT Wi-Fi devices may not reach each other, so join the Mac's network or use
Tailscale, keeps its pairing, shows Retry and Scan again, and looks again
5 seconds after each look ends; Retry looks at once. When this Mac no longer accepts this device (two connections in a row
closed before any reply, or the Mac answers "not paired"), the app says
so, keeps its pairing and waits for Retry; only Scan again removes the pairing,
since another device on the network can fake those closes. Only an address
where this Mac's key answered speaks for it: while you pair, each check for your
answer on the Mac goes first, alone, to the address where the request reached
it. When that address refuses, or the Mac ends the check there, as it does when
it stops listening at that address, the app tries the others together: this
Mac's key answering at one means the window is still open, and the checks go
first to that address from then on; with none answering with its key, it reads
as the Mac closing its window. A refusal at another address reads as Mac not
found, unless every address and the hostname refused, which also reads as the
window closed, as a refusal at a code's only address does. The gateway knows a
paired device by the certificate it paired with alone, whatever address its
requests come from. A device that pairs again with that certificate replaces
its earlier pairing and ends the work it had under that pairing.

A Forget that fails to save is retried every 10 seconds with mobile access
suspended, and the row says how long it has been trying. Turning mobile access
off and on again does not bring that device back: the next turn on removes it
from the records.

**Reset this Mac's identity…** asks first, then forgets every device, then makes
a new key, so every device pairs again. The row offers it at its foot, under the
ways in, when mobile access is ready with a paired device and no pairing window
is open, and in the warning
when this Mac's identity is unreadable. Until the
records save, the row reads suspended, resetting, and the write is retried every
10 seconds; the old key stays until then, and mobile access never comes back on
it. Turning mobile access off while it waits applies at once, and the next turn
on finishes the Reset before anything binds; a restart of the phone gateway
forgets a Reset that had not finished. A device whose Allow was still saving when you
pressed Reset is not paired.

Turning the setting on or off takes effect as soon as it is saved.

The app asks for Face ID, Touch ID or Optic ID each time it comes to the
front, or for the passcode on a device without any of those set up: that
unlocks the key that pairs it with this Mac. Five minutes without a touch locks
it again, and its screen reads Mobile Access Locked until you unlock it. Each
trip to the background locks it too, as when you switch apps or lock the
device, and it asks again when you come back. While the app is in front, iOS
does not dim or lock the screen.

The unlock button sits under the lock message in the middle of the screen.
Behind it, the app blurs the last session list and covers it with a faint
veil of the list's background colour.
You cannot tap the cards or read them with VoiceOver. The app keeps
that snapshot in memory only. Before it has a list, it shows grey shapes.

**Acting from the phone.** You can answer a question on the list card or
in its tray. On the list, choose an answer under the session or teammate
that asked. The tray stays closed and the iPad's right column stays on
the session you were reading. If the Mac refuses the answer, a note on
the list says why.

While you touch or scroll the list and for one second after you lift
your last finger, the list waits to show the newest update. You still
see your own taps right away. For 700 milliseconds after a card appears
or moves in the list, tapping an answer, a checkbox, a command, **Dismiss** or
**Restore** on it does nothing.
Scrolling alone doesn’t restart that wait. Tray answers stay available.

If unsent text in Claude Code blocks an answer, Reply, command or keys,
the note offers **Stash** on the list or in the sheet. Tap **Stash** to
put the draft aside with Ctrl+S. The phone sends nothing else. Tap your
answer or action again when you're ready. Your draft comes back after
your next message. The sheet leaves the terminal closed. You can still
tap **Open terminal** where available.

The list shows answer rows for Claude Code and Codex. Tap anywhere else
on the card to open its tray, including a subagent's line or an option you can
only read. A teammate's line, or what it asks, opens the teammate's own tray.
For omp, open the tray to see the options and answer in the pane on the Mac.
A session on [another machine](#sessions-on-another-machine) that takes no key
from the Mac says `Answer in the pane:` and why instead.

A waiting card counts the time in its pill, such as `Waiting 4m`. When the
session gave a reason for the command it wants to run, the card shows it above
the command. A turn that stopped on an error leaves `Turn failed:` and the error
in red on the card, and a Codex job that failed has a red cross and `failed`.

A resting Claude Code card shows up to three of its
[project's commands](#project-commands), and **+N** opens the whole list with a
field to filter it. A tap types the command into the session and sends it.

A card also counts what its session has going on one quiet line, such as
`3 open · 2 running · 1 scheduled`: tasks, commands and prompts. A session that
uses more CPU, memory or disk than the limits set under Rows gets an orange
`CPU`, `Mem` or `Disk` beside its facts. The tray
has a row for each of these, and a tap opens a page with the list: the open
tasks, the commands with a button to copy each, and each scheduled prompt with
its time. **Task list** and **Background shells** on the On a card page turn the
first two off. A **Cache** row says when the prompt cache has gone cold and how many
tokens the next prompt sends again.
A session on another machine shows that machine's name, a card in a worktree
says `worktree of` and the session it came from, and each of two linked cards says
`linked with` and the other's name.

The end of the task's line has the port the card's sessions listen on, such as
`:5173`, and `+2` for two more. A mark after the name says Remote Control is on.
A card that has rested for 10 minutes fades a little, and more after 30, while the
order is By attention. A report older than 5 minutes starts with `Last:`.
When a session asks something new, the list scrolls to its card.

**Order by hand.** Hold a card, then drag it onto another in the same section. It
takes that card's place, and **Order** changes to By hand on the Mac too. While
the panel groups cards by provider, it goes only onto a card of the same agent. As on the
Mac, dragging one of two linked cards unties them, and a worktree's card stays with
its main checkout's. The cards that wait for you stay in the order they asked, longest
wait first, and a card that finished unseen does not drag while Lift its card
first is on.

More than three finished subagents fold into one line with their count. Tap a
teammate's line to open a tray of its own, with its question and the actions
its session takes.

A line at the top of the list says when something on the Mac needs you: low free
disk space, a machine that is not connected, or an account that needs a login.
Tap it for the page behind it: the sessions that wrote the most, each of which
opens its tray, the machines, or Limits. A card in a [link](#linking-two-sessions) shows the link's line, as
on the Mac.

While the Mac offers to reopen
[the windows iTerm2 closed](#restoring-the-windows-iterm2-closed), the offer
sits at the top of the list, under the limits, with **Dismiss** and
**Restore**. The windows open on the Mac, and Dismiss forgets them.

VoiceOver reads the card and its subagents' lines as one button that opens the
tray. Each answer, checkbox and teammate's line has its own button, and a
teammate that waits also has an action on the card that opens its tray. While
an answer goes to the Mac, even after you tap **Retry**, the list and tray wait for the
result before you can answer that session again.

On iPhone the sheet grows to fit the message. Once it fills the screen,
you can scroll the message while the actions stay in place. On iPad the
tray opens beside the list.
Use the up and down arrows to step through cards in list order with your
search and filter applied.
Each arrow dims at its end of the list. Tap the × to close.

Under the session name, the tray shows the branch, model and context use
that the Mac reports, even if the card hides the branch or model. The task
title heads the message, followed by the last report, its age and progress
when available. When the session asks a question, the question takes the
title's place under a line such as “Waiting 4m · Claude asks”.

- Tap an answer under the question. Each row starts with the key the agent's
  prompt takes for it. A multi-select has boxes to tick. A tap
  ticks one on the phone and sends nothing, and Submit, or Next inside a set,
  sends every ticked option in one answer and stays off until you tick one.
  An option the agent recommends ends in a grey
  "(Recommended)". A tapped row shows a spinner until the Mac takes the answer,
  then a check. On iPhone the sheet closes once the Mac takes the answer to a
  lone question or a set's Submit answers; a permission prompt's Yes or No, a
  step inside a set and an answer the Mac refuses leave it open.
- In the bottom bar, **Show on the Mac** brings the pane forward in iTerm2.
  For an exited agent the Mac can resume, **Resume** takes its place and Show
  moves to **More**.
  **Open terminal**, **Camera** and **Send photo** appear where available.
- Tap **Reply** on the right to write a message across one or more lines.
  The up arrow turns orange when you enter text. It sends the text followed
  by Enter. The composer closes when the Mac accepts it. A refusal leaves
  the text in place and shows the reason. If a draft blocks the reply,
  you can tap **Stash** without leaving the composer.
  Reply is disabled for blocked and exited agents.
- Under **Ports**, **Open** opens a listener in the Mac's browser. Hold
  **Stop** to stop its process. Each says its program and how long it has run. A
  globe with `all interfaces` or an address marks one that other machines can reach.
- **Details** opens a page with what the card leaves out: the session's own name
  where the card shows another, model, effort, cost, lines changed, time since the
  start, how long it has been idle, how many subagents run, prompt cache, whether the conversation is past 200k tokens, folder, branch,
  tab title and session colour, what fills the context window, and the project's
  commits per day over twelve weeks while Commit heatmap is on under Experimental.

Tap **More** (…) for the rest of the session's actions.

- For a card partnered with another, Ask “partner” to review, while no task is
  open between the two and this card is not working, and Untie from “partner”.
- Link to…, which lists the other top-level agent cards that can link. The tray
  leaves it out while the card cannot link, for example when Link cards is off
  in Settings.
- Context reads what fills a Claude Code session's context window and shows
  the total and each category in the message. A session on another machine
  doesn't have it.
- `/compact` for Claude Code, Codex and omp, and `/rotate` for Claude Code.
- The commands the session's project defines, each with its description. Past six,
  **Commands** opens them as a list. The Project commands setting decides whether
  they show here, on the card, in both places or nowhere, as on the Mac.
- **/clear…** for Claude Code and omp, and **Close session…**. Each opens
  a dialog naming the action and session. Confirm to send it or cancel
  to leave the session alone.

A plain terminal offers Show on the Mac and, for a pane in this Mac's
tmux, Open terminal. More offers only Close session. There is no Reply.

Each request shows a note at the foot of the screen, which VoiceOver reads
out, under the name of the card it acted on, or under Settings, Panel,
Accounts and the like for one made off a card. A settings save, Context, and
the readings of the settings, History and Activity drop their note once the
Mac takes them, and leave one only when they fail:

| The note reads | What happened |
|---|---|
| `sending Close` | The request is on its way |
| `Close sent to the Mac`, `/compact sent to the Mac`, `Yes sent to the Mac` | The Mac took the request. It answers before most actions run, so look at the Mac for the result. It confirms an answer, such as Yes or an option, a reply and a slash command only once their keys are in the pane. Where the session's plugin checks prompts, it confirms a reply or the camera's **Send** only once Claude Code has taken it. The note goes after 4 seconds |
| `/compact not sent: it is waiting on you`, `Yes not sent: another permission prompt stands now` | The Mac declined, in the words the panel uses for it |
| `Reply not sent: the session's mod did not say within 3 s whether Claude Code took the prompt; look at the pane` | The Mac typed the reply and its Enter, and the session's plugin did not say whether Claude Code took it. The reply may have gone in, so look at the Mac before you send it again |
| `Yes may have happened: the phone can't read the Mac's answer (HTTP 504, "the answer was still being typed after 5 s").` | The Mac was still typing the answer's keys after 5 seconds, and goes on typing them. For a reply or slash command the Mac's words are `the prompt was still being typed after 5 s`. Look at the Mac |
| `Play sounds failed on the Mac: could not save settings to …` | The Mac tried to save a setting and could not |
| `Rebuild not sent: The Mac's panel is not running.` | The request never reached the panel, so nothing happened. Retry sends it again |
| `Close not sent: The Mac's panel is not running. Confirm Close again to send it.` | The request never reached the panel. Close and `/clear` require another confirmation in More. Stop, Switch to and Update require another hold. None offers Retry |
| `Rebuild may have happened: The Mac did not reply before the connection deadline.` | No answer came that says what happened. Look at the Mac before you send it again |
| `Close may have happened: phone access changed on the Mac.` | Mobile access changed on the Mac while the request was out, for example a Forget or a turn off. The Mac answers alike before and after the request starts, so look at the Mac first |

A note that offers **Stash** stays until you tap **Stash** or dismiss it.
Other notes for refused or unconfirmed requests stay 12 seconds.
Tap a finished note to dismiss it.
At most three show at once, the newest last.

The gear at the foot of the card list opens Settings. Its first page lists the
topics of the panel's settings sheet except Mobile access and
Uninstall: Alerts, When a session waits for you, When one finishes,
[Taskmaster](#on-a-phone), Look, On a card, Rows and Experimental. Each shows some of its current values, and a
tap opens a page with its rows. The Mac saves each change as you make it. Tap anywhere on a
switch's row to turn it. To set a number,
drag the knob along its rail; Text size has − and +. The On a card page pins a card that redraws as you
change what a card shows. Sound and Notification on the two When pages need Play
sounds and Show macOS notifications on the Alerts page, and while one of those is
off the page says so.
[Answer from notifications](#answering-from-a-notification), on the first page, is
the one setting the device keeps for itself. When the phone
cannot read the Mac's settings, the page says so and offers Read them again, and
the first page lists any setting of this Mac the phone cannot read.
At the top, Offers holds the update to a newer release and the
statusline and tab status offers from the panel's foot, each while the Mac
offers it. Hold **Update** to install the release the panel found.
Install sets up the statusline bridge, and Remove iTerm2 hooks hands the
tab status to the panel. Not now declines an offer, as the foot's does. The last three rows open pages too. History lists
the conversations written to lately that have no card, and a tap opens one again
in a new tab on the Mac; Activity shows a bar for each of the Mac's last seven days, how
the tokens split between Claude and Codex, and what each project did: its sessions,
commits, lines and pull requests. Tap a day to see that day alone, and tap it again
for the week. **Uncached** and **+ cache**
choose whether cache reads count, on the Mac's panel too. The panel says which
release the Mac runs. There, Rebuild the panel registers it again, so
iTerm2 draws it anew in every window, and two more rows open the repository and
its releases on the Mac, unless you cloned the checkout from outside GitHub.

Tap the limits card at the top of the list for Limits. While a stored account is
active, each other account that needs no login offers **Switch to**.
Hold it to log every Claude Code session in to that account. Rename gives an account a
nickname, and an empty one goes back to its own name. While Claude Code uses a
login no stored account holds, Add stores it. Read every account now reads each
account's figures again.

With two or more stored accounts, **Auto-switch** sits above them. Under it are
the switch the Mac expects next and why, the last one it made, and any model
whose limit is full on every account. With no stored account, the page shows
Claude's limits as the Mac's sessions last read them.

**Context** in a tray draws what fills the session's context window as one bar and
lists it, with how long ago the Mac read it. Tap a
category with an arrow for its largest items. A list of its own holds what
Claude Code loads only on use, which does not count toward the window.

Uninstall and Mobile access stay on the Mac, with no control in the app.

**A photo from the phone.** A paired device can send a photo to a Claude Code
session on this Mac. **Send photo** in a card's tray, and the camera beside the
terminal's composer, open a menu with a **Message (optional)** field and a
**Full size** switch, empty and off each time the menu opens, then **Take
Photo** (on a device with a camera) and **Choose Photo**. The phone draws the photo again, turned upright, and encodes it as a
JPEG with no metadata but its colour profile, so its location stays on the
phone. With Full size off, it encodes at quality 0.5 and shortens the long
side step by step from 2576 pixels down to 1024 until the photo fits in
256 KiB, the most Claude Code takes from an `@` mention; past that it says to
turn on Full size. With Full size on, the long side stays at most 2576 pixels
and the phone lowers the quality step by step from 0.8 to 0.5 to fit in
3 MiB, and past that says the photo is too large to send. The toast counts
what has gone (`sending photo 40%`), then says what the Mac did: `Photo sent`,
`Photo held; it sends when Claude's turn ends`, or `Photo typed, not sent:
<reason>`. The terminal shows the same words above its keys. The tray offers
Send photo only where the Mac would type it, but the Mac reads the session
again before it types, and its refusal is the one the toast shows. The gateway
keeps the photo in
`~/Library/Application Support/agents-sidebar/phone-photos`. For a photo of at
most 256 KiB the daemon types `@"<path>"` and a space into the session's
prompt, and Claude Code reads the image when it submits the prompt. For a larger
photo it pastes the path alone, as one bracketed paste, and Claude Code shows
the image as `[Image #1]` as soon as it arrives.

Then the Mac sends the prompt. With the session idle, it waits up to 5 seconds
for the session's plugin to report that the prompt holds the phone's photos and
nothing else, types the message after them and presses Ctrl+X Enter, Claude
Code's queued submit, which the plugin lets through only when the prompt holds
those photos and the message alone. While Claude works or waits on you, the
photo stays out of the prompt, so your answers to Claude still go in, and the
card, on the Mac and on the phone, reads `Phone photo sends when the turn
ends`. If a new turn starts in the few seconds between the Mac typing the
photos and its Enter, they stay in the prompt until that turn ends, and the Mac
holds answers meanwhile as it does for any unsent text. A turn that has gone quiet for over 5 minutes with no tool running
counts as working. A photo sent meanwhile joins the waiting one, its message
after the first. Once the session is idle, the Mac waits up to 5 seconds for
the plugin's report on the prompt. An empty prompt gets the waiting photos, in
the order they came, then the message, and the Mac sends them as above. When
the prompt holds text typed at the Mac, or a photo or shot put in without a
send, the Mac types the waiting photos after it, presses no Enter, and the card
reads `Phone photo not sent: <reason>` for 10 minutes, such as `the prompt
already held photos that were not sent`. If a new turn starts while the Mac
types them, the photos it has not typed yet stay out of the prompt; if it has
typed none, it waits for that turn to end and looks at the prompt again. The session ending or starting a new
conversation, and any change to phone access (forgetting any paired device, a
suspension, Reset, Mobile access off) end the wait with the same line, and the
Mac types none of the waiting photos. The wait lives in the panel's memory: a
panel restart forgets it, with no line, and types nothing. A photo the Mac never
typed stays in the photo folder until the 7-day sweep.
The message takes up to 500 characters and 2,000 bytes, with no control
character and no `/` at its start, which Claude Code would read as a command;
the photo buttons dim until it fits. The Mac does not send, and the toast says
why, when the prompt holds text typed at the Mac (`the prompt holds text typed
at the Mac`), when it already holds a photo or shot put in without a send (`the
prompt already held photos that were not sent`; the photo goes in after it,
unsent, though a shot sent from another phone a moment before can still go out
with it, since the Mac learns of a shot only from the plugin's report), when the session's plugin is not running or does not check
prompts (`the Mac could not check the prompt`), and when a running plugin never
reports the photo (`the Mac did not find the photo in the prompt within 5 s`).
An app with this change needs a Mac with it: an older Mac refuses its photos,
so update the Mac first. An app from before it still gets its photo typed with
no Enter.

A photo the Mac did not send stays in the prompt: tap **Reply** on the phone,
or finish the prompt at the Mac, or in the card's terminal when the session
runs in the Mac's tmux. While the prompt
holds phone photos and nothing else, the Mac types the reply after them and
presses Ctrl+X Enter, Claude Code's queued submit. The session's plugin lets
Claude Code send the prompt only when it holds those photos and the reply
alone; otherwise the prompt keeps it all and the phone shows the refusal. An image you pasted at the Mac yourself
counts as a photo until that Enter, so a reply then stays in the prompt beside
it. Words you type at the Mac count as unsent text, so the Mac refuses the
phone's **Reply** once the prompt holds them. In a session whose plugin reports
on the prompt but does not say it checks prompts, such as one still running the
plugin of an earlier release or one where Ctrl+X Enter does not reach the queued
submit (below), the path itself counts as unsent text. A session started before
the install that has not run `/reload-plugins` files no report at all, so the Mac
types the reply after the path with no check.
The Mac takes only a baseline JPEG with no
metadata but a colour profile of at most 64 KiB, up to 3 MiB and 2576 pixels a
side, one at a time per device, and refuses a photo, in the words the note shows, for:

- a photo folder that already holds 2000 photos, or one this photo would take
  past 1 GiB: `the Mac's photo folder is full`, until the oldest pass 7 days
- a disk with no room left for the photo: `the Mac's disk is full`
- a photo folder the Mac cannot open safely, such as one reached through a
  link, not yours, or with a mode other than 0700: `the Mac's photo folder is
  not safe to write`

- a Codex or omp session, since no one has measured what `@` does there, or a
  session on another machine, which cannot read a file on this Mac
- a session waiting on you (**Send photo** waits for the turn's end instead),
  exited, or with another program in front, one
  whose process is no longer Claude Code, or one whose terminal the Mac could
  not read right before it types
- a session in tmux with `synchronize-panes` on, which would copy the path to
  every pane of its window, or one whose tmux gave no answer for it
  ([A waiting card](#a-waiting-card))
- a prompt in vim mode's `NORMAL` mode: press `i` in the pane first. The Mac
  refuses a reply there too, from the phone or the panel, since typed letters
  would run as vim commands. The Mac reads the mode from the statusline bridge.
  When the bridge's latest reading of the session names no mode (no bridge, no
  reading since the session started, or vim mode off when the bridge read it),
  the Mac refuses a photo while vim mode is on in Claude Code's settings or the
  Mac cannot read those settings, and types a reply without that check. Those
  settings are `~/.claude/settings.json`;
  for a session started with `CLAUDE_CONFIG_DIR` set the Mac reads that file, not
  the session's own. Claude Code reports a switch to `NORMAL` within about a
  second, so the Mac can still type a photo sent in the second after Escape in
  the pane, and its first characters run as vim commands

A pane that closes in the moment before the stroke gets the photo refused as
`the session has gone`, and the Mac keeps no copy. If iTerm2 does not confirm
the stroke within 10 seconds, the note says the Mac's panel did not answer in
time: look at the pane, since the path may be in the prompt. The Mac then
keeps the photo until the 7-day sweep.

**Send photo** never submits while Claude works. If you submit a photo
yourself while Claude works, Claude Code queues the prompt. If Claude calls
no more tools, the photo goes in a turn of its own when the running turn
ends. Otherwise Claude gets the text without the photo at the next tool
call. A turn that starts in the moment before the Mac's Ctrl+X Enter reaches
the pane turns that Enter into such a queued submit. The gateway deletes the photo 7 days after it
arrived. An image Claude received stays in the transcript after that.

**[The camera](superpowers/specs/2026-12-10-phone-camera-loop-design.md).** Tap **Camera** in a local Claude Code card's tray to take a
shot and see the answer on the phone. The card must offer **Send photo**
and the session must be reporting to the camera. That takes a running mod
with `mark_photo` registered. Link cards can stay off.

Tap the name at the top to switch to another card. The shutter freezes the
photo. **Draw** adds orange strokes. Tap **Text**, tap where the words
go, type and tap **Done**. In **Text**, drag the words to move them or
tap them to edit them. **Cancel** drops the edit. In **Draw**, a drag
over the words draws a stroke unless you already have 12 text items.
Then it moves the words. **Draw** dims at 200 strokes. The camera warns at its
other limits: up to 80 characters and 3 lines in a text item, and a stroke of
more than 2,000 points thinned to 2,000. **Undo** removes the last stroke or text you
added. **Retake** drops the shot.

**Put in prompt** sends the JPEG, with your marks drawn in, to the card
named at that tap. The gateway keeps the shot in
`~/Library/Application Support/agents-sidebar/phone-shots`, which it counts
apart from `phone-photos`. If the card can no longer take a shot, the button dims
and the camera says why. **Full size** works as for **Send photo** and
turns off again after each upload starts. The live view comes back at once.
The shutter still works during an upload. The phone sends
one photo or shot at a time. During either upload, **Put in prompt** dims
and the camera says `Sending`. If you try **Send photo** from the tray
during a shot upload, the phone says
`Photo not sent: this phone is already sending a photo`.

The strip follows the newest shot you haven't dismissed, even if you
switch cards. **Terminal** opens that shot's session when the card has a
tmux pane. On other cards use the terminal on the Mac.

- **Sending** shows how much has gone. A refusal offers **Retake**.
  The Mac refuses a shot with `the Mac's photo folder is full` if
  `phone-shots` already holds 2,000 shots or the new shot would take them past 1 GiB.
  If the strip says the shot may be in the prompt, look in the terminal
  before trying again. **Send** stays dimmed while the Mac is unsure.
- **In the prompt** means you still need to submit it. Tap **Send**, or add
  words with the card's **Reply**, or in the terminal and press Enter at the Mac
  or in the phone's terminal.
  **Send** presses Enter once, and Claude Code takes the prompt only while it
  holds phone photos and nothing else. The Mac refuses **Send** once the prompt
  holds words you have not sent, and the camera then says `Send not sent:`
  and the Mac's reason.
- **Send** dims while Claude works, waits on
  you or has another program in front. It also dims in vim NORMAL mode
  or when the Mac cannot tell whether Claude is working. It dims too once
  the session stops reporting to the camera, and the strip then says
  `In the prompt. The session stopped reporting; send it at the Mac or from the terminal`.
- If you submit a shot while Claude works, it waits in Claude Code's
  queue. The strip says
  `Queued behind Claude's turn; it goes when the turn ends. If it does not, look at the terminal`.
  If Claude calls no more tools, the shot goes in a turn of its own.
  If Claude calls a tool, the running turn gets the text without the
  photo. No new turn starts. The strip says
  `Stopped: Claude took it mid-turn without the photo; look at the terminal`.
  Tap **Terminal** to see what Claude did.
- Under **Claude is looking**, `Sent 4 s ago` counts from the start of
  the turn. The answer card counts from the start of the upload. If
  Claude needs an answer from you, the strip says so. **Stopped** gives the
  reason. The strip also says when the session ends or disappears.
  If the session stops reporting or the Mac loses track of the shot,
  follow the turn in the terminal.

The Mac accepts **Send** only when nothing says the prompt holds unsent
text: the session's mod reports an empty box, or phone photos alone while it
says it checks prompts, or has no report on file because it could not write one,
which a toast in Claude Code says. With phone photos alone, the
mod lets the Enter through only while the prompt still holds just those
photos, and reports to the Mac within 3 seconds of the Enter whether Claude Code took it. With no report, **Send** submits
whatever the prompt holds. Once the Mac accepts
**Send**, the key stays dimmed until the Mac reports
the shot or 10 seconds pass. Before typing Enter, once any reply or **Send**
still going into that pane has finished, the Mac reads the pane again, just as
it does before typing a photo's path. A question may have
opened, or the Mac may be unable to read the terminal or the prompt's vim
mode. It can refuse even where Enter at the Mac would land. The phone then
shows the refusal in the Mac's words, such as
`Send not sent: it is waiting on you`, and **Send** works again once the
session is idle. If the
strip still says **In the prompt**, check the pane. **Reply** and the
slash commands in **More** type without that extra read.

The answer appears over the live view. Tap **Retry** if the phone could
not read it. **Open photo** shows the full text the phone received and
the shot with Claude's white marks. If the phone shows only part of the
text, read the rest in the terminal. **Save** asks for permission to add
the marked shot to your photo library. Tap **Back to camera** for the
live view. Swipe the answer down to
dismiss it. The camera keeps the last 8 shots, including dismissed ones.
The oldest goes first. Closing the camera clears its shots from the screen.
Look in the terminal for an answer that comes later.

### Answering from a notification

When a session waits for an answer while you are away from the Mac, your phone gets a
notification with the question and its answers as buttons. Tap one, and the
Mac types it. The app stays closed.

Away means you locked the Mac, or nobody has touched its keyboard, mouse or trackpad for
2 minutes. A question still open when you leave goes out then.

When [the taskmaster](#taskmaster) leaves a question to you, the notification comes once more, in place of
the first: "Left to you: The model was 74% sure, below 80%." with the question under it. The
phone gets at most 200 characters of the reason. None comes when you turned the taskmaster off or left the folder to yourself. None comes either
once the taskmaster has typed a key that brought no answer: the key may still land, so answer that one in the session's terminal.

A turn that finishes while you are away sends a notification too, as long as
**Show macOS notifications** under Alerts and **Notification** under When one
finishes are on in the Mac's settings. Only turns that end after the Mac's
keyboard, mouse or trackpad was last touched count. A tap opens the session's
card. It has no buttons. With the app open, a notification shows as a banner,
unless its session's tray or terminal is the one on the screen. Update the Mac before the app: one of them older than
the other shows every notification as "A session needs you", with no buttons.

To set it up:

1. In your Apple developer account, make a key for the Apple Push Notifications
   service, limited to the app's bundle id: a production key for a TestFlight
   build, a sandbox key for one you run from Xcode.
2. On the Mac, run `./install-push-key.sh production AuthKey_<key id>.p8` from
   the checkout, or `sandbox` for that key. It reads your team id from
   `phone-app/Local.xcconfig`, or takes it as `--team <team id>`. Keep the
   original file, because Apple lets you download a key once and uninstall deletes the copy.
3. On the phone, open Settings and turn on **Answer from notifications**. iOS
   asks for permission. If the Mac cannot send, the switch stays off and says why.

| The session asks | Buttons |
|---|---|
| A permission | Yes and No |
| One question with up to four options | Each option |
| More than four options, more than one pick, or a set of questions | None |
| An omp session, or a pane that takes no keys from the panel | None |

Without buttons, a tap on the notification opens the session's card. A long
question ends in an ellipsis.

On a locked phone, a button asks for Face ID or the passcode first. On an
unlocked one it asks for nothing, so anyone holding it can answer. That
answer is all the phone can send this way: everything else still needs the
unlocked app.

The answer goes from the phone to the Mac, over the networks turned on here or
over Tailscale. Away from both, the notification arrives and the answer does
not. When an answer does not go through, or may not have, a second
notification says so. The Mac takes one answer for each notification, and
refuses a button whose question has changed or gone. Opening the app removes
the notifications of questions that no longer stand and of finished turns you
have seen.

Apple's push service carries the notification. Apple can read the device, the app, the
time, the size, the words "A session needs you" and a code that is the same for
each notification of one session. The Mac seals the session's name, the question
and the answers, and only your phone can open them. iOS's Show
Previews setting decides whether a locked phone shows them. While the phone is
offline, Apple keeps the newest notification alone, for up to 12 hours.

**Forget** and **Reset** end a device's notifications too. Turning Mobile
access off stops them until you turn it on again. A phone that scans another Mac's
code stays registered at the first Mac until that Mac forgets it.

### Answering by voice

On an iPhone or iPad with iOS 26.4 or later, the app can read out what waits and
take your answer in English. Turn on **Answer by voice** in the app's settings: iOS asks for the
microphone, and the device downloads its speech model once. If either fails, the switch
stays off and says why. The device turns what you say into text itself.

**Answer by voice** then stands beside "Needs you" while a session waits, unless a search or a
filter hides one that does. It opens a screen that takes the waiting sessions one by one,
the one that has waited longest first:

1. It reads the question and its options. It reads a permission's command as far as the Mac has it, and
   says when a part is missing.
2. Say an option's words, its number or both, or "go ahead" or "decline" to a permission. On a
   question that takes more than one pick, say "one and three".
3. It repeats the choice and asks "Send it?". Only a yes sends it, and a no asks the question again.

"Repeat", "skip" and "stop" work at any time while it listens. A tap on an option, Go ahead, Decline, No or
Yes, send it does the same as saying it, and **Answer now** cuts the reading short. After
an answer the screen says "Sent.", "Not sent." with the reason, or that it cannot tell. A question
you answered elsewhere meanwhile takes no key.

It names a session that needs its own screen and passes over it. After a silence it
asks once more, and a second silence ends the conversation. After three answers it does not
understand it says "Skipped." and goes on, and the question keeps waiting. A
call, Siri, the close button and leaving the app end it too. The app's five-minute lock does as well, but each
answer it understands counts as a touch. When nobody waits any longer, the screen closes itself.

The device keeps a key for this that asks for no Face ID. It can read what waits and
answer it, and nothing else.

## Sessions on another machine

A pane that runs `ssh host` or `et host` (Eternal Terminal) gets a card for
the Claude Code session running on that host, once the hooks are installed
there ([docs/integrations.md](integrations.md#hooks-on-a-second-machine)).
tmux on the other machine works too, plain or `tmux -CC`. mosh does not: it
redraws the screen itself and the state never arrives.

A tab of iTerm2's tmux integration under this Mac's own name counts as this
Mac's when its tmux server is your default one, or when its socket sits in your
own tmux folder (`$TMUX_TMPDIR`, else `/tmp`, then `tmux-<your uid>`) and
answers there; a server started with `tmux -S` at another path, or under
another `TMUX_TMPDIR` than the panel's, shows as a machine elsewhere with this
Mac's name: its folder and host only.

The card shows what the session's own state says and nothing this machine
would have to look up:

- its state and timers, and how many subagents are running
- the host, as a small computer glyph and the host's name on the facts line
- its name, from the title Claude Code gives the session, as on a local
  card; the folder's name when the pane carries no such title
- a question it is waiting on, with the same answer buttons a local card has

Model, context, cost, the task line, tasks, the branch, CPU, memory and disk, the
remote control glyph and links are missing on a remote card: they are read
from files on the machine the session runs on. A Codex session on another
machine shows no card in most cases: Codex runs its hooks without a
terminal to report through.

Claude Code on a Mac reached over ssh can say `Not logged in` until the
login keychain is unlocked in that ssh session (`security unlock-keychain`).
The card then stays on `working` after a prompt, since the turn never ends.

You can focus a remote card and answer its question. An answer types one
key into the pane, a digit, `y` or Escape, never Enter, and only while all
of this holds:

1. `ssh` or `et` is what runs in the pane here, so the key goes to the
   other machine.
2. The agent held its terminal when it last reported, with no editor or
   pager in front of it.
3. The pane's title still carries Claude Code's mark. A shell prompt
   repaints the title once the agent is gone.
4. The session is waiting on you.
5. The question's options show no previews, since beside them a number only
   moves the cursor and Enter is never typed.

Otherwise the card shows no buttons and says `Answer in the pane:` with the
reason, a banner posted then has none either, and nothing is typed: a
banner's button that arrives after the checks stop holding is logged in
`daemon.log` as `answer refused`. The third check needs
the other machine's prompt to set a title. On a shell that sets none the
mark stays after the agent dies, and an answer's key can then land on that
shell's prompt line: a single key with no Enter, so nothing runs.

In a tab of iTerm2's tmux integration, an answer is also refused while the
pane's `synchronize-panes` is on, asked over that tab's tmux connection
([A waiting card](#a-waiting-card)). Plain tmux on the other machine the Mac
cannot ask: while `synchronize-panes` is on there, an answer's key reaches every
pane of that window.

A reply and a slash command from the card's menu are refused on a remote
card: `replies do not reach a remote session yet`. Resume is never offered
there. A banner for a remote session has no reply field. A
remote card cannot be linked or partnered.

A set of questions, a multi-select, or a question too long to send
shows `A question is waiting in the pane` with no buttons; answer it in the
terminal.

When the connection drops and the pane is back at a local shell, the card's
state goes unknown and it takes no answer. Under Eternal Terminal a pane
closed here can leave the session running on the other machine, where the
panel no longer sees it.

While a pane reaches another machine, a row under the **Accounts** head names
each machine: this Mac first, then the others in the order the panel lists
their first pane. A chip shows the machine's name and how many agents run
there. A dot on another machine's chip means at
least one pane here runs `ssh` or `et` to it in the foreground. A ring means
no pane does, and the tooltip then gives the card's reason, `the connection
to <host> is not in front here`. The tooltip also gives the age of the
machine's last event, by that machine's clock. The row shows only in the
open foot of a full-width panel: folded Accounts and the compact panel leave
it out.

A machine gets a chip only from what a pane already carries: an agent's
state published there, or a `tmux -CC` connection to it. A pane at a shell
over a plain `ssh host`, with no agent state and no `tmux -CC`, adds no chip.

## Card style

The settings sheet has cards for Alerts, When a session waits for you,
When one finishes, Taskmaster, Look, On a card, Rows, Experimental and Repository.
On a card starts folded and remembers whether you open it. Settings > Rows >
Show the foot's offers again restores both dismissed offers; the button
appears only while at least one offer stays dismissed.

The Look card holds Card style, Card anatomy, Follow the terminal's background,
Session colour on the tab ([The session's colour on its
tab](#the-sessions-colour-on-its-tab)), Text size, Shell names and Provider
badge. Card style picks how a session stands on the panel's background:

| Choice | What you get |
|---|---|
| Cards | Each session on a card of its own, with a gap between cards. The default |
| Hairlines | No card. A line the panel's full width runs between two sessions, and a session that waits on you or finished unseen is a band of amber or green across that width |
| Air | No card and no lines, and more room between sessions. A session that waits on you or finished unseen gets a rounded card of its own, with its ring |
| Inset rules | No card. The line between two sessions starts where the names start, and a session that waits on you or finished unseen is a rounded wash with no ring |
| Outlines | The card's outline only, a hairline, with the panel's background as its fill. A session that waits on you or finished unseen keeps its full card |
| Serenity | No card, 10 px between sessions and a faint inset line between two of them. A session waiting for input or finished unseen keeps its full card. At full width, an agent card shows its name, state, task title and progress bar. Activity shows only when it asks for input. Its facts are a remote host, high CPU, memory or disk, and context from 70%, or from Rows > Warn above if that is higher. A teammate on a long turn is one line on its card, and one waiting for input keeps its own line. The card leaves out the branch, model and effort, tab title, working-teammate count, provider badge, report age, `Complete`, `Updated` time, and the subagent, task, scheduled and shell lists, whatever On a card and Provider badge say. Details gives the model, effort, context, scheduled prompts and how many subagents run. At full width, Details also shows the provider and branch, report age, working-teammate count, and subagent, task and shell lists of up to four rows each. Compact Serenity uses the ordinary compact Details. A plain terminal under Sessions keeps its tab title, branch and host |

Hovering a session tints it in every style. In Hairlines, Air, Inset rules,
Outlines and Serenity, a session at rest in the By attention order fades instead of
sinking toward the background. A worktree keeps its fork and its stem in every
style. Cards, Outlines and Serenity draw one outline round a worktree and its session;
in the other styles the hairline after the mark column is the only line
between them. A card you drag lifts as
a card in every style. Below 120 px a session is a row in every style ([A
narrow panel](#a-narrow-panel)). Details and the settings drawer keep their
own card.

Card anatomy chooses which title leads a full-width agent card:

| Choice | What you get |
|---|---|
| Task first | The active task title under the session's name and state pill. The default for a new install |
| Name first | The session name above its task report. Saved settings keep this choice until you change it |

Task first shows a top line, the state pill, up to two lines of task title,
the question when waiting, the facts, and the reported percent and activity,
leaving the activity out when it repeats the pill's word. Over a task title
the top line names the session, then its folder in grey when the two names
differ (`login-fix · web-client`); over the session's own name it holds only a
folder of another name, and otherwise stays empty at its height. Hover the line for
the folder's whole path, or the session's name under Name first. A title longer than two
lines fades out where its second line ends and goes round to the rest, as a
long name does. The fade goes when the title starts to move and comes back
with the second line, so a line passing its place keeps its end.
Working and waiting cards also show `Updated 10 s ago`, using the newer of
the state change and task report. The top line's tooltip holds the
session name, and on a worktree card what the fork means first.
An empty or finished task falls back to the name omp gave the conversation,
then the session name, and a Codex card leads with the name Codex gave it;
a finished task shows 100%. Done still means the session
finished while you were elsewhere. Narrow cards keep their layout.

In both anatomies a full-width agent card has no colour square or working
dots, only a worktree's fork, and Name first wears the same tinted `Working`
and `No report` pills as Task first.

Hovering a mark on a card explains it. The state pill gives the state in
words, with how long it has held while working, waiting or idle, and a `Long`
pill how long the turn has run. The provider tag and the corner mark name the
agent. The branch, model and tab title chips name what they show, as in `On
branch main`, and the effort letter names the reasoning effort. The worktree
fork says its repository's card sits above, and the tasks head repeats its
counts.

## Which agent a card runs

Provider badge, under Look in settings, picks how a card says whether it runs
Claude Code, Codex or omp:

| Choice | What you get |
|---|---|
| Tag by the name | A small pill after the session name (on the top line under Task first, its glyph and name in grey), tinted in the agent's colour, with its glyph and its name |
| Icon in the corner | The glyph alone in the card's top corner. The state badge moves over for it |
| Group by provider | Cards gathered under a head for each agent, Claude first. The Order choice applies inside each group. With one agent running there are no heads. The default |
| Off | The glyph stays before the model name, as the only sign of the agent |

With a tag or a corner mark the glyph leaves the facts line, so a card says it
once. The Order choice still applies inside each group.

## Shell names

Shell names, under Look in settings, picks the face of a shell card's name
in the Sessions group, which is a path or a command:

| Choice | What you get |
|---|---|
| System | The panel's own face, as agent names have. The default |
| SF Mono | SF Mono, a size smaller, since its letters run wider |
| Terminal font | The font of your default iTerm2 profile, at the panel's size. The daemon reads it when it starts, so a profile font you change later shows after the next iTerm2 start, or a [daemon restart](development.md#the-install-and-the-port). When the panel could not read it, the choice reads `Terminal font (not read)` and the names use SF Mono |

Agent names and the rows under a card keep their face whichever you pick.

## The terminal's background

Follow the terminal's background, under Look in settings and on by default,
paints the panel in the background colour of the pane in front of iTerm2's
key window. The daemon reads that pane's profile on every refresh, so the
panel changes colour as you move between panes. A profile with separate
colours for light and dark mode gives the one for iTerm2's current theme.

Every surface comes from that colour. The panel's canvas sits .03 darker than
the terminal in oklch lightness, so the panel reads as its own plane beside
it. On a dark colour the cards sit .03 lighter than the canvas; on a light one
they sit .015 lighter than the terminal with 60% of its tint. A card at rest takes a smaller step and the lines a
larger one, and the waiting, warning and finished
washes mix into the card's colour. A colour whose relative luminance, as the
Web Content Accessibility Guidelines define it, is under .4 gets the dark theme
and any other the light one, whatever the macOS appearance is.

On a dark colour the names soften too. A session's name and its report's
title are a pale tint of the terminal colour's own hue, and on a finished
card the title takes the green wash's hue instead. A grey or black
terminal colour has no hue, so there they are a plain soft white. A subagent's
or teammate's name is a warm paper white a step below. The inks never vary by
session, a resting name stays grey, and a card waiting on you keeps its
colours.

With no pane in front, the panel keeps the last colour it read. The line under
the switch names the colour, as `Terminal background #282a36`. When the daemon
could not read it, the line reads `Terminal background (not read)` and the
panel uses its own colours in the macOS theme. Turned off, the daemon does not
read the profile and the panel uses its own colours.

## The session's colour on its tab

Session colour on the tab, under Look in settings and on by default, tints
the iTerm2 tab of every card that wears a colour, as cs gives one to a
session. The colour is Claude Code's own for that name, the one cs draws in
its session pill, at 35% over the pane's background, so the tab stays a shade
of the terminal: orange over a `#fdf6e3` background is `#f0cab2`. A profile
with separate colours for light and dark mode gets a tint over each of its
two backgrounds, and the tab shows the one for iTerm2's theme.

iTerm2 colours a tab from its active pane alone, so a tab split into panes
shows the colour of the pane you are in. A teammate nested under its lead's
card, a card with no colour or with one outside Claude Code's eight, and a
session on another machine leave their tabs alone. When one pane holds more
than one card, as inside plain tmux, its tab takes their colour only when
they all share it.

The tint goes through the session's own profile, so your saved profile never
changes. A pane whose profile already shows a tab colour of its own keeps it,
and the daemon log says `tab colour own` once. A tab you recolour or clear
after the panel tinted it, from the tab's menu or by switching its profile,
stays as you left it while its card lasts: the panel neither paints over it
nor puts anything back, and the log says `tab colour recoloured` once. A
profile that keeps separate light and dark colours but has no background for
one of them gets no tint, and the log says `tab colour no background`.

Turning the setting off, or the card leaving the panel while its pane stays
open, as after `/exit`, puts back what the tint replaced. An agent that is
killed or crashes leaves an Exited card, and its tab keeps the tint while
that card shows. A new colour for the session repaints the
tab, and what comes back later is still the profile's own. A stopped daemon
leaves the tabs as they are; the next one finds its own tints by their
colours and keeps them, repaints them or turns them off.

## A long name

A card name too long for its row fades out at the edge. Every few seconds it
slides left to show its end, and its start comes back in from the right. It
stays still when Reduce motion is on in macOS accessibility settings.
In the narrowest panel it shows its end after an ellipsis instead ([A narrow
panel](#a-narrow-panel)). Under Task first, a card at full width ends the
session's name on its top line in an ellipsis instead.

Every other line a card cuts at its edge, the task, the last report, the
branch line, a shell's command, a teammate's line, moves the same way while
the pointer rests on that line: after a short pause it slides to its end at
the same pace, rests, slides back, and goes round until the pointer leaves
it, when it slides home from wherever it was. Its fade lifts while it moves,
so the end reads whole. Off under Reduce motion too.

## Teammates and worktrees

A teammate sits under the lead that spawned it, wherever it runs, and takes the
name and badge colour Claude Code gave it. Its line has no corner for a pill:
a turn past 20 minutes puts a warm `Long 25m` at the end of its facts line
instead, and the row says so aloud.

A session in a linked git worktree of another open session's repo (a cs feature
session in `<repo>@worktree`, for example) keeps its own card, right after that
session's card, and the two draw as one: one outline round both, square
corners where they meet, and a hairline between them that starts after the
mark column. The worktree card's mark is a fork in the main session's colour,
hung from the card above by a short line. It stays a fork while the session
works, and its state shows on the badge. Every worktree of one session stacks
under it inside the same outline, a hairline before each unless that card or
the one above it wears a ring, which is then the line between them. A worktree that
waits on you, or finished while you looked elsewhere, turns amber or green on
its own part of the outline only. Its name is the
feature, the part after the `@`, since the branch has its own chip. A worktree
directory without an `@` takes its branch as its name. A directory named
`<base>@<feature>` beside a session directory `<base>` docks there by name
alone, when git cannot tie the two (a symlinked home, a main shell parked in a
subdirectory). When the main session is not open, the card stays put, under
its own name.

## A waiting card

A card that starts waiting on you, for a question or a permission prompt,
while it sits past the top or bottom edge of the list scrolls into view,
whole, with its answer buttons. A card taller than the list shows from its top.
One already fully in view stays put.

A waiting card says what it waits on, under the title: the first question of an
AskUserQuestion (three lines at most, with "+1 more" when it asked several), or
the tool a permission prompt is for and the first line of what it would run,
ending in `…` when more follow, up to 200 characters, wrapped to three lines at most across the card, under the reason the agent gave for it when it gave one (Codex's escalation
reason, Claude's command description). The line goes when the prompt is answered. An omp card shows its
question, or the tool and the command, the same way, through omp's extension,
but no buttons under them: omp draws its own prompts, so you answer in omp.
An omp session without the extension reports only that it waits, so its card
shows no question.

A Codex session whose approval policy is `never` does not wait on you, since
Codex asks nobody and a call that needs approval fails instead, so the card stays
working. A Codex session with Auto-review on (`approvals_reviewer =
"auto_review"`) does not wait on you while its reviewer rules on a shell
command either. A request for any other tool shows as waiting only once it
has stayed open 12 s, since the reviewer rules on most within seconds. A
request from a machine whose clock runs ahead of this Mac's shows at once.

Under a question the card lists its options, a button each. The one the agent
suggests, whose label ends in "(Recommended)", is tinted green. Clicking one types
that option's number into the prompt, as if you had pressed it there. The
daemon types it only while that same question still stands, and only once.
Where the options show previews, the number only moves to that option, so
the daemon presses Enter after it.

When the agent asks more than one question at once, each click moves the card to
the next question, and after the last it shows Submit answers; Cancel stays
in the terminal. The daemon types each step once, in order. Claude Code says
nothing as it moves from one question to the next, so on a Claude card each
click first moves the prompt back to the question the card shows, with the
arrow keys, and then picks. A question you answered in the terminal is then
answered again by the card's click. On a Codex card the card counts only its
own clicks: answer a question in the terminal and the card's next click
answers the question after it. Answer a set in one place.

Under a permission prompt the card shows Yes and No, each marked with the key
it types: Yes is `y` on Codex and `1` on Claude Code, No is Esc on both. Neither
agent tells the panel which options its prompt lists, and Codex's vary from one
prompt to the next, so the rest, such as "don't ask again", stay in the
terminal. The daemon types the key only while that same command still waits,
and only once.

A question that takes more than one answer shows a box before each option.
Tick the ones you want, then click Submit. A tick types nothing. Submit types
the ticked numbers into the prompt and submits them, once, while that same
question still stands. Inside a set the button reads Next, and the set ends
with its own Submit answers step. The card can't see boxes you tick in the
terminal, and its numbers would flip them, so tick in one place. A Codex card
shows these options without boxes; answer it in the terminal. Under Name first, a
card that asks drops its task line, model line and folds, so its height barely
moves; under Task first only the folds go. They come back once you answer. The
`Taskmaster answered 2` line stays.

After a click, the card's buttons stay greyed until the daemon answers it, so a
second click does nothing, and a set shows its next step only once the keys of
this one are in the pane. When the daemon types nothing for a click, the card
shows `not answered:` and the reason for four seconds unless it offers Stash.
For example, the card may say
`another question stands now`, and its buttons come back on the step you
clicked. When the question was already answered from a card, the phone's or
another panel's, the card stays spent. When another card moved a set on, the
card moves to the step the set waits on. When only some of the
keys went in, for example because the pane closed while the daemon typed them, the
card says `not answered:` and how many did, and keeps its buttons spent: answer
the rest in the terminal. When the keys are still going into the pane after 5
seconds, the daemon lost its connection to iTerm2 while it typed, or the panel
lost its connection to the daemon before the reply, the card says `answer
unconfirmed:` and keeps its buttons spent; look at the pane. A click from the
phone or another panel that arrives while an earlier one is still typing into
the same pane waits for it, so a set's steps never mix their keys. When the
question on the card closes or another takes its place, the card drops the old
one's line and stops waiting on its click, so the new question's buttons work
at once and the late reply puts nothing under it.

Claude Code holds a question or a permission prompt while its prompt box has
text you have not sent, and a key typed then goes into that text. While that
session's prompt holds unsent text, the daemon types nothing for an answer
from a Claude card, from the phone or from a banner's button, nor for
Cmd+Enter on the card. This also applies to the Mac card's `/compact`,
`/rotate`, `/clear` and project slash commands, to a phone reply or command
and to Reply on a finished turn's banner. None of them sends the draft.
A phone's photo or camera shot still goes into that text.

Phone photos alone in the prompt hold an answer, Cmd+Enter, a banner's button
and a slash command the same way: after the photos a command would be plain
text. A reply or a banner's Reply goes in after the photos instead. The daemon
types its Enter as Ctrl+X Enter, Claude Code's queued submit, and the
session's plugin lets Claude Code send such a submit only when the prompt
holds those photos and what the daemon typed: a key of yours that lands first
keeps it all in the prompt, refused as unsent text. Your own Enter goes in as
it always does. In a session whose plugin says it checks prompts, every reply
or Reply that ends in Enter waits for the plugin to say whether Claude Code
took it, an empty prompt's too. A slash command never waits, nor does a reply
that starts with `!` into an empty prompt, which Claude Code runs as a shell
command; after phone photos it reads as text and waits like any reply. The
daemon types a tab in a reply to Claude Code as a space and a carriage return
as a line break, so the reply goes in whole as one prompt. With no answer
within 3 seconds of the Enter the daemon calls the prompt unanswered: it may
have gone in, so look at the pane. For 35 seconds after the daemon began
typing a reply, a phone photo that sends itself or the camera's Send that the plugin refused or left
unanswered, each Ctrl+X Enter of yours in that session goes back to the
prompt too, unless the plugin let the panel's prompt in, and only until the
panel begins its next reply, photo or camera's Send into that session that waits
for the plugin; press Enter instead.
The plugin says it checks prompts only
while Ctrl+X Enter reaches the queued submit: not in vim mode, and not while
`~/.claude/keybindings.json` binds Ctrl+X Enter or Ctrl+X alone, names
`chat:queueSubmit` at all, even to bind it to Ctrl+X Enter as Claude Code
does by default, or the plugin cannot read it. In a session whose plugin does not say
it checks prompts, phone photos count as unsent text like any other, so the
Mac refuses a reply after them and the camera's **Send**.
On the Mac, the pane comes forward when you answer from a card, press
Cmd+Enter, choose a command or use a banner's button or Reply.
On the phone, the refusal offers **Stash** and leaves the terminal closed.
Stash types Ctrl+S in that session. It sends no answer, reply or command.
Tap the action again after the note says “Stashed.”
An answer, reply or command from the phone leaves the Mac's focus alone.

For a command, the Mac card shows `not sent: Claude Code holds this until
its prompt's unsent text is sent, cleared or stashed (Ctrl+S)`.
For an answer, the card says `not
answered: Claude Code holds this until its prompt's unsent text is sent, cleared
or stashed (Ctrl+S)`, and its buttons come back. You can send, clear or stash
the text in the terminal.

The line with **Stash** stays until the question closes or changes, the card
changes state or another message replaces the line. For Reply or keys, only
a state change or another message clears it. After you click Stash, the card
shows the result for four seconds.

On the Mac card, choose **Stash** beside the refusal to put the text or photos
aside with Claude Code's Ctrl+S. **Choose your answer again.** Stash sends
nothing. Answering the question leaves your draft stashed. It comes back
after you send your next message.

If the prompt is empty, the panel can't tell what it holds or the panel can't
confirm Claude Code still has the pane, Stash types nothing.
An earlier stash from the panel also stops a second one until your
next message. The panel can't see a Ctrl+S you typed yourself. If you already
stashed something by hand, another stash can replace it.

If you send the text while a question or permission prompt is open, Claude
Code queues it. The card keeps showing the
prompt and stays blocked. If you dismiss a question or permission prompt
with Esc, the card clears it about a second later, with Code Mode on or off. It
also clears one whose script Claude Code stopped at its time limit.

When unsent text stops a banner's button or Reply, the
panel posts another banner in its place that says the same and has no
buttons, unless you are looking at that session. A click brings the session forward.
A banner button types nothing after the agent exits or stops waiting
on that same question.

Only the session itself can see its prompt box, so the panel's plugin
reports it from inside the session. A session with
no such report gets no check, and a click there types its keys into the unsent
text: a session started before the install (run `/reload-plugins` there), a
Claude Code too old to run the plugin's mod or with mods turned off, and a
session on another machine. For an answer, `daemon.log` then gets `answer`,
the session and `no draft report`.

The daemon types nothing into a pane in tmux while `synchronize-panes` is on
for it, since tmux would copy every key to the other panes of its window.
iTerm2's own broadcast input the daemon turns off for each key it types, but
tmux's it cannot. The card says `not answered: tmux would copy the keys to every
pane of its window: synchronize-panes is on`; turn the option off in tmux and
click again. The daemon asks tmux right before it types, for a pane of iTerm2's
tmux integration (`tmux -CC`) and for a session with plain tmux in front. When
tmux gives no answer for the pane, as for a server started with `-S` outside
your own tmux folder, the daemon types nothing either, and the card says `not
answered: tmux's synchronize-panes could not be read:` and why. The same holds
for a photo from the phone, whose note shows the reason, and for a reply or a
slash command, where the card or the phone says `not sent:` and the reason. A
Reply typed in a banner and resuming an exited agent type nothing and show
nothing. Each time, `daemon.log` gets `typing refused` and the reason.

When a slash command is still going into the pane after 5 seconds, or the daemon
loses iTerm2 while it types, the card says `prompt unconfirmed:` and why instead
of `not sent:`. For Cmd+Enter it says `answer unconfirmed:`. The text may be in
the pane, so look there before you send it again. When the pane closes while the
daemon types, the card says `not sent:` and how many keys went in.

The phone says `may have happened:` for a reply or a slash command still going in
after 5 seconds. When the session's plugin does not say whether Claude Code took
a reply or the camera's **Send**, the phone says `not sent:` and that the mod did
not say within 3 s, though the prompt may have gone in. For a photo that sends
itself it says `Photo typed, not sent:` and the same reason. A banner's Reply shows
nothing then. Both times `daemon.log` gets `prompt unanswered`.

A prompt cut off before its Enter can leave its text in the prompt box. The
daemon refuses the next reply or command to that session once, so the two do not
go in as one prompt, even when you have cleared the box since. The card or the phone says `not sent: an earlier prompt was cut
off and may still be in the box: look at the pane, then send again`. On the Mac
the pane also comes forward. Send or clear the text there, then send again: the
second time, the daemon types it without asking. If the phone loses its
connection before the refusal reaches it, it says the reply may have happened
instead: look at the pane before you send anything else there. After a banner's
Reply, a new banner says `not answered:` and the same words, unless you are
looking at that session.

The list holds still while you move the pointer over it and for one second
after you stop. Press a mouse button on the list and it waits until one
second after you release it. A line you open or close on a card, a state chip
and the search field don't wait: they change the list at once.

If the pointer rests on a card that asks a question, the list keeps waiting
until the pointer leaves the card, you answer on the card or in the terminal,
another question replaces it, or the panel goes out of sight. The card
ignores clicks on answers, including Yes and No, for 0.7 seconds after it
moves so you don’t pick an option that slid under the pointer.

With the taskmaster on, a question that waits while you're away, or on Instant any
question, can get the option the agent recommended: see [Taskmaster](#taskmaster).

## Taskmaster

The taskmaster answers a question for you while you're away, or at once when you
set its wait to [Instant](#instant). The agent asks and
ends one option's label in "(Recommended)". Once the question has waited, a
Claude model reads your last prompts and the question, and says whether you
would take that option. When it's sure enough, the panel picks the option on the
card, with the key a click would type. Otherwise the question waits for you.

It never picks another option and never writes an answer of its own. It starts
off. While it's on, it covers every Claude Code session on this Mac, except in
the folders you leave to yourself
([Leave its questions to me](#leave-its-questions-to-me)).

### When it answers

These must all hold:

- The session is a Claude Code session on this Mac. Codex, omp and a session on
  another machine wait for you.
- The session itself asks. A question from one of its subagents waits for you.
- The question takes one answer and has exactly one option whose label ends in
  "(Recommended)". Questions the agent asks together get their answers only
  [when each of them can](#questions-asked-together).
- The question has waited as long as the setting says, counted from the moment
  the agent asked. On Instant there is no wait.
- No other prompt waits in the session. Beside a permission prompt, such as a
  subagent's, the question waits until that one has gone: the key could answer
  it instead.
- You're away: you locked the Mac, or nobody has touched its keyboard, mouse or
  trackpad for 2 minutes. When the panel can't read that, it takes you to be at
  the Mac. On Instant it doesn't matter where you are.
- The taskmaster has given fewer than three answers in a row in that
  conversation. A prompt you type there, or a question
  you answer yourself, starts the count again.
- The session's plugin says that its prompt box is empty. Unsent text, phone
  photos, or no report on the box leaves the question to you
  ([A waiting card](#a-waiting-card) says which sessions give no report).
- The option isn't one that [stays with you](#what-stays-with-you).
- The model picks that same option, doesn't ask to leave it to you, and is at
  least as sure as the setting says.
- The panel has saved [a snapshot](#the-snapshot) of the project's files.

Right before each key, the panel looks again at the switch, the folder, with a wait
whether you're still away, the three in a row, and whether the same question still
stands with no other prompt beside it. When you come back before the key, it
types nothing, and the next time you're away it goes on with the verdict it has,
without asking the model again. After the key it waits up to 30 seconds for the
conversation to show the answer. Without one, or with another option than the one
it picked, the answer isn't the taskmaster's. One that comes later is yours,
whichever option you picked.

Before the key goes in, [the card shows which option it takes](#the-option-it-takes).

The taskmaster judges a question once. One it left stays yours, also when the
reason has gone away. While you're away, your phone hears of it twice: when the agent
asks, and again once the taskmaster leaves it, with the reason
([Answering from a notification](#answering-from-a-notification)).

### The option it takes

Once the taskmaster has decided, the card shows its option for 0.7 seconds before the
key goes in. The option turns green, and the hooded figure comes down from the card's
edge onto it. The options still take a click in that time: pick one yourself and your
answer stands.

When the key is in, the option fills with solid green, swells once and sends out a
ring, and the other options fade. When the taskmaster stops before the key, the green
goes and the figure returns to the card's edge.

Questions asked together show the option of the first one. With Reduce motion on, the
option turns green without moving, and the figure stays on the card's edge.

### Questions asked together

An agent can ask two to four questions in one go. The taskmaster answers every
one or none: when one doesn't meet the list above, the model isn't sure enough of
one, or one stays with you, the whole set waits. The model judges each question on
its own. A set counts as one answer of the three in a row.

Two things more keep a set for you:

- **Somebody used its terminal after the questions came.** You may have picked an answer
  there already, and nothing says which, so the panel would type over it. macOS
  keeps when a program last read from a terminal, and every key moves that time,
  from the Mac, a phone, ssh or the card. Looking counts too: a click into the
  pane or away from it, or opening it on a phone, also leaves the set to you.
- **Remote Control is on in the session.** An answer you give in the Claude app may
  not show in the terminal.

The panel types a set in one go, about half a second for four questions, and finishes it
when you come back meanwhile. Only another prompt, the question going away, or a pane it can't
read or reach, stops it halfway. The terminal may then show a pick or two of its own, but nothing went to the
agent: answer on the card, which starts again at the first question. The panel can't see
a pick you make in that moment. When the answers aren't the ones it typed, they don't
count as the taskmaster's, and the agent hears that the panel can't tell who gave them.

### Instant

Set **How long a question waits first** to Instant, and the taskmaster takes up each
question as soon as the agent asks it, also while you're at the Mac. Everything else
on the list above still holds. Expect this:

- A question it's sure about gets its answer within seconds, often before you have
  read it. You still get the question's sound and notification. The card and
  [What it did](#what-it-did) say what it picked.
- Answer first and your answer stands: it types nothing into a question you answered.
- For a question asked alone, it can't tell whether you're typing in the terminal. Its
  key is the option's number, so one that lands while you write an answer of your own
  there ends up in your text.
- After three answers in a row in a conversation, the next question waits for you.
  Your next prompt there starts the count again.
- When you switch to Instant, it takes up the questions that already stand, one after
  another.

### What stays with you

It may decide what can be undone on this Mac, and a merge into the local main
branch once the tests have passed. Two checks keep the rest with you, and either
one is enough:

- The model says what the recommended option does: it can be undone, it merges
  into the local main branch, or it's yours to decide. A push, a release, a
  deletion, spending, using credentials, sending or posting something and
  granting a permission are yours, and so is anything you can't take back.
  A merge counts only when the agent's own text says that the tests passed on
  that code.
- The panel looks for a word in the recommended option's label, whatever the
  model says: push, publish, release, deploy, ship, delete, remove, drop, wipe,
  destroy, erase, purge, uninstall, upload, `rm`, spend, buy, pay, purchase,
  subscribe, credential, password, token, secret, keychain, login, send, post,
  reply, email, Slack, tweet, force, PR, pull request, GitHub, remote or origin,
  in their other forms too, such as `pushing`, `redeploy` or `deploy_prod.sh`.
  It looks in that option's description too, for fewer words: push, publish,
  deploy, send, PR and pull request. There, one right after a "no", "not", "never",
  "nothing" or "without" doesn't count, so a description that says "Nothing pushed"
  is fine. In the label it counts. It looks before it asks the model.

A sentence of [your extra prompt](#your-extra-prompt) that begins with "You may" can
allow one of these actions by its name. A permission prompt never reaches the taskmaster, since it isn't a
question.

### Your extra prompt

**Extra prompt** in Settings > Taskmaster holds your own words: what you prefer, and
what to leave to you. It takes up to 2,000 characters, one text for every project,
and the model reads it before every answer. Click **Edit**, or **Add** on an empty
one, and type. Only **Save** saves it. Text you haven't saved stays in the box when
Settings closes, until you cancel or the panel's page loads again.

A sentence that begins with "You may" or "You can" also allows an action that otherwise
[stays with you](#what-stays-with-you). No other sentence does:

> Prefer the smaller change. You may push feature branches. Leave main to me.

With this text, an option "Push feat/calendar" can get its answer, and "Push main"
waits for you. Two checks decide, and both must pass:

- The model says that a sentence of yours allows what the option does, and copies
  that sentence.
- The panel finds the sentence in your text and looks in it for the word that
  stopped the option, in any of its forms: `push` covers `pushing`. It then reads the
  option's description for its whole list too, so "Push the fix" that also deletes
  something needs both words in what the model copied. The words remote, origin and
  GitHub count there as well. A permission to push covers them when the option
  only pushes there, as in "Push to origin". "Delete the branch on origin" needs "origin"
  in what it copied.

"Always say yes" allows nothing, since it names no action, and "You may publish"
doesn't allow an option that says release. Only your text counts: an agent or a web
page that says you allowed something changes nothing.

Give each permission a sentence of its own, and what you keep another one: "You may push
feature branches. Never push to main." These allow nothing:

- "Pushes are fine", and a list under "You may:". Each item needs its own "You may".
- A sentence that holds a question mark or a "no", "not", "never", "don't", "but",
  "except", "unless", "until", "without", "ask", "approve", "to me" or a word like these:
  "You may push, but never to main" leaves every push to you. "You may push without
  asking me" does allow it.
- A sentence before one that begins with "but", "except", "unless", "only" or "not".

End your sentences with a full stop: a line that begins with a small letter goes on with
the line before it.

Your text never lifts these:

- An option the agent didn't recommend is never picked. When your text speaks
  against the recommended one, the question waits for you.
- A merge into the local main branch needs passed tests, also when the option pushes
  after it. In an option that your text allowed, a rebase, a squash, a cherry-pick,
  landing a branch and pulling one in need them too.
- The model must still be as sure as you set, and everything under
  [When it answers](#when-it-answers) still holds.
- An action that the model says is yours, in an option with none of the panel's
  words, waits for you. The panel has no word to look for in your text.

An answer that a sentence allowed shows it as `Your words: “…”` on
[the card](#its-answers-on-the-card) and under [What it did](#what-it-did), and the agent
gets it with [its note](#what-the-agent-hears). When you change the text while the model
judges a question, the panel judges it again with the new one.

### Its settings

They are in Settings > Taskmaster. The last four hide while the first is off.

| Setting | Starts at | Range |
| --- | --- | --- |
| Taskmaster | Off | On or off |
| Model | Opus | Opus, Fable, Sonnet or Haiku |
| How sure it must be | 80% | 60 to 95%, in steps of 5 |
| How long a question waits first | 10 minutes | [Instant](#instant), 5, 10, 15 or 30 minutes, 1 or 2 hours |
| [Extra prompt](#your-extra-prompt) | Empty | Up to 2,000 characters |

You change them on this Mac or on [a paired device](#on-a-phone). The model runs through `claude -p` on the login
Claude Code uses. It gets no tools, hooks or settings of yours, and no API key
from your environment.
The README says what the model gets, under
[What it reads, and where it goes](../README.md#what-it-reads-and-where-it-goes).

### Its icon

A hooded monk with a visor sits at the foot of the panel, before the release
number. A click turns the taskmaster on or off, the same switch as in Settings.

| State | How it looks |
| --- | --- |
| Off | Grey hood, dark visor |
| On | Green hood, white visor, and a green **ON** badge beside it |
| Deciding on a question | The same, and a light runs along the visor. With Reduce motion on, the light stands still in the middle |

A [compact panel](#a-narrow-panel) has no room for the badge and shows the hood alone.

Right-click it for [what it did](#what-it-did). Hover it for the state, how long
a question waits first, or the session it's deciding for. It stays grey and takes no click until the panel has heard from
the daemon. When the daemon can't save the change, the icon doesn't change and
the reason shows beside the release number.

While it's on, the same figure sits on your list and watches it. It sits on
[the option it takes](#the-option-it-takes) while the card shows it, or else on the
card of the question it's deciding on, or else on the first card with a question
or permission prompt open, or else on the first card. A teammate's question counts
on its lead's card. A question in a project you kept for yourself doesn't draw it.
It turns its face to the pointer while you
move it over the panel, and looks down at its card once the pointer leaves or
rests for 4 seconds. Every 5 seconds it blinks, and while it's deciding the light
runs along its visor too. A click goes through it to the card. With Reduce motion
on, it doesn't turn, blink or glide from card to card, and the light stands still.
A compact panel doesn't show it.

### What it did

Right-click the icon for the last 7 days: a card per project folder, the one with
the newest decision first, and on each card the questions that waited, newest
first.

| Mark | What it means | Under the question |
| --- | --- | --- |
| Tick | It answered | The option it took and how sure the model was |
| Person | It left the question to you | Why, in a few words. [All the reasons](#why-it-left-a-question-to-you) |
| Question mark | iTerm2 or the panel stopped while the key went in | That the panel stopped |

Click a question to read it whole. Below it are the other questions the agent
asked with it, the recommended option when you got the question, and the model's
reason. An answer also has [**Go back**](#its-answers-on-the-card) while its
conversation is open in a pane. After a `/clear`, or once you close the
session, the answer has no button.

A card has the name of the session open in that folder, or the folder's own name.
Lines written before the panel recorded folders sit under `No folder recorded`
when nothing else names their project.

Close the view with its X, Escape, a click outside it or another right-click. It
shows the same with the taskmaster off. A paired phone lists it on
[its own page](#on-a-phone).

### Its answers on the card

A card whose questions it answered shows `Taskmaster answered 2`, the number of
questions, until your next prompt in that session. A teammate's answers show on
its lead's card, with the teammate's name, but not on a [compact panel](#a-narrow-panel). Click the line for each answer: the
question, the option, how sure the model was, its reason, and the sentence of
[your extra prompt](#your-extra-prompt) that allowed it, if one did. A panel narrower
than 120 px has no room for the line.

**Go back** under an answer types a prompt into the session. It says that you
disagree with that answer, on which branch and commit the project stood before
it, where the snapshot is and where the local main branch stood. It asks the
agent to go back to that state and ask you again, and to explain the work done
since before it discards any. For an answer that your extra prompt allowed, it
also asks the agent to say what that sent out of this Mac. The agent does the going back, not the panel. The
prompt is one like any other, so the panel refuses it while the session waits on
you, after its agent has exited or while its prompt box holds unsent text. The
card then says `not sent:` and why, and you can click again.

Go back counts as your own prompt. Once it's in, the line leaves the card with
every answer on it, and the count of three in a row starts again. The answers
stay in `taskmaster.jsonl`.

### Leave its questions to me

Right-click a Claude Code card and choose **Leave its questions to me** to keep
the taskmaster out of it. A tick marks it while it's set, and another click
takes it back. The menu has the item while the taskmaster is on, and on a card
where it's set, also while the taskmaster is off.

The panel keeps the choice by folder, not by session. Two sessions in one folder
share it, and a session you open there later has it too. It holds in the folders
below as well, and taking it back on a card below takes it back for the whole
folder. A worktree, or another repository below, is a folder of its own.

### On a phone

The iPhone and iPad app has the same controls, and a change made on either shows
on both.

- The hood sits in the bar at the foot of the list, between the search field and
  Settings: grey while the taskmaster is off, green with an **ON** badge while
  it's on, with a light along the visor while it decides. The badge gives its
  room to the search field while you type there or have a filter on, and to a bar
  under 360 points wide.
- A tap on the hood opens the taskmaster's page. It never turns the taskmaster on
  or off: the switch at the top of the page does. The same page is under
  Settings > Taskmaster.
- **How it decides** has the model, how sure it must be and how long a question
  waits first. You can change them while the taskmaster is off too.
- **Extra prompt** opens a page with [your text](#your-extra-prompt) in a large box.
  Only **Save** sends it to the Mac. Go back or close Settings first, and the row says
  `Not saved yet:` with the start of what you typed. It stays until you save, cancel
  or quit the app.
- Below it are [the last 7 days](#what-it-did), a card per project folder. Tap a
  question for the other questions asked with it, the reason and **Go back**. The
  page reads them again every 5 seconds while it's open. When a read fails it
  says why and keeps what it read before.
- A card says `Taskmaster answered 2`, and its tray lists each answer with
  **Go back**.
- **Leave its questions to me** is under More in a card's tray, for the same cards
  as on the Mac.
- The figure sits on your list too, on the card that asks. With no question open it
  sits on the list's first card, which can be another one than on the Mac, since the
  app groups cards by what they are doing. It blinks but doesn't turn to follow you.
  [The option it takes](#the-option-it-takes) shows on the card as on the Mac.

### What the agent hears

With the answer, the agent gets a note from the plugin's hook on who gave it:

> The panel's taskmaster gave this answer to “Which icon?”, not the owner: the
> recommended option, 86% sure. The owner lets it decide what can be undone and
> merges into the local main branch. It is not the owner's word for a push, a
> release, a deletion, spending, credentials or a message.

When a sentence of [your extra prompt](#your-extra-prompt) allowed the answer, the note
quotes it and limits the rest:

> The owner's standing instructions allow it: “You may push feature branches.” Beyond
> that, it is not the owner's word for a push, a release, a deletion, spending,
> credentials or a message.

For questions asked together the note says "gave these answers", names every question and
says "the recommended option of each, 81% sure or more". It quotes each sentence that allowed one.

When the hook can't tell whether the taskmaster's key gave the answer, as when
you picked another option while it typed or the question still stood long after
the key, it says so instead: "The panel cannot tell who gave this answer to
“Which icon?”: its taskmaster may have, and not the owner." With no such note, the answer is
yours.

### The snapshot

Right before it answers, the panel saves the project's files as a git commit in
the project's own repository, under `refs/agents-sidebar/taskmaster/`. The commit
holds the checkout or worktree the session works in, from its top folder down,
with the files git doesn't track yet. The agent's files, index and branches stay
as they are. Without a snapshot there is no answer, so a session outside a git
repository, or in a folder that its repository ignores, keeps its questions for
you.

A changed or untracked file is in it byte for byte. A file git calls unchanged is
in it as git keeps it: one with CRLF line ends that git normalizes comes back
with LF, and a Git LFS file as its pointer. A line-end or encoding rule in
`.git/info/attributes` still changes what git saves. No hook and no filter of
yours runs, a submodule's own included. Your edits to a file marked `assume-unchanged` are in it, and those
to a `skip-worktree` file aren't. A snapshot holds no ignored
files, no other repository inside this one, and nothing outside that top folder.
Of a submodule it holds the commit that's checked out there, not your edits in it.

The panel keeps the last 50 in each repository and deletes older ones. A plain
`git push` sends none of them, but `git push --mirror` does. To list them, the
newest last, and to see what one holds beyond the branch's last commit:

```sh
git for-each-ref refs/agents-sidebar/taskmaster
git show --stat <commit>
```

Uninstall leaves them. The README has [the command that deletes them](../README.md#install).

### Why it left a question to you

The panel writes each decision as a line of JSON in
`~/.local/share/agents-sidebar/taskmaster.jsonl`, which your user alone can read:
the time, the conversation, its file and its project folder, each question with its
recommended option, the model's sureness and reason, the sentence of your extra prompt
that allowed it as `rule`, and the snapshot. Questions asked together share a line. Each answer has two lines: one with
the `outcome` `typing` right before the key, then one with `answered` or
`left`. Where `typing` is the last, iTerm2 or the panel stopped while the key went
in, and the panel doesn't try that question again. When the conversation shows
the recommended option as the answer within 30 seconds of that line, an `answered`
line follows. A line with `left` has the reason in words in `reason` and a
short name for it in `code`:

| `code` | Why it's yours |
| --- | --- |
| `begun` | Questions asked together: somebody used their terminal after they came, or the panel can't tell |
| `remote` | Questions asked together while Remote Control is on in the session, or the panel can't tell |
| `set` | Questions asked together, in lines from before the taskmaster answered those |
| `multi` | The question takes more than one answer |
| `recommendation` | It has no recommended option, or more than one |
| `malformed`, `card` | It lacks a part, two questions asked together have the same text, or the card doesn't show it whole |
| `word` | The recommended option's label or description has one of the words above |
| `owner` | The model says the option does something that is yours to decide |
| `rule` | The model quoted a sentence that isn't in your extra prompt, or one that stands in it twice |
| `instructions` | You changed the extra prompt right before the key. This line isn't final either: the panel judges the question again |
| `tests` | It merges, or lands commits another way under your extra prompt, and the agent didn't say that the tests passed on that code |
| `different` | The model picked another option |
| `leave` | The model asked to leave it to you |
| `unsure` | The model was less sure than the setting asks |
| `limit` | Three answers in a row already |
| `later` | You came back, another prompt came up, or the card didn't show the question for a moment, right before the key. This line isn't final: the panel looks at the question again |
| `back`, `prompt`, `hidden` | The same three, after the first key of a longer answer: one with previews takes a digit, then Enter, and questions asked together take one or more each. Your return doesn't stop those |
| `unanswered` | The key went in, or iTerm2 didn't confirm it, and no answer came of it within 30 seconds. It may still land, so answer that one in the session's terminal |
| `failed` | Something else went wrong before the key; `reason` has the error |
| `box`, `draft` | The panel can't tell what the prompt box holds, or it holds text or photos you have not sent |
| `git`, `ignored`, `size`, `changed`, `snapshot`, `snapshot_timeout` | No snapshot: git refused, the repository ignores the session's folder, the changed and untracked files come to over 200 MB, the branch or its commit moved meanwhile, the panel couldn't read or write a file, or it took over 60 seconds |
| `timeout`, `binary`, `exit`, `error`, `output`, `reply` | The model took over 60 seconds, didn't run, failed, or gave no answer the panel can read |
| `transcript` | The panel couldn't read the conversation |
| `off`, `folder` | You turned the taskmaster off, or left the folder to yourself, while it decided |
| `gone` | You answered or dismissed it, or another question replaced it, while the panel typed |

Any other `code` is the card's own reason for not taking a click, such as
`tmux_synchronized`. The list is in
[docs/development.md](development.md#the-install-and-the-port).

Some questions leave no line: a subagent's, and, until the panel is about to type,
one you answered first, one you came back to, one that waits beside another
prompt and one its card doesn't show at that moment. `daemon.log` in `~/.claude/agents-sidebar-status`
gets `taskmaster answered` or `taskmaster left` with the session and the `code`,
and `taskmaster set aside` with the error when something else went wrong, such
as a question whose tool call the hook can't name, or a record the panel can't
write. No answer goes in that the record can't hold.

### Its limits

- The model can be wrong. Its sureness is its own estimate, and taking the
  option you would take doesn't make the option right.
- It reads the agent's text and the question, which can hold words from a file or
  a web page that try to steer it. All it can do with them is take the
  recommended option or leave it, and the panel looks for its words whatever the
  model says.
- The panel looks for its whole list of words in the label alone, and for six of them in
  the description. An option labelled "Finish it" whose description says that it
  deletes gets past them, and then only the model can keep it for you.
- Once your extra prompt allows an action by name, only the model decides what it
  covers. With "You may push feature branches", nothing but the model keeps a push to
  main for you, and text it reads from a file or a web page can try to talk it round.
  Allow little, and say what to leave to you.
- The panel reads a permission by itself. "You may push. Scratch that." still allows a
  push to it, and then only the model can tell. Delete a sentence that no longer holds.
- A snapshot gives back files. It undoes nothing the agent did elsewhere, such
  as a database or a server.
- It runs Claude Code from `~/.local/bin/claude` alone. With none there, it
  leaves every question to you.
- Nothing trims `taskmaster.jsonl`. Uninstall deletes it.

## A narrow panel

Below 192 px the panel turns compact, and it turns back above 208 px, so a
panel dragged across the line does not flip on every pixel. The width is the
panel's over Text size, so a larger text size turns it on in a wider panel.
No setting turns it on or off.

A compact agent card is its name, then a line with its state badge, `+2`
for two running subagents, and one alarm word at most: `cpu` or `mem` while
its processes are heavy, else `disk` while its folders are, else `ctx 87%` once the
context reaches 85%. Under
that line it shows only what the state needs:

| State | Under the badge line |
| --- | --- |
| Waiting | The question, or the tool and the first line of its command, ending in `…` when more follow, up to 200 characters, over three lines at most, then the answers stacked, each the card's full width. The suggested answer stays green and drops "(Recommended)" |
| Working | A green `Working` outline, what the session is doing over two lines at most, and a thin bar from its own percentage. Past 20 minutes the badge reads `Long 25m` |
| Silent | A working session whose report has gone stale: a grey `Silent 6m` outline and its last words after `Last:`. No bar |
| Done, Idle, Exited | Nothing more. An exited card keeps its Resume button |

In every state a card also keeps its `Taskmaster answered 2` line.

Teammates get no lines. One waiting on you puts its gate on its lead's card,
under its colour and name, with its own answers, and the lead's badge reads
Waiting while it does. The arrows and Cmd+Enter reach that gate as they reach
a teammate's line. The facts line, the agent's tag or corner mark, the port
pill, the subagent rows, the task list and the background shells stay off the
card.

Waiting on you goes from the foot, since each waiting card carries its own
question. Accounts is one line: the account your sessions run on, its fullest
window as a bar and a figure, and the time to its reset once that window is
tight, at 80% or within 30 minutes of the reset. Like a folded tile, it passes
over a model limit full on every account for the next limit with room. Hover
the line for every window, and for when a model passed over returns. A switch Auto-switch would make soon gets a line of its own. Codex
gets a line of the same shape only while its own fullest window is tight. The
chevron opens the whole Accounts. Clicking Accounts or the free space in the Accounts head folds it back to one line,
and so does the panel narrowing again after it has widened. Without an active
account, or when the account store fails, the foot keeps its full layout.

The low-disk warning gives the free space alone. The word `disk` on a card opens
no list; Details gives the figure and the folder or file that took the most.

The Accounts head takes the hover tint and keyboard focus ring across the row
on the same 24 px band as History's head, 3 px above and below its own 18 px
head.
Its switch and chip stay separate from the fold target. The tint drops over
the switch, and clicking **Auto-switch** changes the switch too.

Below 120 px, and back above 136 px, a session is a row, not a card, with a
hairline between rows: its colour square and its name, the badge across the
row, then what the session is doing or asks. A session in no known state reads `No
report`. A long name keeps its end after an ellipsis, since names that share
a start differ at the end. Two sessions under one name show an ellipsis and
the last four characters of their branches after it, or `·1` and `·2` when the branches
don't tell them apart. The subagent count and the Remote Control glyph go. A
row has no answers: a click brings its pane forward, and you answer there.
The foot is the chevron and a hairline for the window the one-line foot shows, with its
figure only once the window is tight. The bar drops the release number and
keeps the taskmaster's icon, reload and the gear; an update on offer still shows, its Update button
on a line of its own above them.

Details, from the right-click menu, works at every width and still shows the
model, the context and the CPU, memory or disk figure. The branch, the subagent
rows, the task list and the background shells come back once the panel is
wider. In Serenity, these return in Details rather than on the card.

## What fills the context

Pick Details from a Claude card's right-click menu: its details card opens
and stays until Escape or a click elsewhere. Every row on it explains itself
on hover: a gauge says what its figure measures and when the window resets,
CPU and Memory name the program using the most, Disk the folder or file that took
the most, and each flag says what it stands for. Context breakdown then runs Claude Code's own
`/context` on a throwaway fork of that conversation: hooks off, nothing saved,
no model call. It takes a few seconds, and the result stays in the card until
you read it again. It needs Claude Code 2.1.299 or newer: an older one prints
a list the panel does not read, and the card says `claude printed no JSON
object`.

The bar is the whole window: the conversation, system and tools, memory, and
agents and skills in their own colours, then the reserve kept free for
compaction, hatched. Under it every category has a row with its own bar. The
deferred tool rows sit apart, since Claude Code loads them only when a tool
runs and does not count them. Only the conversation's rows are this
session's own; the rest are what a new session in the same directory would
load now. The figures are `/context`'s estimate, so they can differ from the
Context percentage above them, which Claude Code measures on each turn.

Custom agents, Memory files and Skills open on a click to show what is in
them, biggest first: each memory file by its path, each agent and skill by
name, eight of them with a bar each and one line for the rest (`358 more,
5k, 292 under 20 each`). MCP tools in the line about what loads on use opens
the same way, one row per server with its tool count, since that is where
`/context` counts them. The other rows have no parts to show. A list
`/context` prints in a shape the panel cannot read still opens, and says why
in its place; the rest of the breakdown stands. A row stays open through a
fresh read, and a card grown taller than the panel scrolls inside.

## Disk space

A card wears a `Disk` chip while the session's folders hold 5 GB or more of files
from the last 24 hours. Settings, Rows, Disk heavy at
moves that limit. Details gives the figure and the folder or file that took the most.

The chip is a button. A click or Enter opens what the session wrote: the total as a
strip of shares, then up to five folders or files of 0.1 GB or more, the largest first. Each gives its
colour in the strip, its last write, its size and the folder around it. A folder that
holds most of another one's space stands in for it, so the list names `perf-stage0`
rather than its scratchpad; everything in `.git` stays one entry. A long location
loses its middle, and a hover gives the whole path. **Finder** selects the entry in Finder, and
opens a folder such as `.build`, since Finder hides those. When Finder cannot show an
entry, the reason stays under it, such as `no longer there`. In a panel under about
300 px wide the button shows only its icon. The last line adds up the rest.

Opening the list puts the focus on its first **Finder**, and Escape gives it back to
the chip. A click elsewhere, a question on the card or scrolling the chip out of view
closes the list too.

What counts is every file changed in the last day in the session's project folder,
and for Claude Code also in its scratchpad and in the temporary folder Claude Code
keeps for that project, where earlier conversations may have left theirs. A repository
counts too when a symlink directly in the project folder points at its top folder. A
change to an old file counts the whole file. Two sessions in one folder share its figure
and the project's temporary folder, with every scratchpad in it. A scratchpad kept
elsewhere counts only for its own session.
The chip goes out a day after the writing stops, or within about ten minutes of a
cleanup: the daemon reads the folders at most every ten minutes.

It does not count:

- anything outside those folders, such as a checkout the project folder does not link to,
  or Xcode's DerivedData
- Claude Code's transcripts, and caches that projects share
- a scratchpad from before a `/clear`, when Claude Code put it where nothing names
  the project
- the home folder itself, and folders on another disk
- a folder so large that reading it takes more than 20 seconds of processor time,
  such as one that holds all your projects: a session there, or one whose project folder
  links to it, shows no disk figure, and the daemon does not read the folder again while
  such a session is open
- files and folders the daemon cannot read, which `daemon.log` reports once
  ([troubleshooting](troubleshooting.md)); when it cannot read the project folder
  itself, the card shows no disk figure
- sessions on another machine

When the Mac has less than 50 GB free, the panel's foot gives the free space and
names up to three sessions whose folders took the most in the last 24 hours, from 1 GB
up. It names one session per project folder, the first on the panel. Pick one to bring its pane forward. The warning goes once there is a tenth
more than the limit again. Settings, Rows, Low disk under moves it. The figure is what
`df` calls available, so space macOS would free by itself is not in it. Both figures
are in GB of a billion bytes, as Finder shows them.

## Sounds

Settings > Alerts holds Play sounds and Volume. The Sound switches under
When a session waits for you and When one finishes choose which events play
a sound. They hide while Play sounds is off.

The daemon notices each change as it reads the sessions and plays the sound
itself, so sounds, banners and the focus move come whether or not the panel is
open in any window, and each moment plays once, even for a session shown in
two panes (two tmux clients on it). A setting takes effect on the
next change, in every window. At most two sounds play at a time. Each alert,
and any problem playing one, is written to `daemon.log` in
`~/.claude/agents-sidebar-status`.

## Banners

Settings > Alerts > Show macOS notifications enables banners. Each event card,
When a session waits for you and When one finishes, has a Notification switch.
Those switches hide while Show macOS notifications is off.

The banner carries the question, or the first line of what a permission would run, and the line under the tab the first 60 characters of it. A token, key or password in a command is masked. The banner uses the session's name as the card shows it. The panel posts nothing for the session you are looking at, meaning the session in front of its window
while iTerm2 is the frontmost app. A session in another tab of the same window
still gets one, since that is exactly when you can't see it.

A session has one banner at most, and going back to work takes it down, as
does closing the session. A click brings the session forward; when it sits in
a hotkey window that has rolled away, the panel presses the hotkey first, as
[Focus](#focus) describes (System Events needs leave to send keys). Banners
need the app that `install.sh` builds. A
banner plays no sound of its own; the sound switches are separate. A session
waiting on something other than a question or a tool it wants to run says it
"needs you".

macOS shows a single action inline and folds two or more into an Options menu,
so a question is always a menu. The banner sends keystrokes only while its question is still open, so a prompt you already answered in the
terminal gets nothing, and none while a Claude session's prompt holds unsent
text ([A waiting card](#a-waiting-card)). A Reply to a finished turn types nothing once the
session waits on you, its agent has exited, another program is in front of
its agent, or tmux would copy it to other panes ([A waiting card](#a-waiting-card)). omp sessions get
no banner from the panel, since omp posts its own.

## A finish you have not seen

A banner lasts five seconds. A card whose turn ended while you were not
looking at that session wears a green Done badge in place of Idle until you do.
Looking means the same as for banners: the session is in front of its window
while iTerm2 is the frontmost app. The sound and banner switches don't change
it, and omp cards get it too. With Mobile access and both notification switches
on, a turn that ends in that session while you are
[away](#answering-from-a-notification) counts as unseen too.

The When one finishes card in settings adds three marks to that badge,
each its own switch, and the tab says `done` under its title
([The status under a tab](#the-status-under-a-tab)):

| Setting | What you get | Default |
|---|---|---|
| Lift its card first | In every order, the cards that wait on you come first, then the ones that finished unseen, then the rest, each run in the order it had. By attention heads the finished ones `Done`, above `Working` and `Idle`. A card moves only when its state changes, and a lead brings its teammates and worktrees with it; a docked worktree or a linked partner that finished lifts the block it sits in | On |
| Green wash | The whole card in the panel's green, its name in the full ink, under the amber of a question in weight | On |
| Done as the pane's badge | The word Done as iTerm2's badge in that session's pane, in the panel's green at about a third, large and faded. Its size, font and position are your profile's Badge settings: iTerm2 lets a session change only the text and colour. A pane whose badge already says something keeps it, and the daemon log says `badge busy` once | On |

The badge goes through the session's own profile, so your saved profile
never changes; what it replaced comes back when it clears. Inside
iTerm2's tmux integration every tmux pane is its own session and the mark
lands on the right one; inside plain tmux one pane hosts several, and the
mark covers the whole pane. A daemon that starts finds a badge reading
exactly `Done` left by the daemon before it and clears it.

Going to the session from its card, or a banner or a block bringing it
forward, takes the mark off at once. Moving to the session inside iTerm2 takes it off at the next
reading, within two seconds. A new prompt takes it off, and so do a `/clear`, a
block, an exit and closing the session. A Stop hook that runs a command and briefly
flips the session back to working does not, since that is not a new turn.

The marks live in the daemon's memory, so a daemon restart clears them. A
turn that went unknown before it ended is not counted as finished. Two panes
showing one conversation each keep their own mark.

## The status under a tab

An agent's tab shows what its session is doing under the title, in the
panel's words:

| The card says | Under the tab | Dot and text | Detail |
|---|---|---|---|
| Working | `working` | iTerm2's own working orange | What the agent says it is doing, when it says |
| Waiting on you | `needs you` | Blue, so it never reads as working's orange | The question, or the tool asking for permission and what it wants, else what it was doing |
| Done (finished while you looked elsewhere) | `done` | The panel's done green | Nothing |
| Idle | `idle` | The panel's grey | Nothing |
| Exited, no report | Nothing | Nothing | Nothing |

The number beside the word counts running subagents and background shells. A
teammate's pane shows working and needs you but never done or idle, as on the panel.
The panel writes remote sessions' tabs as it writes local ones. When one pane
holds more than one agent, as inside plain tmux, its tab shows the one that
most needs you.

Settings > When one finishes > **Status under the tab title** turns this on and off
(default on). With it off, or when the panel stops, the words come off the
tabs. A daemon that died without taking them back finds its own words at its
next start, by their colours, and corrects them.

iTerm2's Claude Code integration writes the same line from hooks of its own,
`cc-status` in `~/.claude/settings.json`. While those hooks are there, the
panel leaves Claude tabs to them and writes only Codex, omp and remote tabs,
and the foot offers **Remove iTerm2 hooks**, which deletes only the
`cc-status` entries from the file (it keeps a copy beside it as
`settings.json.before-tab-status`), or **Not now**. The button's tooltip names
the file, the copy and the restart. Settings > Rows > **Show the foot's offers again**
brings the offer back. Once the hooks leave the file, the panel takes over the words
iTerm2 left on Claude tabs. A Claude session already open when the hooks go
keeps running them until it restarts, so its tab can flip between iTerm2's
words and the panel's until then. To put iTerm2's hooks back, restore the copy
or run iTerm2's Claude Code integration setup again.

The line needs iTerm2 3.7.6 or later. On an older iTerm2 the setting says
"Needs iTerm2 3.7.6" and the panel writes nothing.

## Focus

Settings > When a session waits for you > Bring it forward enables the focus
move. Go back once it resumes sits under it and hides while Bring it forward
is off.
It only goes back if you are still on the session it brought you to. If you
moved somewhere yourself, you stay there. Blocks in a row unwind in order.

Like a banner click, a click on a card, a tap on the phone or a `focus` through
`/action` presses a hidden hotkey window's key first, but only if its profile
auto-hides and iTerm2 last reported that the window resigned key, so it never
hides the window you are in. Bring it forward presses it the same way. The
press also needs exactly one profile with a hotkey: with more than one, the panel
cannot tell which owns the window and presses nothing, and `daemon.log` says
`hotkey skipped` with `multiple hotkey profiles`. A hotkey that is a
double-tapped modifier alone has no key to press, and the log says
`hotkey window hidden and no profile hotkey to press`.

A click on the card of the session you are already in leaves the keyboard in
the panel: click the pane before you type. iTerm2 moves the keyboard to a
session only when its tab's active session changes, and its API has no request
that hands it back to the one already active.

## Plain terminals

A plain terminal takes its path as its name, as its prompt writes it. Its tab's
title sits on the line below, before the branch, and the panel leaves out a
default title: the shell's name or `user@host:path`.

At its prompt it shows a shell mark in its session colour where a narrow agent card shows
its square. While it runs a command it shows the working dots and the command's
name, and it goes quiet when it's back at its prompt.

## The task line

The session writes its own report: a task title, what it's doing now, and a rough percentage. Under Name first, a report older than five minutes fades and puts `Last:`
before what it said, with its age beside it. A hundred percent shows `Complete` with a green tick and stays until a new
request starts a new task.

The ticks show the estimate as a count you can glance at. They are not the
solid bars of the limit meters in the foot, on purpose: those go green, amber
and red, and that would make being nearly done look like a warning. Task
first's bar is solid, and a finished task reads `100% · Complete`, with no
tick.

A Claude session reports through two tools the plugin registers,
`task_begin` and `task_report`. A Codex session reports through the same two
tools, served by the plugin's `agents-sidebar` MCP server, which the install
registers in Codex's config; a session started before that runs the plugin's
`task.py`.
`docs/task-line-design.md` has the hook cadence and the note format.

## Tasks

Claude Code keeps a session's task list under `~/.claude/tasks/<list>/`, one
file per task, named by `CLAUDE_CODE_TASK_LIST_ID` or `session-` plus the
first eight characters of the session id. The hook reads the list on every
event, since the tool calls that change it are the events, and hands the
panel the pending and started items plus a count of completed tasks.
The fold's head can read "27 open · 11 started · 40 done"; zero counts stay
out, and without both a started and a done count it reads "5 tasks · 3 done". Opening it shows the open items only, started ones first, then
pending, each run in the list's own order. A started task wears a
half-filled circle in the dim ink and a pending one an empty ring of the
same size; neither moves, since a status is what the session set, not
proof of work on that item. A subject is clipped to 240 characters and the whole of
what the panel got sits in the row's tooltip.

Codex keeps its plan in its `update_plan` tool instead. Each call carries the
whole plan, so the hook keeps the pending and running steps of the latest one
and shows them in the same fold until the next call replaces them; a plan
with every step completed leaves no fold. Codex publishes no done count:
its head can read "3 tasks · 2 started". Codex 0.160 ships the tool off, so
its sessions make no plan until `~/.codex/config.toml` has:

```toml
[tools.update_plan]
enabled = true
```

Settings > On a card > Task > Task list turns the fold off; that switch hides while
Task is off.

## Scheduled prompts

The prompts a Claude session has scheduled with `/loop`, CronCreate or
ScheduleWakeup fold into one line under its tasks ("2 scheduled"). Each row
has the prompt and when it runs, in local time: a recurring one reads
"every 10 min", "every 2 h at :30", "daily at 09:00" or "next Mon 09:00", and
a one-shot "once at 13:31" or "once Fri 13:31". Claude Code lists them only
when the session's turn ends, so a one-shot that has fired reads "due" until
the turn it started ends, and a resumed session can show its old list until
its first turn ends. An expression the panel can't read shows as written,
and a token, key or password in a prompt shows as `***`. Details has the
same list in one Scheduled row.

## Background shells

When the last shell ends, the line stays for a few seconds, dimmed, as
"1 command finished", so a run of short commands doesn't grow and shrink the
card each time. A shell whose command the panel can't parse shows `?`.

## Rebuilding the panel

Right-click reload and choose **Rebuild the panel** if the panel stops drawing
or responding to the pointer. This opens a fresh view in every window.
For a `STALE` banner or a blank panel after Update, see
[Troubleshooting](troubleshooting.md).

## Updating

The bar's left end, after [the taskmaster's icon](#its-icon), names the release the panel runs, or reads
`unreleased checkout` in a checkout with no `VERSION` file. Clicking it opens
the releases page of the GitHub repository you cloned the checkout from in
your browser, or of the public mirror for a checkout with no `origin`
remote; a checkout cloned from anywhere else shows the number as plain
text. The last card in Settings, Repository, names that same repository and
opens it or its Release notes; a checkout cloned from anywhere else has no
such card. Once a day, once at
start, and on every press of the reload button, the daemon lists the tags on
the repository the checkout was cloned from; when one is newer, the
line adds an Update button, which names the new release in its tooltip. Pressing it fetches that
release into the checkout the daemon runs from, checks it, runs `install.sh`
again and restarts the daemon. The port changes with the restart, so the bar reads
`restarting, reopen the panel` and the panel goes blank: reopen it from
View > Toolbelt > Agents.

Update takes a release only when all of these hold, and otherwise refuses
with the reason beside the button, leaving the checkout and the daemon as
they were:

- git is 2.34 or newer, the first that checks SSH signatures
- no tracked file in the checkout has local edits, which would run unsigned
- the new commits continue the checkout's history in a straight line, with
  no merge commits, and every one carries an SSH signature by a key the
  commit before it lists in `release-signers` and does not list in
  `release-revoked`
- or, when the mirror's history was rewritten and continues nothing in the
  checkout, its newest commit carries an SSH signature by a key the
  installed release lists and does not revoke, it revokes every key the
  installed release revoked, and it adds no file that sits untracked in the
  checkout. The checkout must itself be a signed release, so commits of
  your own are never dropped. The checkout then moves to that commit
  instead of fast-forwarding
- the new `VERSION` is newer than the installed one. It is read from the
  signed commit, not from the tag that offered it, so a stray tag cannot hold
  a release back

An install that fails after that also puts its last line beside the button,
and puts the checkout back on the release that runs, so the offer stays and
the next press tries again.
The whole message is in the daemon's log under Scripts > Manage > Console.

## Uninstalling

Choose **Uninstall the panel…** at the bottom of Settings. It names the
panel, hooks, settings and state it removes, and on a Mac with the phone
gateway also the gateway, the photos phones sent and the paired devices; the
checkout stays, and so do the taskmaster's [snapshots](#the-snapshot) in your
projects' repositories. Under `~/Library/Application Support/agents-sidebar`,
`phone-photos` holds the photos and `phone-shots` the camera shots. Both
stay when `Library`, `Application Support` or `agents-sidebar` is a link, is not a
folder or is not yours, and the uninstall says so. It also
counts the saved account logins it deletes, including those that need a new
login. **Keep my account logins** starts off. Turn it on to keep
`~/.config/agents-sidebar/accounts.json` and its Keychain items; the message
changes to say the logins stay. The other panel data still goes, the pairings
and this Mac's phone key with it, so every device pairs again after a
reinstall.
Choose **Uninstall** to confirm, or **Cancel** to return. Escape or a
click outside the confirmation also cancels before you submit.

After acceptance, the card reads **Uninstalling the panel**, says the panel
stops once the uninstall finishes, and shows the uninstall log's path. A refused or failed request keeps the
confirmation open, keeps your choice and shows the reason. Cancel and reopen
to start with **Keep my account logins** off again.

You can also run `agents-sidebar uninstall`. Running the command confirms
the removal; it asks nothing else and works without a running daemon.
It deletes saved logins by default. Run `agents-sidebar uninstall --keep-accounts`
to keep them, or `./uninstall.sh --keep-accounts` from the checkout.
It prints the checkout path and a quoted command to delete it. When launchd
still has the phone gateway loaded 10 seconds after the uninstall stops it, the
uninstall leaves the gateway's files, the photos, the pairings, the phone key,
the push key and its sender, and `gateway.log` for another uninstall, says what it left, and exits with
status 1. See [what uninstall removes and keeps](integrations.md#uninstall).

Uninstall, like install, takes an `apiKeyHelper` the panel once put in
`~/.claude/settings.json` out of it, and leaves another tool's there and says
so. Deleting the logins also deletes any API key once saved for an account
from the Keychain.

Your saved statusline comes back unless its absolute script path is missing;
then uninstall removes `statusLine` and warns with the path. With the bridge
installed, a command that exits 127 displays
`status line: <command or script> not found`. Other failures keep its last line.

## Resuming an exited agent

When an agent's process dies (killed, or crashed) and its pane drops back to a
shell prompt, the card stays, faded, with an Exited pill. Resume types the
command that reopens the same conversation at that prompt and brings the pane
forward:

| Session | What Resume types |
| --- | --- |
| A cs session (a directory with `.cs/` that is a session under `~/.claude-sessions`, or linked there by `cs -adopt`; a stray `.cs/` elsewhere, as in the home directory, counts as plain Claude Code) | `cs . --resume`, which reopens the recorded conversation without asking |
| Claude Code | `claude --resume <conversation id>` |
| Codex | `codex resume <conversation id>` |

Resume on an exited card uses the pane's existing shell. When you reopen
a session from History instead, the panel starts a login shell in the
session's folder even if iTerm2's default profile runs a command such as tmux.

A cs session needs a cs with `--resume`, which `cs --help` lists. A cs
without it prints `Unknown session command: --resume` and opens nothing.
Type `cs .` at that prompt instead. It asks whether to continue, and Enter
resumes.

The button shows only while that is safe: the pane is at a shell prompt, its
directory still exists, the conversation saved a transcript (an agent killed
before its first reply has nothing to resume), and it is not open in another pane. After
a click it stays away until the agent reports again, or for a minute if the
pane comes back to its prompt without one. An agent
that ends with `/exit` leaves no card behind, and omp sessions have no Resume.

## Restoring the windows iTerm2 closed

The daemon keeps the layout of every window in `layout.json`, beside its
status files, and writes it again whenever a window, tab, split or pane size
changes. A window you close stays in the file for 15 seconds more, so a quit,
which closes the windows one after another before the daemon stops, leaves
every one of them saved. It keeps each window's frame, its tabs in order,
each tab's splits, and each pane's size in cells and directory. For a pane
that runs Claude Code or Codex, a cs session included, it also keeps the
conversation. It leaves out the tabs of iTerm2's tmux integration and the
hotkey window: tmux keeps its own windows, and iTerm2 makes the hotkey window
again. It keeps a pane on another machine (`ssh`, `et`) as a shell in its
directory on this Mac. A tab with a maximized pane keeps the splits the file
held for all its panes, with the folder and conversation the maximized pane
has now. If you maximized the pane before the daemon ever saved
the tab whole, the daemon keeps that pane alone and says so once in
`daemon.log`.

When iTerm2 quits or crashes with windows open, the daemon goes with it. At
its next start it compares the saved windows with what iTerm2 has open. A
window none of whose panes is open now closed with iTerm2, and the foot of
the panel offers it, for example **6 sessions in 2 windows were open when
iTerm2 closed**, with **Restore** and **Dismiss**. Nothing opens before the
click. A window with one pane still open is not offered, so a daemon restart
while iTerm2 runs, as after an update, offers nothing. The offer lasts
through another restart until you click a button. Either button takes it
away, along with its windows' entries in `layout.json`, so no later start
offers them again, and the daemon refuses a second click. Each button names
the offer the panel showed; if another offer stands by the time of the click,
the daemon refuses it, the panel says so, and its next frame shows the offer
that stands. When the daemon cannot take the windows out of `layout.json`, it
refuses the click with the error, opens nothing, and keeps the offer. When it
cannot write the offer at start, it says so once in `daemon.log`, keeps the
closed windows in `layout.json`, and tries again at each rebuild until the
write lands. iTerm2's own window restoration is neither read nor changed.

Restore opens each window again in saved order. It makes the tabs, splits
each tab and sizes each pane as saved. Each pane starts a login shell in
its own directory even if iTerm2's default profile runs a command such as
tmux. Restore moves the window to its frame when a display still shows the
frame's middle. Otherwise iTerm2 places it. A pane that ran an agent gets the command Resume
types ([Resuming an exited agent](#resuming-an-exited-agent)) once its shell
is up. Every other pane is a shell in its directory. The restored agents get
their cards through their hooks, as any new session does.

A pane that ran an agent stays a shell when:

| The panel says | Why |
| --- | --- |
| its directory is gone | the directory no longer exists; the pane opens in your home folder instead, and so does a plain shell whose directory no longer exists |
| no conversation to resume | the agent had published no conversation id |
| its conversation saved no transcript | the agent never saved a reply, so there is nothing to resume |
| its conversation is open in another pane | the conversation already runs in a pane |
| an earlier pane of this restore resumed its conversation | two panes held one conversation; the first resumes it |
| no shell prompt after 10 s | the pane's shell took longer than 10 seconds to start, so the daemon typed nothing |
| typing refused | the daemon's typing rules turned the keys down |
| typing failed: the error | iTerm2 failed to type into the pane, for example because it closed |

Afterwards the offer says how many windows and panes opened, how many agents
resumed, and each pane left a shell with its reason. `daemon.log` gets the
same lines. If iTerm2 refuses a window, a split or a frame, the restore stops
there and says so. Every pane that opened before it stays, counts in the
answer, and gets its resume command.

The daemon renames a `layout.json` or `closed-layout.json` it cannot read
whole with a `.bad` suffix, names it once in `daemon.log`, and offers
nothing from it. Restore brings back no scrollback, pane titles, profiles
other than the default, badges, or the Space a window was on. The panel never
offers a window you closed while iTerm2 kept running, unless iTerm2 or the
daemon stopped within 15 seconds of the close: after that, `layout.json` no
longer holds it.

## History

Above the limits, **History** folds open the last week twice over: the
conversations that have no card now, on its **Sessions** tab, and what Claude
Code and Codex did, on its **Activity** tab. Folded, History is its head alone,
with no figures. Open, the two tabs sit side by side in one control under the
head, the one shown raised. The open fold keeps one height whichever tab shows,
as tall as Activity's chart and its first projects; Sessions' log and
Activity's other projects scroll inside it. History opens on
the tab it showed last, which the
daemon keeps with the panel's settings, so it opens on that tab after a reload
of the panel or a restart of the daemon. Every window's panel shares that
setting: a tab picked in one window shows in every other within a few seconds.

The head of **History** takes clicks on a 24 px band across the whole row,
6 px into each gutter and 6 px above and below the head's line. The hover
tint and keyboard focus ring cover that band; the compact foot keeps its
smaller targets.

Each tab reads its logs the first time it shows after History opens, whether
a click, a key or another window's choice showed it: opening on Sessions reads
the transcripts, and the first switch to Activity reads the week's logs. Going
back to a tab shows what it read without reading again.
Folding History and opening it again reads the tab it opens on again, with
what that tab showed kept under the head's gauge and no placeholders. The
gauge is a hairline under the head that runs while the tab shown reads, and a
tab shown while the other still reads starts it again from the left.

Tab moves the keyboard focus to the tab shown. The Left and Right arrow keys
show the other tab and move the focus to it, round the ends, and Home and End
show the first and the last. From the Sessions tab, the next Tab reaches the
first entry. While the tab lists no entry, during its first read, with nothing
to resume or after a failed read, the next Tab puts the focus on the tab's
content as a whole, where a screen reader reads its note once one shows. If
entries arrive while the focus is there, the focus stays, and the next Tab
reaches the first entry. From the Activity tab the next Tab puts the focus on
the tab's content as a whole, then on the **Uncached** and **+ cache** halves of
its toggle, and **Show the week** after them when that shows. The narrow panel's one-line foot leaves
History out.

### Sessions

The **Sessions** tab is a log of the conversations written to in the last week
that have no card now: a cs session as one entry, named after itself, at its
newest conversation; any other directory as one entry per conversation, its
first prompt in dim text after the directory's name. Each day has a head that
names it **Today**, **Yesterday** or by its weekday, and each entry starts with
the local time, hours and minutes, that its conversation was last written to.
The daemon reads Claude Code's transcripts under `~/.claude/projects` when the
tab shows, not with every frame, and leaves out what is open now, what ran in
a directory that is gone, and what ran inside Claude Code's subagent worktrees
or a session's own `.cs` folder. The list holds the newest thirty.

An empty reading says "Nothing to resume from the last 7 days; the ones open
now are on their cards." A failed reading keeps its reason on a separate line.

On the first read, space for a day head and six 24 px entries is present at
once. The placeholder rows fade in after 180 ms and stay still. The hairline
under the head fills from the left to 88% once over 1.6 seconds, then waits.
The rows replace the placeholders when the reading arrives. With reduced
motion, the placeholders appear after the same delay without a fade or gauge.

The whole entry is the button that resumes it, and **Resume** shows over its
right end while the pointer or the keyboard focus is on it. While the tab opens, the
entry reads "opening…" and takes no click for fifteen seconds, or until the
daemon refuses; a refusal shows on its own line under the entry.

Resume opens a new tab with a login shell in the entry's directory, even
if iTerm2's default profile runs a command such as tmux. If no window is
open, the panel opens one. Once the shell is up, the panel types
`cs . --resume` for a cs session or `claude --resume <conversation id>` for
anything else. `cs . --resume` reopens the session's recorded conversation
without asking, and needs a cs with the flag, as on a card (see [Resuming an
exited agent](#resuming-an-exited-agent)).
A shell that takes more than ten seconds to appear gets nothing typed,
and the daemon's log says so. Codex and omp conversations are not listed.

### Activity

The **Activity** tab shows what Claude Code and Codex did on this Mac over the
last seven days, read from their own logs. Its first line gives the days, the
prompts and the tokens: a prompt is one typed into Claude Code or a Codex turn,
and the tokens are both programs' together. When both worked in the span, one
bar under that line splits the tokens between them, the larger part from the
left, with each program's name and figure at its own end. A bar a day follows,
oldest first, as tall as that day's tokens against the busiest day's, with the
day's total and its weekday under it; today's bar is in the text colour. Then
come the ten projects with the most tokens, each with its folder's own name
and its total on one line and what it did on a second, dimmer line, with a
dotted rule between one project and the next. Where two of the week's projects end in the same folder name,
case aside, each name starts with the parent folders that tell them apart, in
grey, as in `kiln/repo` and `moss/repo`, even when only one of them has a row.
A cs session's `@variant` follows the name in grey. A name too long for the
row loses its parent folders first, and never its variant. The whole path is
in the row's label for assistive tech, with every figure of its second line;
the tab shows no tooltip. **+N more
projects** counts the rest, with their tokens, and does not expand. A project
in or under `/tmp`, `/private/tmp`, `/var/folders` or `/private/var/folders`
is a scratch dir: it gets no row, and one grey line, **N scratch dirs**,
counts them with their tokens; the first line, the split and the day bars
still count them. With **Uncached**, a project whose week was cache reads
alone has no tokens, so the tab leaves it out of the rows and both lines, as a picked day
leaves out a project with none that day; the first line still counts its
prompts. Work in a worktree under `.claude/worktrees/` counts to the checkout
it came from. Click a day's bar, figure or name and the tab shows that day
alone: the first line names the day with its prompts and tokens, its bar takes
the ink and its name an underline, and the rows are the projects that worked
that day, by that day's tokens, each named as in the week, with that day's
figures on its second line. Click it again for the week.

A project's second line gives these figures, each after its icon:

- **N sessions**, always: the Claude Code conversations and Codex rollouts
  that worked in the project. Over the week, a conversation that ran on
  more than one day counts once, and a subagent's work counts to its
  conversation. On a picked day, it counts that day's conversations and
  rollouts.
- **N commits**: the commits on the repository's local branches whose author
  is the repository's `user.email`, on the day of their author time. Remote
  branches, tags, merge commits and other authors do not count. A project shows a count only
  when its folder is the top level of a git checkout and the repository has a
  `user.email`, and a checkout with none in the span shows **0 commits**. A
  folder inside a checkout, a folder in no repository, a folder that no longer exists,
  a bare repository, a `.git` folder and a repository with no `user.email` show
  none. A repository's `log.showSignature` setting changes nothing, and its
  signing program is not run. When two or more projects are
  checkouts of one repository, such as a checkout and its linked worktree, a
  commit counts once: to a linked worktree whose `HEAD` reaches it while the
  main checkout's `HEAD` does not, else to the main checkout. A checkout
  or linked worktree on a branch with no commit yet reaches none. A linked worktree that is not a
  project takes none. When git fails or takes over 10 seconds,
  the project shows no count and the daemon's log names the folder and git's
  error.
- **+A −R**, when either is above zero: the lines that Claude Code's Edit and
  Write tools added, in green, and removed, in red, read from the tool results
  in its transcripts, subagents' included. A file Write creates adds all its
  lines once over the week: when Claude creates the same file again, in the
  same conversation or another, only its latest creation counts, with the lines it
  had then, on that creation's day and in its project. Edits count every time,
  edits to a created file included. Files a shell command changed are not
  counted, as Claude Code does not count them either.
- **N PRs**, when above zero: the pull requests the project's conversations
  linked. Claude Code writes a link again and again, on later days and in
  other conversations, so each pull request counts once: at its earliest
  link, on that day and in that link's project. A pull request
  first linked before the week counts nowhere. The tab reads only the
  conversations Claude Code wrote to during the week, so it does not see a
  link in a conversation untouched since before the week. Claude Code links a pull request a
  conversation opened and also one it only reviewed, so these are pull
  requests linked, not necessarily opened.

Codex's logs hold no edited lines or pull request links, so a Codex rollout
counts in sessions alone.

The **Uncached** and **+ cache** toggle at the right end of the first line sets
what every token figure counts: the first line, the split, the day bars and
figures, the rows, and the **+N more projects** and scratch lines. With
**Uncached**, which is the default, the figures leave out cache reads; with
**+ cache**, they include them. The daemon saves the choice as `activity_cache` in
`~/.claude/agents-sidebar-settings.json`, so every panel shows the same
figures and the tab opens on the same choice. When the first line and the
toggle do not fit side by side, the toggle moves under the first line, at
the right.

If the whole week has no prompts or tokens, the tab says **No prompts or
tokens in `~/.claude/projects` or `~/.codex/sessions` over the last 7 days.**
A warning about logs it could not count in full stays below that note. Picking
an empty day keeps the week's chart and shows **Nothing on Tuesday · Show the
week** below it. The weekday is the one you picked. **Show the week** returns
to the week's figures without reading the logs again and puts the keyboard
focus on the Activity tab.

While the first read runs, the tab holds space for its first line, split,
seven weekday slots and three project rows. After 180 ms the still
placeholders fade in, and the hairline under the head fills to 88% over seven
seconds and stays there until the read ends. Later reads keep the previous
report visible while the hairline runs. If a later read fails, its reason
appears below the kept report. With reduced motion, the placeholders appear
after the same delay, with no fade or hairline.

The daemon reads the logs when the tab shows, never on a timer: the first
time it shows after History opens. The first read covers every log written in
the week, which took about nine seconds of CPU on one machine; later reads
cover only the logs written since. Every read also asks git for the commits,
up to eight git commands at a time: on one machine, the 109 projects of a
week took 1 to 3 seconds. The daemon keeps what it read of each log in
a small file, `~/.claude/agents-sidebar-status/activity.json`, so the tab
reads fast after a restart too. An update that changes how the daemon reads
the logs, a move to another time zone or a damaged file makes the daemon read
every log again the next time.

With **Uncached**, Claude's tokens are its input, output and cache-write
counts, and Codex's are its total less its cached input. That leaves out
cache reads, each program reading the conversation so far again: on one
machine's week they were about 98% of all tokens. With **+ cache**, Claude's
cache reads count too, and Codex's tokens are its whole total. The tab shows
no dollars. Claude Code's logs carry
a conversation's cost as one running figure, on lines with no time, so they
hold no cost for a day, and Codex's logs carry token counts and no cost at
all. A log the report could not read in full shows as **N logs not counted in
full**, in the warning colour; its label for assistive tech gives each file
and the reason.

## Ports

A card whose sessions listen on a TCP port shows the port as a pill,
such as **:5173**, at the right end of its report line, after what the card
reports there. On a card that reports nothing, the pill ends the facts line. One port
shows; more fold into one **+N** pill beside it, at every width. The pill takes
no row of its own: the words on its line stop short of it. A card with
neither line is the one exception, and gets a line made for the pill. A teammate's ports
join its card's pill. A listener no card holds is not shown. The compact
panel's cards are a name and a state, so they show no pill ([A narrow
panel](#a-narrow-panel)). Nor does a card that asks you a question: its pill comes back once you
answer, and a popover open when the question came closes. The focus goes to
the card if the panel had the keyboard, and stays in the pane you type in if not.
A question that lands in the moment right after you switch to the pane comes
before the panel learns it lost the keyboard, so the card can still take it.

A port's pill takes the colour of the language its server runs: violet for
JavaScript (`node`, `bun` or `deno`), blue for Python and red for Ruby. Any
other program, such as a Go server or a database, keeps the grey pill. The
card's pill takes the colour of the port it shows, and the **+N** pill stays
grey, since it stands for the rest of the ports. The daemon reads the language off the name
the kernel gives the listening process. For a script, that name is the
interpreter's, so `python3 serve.py` is Python and `node server.js` is
JavaScript. A compiled server's kernel name is its own name, so it stays grey.

The pill is a button, the next stop for Tab after its card's row, or after the
`Disk` chip when the card has one, with the panel's focus ring. A click or Enter opens the card's listeners under it, in
the menu's slab, and puts the focus on the first **Open**. Each entry is the
port, the program, how long it has run and where it listens (`all interfaces`
for `*`, or an address such as `127.0.0.1`), then **Open**, with an arrow out
of a box, and **Stop**, with a square. An amber globe before the address marks
a server the network can reach: one on all interfaces, or on an address other
than loopback. `127.0.0.1` and `[::1]` stay plain. A screen reader hears
"reachable from the network" in that entry's name instead of the globe.
**Open** opens `http://localhost:<port>` in your default browser. Escape
closes the popover and gives the focus back to the pill; a click anywhere
else closes it too. When the last of a card's listeners goes, its pill goes
with it, and the focus moves to the card's row.

The daemon reads the listening ports with `lsof` at most every 5 seconds, and
again a second after a Stop. Between readings, a listener whose process exits
leaves its card at the next frame. When a reading fails, no card shows a port
until one works, and `daemon.log` says why once
([troubleshooting](troubleshooting.md)).

A listener's card is the one whose process tree holds it: the card's agent
and everything below it, and any Codex job that card's Claude session started
through the codex plugin, which runs outside that tree. A server an agent
leaves running with `nohup … &` leaves the tree at once, since launchd takes
it over, but it keeps the environment it started with. Claude Code puts its
own pid in that environment as `CLAUDE_PID`, so a listener outside every tree
goes to the card whose agent that names, if the agent started no later than
the server did. The daemon reads that one variable from the kernel's copy of
the process's environment, past its command line, so an argument that reads
`CLAUDE_PID=…` names no agent; the daemon keeps nothing else from it. Only
Claude Code sets the variable, so a server a Codex or omp session left running
shows on no card. Neither does one that is a macOS system program, such as
`nc`: macOS gives no environment for those. A listener whose environment the
daemon cannot read shows on no card either, and the daemon log says so once
([troubleshooting](troubleshooting.md)); the other cards keep their ports. An entry names a program an
interpreter runs by its script, so `python3 serve.py` reads `serve.py`; one Python
runs as a module reads the module, so `python3 -m http.server` reads `http.server`.

Some listeners never show. The agents' own ports stay off the cards, since
Claude Code and Codex each listen on a loopback port of their own and stopping
one ends its session. The panel's own server stays off them too. `lsof` run as you
cannot see a process run as root or as another user, so their listeners never
show either.

**Stop** asks once, in its entry, showing **Stop <program>?** with **Stop**
and **Cancel**, and puts the focus on that **Stop**. Then it sends `SIGTERM` to the
listener's process after four checks that the process is the one the card
showed: the listener is in the daemon's last reading, its process has not
become a card's agent since, it still listens on that port, and it started at
the second the reading gave, since another program can take over a freed pid.
The daemon refuses anything else, and refuses a second Stop of the same
listener until it has read the ports again. A refusal of a Stop or an Open
shows under its entry, in the daemon's words. Stop sends `SIGTERM` alone, to
that one process: it never follows with `SIGKILL` and never signals the
process group. A program that ignores `SIGTERM` stays on its card, and its
**Stopping…** turns back into **Stop** after 15 seconds. The daemon's log
records each Stop it sends.

In a panel under about 300 px wide, an entry's **Open** and **Stop** show only
their icon, so the address beside them keeps its room. Each keeps its word as
its tooltip. A screen reader hears the fuller name each has at every width,
`open localhost:<port> in the browser` or `stop <program> on port <port>`.
The words come back above 316 px. **Stop <program>?** with its **Stop** and **Cancel**, and
**Stopping…**, keep their words at every width. As for the compact panel, the
width is the panel's over Text size.

## From a script

`install.sh` links the `agents-sidebar` command into `~/.local/bin`. Its
`status` and `wait` commands read from the daemon, so the panel has to be running.
`uninstall` runs the removal script from the command's checkout without a daemon.

```sh
agents-sidebar status                 # one line per agent
agents-sidebar status --json          # the rows as the panel has them
agents-sidebar wait atlas             # until atlas waits on you or is idle
agents-sidebar wait current --until done --timeout 600
```

`status` prints each agent as its session id, label, provider and state,
separated by tabs. A Claude agent's provider is `claude`, and an agent whose
state the panel cannot read shows `unknown`. When the daemon says its reading
is stale (the panel's `STALE` banner), `status` still prints the rows, says on
stderr that they may be out of date, and exits 1.

`wait` returns once the session is in one of the states you ask for and prints
its row as JSON. `--until` takes `working`, `blocked`, `idle`, `done`,
`unknown` or `exited`, once or more; without it the wait is for `blocked` or
`idle`. `done` is a turn that ended while you were not looking at that
session, the card's unseen mark. `idle` matches it too.

The target says which session:

| Target | Which session |
| --- | --- |
| An iTerm2 session id | That one, as `status` prints it |
| A label | The one agent with that label. Two tabs on the same repo share one, so when two agents carry it the command lists both and stops |
| `current` | The pane the command runs in, found by its terminal |

`current` goes by the terminal, not by `$ITERM_SESSION_ID`. Inside tmux that
variable comes from whichever pane started the tmux server. Codex runs its
hooks in one process shared by every Codex pane, and there it names the pane
that started that process. Either way it can name another pane that is still
open, so a command with no terminal anywhere above it stops with exit 1
rather than wait on the wrong agent. A command an agent runs has no terminal
of its own, so the terminal of the nearest process above it counts, which is
the agent's pane. Two agents on that one terminal stop it the way a shared
label does.

A state that already holds returns at once. While the daemon says its reading
is stale (the panel's `STALE` banner), nothing matches until the reading is
fresh again, and that holds from the moment the wait connects. If the daemon restarts, for an update say, the wait connects to
the new one when it answers within 10 s and carries on. The wait settles on a
session at the start, so a label that later moves to another pane does not
move the wait.

| Exit | When |
| --- | --- |
| 0 | The session is in a state asked for |
| 1 | The timeout passed, the session closed, nothing answers to the target, the daemon is not running, or `status` printed a stale reading; stderr says which |
| 2 | An argument it cannot use, a label more than one agent carries, or two agents on the terminal `current` names |
