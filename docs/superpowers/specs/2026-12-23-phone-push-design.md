# Answer a session's question from a phone notification

Date: 2026-12-23. Builds on [the phone access design](2026-11-05-phone-access-design.md) and replaces
the first line of its "Not in this design" ("Notices on the phone: push needs a push service").

## Goal

When a session waits for an answer and nobody is at the Mac, the phone shows a notification with
the question and its options as buttons. A tap on a button answers the question without opening the
app. The phone can also report a finished turn that the owner has yet to see.

## Rulings

1. **Answers go out in the background.** The app's first key needs Face ID in the open app
   (decision 10), which a notification button cannot show. The phone gets a second key that needs
   an unlocked phone and nothing more, and the Mac takes it for one thing: an answer to a question
   the Mac itself sent that phone. A locked phone asks for Face ID or the passcode first. Someone
   holding the unlocked phone can answer without Face ID; the owner chose this over opening the app
   for every answer.
2. **Questions, permissions and finished turns.** A finished turn qualifies only when both
   `notify` and `notify_done` are on, the session is idle and unseen, and the turn ended after
   the last keyboard or pointer input at the Mac. Questions and permissions need neither switch.
3. **Only while the owner is away:** the Mac is locked, or has had no keyboard or pointer input for
   2 minutes. A question still open when the owner leaves is sent then.

Defaults stated to the owner before the rulings, with no objection: the Mac talks to Apple's push
service (APNs) itself, with no relay; Apple never sees the question; a changed question refuses the
answer; an answer that fails says "not sent".

## What the owner sets up

1. Two push keys (`.p8` files) made once in the Apple developer account, each limited to this app:
   one for production (TestFlight) and one for sandbox (development builds). The portal limits a key
   to one app only when the key serves one environment, and a key for the whole team can push to
   every app of that team. `./install-push-key.sh production|sandbox <file>` copies each to
   `~/.config/agents-sidebar/push/` with mode 600 and records its environment, its key id and the
   team id, which the APNs token needs. It copies and says to keep the original: Apple lets a key be
   downloaded once, and `uninstall.sh` deletes the folder.
2. **Answer from notifications** in the phone app's settings. It is off by default. Turning it on
   asks iOS for permission, makes the second key and registers the phone with the Mac. Turning it
   off removes both. The app registers again at each unlock and after each pairing, since iOS can
   change the device token and a new pairing has a new id. The switch shows what the Mac answered,
   so a Mac with no push key or no `agents-push` refuses it with that reason.

A phone that scans another Mac's code stays registered at the first Mac until that Mac forgets it.
The switch's footer says so.

Away from the networks the Mac listens on, a notification still arrives, but an answer reaches the
Mac only over Tailscale. Without it the answer fails and says so.

## Data

- **Question id** (hook): `emit-state.py` gives each question an id, as it gives one to each
  permission prompt today, and a question keeps its id while it stands. Two questions with the same
  words then differ. A question with no id gets no buttons.
- **Standing notice** (daemon, memory only). One per conversation, or per pane when the
  conversation is unknown. Each has a random 128-bit id, a session, a title and the pairings the
  gateway reports as posted. An `asks` notice keeps the whole question, including its id, while
  the row is blocked. A wait with no readable question still counts. A `finished` notice keeps
  the end time (`idle_since`) and any `stop_error`. A later finish gets a new notice id.
- **Mac presence**. A single reading pairs the away decision with the time of the last hardware
  input in epoch seconds, on the same clock as `idle_since`.
- **Push record** (gateway, `~/.config/agents-sidebar/phone-push.json`, mode 600), one per pairing:
  pairing id, APNs device token, environment (sandbox or production), bundle id, the answer
  certificate and the sealing public key. The file also holds the random key of the collapse ids. It
  is a file of its own because the gateway replaces a `phones.json` of another format by an empty
  one, which would unpair every phone. A record whose pairing is gone is dropped only once the
  pairings are read: with phone access off there are none to compare with, and the records stay.
- **On the phone:** the *answer key* (P-256, `WhenUnlockedThisDeviceOnly`, no user presence,
  readable by the app alone) and the *sealing key* (P-256, `AfterFirstUnlockThisDeviceOnly`, shared
  with the notification extension, since it must open a notice on a locked phone). The two share the
  sealing key through an App Group. A shared Keychain group would become the app's default one, and
  the answer key would land where the extension reads. Neither key is synced or backed up.

## The way out: Mac to phone

1. On each rebuild, `phone_push.py` checks the current rows after the daemon marks unseen turns.
   A blocked row takes priority over a finish in the same conversation. An open question can
   therefore be sent at startup or when it replaces another question in the same wait. A finish
   pending delivery drops out if either switch goes off, the owner views the session or another
   turn begins.
2. While a notice is due, the daemon reads the lock from `CGSessionCopyCurrentDictionary` and
   the time since hardware input from `CGEventSourceSecondsSinceLastEventType` using
   `kCGEventSourceStateHIDSystemState`. An unreadable sample counts as at the Mac and is logged
   once. Delivery waits for a lock or two minutes of inactivity. A turn ending 30 seconds after
   input qualifies 90 seconds later if there is no further input. Input at or after the finish
   rules it out even if the owner leaves later.
3. The daemon sends the notice to the gateway over the link with `POST /notice`. The notice counts
   as posted once the gateway answers with the pairings it reached. If the gateway is down, the
   daemon tries again on the next rebuild.
   The gateway runs `agents-push`, a small Swift program `install.sh` compiles beside the notifier. One
   JSON object on its standard input names the phones, the text and the key's path; nothing secret is
   in its arguments. It seals the text for each phone (HPKE, CryptoKit), signs the APNs token (ES256) and
   posts over HTTP/2 (URLSession). This adds no dependency: Python's standard library has none of
   the three. APNs refuses tokens renewed more often than every 20 minutes, so the program hands the
   token back on its standard output, and the gateway keeps it in memory for 40 minutes and passes it
   in again. A Mac with no `swiftc` has no `agents-push`, and the phone's switch says so.
   Mobile access's row says it while a device is registered.
4. In clear, Apple sees the device token, the app, the time, the size and "A session needs you".
   The seal covers the notice kind and id, session name and id, text, question id and buttons.
5. The push carries a collapse id, the session's id hashed with the key in the push record file, so
   a session has one notification at a time and a later notice replaces the earlier one, across a
   restart too.
6. The phone's notification extension opens the seal and fills in the title, the text and the
   buttons. If it cannot, the plain sentence stays, with no buttons. Each notice gets a category of its
   own, which only the extension registers: iOS replaces the whole set at each write, so the extension
   adds to it one notice at a time, and the app never writes it. A category goes a week after it was
   made; a notification that old keeps its words, and a tap opens the card.

| Notice | Buttons |
|---|---|
| A permission | Yes, No |
| One question, one pick, up to 4 options | Each option, by its words |
| More than 4 options, several picks, or a set of questions | None: a tap opens the card |
| An agent whose prompts the card cannot answer (omp, a remote pane that refuses keys) | None: a tap opens the card |
| Something the Mac cannot read (a wait with no question) | None: "Waiting for you", a tap opens the card |
| A finished turn | None. A tap opens the card. |

The hook cuts a question at 300 characters and an option at 60. `agents-push` counts the whole push in
bytes and shortens the notice text, with an ellipsis, when it would pass APNs's 4,096.

A `410` from APNs, or `400 BadDeviceToken`, removes the push record, unless the phone has registered
another token since. Any other failure is logged and retried once after 30 s while the notice
stands. Mobile access's row on the Mac names the last failure.

APNs keeps one notification for an app on a phone that is offline. When two sessions ask meanwhile,
only the later one arrives, and the app's list shows both. A push expires after 12 hours.

## The way back: phone to Mac

1. Every button carries `authenticationRequired`, so iOS unlocks the phone before it runs the app in
   the background.
2. The app dials the Mac as it does today (pinned key, TLS 1.3, every saved address) with the
   answer certificate and sends `POST /notice-answer {"notice", "pick"}`, `pick` being `"yes"`,
   `"no"` or 1 to 4. It names no session and no question.
3. The gateway admits an answer certificate to that route and to nothing else, and only while its
   pairing lives. A pairing's first certificate is refused there. A peer has a role, and the gateway
   reads it before the route.
4. The gateway writes the request the daemon gets, with the pairing it read from the certificate, as
   it does for a photo. Nothing the phone sends can name another pairing.
5. The daemon looks up the notice and checks that it went to this pairing with buttons. Then it runs
   the act the card's button runs (`answer`), which compares the whole question, id included, under
   the session's answer lock, right before it types. Every refusal of that act holds: an unsent
   draft, tmux's synchronize-panes, an answer already typed. A refusal is logged by its code, never
   with the question's words.
6. A notice takes one answer: a key typed, or one that may have been, spends it, and the next gets
   `already answered`. A refusal that typed nothing leaves it open.

The app asks iOS for background time and gives the whole answer a limit that check 2 sets. A taken
answer shows nothing more. Any other outcome posts a local notification, in the words of
`PanelOutcome`, which the app already uses for the same replies: some say "not sent", and those where
a key may be in the pane say "may have happened".

## Taking a notification down

Opening the app removes notices for questions that no longer stand. A finished notice stays while any
row of its session is unseen or unreadable. It goes when every row is seen or the session is gone.
Until the next frame, an old notification can remain visible. The daemon refuses its buttons.
Apple allows two or three background pushes an hour, and one sent to an offline phone would
displace a question APNs keeps for it. The app removes stale notices using the frame alone.

## Authorization matrix, added rows

| Port | Route | Certificate | Notes |
|---|---|---|---|
| panel | `POST /notices` | a live pairing's first | Registers this phone, replaces its record, or removes it (`{"on": false}`). Refuses an answer certificate that another pairing uses, or that is any pairing's first |
| panel | `POST /notice-answer` | a live pairing's answer certificate | The only route that certificate opens |

Forget and Reset treat the answer certificate as they treat the first: leases shut, the record
removed, the trust store rebuilt without it. A suspension shuts the leases and refuses both
certificates, and removes nothing: the gateway suspends at every stop, a restart included. While
phone access is off, nothing is sent and the records stay.

## Formats

Every body is one JSON object with exactly these fields. An unknown, missing or mistyped field is a
400, or exit 2 from `agents-push`. Base64 is the standard alphabet with padding, on one line.

**The question** the hook files gets `"id"`: 32 hex characters, for every question as for a permission
prompt. A second event for the same open question keeps the id. The row's question in a frame carries it, so
the app can match a notification with it. A row's question with no id says nothing about a notification: the app
keeps that one while the session waits.

**The notice**, as the daemon makes it and the phone opens it:

```json
{"notice": "<32 hex>", "kind": "asks", "session": "<session id>", "question": "<question id or null>",
 "title": "<session name>", "text": "<question>",
 "buttons": [{"pick": "yes", "label": "Yes"}, {"pick": "no", "label": "No"}]}
```

`kind` is required. For `"finished"`, `question` is null, `buttons` is empty and `text` is
`"Finished"` or `"Turn failed: <error>"` with the row's `stop_error`. Both kinds use the card label as the title.
For `"asks"`, a question the taskmaster left to the owner has `Left to you: <reason>` on a line above it in `text`, the
reason on one line of at most 200 characters. `pick` is `"yes"`, `"no"` or a number from 1 to 4. `buttons` is empty where the table above says none.

**`POST /notice`**, daemon to gateway on `gateway.sock`: the notice. The answer comes within 40 s:

- 200 `{"posted": ["<pairing id>"], "failed": [{"pairing": "<id>", "reason": "<words>"}]}`. Both are
  empty when no phone is registered, and the notice then counts as posted.
- 409 `{"error": "<words>", "code": "off" | "no_key" | "no_sender"}`: phone access is off, a
  registered phone's environment has no key, or `agents-push` is not installed.

**`agents-push`**, one run per environment, on standard input:

```json
{"environment": "sandbox", "key": "<path of the .p8>", "key_id": "<id>", "team_id": "<id>",
 "token": {"jwt": "<token>", "made": 1798065736},
 "pushes": [{"pairing": "<id>", "device_token": "<hex>", "topic": "<bundle id>",
             "seal_to": "<base64>", "collapse_id": "<at most 64 characters>", "notice": {}}]}
```

`token` is null when the gateway has none under 40 minutes old. On standard output:

```json
{"token": {"jwt": "<token>", "made": 1798065736},
 "results": [{"pairing": "<id>", "status": 200, "reason": null}]}
```

`status` is APNs's, or 0 when it was not reached, and `reason` is APNs's word or the network error. It
exits 0 whenever it printed that object. Standard error never holds the key, the token or the
notice.

**The push**: `{"aps": {"alert": {"title": "Agents Sidebar", "body": "A session needs you"},
"mutable-content": 1, "sound": "default"}, "sealed": "<base64>"}`, with `apns-push-type: alert`,
`apns-priority: 10` and `apns-expiration` 12 hours on. `sealed` is the 65-byte encapsulated key, then
the ciphertext: HPKE base mode, `P256_SHA256_AES_GCM_256`, info `agents-sidebar notice 1`, no
associated data. `seal_to` is the phone's public key in X9.63 form.

**The push keys**: `~/.config/agents-sidebar/push/keys.json`, mode 600: `{"sandbox": {"file":
"AuthKey_<id>.p8", "key_id": "<id>", "team_id": "<id>"}, "production": {}}`, an environment left out
when it has no key.

**`POST /notices`**, phone to gateway: `{"on": false}`, or `{"on": true, "device_token": "<hex>",
"environment": "sandbox" | "production", "topic": "<bundle id>", "certificate": "<PEM>", "seal_to":
"<base64>"}`. The answer is 200 `{"on": true}` or `{"on": false}`, or 409 with a `code` of `no_key`,
`no_sender` or `certificate_used`.

**`POST /notice-answer`**, phone to gateway: `{"notice": "<32 hex>", "pick": "yes"}`. The gateway sends
the same body to the daemon on a lease as `POST /notice-answer?pairing=<pairing id>`, a query the
daemon reads only on that route and `/type-photo`, and passes the answer on as it came. The answers
are those of a card's click, plus 409 `unknown_notice`: never sent, no longer standing, not sent to
this phone, or sent without that button. The page's server answers the route 404.

**`GET /phone`** gains `"push": {"phones": <count>, "keys": ["sandbox"], "sender": true, "error":
"<words or null>"}` for Mobile access's row.

## Failure modes, written before the code

1. An answer lands in a question that replaced the one shown, the same words with other options
   included. Prevented by the comparison under the answer lock.
2. The answer certificate reaches another route. Every route of the matrix is tried with it.
3. A forgotten phone still answers or still gets notices, or one paired phone answers a notice sent
   to another.
4. A question is posted twice, or never: around the 2-minute mark, around a lock, as a second
   question in one wait, or open at the daemon's start.
5. A daemon restart: standing notices are lost, so an old button is refused. A question still open
   is posted again, and it replaces the old notification rather than joining it.
6. The question's text shows up in the clear part, a log line or a process argument.
7. A locked phone shows the question to a passer-by. iOS's "Show Previews" setting decides that, and
   its default on a Face ID phone is "When Unlocked".
8. Two notices from the extension at once give one of them the other's buttons.
9. The app is started in the background by a button and asks for Face ID or opens `/live`.
10. A gateway restart, or phone access turned off and on, loses the push records.
11. The notification extension reads the answer key.
12. The phone says "not sent" for an answer that was typed.
13. `uninstall.sh` leaves `phone-push.json`, `push/` or `agents-push` behind, or deletes them while
    the gateway still runs.

## Checks before the build

| # | Question | Where | If it fails |
|---|---|---|---|
| 1 | Do buttons registered by the notification extension show on the first look, every time, with two notices at once, and after the app sets its own categories at launch? | Simulator, a push from the APNs sandbox: `simctl push` starts no extension (iOS 27.3, 2026-12-23) | Fixed categories with 1, 2, 3, 4 as buttons, the options in the text |
| 2 | Can an action handler started in the background read the answer key and finish TLS to the Mac, over Wi-Fi and over Tailscale? How long does it take? | iPhone, a local notification | The button opens the app (the ruling's other option), so the owner is asked again |
| 3 | Does `agents-push` reach APNs with the owner's key, and does the extension open its seal? | iPhone, a development build | |
| 4 | Do Xcode Cloud's builds sign the extension and the push entitlement? | One `phone-builds` push | |
| 5 | With the iPhone locked and a notification on the Apple Watch, does a button there, or Double Tap, answer? The answer key does not open on a locked iPhone, so it should not. | iPhone and Apple Watch | The notification goes to the iPhone only |
| 6 | Does the hardware source ignore the events of an agent that drives an app? | This Mac, `macos-harness` | An agent at work reads as the owner at the Mac, and the spec says so |

### Readings

- **Check 1 passed** (2026-12-24, iOS 27.3 Simulator, 60 pushes from the APNs sandbox). 51 of 51 notices
  read after the extension ran showed their own options and no other notice's, while the app kept the
  registered categories. The two pushes of a pair arrived 3 to 12 ms apart, and iOS ran the extension for one
  after the other in all 16 pairs. An app that replaced the categories took the buttons off both notices
  tried. Four options show, and a 60-character option shows whole. For 2 pushes iOS did not start the
  extension and showed the plain sentence. Not read: an iPhone, a sealed push, and a button that asks for
  the unlock.
- **Check 2 passed** (2026-12-24, iPhone, iOS 27). Four taps on Wi-Fi, one with the app closed: the key signed
  in the background in 6 to 18 ms, and TLS over Tailscale was done 56 to 76 ms after the handler started. One tap
  with Wi-Fi off: signed in 17 ms, TLS over Tailscale done at 339 ms. iOS gave each background run 30 s. The app does
  not record the network in use; in the last run the Mac's `.local` name never resolved, as it does not off Wi-Fi.
  Not read: an answer the Mac takes, since the test app was not paired.
- **The whole way round passed** (2026-12-24, iOS 27.3 Simulator, 17 pushes through the APNs sandbox, two runs in a
  row at one commit). The finished extension opened each sealed notice and showed its session, its question and exactly
  its options in order. An option typed its key into its own pane, and so did a permission's Yes with the app closed. A
  button of a question that had ended typed nothing. The extension reached the sealing key and no other item in the
  Keychain (11). Not read: an iPhone, a locked one, the unlock a button asks for, and Tailscale.

## Tests

- `phone_push.py`: failure modes 4 and 5, exact decisions from rows, both switches, last input and time.
- Gateway: the matrix with an answer certificate (2, 3), over real TLS as the phone tests do, and the
  push records after a restart and after Off and On (10).
- Daemon: an answer to a changed, answered or unknown notice types nothing, a question that came
  back with the same words included (1). An answer refused with nothing typed can be given again.
- `agents-push` seals a notice that a test key opens, and the clear part holds none of its words (6).
- End to end on the Simulator, in `notice_e2e.py`: turn the setting on, push a sealed notice
  through the APNs sandbox, tap an option, and read the keystroke in the stand-in pane. A permission is
  answered with the app closed, and a button of a question that has ended types nothing and says so. The
  app's extension also lists what it reaches in the Keychain, which must not hold the answer key (11). It is
  a driver of its own because `panel_actions_e2e.py` must run on a Mac with no push key. The key stays on
  the Mac that holds it: `notice_relay.py` runs `agents-push` there for a run on another Mac.
- By hand on the iPhone, once: a real notice on a locked phone, answered over Wi-Fi and over
  Tailscale.

## Not in this design

- A typed reply from the notification.
- An Apple Watch app or buttons of our own. Check 5 covers what iOS mirrors there.
- Android, the App Store and other owners' push keys.
