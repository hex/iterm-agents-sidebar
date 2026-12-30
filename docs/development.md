# Development

How the panel works, and the parts that only matter when you change
it.

## The install and the port

`get.sh` is the one-liner's script: it clones to `~/.local/share/agents-sidebar/src`
and runs `install.sh` with its arguments. On an existing install it stops:
it is fetched unsigned, so it never updates one. `./install.sh` writes a stub into
`~/Library/Application Support/iTerm2/Scripts/AutoLaunch/`, and the stub loads
`sidebar.py` from the checkout. The daemon reads `page.html` from disk on every
request, so a change to the page alone needs only a reload of the panel
(Option-right-click, Reload). A change to `sidebar.py` needs the daemon
restarted. The new run takes a port the OS picks, so reopen the panel after
it from View > Toolbelt > Agents.

The install starts the daemon at the end when iTerm2 is running and no
Python process runs this `HOME`'s AutoLaunch stub: one whose arguments hold
the stub's own path or the `~/.config/iterm2/AppSupport` path iTerm2 starts
it through, or end in this checkout's `sidebar.py`, as a daemon's do once an
Update has restarted it. Install, uninstall and `restart-daemon.sh` match process arguments by bytes,
so another process's non-UTF-8 arguments cannot interrupt the check.
The check excludes `it2_api_wrapper`, a daemon of another `HOME`
and one of a `HOME` inside this one, and counts the daemon an Update runs the
install from. It leaves a running daemon alone and prints the
path to `restart-daemon.sh`. A launch error prints a warning without failing
the install. With iTerm2 closed, the install prints the manual start instructions.

To restart without quitting iTerm2, run `./restart-daemon.sh` from the
checkout. It checks that the daemon's process ID matches `endpoint.json`,
sends that process SIGTERM and waits for it to exit before asking iTerm2
to launch the script. With no daemon and no live endpoint, it goes straight
to launch. It checks that the new daemon is the only one it finds and owns
both `daemon.lock` and `daemon.sock`. Each wait lasts up to 60 seconds by
default. Use `./restart-daemon.sh --wait 90` to allow 90 seconds for each.
Reopen the panel from View > Toolbelt > Agents to use the new port.

On SIGTERM the daemon first takes its words off the tabs, waiting at most
two seconds for iTerm2. A second kill joins the stop already running.
An update whose new code cannot start ends the daemon rather than leave the old one serving.

If the script refuses, check the reason before launching anything by hand.
You can quit the running script in Scripts > Manage > Console. In `ps`,
look for the `venvs/3.10/bin/python` process running the stub or this
checkout's `sidebar.py`. The `it2_api_wrapper.sh` parent also names the
stub. Starting a second copy while the first is running leaves two daemons.
Once the daemon has exited, nothing starts it again by itself. With iTerm2
running and the stub installed, use Scripts > AutoLaunch > agents_sidebar
or run:

```sh
osascript -e 'tell application "iTerm2" to launch API script named "agents_sidebar"'
```

Check that `ps` shows exactly one daemon, then reopen the panel.

The hook runs from a copy, not from the checkout. `install.sh` copies
`plugin/` to `~/.claude/skills/agents-sidebar`, and that copy is what Claude
Code and Codex run. An edit to the hook needs `./install.sh` again. Each
event runs the hook's scripts fresh from disk, so they are live once copied;
only a change to `hooks.json` also needs `/reload-plugins` in a running
session. `install.sh` renames in only the files whose content or mode
changed, because Claude Code reloads the hooks module, `hooks/link.tsx`,
when that module or a file it imports changes, or when a new folder takes the old one's place.
A reload keeps the registered tools but clears the module's state until
`session.start` runs again, so `link.tsx` knows its five tools by their
fixed names, reads the partner link when a partner tool call comes before
its first tick, and answers a call that arrives before then.

The daemon binds `127.0.0.1` and checks a token of 24 random bytes on every
request, including the event stream. It also refuses, with a 403, a request whose `Host` is not `127.0.0.1:<port>`, so a page that reaches the port under another name, as DNS rebinding does, gets nothing. The panel itself reads the live frames
over a WebSocket at `/live`, with the same token, because WebKit allows six
HTTP connections to a host and a stream held open in every window's panel
would leave a sixth window none for its requests.
The panel can ask seven things about a
session: focus, send, prompt, close, resume, stash and answer. Alerts are not among
them: the daemon decides sounds, banners and the focus move from its own
reading (`alerts.py`), so a page that fell behind cannot replay old ones.

`send` types raw keys. `prompt` types the agent's next input, and the daemon
refuses it, with a 409 and the reason, when the session has gone, for a session
on another machine, while the session waits on you, after its agent has exited,
for a pane listed under `SESSIONS` (a plain shell, where an agent that quit
cleanly leaves its pane), while its prompt is in vim `NORMAL` mode, or while
another program is in front of the agent: the agent's process group is not its
terminal's foreground process group, and the
reason names that group's leader ("nvim is in front"). Membership is the test,
not leadership: under a `cs` wrapper bash leads the group, and for Codex its
node launcher does. Both come off the rebuild's one process listing. For a row
with no agent pid, such as a Codex that has published nothing yet, the daemon
asks only whether it waits or has exited. `type_keys` sends every stroke with
`suppress_broadcast=True`, so with iTerm2's broadcast input on, only the
card's own pane gets it, never the other panes of its group. tmux copies keys
on its own, past iTerm2: while a pane's `synchronize-panes` is on, tmux types
each key it gets for that pane into every pane of the window. So `type_keys`
asks tmux before the first stroke (`Bridge.tmux_refusal`), about the pane the
last rebuild placed the session at (`tmux_seat`): a pane of iTerm2's tmux
integration (`IntegrationPane`), asked with `display-message` over that tab's
own tmux connection, and a session whose foreground job is tmux
(`TmuxClient`), asked with `list-clients` at each socket in the user's own
tmux folder. The answer carries the pane's id beside the option
(`SYNC_FORMAT`): for a target it cannot find, `display-message` falls back to
no pane and prints `0`. On, `type_keys` refuses the keys as
`tmux_synchronized`; no answer for the pane within `TMUX_TABLE_SECONDS` as
`tmux_unread`. Every refusal `type_keys` makes, these and a remote pane's,
comes back as an `AnswerRefused` with nothing typed, and the daemon log says
`typing refused`, the session and the reason.

`stash` takes a session id and no text on the same `POST /action` from the Mac
or a phone. Under the pane's answer lock, `type_keys` checks the remote and
tmux rules. The daemon checks the Claude row and prompt report. Only
`draft` or `photos` lets Ctrl+S through. Just before writing, the daemon reads
the tty's processes, editor mode and `user.claudeState` again. Claude Code
must still hold the foreground. Stash allows a waiting question or permission
prompt. A phone photo or lone Enter still refuses either.

The card waits for another click to answer. The daemon remembers when it sent
Ctrl+S, even if iTerm2 hasn't answered the write. Only a hook `UserPromptSubmit`
with `turn_started` strictly later than the write at the hook's whole-second
resolution lets another stash through. A tie keeps the hold. A message
queued behind an open question leaves that clock alone.
The daemon can't see a manual Ctrl+S and a restart forgets the hold.

`answer` carries a card's click, and the daemon types only the keys that pick
that option onto the question the card drew the button for (`answer_click`). Its
reply waits for the typing: 200 `{"ok": true}` once every key is in the pane;
409 `{"error": reason, "code": code, "typed": k}`, with how many keys are in the
pane, when it typed none or only some. `error` is the reason in words, for
people; a client acts on `code` alone, one of `sidebar.ANSWER_REFUSALS`:

| `code` | Refusal |
|---|---|
| `malformed` | a malformed answer |
| `not_on_card` | an agent whose prompts the card does not answer: an omp card, keys the panel does not know, a Codex pick-any question |
| `no_question` | no question is waiting |
| `no_gate` | no permission prompt is waiting |
| `no_gate_id` | the permission prompt carries no id |
| `not_yes_or_no` | a permission prompt takes yes or no |
| `replaced` | another question or permission prompt stands now |
| `answered` | already answered from the card, the phone's or another panel's |
| `cut_off` | An answer was cut off here. Finish it in the terminal. |
| `wrong_step` | the wrong step of a set |
| `not_an_option` | not one of the question's options |
| `remote_pane` | a remote pane's rule from `typing_refusal` |
| `tmux_synchronized` | tmux would copy the keys to every pane of the pane's window: its `synchronize-panes` is on |
| `tmux_unread` | the pane is in tmux and no tmux server answered what its `synchronize-panes` is |
| `draft` | the Claude Code session's prompt box holds unsent text, as its mod reports, or its mod dropped a checked prompt; or the box of any session may hold the text of an earlier prompt cut off before its Enter (`Bridge.left_hold`) |
| `session_gone` | the session has gone |
| `access_changed` | the phone that asked lost its admission |
| `iterm2_refused` | iTerm2 answered a key with a status other than OK, such as `SESSION_NOT_FOUND`, or refused it |
| `unanswered` | iTerm2 did not answer a key within `ANSWER_KEY_SECONDS`, or a Claude Code session's mod gave no verdict on a checked prompt within `SEND_SECONDS` of its Enter |
| `takes_no_prompt` | A `prompt` fails `prompt_refusal` under the pane's lock, or the live pane check refuses the phone's lone Enter. For `stash`, another program holds the foreground, vim is in `NORMAL` mode, the agent exited or the live check can't confirm Claude Code still holds the pane. |
| `not_claude` | `stash` needs a Claude Code agent row |
| `nothing_to_stash` | the prompt is empty or the daemon has no reliable report |
| `stash_held` | the panel already stashed a draft in this session and the hook hasn't reported another message |
| `unknown_notice` | a phone answered a notification the Mac never sent it, one without that button, or one whose question no longer stands |

Claude Code holds a question or a permission prompt while its prompt box has
unsent text, and keys typed then go into that text. Only the session can see
its box, so the mod in `plugin/hooks/link.tsx` reports it: its `prompt.edit`
and `prompt.change` hooks file `draft.json`, `{"draft": true}` or
`{"draft": false}`, in the conversation's folder under
`~/.claude/agents-sidebar-links/`, beside the `ready` file the mod rewrites
each second. It writes when the box changes between empty, unsent text and
phone photos alone, never per key,
and a report runs four processes, a `chmod` and a `mv` for each of its two
files. The `prompt.edit` and `prompt.change` hooks do not wait for it, so
typing never does; a checked submit waits for every report before it files its
verdict (`fileTaken`, `fileDropped`). It also reads the box and files what it
holds, an empty box too, at `session.start` and when `/clear` or resuming
moves the conversation to another folder, so each folder with a fresh
`ready` gets a report.
`links.draft_state` reads the report for a Claude row before the daemon
remembers the click, so a refused click is not spent. `draft` refuses with the code
`draft`. Without a fresh `ready`, with no `draft.json`, or with a report that
is not exactly one of those two objects, nothing says what the box holds: the
daemon lets the keys through and logs `answer <session>: no draft report`
for answers and raw sends. The daemon checks Claude rows only.
`Bridge.draft_hold` is the one check. `Bridge.act` asks it, through
`Bridge.draft_refusal`, for a card's answer and for keys that reach such a row
as `send`, from Cmd+Enter on its card, a phone's keys or a banner's button, and
through `Bridge.type_prompt` for a `prompt`. While the report says `draft`, the
daemon types nothing. The reply to a `send` waits for its typing, as
an answer's does, so `/action` answers a refused one 409 with
the code `draft`, and `Bridge.answer` posts a plain notice, `not answered:`
and the refusal's words, in the banner's place. A banner's Reply to a finished
turn, Mac card commands and phone replies and commands go as `prompt`.
After the other prompt checks pass, the draft check applies even to a
Claude row that has finished its turn. When the refused request came from the
Mac, `draft_hold` also brings the pane forward (`Handoff.DRAFT`). A phone's
refusal leaves the Mac's focus alone, and the app's toast offers **Stash**.

Each report also files `photo-box.json`, `{"photos": true}` or
`{"photos": false}`: true while the box holds at least one phone photo, a
mention of a file with a 20-letter `.jpg` name in `phone-photos` or
`phone-shots` under `~/Library/Application Support/agents-sidebar`, or an
`[Image #N]` token, and nothing else but whitespace (`boxKind` in
`plugin/hooks/photo-send.ts`). `draft.json` says true for such a box, so a
daemon that reads only `draft.json` holds every key there. The mod puts
`photo-box.json` in place before `draft.json`, so a box that gains text never
reads as photos beside a draft. Each tick the mod also writes `checks-sends`
in place beside `ready`, as it writes `ready`, holding the session id, to say it checks
prompts, but only while ctrl+x enter, the Enter of a checked prompt, reaches
`chat:queueSubmit` there: `editorMode` is not `vim`, and
`~/.claude/keybindings.json` is absent or parses with no binding of
`ctrl+x enter` or `ctrl+x` alone and no mention of `chat:queueSubmit` at all,
not even one that binds it to ctrl+x enter as Claude Code does by default
(`chordReachesQueueSubmit` in `plugin/hooks/photo-send.ts`).
`links.checks_sends` counts it while it names the session and is at most
`CHECKS_SECONDS` (3) old (`links.marker_fresh`), so a mod that stops
writing it stops counting within seconds. A read that finds it empty or part
written names no session, so it counts as a mod that cannot check. A mod without the check never writes
it, so once a session runs such a mod the marker goes stale while the
`photo-box.json` an earlier load left stays. The daemon reads the marker once
per prompt and passes that reading on. `links.draft_state` answers `photos`
when both reports say true and the marker is fresh, and otherwise reads
`draft.json` alone. `Bridge.draft_hold` refuses every key into such a
box with the code `draft` but a `prompt` that is not a slash command.

A `prompt` that ends in Enter and does not start with `/`, nor with `!` into
a box read `empty`, into a Claude row whose `checks-sends` is fresh
(`links.checks_sends`) and whose box reads `photos` or `empty`, is a checked
prompt (`Bridge.checked_prompt`). A lone
Enter into an empty box submits nothing, so the daemon types it with no check,
as it types any prompt into a session whose mod cannot check. A slash command
is never checked: one that runs as a fork raises no `prompt.submit`, so no
verdict would come. Into an empty box it goes in with no check, and a box of
photos holds it with the code `draft`, since after the photos it reads as
text, not a command. A prompt that starts with `!` into an empty box is a
shell command in Claude Code, which raises no `prompt.submit` either, so it
goes in with a plain Enter and no check; after phone photos it reads as text
and the daemon checks it as any prompt. Into a Claude row the daemon types each
carriage return of a prompt, alone or before a newline, as a newline, a line
break in the same prompt, and each tab as a space (`prompt_keystrokes`), since
Claude Code takes a typed carriage return for Enter, which would submit the text
before it with no check, and drops a typed tab. The text so ends in one Enter,
and `send.json` holds what the pane gets. The daemon first removes every `sent-*.json` in the
folder, so a verdict that landed past its prompt's bound does not stay, then
writes `send.json`, `{"nonce", "typed", "expires"}`: 32 hex digits, the text
it types before the Enter, and the epoch second `ANSWER_SECONDS` (5) after the
write, when the route has answered; a write that fails types nothing. It types the text in one write and the
Enter as ctrl+x enter, `QUEUED_ENTER` (`"\x18\r"`), in another, so Claude
Code submits by `chat:queueSubmit` and the submit says `wait`. It then reads
`sent-<nonce>.json` every `SEND_POLL_SECONDS`, for up to `SEND_SECONDS`
after the Enter. The mod's `prompt.submit` hook checks only a composer submit
that says `wait` while a live `send.json` holds a nonce no checked submit has
gone in on (`expectedSend`), so your own Enter and a bridge submit go in untouched and
leave it for the panel's Enter. It runs `checkSend`: with each phone photo
mention and `[Image #N]` taken out of both, the submit's trimmed text must
equal `typed` trimmed, and every attachment must be an image with a phone
photo's name. The hook drops a submit that fails, which leaves it in the box,
files the report of that box, then the verdict
`{"nonce", "sent": false, "reason"}`, and leaves the nonce live for the next
such submit. One that passes and that the hooks beneath it take takes the
nonce then, and files `{"nonce", "sent": true}` once the report of the box
Claude Code emptied for it has landed, so a prompt the daemon types after the
200 reads an empty box, not the photos. A drop beneath it or by the hand-off
files `sent: false` with that drop's reason and leaves the nonce live, as a
failed check does. The hook drops
every submit that says `wait` and finds `send.json` past `expires` by at
most `LATE_SECONDS` (30), with `sent: false` and the reason
`Not sent: the panel's prompt came too late`, and remembers nothing of it, so
your own ctrl+x enter cannot use up the refusal before the panel's late Enter;
an older one counts as none. The mod never removes `send.json`. `sent: true`
answers 200 and `sent: false` 409 `draft`, its `typed` counting the
strokes in the pane, bringing the pane forward for the Mac and logging
`prompt dropped`. With no verdict within `SEND_SECONDS` of iTerm2's reply to the
Enter the route answers 409 `unanswered`; when iTerm2 gives none, that wait
starts `ANSWER_KEY_SECONDS` after the Enter. A verdict that comes after the
route's 504 goes unreported. The daemon removes `send.json`, then the
verdict, only where no Enter of the prompt can reach the mod unchecked: a
refusal by the pane's rules or tmux, which answers its own 409, a key iTerm2
turned away or did not answer before the Enter, a phone that
lost admission before the Enter, which answers 503, and a verdict that says
sent. Every other way out leaves both, so an Enter of the prompt that comes
later is still checked: a verdict that says not sent, which may be on your own
ctrl+x enter while the panel's is still on its way, no verdict in time, typing
that raises, which answers 500, and a cancel. Your own ctrl+x enter while the
panel types can also make the panel answer held although its prompt then goes
in: it files `sent: false` on the live nonce, the panel's Enter then passes and
files `sent: true` over it, and the daemon, which may read the first verdict
before the second lands, answers 409 `draft` and brings the pane forward.
Until the next checked prompt replaces it, a `send.json` left so checks each
submit that says `wait` until one passes and goes in or `expires` comes, then refuses as
too late every such submit within `LATE_SECONDS` after. A pane takes one
prompt, answer, keys sent or phone photo at a time (`Bridge.answer_locks`),
each holding the lock through its last key, a checked prompt through its
verdict. Under the lock a prompt asks whether the session takes a prompt
(`Bridge.prompt_refusal_now`: the row's rules, and for the phone's lone Enter
the pane, read only then) and reads its box, an answer checks its question and
reads the box, keys sent read the box, and a photo reads the pane. Each then
reads what the one before it left, and a prompt queued behind another is never
typed into a session that one left waiting on you. After a wait on that lock the
route may answer 504 while the typing and the wait go on.

The check has four known gaps, left open:

- The box check reads Claude Code's `[Image #N]` tokens as photos even when no
  image came with them, so a literal `[Image #1]` typed at the Mac reads as
  phone photos, and a reply after it passes with no attachment. Only those
  tokens and white space can go in with the reply: any other text makes the box
  a draft. Nobody has measured what Claude Code does with a typed literal token.
- A `send.json` that an unanswered prompt left lasts only until the panel's
  next checked prompt into that session replaces it. If that prompt then stops
  before its Enter, as when the phone loses access, its clean-up removes
  `send.json`, and the first prompt's Enter, if it reaches the mod after that,
  goes in unchecked. That takes Claude Code stalling past the `SEND_SECONDS`
  (3) wait and keys of yours racing the panel's typing.
- When the report of the box Claude Code emptied for a passing submit fails,
  the mod still files `sent: true`, so the folder keeps the box from before
  the submit, and the panel may refuse its next prompt or slash command into
  that session as unsent text until a report lands; the failed report shows a
  toast. That gap errs toward refusing.
- A throw in the mod's `prompt.submit` hook after a submit passed the check,
  from the prompt fill or the toast that hold it back while a hand-off or a
  partner's task runs, falls to the hook's catch, which lets the submit in with
  no verdict and the nonce live. The daemon answers that prompt unanswered, and
  until `send.json` is more than `LATE_SECONDS` past its expiry, the mod checks
  each Ctrl+X Enter of yours in that session against it and drops it back into
  the box.

A `wrong_step` 409 also carries `"step": k`, the step the set waits on, the
set's length for its Submit step, since another client may have answered the
step this one offered; 503 `phone access changed`
when the phone that asked lost its admission meanwhile; and 504 once
`ANSWER_SECONDS` (5) pass with keys still to type, which go on, since a cut
would leave half an answer in the pane. An answer's keys go through
`iterm2.rpc.async_send_text`, whose reply `Session.async_send_text` drops, with
broadcast input suppressed, so only the card's pane takes them. Each key waits
at most `ANSWER_KEY_SECONDS` (10) for iTerm2's reply; past that, the typing stops.
A key sent and not yet answered, when the bound passes, a Forget cancels the
answer or the send raises, may be in the pane, so the click stays spent and the
409 counts it in `typed`: only iTerm2's reply, or a refusal before any key went
out, gives the click back. A send that raises answers 500 `{"error": "typing the
answer failed: ...; look at the pane"}`, and the daemon log says `answer failed`. A session takes
one answer at a time: a click that arrives while another types waits for it to
end, past a 504 too, and is then checked against the question and step as they
stand. `Sidebar._answered` waits on the
dispatched `Bridge.act`, and `Server.answer` awaits it on the loop that types,
so `/action` stays off the worker routes whose reply limits the phone app reads
(`panel-reply-limits.json`). The phone gateway relays the status and the body
as the daemon wrote them; a Forget of the asking phone's own pairing cancels
its connection, so it gets no answer, as on any route.

A `send` and a `prompt` also wait for typing, whichever agent runs in the row.
Both return 409 with the code and the words of what refused the keys: `draft`
for unsent text, `type_keys`' own refusal, `remote_pane`, `tmux_synchronized`
or `tmux_unread`, or `iterm2_refused` for a key iTerm2 turned away
(`Bridge.type_all`). Either can also end in `session_gone`, and a `prompt` in
`takes_no_prompt` or `unanswered`. The route first checks a `prompt` against the
last rebuild (`prompt_refusal_in`), and that refusal is a 409 with `error` alone,
no `code` and no `typed`. A key iTerm2 never answers outlasts the route's 5 s, so the
reply is the 504 below; the typing ends `ANSWER_KEY_SECONDS` after that key, and
what waits for the pane types next, after a checked prompt's Enter once the
mod's verdict lands or `SEND_SECONDS` more pass. Text cut off before its Enter
may stay in the box, so `Bridge.type_into_box` puts the session in
`Bridge.cut_off`, and `Bridge.left_hold` refuses the next `prompt` there with the
code `draft` and nothing typed, brings the pane forward when the Mac asked, and
takes the session out, so the prompt sent again goes in. It refuses once because
the daemon cannot see whether you looked, least of all from a phone. It asks no
mod what the box holds, since a report comes a moment after the box changes. The
session stays in when the phone that asked has lost its admission, or when the
prompt waited for the pane until `HEARD_MARGIN_SECONDS` before the route's 504 or
longer, since nobody may hear the refusal then. One known gap: a phone that drops
its connection before the 409 reaches it keeps its admission, so it uses up the
refusal unheard, and the next prompt joins the text; the phone then says the
reply may have happened. A lone Enter passes, since it submits what the box holds,
and a `prompt` that went in takes the session out. A `send` is never held, but
one cut off counts, as its question may have closed. The set lives in memory, so after a daemon restart the next
prompt joins the text. Both verbs use the same 503 as an answer if the phone loses admission before
a refusal or between two keys. A `send`
uses the same failure and timeout messages as an answer. For a `prompt`,
504 carries `{"error": "the prompt was still being typed after 5 s"}`
and 500 carries `{"error": "typing the prompt failed: ...; look at the pane"}`.
The daemon logs `prompt failed: ...` on the 500. Other dispatched actions,
`resume` among them, return 200 without waiting for typing.

The server also takes `POST /accounts` (switch, add, rename, read), `/update`,
`/statusline`, `/tab-status` (takes iTerm2's `cc-status` hook out of Claude Code's settings), `/context`, `/reopen` (opens a past conversation that `GET /past` listed), `/link`, `/untie`, `/github` (opens the repository
or releases page the daemon builds), `/rebuild` (registers the panel again under a fresh URL, so iTerm2 builds its web view anew in every window: the reload button's right-click menu), `/stop-port` (`SIGTERM` to the holder of a port a card showed in the daemon's last reading, once a fresh `lsof` and `ps` show the same process still holds it), `/open-port` (opens `http://localhost:<port>` for a port a card showed in that reading), `/show-path` (shows a path in Finder when the card the body names lists it; refused to a phone), `/closed-windows/restore` (takes `closed-layout.json` when its `layout.identity`, a digest of its windows, is the `offer` the body names, rebuilds the windows iTerm2 closed and answers what it opened and resumed, the ids of the windows it made (left out for a phone), and each pane it left a shell, with why), `/closed-windows/dismiss` (takes `closed-layout.json` the same way and opens nothing; the daemon answers either with a 400 when the body names no identity, and with a 409 once the file no longer exists, when another offer stands, or when it cannot take the windows out of `layout.json`, which keeps the offer), `/taskmaster` (see [The taskmaster](#the-taskmaster)), `/page-error` and `/page-focus` (see [Keyboard hand-offs](#keyboard-hand-offs)). No endpoint runs arbitrary code.
Every effect of a POST route a phone may ask for runs through `Sidebar._effect`, right before it happens, and a malformed body still gets its 400 first. `/accounts` (a switch, a read), `/update` and `/github` wait before their write, so they read the admission again right before it, and `/stop-port` right before the signal. A phone that loses its admission with its request in flight has the effect dropped. Another phone's Forget gets the request 503 `phone access changed`; a Forget of its own pairing or a suspension cancels its connection, so it gets no answer. A worker thread already past its last check finishes. An update that installed restarts the daemon whether or not the phone that asked is still admitted, and the daemon refuses `POST /uninstall`, `POST /page-focus` and `POST /show-path` from a phone.
`GET /phone` answers the Settings row's object, and `POST /phone/pair`, `/phone/allow`, `/phone/deny`, `/phone/forget` and `/phone/reset` change it; `POST /phone/tailscale` opens `tailscale_cli.DOWNLOAD_URL` with `open`, a fixed address the body never names. `POST /phone/networks/on` and `/phone/networks/off` take `{"hardware", "router"}`, the router's hardware and IP address as the row showed them, and change `phone_networks` in the settings file; the daemon writes it, after the gateway answers Turn on with 200 only while that pair is still the network it reads (409 otherwise), and then posts `/switch` so the gateway reads it at once. Turn off of a pair not in the list is 409; Turn off writes the file alone, so it works with the gateway down. Each read-change-write of the settings file holds `sidebar.SETTINGS_LOCK`, which `save_settings` takes too, so a save never undoes a Turn off. While the gateway cannot read `phone_networks` in the file, Turn on and Turn off are 409 and a save of another setting writes it back as stored, so the row keeps saying so until the owner fixes it. All of them are refused to a phone, and so is a `POST /settings` that names `phone_access` or `phone_networks` (`MAC_SETTINGS`); the Mac's own `POST /settings` naming `phone_networks` is 400, and so is anyone's naming `taskmaster_left`. A save that fails, from `POST /settings` or either networks route, answers 500 and writes one `daemon.log` line naming the settings file and the OS error.
`POST /uninstall` checks the token, then accepts an object containing only
the optional boolean `keep_accounts`. An empty body or `{}` defaults to false.
Malformed JSON, unknown keys and other value types return 400 before a job or
log exists. When true, it passes `--keep-accounts` as a separate script argument.
Otherwise, the script deletes saved logins. The route prepares a private log in `$TMPDIR`.
It sends 202 with the log path before starting this checkout's `uninstall.sh`
in its own process session. A pending job holds the open log through the
response, so launching does not reopen a path. A failed response closes it
without launching; a failed launch writes its error into the log. Repeated
requests return 409. The route works in development checkouts too.
`POST /review` takes `{"pane": "<pane id>"}` and asks that pane's partner to
review its change. A refusal returns HTTP 409 with the reason in `error`.
`/live` also refuses a request whose `Origin` header is not `http://` plus its `Host`: a WebSocket skips the browser's cross-origin rules, so that header is what keeps a page on another origin from reading the frames. A request with no `Origin`, such as a script's, passes on the token alone.

Once a reading of iTerm2 has worked, the first or a later one, the daemon writes its port, token and
pid to `~/.local/share/agents-sidebar/endpoint.json`, readable by your user
alone, so `agents-sidebar` can reach `/events`. That puts the token on disk
where before it lived only in the Toolbelt URL. Anything running as you can
read it, and anything running as you can already drive iTerm2 through its
own API, so the file grants nothing new. The command's `status` and `wait`
read `/events` and send no action. `agents-sidebar uninstall` resolves the
command's symlink, runs its checkout's script and returns the script's exit
status. Its `--keep-accounts` flag keeps `~/.config/agents-sidebar/accounts.json`
and its Keychain items while the other panel data goes. It leaves the checkout
and prints a quoted command to delete it. The pairings, this Mac's phone key
and the push keys go with the rest, `--keep-accounts` or not, so every device pairs again after a
reinstall. When launchd still holds the phone gateway 10 s after the script
boots it out, the script leaves the gateway's files, the photos, the pairings,
the phone key and `gateway.log`, names them, and exits 1. It also leaves
`phone-push.json`, `phone-voice.json`, `push/` and `agents-push`, which it does not name.

Settings offers the same uninstall behind an inline confirmation. Its page
state moves from idle to confirmation, submission and acceptance. On a Mac
with the gateway's LaunchAgent installed, the confirmation also names the phone
gateway, the photos phones sent and the paired devices. The confirmation
counts all records in the latest account snapshot, including failed readings.
An unavailable store gets a warning without a count; a known empty store gets
no account warning. **Keep my account logins** is a switch that starts off and sends
`keep_accounts`. A refused or failed `POST` returns to confirmation with the
reason and keeps the choice and count. Cancel, Escape and outside clicks cancel
only before submission; reopening resets the choice.

The statusline bridge treats exit 127 as a missing command and writes
`status line: <command or script> not found`; other failures keep the
cached line. Uninstall removes `statusLine` when the saved command names a
missing absolute script path. It preserves relative paths, whose working
directory belongs to Claude, and restores existing script paths.

## Keyboard hand-offs

Each keyboard move that the daemon makes, iTerm2 reports or the panel's page
reports writes one `keyboard:` line to `daemon.log`. If a focus steal shows an
iTerm2 or page line and no daemon cause line near it, the daemon did not
cause it.

- The daemon writes `keyboard: activate <session> for <cause>` just before
  `Bridge.activate` gives a pane the keyboard. `Bridge.activate` is the only
  caller of `Session.async_activate`. It writes `keyboard: <move> for <cause>`
  before each other move: `new window` or `new tab` for a reopen,
  `new window` for each window Restore rebuilds, `hotkey press` when a focus,
  a bring or a draft refusal presses a hidden hotkey window's key, `browser` before `open`
  for a port's Open, a GitHub page or Tailscale's download page, `Finder` before
  `open` for a path in a card's Disk list, and
  `close pane <session>` before a card's Close, after which iTerm2 gives the
  keyboard to a pane beside it. `<cause>` is a
  `Handoff` value: `focus`, `bring`, `return`, `resume`, `reopen`,
  `restore`, `show path`, `open port`, `github`, `tailscale download`, `draft` or `close`. A line for a
  phone's request ends in `from a phone`. `bring` comes from two places:
  Bring it forward on a blocked session, or a click on a notice. The
  `alert bring <session>` or `notice answered <session>` line just before it
  says which.
- The daemon writes `keyboard: panel registered, build <n>, reveal on` each
  time it registers the panel, at start and on every rebuild. `reveal on`
  means it asks iTerm2 to reveal a panel that is already registered.
- The daemon writes `keyboard: iTerm2 <kind> <id>` for each focus change
  iTerm2 sends. The kinds are `app active` and `app inactive`; `window-key`,
  `window-current` and `window-resigned` with the window id; `tab` with the
  tab id; and `session` with the session id's first 8 characters. The daemon
  subscribes alongside `iterm2.App`'s own subscription, and the library hands
  each notification to both.
- `keyboard: page <focus|blur> target=<kind> pointer=<ms|none> key=<ms|none> hasFocus=<true|false>`
  comes from `POST /page-focus`, which the page sends on its window's `focus`
  and `blur` events. `pointer` and `key` are the ms since the page's last
  `pointerdown` and `keydown`, read in the capture phase. `target` is the
  kind of `document.activeElement`, one of `FOCUS_TARGETS` in page.html or
  `none`, `body` or `other`. `PAGE_FOCUS_TARGETS` in sidebar.py holds the
  same set. The daemon answers 400 and logs nothing when a key is missing,
  extra or of the wrong type, or when the target is outside the set. It
  answers a phone 403. A refused or failed report reaches only the page's
  console.

## Phone access wiring

The camera's **Send** key sends a `prompt` with just a newline to the shot's
original session through `POST /action`. Before typing a phone's `prompt`
that sends Enter alone to a Claude Code row, `Bridge.act` calls
`pane_refusal` just as it does before a photo's stroke. A refusal at that
point types nothing and goes to `daemon.log`, and the route answers 409 with
the code `takes_no_prompt` and the refusal's words. After `pane_refusal`, the Enter goes on as any
Claude prompt does: into a box of phone photos alone the Enter makes a checked
prompt whose `typed` is empty, so the route answers 200 once the mod says
Claude Code took it, and 409 with the code `draft` while the box holds other
unsent text, holds phone photos in a session whose `checks-sends` is not
fresh, or when the mod dropped the submit.
`type_photo` never asks `draft_refusal`, so a photo or shot goes into a box
that holds unsent text.
Reply, command tiles and prompts from the page skip this read.

`PhoneRuntime` in `phone_runtime.py`, in the phone gateway's process, owns phone access's lifetime. It reads `phone_access` from the settings file at its start, at each `POST /switch` and at each `GET /hello` on `gateway.sock`. A `POST /settings` from the Mac that names `phone_access` saves it, sets the daemon's own flag, which every lease's admission reads, and posts `/switch` from a thread of its own, so the answer waits on nothing; the daemon says `/hello` once when its link starts. The setting never passes through a rebuild. The gateway takes the records lock at its start and holds it until its stop; under it, at once and whatever the setting and Tailscale say, it replaces a records file of an earlier format with an empty one and logs the file and the format it held. On opens the identity, opens the records and builds `PhoneAccess` whatever Tailscale says, then starts the address watch. Every 10 s, or at once after a `/switch` or `/hello`, the watch reads the local network (`phone_network.read_local_network`) and the turned-on networks from `phone_networks` in the settings file; every 30 s it also reads the shared `TailnetReader` for this Mac's tailnet IPv4 address. It passes each reading through `phone_watch.step` and performs the actions it returns: `Open` when nothing listens yet, `Listen` when the addresses change while some listen, `Close` when the set is empty. A reading's address set (`Reading.addresses()` in `phone_watch.py`) is this Mac's local IPv4 address while the owner has its network turned on, and the tailnet address while Tailscale runs. `PhonePorts.listen` takes the whole set: one `_Listener` per address, each with a server of its own for the panel port and, while a window is open, for the pairing port, at the same port numbers on every address. An address that leaves closes its servers and ends the connections made at it, those still closing included; one that joins binds; the rest keep running, and so do the forwards and leases a phone started, which belong to its pairing, not to a connection. A refused bind at one address leaves the others; `PhoneRuntime` keeps it in `_refusals`, logs it once, and puts back in the watch only the addresses that bound, so the next reading binds the missing one again. With nothing bound, the runtime stops `PhonePorts` and the row holds `port_held` or `bind_failed` for the first refused address, local before tailnet; with no address to bind at all, it holds `no_address`, and the network part says why for each. A window's pairing port binds at every listening address; once the gateway has tried every bind and none holds at an address that listens, as when the last address that had it goes, `PhonePorts._end_window_bound_nowhere` closes a window no device has used and keeps the refusal for the row's `ended`, and leaves one holding a request to its deadline. The QR (version 2, `phone_qr.pairing_string`) carries every address whose pairing port holds for the window: the local one as `l` with this Mac's `.local` hostname as `h` (`phone_network.read_local_hostname`, LocalHostName under `Setup:/Network/HostNames` through scutil, read at each draw and at each reading while the window's QR carries a local address, in a daemon thread of its own as the local network is, one at a time, a read that has not ended a second past its 2 s reading as none), and the tailnet one as `t`; then the ports `p` and `q`, the key hash `k` and the code `c`. When the gateway cannot read the hostname, it draws no QR, the row's `qr.unmade` says why and the log says it once; the next reading draws a QR left unmade again, a QR already drawn for the same addresses stays when a later read fails, and a hostname that reads differently draws it again with the same code. The runtime draws it once the binds under way end and again whenever those addresses change, a pairing bind landing at a joining address included (`PhonePorts.on_pairing_bound`); the QR drawn before stays while every address on it still has its pairing port, until the runtime draws the new one or a failed hostname read leaves it unmade, a draw that keeps the QR drawn before checks the addresses again, so the runtime draws at once a pairing bind that lands while it reads the hostname, and the log says when `on_pairing_bound` raises while the binds go on. The row's `network` object carries the local network read or why there is none, the tailnet address read, `tailnet_cause` (why the tailnet gave none, `tailscale_missing`, `tailscale_unreachable` with the reader's words taken in the same read, or `no_ipv4`), `tailnet_held` (null, or while the address is one kept through a read Tailscale did not answer, `since`, the epoch second of the good read that gave it, and `reason`, the unanswered read's words), `listening` (the local and tailnet addresses whose panel bind has finished and holds, never one still binding), `refused` (each refused bind, panel or pairing port, with its address, port and the OS's words, or null for a port held), the turned-on networks, and `networks_unread`, why the gateway could not read `phone_networks`; the page draws the ways in as lines, this network's with its state and Turn on or Turn off, then Tailscale's with the address that listens (Suspended beside a bound address while the row reads suspended), followed while the answer carries `tailnet_held` by "Tailscale did not answer, address read … ago" with the read's words, in the warning colour and with the row's one-second clock running for the age, or its `tailnet_cause`, and names each refused bind its status does not already name under the address it concerns. A tailnet read that gives no answer (`tailscale_cli.NoAnswer`: the command did not end within its 5 s, or did not run) is not a failed read: `TailnetReader` keeps the last good address and reports the hold (`held()`), `PhoneRuntime._read_tailnet` passes it on as `phone_watch.HeldRead`, whose address `Reading.addresses()` takes as a good read's, so `step` decides nothing and the listeners and their connections stay. The third unanswered read in a row (`phone_tailnet.UNANSWERED_READS`) gives the address up and reads as `tailscale_unreachable`; with the 30 s between reads and the 5 s a read may take, that is about 75 s after the first slow read began. Any read that answers ends the hold and starts the count again: a good one with its own address, so a changed address moves the listeners, and an answer with no address (a backend not running, no IPv4, a failed exit, output that is no JSON object) at once. A hold never opens a listener: at each reading, `PhoneRuntime._read` reads a hold as `tailscale_unreachable` unless the watch has the held address bound, which covers a watch just started, a Tailscale that went missing meanwhile, a refused bind and listeners that a reading that raised closed. A failed or stopped tailnet read takes only the tailnet address away: `Listen` unbinds it and ends its connections while a local address keeps listening and the row stays ready; with no address left, `Close` stops `PhonePorts`, a window no device has used closes with it (`PhoneAccess.close_unused_window`), and the `PhoneAccess` stays, so nothing suspends, the row lists the paired phones and a request waiting on Allow or Deny, a Forget's write goes on retrying, and the row names the failure. Each reading tries again to open records the On could not open, with any replacement of an earlier format that did not land at the start, and nothing binds until they open; each `Open` builds `PhonePorts` on the `PhoneAccess`. The `Open` that follows the owner's turn on (`/switch`) or a Reset opens the first pairing window when the records hold no phone; the setting read at the start or at a `/hello` opens none. A refused bind or a failed watch action ends only the `PhonePorts`, and Off, a Reset and the stop end both; both are one-way, so the next `Open` builds new ones. Turn on reads the local network afresh in `POST /phone/networks/on`, a route `gateway.sock` awaits, and refuses with 409 while the watch is not running; a refusal puts its read on the row at once and wakes the watch, and a read that found no network answers why. `PhoneRuntime._read_local` reads the local network in a daemon thread of its own, so the gateway's stop never waits for a read under way; one read runs at a time, and one that has not ended a second past its 2 s reads as no local network, naming that. A read that raises on the status's shape is a failed read like any other. An unspecified (`0.0.0.0`) or multicast tailnet or local address counts as no address, and the read names why. A local network read that raises reads as no local network, naming the error, so only the local address's ports close. Any other reading that raises (`PhoneRuntime._read`: the tailnet read or the networks turned on) gives no address: every listener closes, the `PhoneAccess` stays, the row reads `checking` with the error as its `reason` unless it reads `records_unreadable`, which no reading changes, the log says it once until a reading lands, and the next tick reads again, the tailnet included, since a tailnet read that raised leaves none to reuse. The runtime logs a failed step or action and the next tick runs, and an `Open` or `Listen` that left nothing bound starts the next reading from an empty watch, which opens and binds again. `_tear_down` runs each part's stop even when the one before it raised; a failure leaves the row suspended, stopping, and Off keeps the lock on every path. `PhoneRuntime._forgotten` keeps a Forget whose write had not landed when its `PhoneAccess` ended, and the next build of a `PhoneAccess` drops it from the records. Reset suspends the `PhoneAccess` for `resetting`, which expires an Allow mid-write, forgets every pairing (or, with none built, writes the records empty itself), waits until a write lands, and only then calls `phone_identity.make_identity`; it stops the watch and closes every address's ports before it waits on the records, and a Reset that raises before its tear-down starts the watch again; `open_identity` makes a key only when the folder does not exist. One mutex orders Off, Reset and each tick's actions. While the local address listens, `PhonePorts.listen` also registers this Mac's Bonjour record there (`phone_bonjour.Advertisement`): `_agents-sidebar._tcp` at the panel port, named for the key hash in unpadded base64url (`phone_bonjour.instance_name`), through `DNSServiceRegister` in libSystem by `ctypes`, on the interface index `if_nametoindex` gives for the turned-on network's interface; the gateway refuses an index of 0, which would advertise on every interface. The call runs in a daemon thread; the loop reads the reference's socket (`DNSServiceRefSockFD`) with `add_reader` and runs `DNSServiceProcessResult` only once that socket turns readable; the reply callback lives as long as its reference, and the gateway deallocates the reference once, with its listener (`PhonePorts._shut`) or when `PhonePorts._advertise` withdraws it, so the record goes on Turn off, Off, a move, a failed read and Reset. A reading of the watch that moves no address, with the ports open, calls `PhonePorts.advertise`, which registers a refused record again, the row showing that refusal until the retry ends otherwise so a refusal that lasts pushes no revision (the listener holds the new record before it starts, so one refused at once, with no index or a start that raised, never leaves the row with none), and withdraws a record on another interface than the reading's and registers it on the new one. A refusal at the call, in the reply or after a first success, a reply without `kDNSServiceFlagsAdd`, which takes the name back, a `DNSServiceRefSockFD` of -1, whose replies nothing could read, a socket lookup that raises or a descriptor `add_reader` rejects, each of which leaves the reference deallocated once, and a start that raises (`Advertisement.start`, the exception as the cause, every port left bound) end the record until that reading, logs `Bonjour could not register on <interface>: <cause>` only when the cause differs from the last one logged for that address (`phone_bonjour.SaidRefusal`, one per address in `PhonePorts._said_refusals`), which a registration that succeeds there clears, so the same refusal after it logs again, and puts `{"state": "refused", "cause"}` under the row's `network.bonjour`; a rename logs both names and sets `renamed`, which the page names. The tests stand mDNS in (`tests/bonjour_standin.py`), except `tests/test_phone_bonjour.py`, which registers on the LocalOnly interface and browses it, a killed process's record included. Each phone `/live` starts with `PhoneRuntime._live_addresses`, which reads nothing itself: the addresses the last reading wants, sent only whole, when every one of them listens (`_listening`), with the local one beside the hostname read last. The watch starts a hostname read at each reading that finds a local network, a QR draw at the same reading sharing the read under way, and never waits on it, so a hung `scutil` holds neither a reading nor a stream; every read, a draw's included, keeps its result for the next `/live`. While an address is still binding or the OS refused its bind, and while no read has given the hostname, the stream carries no addresses, since the app keeps `l` and `h` together and saves the set in place of its own: a partial one would erase what it saved. It logs a failed hostname read once, until an addresses event goes again. The app (`phone-app/Sources/PhonePairing/MacDial.swift`) dials the saved addresses and the hostname together, the first ready with the Mac's key winning and the others cancelled and closed; a pairing poll dials its proven candidate alone first and the rest together only once it ended. The panel's look (`MacDial.panel`) also browses for the Mac's Bonjour instances (`BonjourInstance`: the key hash alone or followed by ` (n)` from 2), dials the bare hash whenever the browse finds it and at most 3 suffixed names, the lowest number first within one batch of names and in arrival order across batches, and stops the browse once it has dialled both. It counts an instance that reaches ready at no IPv4 address or at another port than the panel's (`MacDialConnection.resolved`) as a failed dial, a browse that threw `MacDialPolicyRefused` as one more candidate refused by policy, whatever it found first, and one that fails otherwise or accepts none within its window (30 s while the look dials a local candidate with the Local Network prompt unanswered, else 5 s, so a tailnet-only look ends in 5 s) as one more failed candidate; a pairing exchange never browses. `MacBrowser` in `MacConnection.swift` is the `NWBrowser`, and throws `MacDialPolicyRefused` for `kDNSServiceErr_PolicyDenied`: at once when the browser fails so, and when it waits so only once the owner has answered the Local Network prompt. Two denials still read as Mac not found, not Local Network denied, until the iPhone check (§5, item 11 of the spec): a tailnet-only pairing, where no local dial ever records the prompt answered, and a browser already waiting so when a dial records the answer, since its state handler runs only on a change; the app probes and streams a look won at an instance at the IPv4 address its connection resolved to. `PanelEvent` decodes the addresses event, refusing a field given twice, a second data line, and an unspecified, multicast or broadcast address; `PanelAddressLearning` keeps what a run dials and saves, only from a `/live` that passed the key pin. `PanelLoop` runs the panel's looks and its card (`MacReachCard`), `PanelShown` holds what the panel shows and what a reading that the Mac no longer accepts this device clears, `MacDialWaiting` decides a `.waiting` dial, and `PanelPause` the waits Retry ends. `MacFailureReadings.swift` decides what a failed connection (`MacConnectionError`) means: how a look ends, what a probe and a pairing poll observed, and whether a pairing request goes again. No package test reaches what stays in `phone-app/App/`: `MacConnection`'s Network.framework handling (which `.waiting` and failure it reads, a cancellation that comes once the connection is ready, which leaves it usable, and the address and port a Bonjour instance resolved to); `MacBrowser`'s `NWBrowser` and how it reads a Local Network refusal; `PanelSession`'s timers, the 10 s with no current frame and the 30 s with no reply, its wiring of the loop to SwiftUI, and the dial `send` hands `PanelSending.send`, which the Simulator end-to-end run reaches (see Tests); and `PairingFlow`'s phases, its screens and its keychain and `UserDefaults` storage.

The app's panel actions live in `phone-app/App/` too. `PanelAnswering.swift`
holds the answer rows for both the list card and the tray. `PanelAnswers`
builds the request for the current step of `PanelAsked`. `PanelActions` keeps
the ticks, pending answer and accepted mark by session, including each
teammate's own session. Retry calls `PanelActions.answer` again, so the
same pending answer holds both surfaces until the Mac replies.

`PanelListTouches` observes the list’s scroll view without recognizing a
gesture or delaying touches. `PanelListHold` keeps the frame, status and
age clock together from the first touch until one second after the last
lift or cancellation. The newest update then draws. The tray, detail
column, Settings, answer marks and toasts stay live.

`PanelListMoves.swift` moves the list. `PanelNewQuestions` scrolls to the card of the last session
that `PanelFrame.asksAnew` finds, as page.html's `announce` does. `PanelCardMoves` makes a card
that the Mac does not lift for its state (a row without `band`) a drag onto the others of its
section. A drop reads the settings for the order and the remembered names, sends `/untie` for a card
with a `partner`, and saves `order` and `hand_order`, even when the Mac refuses the untie.
`PanelHandOrder` works the names out from the Mac's latest frame as page.html's `dropOrder` does,
but a card passes two linked ones at once, since the daemon places the two together. The app
sends one move at a time. The list keeps its last draw while `PanelCardDrag` holds a card, for 20 seconds at
most. The list itself is one loop over section heads and cards (`PanelListLine`): a loop of cards
inside a loop of sections went on drawing a card's old content after it changed section.

`PanelListPositions` records each lead card’s top in scroll content
coordinates. For 700 ms after the card appears or moves by at least
one point, `PanelAnswers` ignores list answers and ticks on that card,
including its teammates’ rows. Scrolling alone leaves the tops unchanged.

The list uses `panelAnswers` to decide which cards offer rows. The tray
also shows options for omp. On a card, taps on display-only options,
teammate headers and child lines open the tray. VoiceOver reads those
lines and unreadable questions with the name in `panel.sessionCard`.
Each answer and tick remains a separate button. The lock backdrop,
settings preview and Simulator
captures get no answer sender. The preview sets `panelButtonsHidden`, so
VoiceOver skips its answer, tick and command buttons.

For a `draft` refusal, the toast offers **Stash** until a tap or dismissal.
The list, tray and Reply sheet leave the terminal closed. `PanelActions`
sends `PanelRequest.stash` for the refused request's session without text
and disables the button until the Mac answers. The toast confirms the
stash or shows the Mac's reason. The phone never repeats the original
action on its own.

`PanelTray.swift` draws a card's tray as a message above a fixed action bar. The message holds the previous and next session buttons, the sender, the question's answers or the task title, the report, the rows of its work and its Details page (`PanelDetails.swift`, over `PanelRow.details` and `PanelCommitGrid` in `PanelSessionFacts.swift`), the Context read that `PanelContextBreakdown.swift` reads and draws (`PanelContextBlock`), and each listening port with Open and a held Stop. The action bar holds the tiles `PanelTileAction.offered` takes from page.html's card menu, its drag and its housekeeping commands (Untie for a partnered card, Review too while no task is open between the two and the card is not working, and Link to… where `PanelCardLinks` finds cards it can link to). Its icons are Show, Open terminal, Camera and Send photo, with Resume in Show's place on an exited card whose row says `resumable`, and More holds the rest, with the project's commands (`PanelRow.menuCommands`) inline up to six and past that in `PanelCommandList`, the filtered sheet that `PanelCommandChips`' **+N** on a resting card opens too (`PanelCommands.swift`). `PanelClosedWindowsCard.swift` draws the frame's `closed_windows` at the head of the list; its two buttons send the `offer` the frame named, and it waits for the next frame to take it away. The destructive ones in More (`/clear`, Close) open a confirmation dialog. The action bar's Reply opens `PanelReplyField` in a sheet of its own. `PanelHoldTile`, for a port's Stop, an account's Switch and the settings sheet's Update, sends after a 1 s hold and offers VoiceOver and Switch Control an action named `Confirm: <hint>` in its place. On iPhone the tray is a sheet; on iPad it replaces the card in the detail pane, since the list beside it already shows the card. `PanelSettingsSheet.swift` is the settings sheet's first page: the foot's offers (a held Update, the statusline bridge and the tab status hand-over), a row for each `PanelSettingsTopic` with `PanelSettingsTopic.summary(of:)` under its name, Answer from notifications, rows that open `PanelHistory.swift` (History's rows, each reopened on the Mac) and `PanelActivity.swift` (the last seven days, summed by `PanelActivityWeek.span` as page.html's `activitySummary` sums them), and the page of the panel's own setup (Rebuild and the two GitHub pages). `PanelSettingsTopicPage.swift` draws a topic's page and holds the table of page.html's settings rows but Mobile access; the On a card page pins `PanelBuckets.previewCard`, the first card that shows its report, drawn with the values the sheet holds. `PanelSettingsStore` holds those values for the first page and every page it opens, saves each change and reads the settings again after a save the Mac did not answer. `panelSwitchRow` makes a whole row its switch: a tap anywhere on it turns the switch, and VoiceOver reads one toggle. `PanelScreen` sets `panelScale` from the iOS text size outside its sheets, so the tray and Settings grow with the list. `PanelSettingRail` draws a slider whose knob carries a UIKit pan, so a drag that sets off up or down scrolls the page; given the names of its stops it marks each on the rail and counts in stops, as the taskmaster's two do (`PanelStops`). `PanelTaskmasterPage.swift` is the taskmaster's page, which the list's hood opens as the sheet's first page (`PanelSettingsSheet.Start`) and Settings as one of its topics; [The taskmaster](#on-the-page-and-over-the-wire) says what it reads. `PanelAccountActions.swift` adds the account strip's Switch, Rename, Add and Read to Limits. `PanelActions.swift` sends every request through `PanelSession.send`, keeps it running past the sheet that started it, and words its `PanelResult` as a toast with `PanelOutcome.of`, in page.html's words for a refusal; it keeps a resend for a request that never reached the Mac, which the toast's Retry calls, except for an action confirmed first (`heldToConfirm`): a held Stop, Switch or Update, or Close or `/clear` from the dialog. Such an action's toast offers no Retry and says `Hold <action> again to send it.`, or `Confirm <action> again to send it.` for Close and `/clear` (`PanelTrayFacts.confirmAgain`). An accepted toast goes after 4 s and other outcomes except a Stash offer after 12 s, or after a minute on the Simulator when the launch environment sets `TOASTS_STAY`, as `PanelActionUITests` does; a sheet draws the toasts over itself, and the panel beneath draws none while a sheet is up.

The terminal view lives there as well. `PanelTileAction.offered` adds **Open terminal** for a row whose `tmux_pane` the decoder read (`PanelPane`: `%` and 1 to 10 digits; the app sets aside a row with any other value), and `PanelTray` presents `TerminalScreen` over the tray for one `TerminalVisit`, which holds the `TerminalSession` on screen, each pane's unsent text and the order **next** steps in (`TerminalRound`: the frame's order at the open, later panes after them); a step leaves the session and opens another, so the cover stays up, and the title, the state and the camera are read from the row of the pane on screen; a row without one ends its message with "No terminal: …". `TerminalSession` sends `POST /term` through `PanelSession.openTerminal`, which dials as `send` does and keeps the candidate that answered, then dials the socket at that candidate (`PanelSession.terminalConnection`), since a terminal id opens only at the gateway that made it. The app speaks the socket's WebSocket itself, over `MacConnection.bytes()` and `write`, not through `NWProtocolWebSocket`, so it can read the body of a refused upgrade: `TerminalConversation` in `phone-app/Sources/PhonePairing/` builds the upgrade, takes a 101 only when its `Sec-WebSocket-Accept` matches the key, `Upgrade` says `websocket`, `Connection` says `Upgrade` and it turns on no extension, masks every frame, answers pings, echoes a close, sends `{"resize": [cols, rows]}` inside 20 by 5 to 500 by 200 on open and on each change, splits typing into frames of at most 64 KiB, and closes with 1002 on a frame the socket never carries. `TerminalOpening` builds `POST /term` and reads its answer, `TerminalEnd` holds every end with the line the view shows (the spec's list beside decision 6), `TerminalKey` each key-bar key's bytes and `TerminalComposer` the composer's. SwiftTerm 1.99.5 draws the pane (`TerminalPane`), with Metal unless `TerminalSession.drawsWithMetal` is false, which draws it with Core Graphics; the key bar and the composer replace SwiftTerm's own accessory row. SwiftTerm is a package dependency of the Xcode project alone, pinned exactly with its `Package.resolved` committed, never of `Package.swift`, so `swift test` does not build it; its package graph carries a build plugin, so a command-line `xcodebuild` needs `-skipPackagePluginValidation`. Leaving the view or the app's foreground sends the close (1000) and only then ends the connection. `TerminalRuns` keeps each open's conversation with its own connection: the task that reads a connection changes only its own run, so a close or an end that arrives late from a terminal the owner left reaches neither the terminal opened again nor a socket the app is still dialling.

A phone's notifications start in the daemon. After each rebuild `phone_push.Notices` takes the questions that stand in the rows and, with `notify` and `notify_done` on, the turns that finished unseen, and while one is due `Bridge.check_away` reads `mac_presence` on a thread. Away, the daemon posts the notice to the gateway (`POST /notice` on `gateway.sock`), the gateway runs `agents-push`, and the pairings it names in its reply are the ones whose answer the daemon takes. A question the taskmaster leaves (`Duty.left`, which holds none that is only put off, nor one the owner's own switches leave, nor one with a key in it, which may still land; after a restart `Duty.take_up` reads the reason back from the record) makes its notice due once more under the same id, with the reason ahead of the question. `Bridge.check_away` reads the switches again right before that. APNs replaces the first by the session's collapse id. On the phone, the `AgentsSidebarNotice` extension (`phone-app/Notice/`) opens the seal with the key it shares with the app through the App Group and registers a notification category for that notice's buttons. Only the extension writes categories: iOS replaces the whole set at each write. A tap starts the app in the background, where `NoticeAnswering.swift` sends `POST /notice-answer` with the answer key, which needs no Face ID and works on that route alone. `NoticeSwitch.swift` turns it all on and off. The formats, the authorization rows and the failure modes are in [the phone push design](superpowers/specs/2026-12-23-phone-push-design.md).

With the pairing's first certificate, `POST /voice` registers, replaces or removes a separate voice certificate.
Only that certificate can use `GET /waiting` and `POST /waiting` on the panel port. It works while the phone
is locked. Mobile access marks enrolled devices with `voice: true`. The gateway forwards each request on
a lease. The daemon lists blocked sessions oldest first and rechecks the full question under the session's
answer lock before each keystroke. A masked command counts as partial. A set uses the card's steps through
Submit. Once a step has been typed, the phone lists the set as `screen`. Between complete steps the card can
continue. A card or voice write cut inside a step, including Submit, or a key without an iTerm2 reply leaves
the set to the terminal until the question changes. Replacing or removing the
certificate closes its leases. See the [voice design](superpowers/specs/2026-12-30-carplay-voice-design.md).

While another panel holds `daemon.lock`, the daemon reports `link_held` and retries the lock every second without touching `daemon.sock`. When the other panel exits and releases the lock, the daemon takes it, removes any stale socket, starts listening and logs `link: daemon.lock taken after another panel let it go; serving phones`. It sends the same `GET /hello` as at startup so the gateway reads the setting again. The gateway retries its presence connection independently. When presence connects, the daemon bumps `phone_rev` and the panel can refresh the row without a restart. If binding fails during takeover, the daemon releases the lock, logs the error and stops retrying.

`GET /phone` and the page's pairing routes reach `PhoneRuntime` through the daemon's `GatewayProxy`, from a worker thread; with no gateway to ask, the daemon answers the row itself, as `gateway_unreachable`, `gateway_mismatch` or `link_held`. A frame carries only `phone_rev`, because frames also reach paired phones and the pairing code must not. The daemon owns that number and bumps it whenever the gateway's presence connects, speaks or ends; a change mid-rebuild pushes the last complete frame with only its `phone_rev` changed, and a stream opened mid-rebuild starts with that frame too. `PhoneAccess.on_change` runs after anything the row shows may have moved; the runtime compares the row it would answer with the last one and bumps its own revision only if they differ, which presence then tells the daemon. `verified` is true once a pairing has made an authenticated request in this run, or when its record's `last_seen` is past its `created`; a pairing's first request of the run writes its `last_seen` at once, later ones at most once a day. The runtime draws the QR off the loop when a window opens, when the set of addresses whose pairing port holds changes, and at a reading of the watch while the QR stays unmade or carries a local address, whose hostname that reading reads again; it draws nothing at any other check. The row holds a window back until the runtime draws its first QR, and holds back a QR carrying an address whose pairing port went until the runtime draws the next one. A phone lost mid-answer or mid-stream, whichever `OSError` shows it, ends only that answer, or that live stream and its lease; the work an answer dispatched runs on. The gateway's stop at SIGTERM suspends phone access, closes every address's ports while it tries the records writes queued so far, and lets the lock go, within 2 s; the daemon's stop waits on nothing of phone access.

Every snapshot on `/events` and `/live` carries a top-level `focused_session_id`.
While iTerm2 is frontmost, this is the `session_id` of the current pane in
the current tab of its key terminal window. It is `null` when another app
is in front or no focused pane is known. The daemon reads focus at send
time and pushes a snapshot immediately when the focused pane changes or
iTerm2 gains or loses focus. During a rebuild it sends the last complete
list with the new focus.

Every frame from the first rebuild on carries `card_settings`, the fourteen settings that change what a phone shows of its sessions and accounts (`context_threshold`, `show_branch`, `show_model`, `show_task`, `show_task_activity`, `show_task_age`, `show_task_bar`, `show_agents`, `finished_first`, `finished_wash`, `project_commands`, `show_task_list`, `show_shells`, `auto_switch`), named one by one in `CARD_SETTINGS` so no other setting reaches a phone this way. The app's `PanelEvent` decodes them with every key required, together with what a card reads from fields the frame already had: each row's `state` (one of `working`, `blocked`, `idle`, `unknown`, `exited`; the app refuses any other value), `question` (a gate with its `tool`, or a choice with its `options`), `subagents`, `unseen`, `working_since`, `blocked_since`, `stop_error`, `resumable`, `commands`, `context_readable`, the work beside its turn (`tasks`, `tasks_done`, `shells`, `crons`, `heavy` with `usage`, and the `details` its cache line needs), `worktree_of`, `topic`, `doing`, `job`, `remote`, `rested`, `band`, what the Details page lists (`effort`, `colour`, `started_at`, `idle_since`, `agents`, `commits` and the rest of `details`), `remote_refusal` and the task's `reported_at`; the top-level `accounts` (each with `needs_login`, `outcome` and `fetched_at`, which decide whether an account has room and how old its figures are, and the store's `last_switch`, `next_switch`, `exhausted` and `error`), `disk`, `hosts`, `links`, `partners`, `codex` (its `windows`, the `reserve` it draws on and the `model` a new session starts on), `version`, `repository`, `terminal_font` and `terminal_background` (`#rrggbb`). The frame before the first rebuild has none of the top-level ones, so each is optional, and the phone works out ages from these epochs, so nothing in the frame changes with the clock. Each number must fall in its range, since a finite number past 2^63 crashes the app at the first conversion to a whole number: a time from 1970 to 2100 in epoch seconds, a task estimate or the `context_threshold` setting from 0 to 100, and a limit window's use or pace from 0 to 1000. A context figure is any number from 0 up, as the Mac prints it, and the app's words for it hold it below 10^15. A Claude row's `model` from its statusline reaches the frame only as text: `parse_status` drops a `display_name` of any other type. The app lists a row it cannot read, such as one with a value of the wrong type or out of range, or a `state` outside that list, apart with its label (its session id when the label does not read) and the field it failed on, and the rest of the frame stays live; an unreadable teammate (depth 1) whose `state` reads `blocked` still puts its lead under Needs you, and an unreadable lead (depth 0) whose `state` reads `blocked` is a card of its own under Needs you, with its teammates under it. The app leaves out a top-level field it cannot read, such as `card_settings`, `accounts` or `repository`, and names it the same way, while the sessions stay live; the app refuses a frame whole only when the frame's own shape is wrong, at the root, `groups`, or a group's `name` or `rows`. A question a hook filed reaches the frame only when it holds the shape the panel reads (`question_shape` with `local=True`); a question asked with no options keeps its text with an empty `options`. A task note's `title` and `activity` reach the frame only as text and its `ts` only as a number, never as a JSON `true`; anything else is `null`, and a card shows a note without a title. `tests/test_rebuild.py` keeps `phone-app/Tests/Fixtures/daemon-frame.json` equal to the frame a rebuild sends from its fixtures, and the Swift decoder's test reads that file and checks every field it decodes, so a change on either side fails a test; `WRITE_PHONE_FRAME=1` writes it afresh. The fixture holds a Claude at a permission gate with a running and a finished subagent; a Claude asking a choice question, whose task note has no title, with two subagents running and a working teammate at depth 1 that carries `working_since`; a Codex row that finished while unseen, with its task, model, context, branch and `provider`; a shell row; three accounts (one whose plan has no 5-hour window, one logged out with `needs_login` whose reading failed); Codex's 5-hour and weekly windows and the `reserve` it draws on; a `repository`; and a `terminal_background`. It holds no unreadable value; inline frames in the Swift tests cover those. A second file kept the same way, `daemon-frame-resting.json`, holds a command with the agent's reason for it, a resting Claude whose turn failed over a failed Codex job and whose project has four commands, an exited session to resume, and an offer of closed windows; `ActionsCapture`'s `resting` states draw it. Its `busy` states draw `daemon-frame.json` under `phone-app/UITests/BusyFrame.json`, written by hand: work under way on its rows, a worktree, another machine and what the Mac warns of. `tests/test_phone_frame_fields.py` fails when `page.html` reads a field of the frame, of a row or of a subagent that the app does not decode: decode it, or name it in the test's `NOT_ON_THE_PHONE` table with the reason. It takes the fields from the source text of the page, the daemon and the decoders, so it needs neither a browser nor Swift. What lies inside a field, such as the keys of a row's `details`, is outside this test.

A frame also carries `settings_rev`, a number the daemon bumps when a rebuild finds a setting changed since the one before. The page (`followSettings`) and the app's open settings (`PanelSettingsStore.follow`) then read `GET /settings` again, so a change made on one shows on the other. A save of their own that has no answer yet is never undone: the page waits for its answer before it reads, and each drops a reading that a save overtook. A save the Mac did not answer puts the app's switch back to the last value it read, and the app reads again every 5 seconds until the Mac answers.

The app sends the panel's requests through `PanelRequest` in `phone-app/Sources/PhonePairing/PanelRequest.swift`, one function per request `page.html` sends that the authorization matrix lets a device send (`phone.ROUTES`) but `/live`, and the requests the gateway admits apart from `phone.ROUTES`: `photo` and `shot` for `POST /photo`, `shotReply` for `GET /shot`, and in `NoticeRequests.swift` `registerNotices` and `removeNotices` for `POST /notices` and `answerNotice` for `POST /notice-answer`. The page sends none of them. Of those routes, only `/live`, which `MacConnection` opens, and pairing's probe, the `GET /settings` that `PairingExchange.panelProbe` writes, reach the Mac another way. No function builds `POST /uninstall`, and `PanelSetting` (`PanelSetting.swift`) has no case for `phone_access`, `phone_networks` or `taskmaster_left`, so the app cannot build a save naming one. Nor can the app build a request the daemon refuses or takes as a no-op: a prompt and the session id of an action, a Context read or a link are never empty, and a listener has a pid above 1 and a port from 1 to 65535, which the daemon refuses otherwise (400, or 409 for an empty session id at `/context` or `/link`); an option's number starts at 1 and ticks hold at least one option, since the daemon types nothing for either otherwise; and a save names at least one setting, each once, since a save of nothing changes no setting (the daemon still writes the sheet back). Only a failable init makes each (`PanelRequestParts.swift`, `PanelListener`). Each body is the page's own JSON: the keys `JSON.stringify` writes for the same action, a key the page leaves undefined left out, keys sorted, numbers in their shortest form; a `POST` but a photo's carries `Content-Type: application/json`. An answer to a question is a lone question's option, the option of a set's question at its index, the ticks of a multi-select question as a set, or a set's Submit, which carries only its one option. A save clamps a number outside its range to the nearer end, as the daemon's `_clean` does. The app builds a reopen only from a `PanelPastRow` that a reading of `GET /past` made, since the daemon reopens only a row of its last reading, and `GET /activity` asks for seven days, as the page does. Each request carries how long its reply may take once its connection is ready (`PanelReplyLimit`): 12 s for a route the daemon answers on its loop, 120 s for one it answers from a worker thread, 300 s for the activity report, a worker route whose cold read of seven days of logs has taken longer than 120 s, 930 s for an update, 30 s past the gateway's own 900 s bound on a forwarded request, so the app reads the gateway's 504 that the panel did not answer rather than giving up as it arrives, and 100 s for a photo, 10 s past the 60 s the gateway gives its body and the 30 s it waits for the typing; the spec gives the panel port no limit of its own, so these are the app's. The Python test writes the routes the daemon answers from a worker thread (the tuple in `Server.answer`) and the gateway's bound to `panel-reply-limits.json`, and the Swift tests check that each of those routes waits at least 120 s, every other request with a fixture 12 s (a photo has none), and an update longer than the bound. `PanelRequest.read` turns the reply into a `PanelResult` (`PanelResult.swift`): the typed answer, a `PanelRefusal` for each refusal the gateway or the daemon gives by its status and words, the generic refusals with the daemon's reason (400 as invalid, 500 as failed, and 404, 409, 415, 422 and 507 as declined), `notSent` when nothing happened (no candidate answered with the Mac's key, or the gateway found the panel not running), `noAnswer` when it may have happened (no reply in time, a connection that closed or failed, or the gateway saying the panel stopped answering or did not answer), and `unexpected` for a reply the app cannot read. A reply is JSON by its media type, whatever parameters follow it. The app reads each answer and refusal by the keys it needs, as the page reads them, and ignores a key the Mac adds to one. A settings answer must carry at least one setting a device may save, or it reads as unexpected; it keeps every setting it can read and names in `unread` the ones it cannot, such as a choice a later Mac added, and the ones the Mac's version does not have, so an app and a Mac of different versions still read each other's sheet. `PanelSession.send` dials as the panel's look does, with the identity `/live` uses, and hands the exchange to `PanelSending.send` (`PanelSending.swift`), where a reply counts toward the 30 s with no reply only while the run that sent it goes on (`PanelRuns`), so one landing after a lock or the background changes nothing. `tests/test_phone_panel_requests.py` binds the two sides. `PanelRequestFixtureTests.swift` writes each request's bytes to `phone-app/Tests/Fixtures/panel-requests/` and the settings a device may save, with their types, ranges and choices, to `panel-settings.json` (`WRITE_PANEL_REQUESTS=1 swift test` writes them afresh, else the test compares). The Python test reads each body's keys, and each value the page writes as a literal, from the function in `page.html` that sends it (`tests/page_source.py`), finds each action's verb at a call site of `act`, has `sidebar.answer_keys` type each answer fixture against a question standing on its card and checks the exact keys, checks the fixtures against every route but `/live`, every verb in `VERBS` and every op in `ACCOUNT_OPS`, checks the panel port admits each request, routes it through the daemon's real route handling, with History read by `past.rows` from transcripts the test writes and the read and rename account ops answered by `AccountMeters` on a store the test writes (a Keychain or network call fails the test), and writes the daemon's answer, as the gateway's own `_reply` relays it, to `panel-answers/`, and every refusal a request of the app can meet, from the gateway's handlers and the daemon's, to `panel-refusals.json` (`WRITE_PANEL_ANSWERS=1` writes them afresh, else the test compares). The Swift tests read each answer and refusal through `read` and check the typed result. A key renamed, or a value retyped, on the page, in an answer a route builds, in a History row, in a read or rename answer, or in a refusal fails a test on one side. The add and switch answers, which reach the Keychain, are rename's, and the other effects answer with stand-ins (a context breakdown, a link, a count of removed hooks), so a change made only inside one of those fails no test.

## Releases

The version sits in `VERSION`, in the plugin manifest, at the left of the bar,
on a `v` tag and in the phone app. `update.py` compares that file with the tags on the
checkout's `origin` once a day and, on request, fetches, verifies and
fast-forwards the checkout and re-execs the daemon. It follows a mirror whose
history was rewritten with a hard reset instead, when a key the installed
release lists signed the mirror's newest commit.

Every commit on the mirror is signed with the release key. `release-signers`
lists the keys a release may be signed with, in git's allowed-signers format
(`release namespaces="git" ssh-ed25519 …`), and `release-revoked` the public
keys no longer trusted. Update judges each new commit by the lists in the
commit before it, so a commit cannot vouch for itself; the installed
release's lists judge the head of a rewritten history, which has no
installed commit before it. That head must also revoke every key the installed
release revoked. Do not rotate or revoke a key on a rewritten history until
installs have crossed it: an install that skipped the rotating release gets
only a head signed by a key it never learned, and refuses it. To rotate, release
once with the old key a commit that adds the new key (and, to retire the old
one, lists it in `release-revoked`); the release after that is signed with
the new key.

To see an update take without touching your own install, clone the mirror
at the previous signed release and run it under a spare `HOME`, with iTerm2 quit
and a gateway label of its own: launchd knows the gateway by its label, not by
`HOME`, so under the usual label the run would replace your own gateway. The
clone's `VERSION` moves to the newest release, and the last line stops the
gateway it started:

```sh
git clone -q https://github.com/hex/iterm-agents-sidebar.git /tmp/clone
git -C /tmp/clone reset -q --hard v<previous>
AGENTS_SIDEBAR_GATEWAY_LABEL=com.example.gateway-test HOME=/tmp/fakehome python3 -c 'import sys; sys.path.insert(0, "/tmp/clone"); import update
print(update.take("/tmp/clone", "<newest>", lambda: None))'
launchctl bootout gui/$UID/com.example.gateway-test
```

A checkout with no `origin`, this one included, is offered nothing, and
Update there refuses with `no release is on offer`: it tests the failure
path only. `./release.sh "summary" [notes.md]` bumps it, runs the tests
on main and again on the public tree, pushes one squashed commit to the
mirror, and makes a GitHub release page with the summary, the notes file's
Markdown when one is given, and a compare link to the release before.
The script puts the version before the summary in the public commit, so
it refuses a summary that starts with a version number, such as `2026.12.2` or
`v1.2`.
The summary and the page, exactly as `gh` gets it, go through the same check as
the public tree before the script signs or pushes anything, and the page's links come
from the repository's owner and name, never from the remote's URL. It needs a
local branch `public`, a remote named `github` with one URL, the same for
fetch and push, on github.com (`https://github.com/<owner>/<name>`, or
` git@github.com:<owner>/<name> ` with or without `ssh://` before it, a
`.git` after the name allowed), since `gh` makes the page there, and
no `url.<base>.insteadOf` or `pushInsteadOf` rule whose base starts that
URL, since git would rewrite it for the push; it reads that URL from git
config as written, since `git remote get-url` gives one a rule has already
rewritten. Before anything changes, it reads `main` from `github` and stops
unless the local `public` is that commit, since a commit on `public` alone
would go out with the push unchecked; it signs the release onto that commit
and pushes with a lease on it, so a `main` that moved or went meanwhile
stops the push. It also needs `gh` logged in,
and the release key: `RELEASE_SIGNING_KEY` names
it, `~/.ssh/release-signing.pub` by default. That is the public half of a key
an ssh-agent holds (Bitwarden's, run with `SSH_AUTH_SOCK` pointing at it), so
git signs through the agent; a private key file works too. The key is not
this project's own: other projects can list the same one. It signs the public
commit and checks it against the previous release's lists before pushing. It
makes the tag under the public identity too, as a tag names its own tagger,
and pushes `main` and that tag alone, whatever `push.followTags` says.
Both scripts read each object as stored, never through a local replacement
(`refs/replace/`), since a push sends the objects themselves, and stop while
git would read grafts, which change the history it shows.

The check for personal words reads every file of the public tree, binary
ones as text, the target of each symbolic link as written, never followed,
every path name in it, and each text the run publishes. It
fails the run on an email address at any domain whose last label has a letter, in any case. The part
before the `@` is every ASCII letter, digit and mark an address may hold
there unquoted (RFC 5322's atext) and the dot. The check judges each address
alone and whole, so one that passes hides nothing beside it, and one that
merely ends in an address that would pass is a hit. Only these
pass: ` git@github.com `, an address at `users.noreply.github.com`, one at
`example.com` or `example.org`, and an image's scale, as in
`icon_16x16@2x.png`. It fails the run on a URL with a user name or password
before its host too, with a scheme or with none before its two slashes, on a secret, and on a scrub word: each word of `RELEASE_SCRUB="word word"`, and each line of
`.cs/local/release-scrub`, less one carriage return at its end, but blank
ones and those starting with `#`. That
file stays out of git and so out of every release. A scrub word matches as
written, as a whole word in any case, never as a pattern. A list that is
there but out of reach, behind a folder the run may not search or as a link
to nothing, stops the run; the run skips only a list that is not there.
A secret is a GitHub token (`ghp_`, `gho_`, `ghu_`, `ghs_`, `ghr_` or
`github_pat_` and at least 20 letters or digits), a Slack token (`xoxa-`,
`xoxb-`, `xoxp-`, `xoxr-` or `xoxs-` and at least 10), an AWS key id
(`AKIA` or `ASIA` and 16 capitals or digits), an API key (`sk-` and at
least 20 letters, digits, hyphens or underscores, after no letter, digit,
hyphen or underscore) or the line that starts a private key (five dashes,
`BEGIN`, any words, then `PRIVATE KEY`). A search that fails, or any step
of it that fails, or a search that cannot read a file, stops the run as a
hit does; only grep itself may exit 1, for no match. The refusal names each
place and the kind of hit, never the text it found, though the place of a
hit in a path name is that path.

The check has two known limits. It searches raw bytes, so an address or a
word that a binary file's metadata holds as UTF-16, or compressed, as in a
PNG's compressed text chunk, passes. And it finds an address only when the
part before the `@` is unquoted ASCII, so a quoted one, as in `"jane doe"`
before the `@`, or one with letters outside ASCII, passes.

Until the push starts, any exit, Ctrl-C included, takes the release back: the
bump on main, `public`, the local tag and the check worktree. A push that
reports a failure may still have landed, so once the push has started the
script asks the remote with `git ls-remote` first and compares its tag of the
version and its `main` with the tag object and commit the run made. With
neither there, it takes the release back the same way. With both there, it
keeps everything and says to make the release page by hand. Another tag of
the same version there is another release's, which took the number first: the
script says so and takes the release back. With only one of the two there, or
when it cannot ask the remote, it keeps everything and says to check the
remote before running it again.

Before each release, check the docs against what changed since the last tag:

```sh
git diff "$(git describe --tags --abbrev=0 public)" main --stat -- . ':!.cs'
```

For every change a user or a developer can see, the README, `docs/` and the
figures must say it, and nothing in them may still describe the old way.
Redraw the figures whose page parts changed (`python3 assets/make-<name>.py`).
The suite catches what a script can see (`tests/test_docs.py`: links, headings,
unlinked docs, actions, install flags, settings; `tests/test_figures.py`: each
figure is what its script draws); whether a sentence is still true takes a
read against the source.

A photo from a paired device never reaches the daemon as bytes. The gateway reads `POST /photo?session=<id>&send=1[&words=<text>]` on the panel port (an app from before the send asks with `session` alone and gets the photo typed with no Enter; `phone_ports.photo_session` refuses words over 2,000 UTF-8 bytes, with a control character or a leading `/`, before it keeps the photo) with a 3 MiB ceiling (`phone_ports.photo_ceiling`; every other route keeps `REQUEST_BODY_LIMIT`) and its body within 60 s, one upload per phone at a time. It checks the session against the `AGENTS` rows of the last snapshot it relayed to that phone and the bytes with `check_jpeg` (through `asyncio.to_thread`, off the loop), counts the upload among the phone's 8 forwards and reads `asker.admits()`. The folder's work runs on `PHOTO_FOLDER_WORKER`, one thread that takes one job at a time for every upload and the hourly sweep: `keep_photo` sweeps the folder, counts its photos and their bytes, and writes the file in one job, so no other write comes between the count and the write. A folder of `FOLDER_FILES` (2000) photos, or one the photo would take past `FOLDER_LIMIT` (1 GiB), answers 507 `the Mac's photo folder is full`. An upload cancelled during the write (a forget or a suspend) deletes the file once the write ends. The gateway reads `asker.admits()` again after the write, then sends `POST /type-photo` with `{"session_id", "photo"}`, plus `"send": true` and any `"words"`, on a lease, waiting 30 s for the answer. A held send keeps that lease open until it ends. `Server.answer` awaits that route on the loop only for a `FromGateway` asker, and the page's server answers it 404. `Bridge.type_photo` checks that the name is one of the folder's photos, that the row is a Claude Code session on this Mac (`photo_refusal_in`, then `prompt_refusal`), then reads the processes on the row's terminal (`read_tty_listing`, one `ps -t`, which may take seconds) and Claude Code's `editorMode` in `~/.claude/settings.json` (`read_editor_mode`), both off the loop, then `user.claudeState`, the row again and the session's statusline payload right before `type_keys` types the one stroke. The stroke is `@"<path>"` and a space (`phone_photo.stroke`) for a photo of at most `MENTION_BYTES`, 256 KiB, the most Claude Code attaches from an `@` mention, and for a larger one the path alone in one bracketed paste (`phone_photo.paste`), which Claude Code turns into an image as it arrives. The daemon reads the size with `os.stat(..., follow_symlinks=False)` through the held folder. `stroke_refusal` types only on evidence: the pid in `claudeState`, listed on the row's terminal running a binary named `claude` (the native install's, or a cs wrapper's copy), in that terminal's foreground process group, and its prompt out of vim `NORMAL` mode. It reads the vim mode from the payload of the agent's own process, by the start (`lstart`) that same listing gives the pid, never the last rebuild's, so the check reads an agent's own payload even when the agent started on the terminal after that rebuild. A payload that names no mode (none of the agent's own process, or vim mode off when it rendered) leaves it to the settings: `vim` refuses, and so do settings the daemon cannot read or parse, while `normal`, no `editorMode` or no file types. A question up, an exited agent, a fact it could not read (`claudeState`, the row's terminal, the listing, the pid on that terminal, its start), a pid that another program holds, another program in front, or vim `NORMAL` mode each refuse with a 409 that names it; a row a rebuild dropped meanwhile, or a pane iTerm2 no longer has when the daemon reads its state, is 404 `the session has gone`; any other failed read of the state is 409 `the agent's state could not be read`, and a row now on another terminal is 409. The stroke goes through `iterm2.rpc` with a `Landed`, as an answer's keys do: a stroke iTerm2 answers `SESSION_NOT_FOUND` is 404 `the session has gone`, any other status or an error reply is 409 `iTerm2 refused the stroke: <status>`, and a stroke with no reply within `ANSWER_KEY_SECONDS` (10 s) may be in the prompt, so the daemon answers it 504 `iTerm2 did not answer the stroke within 10 s; look at the pane`. The gateway accepts only exactly 200 `{"typed": true}`, or with `send` `{"typed": true, "sent": "now" | "turn end" | "no"}` with a `"reason"` exactly with `"no"`, or `{"typed": false, "sent": "turn end"}` for a photo the daemon holds untyped, and passes `sent` and `reason` on to the phone; a refusal the daemon answered deletes the file, a delete that outlives the upload's end; the daemon's 504 keeps it for the sweep, with the daemon's words in the gateway's log, and reaches the phone as 504 `the panel did not answer`; and an answer that never came leaves it for the sweep. `POST /type-photo` first shipped with `phone_link.PROTOCOL` 2. Camera shots and replies use protocol 3. In the app, `PanelRow.takesPhoto` offers **Send photo** where the frame says the Mac would type (`photo_refusal_in`, vim `NORMAL` mode included), and the terminal's composer shows a camera for the same cards. `PhotoPicking` opens a half-height sheet with a message field (`PhotoWords`: at most 500 characters and 2,000 UTF-8 bytes, no control character, no leading `/`) and a **Full size** switch, empty and off each time it opens, then Take Photo and Choose Photo (`PhotosPicker`, which needs no library permission), and hands the picked bytes, the `PhotoSize` the switch chose and the words to `PanelActions.sendPhoto`, which encodes them off the main actor with `PhotoEncoding.encode` in `phone-app/Sources/PhonePairing/`: an ImageIO thumbnail with the orientation drawn in, by default (`.fitted`) a JPEG at 0.5 with the long edge stepped down from 2576 px to 1024 px until one fits in 256 KiB, at full size (`.full`) at most 2576 px at 0.8, 0.7, 0.6 and then 0.5 until one fits in 3 MiB, each cut by `PhotoSegments.filtered` to the segments `check_jpeg` admits. Only that encoder makes a `PanelPhoto`, the one thing `PanelRequest.photo` sends, with `Content-Type: image/jpeg`, the session id percent-encoded but for the unreserved characters, and a reply limit of 100 s, past the gateway's 60 s and 30 s. `MacConnection.reply` writes a request 64 KiB at a time and passes the toast the bytes written after each part, so it reads `sending photo 40%`; a 404, 415, 422 or 507 with the Mac's words reads as declined, as a 409 does. `PanelRequest.photo` always asks with `send=1` and decodes `PhotoSendAnswer`; a `"no"` reads as declined, and the frame's `photo_send` becomes `PanelRow.photoSend`, the line on the list card and in the tray.

With `send`, `Bridge.type_photo` holds the session's `photo_locks` lock from its checks through the verdict, so no second photo lands between them. It types nothing while a turn runs: a row that reads working or blocked, a session that already has a held send, or, under `answer_locks` (`pane_refusal` with `require_idle`), a live `user.claudeState` that reads working, quiet or not (`parse_state(..., command_running=True)`). The photo then passes the checks `_type_photo` makes before its stroke, joins a `PendingPhotoSend` (the photos in arrival order, the words joined with one space, the conversation, one open lease per pairing that added a photo), and the answer is `"turn end"`. Otherwise `_type_photo` first waits in `wait_for_photo_box`, outside `answer_locks`, for up to `PHOTO_BOX_SECONDS` until `photo_box` reads `"empty"`, `"draft"` or `"photos"`, so a session whose box never settles leaves its pane free for other prompts and answers meanwhile. Under `answer_locks`, after `pane_refusal`, one more `photo_box` read right before the stroke decides (`photo_box_reason`): a box that reads `"photos"` or `"draft"` gets the photo typed with no Enter, and the answer is not sent with `the prompt already held photos that were not sent` or `the prompt holds text typed at the Mac`; any other reading the same with `the Mac could not check the prompt`, so a stale or torn check marker never lets a photo already in the prompt go out with the send. The wait comes before `pane_refusal`, so in a session whose box never settles, what `pane_refusal` finds (a live turn that holds the photo, vim normal mode, another program in front) comes after the wait. Into any other box `_type_photo` types the stroke and `submit_photo` polls `photo_box` for up to `PHOTO_BOX_SECONDS` (5 s) until the mod's report reads `"photos"` (`draft.json` says unsent text, `photo-box.json` says photos alone, and `checks-sends` is fresh), then, under `answer_locks`, reads `pane_refusal` and the live `user.claudeState` again and types the words and the checked Enter through `type_prompt` with a `PhotoSubmit` asker. A `PhotoSubmit` never falls back to a plain Enter: the daemon refuses a submit that would not reach the mod's check. The mod's verdict on `send.json` is the answer: none is `"now"`, a refusal is `"no"` with its words. A box that reads `"draft"` answers `the prompt holds text typed at the Mac`; a stale or missing `checks-sends`, or a mod that is not running (`ready` stale), answers `the Mac could not check the prompt` once the 5 s pass; a running mod that never reports the photo answers `the Mac did not find the photo in the prompt within 5 s`. A turn that starts between the stroke and the Enter also answers `"turn end"`, with that photo already in the prompt (`in_prompt`). `step_photo_sends` runs in `_rebuild_once` before the frame goes out: it sets each agent row's `photo_send` (`{"state": "waiting"}` or `{"state": "not sent", "reason"}`) and starts a held send in a task of its own once the row reads idle. The held send (`place_held_photos`) waits in the same `wait_for_photo_box`, through `photo_box_refusal`, for up to 5 s for a fresh report on the box. An empty box, or one that holds only the hold's own photo, gets the held photos typed and then the submit. Otherwise the Mac types the held photos with no Enter and ends the hold not sent: `the prompt holds text typed at the Mac` for a draft, `the prompt already held photos that were not sent` when a photo or shot went in without a send during the hold (`other_photo_ns`, the time its stroke landed) and no box report filed after it (`draft.json` newer than that time, `held_photo_box`) reads empty, or the box held photos before the hold typed any, `the prompt no longer holds the photo` for an emptied box after the hold's photo went in, and `the Mac could not check the prompt` with no fresh report. A turn running again while the held photos go in keeps the hold: the photos already typed leave the list and set `in_prompt`, and the rest stay held for the next idle rebuild. A hold that has decided not to send ends with that reason when a turn interrupts its strokes after one of them landed in that pass, or at once for `the prompt no longer holds the photo`: the photos not yet typed stay out of the prompt, in the folder for the sweep. A pass that typed nothing leaves the hold as it found it, and the next idle reads the box again, except for `the prompt no longer holds the photo`; `other_photo_ns` clears only once a held photo lands into a box fit to send. No hold carries a decision from one idle to the next. Only an empty reading waits for a report newer than an extra photo's stroke: a stroke only adds to the box, and the mod files a report only when the box's kind changes, so an older report of text or photos still holds. Before the turn ends, a hold drops only when the session goes or exits, the conversation changes, or a lease no longer admits. A Forget of any device shuts every request lease, so it drops every held send. A dropped or failed send leaves a `PhotoSendNotSent` for 600 s. Holds live in the daemon's memory, so a restart forgets them, and a photo never typed stays in the folder for the sweep.

`PanelRequest.shot` sends `POST /photo?session=<id>&kind=shot`. The gateway
uses the same JPEG checks and worker as for **Send photo**, keeps the file
in `phone-shots` and adds `"kind":"shot"` to the body of `POST /type-photo`.
The phone gets the file's name in `photo` beside `ok` on success or beside
`error` when the stroke may have landed. A refusal that deletes the file
names no shot. The gateway keeps the last 16 names it returned to each
pairing in memory. Forget drops that pairing's names. A restart drops them all.

The daemon keeps a separate record in memory, the last 16 shot names per
pane in `Server.typed_shots`. It counts a stroke that landed, one that went
unanswered and a cancellation during typing. A rebuild drops the record
when the pane leaves AGENTS. `Bridge.step_shots` reads each Claude Code
row's current conversation even with Link cards off. Only recorded names
can appear in the row's `shots`, with state, time and reason. The turn id
stays on the Mac. The row's `shot_replies` needs a `ready` file at most
60 seconds old and a `shot-tools.json` naming
`mcp__agents-sidebar__mark_photo` without a refusal. One missed reading
keeps the previous verdict for that pane and conversation. The mod writes
`shot-tools.json` every tick. It logs the first write failure and reports
another only after a write succeeds.

The mod matches a `phone-shots` mention or a pasted image's filename at
`prompt.submit`. If the composer or bridge submits a shot while Claude
works, the mod files it as `queued` with the running turn's ID. A shot
already `working` in that turn keeps its answer until a new turn takes it.

If Claude calls no more tools, the queued shot starts a turn of its own
when the running turn ends. If Claude calls a tool, Claude Code hands the
text to the running turn without the photo. No new turn starts. When the
main loop's `session.append` carries a `queued_command` attachment, the
mod stops each `queued` shot its text names. The strip says
`Stopped: Claude took it mid-turn without the photo; look at the terminal`.

At `turn.start`, the mod ties up to eight shots to the main turn if
the composer or bridge last submitted them, whether idle or queued.
The mod files the first Stop's reply or the turn's answer with the
marks before it publishes `answered`.

When the app reads `answered` with an `at` it hasn't fetched, it asks for
`GET /shot?session=<id>&photo=<name>`. The gateway checks the session
against the AGENTS rows of the last snapshot it sent that phone and the
name against that pairing's record. An unknown session or shot gets 404
before the gateway opens a lease. The request counts towards the phone's
eight forwards. The gateway sends `POST /shot-reply` with `session_id` and
`photo` on the lease and waits up to 10 seconds for the daemon.

The page's port answers that POST with 404. On a gateway lease the daemon
checks the current row and pane record and reads the conversation's index
again. The answer file must match both the shot and its turn. The daemon
returns `text`, `cut` and up to 16 valid marks. The phone draws them on
the JPEG it kept when it sent the shot. The camera keeps the last 8 shots,
including dismissed ones. It drops the oldest first and cancels that shot's
answer read. Closing the camera clears its list.

## Phone builds

The app is not available yet: no public TestFlight link or App Store page
offers it. The builds below are for its development.

Xcode Cloud builds the phone app for TestFlight from the branch
`phone-builds` of the public repo. It runs no tests; they run on other
machines. `./phone-builds.sh`, run from main, publishes main's public tree
there without a release: no version bump, no tag and no release page. The
tree, the check for addresses and scrub words, the release key and the
public identity are a release's, from `public-commit.sh`, which
`release.sh` uses too. It needs what a release needs except `gh`: the
local branch `public`, the remote `github` and the release key; the
remote need not be on github.com, since it makes no page. It does
not run the tests either.

Each run adds one signed commit, `Phone build of main <commit>`, on top of
the branch's tip as `github` has it, and checks its signature against
`public`'s `release-signers`. The first commit has no parent, so the
branch shares no history with the public `main`. The script fetches that
`main` with the branch, and no tags, and refuses a tip that shares any history with it,
since a fast-forward could then carry unreleased code into `main`. When the
tip already carries main's public tree, and shares no history with `main`,
the script pushes nothing, so Xcode Cloud spends no build on it. It stops
before it pushes on uncommitted changes, a branch other than main, something
personal in the tree or the commit message, a signature that does not verify,
a remote `github` with more than one URL or a push URL of its own, a URL
rule that rewrites that URL, grafts, a remote it cannot ask for the branch, a
shallow repository, whose history cannot show what the tip shares, or a tip that
shares history with the public `main`. It pushes the branch alone, whatever
`push.followTags` says. The public `main`, the local `public` and
the tags stay as they are. Code on `phone-builds` is public before any
release carries it.

Xcode Cloud reads `phone-app/AgentsSidebar.xcodeproj` with its shared
scheme `AgentsSidebar`, the `Package.resolved` under its
`project.xcworkspace` and `xcshareddata/xcodecloud/manifest.json`, which
names the `AgentsSidebar` target. After its clone it runs
`phone-app/ci_scripts/ci_post_clone.sh`, which must stay executable in
git. The script stops unless `CI_XCODE_CLOUD` is `TRUE`, because it
changes Xcode's settings for the whole Mac. It sets Xcode's
`IDESkipPackagePluginFingerprintValidatation` default, spelled as Xcode
spells it, so SwiftTerm's build-tool plugin runs; a command-line build
passes `-skipPackagePluginValidation` instead. It then writes the
git-ignored `phone-app/Local.xcconfig` with `DEVELOPMENT_TEAM` from
`DEVELOPMENT_TEAM_ID`, a workflow environment variable the owner sets in
App Store Connect under Xcode Cloud → the workflow → Environment. Xcode
Cloud's `CI_TEAM_ID` holds a UUID rather than the 10-character team id.
The script stops when `DEVELOPMENT_TEAM_ID` is missing or is not 10
capital letters and digits. The same file gets `MARKETING_VERSION` from
the repository's `VERSION`, so the app carries the version of the main
behind its build; the script stops when `VERSION` is missing or is not a
year, a month and a number. The project sets no version of its own, so a
local build takes `MARKETING_VERSION` from its own `Local.xcconfig`, as
`phone-app/Local.example.xcconfig` shows. Xcode Cloud numbers each build,
and App Store Connect gives a build that number in TestFlight, after the
version: 2026.11.10 (5). `phone-app/Info.plist`
sets `ITSAppUsesNonExemptEncryption` to false, since the app's only
encryption is TLS and swift-crypto, which fall under the exemption for
standard encryption, so App Store Connect does not hold each build for
the export compliance question.

## The files

- `sidebar.py`: the daemon, run by iTerm2; the rows, the server and the notices.
- `sidebar_rules.py`: the rules about a row that the daemon and `links.py` share: when the daemon must not type a prompt into it, and which keys a remote pane takes; kept apart so `links.py` does not import the daemon.
- `alerts.py`: which sound, banner, focus move or banner removal each change of a session's state calls for, decided from successive readings.
- `sound.py`: the panel's two sounds, tones written once as `.wav` files, then `afplay` per moment, one play per session and kind even when more than one page reports it.
- `http_wire.py`: one HTTP request read off a stream within its size and time caps, the status line, and the event stream's and WebSocket's framing;
  standard library only and imports nothing from the repo, so any process that speaks HTTP can share it.
- `page.html`: the panel itself, one page with its own script and styles.
- `accounts.py`: account usage meters, switching and the Keychain logins.
- `codex.py`: Codex rate limits, read from Codex's own session logs, and a linked
  Codex session's reply, read from its rollout.
- `omp.py`: what an omp session says about itself, read from its own files.
- `context_usage.py`: a Claude session's `/context`, read from a fork of it.
- `past.py`: the rows of the History fold's Sessions tab, read from Claude Code's transcripts.
- `disk_use.py`: how much of each folder dates from the last day and what took the most, read in a child process of its own; which folders a session's are; and when the Mac's free space is low.
- `project_commands.py`: a project's own Claude Code slash commands, read from its `.claude/commands` and `.claude/skills` folders for the cards of local Claude Code sessions, at most once a minute; a name becomes keystrokes, so only a strict pattern passes.
- `command_use.py`: counts each slash command in Claude Code's prompt history by the folder its session ran in, reading the history as it grows, to order a card's project commands; it keeps counts only, and never logs or raises a line's text.
- `ports.py`: the ports on each agent's card: `lsof`'s listening TCP sockets, each under the card whose agent's process tree holds it, or whose agent its environment's `CLAUDE_PID` names, with the language its process runs, read off the kernel's name for it.
- `statusline.py`: puts the statusline bridge into Claude Code's settings, takes iTerm2's `cc-status` hook out,
  and takes out an `apiKeyHelper` the panel once put in, that key alone, for install and uninstall.
- `tabstatus.py`: the status under each agent's tab title, written through iTerm2's `set_session_status` and
  taken back when the session exits or goes unreported, the setting goes off or the daemon stops.
- `tabcolour.py`: each card's tab in its cs session colour, mixed over the pane's own backgrounds, written
  through the session's own profile, put back when it no longer applies, and known by its colours after a restart.
- `tab_panes.py`: the panes of an iTerm2 tab with those a maximized pane hides, which iTerm2 lists apart, each in its place.
- `tabunderline.py`: at the daemon's start, puts back iTerm2's line under the selected tab through `defaults`
  where `tab-underline.json` says the panel set it to 0, unless the user changed it since, and removes the record.
- `update.py`: checks the mirror for a newer release and takes it.
- `taskmaster.py`: the taskmaster's judgement: which question sets qualify, the words that keep one for the owner, the model's call and its verdict, the snapshot, the record and Go back's prompt. It imports nothing from the repo.
- `taskmaster_duty.py`: what the panel does with it: the question sets that stand, the one under way, the check before the key, the marker for the hook, and what a frame and a card say of it.
- `links.py`: links between two cards, the one-shot hand-off, through each session's links folder.
- `partners.py`: partner sessions: the record, each end's `partner.json`, and the tasks between them.
- `remote.py`: Remote Control on each Claude card, from its state file.
- `schedules.py`: when a scheduled prompt's cron expression next runs, and the words its row says that in.
- `layout.py`: the window layout the daemon saves in `layout.json` and the closed windows it offers in `closed-layout.json`: the files' shape, read whole or set aside as `.bad`, which saved windows iTerm2 closed, what each restored pane opens in and types or why it stays a shell, and the order of the splits that rebuild a tab.
- `marks.py`: the word Done as iTerm2's badge in the pane of a session that finished unseen, written through the session's own profile and restored when the pane is seen.
- `activity.py`: the activity report, per day, project and provider, from Claude Code's transcripts and Codex's rollouts, and each checkout's commits from local git.
- `phone.py`: phone admission: the pinned certificate's hash, whatever address a request comes from, each port's route list, and the certificate and label a pairing request carries.
- `phone_tailnet.py`: the phone ports' shared tailnet read of this Mac's IPv4 address, its five-second limit, the hold of the last good address through up to two reads in a row that give no answer, and the reason an address is unavailable, which the row's network part names as `tailnet_cause`.
- `phone_qr.py`: the pairing string the app scans, the address fields it shares with the first message of a phone's `/live` (`address_fields`), and its QR image drawn by CoreImage through `osascript`.
- `phone_watch.py`: from each reading of the tailnet and the local network, the addresses phone access listens on and what it must do: open the listeners, move them to a changed set of addresses, or close them.
- `phone_network.py`: the local network of this Mac's Wi-Fi or Ethernet, read from configd through `scutil` as argv with its commands on stdin, within 2 s in all (`phone_network.READ_SECONDS`): the services' IPv4 state, and `scutil --nwi` for the order when two qualify, so a VPN holding the default route does not hide it; the router's IP and hardware address from the service's network signature, and this Mac's IPv4 address in its subnet, or why there is none. It runs no `arp`, which printed an empty table to a process started from Python on one Mac; and the `phone_networks` entries and the Turn on and Turn off body. Standard library only, so both processes share it.
- `phone_terminal.py`: a terminal on a tmux pane, in a PTY owned by the pairing that opened it: the tmux the gateway runs (`TMUX_PATHS`, the daemon's order), the attach as argv at the socket of the pane's server (`-S`, from the row), never starting a server (`-N`), without `TMUX` and `TMUX_PANE`, the pane alone in its window while a terminal is on it (`show_alone`, a tmux zoom named in the window option `@agents-sidebar-alone`, which a `client-detached` hook on the phone's session, and the gateway's own `undo_attach` after the client has gone, undo once no attached phone's session names the pane in `@agents-sidebar-pane`; the layout from before stands in the hook itself, and in `@agents-sidebar-split` for the next terminal on that window; `@agents-sidebar-panes` lists the panes it fits, and `stay_alone` zooms again when that list changes), the phone's own session, marked with the session option `@agents-sidebar-phone` and removed by its id (`kill-session -t $N`) only while no control client (`tmux -CC`) links one of its windows, since tmux announces the removal to such a client as closed windows and iTerm2 drops their tabs; every attach looks for a kept one that fits before it makes another, and the gateway looks every 5 s (`KEPT_CHECK_SECONDS`) while one remains; the gateway keeps none beside a session that shares one of its windows and has `destroy-unattached` at `keep-last` or `keep-group`, `detach-on-destroy` at anything but `on`, or other windows than the phone's, which puts it outside the tmux group, and none when the look at the open takes over a second (`END_GRACE`) or fails, since it cannot tell; only sessions without the mark count; one somebody is on stays until they leave; a moment's attach to the Mac's session after a kept one (`-E`, so that session keeps its environment) keeps tmux naming that one for the pane, at most 4 per pairing, a fifth taking the place of the oldest the phone never opened, 30 s to attach, sizes from 20 by 5 to 500 by 200, and `Terminal.look`, every second (`PANE_CHECK_SECONDS`), which reads the pane the phone's own client is on (`list-clients`, by its pid), since the client shows the pane's window and stays there when the pane closes beside another, or somebody picks another: either ends the terminal. Until that look the phone's keys go to the other pane. `attach_argv` sets `detach-on-destroy` to `on` on the phone's session, so its client leaves when that session ends rather than going to another one. `undo_attach` takes the session's options, its hook and the zoom away once the client has gone; tmux runs it as the session's `client-detached` hook, and the gateway runs it again. tmux also runs that hook, in the session used last, when a command detaches any other client, so it first checks that the phone's client has gone. It knows that client by its pid and a random number of the terminal's, which the session option `@agents-sidebar-client` holds (`phone_client`), never by its terminal device: a device is soon given to another terminal, the person's own included. After a gateway that died while its client was in another session, the hook and the options stay on the kept session: the zoom stays for the person to end, and a later detach that runs the hook can set the split's sizes back once.
- `phone_identity.py`: this Mac's phone identity: its private key and certificate, their file modes, the public-key pin, and Reset's new pair.
- `tailscale_cli.py`: one read of `tailscale status --json`, with the gateway's environment kept, failures reported from the output and a read with no answer (a timeout, a command that could not run) told apart from an answer that holds no status, and Tailscale's download page opened in the browser.
- `phone_link.py`: the link between the daemon and the phone gateway: its 0700 folder and the socket and lock paths in it, the protocol number, the peer's user id and pid, and each binder's lock. Standard library only, so both processes can share it.
- `phone_gateway.py`: the phone gateway process and its end of the link: a lease on `daemon.sock` per forwarded phone request and per `/live`, held under the phone's pairing; the presence connection and its reconnects; `gateway.sock`, where the daemon asks for `/hello`, `/switch`, `/notice` and the page's phone routes, and where a phone route whose asker has already closed its end is skipped and logged, never carried out late; the daemon's reply head, refused when it holds a bare CR or LF or a status outside 200-599 or without a standard phrase; and the process itself, run as `python3.12 -E -s phone_gateway.py`, which stops within 2 s of SIGTERM. Started from a copy `install.sh` made, it writes that copy's name to `gateway/.running` once it holds `gateway.lock`, and stops, with status 0, once `gateway/current` leads to another copy, checked after each `/hello` it answers and before each presence connection; launchd starts it again on that copy. It never imports `sidebar`.
- `phone_bonjour.py`: this Mac's Bonjour record on a turned-on network's interface, through `DNSServiceRegister` in libSystem by `ctypes`, with its socket read on the gateway's loop, and the reading the row shows: registered, refused with its cause, or renamed.
- `phone_photo.py`: the photo and shot folders and their JPEGs, shared by both processes: each folder reached one part at a time through the one before with `O_NOFOLLOW`, its last two parts 0700, a photo written under a Mac-made name with `O_EXCL`, the 7-day sweep, `check_jpeg`, which walks a JPEG's segments without decoding it and admits only the one baseline shape the app sends, and the stroke the daemon types, `@"<path>"` and a space for a photo of at most 256 KiB (`MENTION_BYTES`), or the path alone in one bracketed paste for a larger one. Standard library only, so the gateway's copy carries it (`install.sh`'s `gateway_files`).
- `phone_ports.py`: the gateway's two TLS ports on each address phone access listens on, one listener per address: at most 16 connections not yet admitted per address across both ports (`PHONE_PENDING_LIMIT`), at most 4 of them per source address (`PHONE_SOURCE_LIMIT`), a pairing request holding its slot until the gateway has read its body; each connection's handshake and admission, pairing and its polls, and every panel request and `/live` stream forwarded to the daemon on a lease. A forwarded request runs as a task of its own under the phone's pairing, so its lease lasts until the daemon's work for it ends or a revocation ends it, and a phone that hangs up or its address going ends neither; a phone has at most 8 in flight, and a ninth is answered 503. The phone's WebSocket ends here, so the gateway answers its pings and its close itself, and writes the stream's first message itself, ahead of the daemon's frames: `event: addresses` with `{"l", "h", "t"}` as the QR names them, from `PhoneRuntime._live_addresses`. The gateway serves terminals itself, and they never reach the daemon: it keeps the last snapshot relayed to each phone, `POST /term` takes a pane only when that snapshot has a row whose `tmux_pane` names it (the daemon sets `tmux_pane`, as `%<n>`, only for a pane of this Mac's default tmux server, a tmux integration counting as it only when its `#{pid}` is the default server's, and `tmux_socket`, that server's socket, which the terminal attaches to; a snapshot of another shape lists no pane), and `/term/<id>/ws` carries binary messages both ways and `{"resize": [cols, rows]}` from the phone; the gateway ignores an unasked pong, pings every `TERMINAL_PING_SECONDS` (15) and closes a phone that sent nothing in a whole period with 1001 `no answer`. Each terminal runs a task held under its pairing, so Forget and a suspension end it even when its socket never opened, the task's done callback ending it when a revocation cancels the task before it first runs; the gateway checks each key and resize against phone access and that pairing as they are at that moment, so another phone's Forget leaves the socket open, as it leaves that phone's `/live`. The authorization matrices in `docs/superpowers/specs/2026-11-05-phone-access-design.md` and, for `POST /photo`, `docs/superpowers/specs/2026-12-09-phone-photo-design.md` list each route, what it admits and its main refusals; `phone_ports.py` holds every refusal and close. The camera spec, `docs/superpowers/specs/2026-12-10-phone-camera-loop-design.md`, adds the rows for `GET /shot`, which takes exactly one session and one Mac-made photo name, in either order, and for a shot's upload, `POST /photo` with `kind=shot`.
- `phone_runtime.py`: phone access as the gateway runs it: the `phone_access` setting read from the settings file, the records lock held from start to stop, the address watch, the phone sessions kept on each tmux server, which outlast an Off and a change of addresses, Reset, the Settings row and its revision, and the page's phone routes and `/notice` as `gateway.sock` answers them.
- `phone_records.py`: the paired phones on disk: each record's certificate and hash, the records file's atomic write, and the lock that makes one gateway their owner.
- `phone_pairing.py`: pairing a phone: the window and its code, the states from pending to paired, Allow's records write, Forget, suspension and stopping, the leases each of those shuts, the writer that saves each change in order, the ports' hooks for window and pairing changes, and the check every phone effect passes before it runs.
- `mac_presence.py`: whether the owner is away: the screen lock and the seconds since the last hardware input, through `ctypes`. A read that fails counts as at the Mac. A phone's notifications and the taskmaster both ask it.
- `phone_voice.py` checks voice answers in both processes and builds the waiting list and card requests in the daemon.
- `phone_voice_records.py` stores the gateway's voice certificates and rejects duplicate registrations across pairings.
- `phone_push.py`: the daemon's standing notices: one per conversation that waits on you or finished a turn unseen, its buttons, when it is due, and which notice a phone's answer names.
- `phone_push_records.py`: the devices registered for notifications, on disk, one record per pairing.
- `phone_push_sender.py`: one notice handed to `agents-push` for every registered device, grouped by APNs environment, with the provider token kept in memory.
- `agents-sidebar`: the command scripts use to list agents and wait on one;
  standard library only, and it runs on the Python 3.9 macOS ships.
- `plugin/`: the state hook (`hooks/hooks.json`, `hooks-handlers/`) and
  `statusline-bridge.sh`; `hooks-handlers/codex-task-tools.py` is the MCP
  server Codex starts for the task line's two tools, writing the note through
  `task.py`; `plugin/omp/` holds omp's extension, which runs the
  same hook with `--agent omp`, and its `bun test` cases. `hooks/link.tsx` is
  the mod for linked cards, partners, camera shots and the task line's two tools, with its
  helpers `partner-text.ts`, `task-line.ts`, `task-cases.ts`, `photo-send.ts`
  (which prompt boxes hold phone photos alone, and whether a submit is what the
  panel typed) and `review-reads.ts` (the git reads a review's turn may run), the test world
  `test-world.tsx`, and its `*.test.tsx` kit tests.
- `plugin/hooks/shot.ts` matches shots to turns, decides when to add camera
  context, checks `mark_photo` calls and builds the shot index and answers.
- `install.sh`, `uninstall.sh`: put everything in place, and take it out.
- `restart-daemon.sh`: stops this install's daemon, waits for it to exit,
  launches it again and checks that the new one holds the phone link.
- `daemon-pids.sh`: finds this install's daemon, for `install.sh`,
  `uninstall.sh` and `restart-daemon.sh`.
- `get.sh`: the one-line installer.
- `codex-hooks.sh`: adds the state hook to Codex's `hooks.json`.
- `codex-sandbox.py`: lets Codex write the task note, in its `config.toml`.
- `omp-extension.sh`: writes omp's extension into omp's agent directory, and
  takes it out.
- `measure-load.sh`: counts what the machine executes over a few seconds.
- `phone-app/`: the iPhone and iPad app, its notification extension, and their tests.
- `install-push-key.sh`: copies an APNs key into `~/.config/agents-sidebar/push` and records its environment and team.
- `release.sh`: cuts a release to the public mirror.
- `phone-builds.sh`: publishes main's public tree to the mirror's `phone-builds`
  branch for Xcode Cloud, with no release.
- `public-commit.sh`: the public tree, its check for personal words and its signed
  commit, sourced by `release.sh` and `phone-builds.sh`.
- `phone-app/ci_scripts/ci_post_clone.sh`: what Xcode Cloud runs after its clone:
  the build plugin's default and `Local.xcconfig`'s signing team and version.
- `assets/`: the README figures and their scripts, the notifier's source
  (`notifier.swift`) and icon, and `agents-push.swift`, which seals a notice
  for each phone and posts it to APNs.
- `tests/`: the test suite; `tests/live/` holds manual scripts that are not
  collected: most drive a real iTerm2, `codex_task_tools_check.py` drives
  the installed Codex, and the two `taskmaster_*` scripts drive the installed
  Claude Code.

## The tool identifier

`com.hexul.agents-sidebar` is permanent. `iterm2.tool` has only
`async_register_web_view_tool` and no way to unregister, so an identifier stays
in the Toolbelt once anything registers it. Registering it again with a new URL
does work, which is why an ephemeral port is fine. See
`docs/troubleshooting.md` for what happens when two identifiers share a
display name.

## Keys

iTerm2 sends printable characters to the terminal and keeps Shift+Enter for
itself, so a `j` and `k` binding or a Shift+Enter one would never fire. Enter,
Space, and Enter with Cmd, Ctrl or Option all reach the panel. Clicking a row
activates that terminal and takes the focus with it, which is why the panel
needs a click on an empty part of itself first.

Option-right-click on a row opens the web view's own menu, with Reload and
Inspect Element.

## Where each fact comes from

- **Shells:** the process tree, because Claude Code publishes them nowhere. The
  panel's own task report (`task.py`, run by a Codex session when the prompt hook asks) is
  filtered out, and a home directory in a command reads as `~`. Codex's task
  tools server never shows as a shell: only a process started from a Claude
  Code shell snapshot counts, and Codex starts the server itself.
- **Teammates:** the lead's session id in the teammate's
  `--parent-session-id`, matched against the lead's own id from its statusline
  payload, so nesting needs the statusline bridge. The badge colour comes from
  `--agent-color` on the same command line, the only place it lives.
- **Subagents:** the name from the subagent's meta file, the model from its
  transcript's first reply, and until that reply the model the meta file says
  the Agent call asked for. Until those exist, the row shows the subagent's type.
- **A Claude card's directory** (its name and branch): `workspace.project_dir`
  from the statusline payload. iTerm2's `path` is only the last directory
  pushed to the pane, and after a push iTerm2 stops polling, so a stray push
  sticks; without the statusline bridge the card falls back to it (or to
  tmux's, inside tmux).
- **Plain terminals inside tmux:** iTerm2 doesn't reliably report a pane's
  command or directory, so the panel asks tmux for the pane's tty and
  directory and names the tty's foreground process. A script run by an
  interpreter shows under the script's name: `node .../bin/codex` shows as
  `codex`.
- **Activity** (`GET /activity?days=N`): Claude Code's transcripts and its
  subagents' (under `<conversation>/subagents/`, a workflow's one level
  deeper), and Codex's rollouts, each line counted on the day its own
  timestamp falls on in this machine's time, never by the file's mtime. Claude
  writes a reply once per content block with the whole reply's usage on every
  line, so usage counts once per message id. A prompt is a line whose
  `turnOrigin` is `human`; a transcript with no `turnOrigin` anywhere predates
  the flag, and its prompts go by their text. A subagent's lines can carry a
  session id of their own, so a conversation is its transcript's id, and a
  subagent's the folder it sits in. A worktree under `.claude/worktrees/`
  counts to its checkout, and each row's `scratch` says whether that project
  is `/tmp`, `/private/tmp`, `/var/folders` or `/private/var/folders`, or a
  folder under one; the page lists those apart. Codex's `token_count` totals
  are running sums, so a day gets how far they rose that day. Cost is a
  conversation's only, from its last `cost-state` line, which has no time.
  A Claude row's `lines` is `{added, removed}`, from the `structuredPatch`
  hunks of each Edit and Write tool result (`toolUseResult`) in the
  conversation's and its subagents' transcripts, or for a file created with no
  hunks, its `content` split at each newline; `bashEditDiff` is not counted,
  as Claude Code does not count it. Such a file counts once per `filePath`
  over the window: its latest creation, by the line's `timestamp` across every
  transcript read, adds its lines on its day to its row, and a tie goes to the
  transcript whose path sorts last. Hunks count every time, a created file's
  included. The paths stay in `activity.py` and its kept file. A row's `prs` counts the
  `prUrl`s of `pr-link` lines whose earliest link is on that row: Claude
  Code writes the same link many times, so each URL counts once, at its
  earliest `pr-link` line by `timestamp` across every transcript read, days
  before the window included, a tie going to the transcript whose path sorts
  first. A URL whose earliest link is before the window counts nowhere. A
  `pr-link` line has no `cwd`, so it goes to the project and entry point of
  the user or assistant line before it, or of the next where none comes
  before; a link that is not its transcript's earliest for its URL makes no
  row. The report's `projects` lists every project with a row in the window,
  `{project, sessions, prs}`: its distinct conversations and rollouts, and
  the pull requests whose earliest link counts to it, over the window. The URLs stay in `activity.py` and its kept file; the report holds
  counts alone. `commits` is `[{project, days: {date: n}}]`, a day with none
  absent, for each project that is the top level of a checkout
  (`git rev-parse --path-format=absolute --show-toplevel --git-dir
  --git-common-dir`, the top level compared with the project's real path) in
  a repository with a `user.email` (`git config --default "" --get
  user.email`); a bare repository or a `.git` folder ("must be run in a work
  tree") is none. Per repository, by its common dir, one `git log
  --no-show-signature --branches --no-merges --since=@<window start>
  --fixed-strings --author=<email> --format="%H %at"`, which keeps
  `log.showSignature` from adding gpg's lines and running `gpg.program`,
  the address in its angle brackets so that no address merely containing
  it matches, gives the commits, each on the day of its author time in the report's zone,
  and each linked worktree that is a project runs `git rev-list --ignore-missing
  HEAD --not main-worktree/HEAD` over the same span, so a worktree, main or
  linked, on a branch with no commit yet reaches nothing: a commit counts to the first such
  worktree (by path) that reaches it, else to the main worktree when that is a
  project. At most 8 git commands run at once, each with a 10 s limit. A
  folder that no longer exists or is in no repository has no count and no problem; a git
  that fails, times out or prints a line that is not a commit and its time
  goes into `commit_problems`, `[{path, error}]`, its
  repository's projects get no count, and `read_activity` writes each one to
  `daemon.log` on every read. The page counts neither program's cache reads
  unless the `activity_cache` setting is on. The daemon keeps each file's
  figures against its size and mtime and runs one report at a time: on one
  machine a cold week read 641 files in about 9 s of CPU and a warm one in
  about half a second, since it reads again only a file written since the last
  read. After a read that changed them it writes the figures to
  `activity.json` in the status directory, owner-only and renamed over the
  last copy, and it loads that file at the first read of its life, never at
  start. Figures another `activity.py` made (the file's SHA-256), or made in
  another time zone, or not wholly in the shape it writes, are not used: that
  read starts cold and `daemon.log` says why.
- **CPU and memory:** one `ps` listing per rebuild, summed over each session's
  process tree by parent pid, stopping at any pid that is another card so a
  teammate is not counted twice. CPU is `ps %cpu` summed. Only the verdict
  reaches the page, not the figures, so usage moving below the threshold
  repaints nothing. A chip holds for 15 seconds after its last high reading,
  because a busy process reads anywhere from a quarter to most of a core from
  one refresh to the next.
- **Disk:** `disk_use.py` walks each agent's folders in a child process under
  `taskpolicy -b`, every ten minutes at most, and only a folder with no reading, a project folder that
  links to a repository, and those of a session that worked since or whose folders hold
  1 GB or more together. A file
  counts by its change time, which an unpacked archive cannot backdate as it can the
  other two, so the daemon stores nothing and a restart loses no history. Each reading
  carries its largest entries: from each entry of the folder, the deepest one that still
  holds 80% of its bytes, at most six levels down and never inside `.git`. The child also
  finds the repositories that symlinks directly in the project folder point at, and reads one
  with no reading yet in the same pass. A walk took
  0 to 25 seconds per project on one busy Mac, and 86 seconds once for 111,000 files.
  The child has 300 seconds in all and 20 seconds of its own CPU time per folder. It
  prints each folder's reading as it finishes, so a pass cut short keeps those. The
  folders it did not reach keep their last figure and come first in the next pass. A card
  shows no figure when the child could not read one of its folders or has not reached it
  yet. The child ends when the daemon does. The
  log names a folder past its 20 seconds once, and the daemon leaves that folder alone
  until no open session uses it. Free space is one `statvfs` per rebuild.

## State and the permission badge

The hook keeps a record per session of which subagents are alive and which
tools are waiting on you, and a session's state comes from that record, not
from the last event that fired. It has to, because a parent and all its
subagents write to the same terminal. A gate closes when the tool that
opened it runs, fails or is denied, or when the
turn ends: a `Stop`, a `StopFailure`, an `idle_prompt` notification or a
`SessionStart` clears every open gate. A Codex or omp prompt clears every gate too.
A Claude prompt clears them only once the transcript records an interrupt
since the gates opened, as Esc on the question or permission prompt does.
Without one, Claude Code queues the message behind the prompt and the gate
stays open. Claude Code can also end a gated tool with no hook at all: a
prompt it times out itself, as for a teammate that cannot prompt, leaves only
the tool's error result in the transcript. While a gate is open, each event
but a Claude prompt looks for that result in the last megabyte of the transcript (a subagent's
own, for a subagent's tool) and closes the gate when it is there.

Claude Code stops a REPL script after 2 hours, also while it waits on a question
or a permission prompt, and the prompt goes with it. No hook fires for the tool
that waited, and nothing names its id: the transcript holds only the script's
own error result, "Stopped at the 2h limit while the AskUserQuestion call was
waiting to run". The record keeps when the session's last finished script began
and ended, a subagent's scripts aside. That result closes the one gate of the
named kind that opened between the two. With two such gates open, both stay
until their own tools or the turn end.

A `PermissionRequest` that carries no `tool_use_id` gates the newest running
tool with the same name and input, or else the last tool that started, so the
gate closes when that tool ends. With no tool to name, only the turn's end or
an interrupt closes it. A
`permission_prompt` notification with no id opens no gate once the turn has
seen a `PermissionRequest` or its last tool has run, since that echo can
arrive after the answer.

When an event changes the set of open Claude gates and leaves some open, the
hook writes its answer and then forks a detached child for them. The child
sleeps in `kqueue` on writes to the transcript, on renames in the state folder
and on the agent's exit. When the transcript records an interrupt since the
gates opened, the child folds the card to idle under the session's lock. It
ends then, or when the turn or the set of open gates changes, when the
session's lock file goes, or when the agent exits. Claude Code files an Esc
after the hooks of its `REPL` tool (Code Mode) return. A `PostToolUse` for
`REPL` while a prompt inside it still stands also leaves a child
that reads the transcript every quarter second for up to 3 s
(`RECHECK_SECONDS`). If the turn and its gates have not changed, that child
closes the gates the transcript shows answered or dismissed.

A Codex state reaches its pane another way when it has to:
Codex runs hooks in an app-server daemon that outlives the Codex that started
it and serves the next, and from there the hook finds no terminal. It files
the state with its directory and its rollout instead, and the panel gives it
to the pane running Codex in the folder that session started in, read from
the `session_meta` line its rollout opens with, so a Codex that moved into a
worktree still pairs; a rollout that cannot be read leaves the filed
directory to decide. A state pairs only if exactly one state newer than that
Codex is filed there. In a Codex session any tool starting closes every gate too:
Codex issues no tool while its prompt is up, and waiting for the approved
command to finish kept the card waiting through whole test runs.

Codex fires `PermissionRequest` for every approval request, whoever rules on
it, MCP tools included under `approval_policy = "never"`. The hook reads the
settings in force from the end of the rollout, at most 32 MB back: the newer
of the turn's `turn_context` and a later `thread_settings_applied`, which
Codex writes when the settings change in the middle of a turn while the
turn's context keeps the old ones. It opens no gate when `approval_policy` is
`never`, where a call that needs approval fails rather than asks, or for a
shell command when `approvals_reviewer` is `auto_review`, since Auto-review
rules on the command. For any other tool under Auto-review the hook marks
the gate and `published()` sets `under_review` only if every open gate is
marked. In `sidebar.py`, `Bridge.read_sessions()` keeps the row working for
12 s from `blocked_since`. If a remote machine's clock runs ahead and puts
`blocked_since` later than the daemon's clock, the gate shows at once. Any
other reviewer or settings the hook cannot read open the gate at once.

A subagent leaves the record at its own `SubagentStop`. A prompt clears the
finished ones and keeps the running ones, because a subagent sent to the
background runs on through it. One whose stop never arrives would hold the
session at working, so a turn's `Stop` that lists neither a subagent nor a
workflow among its `background_tasks` ends every subagent still marked
running. A Workflow's agents are listed only as the one workflow task that
runs them. A launch starts from none.

The state reaches the daemon as an iTerm2 user variable, written to the pane on
every hook event, in one unbuffered write. The hook keeps it under 512 bytes
of base64: the pane's tty is the one Claude Code draws its status line on, and
a write the tty takes in pieces is cut mid-escape, with the rest of the base64
printed after the status line. A bare state is about 260 bytes and one
subagent fits; a state past the line goes whole into
`~/.claude/agents-sidebar-subagents/<session id>.published`, and the variable
carries the state, the ids and the times with `detail: true`. The daemon reads
the file back on each rebuild. If the hook can't write the file, the variable says
`detail: false` and the card shows its state without its subagents.

The daemon rebuilds the list every two seconds, and at once on three changes:
a window or tab opening or closing, a hook writing `claudeState`,
`claudeQuestion`, `codexState` or `ompState` into any pane, and a `.published` file being created, replaced or removed.
The last one is the only word from a Codex whose hooks find no terminal, since
it writes no variable. A rebuild asked for while one runs folds into one more.
If a watch stops, the daemon says so in the Script Console and the two-second
rebuild carries on alone.

A session whose working directory or job iTerm2 can't report shows `?` instead
of a guess.

## The taskmaster

What it does for the owner is in [usage.md](usage.md#taskmaster). In the code,
`taskmaster.py` judges and `taskmaster_duty.py` acts. The `Bridge` makes one
`Duty`, and each rebuild calls `Duty.step` before its frame goes out. That reads
the question sets off the cards, writes what the frame says of the taskmaster and
takes up one set when one is due. The key goes through `Bridge.act`, as a card button's does.

### The question as asked

The hook clips a question for the card, and a clipped label can lose the
"(Recommended)" at its end. For Claude Code's `AskUserQuestion` it also files a
second copy, `whole`, beside the clipped one in the `asks` of the session's
record: the `questions`, the `transcript` path, the `cwd`, the id of the `tool`
call, the `agent` id when a subagent asks, and `at`, when the gate opened. It
files that with the taskmaster on or off, and leaves it out of what it
publishes. `gate_of` reads it back. It refuses one whose tool call the record
does not know as an `AskUserQuestion`, since the agent would take an answer
marked under another call for the owner's.

### A set's stages

`Duty.sets` holds a `QuestionSet` for each question set that stands in a local
Claude Code session, by the id its hook gave it. One that a newer prompt covers on
its card stays as long as the hook still files it (`Duty.stands`), so it keeps its
verdict. `qualify` takes a set whole: the first
question that does not pass keeps every one for the owner.
One set is under way at a time, the one that
has waited longest.

| Stage | What it means |
|---|---|
| `WAITING` | It stands on the card, not judged |
| `DECIDING` | The model has the case; the frame's `deciding` names the pane |
| `JUDGED` | The verdict is in and allows the answer. It stays while the set stands, so an owner who came back costs no second call |
| `SET_ASIDE` | Answered or left to the owner, not looked at again |

`take_up` reads the hook's record, checks the wait against the gate's own `at`
and asks `mac_presence` last. A subagent's set, and one whose tool call has a line
in the panel's record other than `later` or `instructions`, go straight to `SET_ASIDE`, so a daemon that
restarts does not judge that one again. `decide` then goes in this order: the check
that also runs before the key, the prompt box, `qualify`, the click the card would
need, the words, the transcript's `context`, `ask` and `settle`, the check again, the
snapshot, the key. A `Left` anywhere is the reason the set stays the owner's, and
`Duty.leave` puts its `code` and words into the record. `back`, `prompt` and `hidden`
(`PUT_OFF`) leave the set where it stands while no key is in, the last two for
`LATER_SECONDS` at least. `instructions`, an extra prompt changed since the
model read it, does the same and drops the verdict (`QuestionSet.instructions` holds the
text the model read). They and `gone` write a line only once the record has the
one that announces the key, and the three then write `later`. Any other exception before the key is `failed`. One
after it, or a record the panel cannot write, sets the set aside with a line in
`daemon.log`, and the panel goes on without it.

### The check before the key

`Duty.answer` calls `act` with a `Hand` for the asker. `_answer_now` hands
`Hand.check` to `type_keys` as `before_write`, which runs right before the stroke, and
a `Left` it raises keeps it out. It asks whether the switch is still
on, the folder is not left to the owner, the owner is still away or
`taskmaster_wait` is 0 (`Duty.may_answer`, which `take_up` asks too), fewer than
`IN_A_ROW` answers stand since they last acted, the hook still files this set
(`Duty.stands`) with no other call in its `gates`, the transcript holds no answer to
it, and the card shows it. A card is as old as the last frame, so only the hook, the transcript
and a click the card already took can say `gone`; a card that shows something else says `hidden`. A digit that picks an option also
says Yes to a permission prompt, and nothing says which prompt has the keys.
`Hand.typed` says whether a key may be in the pane, one that iTerm2 has not
answered for included.

Once the key is in, `Duty.reply` waits up to `CLOSE_SECONDS` for the transcript to
show the tool call's `answers`. They must equal the recommended label: the hook's
state would only say that the question closed, which Esc, the session's end and the
owner's own pick do too. Other answers leave the set as `gone`, and none
in time as `unanswered`, with `partial` in its marker. `Duty.settled` looks again at each
`typing` line but the one of the set under way, whenever a card or the check reads the
record. It writes `answered` for one that got the typed option within `CLOSE_SECONDS`,
by the transcript's own time, so a daemon that stopped after the key loses no answer.
One that comes later is the owner's, by the owner's ruling (2026-12-27): nothing says
whose key gave the answer. The line's `transcript` finds the conversation when a card has no path.

`OwnerActs` knows when the owner last acted. It reads the transcript once, then
only what it gained. A prompt counts when its `origin` is `human`, or, with no
`origin`, when its `promptSource` is `typed` or `queued`, so a background task that
wakes the session does not. An answered question set counts when the record has
no `answered` line under its tool call. Claude Code writes the line of a question a script asked
only once that script ends, so `owner_acts` adds the answers the hook files at
`PostToolUse`: `replies` in its state document, by tool call, until the next prompt.

Nobody watches the prompt box here, so `check_box` leaves a set whose box the
mod does not report (`links.draft_state` says `unknown`), where a click from the
owner would go in. It asks at the start and again right before the key. For a
box that holds text, the answer path itself refuses, as `draft`.

### A set the owner may have begun

No event says which question of a set the picker stands on, and the keys start at the
first, so they would take back what the owner picked. `check_owner` asks two
things more of a set of two or more questions, and leaves it for good when one fails or the
panel cannot read it:

- `begun`: the terminal the agent's process runs on (`agent_tty`, from the process
  listing) was last read before the call that asks started. The device's access
  time says when, the time `w` prints as idle. Every key that reaches Claude Code
  moves it, whoever sent it, and it outlives the client and the daemon. The start is the
  `running` entry the hook files at `PreToolUse`, which Claude Code waits for before it
  draws the picker. The gate's `at` can come from `PermissionRequest`, whose hook runs
  beside a picker that already takes keys. A pane whose `tty` is another terminal than the agent's counts as
  unreadable.
- `remote`: Remote Control reads `off` in the session's own state file (`remote.read_state`).

Measured on Claude Code 2.1.357 and 2.1.358 in tmux: an open set left alone for 11 minutes had no
read, a digit from a client that then left stayed on record, and a client that attaches or a pane that gains or
loses focus counts as a read too. macOS dates the second of two reads within one second only when something next
looks at the device. The `ps` of each rebuild does, so the owner's last keys before a set get a time before it; a set that comes
sooner than that look stays with the owner. The panel's own first key moves the time, so from
there on only the answers tell: `answered` takes every question with
the option the panel typed. The set goes in as one walk: Left once per question, the keys of each
option, then `1` on the review step. Half a walk leaves picks nobody made, so from its second key on
`check_owner` stops a set only for what would send the other keys elsewhere: the question gone, another prompt, a
session it cannot read. `_answer_now` then forgets the walk (`Hand.whole` is false), so the card's first step types from
the first question again. `judge` settles every verdict once more after the last, by the sureness set by then.

### The marker

The agent hears from the hook who answered. The hook reads that from a file the
panel puts in the session's links folder, `taskmaster-<tool call id>.json`. It
holds the `state`, the `answers` as question and label, `sure` (the lowest of a set) and `at`,
and in a `typed` one the `rules`: each sentence of the owner's that allowed an answer, if any did.

| `state` | The panel writes it | `taskmaster_note` in the hook |
|---|---|---|
| `typing` | Before the key | Looks again for up to 2 s (`TYPING_SECONDS`), since the hook can run before iTerm2 confirms the key |
| `typed` | Once the key is in, or iTerm2 has not confirmed it in time | Names the taskmaster, when the `answers` equal the ones the tool returned and `at` is at most 30 s old (`TYPED_SECONDS`) |
| `partial` | When the typing broke off, or no answer came of the key | Says the panel cannot tell who answered |
| No file | It takes the marker back when no key went in | Says nothing: the answer is the owner's |

A marker it cannot read, one that still says `typing` after the 2 s, or a `typed` one
that is older also gets the words that it cannot tell. The note goes out on `PostToolUse` as
`additionalContext`, after the task line's, and the hook deletes the marker, so
the agent hears it once. A question dismissed with Esc runs no hook. `Duty.sweep`
takes those markers back at the session's next set that comes due, once they are
60 s old (`MARKER_SECONDS`).

### The model's call

`ask` runs `~/.local/bin/claude -p` once per question, in an empty temporary
folder and a process group of its own, which it kills after 60 s. The flags turn
off tools, MCP servers, hooks, settings and the saved session, and the
environment holds `MODEL_ENV` alone. The instructions are the system prompt and
the case is JSON on stdin, so nothing from the case becomes an argument or an
instruction. `read_reply` takes one JSON object with the fields of `Verdict`, no
more and no fewer. With an extra prompt `rule` can be there too. `settle` then leaves the question for, in
this order, a `rule` that is not in the extra prompt, a word in the label or the
description, another pick, the model's own `leave`, an effect that is the owner's, a
merge without passed tests and too little sureness.

With an extra prompt (the setting `taskmaster_prompt`), `ask` writes `SYSTEM`,
`INSTRUCTIONS` and the text to a 0600 file in that temporary folder and passes
`--system-prompt-file`, so the text is on no command line. Without one the command is
the same as before the setting existed. The model copies the sentence that allows an
answer into `rule`, and the panel decides what it opens:

- `settle` looks at `rule` only when a word stopped the option. An `effect` of `owner`
  with no such word still leaves the question.
- `permissions` finds the copy in the text, whatever its case and spacing, and records
  the whole sentences it stands in. A copy that is not there, or stands there twice,
  leaves the question as `rule`. It drops format characters, such as a zero-width space,
  from both first, and `ask` drops them from the text the model gets.
- A sentence allows something only when it matches `PERMISSION`, a "You may" or "You can"
  at its start, after an optional list mark. It must hold no question mark and no word of
  `RESTRICTION`, such as "never", "but" or "approve", and not go on in a sentence that
  begins with a word of `CONTINUATION`, such as "not". `WITHOUT` lists what may stand all
  the same, such as "without asking me". `sentence_spans`
  says where a sentence ends: a line that begins with a small letter belongs to the line
  before it. The panel reads no other sentence, since telling a permission from a refusal
  in free English failed two reviews.
- `check_words` takes each word that stops the option by its family, a key of
  `FAMILIES`, and reads the description for every family too. The copied part of a
  permission must name each one. `push` brings the `DESTINATIONS` `remote`, `origin` and
  `github` along when the option names no other action, lands no commits and has the place
  right after "to" (`TO_PLACE`), with no flag or refspec. Before the
  call it asks the same of the whole text, so a question that no sentence could allow
  costs no model.
- An option that a permission allowed needs passed tests when it lands commits, whatever
  its `effect`: a merge, a rebase, a squash or a cherry-pick (`MERGE`), or pulling a
  branch in (`PULL_IN`).

### The snapshot

`take_snapshot` gives all its git commands 60 s together, and builds the commit
through an index of its own, a copy of the repository's. The copy keeps the
index's time, which git compares with a file's to find an edit of the same size.
What it sets, and why:

- It drops the daemon's `GIT_*` variables and shuts out the global and system
  config, so no filter or signing set there runs. Before that, it reads the
  `core.excludesFile` in force and passes it on, so the owner's own ignore list
  still counts.
- `core.hooksPath=/dev/null`, `core.fsmonitor=false`, `core.splitIndex=false`,
  `commit.gpgSign=false`: git starts no program of the owner's, and the index
  stays one file. Git 2.54 also runs the hooks a configuration names, whatever
  the path says, so `_disable_programs` turns each `hook.<name>` and
  `filter.<name>` off by its name, through `GIT_CONFIG_COUNT`, since a name can
  hold a `=`.
- A submodule brings a configuration of its own, and `git status` and `git add` go
  into a dirty one. That would start its filters, so `check_size` passes `--ignore-submodules=dirty`, `git add`
  leaves the submodules out, and `update-index` then reads just the commit each has
  checked out.
- `GIT_OPTIONAL_LOCKS=0`, `GIT_NO_LAZY_FETCH=1`, `GIT_TERMINAL_PROMPT=0`: no lock
  on the agent's index, no fetch, no question.
- `core.autocrlf=false` and `--attr-source` with the empty tree, so git reads no
  `.gitattributes`: a changed or untracked file goes in byte for byte, and no
  clean filter runs. `core.attributesFile=/dev/null` covers the owner's own file.
  Git still reads `.git/info/attributes`, so a text conversion there applies.
- `update-index --no-assume-unchanged` in the copied index, so edits git was told
  to overlook are saved. `skip-worktree` stays: such a file can be absent on
  purpose.
- A file git calls unchanged stays as the index has it: with LF where git
  normalizes its CRLF line ends, and as its pointer for a Git LFS file. Reading
  those again would store every LFS file in full.

A folder its repository ignores is refused first, since the commit would hold
nothing of it, but never the top folder, which git does not ignore whatever the rules say. `check_size` adds up the files `git status` lists and refuses over 200 MB
(`MAX_BYTES`). The commit's parent is `HEAD`. When `HEAD` or the branch moves
meanwhile, there is no snapshot. The ref's name starts with two times, so
sorting by name sorts by age, and the ones past the newest 50 go.

### The record

`Record` appends one `Entry` per decision to `taskmaster.jsonl`:

| Field | What it holds |
|---|---|
| `id`, `session`, `at` | The tool call that asked, its conversation, and the time of the line |
| `outcome` | `typing` right before the key, then `answered` or `left` |
| `questions` | One object per question: `question`, then `option` once the set qualified, then `sure`, `effect` and `reason` once the model judged it, and `rule` when a sentence of the extra prompt allowed the answer |
| `snapshot` | `ref`, `commit`, `root`, `branch`, `head`, `main` and `main_at`, or null |
| `code`, `reason` | Why the set stays the owner's, or null |
| `transcript` | The path of the conversation's transcript, for a card that comes without one |
| `folder` | The folder of the card that asked, or null on a line written without it |

`Entry` refuses a `typing` or `answered` line without a snapshot and a full verdict
for each question. `entries` gives the last line of each `id`, and nothing for one whose last line is `instructions`. A record the panel
cannot write stops the answer at `typing`, and a panel that died around the
key finds that line and does not type it again. A line is one append under a lock, into a 0600 file that must not be a
link. A line cut short spoils only itself: the next one starts on a line of its
own, and `entries` skips what it cannot read and the log says how many. The
answers in a row, the sets already judged and the card's line all come from this
file. `recent` reads the same lines across conversations, newest first, for the
activity view.

### On the page and over the wire

Each frame carries `taskmaster`: `on`, `wait` in minutes and `deciding`, a pane
or null. A row with answers since the owner's last prompt carries
`taskmaster.answers`, and one in a folder the owner keeps carries
`taskmaster_left`. A paired phone gets the same frames.

`GET /taskmaster` answers what the icon's right-click lists, from `Duty.activity`:
`days`, `unread` (lines it could not read) and `sessions`, one per folder with
`folder`, `pane` (a card open there, or null) and `decisions`. A decision has the
record's `id`, `at`, `outcome`, `code`, `reason` and `questions`, and a `pane` only
where Go back still works. It leaves out the set under way. A line without a folder
goes by its open card, then by its snapshot's `root`. A read that fails is a 500.
The page reads it when the view opens, and at most every 5 seconds with a frame
until the view closes.

`placeWatcher` in `page.html` puts the figure on a card after each paint. Its box,
`#tm-watch`, is a child of `#groups` that `morph` leaves alone, as high as the first
card lacks room over it. It turns on `mousemove`, once a frame at most. `blink`
runs on a 5-second timer and starts one short animation, except on a hidden page, with
the figure out of the list's view or while the taskmaster decides. Measured in WebKit on
2026-12-28, that takes 0.5% of a core; as an endless CSS animation it took 3%.

In the app, `PanelTaskmasterFacts.swift` holds what needs no screen to test:
the words of a decision, the folders' names, the sliders' stops and
`PanelBuckets.taskmasterSeat`, the card the figure sits on, by `placeWatcher`'s rule over
the app's own order of cards, with a teammate's question counted on its lead's card.
`TaskmasterFigure.swift` draws the hood from page.html's paths, and the list draws one
figure over the card that marks itself with `taskmasterSeat`. The page asks for
`GET /taskmaster` every 5 seconds while it shows.

`GET` and `POST /taskmaster` answer the page and a paired phone. `{"op": "leave",
"session": "<pane id>", "on": true}` puts the card's folder on `taskmaster_left`
in the settings file, or takes it off with `false`. `{"op": "go_back", "session":
"<pane id>", "id": "<tool call id>"}` types `taskmaster.go_back`'s words as a
`prompt`. A session that has gone or an answer it did not get is a 409, and a
prompt the session refuses answers as `POST /action` does. Both acts run
through `Sidebar._effect`, so a phone that lost its pairing meanwhile changes and types
nothing. The five settings in the sheet go through `POST /settings`.

## What the panel keeps on disk

- `~/.claude/agents-sidebar-subagents/<session id>`: the hook's record for
  each session, with its `.lock` and, for a large state, its `.published` file.
  A record also keeps the error and time of the session's last `StopFailure`
  (`stop_failure`), and an open Claude Code question whole, for the taskmaster.
  `agents-sidebar-subagents` is mode 0700.
- `~/.claude/agents-sidebar-tasks/`, mode 0700: each session's task note.
- `~/.claude/agents-sidebar-status/`, mode 0700: the statusline payloads and lines,
  `original-statusline`, `daemon.log`, `partners.json`, `activity.json`, the
  `tones/` folder and `tab-underline.json`, kept until the daemon has put back
  iTerm2's line under the selected tab or found it changed. `layout.json` holds
  every window's layout as last read; `closed-layout.json`, the windows iTerm2
  closed, while the panel offers them. The daemon renames either file it cannot
  read whole with a `.bad` suffix.
- `~/.claude/agents-sidebar-links/<session id>/` holds each session's link,
  partner and camera files, and for a moment `taskmaster-<tool call id>.json`, how
  far the taskmaster's keys got ([The marker](#the-marker)). The mod rewrites `ready` there each second, and
  `checks-sends` while ctrl+x enter reaches `chat:queueSubmit`, each holding
  the session id. `draft.json` and `photo-box.json` say whether the prompt box
  holds unsent text or phone photos alone. `send.json` holds the checked prompt
  the daemon is typing, and `sent-<nonce>.json` the mod's verdict on it.
  `task-tools.json` and `shot-tools.json` record the tool
  registrations or their refusals. `shots.json` keeps the working shots and the
  newest eight others, each with its name, turn, state, time and reason. A shot's
  `shot-<stem>.json` holds its name, turn, marks, reply and whether the mod
  cut the text. The stem is the filename without `.jpg`. The mod cuts the
  reply at 16,000 code points or sooner to fit the file in 68,096 bytes.
- `~/.claude/agents-sidebar-settings.json`, mode 0600: the panel's settings, `phone_networks` among them: each local network the owner turned on for mobile access, by its router's hardware and IP address, with the time the owner turned it on; `taskmaster_left`, the folders whose questions the taskmaster leaves alone; and `taskmaster_prompt`, the owner's own words for it. `install.sh` sets this file to 0600 and the subagents, tasks and status folders to 0700 when each is yours and not a link.
- `~/.config/agents-sidebar/accounts.json`: the accounts the panel knows.
- `~/.config/agents-sidebar/phones.json` and `phones.lock`: the paired phones, and the lock the phone gateway holds for its whole run.
- `~/.config/agents-sidebar/phone-identity/`: this Mac's phone key and certificate.
- `~/.config/agents-sidebar/phone-voice.json`, mode 0600, holds one voice certificate per enrolled pairing.
- `~/.config/agents-sidebar/phone-push.json`, mode 0600: for each device registered for notifications, its APNs token, answer certificate and sealing key, and the random key of the collapse ids.
- `~/.config/agents-sidebar/push/`, mode 0700: the APNs keys `install-push-key.sh` copied, and `keys.json`, which names each one's environment, key id and team id.
- `~/.local/share/agents-sidebar/agents-push`: the notification sender `install.sh` compiles, with the sha256 of its source beside it.
- `~/.local/share/agents-sidebar/endpoint.json`: the running daemon's port,
  token and pid, for `agents-sidebar`.
- `~/.local/share/agents-sidebar/taskmaster.jsonl`, mode 0600: what the
  taskmaster answered and what it left, a line each, with the questions and the
  model's reasons ([The record](#the-record)). Nothing trims it, and
  `uninstall.sh` removes it.
- `refs/agents-sidebar/taskmaster/` in each project's own repository: the
  taskmaster's snapshots, the newest 50. `uninstall.sh` leaves them.
- `~/Library/Application Support/agents-sidebar/phone-photos/` holds photos from
  **Send photo** and the terminal. `~/Library/Application Support/agents-sidebar/phone-shots/`
  holds camera shots. Each is a 0600 file of 20 letters and `.jpg` that the gateway
  wrote, in folders of mode 0700. The gateway deletes a photo 7 days after its
  mtime, at its start, every hour and on an upload to that folder. It leaves any other entry
  there. Each folder has its own limit of 2000 photos and 1 GiB. `uninstall.sh` removes
  `~/Library/Application Support/agents-sidebar` only once launchd no longer
  holds the gateway and only when `Library`, `Application Support` and
  `agents-sidebar` are each a real folder of this user, as the gateway reaches
  them; past a link it leaves the folder and warns.
- `~/.local/share/agents-sidebar/link/`: the daemon's `daemon.sock` and the
  phone gateway's `gateway.sock`, with the `daemon.lock` and `gateway.lock`
  each holds while it serves its socket; mode 0700, your user's alone. The
  daemon admits a connection on `daemon.sock` only from your user and only
  from the pid `launchctl print gui/<uid>/<label>` names for the gateway's job
  (`AGENTS_SIDEBAR_GATEWAY_LABEL` in the daemon's environment, else
  `com.hexul.agents-sidebar.gateway`), asked again at each presence connection,
  so it refuses and logs a gateway started by hand.
- `~/.local/share/agents-sidebar/python/<sha256>/`: the phone gateway's Python,
  python-build-standalone's CPython 3.12 for Apple silicon, named by the
  sha256 of its download in `gateway-runtime.pin`; one stays while a copy
  links to it.
- `~/.local/share/agents-sidebar/gateway/<digest>/`: a copy of the gateway's
  modules and `VERSION`, named by the sha256 over those files and the Python's
  sha256, with `python`, a link to `../../python/<sha256>`; `current` links to
  the one launchd runs, and the one before it stays, as does the one the
  running gateway names in `.running`.
- `~/.local/share/agents-sidebar/gateway/.running`: the name of the copy the
  running gateway started from, written in one rename when it starts; a name
  with no copy behind it keeps nothing.
- `~/Library/LaunchAgents/com.hexul.agents-sidebar.gateway.plist`: the gateway's
  LaunchAgent, which runs `gateway/current/python/bin/python3.12 -E -s
  gateway/current/phone_gateway.py` with `HOME`, `PATH=/usr/bin:/bin:/usr/sbin:/sbin`
  and `SHLVL=1`, at load and again whenever it exits.

`install.sh` fetches, checks and places the gateway's Python and copy before it
writes anything else, so a failed download leaves the installed panel
unchanged. `current` moves, and launchd starts the gateway, near the end. A
bootstrap launchd refuses puts back the copy `current` led to, the plist before
and any job that ran, and fails the install. Old copies and Python go once
`current` has moved; a refused bootstrap removes none. When launchd already
holds the job with the same plist, the install asks `gateway.sock` for `/hello`
before it moves `current`, with
`/usr/bin/curl -q` and 3 s at most. Only curl's exit 7, a connect refused there
(measured for no socket, a stale one, a plain file or a folder in its place, and
a link folder this user cannot search), restarts the job with
`launchctl kickstart -k`: a gateway waiting after a start it could not make
serves no socket. The install then asks again for up to 5 s, and warns, naming
`gateway.log`, when still nothing answers; the install succeeds either way. An
answer from any gateway leaves the job alone, and any other curl exit leaves it
alone with a warning that names the exit. Measured on a job started seconds
before, `kickstart -k` took 10 s to return, with the new process already
running; asking once at that moment found its socket not yet bound.
- `~/.claude/agents-sidebar-status/gateway.log`: what the gateway prints. Each
  start cuts a log over 1 MiB to its last 256 KiB, before its first line.

## Tests

```sh
pip install pytest pytest-asyncio
python3 -m pytest tests/ -q
```

The daemon needs neither; both are for tests only. `tests/test_integration.py`
runs a real listener over real sockets.

`tests/test_phone_photo.py` sends photos through the gateway's real panel port
over loopback TLS to the daemon's real link and a real `Bridge` typing into
stand-in panes, whose agents are stand-in processes on terminals of their own
(`tests/stand_in_agent.py`, which the UI drivers use for the agents on their
cards), with the photo folder under each test's own home
(`tests/conftest.py` points `phone_photo.HOME` there). Its disk-full case
attaches a 2 MiB disk image with `hdiutil` and runs only with
`AGENTS_SIDEBAR_DISK_IMAGE_TESTS=1`; set it on a workhorse, never on a Mac
that runs endpoint security. `tests/test_phone_photo_jpeg.py` checks
`check_jpeg` against `phone-app/Tests/Fixtures/photos/` and its
`expected.json`, and `tests/test_phone_photo_folder.py` the folder, the
names, the sweep and the stroke. On the app's side, `PhotoSegmentsTests` runs
the filter over the same fixtures and `check_jpeg` over what it keeps,
`PhotoEncodingTests` encodes made-up photos with this Mac's ImageIO (a
camera photo stored on its side with a location, noise that no quality fits,
bytes that are no image), `PhotoRequestTests` has the gateway's own code read
the request and checks how each photo refusal reads, and `PhotoOfferTests`
compares `takesPhoto` with `photo_refusal_in` over the Mac's own snapshot.

The camera tests follow a shot from the phone to the turn and back.

- `tests/test_phone_shot.py` checks the two folders, upload replies, pairing checks, forward limit and reply deadline.
- `tests/test_phone_shots.py` checks the pane read before Enter, typed names, readiness, frames and the current turn's reply.
- `tests/test_phone_gateway.py` checks that the gateway reports its link protocol, including after the daemon restarts.
- `plugin/hooks/shot.test.tsx` checks turn matching, context, registration, marks, reloads and the order of file writes.

In `phone-app/Tests/PhonePairingTests/` the package tests use the Mac's
reply bodies in `phone-app/Tests/Fixtures/shots/` for the request and reply checks.

- `PhotoEncodingTests.swift` checks a noisy marked shot and compares the JPEG from a flat image with one from its lossless file.
- `PhotoRequestTests.swift` checks that the Mac still reads an ordinary photo's session and the app reads its refusals.
- `ShotCanvasTests.swift` checks the drawn pixels, the edit limits, Undo and the fitted JPEG.
- `ShotFrameTests.swift` checks which cards offer Camera and how the app reads each shot in a frame.
- `ShotMarksTests.swift` checks fractions, captions, invalid marks, the 16-mark limit and the arrowhead's position.
- `ShotReplyTests.swift` checks the Mac's query parser, the reply fields and each refusal.
- `ShotRequestTests.swift` checks the upload, names on uncertain strokes and the single Enter from Send.
- `ShotStripTests.swift` checks the strip's words and actions, missing entries and the hold after Send.

In `phone-app/UITests/` the camera uses the same Simulator and pairing steps as the panel actions.

- `CameraUITests.swift` supplies a JPEG through `CAMERA_FIXTURE_JPEG`, draws a stroke and checks the strip, reply and shape count.
- `camera_e2e.py <derived data> <log folder>` checks the JPEG path and Enter as separate strokes and files the working shot and marked answer.
An iPhone's encoder may write otherwise than this Mac's; the spec's check 5
is to measure it on an iPhone and has not run yet.

The taskmaster's tests outside `tests/live/` need no model and no iTerm2: a script stands in for
`claude`, and git runs on repositories the tests make. Run the ones for what you
change:

| Change | Tests |
|---|---|
| `taskmaster.py` | `tests/test_taskmaster.py`, then the duty tests |
| `taskmaster_duty.py`, or `type_keys` and `_answer_now` in `sidebar.py` | `tests/test_taskmaster_duty.py`, which takes a question through a real rebuild to the pane's keys, the marker and the record; then `tests/live/taskmaster_check.py` and `tests/live/taskmaster_sets_check.py`, by hand |
| `whole` or `taskmaster_note` in the hook | `tests/test_emit_state.py`, then the duty tests |
| The icon, the settings card, the card's line or the menu item | `tests/test_page_taskmaster.py`, `tests/test_page_card_style.py` and `tests/test_page_motion_cost.py` |
| The activity view or the figure on the list | `tests/test_page_taskmaster_activity.py` and `tests/test_page_taskmaster_watcher.py`, which need WebKit, then `tests/test_page_in_place.py` |
| A setting or `/taskmaster` | `tests/test_settings.py`, `tests/test_lease_listener.py` and `tests/test_phone_panel_requests.py` |
| The phone's page, hood, figure, answers or menu item | `swift test` in `phone-app/` (`PanelTaskmasterFactsTests`, `PanelExtraPromptTests`), `ActionsCapture`'s `taskmaster` states, then `phone-app/UITests/panel_actions_e2e.py` |
| What a frame carries | `tests/test_frame_between_rebuilds.py` and `tests/test_rebuild.py`, which holds `daemon-frame.json` to it |
| Where the record lies | `tests/test_uninstall.py` |

Only the two in `tests/live/` ask a real model. The design lists the
[checks before it ships](superpowers/specs/2026-12-27-taskmaster-design.md#checks-before-it-ships)
that do.

The phone app's package tests run with `swift test` in `phone-app/`. A few of
them run the Mac's own Python code (`MacSide` in
`phone-app/Tests/PhonePairingTests/MacSide.swift`) under the interpreter that
`AGENTS_SIDEBAR_GATEWAY_PYTHON` names, the gateway's Python 3.12; with it unset,
those tests fail and say to set it. `WRITE_PANEL_REQUESTS=1 swift test` writes the panel request
fixtures, and `WRITE_PANEL_ANSWERS=1` on `tests/test_phone_panel_requests.py` writes the
answers and refusals the Swift tests read; write the requests first.

Eight UI test classes in `phone-app/UITests/` reach what the package tests cannot. `PanelActionUITests` is the send path end to end, and `phone-app/UITests/panel_actions_e2e.py <derived data> <log folder>` runs it, run directly under the gateway's Python 3.12 (it imports pytest only for its `MonkeyPatch`), after `xcodebuild build-for-testing` into `<derived data>` with signing on (a build with `CODE_SIGNING_ALLOWED=NO` has no keychain entitlement, so pairing fails with -34018). The driver first creates and boots one Simulator (`simctl bootstatus -b`) and waits until every 15 s sample of this Mac's 1-minute load has read under 20 for a minute: a fresh iOS 27 Simulator's boot holds the load in the hundreds for minutes, and pairing and the gateway's reads time out under it. A load that has not settled 25 minutes after the boot fails the run with its last reading, before anything listens. Only then does it run the daemon's page server and link in its own process over stand-in iTerm2 panes and stand-ins for the effects past each route (accounts, update, statusline, tab status, context, link, untie, review, GitHub, History, ports, activity and closed windows), serve a copy of `daemon-frame.json` with the cards those requests need added in memory, and start the real gateway at this Mac's LAN address with a Tailscale stand-in that names it. It answers the test's steps through files in a folder it makes and names to the test in `TEST_RUNNER_E2E_STEPS`: the pairing link once the app can take it, two offers of closed windows, a question asked and gone, every stored account made inactive so Limits offers Add, the taskmaster's saved setting put on the frame by the daemon's own `Duty` over a record the driver writes, then the daemon's end of the link down and up, once for a held Update and once for Rebuild. It adds a photo to the Simulator's library once the load settles (`simctl addmedia`): `phone-app/Tests/Fixtures/photos/baseline.jpg` with an Exif block that dates it July 15, 2031, a date no photo the Simulator ships with has, so the test finds it in the picker by its label, and puts it at 45 30' N. The gateway runs with the photo folder under its spare home, and the daemon's `Bridge.type_photo` types into the stand-in panes, whose `user.claudeState` reads each card's state. It allows the pairing number the test prints, and at the end checks every request the daemon received with its body and status, the keys each answer typed into the stand-in panes (among them the api card's photo, one stroke `@"<folder>/<name>.jpg" ` whose file passes `check_jpeg`, holds no Exif and is still 96 by 64), what each route asked of its stand-in, the two rebuilds and the saved settings; the test checks each toast's words. The log folder keeps each listener's start and stop with its time and address and the Simulator's boot and the load settling (`listeners.log`), the 1-, 5- and 15-minute load every 15 s from the start (`load.log`), what reached the daemon (`reached.json`), the xcodebuild, daemon, gateway and row logs, and the screen and element tree of a wait that timed out; the Simulator and the spare home go at the end. `TerminalUITests` is the terminal end to end, and `phone-app/UITests/terminal_e2e.py <derived data> <log folder> <screenshot folder>` runs it on the same machinery (one Simulator, the load wait, the daemon in its own process, the real gateway and the pairing), with a tmux server of its own, under its own `-L` name and a `TMUX_TMPDIR` of its own, whose first pane prints each read of its input in hex and turns bracketed paste on (`ESC [ ? 2004 h`) or off when the driver signals it. The test opens the terminal on that pane, taps Shift-Tab, sends `hello world` from the composer, then sends the two lines `one` and `two` once with the pane's bracketed paste on and once with it off, then a photo from the composer's camera, waiting for the line above the keys to read `Photo typed, not sent: the Mac could not check the prompt` (no mod runs in the driver) with the terminal still open, then steps to the shell's pane and back with **next**, reading the title and the camera on each. The agent's card then goes and comes back, the driver picks a pane beside the agent's, the terminal says why it closed, and **Open again** and Shift-Tab type `1b5b5a` once more. The driver checks that photo's one stroke went to the card's stand-in iTerm2 pane, never to the tmux pane, and reads the pane's history with `capture-pane` and checks it read exactly `1b5b5a`, then `68656c6c6f20776f726c640d`, then `1b5b3230307e` `6f6e650d74776f` `1b5b3230317e` `0d` (the lines inside the paste's brackets and one Enter after them), then `6f6e650d74776f0d` (tmux took the brackets away, so each break and the end is an Enter), that the tmux client takes the size the view asked for, which the test reads from the terminal's accessibility value (its label is "Terminal"), and that leaving ends the client within 25 s, under the 35 s a silent phone gets. The test then opens the terminal of a shell's card, listed under `SESSIONS` on the server's second pane, and checks that its composer has no camera. It shoots the view light, dark and closed by that pick into the screenshot folder, keeps the pane's last screen (`pane.txt`) with the other logs, and kills its tmux server through its socket at the end. `NoticeUITests` answers a phone notification end to end, and `phone-app/UITests/notice_e2e.py <derived data> <log folder> <exchange folder>` runs it on the same machinery. Three sessions ask in turn while the driver says that nobody is at the Mac: a question whose option the test taps, a permission it answers with the app closed, and a question that ends before the test taps its button. Each goes out through the real gateway and Apple's sandbox, so a run sends three pushes. The driver checks what each notification shows, the one key each answer types, that the late one types nothing and says so on the phone, and that the notification extension reaches the sealing key and nothing else in the Keychain. The run needs a sandbox push key, which can stay on another Mac: start `phone-app/UITests/notice_relay.py <ssh host> <exchange folder there> <most pushes> <key .p8> <xcconfig>` there first. It builds `agents-push`, sends what the runs hand over through the exchange folder, and keeps the key and the signed token to itself. It signs a token with the first push and a new one after 40 minutes. It serves every run until you remove its exchange folder or 3 hours have passed, and refuses any push past the number you gave. `VoiceUITests` answers waiting agents by voice end to end, and `phone-app/UITests/voice_e2e.py <derived data> <log folder>` runs it on the same machinery. The app starts with `-typedVoice`, which only a Simulator build knows: `TypedSound` (`VoiceTyped.swift`) speaks nothing, keeps every line of the conversation and takes each answer from a text field, and `VoiceSwitch` asks for neither the microphone nor the speech model. The test turns the switch on and holds four conversations: a question and a permission it answers, a question it takes back with a no and answers by taps, a question that ends at the Mac before the yes, and one during which the daemon's link goes down. It reads each option's words from the screen. The driver checks what the phone showed and each line it said, each answer the daemon received with its status, and the exact keys in the stand-in panes. The panel, terminal, camera, notice and voice drivers end through `taken_down` in `panel_actions_e2e.py`: it stops the gateway first, so nothing listens at the LAN address while the rest goes, then takes each other step (the Simulator, the daemon's link and page server, the driver's own, the folders) whatever the one before it did, and raises the steps that failed together at the end, each by its name (`e2e_teardown.py`, checked by `tests/test_e2e_teardown.py`). The Simulator's boot runs as commands of the driver's own task, so a Ctrl-C during the boot ends it before the teardown deletes the Simulator. `ActionsCapture` needs no Mac: it shoots every tray, hold, toast and settings state through the simulator-only `CAPTURE_*` launch keys, and fails when a control takes a tap across less than 44 pt. Use 46 pt targets in sheets because iOS 27 scales a 402 pt sheet to 386 pt on iPhone 17 Pro, leaving 44.2 pt on screen. Set `TEST_RUNNER_CAPTURE_OUT` to the folder for the shots, `TEST_RUNNER_CAPTURE_DEVICE` to `iphone` or `ipad`, `TEST_RUNNER_CAPTURE_SCHEME` to `light` or `dark`, `TEST_RUNNER_CAPTURE_AX=1` for Accessibility L, and `TEST_RUNNER_CAPTURE_ONLY` to a comma list of states, or leave it empty for all. `PanelCapture` needs no Mac either: it shoots every screen of the app, pairing's and the panel's, from the fixture frame `PanelFixture.json` with the same keys but `TEST_RUNNER_CAPTURE_AX`, writes the accessibility labels of four of those screens beside their shots, takes the spoken conversation's moments over `VoiceFrame.json` (`CAPTURE_VOICE` names one, and `VoiceCapture.swift` runs the app's own loop up to it and holds it there), and checks what most screens should show, the elements `PairingUITests` reaches for among them. In debug Simulator builds, `-panelStops` lets the tests walk the key window’s accessibility elements and check that the named card appears without its hidden opener. Never infer VoiceOver stops from XCUITest’s tree, which can include controls hidden from VoiceOver. `PairingUITests` needs a live Mac: it pairs from the link in `TEST_RUNNER_PAIRING_LINK`, printing the pairing number for whoever allows the request on the Mac, waits for a card on the panel and shoots it in portrait and landscape. The omp extension's own tests run with
`bun test` in `plugin/omp/`; `tests/test_omp_extension.py` runs them as part
of the suite, and skips only on a machine without bun.
`tests/test_link_mod.py` runs the mod's kit tests with `claude plugin test`
on `plugin/` as the install ships it, and skips only on a machine without
`claude`. It also runs `plugin/hooks/link.tsx` under `bun` and checks that
the mod makes the folder of task notes 0700; that test skips on a machine
without `bun`.

`defaults` ignores `HOME`, so a spare home still reaches this Mac's iTerm2
settings. An autouse fixture in `tests/conftest.py` points
`tabunderline.DOMAIN` at a plist in each test's own folder, and sets
`AGENTS_SIDEBAR_ITERM_PREFS`, which `uninstall.sh` reads, to the same path.

The tests that run `install.sh` and `uninstall.sh` put logging stand-ins for
`launchctl`, `curl`, `sysctl`, `osascript` and the rest first on `PATH`
(`run` in `tests/test_uninstall.py`). Their `launchctl` answers as launchd did when
measured, and refuses the production label; their `curl` reads only
`file://` URLs, which `install.sh` allows only for a pin the tests name, and
the gateway's socket, through the real curl. `AGENTS_SIDEBAR_GATEWAY_CURL`
names that stand-in to `install.sh`, which asks the socket with `/usr/bin/curl`
otherwise. `TEST_GATEWAY_ANSWERS=1` stands for a gateway that answers `/hello`,
and `after-kickstart` for one that answers once its job was restarted. With
`TEST_REAL_PROCESSES` set, the daemon-match tests run decoy Python processes
and use the real `ps` and `pgrep`. The iTerm2 check stays a stand-in.
It models a script running in an iTerm2 pane, where iTerm2 is an ancestor.
`pgrep -a -x iTerm2` succeeds only with `TEST_ITERM=1`, and `pgrep -x iTerm2`
always exits 1. `kill` stays a stand-in.
`as_daemon` runs code in a Python process started from the stub's path, as
iTerm2 starts the daemon, or, with `restarted`, with the checkout's
`sidebar.py` as its script, as an Update's restart leaves it (a
`sitecustomize` runs the code, and that `sidebar.py` never runs), so a script it starts as the daemon does, through
`Uninstall` or `update._install`, has that process for an ancestor;
`BASH_ENV` keeps `kill` the stand-in in those scripts too. Another autouse fixture sets `AGENTS_SIDEBAR_GATEWAY_LABEL`,
which both scripts read, to a label of the test's own, and an install finds
the gateway's Python already in place, so no test downloads it;
`AGENTS_SIDEBAR_RUNTIME_PIN` names another pin for the tests that fetch.
`AGENTS_SIDEBAR_GATEWAY_LOCK_RETRY_SECONDS` shortens the 30 s a gateway waits
between tries of a held `gateway.lock`, and between its reads of `current` after
a start it could not make, for the tests that wait on either.
`tests/test_gateway_launchd.py` alone uses the real `launchctl`: it
bootstraps its own label under a spare `HOME` and boots it out afterwards. It
holds the gateway's presence connection on that `HOME`'s `daemon.sock`, so
only its own `/hello` moves the gateway to a new copy. It
needs a desktop login: over ssh without one, `gui/<uid>` does not exist, and
the test fails saying so before it loads any job.

A spare home reaches this Mac's keychains too. On macOS, `tests/conftest.py`
makes a scratch keychain for the run, kept unlocked, and sets
`AGENTS_SIDEBAR_KEYCHAIN`, which `uninstall.sh` reads, to it. If
any of this machine's own `agents-sidebar-accounts` items in the login
keychain went missing during the run, the run fails at its end and names
them.

The tests run in a home of their own, and two audit hooks refuse what would
still reach this machine's. `tests/conftest.py` gives the run that home
before any module of the panel loads: it sets `HOME` to a
new folder (`HOME_OF_THE_RUN`), deleted when the run ends, so every path a
module names under `~` as it loads is in that folder, and every process a
test starts inherits it. With it go `MISE_EXEC_AUTO_INSTALL=false` and
`MISE_NOT_FOUND_AUTO_INSTALL=false`, which tell a mise shim that finds no
install under that home not to download one.
`refuse_this_machines_home` raises
`StartedInThisMachinesHome` before `subprocess.Popen`, `os.posix_spawn`,
`os.exec*` or `os.system` starts a process whose `HOME` is the one the run
started with or the account's own, or a process given no `HOME`, which
leaves it the account's own. A test whose code hands a program no `HOME` on
purpose, as the daemon's question to a tmux socket does, names that program
through the `lets_into_this_machines_home` fixture, and its start passes
until the test ends. `refuse_machine_state` raises
`WroteMachineState` before an open for writing, a create, delete, rename,
link, mode change or socket bind whose path is `~/.claude.json` or under the
`~/.claude`, `~/.codex`, `~/.omp`, `~/.config/agents-sidebar`,
`~/.local/share/agents-sidebar` or `~/Library` of either of those homes.
Both hold for every copy of a module, on every thread, and after a test's
fixtures are undone; reads pass, and so does a checkout that itself lives in
one of those folders. A refusal the code under test swallowed still fails
its test, and one that comes after its test ended fails the test that
follows. Nothing checks the rest: a script pytest does not load
(`tests/live/*.py`, the drivers in `phone-app/UITests/`), which gets neither
the home nor the hooks; what a program let in through that fixture
does under this machine's home; a process that a test's process starts in
turn and gives another `HOME`; a program that ignores `HOME` (`defaults`,
`security`, a job launchd starts), which only the fixtures above keep to the
test's plist, keychain and label; a change this process makes under the
real home outside the paths listed, or by a name given relative to an open
folder; and, over ssh, where the login keychain stays locked, the tests that
stop at the keychain, whose bodies never run under either hook. The autouse
fixtures that point `STATUS_DIR`, `HOOK_STATE_DIR`, `TASKS_DIR`,
`CODEX_JOBS_DIR`, `CLAUDE_SETTINGS`, `SETTINGS_FILE`, `ENDPOINT_FILE` and
`NOTIFIER_APP` at the test's folders, the last at an app that is not there
so no test posts a notice through the installed one, cover every loaded copy
of `sidebar.py`
(`sidebar_modules`), also a copy another test file made with `importlib`
and this test reaches through a helper it imports. A separate autouse fixture,
`prompt_history_of_the_test`, points `command_use.PROMPT_HISTORY` at a file in
the test's folder, so no test reads this machine's prompt history.

`Bridge` is the only part that talks to iTerm2, and its tests pin how it takes
its readings (`tests/test_rebuild.py`: one process listing per rebuild, read in
a thread, a burst of layout events folded into one more rebuild, a session's
variables fetched together, a filed state read at once). The rest of `Bridge` gets a manual check against a
live iTerm2. `tests/live/` holds the scripts for that: each opens a throwaway
window, drives the daemon or the iTerm2 API and closes the window. Most open it
on a bare shell and print a `PASS` or `FAIL` line per expectation;
`restore_windows_check.py` checks the windows Restore opens in the default
profile with its command turned off, so each pane starts a login shell, and `pane_marks_check.py` only takes screenshots for a person to judge. Run them with iTerm2's own
python and its cookie, as their docstrings say. `tests/live/codex_task_tools_check.py`
uses no iTerm2: run it with plain `python3`: one `codex exec` turn on the logged-in Codex account, under a
minute, against this checkout's `codex-task-tools.py`. It checks that the
model sees the tools, that their annotations spare the call an approval and
that `_meta.threadId` is the session id; it passes the server with `-c`
overrides and checks that `~/.codex/config.toml` is unchanged. Run it again
against each new Codex. `tests/live/restore_windows_check.py` needs the daemon running this checkout: it
files an offer of two scratch windows whose session ids never existed, restores it through the daemon, and
compares each window's split tree and pane directories with the saved ones. It creates its offer only where no
file is and names it by its identity, so a real offer is never overwritten or restored. It closes only the
windows whose ids
the restore answer names, leaves any other new window open and prints it, and exits non-zero when a check
fails. `tests/live/phone_terminal_tabs_check.py` needs no daemon: it attaches iTerm2 to a scratch tmux
server with `-CC`, opens and ends a phone's terminal on two of its panes and on the pane of a split iTerm2 has not picked, has iTerm2 detach under a phone, and exits
1 when a tab went, when the phone's pane was not alone in its tab, when iTerm2 took that pick back, when iTerm2's detach took the phone's pane or its zoom away, or when a tab picked afterwards did not get its window's size and
split back. `tests/live/taskmaster_check.py <folder>` needs no iTerm2 and no daemon: it starts Claude Code, under your
own home, in a tmux server of its own, with the hook and the daemon's code under a home folder of
their own, in a repository it makes inside a folder Claude Code already trusts,
and takes one question through the wait, the model, the keys, the note and the snapshot, then a second one the
owner comes back to, then a third on Instant with the owner at the Mac. It takes about 7 minutes, spends turns and model calls on the login Claude Code is on, and exits 1
when a check fails. `tests/live/taskmaster_sets_check.py <folder>` stands on it: three sets of questions, one nobody
touches, one the owner begins from a second tmux client and one on the card, each before the panel starts again.
Pytest collects none of these scripts.

## Measuring what the machine executes

```sh
sudo ./measure-load.sh 10
```

It watches ten seconds with `fs_usage` and reports execs per second, what ran,
who ran it, PATH misses kept apart, and the load average before and after. The
raw lines stay under `$TMPDIR`.

On a managed Mac, endpoint agents inspect every exec, so the exec rate decides
whether the panel's helpers weigh on the machine, more than CPU time does. The
daemon execs `ps` and `tmux` once per rebuild, in a thread, so each hook
event that changes a pane's state costs one more of each. A tmux integration
under this Mac's name whose server is not the default one costs one
`tmux display-message` more at most every 30 seconds per socket it names,
and none for a socket outside the user's own tmux folder. It also runs the
notifier in `~/.local/share/agents-sidebar/Agents.app` once per notice and once
at start to sweep old notices; the gateway runs `agents-push` once per
notification it sends to phones, for each APNs environment among them; and the daemon runs `git ls-remote` once a day for updates.
The disk reading is one `taskpolicy` that becomes one Python, at most every ten
minutes, for all the folders due.
With the taskmaster on, a question it judges costs one `claude`, and an answer 17
`git` commands for its snapshot, up to three more in some repositories, and one more for each old
snapshot it deletes.
`accounts.py` runs `/usr/bin/security` each time it reads or writes a login
in the Keychain. The statusline bridge execs `mv` and `mkdir` on every tick,
and on a tick that renders also `sh` for your own statusline, a second `mv`
and `rmdir`: five, plus whatever your statusline runs. While a partner task
is out, the mod execs `sleep` every two seconds, for up to ten minutes. The
mod also execs `chmod` and `mv` for each file it writes whole in a session's
link folder: a link or partner file, `draft.json` and `photo-box.json` each
time a prompt box changes between empty, unsent text and phone photos alone,
the verdict on each checked prompt, and each shot file. A task tool call execs
`mkdir` and `mv`. A rebuild also runs `lsof`, at most once every 5 s, for the ports on the cards.
While Mobile access is on, the phone gateway runs `scutil` up to three times
every 10 s for the local network and once more for this Mac's hostname when it
finds one, and, where it finds Tailscale, `tailscale status --json` every 30 s.
While a phone's terminal is open it also runs `tmux` once a second for it, and it
looks every 5 s while it keeps a phone's session.

## What the panel costs the GPU

The panel stays open all day, so whatever in it moves without end sets its
GPU cost. `tests/test_page_motion_cost.py`, part of the suite `release.sh`
runs, holds `page.html` to three rules:

- every endless animation, in CSS or started from script, changes only
  `transform` or `opacity`
- every one pauses when the panel hides and when its row leaves the list's
  view
- every blur and filter is on the test's list, and each one got a
  measurement before joining it

The test reads source, not the GPU. When it fails on a new blur, filter or
endless animation, measure the panel with that change on screen, and while
it moves if it does:

```sh
sudo powermetrics --samplers gpu_power,tasks --show-process-gpu -i 1000 -n 10
```

Watch the GPU's active residency and the `com.apple.WebKit.GPU` and
`WindowServer` rows, then add the change to the list. Other apps use the same
GPU, so compare against a reading with the panel closed.

## What the panel costs in memory

WebKit keeps the memory of an element that was styled, drawn and dropped, so
a page that rebuilt its rows on every frame grew without bound. The card list,
the queue and the foot are instead built detached each frame and morphed onto
the live ones: a row's node lives until the row leaves, and a frame changes
text and attributes on it. `tests/test_page_in_place.py` holds the builders
that run per frame to two rules, each an allowlist of the functions that may
break it:

- a builder writes no inline `style`; every value a node can wear is a data
  attribute, and one generated stylesheet carries the rules
- a builder calls no `addEventListener`; a handler goes through `on()`, so
  the kept node runs this frame's closure

The test reads source. A local check outside the repository measures the
behaviour: a frame painted
again adds and removes no element, and over a replayed minute of the stream
an unchanged card keeps every element it had. A ten-minute footprint of the
page in a WKWebView is the acceptance figure, and it must run on an
unlocked screen: WebKit stops rendering a hidden page, so a locked Mac
reads flat whatever the page does.

## The figures

```sh
python3 assets/make-banner.py
BANNER_H=864 python3 assets/make-banner.py /tmp/banner-16x9.svg   # a taller cut, for a post
for f in card-states card-anatomy foot settings menu; do python3 assets/make-$f.py; done
```

Each script redraws one SVG the README shows. The marks come from `page.html`
through `assets/panel_draw.py`; the colours are the page's dark-theme tokens,
copied into that module, so a token change there needs a change here. `make-settings.py` reads its rows out of `SETTING_ROWS` and its
defaults out of `sidebar.py` and the repository row out of `update.py`;
`make-menu.py` reads its items out of
`HOUSEKEEPING`, `DETAILS` and `CLOSE`. I made the session names up.

`tests/test_figures.py` holds each committed SVG to what its script draws, the
settings figure to the sheet's rows in the page, and the menu figure to its
fixed labels. A changed page fails
the test until you redraw the figure.

A new label on a middot line needs its width measured in Chrome
(`canvas.measureText`, 12.5px in the system face) and added to `MEASURED` in
`panel_draw.py`, because that table places the middots. A new session name
needs its width in `NAME_W` (600 14px, letter-spacing -0.28px) and, for a resting card's name, `QUIET_NAME_W` (500 14px), and a new agent tag word in
`TAG_TEXT` (600 10px), measured the same way. So does a word in the other tables: `MEASURED_AT` for Task first's folder name (400 11px), title (600 17px), small lines (400 10px) and the banner's find chips (500 11px), `PILL_W` for the state pills and `SOLID_W` for the solid Done badge (both 600 10px), and `BADGE_W` for the corner badges (600 11px). Headless Chrome reads a bare `-apple-system` as Helvetica, so name `BlinkMacSystemFont` in the font list when you measure. A word missing from `MEASURED` or `MEASURED_AT` falls back to an estimate; the other tables have no fallback, so a missing word stops the script. The mono face needs no table. GitHub plays the banner's animation only from the raw file URL.

To see a figure as GitHub will, render it with headless Chrome rather than
`qlmanage`, which scales the viewBox wrong:

```sh
printf '<body style="margin:0"><img src="file://%s" width=880>' "$PWD/assets/foot.svg" > /tmp/f.html
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
  --force-device-scale-factor=2 --window-size=880,492 --screenshot=/tmp/foot.png file:///tmp/f.html
```

## Design records

Each of these records a design as it stood on its own date. The code has moved
on since, so read the source for what runs now.

- [accounts-design.md](accounts-design.md): usage meters and switching accounts in the panel.
- [codex-rows-design.md](codex-rows-design.md): Codex sessions as panel rows.
- [iterm2-integration-comparison.md](iterm2-integration-comparison.md): iTerm2's own Claude Code
  integration, measured against this panel.
- [notification-actions-design.md](notification-actions-design.md): our own notice sender, with buttons
  and a reply field.
- [task-line-design.md](task-line-design.md): the task line, a session's own account of its
  work.
- [task-line-mcp-design.md](task-line-mcp-design.md): the task line over MCP, rejected.
- [superpowers/specs/2026-10-23-task-line-tools-design.md](superpowers/specs/2026-10-23-task-line-tools-design.md): the
  task line as two tools the link mod registers.
- [superpowers/specs/2026-09-18-account-autoswitch-design.md](superpowers/specs/2026-09-18-account-autoswitch-design.md): switching
  accounts on their own before a limit stalls a session.
- [superpowers/specs/2026-09-21-agent-providers-design.md](superpowers/specs/2026-09-21-agent-providers-design.md): how more
  agents could get cards, and how omp got one.
- [superpowers/specs/2026-10-05-unseen-guard-wait-omp-design.md](superpowers/specs/2026-10-05-unseen-guard-wait-omp-design.md): an
  unseen finish, omp's own events, a guarded prompt and a wait command.
- [superpowers/specs/2026-10-07-drag-order-design.md](superpowers/specs/2026-10-07-drag-order-design.md): dragging
  a card to set an order the panel keeps.
- [superpowers/specs/2026-10-07-linked-cards-design.md](superpowers/specs/2026-10-07-linked-cards-design.md): linking
  two cards so one session hands its result to another.
- [superpowers/specs/2026-10-09-partner-sessions-design.md](superpowers/specs/2026-10-09-partner-sessions-design.md):
  two linked Claude sessions as partners that read each other and hand each other tasks.
- [superpowers/specs/2026-10-10-remote-control-design.md](superpowers/specs/2026-10-10-remote-control-design.md):
  Remote Control turned back on after an account switch, and the mark on a card that has it;
  the panel keeps the mark and no longer turns it back on.
- [superpowers/specs/2026-10-11-remote-panes-design.md](superpowers/specs/2026-10-11-remote-panes-design.md):
  cards for agents on another machine, reached through an ssh or Eternal Terminal pane.
- [superpowers/specs/2026-10-18-finished-marks-design.md](superpowers/specs/2026-10-18-finished-marks-design.md):
  a session that finished unseen lifted and washed in the panel, and the word Done as iTerm2's badge in its pane.
- [superpowers/specs/2026-10-25-terminal-background-design.md](superpowers/specs/2026-10-25-terminal-background-design.md):
  the panel in the colour of the terminal in front, every surface derived from it.
- [superpowers/specs/2026-10-25-tab-status-design.md](superpowers/specs/2026-10-25-tab-status-design.md):
  the status under each agent's tab title, written by the panel, and taking it over from iTerm2's own hooks.
- [superpowers/specs/2026-10-25-card-styles-design.md](superpowers/specs/2026-10-25-card-styles-design.md):
  four ways of drawing session rows without the card, beside the card itself.
- [superpowers/specs/2026-10-30-resume-and-snapshots-plan.md](superpowers/specs/2026-10-30-resume-and-snapshots-plan.md):
  a list of past conversations with Resume, and window snapshots; a plan with
  its questions open. Both shipped later in other forms, as History's Sessions
  tab with Reopen, for Claude Code's conversations, and as Restore of closed
  windows.
- [superpowers/specs/2026-10-31-teleport-design.md](superpowers/specs/2026-10-31-teleport-design.md):
  moving a cs session to another machine from its card, after the remote relay; nothing built.
- [superpowers/specs/2026-10-31-refined-cards-design.md](superpowers/specs/2026-10-31-refined-cards-design.md):
  the task-first card with a folder line, a state pill and a recency line, picked from real-page renders, with its decisions; built behind Card anatomy.
- [superpowers/specs/2026-11-05-phone-access-design.md](superpowers/specs/2026-11-05-phone-access-design.md):
  the panel and a live text terminal on a phone, in a native iOS app over mutual TLS on the local network or the tailnet, paired by a QR scan; built on the Mac and in the app.
- [superpowers/specs/2026-11-09-api-fallback-design.md](superpowers/specs/2026-11-09-api-fallback-design.md):
  running sessions on API credits while every account is full, with its measured probes and rulings;
  the panel no longer has it, since promotional API credits do not cover Claude Code.
- [superpowers/specs/2026-12-04-phone-video-design.md](superpowers/specs/2026-12-04-phone-video-design.md):
  one iTerm2 pane as live video in the phone app, captured on the Mac and decoded with VideoToolbox; a draft, with its decode, capture and link spikes measured.
- [superpowers/specs/2026-10-30-remote-relay-design.md](superpowers/specs/2026-10-30-remote-relay-design.md):
  the daemon reading another machine's state over ssh, after remote panes; nothing built.
- [superpowers/specs/2026-12-20-phone-photo-sends-design.md](superpowers/specs/2026-12-20-phone-photo-sends-design.md):
  a photo sent from the phone with its words and submitted, at once or when the turn ends; built on the Mac and in the app.
- [superpowers/specs/2026-12-23-phone-push-design.md](superpowers/specs/2026-12-23-phone-push-design.md):
  a waiting question sent to the phone as a notification with its answers as buttons, and answered with the app closed.
- [superpowers/specs/2026-12-09-phone-photo-design.md](superpowers/specs/2026-12-09-phone-photo-design.md):
  a photo from the phone, kept on the Mac and typed into a Claude Code session as `@"<path>"` and a space, or pasted
  as its path past the 256 KiB Claude Code attaches from a mention, with the checks measured on Claude Code before
  the build and the size measured after it; built on the Mac and in the app.
- [superpowers/specs/2026-12-09-restore-closed-windows.md](superpowers/specs/2026-12-09-restore-closed-windows.md):
  the windows iTerm2 closed, offered once at the next start and rebuilt pane by pane with each agent resumed.
- [superpowers/specs/2026-12-10-phone-camera-loop-design.md](superpowers/specs/2026-12-10-phone-camera-loop-design.md):
  the live camera, the turn that carries a shot and the reply the phone draws over it; built on the Mac, in the mod
  and in the app.
- [superpowers/specs/2026-12-30-carplay-voice-design.md](superpowers/specs/2026-12-30-carplay-voice-design.md):
  waiting questions read out and answered by voice, in CarPlay and on the iPhone, with a key that works on a locked phone; a draft, nothing built.
- [superpowers/specs/2026-12-27-taskmaster-design.md](superpowers/specs/2026-12-27-taskmaster-design.md):
  the taskmaster, which gives a waiting question the option its agent recommended, while the owner is away or at
  once, with the replay of past questions behind its model and its threshold; built.
- [superpowers/plans/2026-11-09-api-fallback.md](superpowers/plans/2026-11-09-api-fallback.md): the step-by-step
  plan for the API fallback, which the panel dropped on 2026-12-02.
- [superpowers/plans/2026-09-18-account-autoswitch.md](superpowers/plans/2026-09-18-account-autoswitch.md): the step-by-step
  plan that built the automatic switch.
- [superpowers/plans/2026-10-07-drag-order.md](superpowers/plans/2026-10-07-drag-order.md): the step-by-step
  plan that built the drag order.
- [superpowers/plans/2026-10-08-linked-cards.md](superpowers/plans/2026-10-08-linked-cards.md): the step-by-step
  plan for linking two cards.
- [superpowers/plans/2026-10-09-partner-sessions.md](superpowers/plans/2026-10-09-partner-sessions.md): the step-by-step
  plan for partner sessions.
- [superpowers/plans/2026-10-10-remote-control.md](superpowers/plans/2026-10-10-remote-control.md): the step-by-step
  plan for keeping Remote Control across switches; on 2026-12-02 the panel
  stopped turning it back on and kept the mark.
- [superpowers/plans/2026-10-11-remote-panes.md](superpowers/plans/2026-10-11-remote-panes.md): the step-by-step
  plan for cards of agents on another machine.
- [superpowers/plans/2026-10-18-finished-marks.md](superpowers/plans/2026-10-18-finished-marks.md): the step-by-step
  plan for the finished marks.
