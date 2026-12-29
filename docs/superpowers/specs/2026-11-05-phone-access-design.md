# Phone access: the panel and a session's terminal on a phone

Designed 2026-11-05 on `cs/remote` for Safari over Tailscale HTTPS, then
re-routed on 2026-11-08 to a native iOS app that talks to the daemon over
mutual TLS 1.3 inside the tailnet, and on 2026-12-01 to the local network
first, with the tailnet one more address (decisions 14 to 18). Two rounds of adversarial reviews of the
app route (Codex and Fable, both with measurements) are folded in. Built so far:
request caps, the phone listener, pairing, records, revocation and typed
pairing results; the section "Built so far, and what changes" lists what
the new route keeps and what it replaces. The rulings are under "Ruled
after the reviews".

The request (2026-11-05): look at three outside tools and "see what
solution can we build so we have the terminal sessions on the phone". The
answer is one native iPhone app with two things in it: the panel, drawn
natively, and a terminal attached to a session's tmux pane, opened from
its card.

## What the three tools gave

- **remote-iterm** (mammadovziya): a Node server on the LAN that reads
  every session's screen through AppleScript (`contents of s`, polled every
  150 ms) and types with `write text`. No auth, CORS open. Its one idea
  worth keeping is the QR code it prints for the phone URL. The rest is the
  pattern this project refuses: screen scraping, and a listener any device on
  the network can drive.
- **iTerm2 3.7 Buddy** (iOS): paired by a QR scan and a 6-digit
  confirmation code, end-to-end encrypted with the Noise protocol over
  iTerm2's own relay (`relay.iterm2.com`), trusting the phone's key pinned at
  pairing (read from iTerm2 3.7.6's own files: "starting Noise handshake",
  "REJECT, no phone static key from handshake"). It needs no VPN because
  iTerm2 runs the relay and ships a signed app. Used on an iPhone
  (2026-11-05), it shows a readable live session, background tabs
  included, keeps working on a locked Mac, and types into the session,
  Esc, Ctrl-C and arrows included. No API a third party can push through.
- **voxl** (tembo): H.264 desktop streaming to a browser. The whole screen as
  video, not terminals. A patched copy is measured in §7.

Claude Code Remote Control covers a Claude session's conversation on
claude.ai from the phone. It does not cover the sidebar's own view (Codex,
omp, plain shells, limits, waiting-for-you, Reply, Resume), or a
terminal's text.

## Scope (ruled 2026-11-05, re-routed 2026-11-08 and 2026-12-01)

The build covers three things: the panel on the phone, the text terminal
(decisions 6 to 8), and later a custom voxl that streams only the iTerm2
window, cropped to a tab or pane, typing through iTerm2's send-text
(picked: "panel and terminal, plus custom voxl" over the panel alone and
over nothing). What each adds over Buddy is the sidebar's own cards, Reply
and limits, and a terminal opened from a card.

On 2026-11-08 a native iOS app replaced the Safari phone mode (picked over
an app alongside the browser). It is for one owner for now: installed
from the owner's own Apple developer team through Xcode or TestFlight, not
the App Store.

On 2026-12-01 the app was ruled to work over the local network too, with
Tailscale secondary: the Mac listens on the local networks the owner turned
on, and on its tailnet address when Tailscale runs. Identity is the pinned
certificate alone on every address (decisions 14 to 18).

## Setup, as the user sees it

1. The phone and the Mac are on the same local network, or Tailscale is
   on both (decision 15). Until 2026-12-01 Tailscale was required, signed
   in to the same account on both.
2. The app is installed on the phone (Xcode or TestFlight, own team).
3. Settings, Experimental, **Mobile access** (decision 19). Turn it on. On a local
   network, turn that network on from the row (decision 15).
   With no paired phone, the row opens a pairing window and shows a QR
   code.
4. The app scans it. Face ID (or the passcode) approves the phone's new
   key.
5. The app shows a 6-digit number; the Mac's row shows the request's
   number and says to Allow only if the phone in hand shows that same
   number, and to Deny when it shows none: anyone who saw the QR may have
   used the code first (decision 14). Allow. The app opens the panel,
   paired.

Nobody handles a certificate, types a secret, or changes Tailscale's
settings; the QR code comes from macOS's own CoreImage (§3), and both
certificates are made by the two ends themselves. **Forget** beside a
paired phone revokes it at once. Turning the setting off closes every
phone connection and both phone ports.

Video, if our own ships, comes over the panel port and its TLS on a
WebSocket of its own beside `/live` (ruled 2026-12-04; the phone video
design, `2026-12-04-phone-video-design.md`), with a native H.264 decoder in
the app. It needs macOS's Screen Recording permission, so it stays a
separate, later switch.

## Security model

### Who it defends against

- **Another member of a shared tailnet.** Every tailnet peer can open a TCP
  connection to the Mac's tailnet address.
- **Tagged devices and shared-in users**, which reach the Mac through the
  tailnet with no identity or another one.
- **A non-admin macOS account on this Mac.** It can connect to any port,
  bind any free port, and read every process's arguments (measured). It
  cannot read this user's files, screen or loopback traffic (`/dev/bpf*` is
  root-only), and it cannot reach Tailscale's local API, whose proof file is
  readable only by admins (measured, §1).
- **Every device on a local network the Mac listens on.** Each can open a
  TCP connection to the phone ports, start TLS handshakes, try pairing
  codes, and, if it sees the QR, use the code before the owner's phone
  does (decision 14).
- **A hostile network** the phone joins: a host there may answer at a
  saved address, or advertise the Mac's service under its key hash.
- **Web pages** in any browser on the Mac: cross-site requests, WebSocket
  hijacking and DNS rebinding against the local panel listener.

Out of scope: anything running as this macOS user (it can already drive
iTerm2), and admin accounts and root (an admin can read Tailscale's local API
proof and can become root). A stolen Tailscale account was out of scope
while the tailnet carried identity; since 2026-12-01 it gives reach to the
tailnet address and nothing else, like any device on the tailnet
(decision 14).

### How it holds

1. **The app talks only to this Mac's key.** The QR carries the SHA-256 of
   the Mac's public key (its SubjectPublicKeyInfo). The app accepts a
   server only when its certificate carries that key, never consults a
   certificate authority, and never retries with weaker checks. A hostile
   network, a device on a local network, a tailnet peer or a local account
   that takes the port cannot
   present the key, so the app refuses it before it sends a code or a
   request, and reads it as "Mac not found" (decision 16).
2. **The Mac talks only to a paired phone's key.** The panel port demands a
   client certificate, trusts exactly the certificates of committed
   pairings, and after every handshake checks the peer certificate's
   SHA-256 against a live pairing. The phone's private key never leaves the
   phone and needs Face ID or the passcode to use. No bearer credential
   crosses the wire.
3. **TLS 1.3 only, on both ends.** In TLS 1.3 the client certificate is
   encrypted, and the app offers it only after the Mac's key passed its
   check; a TLS 1.2 client is refused (measured, §1). This is a security
   requirement, not a preference.
4. **The owner's number.** No network address is an identity (ruled
   2026-12-01, decision 14). What admits a phone is its pinned certificate
   alone, on every address the Mac listens on; what admits a pairing is the
   owner pressing Allow only when the 6-digit number on the Mac's row is on
   the phone in hand. Until 2026-12-01 a fourth check bound each pairing to
   the phone's tailnet node; it went with the scope.
5. **Pairing is a separate port** that exists only while the owner has a
   pairing window open, and answers only the pair and poll requests
   (decision 12). Pairing management (windows, Allow, Deny, Forget, the QR, the
   turned-on networks) exists only on the local listener.

A non-admin account on this Mac can connect to the phone ports like any
device on the network. It cannot read the 600-mode key files or the
records, cannot present any pinned certificate, and cannot see the QR on
this user's screen, so it holds no code. Its one move is to take the phone
port while the daemon is down (What remains).

### What remains

- **A Forget whose write has not landed when the daemon stops.** A failed
  write is retried every 10 s while phone access stays suspended (§2), but
  if the daemon stops first, through a broken disk or a stop that outruns
  the write, the next start reads the old records and the forgotten phone
  is paired again. Until 2026-12-01, removing that phone from the tailnet
  still cut it off; with node binding gone there is no such fallback
  (decision 17): the row lists the phone again, and the owner forgets it
  again or resets this Mac's identity. An Allow whose write
  failed after the rename is the same case: the retries write the records
  without it, but if the daemon stops before one lands, the next start may
  read it and pair a phone whose Allow was answered with an error. The
  owner had pressed Allow for that phone.
- **Availability.** While the daemon is down, any account or device on a
  network the Mac listens on that can bind the phone port can hold it. The app refuses it (it lacks
  the Mac's key), so nothing leaks, but the daemon's next start finds the
  port taken and the row says so (decision 11); phone access waits until
  the port is free. Likewise any device on such a network, or on the
  tailnet, can open connections and start handshakes: the caps and
  deadlines of §2, per source and overall, bound what that costs, nothing
  stops it. The TLS handshake and the request-head parser are the surface
  every such device reaches before any certificate is checked. A device
  that takes several addresses on a local network can hold all 16 slots
  of that network's listener (the tailnet listener has its own 16).
  Local listeners are unbound on every Turn off, network change and
  failed read, and in that gap another account on this Mac can bind the
  port on that address; the app refuses it, so this too costs
  availability only (written down, ruled 2026-12-01).
- **A window that ends before a joining address is tried.** A window
  whose pairing port is refused at every address that listens ends at
  once, naming the refusal, even when another address is about to join,
  as when Tailscale starts or a network is turned on: that address binds
  its panel port, but the window is gone until **Pair another device**.
  Nothing waits for an address that may join (noted 2026-12-02).
- **The code is in plain sight.** Anyone who sees the QR, on the Mac's
  screen or in a photo, and is on a network the Mac listens on, can use the
  code before the owner's phone. The owner's phone then gets "code used"
  and shows no number. Only the owner's reading of the number stops that
  pairing (decision 14); one wrong Allow gives a device every action of
  the panel.
- **The advertisement.** The Bonjour service (decision 16) tells every
  device on a network the Mac listens on that it serves phones, with its
  key hash in the instance name.
- **No cut by the network.** Until 2026-12-01 a paired node that was
  tagged, expired, removed or changed owner lost its connections within
  35 s. Nothing replaces that: Forget and Reset this Mac's identity are the
  only revocations (decision 17).
- **What the phone tells every network.** Each time it looks for the Mac,
  on any network, the app multicasts a query for the Mac's `.local`
  hostname and for the Bonjour service, and dials the saved private
  addresses, so a device on that network learns that the phone pairs with
  a Mac of that name.
- **The Mac's key in a backup.** A Time Machine backup carries the Mac's
  private key; whoever restores it can pose as this Mac to a paired phone
  on any network, no longer from inside the tailnet only (decision 17).
  **Reset this Mac's identity** on the row replaces the key and forgets
  every phone.
- **A full-tunnel VPN on the Mac.** The Mac reads its Wi-Fi's router
  behind such a VPN (Settled questions, Reading the local network), but
  whether the VPN lets a device on that network reach the Mac's address
  there is unmeasured: a full-tunnel client may drop local traffic. It is
  measured later from the iPad, with the VPN on, against a turned-on
  network; until then the row and the docs do not say a device reaches
  the Mac while a VPN is on.
- **A terminal is a whole tmux client.** The phone's terminal is a tmux
  client on the pane's server, not a boundary around that pane: tmux's own
  keys, its prefix and then a window or session choice or its command
  prompt, reach every session, window and pane of that server and every
  command tmux runs there. A paired phone is already trusted to type into
  panes, so no key is filtered (ruled 2026-12-04).
- **A machine elsewhere under this Mac's name.** It may name any socket in
  its tmux table. The daemon asks one only in this user's own tmux folder,
  at most once per socket per 30 s, by a tmux client handed none of the
  daemon's environment, for a second at most. One whose tmux server
  reports the default server's socket path and pid reads as the default
  server: the daemon never asks about a table that names that exact pair,
  so nothing here tells the two apart, and its panes take the local panes
  of their numbers on the rows.
- **The phone itself.** Whoever holds the unlocked phone and passes Face ID
  or knows the passcode controls the panel, as with any app logged in to
  a service. The phone has every action the Mac's panel has (ruled
  2026-11-08), so that includes settings, accounts and **Update**, which
  pulls new code and restarts the daemon.

## Decisions

Each names the pick and the alternative it beat.

1. **Transport: mutual TLS 1.3 straight to the daemon, both ends pinned**
   (picked 2026-11-08 for "the safest option with the best performance",
   inside the tailnet; since 2026-12-01 on the local network too,
   decision 15). The daemon terminates TLS itself with Python's `ssl`
   (OpenSSL 3.5.7 here); the app uses Network.framework. Both are audited
   stacks already present; no crypto dependency is added on the Mac.
   Never Funnel. Beat: Noise with pinned keys, as Buddy has, which needs a
   crypto library on both ends and a protocol of our own to review for the
   same guarantee (both handshakes are one round trip with the same AEAD,
   and the tailnet's latency dominates either way); HTTPS through
   `tailscale serve`, which publishes the Mac's tailnet name in public
   Certificate Transparency logs, needs an admin account and a tailnet
   admin to enable HTTPS, and needs a guardian process to keep its backend
   port from a squatter that would inherit the served certificate; a relay
   of our own (Not in this design); and Cloudflare Tunnel, which puts a
   public login page in front.
2. **Pinning is asymmetric** (picked 2026-11-08). The QR pins the Mac's
   public key, so the Mac can re-issue its certificate for the same key
   without any phone scanning again. The Mac pins each phone's exact
   certificate: Python's `ssl` needs the certificate itself as a trust
   anchor at the handshake, and a re-made phone certificate is a new
   pairing anyway. Both certificates are valid for 100 years
   (`-days 36500`), since an expired client certificate fails the
   handshake with no message on either side. Beat: public-key pins both
   ways, where the Mac side buys nothing Python's `ssl` can use at the
   handshake; exact certificates both ways, where any re-issue of the
   Mac's certificate makes every phone scan again.
3. **The app draws a native SwiftUI panel** (picked 2026-11-08): cards,
   Reply, the terminal and its key bar, fed by the same `/live` frames and
   the same JSON actions as `page.html`, every one of them (ruled
   2026-11-08 over card actions only), so `Sidebar.route` and
   `Server._live` serve both. Every panel change is made twice, once in
   `page.html` and once in the app. Beat: a `WKWebView` around `page.html`,
   one UI to keep but a web view inside a native shell.
4. **Pairing: scan a single-use code, confirm a number on the Mac.**
   (Confirmation picked 2026-11-05 over scan only, as Buddy pairs.) The QR
   holds a 128-bit random code. The app makes its key and certificate,
   connects to the pairing port with no client certificate, checks the
   Mac's key, and sends the code, a 128-bit polling secret it made, its
   certificate and a label in one `POST /pair`; a GET never consumes a
   code. One 2-minute deadline, counted from the code's use, covers every
   state before paired, and those states live in memory only: a daemon
   restart drops them and the app says "scan again".

   | State | Entered by | Leaves to |
   |---|---|---|
   | pending | `POST /pair` consumes the code atomically; a fresh random 6-digit number; bound to the polling secret's hash and the submitted certificate, which never changes after this. The same code, secret and certificate again get the same pending id back, for a response lost on the way; anything else on a used code is refused | allowed (Allow), denied (Deny), expired (the deadline, Off, Forget, Reset, a suspension) |
   | allowed | Allow on the local listener, naming this pending id, under Allow's own check: the request is pending, its window open, and phone access active. The admission generation is read at that moment. When the records write starts, the check runs again: the request still allowed and before its deadline, the window open, phone access active, and the generation the one read at Allow. The write stores the certificate (§2) | paired (the write lands and the check still holds), failed (the write fails), expired (the deadline, Off, Forget, Reset, a suspension) |
   | paired | the records write landed and Allow's check still held when it did; the panel port's trust store is rebuilt with the certificate, the waiting poll is answered paired, and then the window closes, taking the pairing port with it | none: the app learns the outcome from that answer, or, when the answer is lost, from its first request on the panel port (§4) |
   | failed | the write did not land, or it landed after the request had expired. The request stays unpaired in memory; its certificate may be on disk, so phone access stays suspended while the writer rewrites the records without it until a write lands (§2) | none: the app says "scan again" |

   Expiry, Deny and a failed write each close the window too; the row then
   offers **Pair another phone**, which opens a new window with a new code.
   A window never times out while its request is pending or allowed: the
   request's own 2-minute deadline governs it.

   The 6-digit number is random per request, not derived from the
   handshake, so it is not channel authentication: the Mac's key is already
   pinned by then. Its job is to let the owner tell, at the Allow button,
   that the request comes from the phone in hand. Until 2026-12-01 only the
   owner's own tailnet devices could reach the pairing port, so it guarded
   against another of the owner's devices racing a photographed QR. Since
   then it is load-bearing (decision 14): on a local network anyone who
   sees the QR can use the code first, the owner's phone then gets "code
   used" and shows no number, and the request on the row is the other
   device's. The row says to Allow only when the phone in hand shows the
   row's number. Between the write and the
   phone's first request the row reads "saved, waiting for the phone"; it
   says "paired" only once the phone's first request on the panel port
   succeeds, which proves it holds the key for the certificate it
   submitted; a certificate in a request body proves nothing by itself. Beat: scan only, one click
   shorter; and a claim-and-confirm exchange delivering a bearer cookie,
   which the pinned client certificate makes unnecessary.
5. **Three listeners, three rules.** The local panel listener keeps its
   per-start token and its exact `Host` check (`127.0.0.1:<port>`), made
   after the request's length refusals and before the token; it never
   accepts a phone certificate. The two phone ports never accept the panel
   token and admit requests per the authorization matrix. Pairing windows,
   Allow, Deny, Forget, Reset and the QR exist only on the local listener.
   Beat: one listener telling callers apart by headers, which a local
   account can forge.
6. **The daemon owns the PTY and the WebSocket; the app's terminal view is
   picked by a benchmark** (§6). The pane id is never taken from a URL
   (tmux splits a bare `;` argument into a second command), and the attach
   runs as argv with `TMUX` and `TMUX_PANE` removed from its environment. A
   card's menu in the app gains **Open terminal**, shown only on a row the
   daemon knows a tmux pane for. On this Mac every Claude session with a
   terminal runs under tmux (six of six, measured 2026-11-05). A session not
   under tmux gets no terminal, and the menu says so; reading its screen
   through iTerm2 is the scraping the project refuses. The candidates are
   SwiftTerm and libghostty-vt (§6). The browser engines measured on
   2026-11-05 (ttyd, wterm, wterm with the ghostty core) picked wterm for
   the Safari route; the app route has no web page to put one in.

   **What the terminal view says when something fails** (written
   2026-12-05, before the app's code). The view reads each refusal by its
   status and words and each close by its code and reason, as the
   authorization matrix gives them; every end below leaves the view on its
   last screen with the line given and **Open again**, which sends a new
   `POST /term`, since a terminal id opens once.

   - `POST /term` answered 400 `malformed body` or `malformed pane`: "The
     Mac refused to open a terminal: <its words>." The app builds only
     `{"pane": "%<n>"}` from the row, so this names a bug on one side.
   - 404 `no such pane`: "The Mac no longer lists this pane: its session
     left tmux or closed, or the Mac has not sent this phone the panel since
     its ports opened." A row whose pane went away before the open reads so.
   - 409 `this phone already has four terminals`: "This phone already has
     four terminals open on the Mac. One whose phone stopped answering ends
     within 35 s."
   - 503 `tmux not found`: "The Mac found no tmux in /opt/homebrew/bin,
     /usr/local/bin, /opt/local/bin or /usr/bin."
   - Any refusal the panel's requests share (403 `not paired`, 503 `phone
     access changed`, 503 `phone access is suspended`, 503 `too many
     requests from this phone` and the rest): the words the panel shows for
     it, after "The Mac refused to open a terminal:".
   - No candidate answered with the Mac's key, or the panel is not looking
     (locked, in the background): the panel's own line for that search,
     after "The terminal did not open:". A `POST /term` that got no readable
     answer: "No answer from the Mac about the terminal: <why>. A terminal it
     made and this phone never opened ends within 30 s."
   - The socket's upgrade refused with 404 `no such terminal`: "The terminal
     ended on the Mac before it opened: one not opened within 30 s ends."
     409 `this terminal is already open`: "This terminal is already open on
     another connection." 503 `the terminal could not start`: "The Mac could
     not start tmux for this terminal." A refusal the panel's requests share
     reads as above, after "The Mac refused to open a terminal:". An upgrade answer
     that is neither a refusal the app reads nor a 101 that opens this
     WebSocket (its `Sec-WebSocket-Accept` matches the key, `Upgrade` says
     `websocket`, `Connection` says `Upgrade`, and it turns on no
     extension, since the app asks for none): "The Mac's answer to the
     terminal could not be read: <what was wrong>."
   - Close 1000 `exited`: "The terminal ended: its pane closed, or its tmux
     server is gone." tmux's own line, as `no server running on <socket>`,
     stays on the screen above it.
   - Close 1000 `another pane picked` (ruled 2026-12-24, over leaving the
     terminal on a pane its title does not name): "The terminal closed because
     another pane was picked. Your keys would have gone to that pane."
   - Close 1001 `no answer`: "The Mac heard nothing from this phone for a
     whole 15 s and closed the terminal."
   - Close 1008 `message refused`: "The Mac refused a message from this
     phone and closed the terminal." `not a resize`: "The Mac took a text
     message from this phone for something other than a resize and closed
     the terminal." `size out of range`: "The Mac refused this phone's size
     and closed the terminal." `phone access changed`: "Phone access changed
     on the Mac (this phone forgotten, or access suspended or turned off),
     and the terminal closed." Any other close: "The Mac closed the
     terminal (code <n><, its reason>)."
   - The connection ends with no close (Off, a Reset or the gateway's stop
     close the ports under the socket; the network drops): "The connection
     to the Mac ended without a close: phone access may be off, or the
     network dropped."
   - The Mac sends what the socket never carries (a text message, a
     fragment, a masked frame, a frame over 64 KiB, an unknown opcode): the
     phone closes with 1002 and reads "The Mac sent a message this app cannot
     read (<which>), and the terminal closed."
   - The phone locks, the app goes to the background, or the owner leaves the
     view: the phone sends a close (1000) at once, so the Mac's window
     returns to full width and the terminal's place frees now, not 35 s
     later. Coming back to a view left by the lock or the background reads
     "The terminal closed when the app left the foreground."; a view the
     owner left is gone.
   - A fifth terminal: the 409 above. A card whose row carries no
     `tmux_pane` offers no **Open terminal**; its tray reads "No terminal:
     this session does not run in a pane of this Mac's tmux."
   - A view smaller than 20 columns by 5 rows: the phone asks for 20 by 5 at
     least and 500 by 200 at most, never a size the Mac closes on, so a pane
     wider or taller than the view is cut at its right or bottom edge.
   - Composer text over 64 KiB, the most one message carries: sent in pieces
     of at most 64 KiB, in order, so no message is closed for its length.
   - **Next** (ruled 2026-12-24, in place of a key that typed `C-b n`) leaves
     the terminal and opens the next session's, pane by pane, in the order of
     the frame when the first one opened: the phone's own list sorts by
     attention, so its order would change under the owner. A pane that came
     since goes last, one that went is passed over, and with no other pane the
     key is off. The title, the state and the camera are read from the row of
     the pane on screen, and unsent composer text stays with its pane.
   - While the terminal is not open (opening, or ended), the key bar but Next
     and the composer's Send are off, and the composer keeps its text.
7. **The phone fits the pane to itself** (picked 2026-11-05 over keeping the
   Mac's size and over a choice per open). The attach is a plain
   `attach-session`, so while the phone is attached and typing, the Mac's
   pane is phone-width; it returns to full width when the phone leaves.
   Measured on a scratch server with a 485x60 Mac client and a 60x30 phone
   client: under `window-size latest` (this Mac's setting), a plain attach
   shrinks the window to 60x30 until the phone leaves; with
   `attach-session -f ignore-size` the window stays 485x60, and the phone
   would read a 46-column slice, since tmux does not reflow.
   **It shows one pane alone** (ruled 2026-12-24 over an app that draws a pane
   without a tmux client). The phone's client shows the pane's window, so two
   panes side by side got half its columns each. The attach zooms the pane, and
   a `client-detached` hook on the phone's own session ends the zoom once no
   phone's terminal is on the pane. Measured on tmux 3.8a: a window that shrinks
   to a phone and grows back shares its width out anew (90 and 29 columns came
   back as 81 and 38), so the gateway reads the layout before the attach and the
   hook puts it back, also when the client is killed. The gateway asks for the
   same after its client has gone, since tmux runs no hook of the phone's session
   when that session was ended or the client had gone to another. tmux ends a zoom
   when a pane opens or closes; the look for the pane, each second, zooms again,
   unless the owner went to another pane.
   **It ends when another pane is picked** (ruled 2026-12-24), on the Mac, by
   another phone or by the phone's own keys, since the window's active pane is
   shared and the next key would go there. The gateway reads the pane the
   phone's own client is on (`list-clients`, by the client's pid) each second
   and then closes the terminal, so up to about a second of typing reaches the
   other pane. Ruled 2026-12-27 over tmux hooks that stop the keys at the pick
   itself: those let nothing through at a pick, but a tab put in front of the
   phone's runs no such hook, a phone's session keeping its current tab by its
   place, so there they had the same second. Reviews also found that hooks left
   on the server could stop the person's own keys, and that another client's
   detach could take them off a phone still there. A look before each input
   message was dropped before them: it cost 10 to
   50 ms a key and still let 4 KB of a long text through. The same second holds
   when the pane's tab ends and tmux goes to the next one, for `swap-window`,
   and after the phone's own tmux keys. When the last pane of the session ends,
   tmux would take the client to another session under a `detach-on-destroy` of
   `off`, `previous` or `next`; the phone's session has it `on` while a phone is
   there, so its client leaves instead. A zoom the person gives the
   picked pane before the terminal closes ends with it. The split goes back at
   its sizes and the picked pane stays picked: a layout of tmux 3.8a names
   the active pane, and `select-layout` would pick it again, so the gateway
   takes that mark out, and marks the phone's pane as the last one, where
   tmux's `last-pane` (`C-b ;`) goes. iTerm2 does not pick its own pane again when a phone
   opens the other one, and it can show the pane the zoom hides without
   telling tmux (both measured 2026-12-27 on `tmux -CC`): the phone's keys then
   still go to its own pane, and its terminal stays. In iTerm2 the tab shows the
   pane alone meanwhile. A window that shows the pane alone already is left as
   it is, so the owner's own zoom stays. iTerm2 lists the pane a zoom hides
   apart from its tab's sessions, and the daemon keeps its row and its place.
8. **A terminal belongs to the phone that opened it.** `POST /term` with a
   pane id creates a terminal with a 128-bit id bound to that phone's
   pairing, and answers `{"id": "<terminal id>"}`. Its data flows only over
   `/term/<id>/ws` on the panel port, from the same pairing's certificate.
   On that socket a binary message carries terminal bytes, in either
   direction; a text message from the phone carries one JSON object,
   `{"resize": [cols, rows]}` with cols 20 to 500 and rows 5 to 200,
   anything else closing the socket; when the attach ends, the daemon
   closes the socket with code 1000 and reason `exited`. A terminal nobody
   attaches to within 30 s is ended. Each phone may hold four. A fifth ends
   the oldest one nobody attached to, such as one the **next** key stepped
   past, and is refused only while all four are attached (ruled 2026-12-24).
9. **One Settings row with explicit states**, under Experimental, off by
   default (§3 lists them). Turning it on with no paired phone opens the
   first pairing window by itself, and so does a Reset, which forgets
   every phone; a gateway start that finds no pairings (an older records
   file included) opens none; later phones use **Pair another phone**.
   The row says "paired" only after the pairing is written and the phone
   has made an authenticated request. Beat: a bare switch whose "on" could
   not tell set up from working.
10. **The phone's key needs the owner's presence** (picked 2026-11-08). It
    lives in the Keychain, `kSecAttrAccessibleWhenUnlockedThisDeviceOnly`
    (never synced, never in a backup), with an access control of user
    presence: Face ID or the passcode. One approval per app open: the app
    evaluates an `LAContext` when it comes to the foreground and hands that
    context to every use of the key (`kSecUseAuthenticationContext`) until
    the app goes to the background, when the context is invalidated. Each
    TLS handshake signs with the key, so without the reused context every
    reconnect would ask again. Beat: unlocked-device-only with no prompt,
    which leaves an unlocked phone on a table one tap from the panel; and a
    Secure Enclave key, whose use as a Network.framework client identity is
    unmeasured.
11. **Fixed ports on the Mac's exact addresses.** The panel port
    and the pairing port are two constants above 1024, carried in the QR,
    never changed at run time. Until 2026-12-01 the daemon bound this
    node's tailnet IPv4 address alone (the IPv4 entry of
    `Self.TailscaleIPs`). Since then it binds one pair of listeners per
    address (decision 15): the Mac's IPv4 address on a local network the
    owner turned on, and the tailnet IPv4 address when Tailscale runs. Each
    exactly: never the wildcard, never loopback and never IPv6: the app
    dials IPv4 only and ignores IPv6 answers from a `.local` name and
    Bonjour (ruled 2026-12-01). A failed bind leaves that port closed and the
    row names the cause (`EADDRINUSE` reads "port <n> is held by another
    process"; `lsof` may name the holder in the row's details and decides
    nothing). There is no fallback port: the app would then keep calling an
    address the daemon no longer answers on. Beat: an OS-assigned port,
    which the app could not find after a restart; a fallback port beside a
    held one; and binding IPv6 too, which doubles the sockets for an
    address the app never dials.
12. **Two ports, two TLS policies** (picked 2026-11-08). The pairing port's
    context asks for no client certificate; it is bound only while a
    pairing window is open and answers only `POST /pair` and
    `GET /pair/<pending id>`, with no route fallback to `Sidebar.route` or
    `/live`. The panel port's context always requires a client certificate
    (`CERT_REQUIRED`) whose trust store holds exactly the certificates of
    committed pairings. Each listener's policy is fixed when it is bound;
    nothing a client sends (SNI, `Host`, a header, a body) selects a
    policy. Beat: one port choosing a context by SNI, measured broken on
    this Python (a context swapped in `sni_callback` keeps the original
    `verify_mode`, so either the pairing handshake fails or the panel admits
    a client with no certificate, §1); and one port with `CERT_OPTIONAL`
    whose `verify_mode` flips to `CERT_REQUIRED` while no window is open,
    which rests panel safety on an application check and a live setting.
13. **TLS settings, both contexts.** `PROTOCOL_TLS_SERVER`,
    `minimum_version = TLSv1_3`, `num_tickets = 0` (no session resumption,
    so a Forget never meets a resumed session), no early data. The panel
    context also sets `VERIFY_X509_PARTIAL_CHAIN`, since two phones'
    certificates may share a subject (§1). A closed connection is aborted
    after 5 s: on Python 3.10 a TLS close otherwise waits for the peer's
    `close_notify` with no limit, so a peer that withholds it keeps the
    socket after its slot is free. The panel
    context is rebuilt whenever the set of live pairings changes, from the
    pairings live in memory: records that have landed, minus any being
    forgotten, never one whose write has not landed. It is rebuilt rather
    than added to, since `load_verify_locations` only adds and a context
    swap does not cut a connection already made (measured, §1). Every
    response ends its connection (`Connection: close`, as today); the app
    holds one `/live` WebSocket for frames and sends each action as a short
    request of its own, one TLS handshake each, which the reused
    `LAContext` of decision 10 keeps free of prompts. Beat: keep-alive,
    which needs a request loop, re-admission per request and stricter
    framing rules for leftover bytes, to save one round trip per action.
14. **Identity is the pinned certificate alone, on every address** (ruled
    2026-12-01). A request is admitted by the exact hash of its client
    certificate against a live pairing, whatever address it arrives on and
    whatever address it comes from. Node binding and the tailnet scope go:
    no pairing names a node, no record carries a scope, and the tailnet is
    one more address the Mac listens on when Tailscale runs. The 6-digit
    number becomes the owner's one check at pairing (decision 4): the
    row's text and the Setup make Allow depend on the number shown on the
    phone in hand, and tell the owner to Deny when that phone shows none.
    Beat: keeping node binding for connections that arrive on the tailnet
    address and the certificate alone on the local network, which needs
    two record shapes and protects nothing once the same pairing is
    admitted on its certificate alone elsewhere.
15. **The local network only where the owner turned it on** (ruled
    2026-12-01). On a local network the Mac listens only when the owner
    turned that network on from the Mobile access row; a network is known
    by its router's hardware and IP address (Settled questions). On any other network it listens only on the
    tailnet address, if Tailscale runs. Every listener binds an exact
    address, never the wildcard (decision 11). Beat: listening on every
    network the Mac joins, which would open the phone ports on every Wi-Fi
    a laptop meets; and the wildcard, which also answers on addresses
    nobody turned on.
16. **Finding the Mac: the QR's addresses and Bonjour, both** (ruled
    2026-12-01). The QR, in a new version, carries the Mac's IPv4 address
    on the local network, its `.local` hostname, and its tailnet IPv4
    address when it has one (§3). The Mac also advertises a Bonjour service
    whose instance is keyed by its key hash, and the app browses for it.
    Every candidate, from the QR, the hostname or Bonjour, is checked by
    the key pin (decision 2). A candidate that answers without the Mac's
    key is "Mac not found", never "this Mac's identity changed" and never
    "this Mac no longer accepts this device", and "Mac not found" keeps the
    saved pairing. Beat: the QR's address and hostname alone, which add no
    advertisement to the network but leave the app nothing else to try
    when neither answers; and a new scan on every address change, as
    before.
17. **The weaker fallbacks are accepted** (ruled 2026-12-01). Forget and
    Reset this Mac's identity are the only revocations. There is no
    "remove the phone from the tailnet" fallback for a Forget that never
    landed, no cut when a paired node is tagged, expires, is removed or
    changes owner, and a Mac key restored from a backup works on any
    network, not from inside the tailnet only (What remains). Beat: keeping
    a network-level cut, which needs the node binding decision 14 removes.
18. **What the local network adds** (adopted 2026-12-01 from the design
    consult). Per-source caps: on the connections not yet admitted (§2,
    the order of work) and on a pairing window's failed attempts, so one
    device cannot hold every slot or end the owner's window. The app waits,
    with a deadline, through Network.framework's `.waiting` state, which
    the iOS Local Network prompt causes on the first dial, instead of
    treating it as a failure; when Local Network access is denied it says
    so and points to Settings. Records move to format 3, without node or
    scope; an older file reads as no pairings, so phones pair again, with
    no migration. Beat: one window-wide failure count, which any device on
    the network can spend; and treating `.waiting` as failure, which fails
    the first pairing while the prompt is still on screen.
19. **The row is "Mobile access"** (ruled 2026-12-01). It serves the
    iPad as well as the iPhone, and the local network as well as the
    tailnet, so the Settings row reads "Mobile access", with "Use this
    panel and a session's terminal from your iPhone or iPad, on networks
    you turn on or over Tailscale." under it once the local network ships,
    and "... from your iPhone or iPad, over Tailscale." until then. The
    settings key stays `phone_access` and the routes stay `/phone*`:
    names the owner never sees, and a renamed key would read as Off on
    every install that saved the old one. The README, `docs/usage.md`, the app and
    the row's words name a device where they named the phone. Beat: "iPhone and iPad", "Device
    access" and "Paired devices".

## Authorization matrix

For the two phone ports, on every address they listen on. No row looks at
the peer address for admission (decision 14); the address counts only
toward the per-source caps (§2). Until 2026-12-01 every row also required
the peer address to map to exactly one untagged, unexpired node of the
owner.

| Port | Route | Client certificate | Notes |
|---|---|---|---|
| pairing | `POST /pair` | none asked | Needs the open window and the live code; JSON body: code, polling secret, certificate PEM, label |
| pairing | `GET /pair/<pending id>` | none asked | `X-Pair-Poll` with the polling secret; waits up to 25 s |
| pairing | anything else | | Refused; no route fallback |
| panel | `GET /settings`, `GET /taskmaster`, `GET /past`, `GET /activity` | a live pairing's | `GET /settings` answers without `phone_networks` (ruled 2026-12-02) |
| panel | `POST /settings`, `/taskmaster`, `/action`, `/accounts`, `/update`, `/statusline`, `/tab-status`, `/context`, `/reopen`, `/link`, `/untie`, `/review`, `/stop-port`, `/open-port`, `/github`, `/rebuild`, `/page-error`, `/closed-windows/restore`, `/closed-windows/dismiss` | a live pairing's | Every action the Mac's panel has (ruled 2026-11-08) but `/uninstall`; a `/settings` save that names `phone_access` or `phone_networks` gets a 403 and saves nothing, and the answer to a save leaves out `phone_networks` (ruled 2026-12-02); `Content-Type: application/json` |
| panel | `POST /uninstall` | | Refused: removing the panel stays on the Mac (ruled 2026-11-08) |
| panel | `POST /api-fallback` | | Not found: the panel dropped the API fallback on 2026-12-01, and with it this route and the `api_fallback` setting, which a phone could neither change nor reach from 2026-11-30 |
| panel | `WS /live` | a live pairing's | |
| panel | `POST /term` | a live pairing's | Pane id `%\d+`, listed in the last frame. Ruled 2026-12-04 where decision 8 is silent: the body is `{"pane": "%<n>"}` and nothing else, `Content-Type: application/json`; the last frame is the last snapshot the gateway relayed to this phone on any of its `/live` streams since the panel ports last opened, a stream since ended included, and a phone with none yet lists no pane; the pane is a row's `tmux_pane`, which the daemon sets only for a pane of this Mac's default tmux server, as iTerm2's tmux integration names it (`tmuxWindowPane`): a tab's integration counts as that server only when its server's pid (`#{pid}`) is the default server's, so a second server here (`tmux -L`) or a machine elsewhere that shares this Mac's short name names no pane. Ruled 2026-12-04: the row also carries that server's socket (`tmux_socket`, its `#{socket_path}`), and the gateway attaches with `tmux -S` to it, so the gateway's own environment never decides which server it reaches; the phone names the pane alone, and the socket reaches it in the frame unchanged, since the gateway relays the daemon's frames byte for byte and a row already carries its folder's path. A last snapshot that is not a list of groups of rows, or that names a pane without an absolute socket (no NUL, 103 bytes at most) or under two sockets, lists no pane, and the gateway's log says so. Refused: any other body 400 `malformed body`, a pane id not `%\d+` 400 `malformed pane`, a pane not in that frame 404 `no such pane`, a fifth terminal while four are attached 409 `this phone already has four terminals`, no tmux at `/opt/homebrew/bin`, `/usr/local/bin`, `/opt/local/bin` or `/usr/bin` (the daemon's order, looked for each time the panel ports open) 503 `tmux not found` |
| panel | `WS /term/<id>/ws` | the terminal's pairing | Ruled 2026-12-04 where decision 8 is silent: another pairing's terminal id, an unknown one and one already ended each get 404 `no such terminal`, a second socket on one terminal 409 `this terminal is already open`, and a tmux client that cannot start 503 `the terminal could not start`. The attach never starts a tmux server (`tmux -N`), since a server that starts runs the user's tmux config, its `run-shell` lines and plugins, from the gateway: a pane whose server has gone gets the socket's 101, tmux's own line, `no server running on <socket>` where a socket file was left behind or `error connecting to <socket> (No such file or directory)` where none was, and a close with 1000 `exited`. Each message comes whole in one frame of at most 64 KiB; a fragmented or longer frame, or a text message other than the resize, closes the socket with code 1008 and a reason naming it (`message refused`, `not a resize`, `size out of range`); a pong the phone sends unasked is a heartbeat, which the gateway ignores (RFC 6455 §5.5.3). The gateway pings the phone every 15 s, and a phone that sent nothing, a pong or any other message, in a whole period since the last ping has gone, off the network or asleep: the socket closes with 1001 `no answer`, so such a phone holds its tmux client, the window's size and its place for 35 s at most: 30 s to be found gone, then at most 5 s waiting for a close it does not take. Like `/live`, the socket stays open through another phone's Forget: each input message reaches the PTY only while phone access is active and the terminal's pairing is live, read right before the write, and a refused one closes the socket with 1008 `phone access changed`. Its own Forget, a suspension, a Reset, Off and the stop close the socket and end its tmux client, and end a terminal of that phone whose socket never opened; the pane and its server stay. Off, a Reset and the stop close the ports under the socket, so, as with `/live`, its connection ends with no close message, and a phone that comes back after an On lists no pane until a snapshot reaches it again. The pane's end: the tmux client shows the pane's window, so it stays on when the pane closes beside another pane of the window, and the gateway looks for the pane every second (`display-message -t <pane>`, 5 s at most) and closes the socket with 1000 `exited` once the server no longer has it, or with 1000 `another pane picked` once the phone's own client is on another pane (`list-clients`, by its pid). Until then the phone's keys go to that pane (decision 7). The socket's end, from either side, ends the tmux client. The phone's own tmux session goes too, or stays while iTerm2 links its windows (§5 item 2), so a phone attaches a terminal once, and a client that died before tmux set its session's option leaves no session |
| panel | `GET /`, `/pair` and `/pair/*`, `/phone` and `/phone/*`, `OPTIONS`, anything else | | Refused; no page fallback, no CORS headers, ever |

The list is exact: a route the panel gains later reaches the phone only
when it is added here. `Sidebar.route` also refuses `/phone` and
`/phone/*` for any caller that is not the Mac, so the matrix is not the
only guard on pairing management.

"A live pairing's" means: the handshake passed against the panel trust
store, and the SHA-256 of the peer certificate
(`getpeercert(binary_form=True)`) equals a live pairing's (§2). That
exact check runs on every request, whatever the handshake said: a trust
store that ever held a CA-capable certificate would admit its descendants
(measured, §1). Until 2026-12-01 the pairing's node also had to be the
node the peer address mapped to in the identity watch's last
`tailscale status --json`, read once more on a miss; that lookup goes
with node binding (decision 14).

Every phone response carries `Cache-Control: no-store`. A refusal is a
short JSON error naming the cause (not paired, a source that used up its failed attempts),
never a page.

## 1. Known before the build

Measured on this Mac on 2026-11-05 unless marked otherwise.

- The daemon serves on `127.0.0.1` at an OS-assigned port, mints its token
  at every start (`secrets.token_urlsafe` in `start_serving`), and writes
  `endpoint.json` with port, token and pid. The page reads the token from
  `?token=`; `/live` is a WebSocket the daemon speaks itself.
- Tailscale 1.104.4 here is the standalone build (`io.tailscale.ipn.macsys`),
  whose network system extension runs as root. Its CLI is
  `/Applications/Tailscale.app/Contents/MacOS/Tailscale`, not on PATH.
- Its local API is `127.0.0.1:<port>` (`/Library/Tailscale/ipnport`),
  authenticated by `/Library/Tailscale/sameuserproof-<port>`, which is
  `root:admin` mode 640: admins and root only.
- `status --json` gives the node a stable `ID`. Its `Peer` entries carry
  `UserID`, `Expired`, `Tags`, `TailscaleIPs` and `ID`; `Self` carries
  `UserID` and IPv4 and IPv6 `TailscaleIPs` (2026-11-08).
- `osascript` given no program argument reads its program from standard
  input (its manual), so text sent to its stdin is code unless the program
  is passed with `-e`.
- A listener on an exact address and port with asyncio's options
  (`SO_REUSEADDR`, no `SO_REUSEPORT`) refuses a second exact bind with any
  mix of those two options (`EADDRINUSE`). A wildcard bind on the same port
  beside it succeeds but receives no connection to the exact address while
  the holder lives; once the holder closes, the wildcard bind gets the next
  one. (Same user on both sides, measured on `127.0.0.1`; a second,
  non-admin account has no bind right that user lacks.)
- A server bound to all interfaces on a port answers tailnet traffic to
  that port.
- Any user can read every process's full command line; `/dev/bpf*` is
  root-only; the application firewall is off here; two accounts on this Mac
  have a user id of 501 or more.
- tmux lists panes by tty; the daemon already joins a session's tty to its
  tmux pane (`tmux_pane`) and runs tmux from `TMUX_PATHS`.
- Typing into a pane goes through `type_keys` under `typing_refusal` and
  `prompt_refusal_in`; nothing changes there. A phone terminal types
  straight into tmux, outside those refusals, which is what a terminal is.
- `save_settings` swallows a failed write; nothing here goes through it.
- `~/.config/agents-sidebar` is mode 755 and the home folder is 750 with
  group `staff`; the daemon's umask is 022 (2026-11-08).

TLS, measured 2026-11-08 by the two reviews and after them, on the daemon's
own interpreter (Python 3.10.20, `ssl.OPENSSL_VERSION` "OpenSSL 3.5.7",
`HAS_TLSv1_3` True, no `cryptography` module), in memory (`MemoryBIO`),
with certificates from `/usr/bin/openssl` (LibreSSL 3.3.6):

- A `CERT_REQUIRED` context whose trust store holds a self-signed
  `CA:FALSE` client certificate accepts that client over TLS 1.3 and
  refuses a different self-signed one (`CERTIFICATE_VERIFY_FAILED`) and a
  client with none (`PEER_DID_NOT_RETURN_A_CERTIFICATE`). With two pinned
  under different subjects, either passes. Two pinned under one subject
  admit only the first in the store, unless the context sets
  `VERIFY_X509_PARTIAL_CHAIN`; with it both pass, and an unpinned client
  of the same subject and a certificate signed by a pinned one are still
  refused (measured 2026-11-08).
- A CA-capable certificate in the trust store also admits a different
  certificate it signed.
- `getpeercert(binary_form=True)` equals the pinned certificate's DER byte
  for byte.
- A TLS 1.2-only client is refused (`UNSUPPORTED_PROTOCOL`).
- `num_tickets` defaults to 2. A resumed TLS 1.3 session keeps the same
  peer certificate; a ticket from an old context fails on a rebuilt one.
- Setting `ssl_object.context` in `sni_callback` swaps the certificate and
  trust store but not `verify_mode`: a `CERT_REQUIRED` base still refuses a
  certificate-free client sent to a `CERT_NONE` context, and a `CERT_NONE`
  base admits a certificate-free client sent to a `CERT_REQUIRED` context,
  with or without SNI. Two separately created contexts give the intended
  split.
- Swapping the context on an established connection does not cut it.
- Under TLS 1.3 the client's handshake returns before the server verifies
  the client certificate. A blocking `wrap_socket` server then sends the
  alert (`certificate_required`, `unknown_ca`), which the client reads on
  its first read; an asyncio server, `start_server(ssl=)` or a plain accept
  followed by `loop.start_tls`, closes without sending it, and the refused
  client's first read returns end of file.
- With `num_tickets = 0` the server sends no session ticket; with the
  default 2 it sends two.
- After `load_verify_locations(cadata=<pem>)` on a fresh context,
  `cert_store_stats()` reports `x509_ca` 0 for a certificate made with
  `basicConstraints=critical,CA:FALSE`, for a version 3 certificate with no
  `basicConstraints`, and for one with `CA:TRUE` but no `keyCertSign`
  usage; 1 for a usual `CA:TRUE` certificate and for one made by LibreSSL's
  `req -x509` with no extensions given (a version 1 certificate). Two
  copies of one certificate count once. Garbage raises `SSLError` ("no
  start line"). A certificate signed by the version 3 one without
  `basicConstraints`, or by the `CA:TRUE` one without `keyCertSign`, fails
  verification against it (`CERTIFICATE_VERIFY_FAILED`); one signed by the
  version 1 certificate passes. So `x509_ca` 0 means "can vouch for no other certificate", not
  "says `CA:FALSE`".
- LibreSSL's `req -newkey ec -pkeyopt ec_paramgen_curve:prime256v1` writes
  explicit curve parameters (a 335-byte public key); adding
  `-pkeyopt ec_param_enc:named_curve` gives the standard named-curve P-256
  key (91 bytes). `-days 36500` gives a 100-year certificate.
- asyncio's TLS server calls the protocol's `connection_made` only after
  the handshake, with a default handshake timeout of 60 s (read in the
  3.10 stdlib, `sslproto.py` and `constants.py`), so a cap counted in the
  stream callback does not see handshakes in progress. Counting first works
  on 3.10: a protocol counts the plain connection at accept and keeps it
  paused, `loop.start_tls(transport, protocol, context, server_side=True,
  ssl_handshake_timeout=10)` returns the TLS transport, and a stream
  reader and writer built on that transport carried two requests and
  128 KiB with the peer certificate intact (`StreamWriter.start_tls` is
  3.11 and later; calling `connection_made` twice asserts).

Measured 2026-11-08 for §5, items 2, 3 and 5:

- On tmux 3.8, `attach-session -t %<n>` for a pane that is not its
  window's active pane lands the client on that pane's window but on the
  window's active pane, not on `%<n>`. Selecting the window this way is
  session state: it becomes the current window for every client of that
  session, the Mac's included. Landing on the pane needs a separate
  `select-pane -t %<n>`, which also changes the active pane on the Mac.
- Run with the daemon's own interpreter (the iTerm2 venv's Python
  3.10.20) and its environment (`PATH` of `~/.cargo/bin:/usr/bin:/bin:
  /usr/sbin:/sbin`, `SHLVL=1` from iTerm2's `it2_api_wrapper.sh`), the
  standalone Tailscale binary answers `status --json` with `Self.UserID`,
  `Self.ID` and the peers, `/usr/bin/openssl` runs (LibreSSL 3.3.6), and a
  bind on the tailnet IPv4 address succeeds.
- That binary acts as a CLI only when `SHLVL` is in its environment.
  Without it, it prints `The Tailscale GUI failed to start: The operation
  couldn’t be completed. (Tailscale.CLIError error 3.)` and exits 0. Tried
  one variable at a time against an empty environment, `SHLVL` alone made
  the difference. The daemon runs it with its own environment
  kept, and judges a read by its
  JSON, never by the exit status.
- A 100-character pairing-shaped string sent on stdin to
  `osascript -l JavaScript -e <program>`, with `CIQRCodeGenerator` at
  correction level M, gives a 43-module image: version 6 is 41 modules, so
  CoreImage adds one module of margin on each side. Scaled by 8 with
  white added round it, written as a PNG and returned as base64 on stdout,
  it reads back byte for byte through `CIDetector`.

On the iOS side, measured 2026-11-08: Xcode is installed with Apple
Development signing identities, so the owner's team can install the app.

## 2. The daemon (`sidebar.py`)

- **The Mac's identity.** At first start under the lock below, the daemon
  makes `~/.config/agents-sidebar/phone-identity/` (mode 700), then runs
  `/usr/bin/openssl req -x509 -newkey ec -pkeyopt
  ec_paramgen_curve:prime256v1 -pkeyopt ec_param_enc:named_curve -nodes
  -days 36500 -subj /CN=agents-sidebar -addext
  basicConstraints=critical,CA:FALSE -keyout <temporary key path> -out
  <temporary certificate path>` as argv, with umask 077 in the child, both
  temporary paths in that folder (measured: exit 0, both files mode 600,
  and `load_cert_chain` loads the pair); it `fsync`s both, renames them to
  `key.pem` and `cert.pem`, and `fsync`s the folder. Only paths are arguments; nothing secret ever is. At every start
  both files must exist, be mode 600 and load together
  (`load_cert_chain`); a missing, partial or mismatched pair is the row
  state "this Mac's phone identity is unreadable", and the daemon never
  makes a new identity by itself. The public-key hash for the QR is the
  SHA-256 of the DER SubjectPublicKeyInfo: the base64 body of the PEM that
  `openssl x509 -pubkey -noout -in cert.pem` prints, decoded (91 bytes for
  a named-curve P-256 key).
  **Reset this Mac's identity** removes every pairing (§2, revocation
  order), then makes a new key and certificate the same way.
- **Turning the setting on.** Load the identity. Find the addresses to
  listen on (decision 15): the Mac's IPv4 address on the current local
  network when the owner turned that network on, and, when Tailscale
  runs, the tailnet IPv4 address from `tailscale status --json` (5 s
  timeout). Bind the panel port on each with the panel context
  (decision 11). With no address, nothing binds, no window opens and the
  row says so. With no paired phone, and only when the owner turned the
  setting on (not at a gateway start), open a pairing window. Until 2026-12-01 turning on
  required a running Tailscale backend and an untagged node.
- **A pairing window** has one code and lasts 5 minutes, or longer while
  its request is pending or allowed (decision 4). Opening it binds the
  pairing port on every address the panel port is bound on, with the
  pairing context, and shows the QR; it closes, unbinding the port and cancelling every
  connection already accepted on it, when it times out, when its request
  is denied, expires or fails, when a pairing is written (after the
  waiting poll has its answer), Off, Forget, Reset or a suspension. Failed
  attempts while its code is still unused are counted per source address
  (decision 18): until 2026-12-01 five of them, from anyone, closed the
  window, which on a local network any device could spend. Five per
  source end that source's turn, and no window-wide count stays
  (Settled questions). Once the code is used, a wrong request is refused without
  counting, so no other device can end the owner's pending pairing. Its pending
  request ends with it. The Mac's notice for a pending request carries the number and
  the label and reads "Allow only if your phone shows <number>"; it has
  no Allow button, and a click opens the panel at the row, where Allow and
  Deny are (ruled 2026-12-01). Codes and polling secrets are never logged.
- **What `POST /pair` carries** is checked when it arrives. The label: 1
  to 80 printable characters once control characters and surrounding
  whitespace are stripped, so a blank label is refused (ruled 2026-11-08). The
  certificate: at most 4 KiB, exactly one PEM block (counted in the text,
  since the store counts two copies once), which a fresh context loads
  with `cert_store_stats()` reading `x509_ca` 0, so it can vouch for no
  other certificate (§1). The exact-hash check on every request (the
  matrix) is the guard that admits nothing else; this check keeps the
  trust store free of certificates that could. Anything else is refused
  and counts as a failed attempt. The certificate is stored as received.
- **The address watch** (the identity watch until 2026-12-01). It follows
  the addresses to listen on: the tailnet IPv4 address from
  `tailscale status --json` every 30 s while Tailscale runs, and the
  current local network, known by its router's hardware and IP address, with the Mac's
  IPv4 address on it. An address that appears gets its listeners, one
  that goes loses them, and one that changes is rebound: the panel port,
  and the pairing port only if a window is open. The app finds the Mac
  again by the hostname or Bonjour (decision 16). The local network
  and its address are read every 10 s (Settled questions).
  Until 2026-12-01 the watch also read the owner `UserID`, tailnet name,
  this node's `ID`, name and tags and a peer map of the owner's untagged,
  unexpired nodes; a change of owner, tailnet, node ID or name removed
  every pairing, a paired node that left the peer map lost its
  connections within 35 s, and a tagged or stopped state or a failed read
  suspended phone access. All of that goes with node binding and the
  scope (decision 14). A stopped Tailscale gives no tailnet address, so its
  listeners go, and a failed read does the same: it no longer suspends
  phone access (ruled 2026-12-01). A read with no answer holds the last
  address instead, until the third in a row (ruled 2026-12-05, Settled
  questions).
- **Suspending** is one operation, shared by a failed records write, a
  Reset under way and the gateway stopping (a failed Tailscale read was a
  cause until 2026-12-01; see the address watch): it refuses new phone requests, bumps the admission
  generation, cancels phone actions already dispatched, closes every phone
  connection including both WebSockets, drops requests still waiting for a
  body, ends terminal attaches, and closes the pairing window. It keeps the
  panel port bound, so the port stays held; resuming needs no new bind. Off
  and stopping do the same, and Off also unbinds the panel port.
- **The side-effect check.** Every phone request is admitted under the
  generation current at that moment. Right before any external effect,
  the daemon checks three things: phone access is active, the request's
  pairing is live, and the generation is unchanged. The check sits at the
  effect itself, not only before dispatch: inside the worker thread for
  the routes that hand work to one (`/accounts`, `/update`, `/context`,
  `/github`, `/stop-port`, `/open-port`), since cancelling an await does not stop a thread already
  running. The effects are every write each matrix route makes (a
  setting saved, an account switched, the update's pull and, separately,
  its restart, the statusline installed, the tab status handed over, a
  link made or untied, a review handed to a partner, a port stopped or
  its page opened, a rebuild, a reopen, a context read, a GitHub call), each keystroke a typing action sends (typing yields between
  strokes), a terminal's creation, and each terminal input frame before
  it reaches the PTY. A failed check drops the effect. Input already
  delivered stays delivered. An Allow's write has its own check
  (decision 4), since it has no live pairing yet.
- **The phone ports' order of work:** at most 16 connections across both
  ports that are not yet admitted, counted from `accept`, before TLS
  starts: a protocol counts the plain connection and keeps it paused, then
  `loop.start_tls(..., server_side=True, ssl_handshake_timeout=10)`, and
  the stream reader and writer are built on the returned TLS transport
  (§1); then, on the panel port, the certificate's pairing; the head read
  within 10 s and 16 KiB; the route per the matrix;
  only then the body, within 10 s and 64 KiB. Every refusal or
  cancellation frees its slot, and so does admission, except on the
  pairing port, where nothing is admitted by a certificate: a request
  there keeps its slot until its body is read or its 10 s run out. On the
  panel port an admitted
  WebSocket counts instead against its pairing, at most one `/live`,
  four terminals and one video each (the video ruled 2026-12-04; the phone
  video design). The shared request parser has the same caps, so the
  local listener stops accepting a declared length of a billion bytes too.
  The 16 are counted per listening address (ruled 2026-12-01), so a
  flood on a local network never takes the tailnet listener's slots.
  Each source address also has a cap of its own within them (decision
  18; 4 connections). A device that takes several addresses on a local
  network can still hold all 16 of that network's slots and make the
  panel unreachable there while it does (What remains); it gains
  nothing else.
  On the tailnet address, a Tailscale ACL limiting the two ports to the
  owner's own devices is defence in depth the README recommends; the
  daemon does not depend on it. A local network has no such list.
- **Pairing** follows decision 4's table.
- **Pairing records** live in `~/.config/agents-sidebar/phones.json`, mode
  600, format version 3 (decision 18), one per paired phone (nothing before paired is
  written), each with: pairing id, the certificate PEM and its SHA-256,
  the label the app sent, and created and last-seen times. Format 2 also
  held the phone's node `ID` and the scope the pairing was made in (owner
  `UserID`, tailnet name, this Mac's node `ID` and name); a file of an
  earlier format reads as no pairings and is replaced at once by an empty
  format 3 file, so its certificates leave the disk and every phone pairs
  again, with no migration. A file of a later format fails the load
  loudly, so an Update that rolls the checkout back leaves phone access
  off with the row naming the version, never reading it as no pairings. Loading checks each certificate as at pairing
  and that its hash matches; any mismatch fails the load loudly. One writer
  task performs every write to it, in order, each from the state in memory
  at the moment it runs, so a late write never puts back a pairing Forget
  removed. A write goes to a temporary file in the same folder, which is
  flushed and `fsync`ed, renamed over the old one (`os.replace`), and then
  the folder is `fsync`ed. A failure before the rename changes nothing on
  disk; a failure after it may or may not have landed, and counts as
  uncertain. It does not share `save_settings`. At start, under the lock
  below and before any port opens, the records are rewritten without those
  unused for 90 days; a failed write keeps
  phone access off and shows the error. The panel trust store holds the
  pairings live in memory (decision 13), never one whose write has not
  landed.
- **One daemon owns the state.** Before it reads or changes the records or
  the identity, the daemon takes an exclusive lock (`fcntl.flock` on
  `~/.config/agents-sidebar/phones.lock`), held for its whole run and taken
  again after an update restart's `execv`. A second daemon that cannot take
  it keeps phone access off and says another panel holds it.
- **A failed or uncertain write** suspends phone access and is retried
  every 10 s from the state in memory, until one lands; then phone access
  resumes. The row says a forgotten phone may still be on disk until then.
  Restarts keep the pairings on disk; a Forget that never landed before
  the daemon stopped comes back at the next start (What remains).
- **Revocation order:** Forget (1) marks the pairing dead in memory and
  bumps the generation, so no new request, poll or connection is admitted
  for it and nothing already admitted acts again. The generation is shared
  by every phone, so this also stops the other phones' admitted effects: a
  prompt another phone is typing stops partway. (2) rebuilds the panel
  context without its certificate, so its next handshake fails; (3) at once
  closes that phone's sockets, including handshakes already under way on
  the previous context, cancels its dispatched actions, drops its requests
  still waiting for a body, and ends its terminal attaches (the tmux
  client, never the pane or the server); (4) queues the records write; (5)
  shows the phone as forgotten only after the write lands. A slow disk
  therefore delays step 5, never the shut-out.
- **Stopping** is one idempotent step, for SIGTERM (the existing `stop`
  in `sidebar.py`) and for an update restart (`restart()`, before its
  `execv`): suspend as above and refuse every new pairing change, then
  wait for the writer's active and queued writes to finish (the queue's
  `join`, not its emptiness), within the stop's existing 2 s bound, then
  exit or exec. A second SIGTERM joins the first stop. A failed `execv`
  ends the process rather than resuming service. A write still unfinished
  at the bound is lost with the process; that is the Forget case in What
  remains.
- Every CLI call has a 5 s timeout; a timeout is a failure, never a pass.
  The address watch's Tailscale read is the one exception since
  2026-12-05: its timeout reads no new address, and the address read
  before it is held until the third in a row (Settled questions).
- `/events` rows gain `tmux_pane` (the `%n` id) where known.

## 3. The Mac's row and the app

**The Settings row** (`page.html`, local panel only):

- **States:** off; checking; no address to listen on (neither a local
  network the owner turned on nor Tailscale; the row reads "No device can
  reach this Mac."); port held by another process
  (which port, on which address);
  this Mac's phone identity is unreadable (Reset this Mac's identity…);
  suspended (the cause); pairing (the QR, a countdown, then "A phone asks
  to pair" with its label and number, the instruction to Allow only if
  the phone in hand shows this number and to Deny if it shows none,
  Allow and Deny); saved, waiting for the phone;
  pairing ended (denied, expired or not saved, with Pair another device);
  paired phones (label, last seen,
  Forget each, Pair another device, and Reset this Mac's identity… at the
  row's foot, under the ways in, while no pairing window is open); a Forget
  not saved yet (retrying); another panel holds phone access (the lock,
  §2). The row also carries the control that turns the current local
  network on (decision 15); its text, and what the row shows on a network
  not turned on, are in Settled questions. Until 2026-12-01 the states
  also held Tailscale not installed (with a download link), signed out or
  disconnected, this Mac is a tagged device, no tailnet IPv4 address and
  Tailscale changed (pair again); they go with the tailnet as a
  requirement (decisions 14 and 15).
- **The QR code** carried, until 2026-12-01,
  `agents-sidebar://pair?v=1&a=<tailnet IPv4>&p=<panel port>&q=<pairing port>&k=<public-key SHA-256>&c=<code>`,
  base64url for the hash and the code. Version 2 (decision 16) carries the
  Mac's IPv4 address on the local network, its `.local` hostname, and the
  tailnet IPv4 address when Tailscale runs, beside the two ports, the hash
  and the code; its field names, and which address fields may be absent,
  are in Settled questions. The app does not register the
  scheme with iOS; only the app's own scanner reads it, and parses it
  strictly: no field repeated and no unknown field, `v` equal to 2, `l`
  and `h` both present or both absent, at least one of `l` and `t`,
  dotted IPv4 addresses, a hostname ending in `.local`, two ports from
  1025 to 65535, and the hash and
  the code each exactly 32 bytes and 16 bytes once decoded. It is drawn by macOS's own CoreImage QR generator
  (`CIQRCodeGenerator`), reached through `osascript -l JavaScript -e
  <program>` as argv, where the program is a constant in the daemon that
  reads the string from stdin as data. The string never enters program
  text, and `osascript` never runs without `-e`, which would read stdin as
  the program (§1). The image keeps a 4-module quiet zone (CoreImage's
  output carries one module, so the daemon adds three) and integer
  scaling, is shown only in the local panel's row, and no QR library is
  added. Beat: a vendored JavaScript encoder, which is a new dependency.

**The app** (SwiftUI, in this repository under `phone-app/`, so a panel
change and its native counterpart land together):

- **Pairing.** Scan the QR with the app's own camera view. Make a P-256
  key in the Keychain under decision 10's access control, and a
  self-signed certificate for it with swift-certificates (picked
  2026-11-08 over a hand-written DER encoder): version 3,
  `basicConstraints` critical `CA:FALSE`, extended key usage client
  authentication, valid for 100 years. Connect to the pairing port without
  a client identity, check the Mac's key, `POST /pair`, show the number,
  poll; on paired, open the panel port with the client identity. A code
  already used reads "The pairing code has already been used." with no
  number, so the owner has no number to match and Denies the request on
  the row (decision 14).
- **Finding the Mac** (decision 16). The candidates are the QR's
  addresses, the hostname's answer, and the instances Bonjour finds under
  the saved key hash (`NSBonjourServices` in `Info.plist`, an
  `NWBrowser`); they start together and the first to match the pin wins, 5 s a dial
  (Settled questions). A candidate
  whose key does not match is skipped. When none answers with the Mac's
  key the app reads "Mac not found" and keeps the saved pairing (it looks
  again every 5 s while in the foreground, and on Retry); nothing sends
  it back to the scanner but the owner's Scan again.
- **Local Network privacy** (decision 18). The first dial to a local
  address raises the iOS Local Network prompt, and Network.framework
  reports `.waiting` until it is answered. The app waits through
  `.waiting` for up to 30 s instead of treating it
  as a failure. When Local Network access is denied, the app says so and
  points to Settings.
- **TLS.** Network.framework, minimum TLS 1.3, a verify block that hashes
  the server leaf's SubjectPublicKeyInfo DER and compares it with the QR's
  hash, and no other trust evaluation. The leaf is parsed with
  swift-certificates to get those DER bytes; the Security framework's
  public-key export is the bare 65-byte point, not the 91-byte structure
  the Mac hashes. A mismatch is never a prompt to accept. Until 2026-12-01
  it read "this Mac's identity changed; scan again"; since then a
  candidate with another key reads as "Mac not found" (decision 16), and
  "identity changed" is no longer shown, since a Mac after Reset and a
  wrong host look the same to the app. On the panel port, a handshake that
  completes and then closes before any byte arrives, twice in a row,
  reads "this Mac no longer accepts this device" (ruled 2026-11-08): the
  daemon's asyncio server sends no alert (§1), and a network failure ends
  before the handshake completes. Neither that reading nor "Mac not
  found" drops the saved pairing: both offer Scan again, and only the
  owner's tap removes it. On a local network any device in the path can
  forge those closes (a reset after the client's Finished), so they cost
  the owner a reconnect, never the pairing; after a Reset the owner taps
  Scan again.
- **The panel**, drawn natively from `/live` frames, decoded as
  `page.html` decodes them (each WebSocket text message is server-sent
  event text): cards, Reply, limits, long press for a card's menu, 44 pt
  minimum tap targets, and every action the Mac's panel has, settings
  included. Pairing management stays on the Mac.
- **The terminal**: **Open terminal** on a row with `tmux_pane` sends
  `POST /term` and opens `/term/<id>/ws` in the terminal view decision 6
  picks. **The key bar**: Esc, ^C, Tab, Shift-Tab, arrows, Enter and next,
  because iOS has no Esc or Ctrl key; it sits above the keyboard,
  each key 44 pt (ruled 2026-12-04), in two rows: Esc, ^C, Tab, Shift-Tab
  and next (next window until 2026-12-24), then the four arrows and Enter (ruled 2026-12-05). A row
  shows all its keys when they fit the screen's width; a row that does not
  fit, as at the largest text sizes, scrolls sideways. The view's toolbar
  holds Done and the session's name and no readout of the pane or its size
  (ruled 2026-12-05). VoiceOver names the terminal "Terminal" and reads its
  size as its value ("53 columns by 30 rows"). Send types the text, then Enter, and
  SwiftTerm's build-tool plugin stays with the pinned dependency (both
  ruled 2026-12-05). **The composer** below it is a text
  field where autocorrect and dictation work; Send types its whole text
  into the pane in one message, then Enter, so a prompt for an agent is one
  tap. Text with a line break goes inside a bracketed paste (`ESC [ 200 ~`,
  the text, `ESC [ 201 ~`) whenever tmux asked the app for one, and tmux
  asks every client: measured on 2026-12-05 with tmux 3.8, it sends
  `ESC [ ? 2004 h` as the client attaches and does not follow the pane's
  own mode after that. tmux hands the brackets on to a pane that asked for
  bracketed paste, so its lines arrive as one input and the Enter after them
  submits it; for a pane that did not, tmux takes the brackets away and each
  line break arrives as Enter. The terminal's end-to-end run checks the
  bytes the pane reads both ways. Tapping the terminal itself brings
  up the keyboard for typing straight into the pane, with no autocorrect.
  The view fits the pane to the phone (decision 7): it sends
  `{"resize": [cols, rows]}` as soon as the socket opens, since the Mac
  starts the PTY at 80 by 24, and again whenever its size in cells
  changes. The app speaks the socket's WebSocket itself on the pinned TLS
  connection, opened at the address that answered the `POST /term`, so a
  refused upgrade's status and words come from the reply itself; it masks
  every frame it sends and answers each ping.
- **Dependencies:** swift-certificates, and SwiftTerm 1.99.5 for the
  terminal view (§6, picked 2026-12-05). Nothing else without a ruling.

## 4. Failure modes, written before the code

- The daemon restarts cleanly: it binds the panel port again; paired phones
  reconnect, since pairings outlive restarts, clean or not. A pairing not yet written is gone, and the app says scan again.
- The daemon crashes: the ports are free until the next start. Another
  account or peer may bind one in between; the app refuses it (no Mac
  key), and the next start reads "port held by another process" until it
  is freed.
- A second daemon starts while one runs: it cannot take the lock, and its
  phone access stays off (§2).
- A pairing response is lost or late: a repeated `POST /pair` with the same
  code, secret and certificate gets the same pending id; a repeated
  poll the same state (decision 4).
- The poll's paired answer is lost, or the pairing port closes under a
  poll: the app tries the panel port. A first request answered means
  paired; a handshake closed before any byte, twice, means scan again.
- A Forget, Off, Reset or suspension lands while an
  Allow's write is in flight: the write may land, but the request has
  expired, so it is not paired; phone access stays suspended until the
  writer has rewritten the records without it, and the row says the
  pairing was not saved.
- Forget meets a slow or stalled disk: the phone is shut out before the
  write starts; the row shows the phone as forgotten once the write
  succeeds. If it fails, phone access stays suspended and the write is
  retried every 10 s until it lands (What remains, for a stop before
  then).
- The Mac switches Tailscale profile, account, node or name: until
  2026-12-01 that ended everything within 35 s and asked for a new scan.
  Now it changes, at most, the tailnet address (decision 14).
- A paired phone's node is removed, expires, is tagged or changes owner:
  nothing happens; the phone keeps working wherever it reaches the Mac,
  until Forget (decision 17).
- This node's tailnet IPv4 address changes: the daemon rebinds. On the
  local network the app finds the Mac by its hostname or Bonjour; away
  from it, the QR's tailnet address no longer answers and the app reads
  "Mac not found" only until a connection on the local network brings
  the new address (Settled questions, the app's search).
- The Mac's address on a local network changes, or another host takes its
  old address: the daemon rebinds; a host at the old address cannot
  present the Mac's key, so the app skips it, finds the Mac by the
  hostname or Bonjour, and keeps its pairing.
- The Mac joins a local network the owner did not turn on: it listens
  there on nothing but the tailnet address, if Tailscale runs; a phone on
  that network alone reads "Mac not found".
- Tailscale is stopped at start: no tailnet address. With a local network
  turned on, the Mac listens there; with none, nothing binds, the row says
  so and the watch retries every 30 s. Stopped later: the tailnet
  listeners go, and a failed read does the same; until 2026-12-01 phone
  access was suspended instead.
- Tailscale does not answer a read within 5 s, as on a loaded Mac: the
  tailnet listeners and every connection on them stay, and the row says
  the address is held and how old it is. The third such read in a row
  closes them (ruled 2026-12-05; until then the first did).
- The attach runs with `TMUX` in its environment: tmux refuses with
  "sessions should be nested with care" (seen on the test rig when it was
  started from a tmux pane); the child's environment drops `TMUX` and
  `TMUX_PANE`.
- The Mac is locked: the terminal reads the PTY, Buddy's video and typing
  keep working, and custom voxl keeps streaming (§7). A display that sleeps
  without a lock is untested. System sleep stops everything.
- Tailscale missing, signed out, disconnected, or this node tagged: there
  is no tailnet address to listen on; a turned-on local network still
  gets its listeners. A tagged node is one more address (decision 14).
- The identity files are missing or damaged: the row says so; nothing
  binds until **Reset this Mac's identity**.
- A pairing code expires or is used, or Allow is not clicked within 2
  minutes, or Deny is: the app shows "scan again"; the window closes and
  the row offers **Pair another phone** for a new code.
- The phone's Tailscale is on another account, or the phone is tagged:
  until 2026-12-01 the app got the "another account" refusal. Now the
  phone is admitted on its certificate alone, like any device that
  reaches a listener (decision 14).
- The phone is on no network the Mac listens on: no candidate answers, or
  a hostile network answers without the Mac's key and the app skips it;
  the app reads "Mac not found" and keeps its pairing.
- Another device on the network uses the code before the owner's phone:
  the owner's phone reads that the code was already used and shows no
  number; the row shows the other device's request with its number, and
  the owner Denies it (decision 14).
- One device on the network opens many connections or sends wrong codes:
  the per-source caps stop it before it holds every slot or spends the
  window's attempts (decision 18).
- The phone has not answered the Local Network prompt: the dial waits in
  `.waiting` up to the app's deadline. Local Network access denied: the
  app says so and points to Settings (decision 18).
- The local network isolates its clients, or puts the phone on another
  subnet: no candidate answers and Bonjour does not cross; the app reads
  "Mac not found" there.
- The app is deleted, or the phone's key is lost: the app has no identity;
  Forget the phone on the Mac and pair again.
- The phone locks or the app goes to the background: the `LAContext` is
  invalidated; coming back asks Face ID once, then reconnects.
- A tmux pane closes while attached: the tmux client shows the pane's
  window, so it stays on while another pane of the window remains; the
  gateway looks for the pane every second and closes the socket with 1000
  `exited`, and the terminal says so.
- Another pane of the window is picked while attached: the phone's keys go to
  that pane until the socket closes with 1000 `another pane picked`, within
  about a second, and the terminal says so.
- Two phones: each has its own pairing, Forget and terminals.

## 5. Checks before the build

1. Done: exact and wildcard binds beside a held port, the local API's
   proof file (§1, 2026-11-05); the TLS behaviour of §1 (2026-11-08).
2. Done (§1, 2026-11-08): `attach-session -t %<n>` lands on the pane's
   window but not the pane, and both moves show on the Mac's client of
   that session. Settled: the attach makes a session of the phone's own,
   grouped with the pane's, since the current window belongs to a session.
   Since 2026-12-20 that session can outlive its terminal. Measured on tmux
   3.8a: when a session ends, tmux writes `%window-close` for each of its
   windows to every control client whose session still links that window,
   and iTerm2 closes the tab though the window lives on. So the gateway
   removes the phone's session only while no control client links its
   windows, looks again every 5 s while one is kept, and gives a kept one
   to the next terminal. It keeps one only in the ordinary setup. With
   `destroy-unattached` at `keep-last` or `keep-group`, tmux would end the
   pane's session on detach beside a kept one; with `detach-on-destroy` at
   anything but `on`, it would move iTerm2 onto the kept one when that
   session ends; and where a session outside the tmux group links one of the
   windows, a kept one would go on running the programs of a session that was
   ended. There the phone's session ends with its terminal and iTerm2's tabs
   go, as they do when the look at the open takes over a second or fails,
   since the gateway cannot tell then. The gateway tells its sessions by a
   session option it sets, `@agents-sidebar-phone`, so a session renamed from
   a pane stays its own, and only the other sessions' settings count. Ruled over attaching to the pane's own session, which moves the Mac's
   view, over making iTerm2 open the windows again, which brings them back as
   separate windows, and over drawing the pane without a tmux client.
3. Done (§1, 2026-11-08): the daemon's process can run the Tailscale CLI
   and `/usr/bin/openssl`, and bind the tailnet IPv4 address, as long as
   `SHLVL` stays in the CLI's environment.
4. Tailscale's App Store build: its CLI path, and that `status --json` is
   readable from the daemon.
5. The CoreImage QR through `osascript -l JavaScript -e`, scanned by the
   app. Mac half done (§1, 2026-11-08): it reads back byte for byte
   through `CIDetector`; the app's scan waits for the app.
6. On the iPhone: a Keychain P-256 key with user presence, wrapped with a
   swift-certificates certificate as a `SecIdentity`, works as a
   Network.framework TLS 1.3 client identity against the daemon's context;
   one `LAContext` covers several handshakes without a second prompt; the
   verify block sees the Mac's leaf before the client identity is sent;
   the app's public-key hash of the Mac's certificate equals the daemon's.
7. On the iPhone, the terminal benchmark of §6.
8. Quitting iTerm2 with the daemon running: whether the script gets
   SIGTERM and time to stop (§2, stopping) before anything stronger. The
   2026-11-03 restart of the Mac left no "daemon exit:" line in
   `daemon.log`, so at least that path ended the daemon without its stop.
9. Our own video's native decoder on the iPhone, before video is built
   (§7).
10. Local Network privacy on the Mac (2026-12-01): whether it gates the
    gateway, a launchd agent, registering a Bonjour service or accepting
    connections on a local address, and whether macOS prompts for it.
    Measured 2026-12-03 on a Mac mini with macOS 27.2.1: a LaunchAgent in
    the user's GUI domain, running a CPython 3.12 interpreter, registered
    `_agents-sidebar._tcp` through `DNSServiceRegister` on its Ethernet
    interface with no error and under the name it asked for, bound that
    interface's IPv4 address, and accepted a connection from another Mac
    on the network, which browsed and resolved the service; no prompt
    appeared. Unmeasured: the gateway's own interpreter under its own
    agent, and the Mac that runs it, so the row's "Bonjour could not
    register" reading stays (Settled questions).
11. On the iPhone (2026-12-01): the Local Network prompt on the first dial
    to a local address, how long `.waiting` lasts while it is up, what a
    denial looks like to Network.framework, and an `NWBrowser` finding
    the Mac's service by its key hash.
12. On the iPhone (2026-12-01): what the `.local` hostname resolves to
    (IPv4, IPv6 link-local or both) on the local networks the owner uses.
13. On the Mac (2026-12-01): the default route and its gateway's ARP
    entry while a full-tunnel VPN or a Tailscale exit node is on.
    Measured for a full-tunnel VPN on 2026-12-02: the VPN's `utun`
    holds the default route with no gateway; the Wi-Fi's configd service
    still names its router's IP and hardware address in its network
    signature, and the VPN's services carry none. `arp` answers from a
    shell but prints nothing to a Python-rooted process (Settled
    questions, Why not `arp`). A Tailscale exit node is unmeasured.

## 6. The terminal view, by benchmark

The app's terminal view is picked by measurement on the iPhone, between
two candidates (ruled 2026-11-08: "benchmark them both first"):

- **SwiftTerm** (MIT, maintained; v1.15.0 built on 2026-07-21, and 1.99.5,
  which GitHub marked Latest on 2026-12-04 and the benchmark built): a VT100
  and xterm emulator with a ready iOS view that takes bytes, which SSH
  clients on iOS already use for remote sessions.
- **libghostty-vt**: Ghostty's terminal core as a zero-dependency C and
  Zig library with no renderer and no PTY. The app feeds it bytes
  (`ghostty_terminal_vt_write`), sends its replies back through a write
  callback, encodes keys with its key encoder, and draws cells from its
  render-state API; the ghostling demo does this in one C file with a 2D
  renderer. Costs: a renderer of our own, a Zig 0.16 build of the library
  for iOS, and a young C API. The GhosttyKit framework built for the
  macOS terminal app Claide has iOS slices but only Ghostty 1.2.3's
  process-spawning backend, which iOS does not allow.

The benchmark runs both on the iPhone, release builds, attached through the
real daemon, over the local network and the tailnet, to a scratch tmux pane, and records: time to the
first prompt frame; a heavy-output workload's throughput and dropped
frames; CPU and memory while streaming and idle; the bytes Esc, Ctrl-C,
arrows and the key bar send; Claude Code's and Codex's prompt, menus,
streaming output and multiline edit drawn correctly; the iOS soft keyboard;
locking the phone and coming back; app size; and the build steps each
needs. The browser benchmark of 2026-11-05 (`.cs/local/term-bench/`, session
files, not in the repo) found that tmux paces output to all clients at
once, so delivery speed alone did not separate engines; drawing and input
are where these two can differ.

**Picked 2026-12-05: SwiftTerm 1.99.5, drawn with Metal**, with Core
Graphics one constant away in the app's code, not a setting the owner sees.
The benchmark's one iPhone run (iPhone18,4, iOS 27.3, Release, five rounds,
`phone-app/Bench/RESULTS.md` on the `phone/term-bench` branch) rests the
pick on these medians:

- While Claude Code streamed at its recorded pace, no engine missed a frame,
  and in-process CPU was 3.57% of one core for SwiftTerm with Metal, 9.88%
  for libghostty-vt and 11.8% for SwiftTerm with Core Graphics.
- Every engine's screen text matched tmux's own capture on all 16 engine and
  screen pairs; first frame at Claude Code's prompt was 33.3 ms with Metal,
  33.2 ms with Core Graphics and 34.2 ms for libghostty-vt.
- libghostty-vt parsed tmux's stream of `seq 1 200000` 1.9 to 3.1 times
  faster (78.2 against 40.8 MB/s first in a round), and on screen took
  66.6 ms for its 4.82 MB where SwiftTerm took 97.3 ms with Metal and 114 ms
  with Core Graphics, with no frame missed by either SwiftTerm view.
- libghostty-vt comes with no view: its renderer, selection, soft keyboard,
  input method and accessibility would be the app's to write, and it builds
  with Zig 0.17 from a cloned release tag. SwiftTerm builds with the app.
- Metal's memory on the iPhone is the open cost: the suite's process read
  59.2 MB idle with Metal against 32.5 MB with Core Graphics, with every
  workload's view mounted in one process, so one terminal's figure is
  unmeasured. Core Graphics becomes the default if a run of one terminal
  shows Metal's streaming footprint far above it, or energy readings show
  the GPU work cancelling the CPU saving.
- SwiftTerm encodes the arrows from the cursor-key mode and has no encoder
  for Esc, Ctrl-C, Tab, Shift-Tab or Enter; the app sends xterm's bytes for
  those (`1b`, `03`, `09`, `1b 5b 5a`, `0d`), as the bench's key check
  recorded, and the arrows' (`1b 5b` or, in application cursor mode,
  `1b 4f`, then `41` to `44`) for the key bar too.

SwiftTerm's package pulls swift-argument-parser, swift-png and swift-png's
`h` into the resolved pins, for targets and platforms the app does not
build, and
its build-tool plugin needs `-skipPackagePluginValidation` on an
`xcodebuild` command line.

## 7. Custom voxl, measured

Prototyped 2026-11-05 in `.cs/local/voxl-proto` (session files, not in the
repo): voxl patched to capture one iTerm2 window by window id, with an
optional crop in points, video only (`--read-only`). The patch is 222 lines
across four files; input is untouched, and typing would go through the
daemon's iTerm2 send-text.

| Question | Answer |
|---|---|
| Only the iTerm2 window | Yes; another window covering it does not show |
| One pane | Yes, cropped to the pane's frame from iTerm2's API |
| A background tab | No: a tab has no pixels until selected (Buddy shows it) |
| Readable at 390 px | Pane crop yes, about 11 CSS px text; whole window about 6 |
| Cost while streaming | 41% of a core for the window, 21% for a pane |
| Bitrate | 826 kbit/s window, 342 kbit/s pane |
| Locked Mac | Keeps streaming live through a 30 s lock |

The cost is high because the iTerm2 window repaints 46 to 60 times a
second even when nothing changes, likely the status bar's CPU graph, and
voxl encodes every frame. In the app, the H.264 stream needs a native
decoder instead of voxl's WebCodecs page; §5.9 checks it before video is
built.

## 8. Tests

Each daemon case drives the real ports over real sockets with real TLS.

- **Identity** (rewritten 2026-12-01, decision 14): one paired
  certificate is admitted on the local network address and on the tailnet
  address alike, from any source address; no request reads
  `tailscale status --json` for admission; a change of Tailscale account,
  tailnet, node ID or node name removes no pairing; a change of this
  Mac's local or tailnet IPv4 address rebinds the panel port on the new
  address and leaves none on the old.
- **A Tailscale read with no answer** (2026-12-05): one read that does
  not end in its 5 s keeps the address and says when it was read; the
  third in a row gives it up, and a good read between starts the count
  again; an answer with no address gives a held address up at once; an
  address that changed meanwhile is the one read, and the listeners move
  to it; a first read with no answer, a Tailscale put back after it went
  missing, a watch a Reset started again and listeners closed while the
  address was held open nothing; on the row,
  Tailscale's line says the address is held and its age, and an answer
  without `tailnet_held` is refused.
- **Client certificate:** absent, unpinned, or from a forgotten pairing:
  refused. A certificate signed by a CA-capable certificate placed in
  the trust store passes the handshake and is refused by the exact check.
- **TLS:** a TLS 1.2 client is refused on both ports; no session ticket is
  issued; the pairing port asks for no certificate and the panel port
  requires one whatever SNI the client sends; a refused certificate's
  client sees the handshake complete and the connection close before any
  byte.
- **Panel routes:** every route in the matrix answers a live pairing; `GET
  /`, `/pair`, `/pair/<id>`, `/phone`, a `/phone/*` path, `OPTIONS`, a
  wrong method on a listed path and an unlisted path are refused, and
  `Sidebar.route` refuses `/phone` and `/phone/*` from a phone caller;
  every response carries `Cache-Control: no-store` and no CORS header, and
  a refusal is JSON. For each matrix `POST`, a Forget that lands after the
  request is dispatched stops its effect, including one running in a
  worker thread (an account switch, an update's pull, and the update's
  restart after its pull).
- **Pairing port:** closed outside a window; refuses every path but
  `POST /pair` and `GET /pair/<id>`; a connection accepted before the
  window closes, a partly received `POST /pair` and a waiting poll are
  each cancelled when it closes, by expiry, Deny, Off or a suspension.
- **What `POST /pair` carries:** garbage, two certificates, two copies of
  one certificate, over 4 KiB, a usual `CA:TRUE` certificate, a version 1
  certificate, a label that is empty, only whitespace, over 80 characters
  or all control characters: refused and counted as a failed attempt. A version 3
  certificate without `basicConstraints`, and one with `CA:TRUE` but no
  `keyCertSign`, are accepted, and a certificate either one signed is
  refused at the handshake.
- **Pairing states:** a used code, an expired code, failed attempts from
  one source up to its cap (that source is stopped, and a pairing from
  another source still succeeds; 5 per source, no window-wide count), two concurrent
  redemptions (exactly one wins); a code used at 4:30 of the window keeps
  the window open until its request's 2-minute deadline; Deny, expiry and
  a failed write each close the window; a
  repeated `POST /pair` with the same code, secret and certificate
  gets the same pending id, and with anything else is refused without
  counting, so five such requests leave the window and the pending
  request alone; Deny, and the 2-minute deadline in pending and allowed; Allow
  refused from either phone port; a poll with another pending id's secret
  refused; an Allow whose write fails before the
  rename leaves nothing on disk, and one that fails after it is gone from
  disk once the next write lands; a restart before the write drops the
  request; after paired, the window is closed and the certificate's first
  handshake on the panel port succeeds, and before the write lands it
  fails; a Forget, Off, Reset or suspension that lands before
  Allow's write is queued, before it starts, and while it runs each leave
  the phone unpaired, and in the last case the records are rewritten
  without it before phone access resumes; a write that lands after the
  2-minute deadline pairs nothing; the row reads "saved, waiting for the
  phone" until the phone's first request, then "paired"; codes and polling
  secrets appear in no log line.
- **Revocation:** Forget closes an open `/live` socket and a terminal socket
  within a second while the records write is held blocked; the forgotten
  certificate's next handshake fails, and so does one already under way on
  the previous context; another phone's typing stops partway, since the
  generation is shared; a POST admitted before Forget whose
  body arrives after it does nothing; a terminal input frame after Forget
  never reaches the PTY; the attach child ends; writes run in order, and an
  Allow's write queued before a Forget never brings the forgotten pairing
  back; a failed or uncertain write suspends phone access and is retried
  until it lands, after which phone access resumes; a SIGTERM and an update
  restart each wait for the writer's queue within the 2 s bound, and a
  second SIGTERM joins the first; a failed `execv` ends the process; a
  second daemon cannot take the lock and leaves phone access off; Off
  closes everything; records unused for 90 days are
  gone before any port opens; a format 2 file reads as no pairings and is
  replaced at once by an empty format 3 file; the records file is replaced, never partly
  written; a record whose certificate does not match its hash fails the
  load.
- **Suspension** (a failed `status --json` read, a stopped node and a
  tagged node were cases until 2026-12-01; a failed read now only drops
  the tailnet listeners): a failed write and a Reset under way each close both
  WebSockets and every terminal, refuse
  new requests, close the pairing window, and keep the panel port held. A
  suspension that lands after a POST's action was dispatched, and one that
  lands between two strokes of a typing action, each stop every effect
  still to come; an Allow whose write would start after a suspension pairs
  nothing.
- **Caps and deadlines:** sixteen connections held mid-handshake across
  both ports refuse a seventeenth; one source address at its own cap is
  refused while another source still connects; a handshake that stalls is dropped at
  10 s and frees its slot, as does a failed or cancelled one; two phones'
  admitted `/live` sockets and terminals leave the sixteen slots free; a
  second `/live` or a fifth terminal from one phone is refused; every
  response closes its connection; an oversized head, an oversized body, a
  slow head, a slow body; a CLI call that hangs times out as a failure.
- **Ports and identity files:** a held port leaves it unbound and the row
  naming it; no wildcard, loopback or IPv6 bind; one pair of listeners per
  address, none on a local network the owner did not turn on, and the
  tailnet address only while Tailscale runs; a failed bind of the
  pairing port leaves the window unopened with the cause on the row; a
  first start makes the identity, and a missing, partial or mismatched one
  later is reported and never replaced by itself; the key file is mode 600
  from its creation; Reset forgets every phone before the new key exists,
  and a Reset whose write fails leaves phone access suspended; a
  certificate re-issued for the same Mac key keeps every pairing.
- **Local networks:** a phone's `/settings` save naming `phone_networks`
  gets 403 and saves nothing; a phone's `GET /settings` and the answer to
  its save leave the list out; from recorded `scutil` output, behind a VPN
  that holds the default route the Wi-Fi's router is read, of two Wi-Fi
  or Ethernet services the one `scutil --nwi` lists first, and a Mac with
  no Wi-Fi or Ethernet, or none whose signature names a router, reads no
  local network with its cause; a service that cannot be read is passed
  over; a router hardware address that is malformed, all zeros, broadcast
  or multicast, a signature router that differs from the service's
  `Router`, unequal address and mask lists and two of the Mac's addresses
  in the router's subnet each pass the service over with its cause; an
  unreadable `--nwi` line fails the read; Turn on for a network that is no longer the
  current one gets 409; a failed read drops
  the local listeners; Turn off ends `/live` and terminals that arrived
  on that address and keeps the tailnet ones; a window refused with no
  address; the QR redrawn with the same code when an address changes; the
  Bonjour record registered only on a turned-on network's interface and
  withdrawn on Turn off and Off; a gateway start with an older records file
  replaces it with an empty one and opens no window; a later format fails
  the load. The per-source caps: one source's cap over real loopback sockets;
  that a second source is counted apart is tested on the counting table,
  keyed by address, with exact values, since a second source address on
  one Mac needs an interface alias (root).
- **Terminals:** a pane id that is not `%\d+` or not in the frame; a
  terminal id from another pairing; an unattached terminal ended after
  30 s; the attach's environment without `TMUX`; argv never joins the
  pane; bytes typed reach the pane and its output comes back as binary
  messages; a resize outside the limits, or any other text message, closes
  the socket; the pane's attach ending closes it with code 1000 and
  `exited`; the Mac's pane returns to full width when the phone leaves.
- **QR:** a payload holding quotes, backslashes and `*/` comes back from the
  QR decoded byte for byte, and `osascript` never runs without `-e`; the
  app's parser refuses a repeated or unknown field, a version other than
  2, a malformed address, hostname or port, `l` without `h` or `h`
  without `l`, neither `l` nor `t`, and a hash or code of the wrong
  length; IPv6 answers from the hostname and Bonjour are never dialled.
- **On the iPhone:** pairing end to end; Face ID once per app open across
  several reconnects, again after the app returns from the background, and
  no connection without it; Forget while a terminal is open; a forgotten
  phone reading "no longer accepts this device" with the pairing kept until
  Scan again; a Mac after Reset reading "Mac not found" with Scan again; a host with another key at a saved address
  reading "Mac not found" with the pairing kept; the Mac found again by
  its hostname and by Bonjour after its local address changes; the first
  pairing succeeding while the Local Network prompt is answered, and a
  denial reading as a pointer to Settings; the §6 benchmark.

## 9. Docs

README: a "Phone" section under the experimental settings: what reaches the
phone and what does not; that it works on the local networks the owner
turned on and, when Tailscale runs, on the tailnet, straight to the Mac
over TLS with both ends pinned, through the owner's own build of the app;
that the Mac advertises itself by Bonjour on those networks; to Allow only
when the phone in hand shows the row's number; a Tailscale ACL limiting
the two ports to the owner's devices as defence in depth on the tailnet;
that a Forget that fails to save is retried and, if iTerm2 stops first,
comes back, so Forget it again or Reset this Mac's identity (until
2026-12-01 it said to remove a lost phone from the tailnet too); that a
backup holds the Mac's key, usable on any network, and Reset this Mac's
identity; pairing and Forget; that the phone can do everything the Mac's
panel can, Update included. The privacy section gains the identity read,
the pairing records, the identity files and the lock file; since
2026-12-01 the Tailscale read is the tailnet address alone, and the
section gains the local network read and the networks turned on.

The README's Phone and privacy text and `docs/usage.md`'s Phone access
section describe the shipped, tailnet-only behaviour until the local
network route is built; they change with the code, not with this
amendment (2026-12-01).

## 10. The phone gateway process

Ruled 2026-11-09: phone access (the two TLS ports, pairing, the Mac's
identity, the records and their lock, the Tailscale identity watch (the
address watch since 2026-12-01), and terminals) leaves the iTerm2 API daemon for its own process, the gateway,
on its own Python. The panel stays in iTerm2. Three bugs of slice C3 came
from sharing the daemon's process (Off waiting on the rebuild, a half-built
frame pushed by a phone change, teardown inside the bridge), and iTerm2's
Python 3.10 hid two High bugs of slice C1. Wherever §2 says the daemon owns
phone state, the gateway owns it; the daemon keeps every effect, iTerm2,
and the page.

**What crosses the boundary.** Two guarantees of §2 rested on one process:
the side-effect check (each effect of a phone request reads the phone's
admission in memory right before it runs, on the loop, in worker threads
and before every keystroke) and revocation's step (3), `task.cancel()` on
the work held under a pairing. A request forwarded with the page's token
would read as the Mac and pass every Mac-only guard and every check, so the
gateway never uses the page's token (decision 5).

**The lease.** Each phone request the gateway forwards, and each phone's
`/live`, is one connection to the daemon. The gateway holds it open while
the request is admitted. The daemon's asker for that request,
`FromGateway`, owns a duplicate of the connection's descriptor, and its
`admits()` is the daemon's own `phone_access` flag and then a non-blocking
peek of that descriptor: no data waiting means admitted, end of stream
means revoked or the gateway gone. `_effect`, `AdmissionCheck` and every
effect site stay as they are. The peek needs no loop turn and no lock, so
a worker thread refuses even while the daemon's loop is blocked. Nothing
closes the asker's descriptor explicitly: each check that can still run
holds the asker, so the descriptor's number cannot be reused under it.
A lease belongs to the phone's pairing, not to its connection: a phone that
hangs up, or a move of the ports to a new address, leaves the work the
daemon started for it running. A phone holds at most 8 forwarded requests
at once, and a ninth is refused with 503; a second `/live` from one phone
is refused with 409. The gateway waits 900 s for the daemon's answer, then
ends the lease with 504, and as long again for the work after an answer.
That bounds a daemon that stopped answering,
and is not the lease timeout ruled out below: a stopped gateway still keeps
its admitted requests running.

**Revocation.** Each revocation shuts the write side of leases,
synchronously, before its own answer is written. A lease already shut, or
whose daemon end has closed, raises `OSError`, which counts as shut. Forget of any phone
shuts every request lease (every phone's in-flight effects stop, as ruled
2026-11-05) and the forgotten phone's `/live`; other phones' `/live`
streams stay open, as they do today. A new suspension cause, Off,
EndScope, Reset and the stop step shut every lease, `/live` included.
CutNode shuts only that
node's leases and leaves the generation; a shut lease stays at end of
stream, so a node that qualifies again never reopens a request that began
before the cut, and its new requests stay refused until it qualifies.
EndScope and CutNode go with node binding and the scope (decision 14);
a new suspension cause, Off, Reset and the stop step still shut every
lease.
End of stream also cancels the tasks the daemon holds under that lease.
Measured 2026-11-09 (the measurements of step 0, 2000 of 2000 rounds on
CPython 3.10.20, 3.12.16 and 3.15.0): the peer's peek reads end of stream in a worker thread
as soon as `shutdown(SHUT_WR)` has returned in the other process, with the
peer's asyncio loop blocked, and still does after the peer closed its
original descriptor. A process killed outright gives the same reading once
it is gone. One peek costs about a microsecond. A microsecond window remains between a check and its
effect, on loop routes too; the fence holds: no effect whose check begins
after the revocation is marked runs. A gateway that is stopped or stalled
marks no revocation, so its admitted requests keep running until it
recovers; Off from the Mac is enforced by the daemon's own flag either way.

**The link.** Two Unix domain sockets, counted as loopback, in `~/.local/share/agents-sidebar/link/`, a real directory owned by
the user with mode exactly 0700, checked with `lstat` before any bind or
connect. `daemon.sock`, the daemon's: leases and one presence connection.
`gateway.sock`, the gateway's: the page's `/phone*` routes, `POST /switch`,
`GET /hello`. Each binder holds a lock file in the folder before it
removes a stale socket and binds; each accept checks the peer's user id.
No token, nothing in argv, no Host or Origin check. Another account cannot
enter the folder and finds no port to hold; a process of the same user
gains less than the page token it can already read.

**Presence.** The gateway keeps one connection to the daemon open for its
life and sends its version, protocol, row revision and any pending pairing
request (label and number, never the window code) on every row change. The
daemon bumps `phone_rev` on every message and when presence starts or ends,
and posts and withdraws the pairing notice through its own notifier. The
notice has no Allow (ruled 2026-12-01): a requester picks its own label,
so an "iPhone" that used the code first looks like the owner's, and the
number is checked against the phone in hand on the row, under the row's
words; a click on the notice opens the panel at the row.

**The row, `/phone*` and `phone_access`.** The page keeps one origin and
one token: the daemon forwards `/phone*` to the gateway from a worker
thread, with a deadline. Three statuses join the row's closed set, made by
the daemon alone: `gateway_unreachable`, `gateway_mismatch` (protocol
skew; leases are refused until it clears) and `link_held` (another panel
holds the link). `phone_access` stays in the settings file with one
writer, the daemon, whose save becomes atomic. `POST /settings` saves,
sets the daemon's flag, then posts `/switch`; the gateway reads the file at
start, on each `/switch` and on each daemon `/hello`. The setting never
passes through the rebuild.

**Lifetime.** Always running: a launchd agent with
`RunAtLoad` and `KeepAlive`, `SHLVL=1` and a fixed `PATH` in its
environment, logging to the status folder. It holds about 28 MB resident
when idle. While Off it binds no port and
opens no identity, and holds the records lock for its whole run, so Reset
works in every state; launchd and the gateway's link lock keep one
gateway per user. This replaces "Off releases the lock" (§2). A gateway
that cannot start does not exit for `KeepAlive` to restart it every 10 s:
an unreadable or undecodable `VERSION`, a refused link folder, a
`gateway.lock` it cannot open or a `gateway.sock` it cannot bind is logged
once and it waits for SIGTERM, and a held `gateway.lock` is logged once and
tried again every 30 s. Either wait reads `current` every 30 s and exits 0
when it leads to another copy, for launchd to start that copy. An install
that finds the job loaded with an unchanged plist asks `gateway.sock` for
`/hello` and restarts the job with `launchctl kickstart -k` when nothing
listens there, so an install after a repair brings back a gateway that could
not start; when still nothing answers after the restart it warns, naming
`gateway.log`. At each
start the gateway cuts a log over 1 MB to its last 256 KB, through its
stdout, which launchd opens read-write with `O_APPEND`.

**Runtime.** A pinned CPython 3.12 from python-build-standalone, fetched
by `install.sh` against a sha256 kept in the repository; never
`command -v python3`, which resolves to `/usr/bin/python3` under the
daemon's `PATH`. It starts with `-E -s`: `-I` drops the script's own
folder from the import path, and the gateway cannot find its modules.
Measured 2026-11-09 on CPython 3.12.16 with OpenSSL 3.5.9: §1's TLS facts
and §5's bind check hold. Of the 3.10 transport workarounds,
`pause_reading` through `call_soon` and `loop.start_tls` are no longer
needed; the abort after close stays, since a plain close ends only at
30 s; a second `close()` still disarms `abort()`. On 3.12
`Server.wait_closed()` waits for open connections, so the gateway aborts
its connections first. Whether launchd sends SIGTERM at logout is not
measured. `install.sh` copies the
gateway's modules and `VERSION` to
`~/.local/share/agents-sidebar/gateway/<digest>/`, where the digest covers
those files and the runtime's sha256, with a relative link, `python`, to
that runtime (`../../python/<sha256>`), and moves a `current` link. launchd
runs `gateway/current/python/bin/python3.12 -E -s
gateway/current/phone_gateway.py`, so one rename moves code and runtime
together; runtimes have no link of their own. Python resolves both links at
start: `sys.prefix` is the runtime's own folder and `sys.path[0]` the copy's.
The folder takes its name from its content, not from `VERSION`, because `VERSION` stays
the same across a checkout's unreleased commits: a reinstall from one of
them must give a new folder and a restart, never rewrite the folder a
gateway runs from. The gateway exits when `current` resolves to a folder
other than the one it started from, checked on each daemon `/hello` and
each presence reconnect, and launchd starts it again. `install.sh` fetches,
checks and places the runtime and the copy first, before it writes anything
else: a fetch, sha256 or check failure fails it with its reason and leaves
the installed panel unchanged, and an Update shows the reason and
rolls the checkout back. The check runs through the copy's `python` link,
the path launchd runs, and needs TLS 1.3 on OpenSSL 3, every file in the
copy and each module imported from it; the install builds again a copy
already in place that fails it, or whose files and the runtime its `python`
link leads to no longer give its name. `current` moves, and launchd starts the
gateway, near the end of the install. `install.sh` boots out a job loaded
with other plist bytes, and waits for it, before `current` moves. A bootstrap launchd refuses puts back
the copy `current` led to, the plist before and, where one ran, its job,
then fails the install with launchd's reason; when that job does not start
again either, the reason names both and says no gateway runs. Copies other
than `current`, the one before it and the one the running gateway names,
and runtimes no remaining copy links to, go only after a bootstrap that
took. A gateway started from an installed copy writes that copy's name to
`gateway/.running`, in one rename, once it holds `gateway.lock`: two
releases with no restart between them leave the gateway on a copy older
than the one before `current`, and a runtime folder removed under a running Python
fails each standard-library import it had not yet made. A gateway that
finds the lock held writes nothing. A Mac whose hardware has no
pinned build skips the gateway with a line saying so: the install reads
`sysctl -n hw.optional.arm64`, which prints 1 on Apple silicon, under
Rosetta too, and takes anything else, such as the exit 1 of a kernel
without the key, for no pinned build. The
daemon's own code never runs `launchctl`; `install.sh` does, also when
an Update runs it. Uninstall boots the agent out by its label, waits until
launchd reports it gone, then removes its files before the existing steps;
a job still loaded after 10 s keeps its files, and the uninstall exits 1
once the other steps are done.

**Terminals.** `phone_terminal.py` runs in the gateway. `/term` and
`/term/<id>/ws` are served there; their checks are the gateway's own, in
process, as in §2. Their pane must be listed in the last frame the gateway
relayed to that phone; daemon rows gain `tmux_pane`.

**What moves.** `phone.py`, `phone_records.py`, `phone_identity.py`,
`phone_tailnet.py`, `tailscale_cli.py`, `phone_watch.py`, `phone_qr.py` and
`phone_terminal.py` move unchanged; `phone_pairing.py` moves and its
revocations shut leases; the TLS listeners and the switch move. The
request parser and its caps move to a module both processes import. The
daemon loses its phone block, `want()` in the rebuild and the switch
callbacks, and gains `FromGateway`, the link listener, presence and the
`/phone*` forwarding.

**Order of work.** (0) The measurements above, as a re-runnable script.
(1) Slice C3 lands in process as the baseline. (2) The shared
parser module, extracted with no change. (3) The daemon's side of the link,
tested against a real socket client with the loop blocked. (4) The gateway
process; the daemon's phone block goes in the same change; end to end with
a pinned-certificate client, revocation mid-typing, with the link up and
with the gateway killed. (5) Install, update and uninstall, checked in a
scratch clone under a spare home folder. (6) `tmux_pane` in rows. (7)
Terminals in the gateway.

## Built so far, and what changes

Built on `cs/remote` before the route changed, each with its tests:
request caps (16 KiB head, 64 KiB body, 10 s each); `PhoneListener`, a
second listener admitting each request through `phone.admit`;
`PhoneAccess` with windows, codes, the records writer, the lock and the
retry; revocation, suspension, the generation check and the stop step;
typed results for pair, poll and confirm. Production start never builds
`PhoneAccess` or `PhoneListener`, the phone code never reached `main`, and
no `phones.json` exists on the development Mac (checked 2026-11-08), so the
records format changes without a migration (ruled 2026-11-08).

| Built | On the app route |
|---|---|
| Request caps, shared parser, `Connection: close` on every response | Kept |
| `PhoneListener` on loopback, plain HTTP, its cap counted in the stream callback | Two TLS ports on the tailnet IPv4 address, counted from accept before TLS; admitted WebSockets counted per pairing (decisions 11 to 13, §2) |
| `PhoneListener` refreshing `status --json` on every unknown peer | One shared read, at most one per 5 s |
| `phone.admit` reading `Host`, `Tailscale-User-Login`, `X-Forwarded-For`, the cookie, `Origin`, `X-Agents-Sidebar` | Socket peer address and certificate hash; the header parsing goes |
| `RouteKind.PUBLIC` (`GET /`), `RouteKind.CONFIRM` | Removed |
| `RESPONSE_HEADERS` (HSTS and frame policies), the "another account" page | `Cache-Control: no-store`; a JSON refusal |
| `tailnet_view` peers without an owner check; duplicate and self addresses dropped | Owner `UserID` per peer; duplicates and self still dropped |
| `Scope` of owner login, tailnet, node `ID`, host name; `phone_records`' check of those four keys | Owner `UserID`, tailnet, node `ID`, node name; the check follows |
| `Pairing.cookie_sha256`, `Record` format 1 with its duplicate checks | Certificate PEM and hash, format 2, duplicate pairing ids and hashes still refused |
| `ROUTES` in `phone.py` | The panel port's exact list (the matrix); `Sidebar.route` refuses `/phone` and `/phone/*` to a phone caller |
| `PhoneAccess` states pending, allowed, claimed, denied, expired; the request dropped once its write lands; cookie minting; `ConfirmRequest`, `ConfirmResult` | Pending, allowed, paired, failed, denied, expired; Allow's own check and write (decision 4); no cookie |
| `PhoneAccess`'s `conflict_fn` (the serve-entry check) and the `https://<host>/#pair=<code>` window URL | Removed; the window carries the QR string of §3 |
| `PairOffer`, `PairRefusal`, `PollRefusal`; `PollState` with a cookie | Kept; `PollState` without a cookie; certificate, label and window refusals named |
| Revocation order, suspension, generation, stop step | Kept; Forget also rebuilds the panel context; a suspension closes the pairing window |
| Generation checks on typing and dispatched iTerm2 work | Extended to every matrix route's effect, worker threads included (§2) |

What the local network route (2026-12-01, decisions 14 to 18) changes in
what is built, read in the code on that date:

| Built | On the local network route |
|---|---|
| `phone.admit_peer` refuses with 503 while there is no tailnet view and maps the peer address to a node | Admission by the certificate's hash alone; no view needed |
| `PhoneAccess._eligible` and `_qualifies` require the pairing's node in the last tailnet view | Gone; Allow's check and `admits` keep the window, access and generation |
| `phone_records` format 2, with `node_id` and `scope` required | Format 3 without them; an earlier file reads as no pairings, no migration |
| `PhonePorts` holds one `address`; every bind follows a tailnet reading (`GoodRead`) | One pair of listeners per address; the address watch drives them |
| `PAIR_FAILED_ATTEMPTS` (5) counted per window; `PHONE_PENDING_LIMIT` (16) shared | Failed attempts per source; a per-source cap within the 16 |
| `phone_qr.pairing_string`, `v=1` with one address; `TailnetIPv4` in `PairingLink.swift` | QR version 2; the type's name no longer tells the truth. Built 2026-12-02: `pairing_string` writes version 2 and no version 1; the app's parser refuses version 1 and asks for the Mac's update; `DottedIPv4` replaces `TailnetIPv4`; the app saves every address and, until the parallel search, dials the tailnet one, then the local one, 5 s each; a dial that reaches neither with the Mac's key reads "Mac not found", keeps the pairing and looks again in 5 s; during a pairing exchange the address where the POST passed the key pin is proven: every poll dials it first, and its refusal reads as the Mac closing its window, while a refusal at an address not proven in this exchange reads "Mac not found" unless every address refused, a single-address QR's one address included. Built 2026-12-03: the saved addresses and the hostname are dialled together (`MacDial`), the first ready with the Mac's key winning and the others cancelled and closed; a pairing poll dials its proven candidate alone first and the others together only once it ended there, so the refusal and close rules above hold as written; Bonjour's instances are a third kind of candidate, built later that day (below); the parser refuses `0.0.0.0`, multicast (224–239) and `255.255.255.255`, the addresses no Mac listens on, as the addresses event does (ruled 2026-12-03). Built 2026-12-03, Bonjour: the panel's look (`MacDial.panel`) browses `_agents-sidebar._tcp` while it dials, accepts the key hash alone or followed by ` (n)` from 2, dials at most 4 instances as they are found, the bare hash first and then by number, at the IPv4 address and port each resolves to with the 5 s of any dial, and counts a browse that fails or accepts none in its window (5 s, or 30 s while the Local Network prompt is unanswered) as one more failed candidate, so "Mac not found" waits on it; a refusal at an instance is a failed dial; a pairing exchange never browses; a look won at an instance is probed and streamed at the address it resolved to. Built 2026-12-04: the search dials the bare hash in whichever batch brings it and at most 3 suffixed names, and stops the browse once it has both; an instance ready at no IPv4 address or at another port than the panel's is a failed dial inside the search, so the other candidates keep their turn; a browse that `NWBrowser` reports refused by `kDNSServiceErr_PolicyDenied` (at once when it fails so, and when it waits so once the Local Network prompt was answered) reads as a dial refused by policy; a tailnet-only pairing, where no local dial records the prompt answered, and a browser already waiting so when the answer is recorded still read Mac not found, left to the iPhone check (§5, item 11); the browse's window is 30 s only while the search dials a local candidate with the Local Network prompt unanswered, else 5 s, so a tailnet-only pairing fails a look in at most 5 s, as before Bonjour |
| `MacConnection.swift` ends a dial on `.waiting` as on `.failed` | Waits through `.waiting` up to a deadline. Built 2026-12-03: a dial waits through `.waiting` to its limit, 5 s, or 30 s for a dial on the local network until a local dial reached `.ready` or a Local Network policy refusal, which the app keeps across launches; a refused port and a wrong key still end it at once; a policy refusal reads that Local Network access is off; "Mac not found" names the guest Wi-Fi hint; the gateway's `/live` starts with `event: addresses` carrying `l`, `h` and `t`, which the app saves from a connection that passed the pin; the event goes only whole: from the hostname the gateway read last, with no read per stream, and only once every address the watch wants listens, so while a bind is pending or refused, or no read has given the hostname, a `/live` carries none and the app keeps what it saved |
| `PairingFlow.swift` drops the saved Mac on a scan-again reading, a key mismatch (`macIdentityChanged`) included | "Mac not found" keeps it; only "not paired" drops it. Built 2026-12-02: a key mismatch at any address is "Mac not found"; the identity-changed screen, `macIdentityChanged` and `macKeyMismatch` are removed. Built 2026-12-03, as §3 (TLS) settles it since: nothing drops it but the owner's Scan again; "This Mac no longer accepts this device." stops the retries and offers Retry and Scan again, and a missing device key keeps the pairing too |
| `Info.plist` has `NSLocalNetworkUsageDescription` and no `NSBonjourServices` | Gains `NSBonjourServices` for the browse. Built 2026-12-03: `NSBonjourServices` lists `_agents-sidebar._tcp`; the gateway registers it (`phone_bonjour.py`) through `DNSServiceRegister` via `ctypes` on the turned-on network's interface index while phone access is on, refuses an index of 0, and withdraws it with that address's listener (Turn off, Off, a move, a failed read, Reset); a refusal at the call, in the reply or after a first success reads "Bonjour could not register" on the row with its cause, and a rename is logged and named on the row under this network's line. Built 2026-12-04: every watch reading, every 10 s, registers a refused record again and moves a record whose interface differs from the reading's; the log says a refusal only when its cause differs from the last one logged for that address, and a success there clears it |
| `tests/gateway_launcher.py`'s `own_address_peer`, a scripted peer at the Mac's own address for the iOS Simulator | Nothing left to stand in for once no node is checked |
| The Settings row (`page.html`): under Pair, "Listening at … on this network and at … over Tailscale", a reach sentence ("This network is off for the phone · reachable over Tailscale" or "Not reachable from the phone here: …") with Turn on this network under it, Tailscale's trouble and each refused bind as warning blocks, a "Networks turned on" list with each network's date and Turn off, and Reset this Mac's identity as a red link beside Pair | The ways in as a second list under the devices. Built 2026-12-04: under Pair a dotted rule, then this network's line, "Router <router>" with the This network chip, "Off for devices", "On · listening at <address>" or "On · not listening at <address>" under it and Turn on or Turn off at its end ("No local network" over the cause when there is none), then Tailscale's line, "Listening at <address>" while that address listens, "Not listening at <address>" while Tailscale gives the address but no listener holds it, or the cause, drawn as a warning: "Not installed" with tailscale.com/download at the line's end, "Signed out or disconnected · open Tailscale (<the reader's words>)" or "No IPv4 address on this Mac"; a refused bind the status does not name sits under its address's line, one at neither address after the list, and a Bonjour refusal or rename and an unreadable turned-on list under this network's line; the other turned-on networks fold whole under one line, "1 other network turned on" or "2 other networks turned on" ("2 networks turned on" with no local network), each with its date and Turn off, and this network's date is no longer drawn; Reset is the dim "Reset this Mac's identity…" at the row's foot while the row is ready with a paired device and no pairing window open, and in the identity warning, its confirm unchanged; `no_address` reads "No device can reach this Mac.". Ruled 2026-12-04: while the row reads suspended and an address still holds its port, that way's line reads "Suspended · listening at <address>", for this network and for Tailscale alike, never "On · listening at", since the held port serves no device. Built 2026-12-04 with it: each Turn on and Turn off has an accessible name naming its router ("Turn off router 198.51.100.31"); the Tailscale and "No local network" lines keep their place in the list, so the download button keeps focus while this network's line comes and goes; the fold draws shut again once the list holds no other network or the switch went off; the page refuses an answer with no tailnet address and no cause for it, which the row shows as its error line |

## Ruled after the reviews

- **The fake page** (2026-11-05): HTTPS through Tailscale was required for
  the Safari route. The app route has no page to fake, and replaced it
  (2026-11-08).
- **The route:** Tailscale (picked 2026-11-05 over an iTerm2-style relay of
  our own, which needs no VPN but makes the project run a service). Since
  2026-12-01 the local network comes first and Tailscale second
  (decisions 14 to 18).
- **A confirmation step at pairing:** scan and confirm a 6-digit number on
  the Mac (decision 4).
- **A Forget that fails to save** (picked 2026-11-05): retried while phone
  access stays suspended, and restarts keep pairings; over a run marker
  that dropped every pairing after an unclean stop, since a restart of the
  Mac was measured to end the daemon without its stop, so every phone
  would scan again after each one. The case left open is in What remains.
- **While the pairing build was planned** (picked 2026-11-05): a pairing
  whose write fails stays unpaired in memory, as decision 4 says, over
  counting it paired in memory and retrying the write with it, so the case
  in What remains stands; Forget bumps the generation every phone shares,
  over stopping only the forgotten phone's effects; the local listener
  checks `Host` after the length refusals, so `agents-sidebar` sends
  `127.0.0.1:<port>`.
- **The app route** (picked 2026-11-08): a native iOS app replaces the
  Safari phone mode, for one owner from the owner's own developer team; it
  draws a native SwiftUI panel (decision 3); mutual TLS 1.3 with both ends
  pinned (decisions 1 and 2); two ports (decision 12); swift-certificates
  for the phone's certificate; Face ID once per app open (decision 10);
  the terminal view by benchmark (§6). Both reviews of the route found the
  SNI split of its first draft broken, by measurement.
- **After the second review round** (picked 2026-11-08): the phone has
  every action the Mac's panel has, settings, accounts and Update
  included, over card actions only and over `/action` only, so the matrix
  lists every route and the generation check sits at each route's effect;
  "not paired" is a handshake that closes before any byte, twice, over
  making the daemon send the TLS alert itself through `wrap_bio`; and the
  review's other fixes as proposed: a peer that stops qualifying loses its
  connections at once, an Allow whose request expires mid-write is undone
  through the writer, no keep-alive, IPv4 only, a terminal wire format,
  and two connection counts.

- **The gateway** (picked 2026-11-09): phone access moves to its own
  process, over keeping it in the daemon and over taking the whole product
  off iTerm2. Unix sockets in a 0700 folder count as loopback, over TCP
  with a second token. The gateway always runs, over running only while
  phone access is On. A pinned CPython 3.12, over probing installed
  interpreters. C3 lands in process first. A stopped or stalled gateway
  keeps its admitted requests running until it recovers, over a lease the
  daemon times out when the gateway goes quiet, which would refuse a
  phone's requests whenever the gateway is merely slow.

- **The local network** (ruled 2026-12-01): the app works over the local
  network too, with Tailscale secondary. Identity is the pinned
  certificate alone on every address, and the 6-digit number is
  load-bearing (decision 14); the Mac listens on a local network only
  where the owner turned it on, on exact addresses (decision 15); the
  Mac is found by the QR's addresses and by Bonjour, and a wrong host is
  "Mac not found" (decision 16); Forget and Reset are the only
  revocations, with the weaker fallbacks accepted (decision 17);
  per-source caps, waiting through `.waiting`, and records format 3
  without migration, adopted from the design consult (decision 18).

## Settled questions (2026-12-01)

Those marked "ruled" were ruled on 2026-12-01, and those marked "ruled
2026-12-02" on that day; the rest are defaults
set the same day, to be changed when the running panel or app shows them
wrong. The words of the row and the app are judged on the running panel
and phone, once.

- **Turning a network on** (ruled). A network is known by its router's
  hardware address and IP address together, as the network signature of
  the Mac's Wi-Fi or Ethernet service names them (Reading the local
  network). The IP address alone (`10.0.0.1` names many networks)
  and the Wi-Fi name (which needs Location Services on the Mac and
  repeats from home to home) are not used. The hardware address alone was
  ruled first; the IP address joined it the same day because routers
  that share a gateway by VRRP or HSRP answer with a well-known virtual
  hardware address (`00:00:5e:00:01:<id>`, `00:00:0c:07:ac:<id>`) that
  unrelated networks with the same router id share. The turned-on networks are a list of hardware addresses in
  the settings file under `phone_networks`, each with the router's IP
  address and the date it was turned on, for the row to show; a phone's
  `/settings` save that names the key is refused (matrix). The list stays
  on the Mac (ruled 2026-12-02): a paired device's `GET /settings`, and
  the answer to its `POST /settings`, leave `phone_networks` out, so a
  device learns neither the routers nor where the Mac listens. If the
  gateway cannot read the list in the file, a save of another setting
  keeps it as stored (ruled 2026-12-02), and Turn on and Turn off refuse
  until it is fixed. Turn on and
  Turn off are `/phone/networks` routes on the local listener only. Turn
  on carries the pair of addresses the row showed, and the gateway turns
  it on only while that is still the network it reads; otherwise it
  answers 409 and the row redraws. The control sits on the Mobile
  access row only while phone access is on, at the end of this network's
  line: Turn on while the list lacks the network, Turn off while it holds it.
  The other turned-on networks fold under one line, each with its date and
  Turn off (drawn so since 2026-12-04; until then "Turn on this network"
  sat under the row's text and a "Networks turned on" list held every
  turned-on network). Turning phone access off keeps the list. A
  device on another network that answers with the same hardware address
  makes the Mac listen there too; identity is still the certificate
  (decision 14), so that device gets a port, not a way in.
- **The row on a network not turned on.** Until 2026-12-04, with
  Tailscale: "This network is off for the phone · reachable over
  Tailscale", and Turn on this network; without it: "Not reachable from
  the phone here: this network is off and Tailscale is not running", and
  Turn on this network; while the row was in trouble (the port held, phone
  access suspended) with Tailscale running, it kept "This network is off
  for the phone" without the Tailscale clause, since nothing is reachable
  at a tailnet address then (ruled 2026-12-02). Since 2026-12-04 the row
  states no reach in a sentence: this network's line reads "Off for
  devices" with Turn on at its end, and Tailscale's line reads its own
  state under its name, "Listening at <address>" only while that address
  listens.
- **Reading the local network** (ruled 2026-12-02). The gateway reads it
  every 10 s, beside the 30 s tailnet read, from configd through
  `scutil`, with no `route`, `ifconfig` or `arp`: `list
  State:/Network/Service/[^/]+/IPv4` for the services that have IPv4,
  then one `show` of each. The list's numbering, one answer per listed
  service and each answer's closing brace are checked strictly, and a
  fault there fails the read. Each service's answer is then read on its
  own. A service counts when all of these hold: its answer parses (no
  line outside scutil's format, no field named twice); its
  `InterfaceName` is Wi-Fi or Ethernet (`en` followed by a number); its
  `NetworkSignature` parses and names `IPv4.Router`, an IPv4 address in
  canonical form that equals the service's `Router` when it has one, and
  `IPv4.RouterHardwareAddress`, six two-digit lowercase hex octets as
  configd printed them on the Mac measured, neither all zeros, the
  broadcast address nor a multicast address; and its `Addresses` and
  `SubnetMasks`, of equal length, hold exactly one address of the Mac in
  the router's subnet other than the router's own. A service that is not
  Wi-Fi or Ethernet (a VPN's `utun`, `ipsec` or `ppp`, a bridge, every
  other kind) is passed over and never fails the read. A Wi-Fi or
  Ethernet service that does not count is passed over too, its cause
  kept. Of several that count, the one whose interface `scutil --nwi`
  lists first in its IPv4 section is read; that section is parsed
  strictly, a line outside its format fails the read, and an interface
  it does not list is not read; with one service, `--nwi` is not run.
  The commands share one 2 s deadline. A VPN that holds the default
  route does not hide the network: measured on 2026-12-02 with a
  full-tunnel VPN on, its `utun` services carry no network signature and
  the Wi-Fi's service still names its router (§5, item 13). When no
  service counts, the read is "no local network" with each Wi-Fi or
  Ethernet service's cause (for example "en11 names no router" for a USB
  Ethernet with only a link-local address), or, with none, the kinds of
  interface that have IPv4. A read that fails says which command
  (`scutil` or `scutil --nwi`) and its output, or "no output". Either
  drops the local listeners and the row names the cause. A move to
  another network is noticed within 10 s; until then the old network's
  listeners and Bonjour record stay on an address the new network may
  share, still behind the certificate. The network signature is
  configd's, and when configd refreshes it (on a new lease, on a change
  of the router's ARP entry, or only on a new link) is unmeasured, so
  what the Mac reads after a device answers for the router's address
  with its own hardware address is unmeasured too. Reading the network
  behind a VPN says nothing about whether a device on it reaches the Mac
  while the VPN is on; the row and the docs promise nothing about it
  (What remains).
- **Why not `arp`** (measured 2026-12-02, cause unknown). On the Mac
  measured, `arp -an` run by any process descended from a Python
  interpreter (the mise and Homebrew builds, directly or through a shell
  or perl) prints no entries, while the same command from the login shell,
  node or the system ruby prints the whole table; `netstat -rn -f inet`
  from Python likewise leaves out every link-layer row. The gateway is a
  Python process, so a reader built on `arp` read "no entry" for a router
  the shell saw. `scutil` from Python answers in full, and the router
  hardware address in a service's network signature equals what `arp`
  shows from the shell.
- **A failed Tailscale read** (ruled). It only takes the tailnet
  listeners away, as a stopped Tailscale does; listeners on a turned-on
  local network stay, and the row names the failure.
- **A Tailscale read with no answer** (ruled 2026-12-05 by the owner,
  after a loaded Mac twice lost its tailnet listeners to one slow read
  that day). A `tailscale status --json` that does not end within its
  5 s, or that could not be run, is not a failed read: the gateway holds
  the last good address and its listeners. The third such read in a row
  gives the address up, and the listeners close as for a failed read.
  The count comes from the reading period. The watch reads the tailnet
  every 30 s and waits 5 s on a read that does not end, so unanswered
  reads start about 35 s apart: two in a row cover about a minute of a
  loaded Mac, and the listeners close about 75 s after the first slow
  read began, when nothing has confirmed the address for about 105 s.
  A read that answers ends the hold at once, whatever it says. A good
  one starts the count again, and its address is the one listened on, so
  an address that changed meanwhile moves the listeners. A stopped or
  signed-out Tailscale, one with no IPv4 address, a failed exit and
  output that is no status object are answers: each closes the listeners
  at the first such read, as before. A hold keeps listeners and never
  opens them: a first read with no answer, one after Tailscale went
  missing, one whose bind was refused, one from a watch just started
  (turning on, a Reset) and one held when a reading that failed outright
  closed every listener give no address. While it holds, the row's
  network part carries `tailnet_held`, when the address was last read
  and the unanswered read's words, and Tailscale's line reads "Listening
  at <address> · Tailscale did not answer, address read <how long> ago
  (<the read's words>)" in the warning colour, never a bare "Listening
  at"; the row's clock runs for that age. Beat: closing on the first
  read with no answer, which dropped every device on the tailnet for the
  30 s to the next read whenever the Mac was busy; and a longer timeout
  alone, which only moves the limit a slow enough read still passes and
  makes every reading, the local network's with it, wait that much
  longer on a Tailscale that hangs.
- **IPv6** (ruled). IPv4 only. The Mac binds no IPv6 address and the app
  ignores IPv6 answers from the `.local` hostname and Bonjour.
- **The QR, version 2.**
  `agents-sidebar://pair?v=2&l=<local IPv4>&h=<hostname>.local&t=<tailnet IPv4>&p=<panel port>&q=<pairing port>&k=<public-key SHA-256>&c=<code>`.
  `l` and `h` are present together or not at all (no turned-on
  network); `t` is absent without Tailscale; at least one of `l` and
  `t` is present. A window opens only while the Mac listens on at least
  one address; otherwise Pair is disabled and the row says why. When the
  local pairing port is bound and the Mac's `.local` hostname cannot be
  read or is not DNS labels ending in `.local`, no QR is drawn and the row
  says "The pairing code could not be drawn" with the read's cause (ruled
  2026-12-02).
- **The Bonjour service** (registration ruled). Type
  `_agents-sidebar._tcp`, on the panel port; the instance name is the
  key hash in base64url, all 43 characters (a name may be 63 bytes), so
  two Macs never share one. mDNS renames the later of two registrants of
  one name ("<name> (2)"), so a device that registers the hash first
  pushes the Mac's instance to the suffixed name: the app accepts the
  hash alone or followed by such a suffix, dials the bare hash whenever
  the browse finds it and at most 3 suffixed names, and takes only the
  host and port from each; every one is checked by the pin (ruled
  2026-12-04). The gateway logs a rename and the row says, under this
  network's line, that another device advertises this Mac's name. It is
  registered only while phone access is on, and only on the interface of
  a turned-on network; it is withdrawn when that network goes off or
  phone access does. Every watch reading re-applies it for the reading's
  local address and interface: the gateway registers a refused record
  again, and moves a record on another interface than the reading's to
  the new one. It logs "Bonjour could not register" only when the cause
  differs from the last refusal it logged for that address, so a
  refusal that lasts is logged once; a registration that succeeds there
  clears it, so the same refusal after a healthy period logs again
  (ruled 2026-12-04). The gateway registers it through
  `DNSServiceRegister` in libSystem via `ctypes`, so the record ends
  with the process; a `dns-sd -R` child, which its manual calls
  "primarily intended for interactive use", could outlive a crash and
  keep advertising.
- **Local Network privacy on the Mac** is a measurement (§5, item 10),
  done before Bonjour is built (measured 2026-12-03: no prompt, and the
  registration and the connection both went through). If it stops the
  registration, the row says Bonjour could not register and the app finds
  the Mac by the QR's addresses and hostname.
- **The app's search.** The saved addresses, the hostname and a Bonjour
  browse start together; the first candidate whose certificate matches
  the pin wins, and the others are cancelled. Each dial has 5 s, except
  the first dial to a local address after install, which waits through
  `.waiting` for up to 30 s while the Local Network prompt is on screen;
  the app records that the prompt was answered once a local dial reaches
  `.ready` or is refused by policy. "Mac not found" comes when every
  candidate has failed; the app looks again every 5 s while in the
  foreground, and on Retry. The Bonjour browse is one more candidate of
  the panel's search, never of a pairing exchange: a pairing has the QR it
  was just scanned from. The browse gives instances for as long as the
  search's dials have to reach `.ready`: 30 s while the search dials a
  local address or the hostname with the Local Network prompt unanswered, and 5 s
  otherwise, so a pairing with only a tailnet address fails a look in at
  most 5 s, as before Bonjour (ruled 2026-12-04); an instance found in that time is dialled
  at the host and port it resolves to, IPv4 only, with the 5 s of any
  dial. The app always dials the bare hash when the browse finds it, in
  any batch of names the browse gives; suffixed names take at most 3
  dials, the lowest number first within a batch and in the order they
  came across batches. The browse stops once the bare hash and 3
  suffixed names are dialled, or at the end of its time (ruled
  2026-12-04). A browse that fails, or finds nothing in its time, is one
  more candidate that failed; one that iOS refuses by Local Network
  policy counts as a dial refused by policy, so a look in which every
  candidate failed reads that Local Network access is off (ruled
  2026-12-04). A resolved address the Mac does not listen on is a dial
  that failed (ruled 2026-12-03), and so is an instance that reaches
  `.ready` at no IPv4 address or at a port other than the saved panel
  port: the search goes on with the other candidates (ruled
  2026-12-04). Once connected, the first `/live` frame
  carries the Mac's current addresses (`l`, `h` and `t`, as in the QR),
  and the app saves them in place of the saved ones, so a tailnet address
  that changed is learned on the next connection from anywhere.
- **An address that goes** (Turn off, a move to another network, a
  failed read, Tailscale stopping). Its listeners close and every
  connection that arrived on it ends, as a rebind does: `/live`,
  terminals and a pending poll; the daemon's work keeps running. A pending
  request made there stays pending until its deadline and is decided on
  the row; the app polls again on another address. The window closes when
  its last address goes; while it is open, a change of addresses redraws
  the QR with the new fields and the same code.
- **The row's words at Allow.** "Allow only if the phone in your hand
  shows <number>. If it shows no number, Deny."
- **"Identity changed"** is not shown any more. A Mac after Reset and a
  wrong host both read "Mac not found" on the phone (decision 16); the
  owner learns of a Reset on the Mac, where they made it, and pairs
  again.
- **Per-source caps.** At most 4 connections not yet admitted per source
  address, inside the 16 of the listening address it reached; 5 failed pairing attempts per source
  address end that address's turn in the window. There is no window-wide
  failure count: the 16-byte code in the QR cannot be guessed in any
  number of attempts, so a count shared by every device only lets one
  of them end the owner's window.
- **A network that isolates clients** or puts phones on another subnet.
  The Mac cannot see it, so the row says nothing. The app's "Mac not
  found" adds: "On a guest or IoT Wi-Fi, devices may not reach each
  other. Join the Mac's network or use Tailscale."

## Not in this design

- Notices on the phone: [answering from a notification](2026-12-23-phone-push-design.md)
  has a design of its own.
- Funnel, or any reach from outside the tailnet and the local networks
  the owner turned on.
- The App Store, other owners, and Android.
- Sessions not under tmux, and tmux run inside a session without iTerm2's `-CC` integration: a row's pane comes from iTerm2's `tmuxWindowPane`, which only an integration tab has, so a plain tmux session names no pane.
- The remote relay (slice 2 of remote panes) and Teleport: a card for a
  session on another Mac still comes from those specs; the phone sees
  whatever the panel sees.
- A relay of our own, as Buddy has: end-to-end keys pinned by the QR over a
  WebSocket relay on the project's own domain. It removes Tailscale from
  the setup away from the owner's local networks at the cost of running a
  service; later, if users without Tailscale ask.
- A new QR that updates only the Mac's address for a phone already paired.
  Until 2026-12-01 an address change meant a new scan; on the local
  network the hostname and Bonjour find the Mac instead (decision 16).
