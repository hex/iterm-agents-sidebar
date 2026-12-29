# Troubleshooting

| Symptom | What it means | What to do |
| --- | --- | --- |
| The panel stops drawing or responding to the pointer | The web view needs rebuilding | Right-click reload and choose **Rebuild the panel**. This opens a fresh view in every window. See [Rebuilding the panel](usage.md#rebuilding-the-panel) |
| Every row dims, `STALE` banner | The live connection failed, the daemon missed two heartbeats, a heartbeat reports an iTerm2 read failure, or the page failed to draw the latest frame. A drawing failure adds a `page error` line to `daemon.log` | A closed connection retries after two seconds. If `STALE` persists, run `./restart-daemon.sh` from the checkout, then reopen View > Toolbelt > Agents. If it refuses, see [manual restart](development.md#the-install-and-the-port) |
| A row shows `?` for its directory | iTerm2 can't report that one session's directory. The row leaves out a job it can't read | Nothing; one session costs its own row, not the list |
| The panel is white and nothing loads | Two tool identifiers named "Agents", and the menu opened the dead one | Rename the stale entry, below |
| Details has no commit calendar for a project | git refused the repository (a broken one, or one owned by another user) or did not answer in 10 s; `daemon.log` says `commits of <path> not read: ...` | Fix the repository; the panel asks git again within a minute |
| Codex cards stop appearing | Another tool's update rewrote `~/.codex/hooks.json` | `./install.sh --codex` |
| A Codex session asks to approve `task.py` commands | The `agents-sidebar` MCP server is not in `~/.codex/config.toml`: `codex` was not on `PATH` at install, `codex mcp add` failed (the install's `codex` line says which), or the session started before the install | Put `codex` on `PATH`, run `./install.sh` again, then start a new Codex session |
| Rows show no context percentage | The statusline bridge is not installed, or `cs -statusline enable` replaced it | Install in the panel's foot, or `./install.sh`. After **Not now** the foot offers nothing until Settings > Rows > Show the foot's offers again brings it back |
| A Claude tab's status flips between iTerm2's words and the panel's | The session started before **Remove iTerm2 hooks** and still runs iTerm2's `cc-status` hook | Restart that Claude session |
| No context percentage, and no offer in the foot | `~/.claude/settings.json` is not valid JSON, so the panel offers nothing | Fix the file; the offer then shows |
| Install in the foot shows red text | `~/.claude/settings.json` stopped being valid JSON after the offer showed, so the panel wrote nothing | Fix the file, then press Install again |
| Update refused, red text in the bar | One of the checks in [Updating](usage.md#updating) failed, or `install.sh` did; the whole message is in the script console | Read the reason. `local changes to tracked files`: `git -C <checkout> status`. `git … is too old`: update git (`xcode-select --install`). `not signed with a release key` or `carries no SSH signature`: take nothing and tell the maintainer |
| The install line stops with `already installed in …` | `get.sh` no longer updates an existing install: it is fetched unsigned | Use the panel's Update button, or run that checkout's `install.sh` |
| `./install.sh` stops with `error: gateway: <reason>` | The phone gateway's step failed. Early in the run, before the install changes anything else: `the runtime pin names no url and sha256`, `could not fetch <url>`, `<url> has sha256 <got>, not <pinned>`, the download would not unpack or held no Python, or the gateway's Python failed its check. Late in the run, after every other step but the daemon start: the gateway that ran before stayed loaded 10 s after its bootout, the install could not move `current` or write the plist, or `launchctl bootstrap` or `kickstart` refused. Where it can, a late failure first puts back the gateway that ran before | Act on the reason, such as a network that blocks the download, then run `./install.sh` again. An early failure leaves your install untouched; a late one leaves the rest installed and never reaches the daemon start |
| Uninstall warns `com.hexul.agents-sidebar.gateway still loaded 10 s after its bootout` and exits with status 1 | launchd still had the phone gateway's job 10 s after the uninstall booted it out. The uninstall removed everything else and left the gateway's LaunchAgent, Python, copies and link folder, the photos, the paired devices, this Mac's phone key, the devices registered for notifications, the copies of your Apple push keys, `agents-push` and `gateway.log` | Run `./uninstall.sh` from the checkout again; the first run took out the `agents-sidebar` link to it |
| The panel is blank after Update | The daemon restarted on a new port | Reopen it: View > Toolbelt > Agents |
| Every turn fails with an `apiKeyHelper` error | `~/.claude/settings.json` still names the `api-key-helper.sh` an earlier version wrote there, and the checkout no longer has that file | Run `./install.sh`, which takes the panel's helper out, or delete `apiKeyHelper` from `settings.json` by hand |
| `Turn failed: <error>` under a card | That session's last turn ended in a `StopFailure` with that error, such as `rate_limit`, `billing_error` or `authentication_failed`. The card is idle and the line goes at the next prompt | Act on the error |
| A session shows no `Turn failed:` line after a failed turn | The session started before an update that added the hook's `StopFailure` entry, and a change to `hooks.json` reaches a running session only after `/reload-plugins` | Run `/reload-plugins` in that session, or restart it |
| `accounts hidden: <error>` in the foot | The panel can't read the account store, `~/.config/agents-sidebar/accounts.json` | Fix that file; the error says what is wrong with it |

The daemon records these failures in `~/.claude/agents-sidebar-status/daemon.log`. Some appear only there.

| Line in `daemon.log` | What it means | What to do |
| --- | --- | --- |
| `no notifier at <path>; run install.sh` | `Agents.app` is missing, so no notices go out | `./install.sh`; it needs `swiftc` |
| `resume refused <session>` | A resume click found the session gone, not resumable, or a resume already under way | Nothing; click again once the card offers it |
| `answer refused <session> <code>` or `answer refused unknown_notice` | The daemon typed nothing. With `replaced`, `answered`, `wrong_step` or `not_an_option`, for an answer from the card or the phone: the question changed, was already answered, or does not take that answer. With `remote_pane`, the pane runs on another machine and its rules turned the key down. With `unknown_notice`, a notification's button came after its question had gone. With `draft`, the session's prompt holds unsent text, so the daemon typed nothing for an answer, Cmd+Enter on the card, a banner's button or Reply, or a reply or slash command from the card or the phone. Phone photos alone in the prompt hold an answer, Cmd+Enter, a banner's button and a slash command the same way, and in a session whose plugin does not say it checks prompts they hold a reply and the camera's Send too. The plugin does not say so in vim mode, or while `~/.claude/keybindings.json` binds Ctrl+X Enter or Ctrl+X alone, names `chat:queueSubmit` at all, even in Claude Code's default binding of it, or the plugin cannot read it, since the daemon types a checked prompt's Enter as Ctrl+X Enter. Claude Code holds a question until you send, clear or stash that text, and a key typed then joins it | With `draft`, send, clear or stash (Ctrl+S) the text in the pane, then send again. Otherwise answer in the pane |
| `answer <session>: no draft report` | The daemon typed an answer into a Claude session that files no report of its prompt box, so it could not check for unsent text, and the keys go into any text there. The session started before the install, runs a Claude Code too old for the plugin's mod or with mods turned off, or runs on another machine | Run `/reload-plugins` in a session started before the install. Otherwise clear the prompt before you answer from the panel |
| `typing refused <session> <reason>` | The daemon typed nothing into that session's pane: tmux's `synchronize-panes` is on for it or the daemon could not read that option, or the pane runs on another machine and its rules turned the keys down. A card's answer, a reply or slash command from the card or the phone, and a photo from the phone say why as well; a Reply typed in a banner and resuming an exited agent show nothing | With `synchronize-panes is on`, turn the option off in tmux and send again. Otherwise type in the pane |
| `typing cut <session> <reason>` | iTerm2 turned away a key of an answer, a reply, a slash command or Cmd+Enter, as it does once the pane has closed. The reason says how many keys went in before it and what iTerm2 answered, such as `SESSION_NOT_FOUND` | If the pane is still open, look at what is in it, then finish or clear it there |
| `Mac presence unreadable: <error>` | The daemon could not read the screen lock or the time since the last input, so it counts you as at the Mac: no notification goes to a device, and the taskmaster answers only when its wait is Instant. Said once in a run | Report the line |
| `prompt dropped <session> <reason>` | The daemon typed a reply, the camera's Send or a photo sent from a card into a session whose plugin checks prompts, and the plugin kept the prompt in the box instead of letting Claude Code send it. The reason says why: the prompt held text the panel did not type, such as a key of yours that landed first, or an image that is not a phone photo, the Enter arrived more than 5 seconds after the daemon began typing, or a hook beneath the plugin or a running hand-off dropped it | Look at the prompt in the pane, then send, edit or clear it there |
| `prompt unanswered <session>` | The daemon typed a prompt into a session whose plugin checks prompts, and the plugin did not say within 3 seconds of the Enter whether Claude Code took it. The prompt may be in the box or sent | Look at the pane before you send it again |
| `prompt refused <session> <reason>` | A reply typed in a finished turn's macOS notice, or a reply or command whose session changed after the daemon accepted it, reached a session that takes no prompt now, and the daemon typed nothing. The reason is one the card gives for a refused prompt, such as `it is waiting on you`, `the agent has exited` or `its prompt is in vim NORMAL mode`. With `an earlier prompt was cut off and may still be in the box`, the daemon had typed the text of an earlier prompt there without its Enter, and cannot see whether the box still holds that text; it refuses one prompt for it | Type it in the pane, or send it again once the session takes prompts. For the cut-off prompt, send or clear its text in the pane, then send yours again |
| `auto-switch: nowhere to go, <why>` | The panel should leave the account, but no other account fits | Wait for a reset, or add an account |
| `auto-switch refused: <why>` | An automatic switch failed, and the login did not change | Act on the reason it gives |
| `usage reading refused with 429: <account>, held 60 min` | Anthropic refused a usage reading for that account after too many requests. Its bars keep their last figures, and the panel reads it again after an hour. With `(active)` after the name, Auto-switch makes no move until then | Nothing, or click the reload button over the accounts to try sooner. If it comes back every hour, check that no other program, such as `cswap auto`, reads the same account |
| `tab status off: <reason>` | iTerm2 is older than 3.7.6, or the panel could read no session's status when it started, so no tab gets a status | Update iTerm2, then restart the panel |
| `status <session>: <error>` | iTerm2 refused one tab's status; said once until a call on that session works, and tried again each reading | Nothing, unless it repeats for a session that is open |
| `tab colour <session>: <error>` | iTerm2 refused to read or set one tab's colour, so that tab keeps the colour it had | Turn Settings > Look > Session colour on the tab off and on again to try again |
| `tab underline put back` or `tab underline taken back` | At its start the daemon found `tab-underline.json`, which says the panel set iTerm2's `MinimalSelectedTabUnderlineProminence` to 0. With `put back`, it put back the line under the selected tab. With `taken back`, the setting had changed since, so it left your value. Either way it then removed the record | Nothing |
| `tab underline: defaults <verb> said <message>` | At its start the daemon found `tab-underline.json`, which says the panel set iTerm2's `MinimalSelectedTabUnderlineProminence` to 0, and `defaults` refused to read or put back that setting, so the line under the selected tab stays hidden and the record stays for the next start | Restart the panel to try again, or run `defaults delete com.googlecode.iterm2 MinimalSelectedTabUnderlineProminence` and delete the record |
| `tab underline: <path> unreadable: <why>` or `tab underline: <OS error>` | The daemon could not read or remove `tab-underline.json` in the status directory. A record it could not read leaves the line under the selected tab unchanged; a line already put back keeps its record when the removal fails | For a file the panel did not write, put the setting back yourself and delete the file. Otherwise fix the folder's permissions and restart the panel |
| `page error could not save settings to <file>: <strerror>` | The panel shows the same save failure. The settings file keeps its previous contents | For `Permission denied`, check that you can write to the folder containing the file. Fix the reported problem and try saving again |
| `page error <message> \| <stack>` | The panel could not draw a frame and shows `STALE` until one draws | Report the line; reopening the panel does not fix the frame that breaks it |
| `daemon exit: <reason>` | The daemon ended: `SystemExit(0)` after a stop, else the error that ended it | Start it from the Scripts menu; report the reason if it was not a stop |
| `reopen: no shell prompt after 10s in <path>` | A Resume on History's Sessions tab opened a tab whose shell did not appear in time, so the daemon typed nothing | Type the resume command in that tab, or try again |
| `stop-port <pid> :<port> <program>` | A card's Stop sent `SIGTERM` to that process, after checking it still held the port | Nothing; if the port is still on its card a few seconds later, the program ignored `SIGTERM`, so stop it from its own terminal |
| `ports not read: <reason>` | The daemon could not read the listening ports: `lsof` did not run or printed what it could not parse. No card shows a port until a reading works; said once until then, and tried again every 5 seconds | Act on the reason. `could not run lsof`: check that `/usr/sbin/lsof` runs. `could not read lsof`: report the line |
| `ports: could not read the environment of pid <pid>, so no card shows its ports: <reason>` | The daemon could not read the environment of a listener outside every card's process tree, so it cannot tell which agent started it. That listener shows on no card; every other card keeps its ports. Said once for each process | Nothing, unless a server an agent started is missing from its card; then report the line |
| `disk reading '<folder>': <n> unreadable entries, first error: <error>` | The daemon could not read that many files or folders inside it, so the `Disk` figure leaves them out. Said once until a reading finds none | Fix the permissions if the figure matters |
| `disk reading '<folder>': <error>` | The daemon could not read the folder itself, so the cards that count it show no disk figure. It tries again at every reading, and says so once until one works | Act on the error |
| `disk reading '<folder>': exceeded 20 s CPU budget` | The folder is too large to read. The cards that count it show no disk figure, and the daemon leaves the folder alone until the last of them closes | Nothing, or start the session in a smaller folder |
| `disk reading timed out after 300 s` | One pass over the folders ran out of time. The folders it did not reach keep their last figure and come first in the next pass. Said once | Nothing |
| `disk reading: <error>` or `disk reading exited with <code>` | The process that reads the folders did not start or ended early, so some cards may show no disk figure until a later reading works. Said once | Nothing, unless the figures stay away; then report the line |
| `disk free: <error>` | The daemon could not read the free space, so the foot gives no low-disk warning. Said once | Act on the error |

Some phone gateway failures show only in `~/.claude/agents-sidebar-status/gateway.log`:

| Line in `gateway.log` | What it means | What to do |
| --- | --- | --- |
| `not started: <reason>; waiting to be stopped or replaced` | The gateway could not start: its copy's `VERSION` is unreadable or not UTF-8, it cannot make or read the link folder, the link folder is not a real directory of your user's with mode 700, or it cannot open `gateway.lock` or bind `gateway.sock`. It stays running, says why once, and serves nothing. Every 30 s it reads `current`, and once an install has moved that to a changed copy it stops, and launchd starts that copy | Fix the reason, then run `./install.sh`: it restarts a gateway with nothing listening on `gateway.sock`, and warns, naming `gateway.log`, when it still does not answer |
| `gateway.lock is held by another gateway; trying it again every 30 s` | Another gateway, such as one started by hand, serves `gateway.sock`. This one starts when that one stops, and stops for launchd to start the new copy when an install moves `current` | Nothing, unless the other gateway should not run; then stop it |
| `could not trim the log: <error>` | The gateway could not cut its log to its last 256 KB at start, and started all the same | Report the line; the log keeps growing until a start trims it |

## The white panel

iTerm2 keeps every tool identifier it has seen in its `NoSyncDynamicTools`
preference, and the Toolbelt menu picks a tool by its display name. Two
identifiers both named "Agents" open whichever one iTerm2 finds first, which
can be a dead port. Rename the stale entry to bring the live one back:

```sh
defaults write com.googlecode.iterm2 NoSyncDynamicTools -dict-add <old id> \
  '{ URL = "http://127.0.0.1:1/"; name = "OLD-Agents"; }'
```

## Why STALE exists

A live connection error marks the panel `STALE` at once. A closed connection
retries after two seconds. A fresh heartbeat or a drawn frame clears `STALE`.

A heartbeat only proves the daemon is answering, so it carries the result of
its last read of iTerm2 as well. Without that, a stuck refresh would leave
every row and every permission badge looking current forever. The daemon
sends one right after the first frame of every connection, so a page opened
on a stuck daemon shows `STALE` at once. A frame the
page fails to draw counts the same way: the heartbeats keep coming, but the
list stays `STALE` until a frame draws.

## Tracing the statusline bridge

The bridge renders the statusline that was configured before the sidebar took
the slot, and the status line has one property that makes a slow render its
own worst enemy: Claude Code sets no timeout, but a render still going when it
next wants one is killed, and the kill asks for another render. A render that
loses that race can feed its own retry loop.

`AGENTS_SIDEBAR_BRIDGE_TRACE` records what each tick did and when, so a render
that never finished can be told apart from one that was merely slow. It is off
unless the variable is set, and setting it costs a `date` per event, so trace
both arms of a comparison or neither.

```sh
AGENTS_SIDEBAR_BRIDGE_TRACE=/tmp/bridge.log claude
```

Each line is `<epoch> pid=<bridge> ppid=<claude> <event> [detail]`:

| Event | Means |
| --- | --- |
| `entry` | A tick began |
| `cold` | No line rendered yet; this tick renders one and waits for it |
| `warm-printed` | The line went out: the one this tick rendered, or the last one kept when another tick holds the render or this one failed |
| `lock-taken` | This tick owns the render |
| `lock-held` / `cold-lock-held` | Another render is in flight; this tick adds nothing |
| `lock-stale` | A lock older than ten seconds was reclaimed |
| `cold-lock-age age=<n>` | How old the lock was on a tick with no line to show |
| `render-start` / `render-end rc=<n>` | The user's statusline ran, and how it ended |
| `cold-printed` / `cold-blank` | The first render produced a line, or produced nothing |
| `tick-end` | The bridge outlived its render; absent, the bridge was killed while it waited |

Reading it:

- `render-end rc=137` is a render killed with SIGKILL (128 + 9); `rc=143` is
  SIGTERM. Either means the line lost a race rather than took its time.
- `render-end` with no `tick-end` after it is the ordinary case of a slow
  render: Claude Code SIGKILLs a run still going about two seconds after it
  began, the kill took the bridge, and the render, in a process group of its
  own, finished anyway. Nothing is wrong.
- `render-start` with no `render-end` means the render itself died, and the
  lock it held sits until the ten-second sweep. Before the render had its own
  process group this was what every slow render did, and the line went most
  of a minute without a refresh.
- `render-end rc=0` a long way after its `render-start` is a render that is
  simply slow, which is a different problem with a different fix.
- `warm-printed` lands after `render-end`: the tick renders its own line and
  prints that, so the bar shows the event that caused it. The render is a
  background job in its own process group, and the tick waits for it rather
  than leaving it running, on purpose. The next section says why.

## Why the statusline goes dark

`cs-statusline` picks its light or dark palette by walking its parent pids up
to the tmux server. A render whose ancestors no longer reach that server fails
the walk and paints the dark palette, which against a light terminal reads as
a statusline that suddenly went dark.

The bridge therefore waits for every render it starts. A render started and
left makes the tick return sooner, but the bridge then exits while the render
is still going, the render's subshell is reparented to launchd, and the walk
breaks a link above the render. Tried on 2026-09-18 and reverted the same day;
`test_the_render_keeps_a_living_parent` guards it now.

The render does run in a process group of its own, which is a different thing:
the bridge is still its living parent while the walk happens, and the group
only matters two seconds later, when Claude Code's SIGKILL takes the bridge
and would otherwise take the render with it.
