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
Update has restarted it. Install and uninstall match process arguments by bytes,
so another process's non-UTF-8 arguments cannot interrupt the check.
The check excludes `it2_api_wrapper`, a daemon of another `HOME`
and one of a `HOME` inside this one, and counts the daemon an Update runs the
install from. It never restarts an existing daemon; it prints that
daemon's process ID and the kill-and-launch command instead. A launch error prints
a warning without failing the install. With iTerm2 closed, the install
prints the manual start instructions.

To restart the daemon without restarting iTerm2, kill its
`venvs/3.10/bin/python` process, not the `it2_api_wrapper.sh` parent
(`pgrep -f AutoLaunch/agents_sidebar.py` matches both). After an Update has
restarted it, the daemon runs the checkout's `sidebar.py` instead of the
stub, so look for that with `pgrep -fl '/sidebar.py$'`. Nothing starts it
again by itself, so launch it:

```sh
osascript -e 'tell application "iTerm2" to launch API script named "agents_sidebar"'
```

Check that `ps` shows exactly one daemon, then reopen the panel. The kill
(`SIGTERM`) first takes the daemon's words off the tabs, waiting at most two
seconds for iTerm2. A second kill joins the stop already running, and an update whose new code cannot start ends the daemon rather than leave the old one serving.

The hook runs from a copy, not from the checkout. `install.sh` copies
`plugin/` to `~/.claude/skills/agents-sidebar`, and that copy is what Claude
Code and Codex run. An edit to the hook needs `./install.sh` again. Each
event runs the hook's scripts fresh from disk, so they are live once copied;
only a change to `hooks.json` also needs `/reload-plugins` in a running
session. `install.sh` renames in only the files whose content or mode
changed, because Claude Code reloads the hooks module, `hooks/link.tsx`,
when that module or a file it imports changes, or when a new folder takes the old one's place.
A reload keeps the registered tools but clears the module's state until
`session.start` runs again, so `link.tsx` knows its four tools by their
fixed names, reads the partner link when a partner tool call comes before
its first tick, and answers a call that arrives before then.

The daemon binds `127.0.0.1` and checks a token of 24 random bytes on every
request, including the event stream. It also refuses, with a 403, a request whose `Host` is not `127.0.0.1:<port>`, so a page that reaches the port under another name, as DNS rebinding does, gets nothing. The panel itself reads the live frames
over a WebSocket at `/live`, with the same token, because WebKit allows six
HTTP connections to a host and a stream held open in every window's panel
would leave a sixth window none for its requests.
The panel can ask six things about a
session: focus, send, prompt, close, resume and answer. Alerts are not among
them: the daemon decides sounds, banners and the focus move from its own
reading (`alerts.py`), so a page that fell behind cannot replay old ones.

`send` types raw keys. `prompt` types the agent's next input, and the daemon
refuses it, with a 409 and the reason, while the session waits on you, after
its agent has exited, for a pane listed under SESSIONS (a plain shell, where an
agent that quit cleanly leaves its pane), or while another program is in front of the agent: the
agent's process group is not its terminal's foreground process group, and the
reason names that group's leader ("nvim is in front"). Membership is the test,
not leadership: under a `cs` wrapper bash leads the group, and for Codex its
node launcher does. Both come off the rebuild's one process listing. For a row
with no agent pid, such as a Codex that has published nothing yet, the daemon
asks only whether it waits or has exited.

The server also takes `POST /accounts` (switch, add, rename, read), `/update`,
`/statusline`, `/tab-status` (takes iTerm2's `cc-status` hook out of Claude Code's settings), `/context`, `/link`, `/untie`, `/github` (opens the repository
or releases page the daemon builds), `/rebuild` (registers the panel again under a fresh URL, so iTerm2 builds its web view anew in every window: the reload button's right-click menu), `/stop-port` (`SIGTERM` to the holder of a port a card showed in the daemon's last reading, once a fresh `lsof` and `ps` show the same process still holds it), `/open-port` (opens `http://localhost:<port>` for a port a card showed in that reading) and `/page-error`. No endpoint runs arbitrary code.
Every effect of a POST route runs through `Sidebar._effect`, right before it happens, and a malformed body still gets its 400 first. `/accounts` (a switch, a read), `/update` and `/github` wait before their write, so they read the admission again right before it, and `/stop-port` right before the signal. A phone that loses its admission with its request in flight has the effect dropped. Another phone's Forget gets the request 503 `phone access changed`; a Forget of its own pairing or a suspension cancels its connection, so it gets no answer. A worker thread already past its last check finishes. An update that installed restarts the daemon whether or not the phone that asked is still admitted, and `POST /uninstall` is refused to a phone.
`GET /phone` answers the Settings row's object, and `POST /phone/pair`, `/phone/allow`, `/phone/deny`, `/phone/forget` and `/phone/reset` change it; `POST /phone/tailscale` opens `tailscale_cli.DOWNLOAD_URL` with `open`, a fixed address the body never names. `POST /phone/networks/on` and `/phone/networks/off` take `{"hardware", "router"}`, the router's hardware and IP address as the row showed them, and change `phone_networks` in the settings file; the daemon writes it, after the gateway answers Turn on with 200 only while that pair is still the network it reads (409 otherwise), and then posts `/switch` so the gateway reads it at once. Turn off of a pair not in the list is 409; Turn off writes the file alone, so it works with the gateway down. Each read-change-write of the settings file holds `sidebar.SETTINGS_LOCK`, which `save_settings` takes too, so a save never undoes a Turn off. While the gateway cannot read `phone_networks` in the file, Turn on and Turn off are 409 and a save of another setting writes it back as stored, so the row keeps saying so until the owner fixes it. All of them are refused to a phone, and so is a `POST /settings` that names `phone_access` or `phone_networks`; the Mac's own `POST /settings` naming `phone_networks` is 400.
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
and prints a quoted command to delete it.

Settings offers the same uninstall behind an inline confirmation. Its page
state moves from idle to confirmation, submission and acceptance. The confirmation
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

## Phone access wiring

`PhoneRuntime` in `phone_runtime.py`, in the phone gateway's process, owns phone access's lifetime. It reads `phone_access` from the settings file at its start, at each `POST /switch` and at each `GET /hello` on `gateway.sock`. A `POST /settings` from the Mac that names `phone_access` saves it, sets the daemon's own flag, which every lease's admission reads, and posts `/switch` from a thread of its own, so the answer waits on nothing; the daemon says `/hello` once when its link starts. The setting never passes through a rebuild. The gateway takes the records lock at its start and holds it until its stop; under it, at once and whatever the setting and Tailscale say, it replaces a records file of an earlier format with an empty one and logs the file and the format it held. On opens the identity, opens the records and builds `PhoneAccess` whatever Tailscale says, then starts the address watch. Every 10 s, or at once after a `/switch` or `/hello`, the watch reads the local network (`phone_network.read_local_network`) and the turned-on networks from `phone_networks` in the settings file; every 30 s it also reads the shared `TailnetReader` for this Mac's tailnet IPv4 address. It passes each reading through `phone_watch.step` and performs the actions it returns: `Open` when nothing listens yet, `Listen` when the addresses change while some listen, `Close` when the set is empty. A reading's address set (`Reading.addresses()` in `phone_watch.py`) is this Mac's local IPv4 address while the owner has its network turned on, and the tailnet address while Tailscale runs. `PhonePorts.listen` takes the whole set: one `_Listener` per address, each with a server of its own for the panel port and, while a window is open, for the pairing port, at the same port numbers on every address. An address that leaves closes its servers and ends the connections made at it, those still closing included; one that joins binds; the rest keep running, and so do the forwards and leases a phone started, which belong to its pairing, not to a connection. A refused bind at one address leaves the others; `PhoneRuntime` keeps it in `_refusals`, logs it once, and puts back in the watch only the addresses that bound, so the next reading binds the missing one again. With nothing bound, the runtime stops `PhonePorts` and the row holds `port_held` or `bind_failed` for the first refused address, local before tailnet; with no address to bind at all, it holds `no_address`, and the network part says why for each. A window's pairing port binds at every listening address; once the gateway has tried every bind and none holds at an address that listens, as when the last address that had it goes, `PhonePorts._end_window_bound_nowhere` closes a window no device has used and keeps the refusal for the row's `ended`, and leaves one holding a request to its deadline. The QR (version 2, `phone_qr.pairing_string`) carries every address whose pairing port holds for the window: the local one as `l` with this Mac's `.local` hostname as `h` (`phone_network.read_local_hostname`, LocalHostName under `Setup:/Network/HostNames` through scutil, read at each draw and at each reading while the window's QR carries a local address, in a daemon thread of its own as the local network is, one at a time, a read that has not ended a second past its 2 s reading as none), and the tailnet one as `t`; then the ports `p` and `q`, the key hash `k` and the code `c`. When the gateway cannot read the hostname, it draws no QR, the row's `qr.unmade` says why and the log says it once; the next reading draws a QR left unmade again, a QR already drawn for the same addresses stays when a later read fails, and a hostname that reads differently draws it again with the same code. The runtime draws it once the binds under way end and again whenever those addresses change, a pairing bind landing at a joining address included (`PhonePorts.on_pairing_bound`); the QR drawn before stays while every address on it still has its pairing port, until the runtime draws the new one or a failed hostname read leaves it unmade, a draw that keeps the QR drawn before checks the addresses again, so the runtime draws at once a pairing bind that lands while it reads the hostname, and the log says when `on_pairing_bound` raises while the binds go on. The row's `network` object carries the local network read or why there is none, the tailnet address read, `tailnet_cause` (why the tailnet gave none, `tailscale_missing`, `tailscale_unreachable` with the reader's words taken in the same read, or `no_ipv4`), `tailnet_held` (null, or while the address is one kept through a read Tailscale did not answer, `since`, the epoch second of the good read that gave it, and `reason`, the unanswered read's words), `listening` (the local and tailnet addresses whose panel bind has finished and holds, never one still binding), `refused` (each refused bind, panel or pairing port, with its address, port and the OS's words, or null for a port held), the turned-on networks, and `networks_unread`, why the gateway could not read `phone_networks`; the page draws the ways in as lines, this network's with its state and Turn on or Turn off, then Tailscale's with the address that listens (Suspended beside a bound address while the row is suspended), followed while the answer carries `tailnet_held` by "Tailscale did not answer, address read … ago" with the read's words, in the warning colour and with the row's one-second clock running for the age, or its `tailnet_cause`, and names each refused bind its status does not already name under the address it concerns. A tailnet read that gives no answer (`tailscale_cli.NoAnswer`: the command did not end within its 5 s, or did not run) is not a failed read: `TailnetReader` keeps the last good address and reports the hold (`held()`), `PhoneRuntime._read_tailnet` passes it on as `phone_watch.HeldRead`, whose address `Reading.addresses()` takes as a good read's, so `step` decides nothing and the listeners and their connections stay. The third unanswered read in a row (`phone_tailnet.UNANSWERED_READS`) gives the address up and reads as `tailscale_unreachable`; with the 30 s between reads and the 5 s a read may take, that is about 75 s after the first slow read began. Any read that answers ends the hold and starts the count again: a good one with its own address, so a changed address moves the listeners, and an answer with no address (a backend not running, no IPv4, a failed exit, output that is no JSON object) at once. A hold never opens a listener: at each reading, `PhoneRuntime._read` reads a hold as `tailscale_unreachable` unless the watch has the held address bound, which covers a watch just started, a Tailscale that went missing meanwhile, a refused bind and listeners that a reading that raised closed. A failed or stopped tailnet read takes only the tailnet address away: `Listen` unbinds it and ends its connections while a local address keeps listening and the row stays ready; with no address left, `Close` stops `PhonePorts`, a window no device has used closes with it (`PhoneAccess.close_unused_window`), and the `PhoneAccess` stays, so nothing suspends, the row lists the paired phones and a request waiting on Allow or Deny, a Forget's write goes on retrying, and the row names the failure. Each reading tries again to open records the On could not open, with any replacement of an earlier format that did not land at the start, and nothing binds until they open; each `Open` builds `PhonePorts` on the `PhoneAccess`. The `Open` that follows the owner's turn on (`/switch`) or a Reset opens the first pairing window when the records hold no phone; the setting read at the start or at a `/hello` opens none. A refused bind or a failed watch action ends only the `PhonePorts`, and Off, a Reset and the stop end both; both are one-way, so the next `Open` builds new ones. Turn on reads the local network afresh in `POST /phone/networks/on`, a route `gateway.sock` awaits, and refuses with 409 while the watch is not running; a refusal puts its read on the row at once and wakes the watch, and a read that found no network answers why. `PhoneRuntime._read_local` reads the local network in a daemon thread of its own, so the gateway's stop never waits for a read under way; one read runs at a time, and one that has not ended a second past its 2 s reads as no local network, naming that. A read that raises on the status's shape is a failed read like any other. An unspecified (`0.0.0.0`) or multicast tailnet or local address counts as no address, and the read names why. A local network read that raises reads as no local network, naming the error, so only the local address's ports close. Any other reading that raises (`PhoneRuntime._read`: the tailnet read or the networks turned on) gives no address: every listener closes, the `PhoneAccess` stays, the row reads `checking` with the error as its `reason` unless it reads `records_unreadable`, which no reading changes, the log says it once until a reading lands, and the next tick reads again, the tailnet included, since a tailnet read that raised leaves none to reuse. A failed step or action is logged and the next tick runs, and an `Open` or `Listen` that left nothing bound starts the next reading from an empty watch, which opens and binds again. `_tear_down` runs each part's stop whether or not the one before it raised; a failure leaves the row suspended, stopping, and Off keeps the lock on every path. A Forget whose write had not landed when its `PhoneAccess` ended is kept in `PhoneRuntime._forgotten`, and the next build of a `PhoneAccess` drops it from the records. Reset suspends the `PhoneAccess` for `resetting`, which expires an Allow mid-write, forgets every pairing (or, with none built, writes the records empty itself), waits until a write lands, and only then calls `phone_identity.make_identity`; it stops the watch and closes every address's ports before it waits on the records, and a Reset that raises before its tear-down starts the watch again; `open_identity` makes a key only when the folder does not exist. One mutex orders Off, Reset and each tick's actions. While the local address listens, `PhonePorts.listen` also registers this Mac's Bonjour record there (`phone_bonjour.Advertisement`): `_agents-sidebar._tcp` at the panel port, named for the key hash in unpadded base64url (`phone_bonjour.instance_name`), through `DNSServiceRegister` in libSystem by `ctypes`, on the interface index `if_nametoindex` gives for the turned-on network's interface; the gateway refuses an index of 0, which would advertise on every interface. The call runs in a daemon thread; the loop reads the reference's socket (`DNSServiceRefSockFD`) with `add_reader` and runs `DNSServiceProcessResult` only once that socket turns readable; the reply callback lives as long as its reference, and the gateway deallocates the reference once, with its listener (`PhonePorts._shut`) or when `PhonePorts._advertise` withdraws it, so the record goes on Turn off, Off, a move, a failed read and Reset. Every reading of the watch, every 10 s, calls `PhonePorts.advertise`, which registers a refused record again, the row showing that refusal until the retry ends otherwise so a refusal that lasts pushes no revision (the listener holds the new record before it starts, so one refused at once, with no index or a start that raised, never leaves the row with none), and withdraws a record on another interface than the reading's and registers it on the new one. A refusal at the call, in the reply or after a first success, a reply without `kDNSServiceFlagsAdd`, which takes the name back, a `DNSServiceRefSockFD` of -1, whose replies nothing could read, a socket lookup that raises or a descriptor `add_reader` rejects, each of which leaves the reference deallocated once, and a start that raises (`Advertisement.start`, the exception as the cause, every port left bound) end the record until that reading, logs `Bonjour could not register on <interface>: <cause>` only when the cause differs from the last one logged for that address (`phone_bonjour.SaidRefusal`, one per address in `PhonePorts._said_refusals`), which a registration that succeeds there clears, so the same refusal after it logs again, and puts `{"state": "refused", "cause"}` under the row's `network.bonjour`; a rename logs both names and sets `renamed`, which the page names. The tests stand mDNS in (`tests/bonjour_standin.py`), except `tests/test_phone_bonjour.py`, which registers on the LocalOnly interface and browses it, a killed process's record included. Each phone `/live` starts with `PhoneRuntime._live_addresses`, which reads nothing itself: the addresses the last reading wants, sent only whole, when every one of them listens (`_listening`), with the local one beside the hostname read last. The watch starts a hostname read at each reading that finds a local network, a QR draw at the same reading sharing the read under way, and never waits on it, so a hung `scutil` holds neither a reading nor a stream; every read, a draw's included, keeps its result for the next `/live`. While an address is still binding or the OS refused its bind, and while no read has given the hostname, the stream carries no addresses, since the app keeps `l` and `h` together and saves the set in place of its own: a partial one would erase what it saved. It logs a failed hostname read once, until an addresses event goes again. The app (`phone-app/Sources/PhonePairing/MacDial.swift`) dials the saved addresses and the hostname together, the first ready with the Mac's key winning and the others cancelled and closed; a pairing poll dials its proven candidate alone first and the rest together only once it ended. The panel's look (`MacDial.panel`) also browses for the Mac's Bonjour instances (`BonjourInstance`: the key hash alone or followed by ` (n)` from 2), dials the bare hash whenever the browse finds it and at most 3 suffixed names, the lowest number first within one batch of names and in arrival order across batches, and stops the browse once it has dialled both. It counts an instance that reaches ready at no IPv4 address or at another port than the panel's (`MacDialConnection.resolved`) as a failed dial, a browse that threw `MacDialPolicyRefused` as one more candidate refused by policy, whatever it found first, and one that fails otherwise or accepts none within its window (30 s while the look dials a local candidate with the Local Network prompt unanswered, else 5 s, so a tailnet-only look ends in 5 s) as one more failed candidate; a pairing exchange never browses. `MacBrowser` in `MacConnection.swift` is the `NWBrowser`, and throws `MacDialPolicyRefused` for `kDNSServiceErr_PolicyDenied`: at once when the browser fails so, and when it waits so only once the owner has answered the Local Network prompt. Two denials still read as Mac not found, not Local Network denied, until the iPhone check (§5, item 11 of the spec): a tailnet-only pairing, where no local dial ever records the prompt answered, and a browser already waiting so when a dial records the answer, since its state handler runs only on a change; the app probes and streams a look won at an instance at the IPv4 address its connection resolved to. `PanelEvent` decodes the addresses event, refusing a field given twice, a second data line, and an unspecified, multicast or broadcast address; `PanelAddressLearning` keeps what a run dials and saves, only from a `/live` that passed the key pin. `PanelLoop` runs the panel's looks and its card (`MacReachCard`), `PanelShown` holds what the panel shows and what a reading that the Mac no longer accepts this device clears, `MacDialWaiting` decides a `.waiting` dial, and `PanelPause` the waits Retry ends. `MacFailureReadings.swift` decides what a failed connection (`MacConnectionError`) means: how a look ends, what a probe and a pairing poll observed, and whether a pairing request goes again. No package test reaches what stays in `phone-app/App/`: `MacConnection`'s Network.framework handling (which `.waiting` and failure it reads, a cancellation that comes once the connection is ready, which leaves it usable, and the address and port a Bonjour instance resolved to); `MacBrowser`'s `NWBrowser` and how it reads a Local Network refusal; `PanelSession`'s timers, the 10 s with no current frame and the 30 s with no reply, its wiring of the loop to SwiftUI, and the dial `send` hands `PanelSending.send`, which the Simulator end-to-end run reaches (see Tests); and `PairingFlow`'s phases, its screens and its keychain and `UserDefaults` storage.

The app's panel actions live in `phone-app/App/` too. `PanelTray.swift` draws a card's tray: the question's answers or a reply field, then the tiles `PanelTileAction.offered` takes from page.html's card menu, its drag and its housekeeping commands (Review and Untie for a partnered card and Link to… where `PanelCardLinks` finds cards it can link to), the destructive ones (`/clear`, Close) as `PanelHoldTile`, which sends after a 1 s hold and offers VoiceOver and Switch Control an action named `Confirm: <hint>` in its place, then each listening port with Open and a held Stop. `PanelContextBreakdown.swift` reads and draws a Context read under the tiles. On iPhone the tray is a sheet; on iPad it replaces the card in the detail pane, since the list beside it already shows the card. `PanelSettingsSheet.swift` is the settings sheet: the foot's offers (a held Update, the statusline bridge and the tab status hand-over), page.html's settings rows but Mobile access, a pinned preview card drawn from the values the sheet holds, links to `PanelHistory.swift` (History's rows, each reopened on the Mac) and `PanelActivity.swift` (the last seven days), and the panel's own setup (Rebuild and the two GitHub pages). `PanelAccountActions.swift` adds the account strip's Switch, Rename, Add and Read to Limits. `PanelActions.swift` sends every request through `PanelSession.send`, keeps it running past the sheet that started it, and words its `PanelResult` as a toast with `PanelOutcome.of`, in page.html's words for a refusal; it keeps a resend for a request that never reached the Mac, which the toast's Retry calls, except for an action a hold sent (`heldToConfirm`), whose toast offers no Retry and says to hold its tile again. An accepted toast goes after 4 s and any other after 12 s, or after a minute on the Simulator when the launch environment sets `TOASTS_STAY`, as `PanelActionUITests` does; a sheet draws the toasts over itself, and the panel beneath draws none while a sheet is up.

The terminal view lives there as well. `PanelTileAction.offered` adds **Open terminal** for a row whose `tmux_pane` the decoder read (`PanelPane`: `%` and 1 to 10 digits; the app sets aside a row with any other value), and `PanelTray` presents `TerminalScreen` over the tray; a row without one shows "No terminal: …" under its tiles. `TerminalSession` sends `POST /term` through `PanelSession.openTerminal`, which dials as `send` does and keeps the candidate that answered, then dials the socket at that candidate (`PanelSession.terminalConnection`), since a terminal id opens only at the gateway that made it. The app speaks the socket's WebSocket itself, over `MacConnection.bytes()` and `write`, not through `NWProtocolWebSocket`, so it can read the body of a refused upgrade: `TerminalConversation` in `phone-app/Sources/PhonePairing/` builds the upgrade, takes a 101 only when its `Sec-WebSocket-Accept` matches the key, `Upgrade` says `websocket`, `Connection` says `Upgrade` and it turns on no extension, masks every frame, answers pings, echoes a close, sends `{"resize": [cols, rows]}` inside 20 by 5 to 500 by 200 on open and on each change, splits typing into frames of at most 64 KiB, and closes with 1002 on a frame the socket never carries. `TerminalOpening` builds `POST /term` and reads its answer, `TerminalEnd` holds every end with the line the view shows (the spec's list beside decision 6), `TerminalKey` each key-bar key's bytes and `TerminalComposer` the composer's. SwiftTerm 1.99.5 draws the pane (`TerminalPane`), with Metal unless `TerminalSession.drawsWithMetal` is false, which draws it with Core Graphics; the key bar and the composer replace SwiftTerm's own accessory row. SwiftTerm is a package dependency of the Xcode project alone, pinned exactly with its `Package.resolved` committed, never of `Package.swift`, so `swift test` does not build it; its package graph carries a build plugin, so a command-line `xcodebuild` needs `-skipPackagePluginValidation`. Leaving the view or the app's foreground sends the close (1000) and only then ends the connection. `TerminalRuns` keeps each open's conversation with its own connection: the task that reads a connection changes only its own run, so a close or an end that arrives late from a terminal the owner left reaches neither the terminal opened again nor a socket the app is still dialling.

`GET /phone` and the page's pairing routes reach `PhoneRuntime` through the daemon's `GatewayProxy`, from a worker thread; with no gateway to ask, the daemon answers the row itself, as `gateway_unreachable`, `gateway_mismatch` or `link_held`. A frame carries only `phone_rev`, because frames also reach paired phones and the pairing code must not. The daemon owns that number and bumps it whenever the gateway's presence connects, speaks or ends; a change mid-rebuild pushes the last complete frame with only its `phone_rev` changed, and a stream opened mid-rebuild starts with that frame too. `PhoneAccess.on_change` runs after anything the row shows may have moved; the runtime compares the row it would answer with the last one and bumps its own revision only if they differ, which presence then tells the daemon. `verified` is true once a pairing has made an authenticated request in this run, or when its record's `last_seen` is past its `created`; a pairing's first request of the run writes its `last_seen` at once, later ones at most once a day. The runtime draws the QR off the loop when a window opens, when the set of addresses whose pairing port holds changes, and at a reading of the watch while the QR stays unmade or carries a local address, whose hostname that reading reads again; it draws nothing at any other check. The row holds a window back until the runtime draws its first QR, and holds back a QR carrying an address whose pairing port went until the runtime draws the next one. A phone lost mid-answer or mid-stream, whichever `OSError` shows it, ends only that answer, or that live stream and its lease; the work an answer dispatched runs on. The gateway's stop at SIGTERM suspends phone access, closes every address's ports while it tries the records writes queued so far, and lets the lock go, within 2 s; the daemon's stop waits on nothing of phone access.

Every frame from the first rebuild on carries `card_settings`, the nine settings that change what a session card shows (`context_threshold`, `show_branch`, `show_model`, `show_task`, `show_task_activity`, `show_task_age`, `show_task_bar`, `show_agents`, `finished_wash`), named one by one in `CARD_SETTINGS` so no other setting reaches a phone this way. The app's `PanelEvent` decodes them with every key required, together with what a card reads from fields the frame already had: each row's `state` (one of `working`, `blocked`, `idle`, `unknown`, `exited`; the app refuses any other value), `question` (a gate with its `tool`, or a choice with its `options`), `subagents`, `unseen`, `working_since` and the task's `reported_at`; the top-level `accounts` (each with `needs_login`, `outcome` and `fetched_at`, which decide whether an account has room and how old its figures are), `codex` (its `windows` and the `reserve` it draws on) and `terminal_background` (`#rrggbb`). The frame before the first rebuild has none of the top-level ones, so each is optional, and the phone works out ages from these epochs, so nothing in the frame changes with the clock. Each number must fall in its range, since a finite number past 2^63 crashes the app at the first conversion to a whole number: a time from 1970 to 2100 in epoch seconds, a task estimate or the `context_threshold` setting from 0 to 100, and a limit window's use or pace from 0 to 1000. A context figure is any number from 0 up, as the Mac prints it, and the app's words for it hold it below 10^15. A Claude row's `model` from its statusline reaches the frame only as text: `parse_status` drops a `display_name` of any other type. The app lists a row it cannot read, such as one with a value of the wrong type or out of range, or a `state` outside that list, apart with its label (its session id when the label does not read) and the field it failed on, and the rest of the frame stays live; an unreadable teammate (depth 1) whose `state` reads `blocked` still puts its lead under Needs you, and an unreadable lead (depth 0) whose `state` reads `blocked` is a card of its own under Needs you, with its teammates under it. The app leaves out a `card_settings`, `accounts`, `codex` or `terminal_background` it cannot read and names it the same way, while the sessions stay live; the app refuses a frame whole only when the frame's own shape is wrong, at the root, `groups`, or a group's `name` or `rows`. A question a hook filed reaches the frame only when it holds the shape the panel reads (`question_shape` with `local=True`); a question asked with no options keeps its text with an empty `options`. A task note's `title` and `activity` reach the frame only as text and its `ts` only as a number, never as a JSON `true`; anything else is `null`, and a card shows a note without a title. `tests/test_rebuild.py` keeps `phone-app/Tests/Fixtures/daemon-frame.json` equal to the frame a rebuild sends from its fixtures, and the Swift decoder's test reads that file and checks every field it decodes, so a change on either side fails a test; `WRITE_PHONE_FRAME=1` writes it afresh. The fixture holds a Claude at a permission gate with a running and a finished subagent; a Claude asking a choice question, whose task note has no title, with a working teammate at depth 1 that carries `working_since`; a Codex row that finished while unseen, with its task, model, context, branch and `provider`; a shell row; three accounts (one whose plan has no 5-hour window, one logged out with `needs_login` whose reading failed); Codex's 5-hour and weekly windows and the `reserve` it draws on; and a `terminal_background`. It holds no unreadable value; inline frames in the Swift tests cover those.

The app sends the panel's requests through `PanelRequest` in `phone-app/Sources/PhonePairing/PanelRequest.swift`, one function per request `page.html` sends that the authorization matrix lets a device send (`phone.ROUTES`), and nothing else builds one: no function builds `POST /uninstall`, and `PanelSetting` (`PanelSetting.swift`) has no case for `phone_access` or `phone_networks`, so the app cannot build a save naming either. Nor can the app build a request the daemon refuses or takes as a no-op: a session id and a prompt are never empty and a listener has a pid above 1 and a port from 1 to 65535, which the daemon refuses otherwise (400); an option's number starts at 1 and ticks hold at least one option, since the daemon types nothing for either otherwise; and a save names at least one setting, each once, since the daemon saves nothing for a save of nothing. Only a failable init makes each (`PanelRequestParts.swift`, `PanelListener`). Each body is the page's own JSON: the keys `JSON.stringify` writes for the same action, a key the page leaves undefined left out, keys sorted, numbers in their shortest form; a `POST` carries `Content-Type: application/json`. An answer to a question is a lone question's option, the option of a set's question at its index, the ticks of a multi-select question as a set, or a set's Submit, which carries only its one option. A save clamps a number outside its range to the nearer end, as the daemon's `_clean` does. The app builds a reopen only from a `PanelPastRow` that a reading of `GET /past` made, since the daemon reopens only a row of its last reading, and `GET /activity` asks for seven days, as the page does. Each request carries how long its reply may take once its connection is ready (`PanelReplyLimit`): 12 s for a route the daemon answers on its loop, 120 s for one it answers from a worker thread, 300 s for the activity report, a worker route whose cold read of seven days of logs has taken longer than 120 s, and 930 s for an update, 30 s past the gateway's own 900 s bound on a forwarded request, so the app reads the gateway's 504 that the panel did not answer rather than giving up as it arrives; the spec gives the panel port no limit of its own, so these are the app's. The Python test writes the routes the daemon answers from a worker thread (the tuple in `Server.answer`) and the gateway's bound to `panel-reply-limits.json`, and the Swift tests check that each of those routes waits at least 120 s, every other one 12 s, and an update longer than the bound. `PanelRequest.read` turns the reply into a `PanelResult` (`PanelResult.swift`): the typed answer, a `PanelRefusal` for each refusal the gateway or the daemon gives by its status and words, the generic 400, 409 and 500 with the daemon's reason, `notSent` when nothing happened (no candidate answered with the Mac's key, or the gateway found the panel not running), `noAnswer` when it may have happened (no reply in time, a connection that closed or failed, or the gateway saying the panel stopped answering or did not answer), and `unexpected` for a reply the app cannot read. A reply is JSON by its media type, whatever parameters follow it. The app reads each answer and refusal by the keys it needs, as the page reads them, and ignores a key the Mac adds to one. A settings answer must carry at least one setting a device may save, or it reads as unexpected; it keeps every setting it can read and names in `unread` the ones it cannot, such as a choice a later Mac added, and the ones the Mac's version does not have, so an app and a Mac of different versions still read each other's sheet. `PanelSession.send` dials as the panel's look does, with the identity `/live` uses, and hands the exchange to `PanelSending.send` (`PanelSending.swift`), where a reply counts toward the 30 s with no reply only while the run that sent it goes on (`PanelRuns`), so one landing after a lock or the background changes nothing. `tests/test_phone_panel_requests.py` binds the two sides. `PanelRequestFixtureTests.swift` writes each request's bytes to `phone-app/Tests/Fixtures/panel-requests/` and the settings a device may save, with their types, ranges and choices, to `panel-settings.json` (`WRITE_PANEL_REQUESTS=1 swift test` writes them afresh, else the test compares). The Python test reads each body's keys, and each value the page writes as a literal, from the function in `page.html` that sends it (`tests/page_source.py`), finds each action's verb at a call site of `act`, has `sidebar.answer_keys` type each answer fixture against a question standing on its card and checks the exact keys, checks the fixtures against every route but `/live`, every verb in `VERBS` and every op in `ACCOUNT_OPS`, checks the panel port admits each request, routes it through the daemon's real route handling, with History read by `past.rows` from transcripts the test writes and the read and rename account ops answered by `AccountMeters` on a store the test writes (a Keychain or network call fails the test), and writes the daemon's answer, as the gateway's own `_reply` relays it, to `panel-answers/`, and every refusal a request of the app can meet, from the gateway's handlers and the daemon's, to `panel-refusals.json` (`WRITE_PANEL_ANSWERS=1` writes them afresh, else the test compares). The Swift tests read each answer and refusal through `read` and check the typed result. A key renamed, or a value retyped, on the page, in an answer a route builds, in a History row, in a read or rename answer, or in a refusal fails a test on one side. The add and switch answers, which reach the Keychain, are rename's, and the other effects answer with stand-ins (a context breakdown, a link, a count of removed hooks), so a change made only inside one of those fails no test.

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
at the previous signed release and run it under a spare `HOME`; `install.sh`
writes only there, and the clone's `VERSION` moves to the newest release:

```sh
git clone -q https://github.com/hex/iterm-agents-sidebar.git /tmp/clone
git -C /tmp/clone reset -q --hard v<previous>
HOME=/tmp/fakehome python3 -c 'import sys; sys.path.insert(0, "/tmp/clone"); import update
print(update.take("/tmp/clone", "<newest>"))'
```

A checkout with no `origin`, this one included, is offered nothing, and
Update there refuses with `no release is on offer`: it tests the failure
path only. `./release.sh "summary" [notes.md]` bumps it, runs the tests
on main and again on the public tree, pushes one squashed commit to the
mirror, and makes a GitHub release page with the summary, the notes file's
Markdown when one is given, and a compare link to the release before. The
summary and the page, exactly as `gh` gets it, go through the same check as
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
fails the run on an email address at any domain, in any case. The part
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

## Phone builds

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
scheme `AgentsSidebar` and the `Package.resolved` under its
`project.xcworkspace`. After its clone it runs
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
- `http_wire.py`: one HTTP request read off a stream within its size and time caps, the status line, and the event stream's and WebSocket's framing;
  standard library only and imports nothing from the repo, so any process that speaks HTTP can share it.
- `page.html`: the panel itself, one page with its own script and styles.
- `accounts.py`: account usage meters, switching and the Keychain logins.
- `codex.py`: Codex rate limits, read from Codex's own session logs, and a linked
  Codex session's reply, read from its rollout.
- `omp.py`: what an omp session says about itself, read from its own files.
- `context_usage.py`: a Claude session's `/context`, read from a fork of it.
- `past.py`: the rows of the History fold's Sessions tab, read from Claude Code's transcripts.
- `ports.py`: the ports on each agent's card: `lsof`'s listening TCP sockets, each under the card whose agent's process tree holds it, or whose agent its environment's `CLAUDE_PID` names, with the language its process runs, read off the kernel's name for it.
- `statusline.py`: puts the statusline bridge into Claude Code's settings, takes iTerm2's `cc-status` hook out,
  and takes out an `apiKeyHelper` the panel once put in, that key alone, for install and uninstall.
- `tabstatus.py`: the status under each agent's tab title, written through iTerm2's `set_session_status` and
  taken back when the session exits or goes unreported, the setting goes off or the daemon stops.
- `tabcolour.py`: each card's tab in its cs session colour, mixed over the pane's own backgrounds, written
  through the session's own profile, put back when it no longer applies, and known by its colours after a restart.
- `tabunderline.py`: at the daemon's start, puts back iTerm2's line under the selected tab through `defaults`
  where `tab-underline.json` says the panel set it to 0, unless the user changed it since, and removes the record.
- `update.py`: checks the mirror for a newer release and takes it.
- `links.py`: links between two cards, the one-shot hand-off, through each session's links folder.
- `partners.py`: partner sessions: the record, each end's `partner.json`, and the tasks between them.
- `remote.py`: Remote Control on each Claude card, from its state file.
- `schedules.py`: when a scheduled prompt's cron expression next runs, and the words its row says that in.
- `marks.py`: the word Done as iTerm2's badge in the pane of a session that finished unseen, written through the session's own profile and restored when the pane is seen.
- `activity.py`: the activity report, per day, project and provider, from Claude Code's transcripts and Codex's rollouts, and each checkout's commits from local git.
- `phone.py`: phone admission: the pinned certificate's hash, whatever address a request comes from, each port's route list, and the certificate and label a pairing request carries.
- `phone_tailnet.py`: the phone ports' shared tailnet read of this Mac's IPv4 address, its five-second limit, the hold of the last good address through up to two reads in a row that give no answer, and the reason an address is unavailable, which the row's network part names as `tailnet_cause`.
- `phone_qr.py`: the pairing string the app scans, the address fields it shares with the first message of a phone's `/live` (`address_fields`), and its QR image drawn by CoreImage through `osascript`.
- `phone_watch.py`: from each reading of the tailnet and the local network, the addresses phone access listens on and what it must do: open the listeners, move them to a changed set of addresses, or close them.
- `phone_network.py`: the local network of this Mac's Wi-Fi or Ethernet, read from configd through `scutil` as argv with its commands on stdin, within 2 s in all (`phone_network.READ_SECONDS`): the services' IPv4 state, and `scutil --nwi` for the order when two qualify, so a VPN holding the default route does not hide it; the router's IP and hardware address from the service's network signature, and this Mac's IPv4 address in its subnet, or why there is none. It runs no `arp`, which printed an empty table to a process started from Python on one Mac; and the `phone_networks` entries and the Turn on and Turn off body. Standard library only, so both processes share it.
- `phone_terminal.py`: a terminal on a tmux pane, in a PTY owned by the pairing that opened it: the tmux the gateway runs (`TMUX_PATHS`, the daemon's order), the attach as argv at the socket of the pane's server (`-S`, from the row), never starting a server (`-N`), without `TMUX` and `TMUX_PANE`, the end that removes the phone's own session by name (`kill-session -t =phone-…`) beside its client's, an end or a cancellation during the client's start included, at most 4 per pairing, 30 s to attach, sizes from 20 by 5 to 500 by 200, and the look for the pane every second (`PANE_CHECK_SECONDS`), since the client shows the pane's window and stays when the pane closes beside another.
- `phone_identity.py`: this Mac's phone identity: its private key and certificate, their file modes, the public-key pin, and Reset's new pair.
- `tailscale_cli.py`: one read of `tailscale status --json`, with the daemon's environment kept, failures reported from the output and a read with no answer (a timeout, a command that could not run) told apart from an answer that holds no status, and Tailscale's download page opened in the browser.
- `phone_link.py`: the link between the daemon and the phone gateway: its 0700 folder and the socket and lock paths in it, the protocol number, the peer's user id and each binder's lock. Standard library only, so both processes can share it.
- `phone_gateway.py`: the phone gateway process and its end of the link: a lease on `daemon.sock` per forwarded phone request and per `/live`, held under the phone's pairing; the presence connection and its reconnects; `gateway.sock`, where the daemon asks for `/hello`, `/switch` and the page's phone routes, and where a phone route whose asker has already closed its end is skipped and logged, never carried out late; the daemon's reply head, refused when it holds a bare CR or LF or a status outside 200-599 or without a standard phrase; and the process itself, run as `python3.12 -E -s phone_gateway.py`, which stops within 2 s of SIGTERM. Started from a copy `install.sh` made, it writes that copy's name to `gateway/.running` once it holds `gateway.lock`, and stops, with status 0, once `gateway/current` leads to another copy, checked after each `/hello` it answers and before each presence connection; launchd starts it again on that copy. It never imports `sidebar`.
- `phone_bonjour.py`: this Mac's Bonjour record on a turned-on network's interface, through `DNSServiceRegister` in libSystem by `ctypes`, with its socket read on the gateway's loop, and the reading the row shows: registered, refused with its cause, or renamed.
- `phone_ports.py`: the gateway's two TLS ports on each address phone access listens on, one listener per address: at most 16 connections not yet admitted per address across both ports (`PHONE_PENDING_LIMIT`), at most 4 of them per source address (`PHONE_SOURCE_LIMIT`), a pairing request holding its slot until the gateway has read its body; each connection's handshake and admission, pairing and its polls, and every panel request and `/live` stream forwarded to the daemon on a lease. A forwarded request runs as a task of its own under the phone's pairing, so its lease lasts until the daemon's work for it ends or a revocation ends it, and a phone that hangs up or its address going ends neither; a phone has at most 8 in flight, and a ninth is answered 503. The phone's WebSocket ends here, so the gateway answers its pings and its close itself, and writes the stream's first message itself, ahead of the daemon's frames: `event: addresses` with `{"l", "h", "t"}` as the QR names them, from `PhoneRuntime._live_addresses`. The gateway serves terminals itself, and they never reach the daemon: it keeps the last snapshot relayed to each phone, `POST /term` takes a pane only when that snapshot has a row whose `tmux_pane` names it (the daemon sets `tmux_pane`, as `%<n>`, only for a pane of this Mac's default tmux server, a tmux integration counting as it only when its `#{pid}` is the default server's, and `tmux_socket`, that server's socket, which the terminal attaches to; a snapshot of another shape lists no pane), and `/term/<id>/ws` carries binary messages both ways and `{"resize": [cols, rows]}` from the phone; the gateway ignores an unasked pong, pings every `TERMINAL_PING_SECONDS` (15) and closes a phone that sent nothing in a whole period with 1001 `no answer`. Each terminal runs a task held under its pairing, so Forget and a suspension end it even when its socket never opened, the task's done callback ending it when a revocation cancels the task before it first runs; the gateway checks each key and resize against phone access and that pairing as they are at that moment, so another phone's Forget leaves the socket open, as it leaves that phone's `/live`. The spec's authorization matrix lists every refusal and close.
- `phone_runtime.py`: phone access as the gateway runs it: the `phone_access` setting read from the settings file, the records lock held from start to stop, the address watch, Reset, the Settings row and its revision, and the page's phone routes as `gateway.sock` answers them.
- `phone_records.py`: the paired phones on disk: each record's certificate and hash, the records file's atomic write, and the lock that makes one daemon their owner.
- `phone_pairing.py`: pairing a phone: the window and its code, the states from pending to paired, Allow's records write, Forget, suspension and stopping, the leases each of those shuts, the writer that saves each change in order, the ports' hooks for window and pairing changes, and the check every phone effect passes before it runs.
- `agents-sidebar`: the command scripts use to list agents and wait on one;
  standard library only, and it runs on the Python 3.9 macOS ships.
- `plugin/`: the state hook (`hooks/hooks.json`, `hooks-handlers/`) and
  `statusline-bridge.sh`; `hooks-handlers/codex-task-tools.py` is the MCP
  server Codex starts for the task line's two tools, writing the note through
  `task.py`; `plugin/omp/` holds omp's extension, which runs the
  same hook with `--agent omp`, and its `bun test` cases. `hooks/link.tsx` is
  the mod for linked cards, partners and the task line's two tools, with its
  helpers `partner-text.ts`, `task-line.ts` and `task-cases.ts`, the test world
  `test-world.tsx`, and its `*.test.tsx` kit tests.
- `install.sh`, `uninstall.sh`: put everything in place, and take it out.
- `get.sh`: the one-line installer.
- `codex-hooks.sh`: adds the state hook to Codex's `hooks.json`.
- `codex-sandbox.py`: lets Codex write the task note, in its `config.toml`.
- `omp-extension.sh`: writes omp's extension into omp's agent directory, and
  takes it out.
- `release.sh`: cuts a release to the public mirror.
- `phone-builds.sh`: publishes main's public tree to the mirror's `phone-builds`
  branch for Xcode Cloud, with no release.
- `public-commit.sh`: the public tree, its check for personal words and its signed
  commit, sourced by `release.sh` and `phone-builds.sh`.
- `phone-app/ci_scripts/ci_post_clone.sh`: what Xcode Cloud runs after its clone:
  the build plugin's default and `Local.xcconfig`'s signing team and version.
- `assets/`: the README figures and their scripts, and the notifier's source
  (`notifier.swift`) and icon.
- `tests/`: the test suite; `tests/live/` holds manual scripts that are not
  collected: most drive a real iTerm2, and `codex_task_tools_check.py` drives
  the installed Codex.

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

## State and the permission badge

The hook keeps a record per session of which subagents are alive and which
tools are waiting on you, and a session's state comes from that record, not
from the last event that fired. It has to, because a parent and all its
subagents write to the same terminal. A gate closes when the tool that
opened it runs, fails or is denied, when your next prompt comes, or when the
turn ends: a `Stop`, a `StopFailure`, an `idle_prompt` notification or a
`SessionStart` clears every open gate. Claude Code can also end a gated tool with no hook at all: a
prompt it times out itself, as for a teammate that cannot prompt, leaves only
the tool's error result in the transcript. While a gate is open, each event
looks for that result in the last megabyte of the transcript (a subagent's
own, for a subagent's tool) and closes the gate when it is there. A Codex state reaches its pane another way when it has to:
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
it. For a shell command the hook reads the turn's `turn_context` from the end
of the rollout, at most 32 MB back, and opens no gate when its
`approvals_reviewer` is `auto_review`: Auto-review rules on the command. Any
other tool, any other reviewer and a turn it cannot read open the gate. Under
`approval_policy = "never"` an MCP tool's request still opens one for the
moment before the tool runs.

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
`codexState` or `ompState` into any pane, and a `.published` file being created, replaced or removed.
The last one is the only word from a Codex whose hooks find no terminal, since
it writes no variable. A rebuild asked for while one runs folds into one more.
If a watch stops, the daemon says so in the Script Console and the two-second
rebuild carries on alone.

A session whose working directory or job iTerm2 can't report shows `?` instead
of a guess.

## What the panel keeps on disk

- `~/.claude/agents-sidebar-subagents/<session id>`: the hook's record for
  each session, with its `.lock` and, for a large state, its `.published` file.
  A record also keeps the error and time of the session's last `StopFailure`
  (`stop_failure`).
- `~/.claude/agents-sidebar-tasks/`: each session's task note.
- `~/.claude/agents-sidebar-status/`: the statusline payloads and lines,
  `original-statusline`, `daemon.log`, `partners.json`, `activity.json`, the
  `tones/` folder and `tab-underline.json`, kept until the daemon has put back
  iTerm2's line under the selected tab or found it changed.
- `~/.claude/agents-sidebar-links/<session id>/`: each session's link and
  partner files.
- `~/.claude/agents-sidebar-settings.json`: the panel's settings, `phone_networks` among them: each local network the owner turned on for mobile access, by its router's hardware and IP address, with the time the owner turned it on.
- `~/.config/agents-sidebar/accounts.json`: the accounts the panel knows.
- `~/.config/agents-sidebar/phones.json` and `phones.lock`: the paired phones, and the lock the phone gateway holds for its whole run.
- `~/.config/agents-sidebar/phone-identity/`: this Mac's phone key and certificate.
- `~/.local/share/agents-sidebar/endpoint.json`: the running daemon's port,
  token and pid, for `agents-sidebar`.
- `~/.local/share/agents-sidebar/link/`: the daemon's `daemon.sock` and the
  phone gateway's `gateway.sock`, with the `daemon.lock` and `gateway.lock`
  each holds while it serves its socket; mode 0700, your user's alone.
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
and any job that ran, and fails the install. Old copies and Python go only
after a bootstrap that took. When the job is loaded with the same plist, the
install asks `gateway.sock` for `/hello` before it moves `current`, with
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
  start cuts a log over 1 MB to its last 256 KB, before its first line.

## Tests

```sh
pip install pytest pytest-asyncio
python3 -m pytest tests/ -q
```

The daemon needs neither; both are for tests only. `tests/test_integration.py`
runs a real listener over real sockets.

The phone app's package tests run with `swift test` in `phone-app/`. A few of
them run the Mac's own Python code (`MacSide` in
`phone-app/Tests/PhonePairingTests/MacSide.swift`) under the interpreter that
`AGENTS_SIDEBAR_GATEWAY_PYTHON` names, the gateway's Python 3.12; with it unset,
those tests fail and say to set it. `WRITE_PANEL_REQUESTS=1 swift test` writes the panel request
fixtures, and `WRITE_PANEL_ANSWERS=1` on `tests/test_phone_panel_requests.py` writes the
answers and refusals the Swift tests read; write the requests first.

Three UI test classes in `phone-app/UITests/` reach what the package tests cannot. `PanelActionUITests` is the send path end to end, and `phone-app/UITests/panel_actions_e2e.py <derived data> <log folder>` runs it, run directly under the gateway's Python 3.12 (it imports pytest only for its `MonkeyPatch`), after `xcodebuild build-for-testing` into `<derived data>` with signing on (a build with `CODE_SIGNING_ALLOWED=NO` has no keychain entitlement, so pairing fails with -34018). The driver first creates and boots one Simulator (`simctl bootstatus -b`) and waits until every 15 s sample of this Mac's 1-minute load has read under 20 for a minute: a fresh iOS 27 Simulator's boot holds the load in the hundreds for minutes, and pairing and the gateway's reads time out under it. A load that has not settled 25 minutes after the boot fails the run with its last reading, before anything listens. Only then does it run the daemon's page server and link in its own process over stand-in iTerm2 panes and stand-ins for the effects past each route (accounts, update, statusline, tab status, context, link, untie, review, GitHub, History, ports and activity), serve a copy of `daemon-frame.json` with the cards those requests need added in memory, and start the real gateway at this Mac's LAN address with a Tailscale stand-in that names it. It answers the test's steps through files in a folder the test names: the pairing link once the app can take it, every stored account made inactive so Limits offers Add, then the daemon's end of the link down and up, once for a held Update and once for Rebuild. It allows the pairing number the test prints, and at the end checks every request the daemon received with its body and status, the keys each answer typed into the stand-in panes, what each route asked of its stand-in, the two rebuilds and the saved settings; the test checks each toast's words. The log folder keeps each listener's start and stop with its time and address and the Simulator's boot and the load settling (`listeners.log`), the 1-, 5- and 15-minute load every 15 s from the start (`load.log`), what reached the daemon (`reached.json`), the xcodebuild, daemon, gateway and row logs, and the screen and element tree of a wait that timed out; the Simulator and the spare home go at the end. `TerminalUITests` is the terminal end to end, and `phone-app/UITests/terminal_e2e.py <derived data> <log folder> <screenshot folder>` runs it on the same machinery (one Simulator, the load wait, the daemon in its own process, the real gateway and the pairing), with a tmux server of its own, under its own `-L` name and a `TMUX_TMPDIR` of its own, whose one pane prints each read of its input in hex and turns bracketed paste on (`ESC [ ? 2004 h`) or off when the driver signals it. The test opens the terminal on that pane, taps Shift-Tab, sends `hello world` from the composer, then sends the two lines `one` and `two` once with the pane's bracketed paste on and once with it off; the driver reads the pane's history with `capture-pane` and checks it read exactly `1b5b5a`, then `68656c6c6f20776f726c640d`, then `1b5b3230307e` `6f6e650d74776f` `1b5b3230317e` `0d` (the lines inside the paste's brackets and one Enter after them), then `6f6e650d74776f0d` (tmux took the brackets away, so each break and the end is an Enter), that the tmux client takes the size the view asked for, which the test reads from the terminal's accessibility value (its label is "Terminal"), and that leaving ends the client within 25 s, under the 35 s a silent phone gets. It shoots the view light and dark into the screenshot folder, keeps the pane's last screen (`pane.txt`) with the other logs, and kills its tmux server through its socket at the end. Both drivers end through `taken_down` in `panel_actions_e2e.py`: it stops the gateway first, so nothing listens at the LAN address while the rest goes, then takes each other step (the Simulator, the daemon's link and page server, the driver's own, the folders) whatever the one before it did, and raises the steps that failed together at the end, each by its name (`e2e_teardown.py`, checked by `tests/test_e2e_teardown.py`). The Simulator's boot runs as commands of the driver's own task, so a Ctrl-C during the boot ends it before the teardown deletes the Simulator. `ActionsCapture` needs no Mac: it shoots every tray, hold, toast and settings state through the simulator-only `CAPTURE_*` launch keys, and fails when a control takes a tap across less than 44 pt. Set `TEST_RUNNER_CAPTURE_OUT` to the folder for the shots, `TEST_RUNNER_CAPTURE_DEVICE` to `iphone` or `ipad`, `TEST_RUNNER_CAPTURE_SCHEME` to `light` or `dark`, `TEST_RUNNER_CAPTURE_AX=1` for Accessibility L, and `TEST_RUNNER_CAPTURE_ONLY` to a comma list of states, or leave it empty for all. The omp extension's own tests run with
`bun test` in `plugin/omp/`; `tests/test_omp_extension.py` runs them as part
of the suite, and skips only on a machine without bun.
`tests/test_link_mod.py` runs the mod's kit tests with `claude plugin test`
on `plugin/` as the install ships it, and skips only on a machine without
`claude`.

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
`TEST_REAL_PROCESSES` set, `pgrep` and `ps` are the real ones, and the
daemon-match tests run decoy Python processes; `kill` stays a stand-in.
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

`Bridge` is the only part that talks to iTerm2, and its tests pin how it takes
its readings (`tests/test_rebuild.py`: one process listing per rebuild, read in
a thread, a burst of layout events folded into one more rebuild, a session's
variables fetched together, a filed state read at once). The rest of `Bridge` gets a manual check against a
live iTerm2. `tests/live/` holds the scripts for that: each opens a throwaway
window on a bare shell, drives the daemon or the iTerm2 API, prints a PASS or
FAIL line per expectation and closes the window. Run them with iTerm2's own
python and its cookie, as their docstrings say. `tests/live/codex_task_tools_check.py`
uses no iTerm2: run it with plain `python3`: one `codex exec` turn on the logged-in Codex account, under a
minute, against this checkout's `codex-task-tools.py`. It checks that the
model sees the tools, that their annotations spare the call an approval and
that `_meta.threadId` is the session id; it passes the server with `-c`
overrides and checks that `~/.codex/config.toml` is unchanged. Run it again
against each new Codex. Pytest collects none of these scripts.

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
at start to sweep old notices, and `git ls-remote` once a day for updates.
`accounts.py` runs `/usr/bin/security` each time it reads or writes a login
in the Keychain. The statusline bridge execs `mv` and `mkdir` on every tick,
and on a tick that renders also `sh` for your own statusline, a second `mv`
and `rmdir`: five, plus whatever your statusline runs. While a partner task
is out, the mod execs `sleep` every two seconds, for up to ten minutes.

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

The test reads source. The behaviour is measured by
`.cs/local/e2e_in_place.mjs` in a session's local checks: a frame painted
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
`HOUSEKEEPING`. I made the session names up.

`tests/test_figures.py` holds each committed SVG to what its script draws, and
the settings and menu figures to the page's own lists. A changed page fails
the test until you redraw the figure.

A new label on a middot line needs its width measured in Chrome
(`canvas.measureText`, 12.5px in the system face) and added to `MEASURED` in
`panel_draw.py`, because that table places the middots. A new session name
needs its width in `NAME_W` (600 15px), and a new agent tag word in
`TAG_TEXT` (600 11px), measured the same way. So does a word in the other tables: `MEASURED_AT` for Task first's folder name (400 11px), title (600 17px) and small lines (400 10px), `PILL_W` for the state pills and `SOLID_W` for the solid Done badge (both 600 10px), and `BADGE_W` for the corner badges (600 11px). A word missing from `MEASURED` or `MEASURED_AT` falls back to an estimate; the other tables have no fallback, so a missing word stops the script. The mono face needs no table. GitHub plays the banner's animation only from the raw file URL.

To see a figure as GitHub will, render it with headless Chrome rather than
`qlmanage`, which scales the viewBox wrong:

```sh
printf '<img src="file://%s" width=880>' "$PWD/assets/foot.svg" > /tmp/f.html
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
  --force-device-scale-factor=2 --window-size=880,484 --screenshot=/tmp/foot.png file:///tmp/f.html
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
  its questions open, nothing built.
- [superpowers/specs/2026-10-31-teleport-design.md](superpowers/specs/2026-10-31-teleport-design.md):
  moving a cs session to another machine from its card, after the remote relay; nothing built.
- [superpowers/specs/2026-10-31-refined-cards-design.md](superpowers/specs/2026-10-31-refined-cards-design.md):
  the task-first card with a folder line, a state pill and a recency line, picked from real-page renders, with its decisions; built behind Card anatomy.
- [superpowers/specs/2026-11-05-phone-access-design.md](superpowers/specs/2026-11-05-phone-access-design.md):
  the panel and a live text terminal on a phone, in a native iOS app over mutual TLS inside the tailnet, paired by a QR scan; build in progress.
- [superpowers/specs/2026-11-09-api-fallback-design.md](superpowers/specs/2026-11-09-api-fallback-design.md):
  running sessions on API credits while every account is full, with its measured probes and rulings;
  the panel no longer has it, since promotional API credits do not cover Claude Code.
- [superpowers/specs/2026-12-04-phone-video-design.md](superpowers/specs/2026-12-04-phone-video-design.md):
  one iTerm2 pane as live video in the phone app, captured on the Mac and decoded with VideoToolbox; a draft, with only a decoder spike built.
- [superpowers/plans/2026-11-09-api-fallback.md](superpowers/plans/2026-11-09-api-fallback.md): the step-by-step
  plan for the API fallback.
- [superpowers/plans/2026-09-18-account-autoswitch.md](superpowers/plans/2026-09-18-account-autoswitch.md): the step-by-step
  plan that built the automatic switch.
- [superpowers/plans/2026-10-07-drag-order.md](superpowers/plans/2026-10-07-drag-order.md): the step-by-step
  plan that built the drag order.
- [superpowers/plans/2026-10-08-linked-cards.md](superpowers/plans/2026-10-08-linked-cards.md): the step-by-step
  plan for linking two cards.
- [superpowers/plans/2026-10-09-partner-sessions.md](superpowers/plans/2026-10-09-partner-sessions.md): the step-by-step
  plan for partner sessions.
- [superpowers/plans/2026-10-10-remote-control.md](superpowers/plans/2026-10-10-remote-control.md): the step-by-step
  plan for keeping Remote Control across switches.
- [superpowers/plans/2026-10-11-remote-panes.md](superpowers/plans/2026-10-11-remote-panes.md): the step-by-step
  plan for cards of agents on another machine.
- [superpowers/plans/2026-10-18-finished-marks.md](superpowers/plans/2026-10-18-finished-marks.md): the step-by-step
  plan for the finished marks.
