# Answer waiting agents by voice, in the car and on the iPhone

Date: 2026-12-30. Status: approved by the owner 2026-12-30; the Mac's side and the conversation are being built. Builds on [the phone access design](2026-11-05-phone-access-design.md)
and [the notification design](2026-12-23-phone-push-design.md).

## Goal

In the car, the phone app says which agents wait, reads each question and its choices out loud, and
takes a spoken answer. The same conversation runs on the iPhone's own screen. The Mac types the
answer as a click on the card would.

It reaches a Mac that is awake and online. In a car that means Tailscale on the iPhone and a Mac
that does not sleep: a laptop with its lid closed answers nothing, and the app says that it cannot
reach the Mac.

## Rulings (2026-12-30)

1. **Repeat, then a yes.** The app repeats the answer it heard and sends it only after a spoken yes.
2. **Questions and permission prompts.** Both can be answered by voice.
3. **The iPhone and the car together.** The voice on the iPhone and the CarPlay screen are one
   piece of work.
4. **Speech becomes text on the iPhone.** No recording and no transcript leaves the phone.
5. **A key of its own that works on a locked phone.** It may only read what waits and answer it. The
   owner chose this after the catch was named: whoever has the locked phone and a CarPlay screen can
   answer the agents.
6. **A new question while the car's screen is idle is the driver's setting:** stay silent, a short sound, or
   speak up.
7. **A permission the Mac holds only in part takes "allow" and "deny"**, after the app has said what is missing. The
   owner chose this over denying only, with the catch named: the driver can allow something they did not hear.
8. **Opening the app starts nothing by itself.** CarPlay opens the last app again when the car connects, so the app waits
   for a tap and the radio plays on. An app opened by hand may look the same to it, so that needs the tap too.
9. **Building starts before the car's microphone is proven.** The iPhone's screen needs the same parts.
10. **On the iPhone a tap may stand in for speech.** A tap on a choice counts as saying it, and "Send it?" takes a tapped
   Yes or No. So ruling 1's spoken yes holds in the car alone; an answer still goes out only after the repeat.
11. **The iPhone's look, picked from drawings:** a button beside "Needs you", one question on a full screen in large type, and
   a switch on the first page of Settings.

## What Apple allows

Read in Apple's CarPlay Developer Guide (October 2026), the entitlement's addendum and the iOS 27.3 SDK.

- The app "must have a primary modality of voice upon launch". The category's page adds that the main template should
  offer a way to start a conversation.
- No text or imagery in response to a question. The question, its choices and the heard answer are
  never on the car's screen.
- Recording is allowed only while the voice control template shows. The audio session is active only
  while the app speaks or listens, since an active one stops the radio.
- At most 3 templates deep, the root included. The voice control template has at most 5 states, takes
  no rapid changes, and shows up to 2 buttons from iOS 26.4.
- Everything works with the iPhone locked and never sends the driver to it. The app may be started on the
  car's screen alone.
- Notifications of this category do not show in CarPlay.

Inferred, not read: the app keeps no audio session between conversations, so iOS suspends it once another app
takes the car's screen, and it cannot speak up from there. The iPhone still gets its own notification.
Whether that makes a sound in the car is check 6.

## The conversation

```mermaid
graph TD
  A((Opened)) --> B[Ask the Mac what waits]
  B --> C{Anything?}
  C -->|no| D((Nobody waits))
  C -->|yes| E[Read the question]
  E --> F[Listen]
  F --> G[Repeat the answer]
  G --> H{Yes?}
  H -->|no| F
  H -->|yes| I[Send it]
  I --> B
```

> Two agents wait. Web shop asks: merge now, or wait for the tests? One, merge now. Two, wait for the tests.
>
> *Wait for the tests.*
>
> Two, wait for the tests. Send it?
>
> *Yes.*
>
> Sent. Docs wants to run a command: git push origin main. Go ahead, or decline?

The oldest question comes first. Before each one the app asks the Mac again, so an answer given
elsewhere meanwhile is never read out. The app does not listen while it speaks.

| What waits | What the app does |
|---|---|
| A permission prompt | Says the tool, the agent's reason and the command. Takes "go ahead" or "decline", and the words below |
| One question, one pick | Reads every choice with its number. Takes the number, "the second one" or the choice's words |
| One question, several picks | The same, and takes several numbers: "one and three" |
| Questions asked together | One after the other, each repeated and confirmed. Nothing is sent before the last yes |
| A prompt the card cannot answer, a wait the Mac cannot read | Says which agent waits and that it needs its own screen |

What the card can answer, voice can. An answer to questions asked together replaces picks made in the terminal
meanwhile, as the card's does: no event tells the Mac of them.

**The two yeses.** A permission takes "go ahead" or "allow", and "decline", "deny", "refuse" or "reject". The app asks "Go
ahead, or decline?", the two that check 1 heard best. After a bare yes or no it asks again, so a wrong
permission goes out only when two different words are both misheard. Small words around them change nothing: "allow it", "yes go
ahead" and "please decline" count, while "not", "don't" or words of both sides give no answer.

**What the driver hears of a permission** is what the row holds, as on the card. When a part is missing, the
app says which before it asks "allow or deny":

| The agent wants to | The row holds | The app adds |
|---|---|---|
| Run a command of one line, up to 200 characters | All of it | nothing |
| Run a longer one, or one of several lines | The start of its first line | "The command goes on. I don't have the rest." |
| Change a file | The file's path | "I don't have the change." |
| Use any other tool | The tool's name | "I don't have the details." |

**What counts as an answer.** Matching is exact on the phone: a number, an ordinal, a choice said as it was read ("two, wait
for the tests"), or words that fit one choice and no other. Two choices that both fit are both repeated, and the app asks which; there a bare number is the choice's
number, even when a label holds it too. No model guesses. The end of the app's own line is never a yes, also when a choice is
called "Yes".

**Always understood:** "repeat", "skip" and "stop". Skip leaves the question waiting and goes to the next.

**Everything but a yes sends nothing.** "No" asks for the answer again. An answer not understood is
asked for twice more, then the app says "Skipped." and goes on. Answers that fit several choices are counted apart, with the same
limit. A listen ends after 30 seconds in all. Silence for 8 seconds asks once more, then the
conversation ends. A phone call, Siri, a lost car or a closed app ends it at once. The app never
picks up a half-confirmed answer later.

**How an answer ended** is said in a few words. "Sent" only when the Mac says that the keys are in. "Not
sent" with the reason when nothing was typed: answered meanwhile, another question stands, unsent text
in the prompt, the Mac not reached. "I can't tell if it arrived" when the connection ended after the
request went out, or when only a part of the keys went in. The app never sends an answer a second time by itself.

The taskmaster can answer the same question first, since driving counts as away. The Mac's check for a
question that was already answered covers it, and the app says that the question was answered or changed.

## The car's screen

The root is a list with one row, **Ask who waits**. On opening, the app presents the voice control template
over it at once, in the state ready: no sound, no audio session, and a button that begins. So the app opens into voice, as
Apple asks, and says nothing before the tap. Whether App Review reads the rule that way is not known. At the end of a
conversation the template goes away, the audio session closes, and the row starts the next one.

While the root shows, a new question follows the setting **New questions in the car**: Stay silent, Short sound or
Speak up. Stay silent is the default. The other two ask the Mac what waits every 10 seconds, only while the
app is on the car's screen. A short sound leaves the question for a tap. Speak up starts the conversation, which stops the
radio. Each question is announced once.

| State | Title | Buttons |
|---|---|---|
| ready | Tap to ask who waits | Begin |
| connecting | Connecting | none |
| speaking | Speaking | Answer now, Skip |
| listening | Listening | Repeat, Skip |
| sending | Sending | none |

No agent name, count, question or answer is drawn. The scene never starts the pairing flow, Face ID or
`/live`.

## The iPhone's screen

**Answer by voice**, a button with a microphone beside the list's "Needs you" heading, opens the same conversation. It is there
only while something waits and the setting is on. This screen may show the question and its choices, since Apple's rule is the
car's. One conversation runs at a time: when the car connects, the iPhone's ends.

The conversation fills the screen, in type that can be read from a stand or across a desk. At the top are a close button, which
ends it, and the count ("1 of 2"). Below stands the asking card, enlarged: the session, the question and its choices. A
permission shows the command and what is missing from it, with the choices "Go ahead" and "Decline". Under the card are the level
bars, the word Speaking or Listening, and the words heard or said.

| Moment | The card | Buttons |
|---|---|---|
| Speaking | The choice being read has a ring | Answer now, Skip |
| Listening | No mark | Repeat, Skip |
| "Send it?" | The heard choice is filled, the others fade | No, Yes, send it |
| Sent, or "I can't tell if it arrived" | The same, with a check only for Sent | Skip |
| Not sent, with the reason | Every choice fades | Skip |
| Nobody waits | None; the answers that went out are listed | none, it closes by itself |
| The Mac is not reached | None | Try again |

A tap on a choice stops the reading and counts as that choice's number. A choice takes no tap in the first 0.7
seconds of its question. A button takes none in the first 0.7 seconds after the question, its "Send it?" or its outcome came up.
Such a tap was meant for what stood there before. The level bars stand still with Reduce Motion.

The app's lock after five minutes without a touch ends a conversation, and each answer the app understands counts as a touch.
Noise in the room does not. A close, a call or the lock while an answer is on its way ends the screen at once: the answer still
arrives, and the list shows whether the question waits any longer.

## The voice key

The phone gets a third key, P-256, `AfterFirstUnlockThisDeviceOnly`, with no user presence, readable by the
app alone. Its certificate is saved in the same class. The two keys it has today cannot do this: the
first needs Face ID, and the answer key and its certificate are in the class that a locked phone cannot
read. The key is neither synced nor backed up. After a restart it works once the phone has been
unlocked.

Both screens use this key, so there is one path to test, and the iPhone's screen proves it before the car does.

The Mac admits the key to two requests and nothing else. It gets no `/live`, no settings, no terminal, no
notices and no free text to an agent. Forget and Reset remove it with the pairing. **Mobile
access** on the Mac marks a device that has it: "Answers by voice, also while locked".

It does not go through notices. An answer to a notice needs a push key on the Mac, a notice that was
sent, and at most 4 choices.

## Setup on the iPhone

**Answer by voice**, a switch on the first page of the phone app's settings, under "Answer from notifications", off by default and shown from iOS 26.4. Turning it on,
with the app unlocked:

1. says so when the device has no speech transcription of its own, then asks for the microphone,
2. downloads the on-device speech model,
3. makes the key and registers it with the Mac.

The switch is on only when all three are done, and it names the one that failed, with a button to iOS's settings when that is the
microphone. The model's download shows its progress in the same card. Its footer says that
questions are read out loud and that the car can answer while the phone is locked. Turning it off removes the key on
both sides. When the Mac does not confirm that, the switch says so and the app asks again at each unlock. **New questions in the
car** stands under it once the car's screen is built. The app registers again at each unlock and after each pairing, as notifications do.

No prompt can show in the car. If something is missing there, the app says "Voice isn't set up" and ends.

## Formats

Every body is one JSON object with exactly these fields. Anything else is a 400.

**`POST /voice`**, phone to gateway: `{"on": true, "certificate": "<PEM>"}` or `{"on": false}`. The answer is 200
`{"on": true}` or `{"on": false}`, or 409 `certificate_used`. The gateway keeps the certificates in
`~/.config/agents-sidebar/phone-voice.json`, mode 600, one per pairing, a file of its own for the
reason `phone-push.json` is one.

**`GET /waiting`**, phone to gateway, forwarded on a lease. The daemon builds the answer from the waiting rows alone:

```json
{"waiting": [
  {"question": "<32 hex>", "session": "<label>", "kind": "permission", "part": false,
   "tool": "Bash", "reason": "Push the branch", "text": "git push origin main"},
  {"question": "<32 hex>", "session": "<label>", "kind": "choice",
   "asked": [{"text": "Merge now?", "options": ["Now", "After the tests"], "several": false}]},
  {"question": null, "session": "<label>", "kind": "screen"}
]}
```

Oldest first by `blocked_since`. `asked` has one entry per question asked together. `part` is false only for a
Bash command that the hook did not shorten and that holds no masked secret, since a mask can cover what follows it. `screen` is a
wait that voice cannot answer, also a set of questions that the card has started.

**`POST /waiting`**: `{"question": "<32 hex>", "answer": "allow" | "deny"}` or `{"question": "<32 hex>", "answer":
[[2], [1, 3]]}`, one list of choice numbers per question asked. The daemon finds the row by the question's id
and runs the card's `answer` act, which compares the whole question under the session's answer lock right
before it types. For questions asked together it runs the card's own steps in order and then Submit, all under one
hold of that lock, and only while the card has answered no step. Those are the keys measured for the card, so
no new sequence is typed. The agent gets nothing before Submit. A stop between two
steps leaves the rest to the card, which goes on from there. A stop inside a step or Submit, or a key that iTerm2 never answered
for, leaves the question to its terminal: "An answer was cut off here. Finish it in the terminal." Every refusal of the act holds. The replies are those of a card's click.

## Authorization matrix, added rows

| Port | Route | Certificate | Notes |
|---|---|---|---|
| panel | `POST /voice` | a live pairing's first | Registers, replaces or removes that pairing's voice certificate. Refuses one that any pairing uses in any role |
| panel | `GET /waiting` | a live pairing's voice certificate | Waiting rows only |
| panel | `POST /waiting` | a live pairing's voice certificate | One answer, named by the question's id |

Each role has its own set of routes, and a route belongs to one role. The page's server answers all three 404.
A suspension refuses the voice certificate with the others and removes nothing.

## Failure modes, written before the code

1. An answer lands in a question that replaced the one read out, the same words with other choices included.
2. The voice certificate opens any other route, or another certificate opens `/waiting`.
3. A forgotten phone still reads or answers.
4. Anything but a yes sends: silence, a call, a lost car, noise, a yes said while the app was speaking.
5. The app says "sent" for an answer that was not typed, or "not sent" for one that was.
6. Questions asked together are submitted with a step missing, or go over steps already answered on the card.
7. A part of a permission is missing and the app does not say so before it asks.
8. A question's or an answer's words reach a log, the car's screen or Apple.
9. The car starts Face ID, the pairing flow or `/live`, or stops working because the phone is locked.
10. The audio session stays active after the conversation, and the radio stays silent.
11. The car and the iPhone talk at once, or an idle screen announces a question twice or against the setting.
12. `uninstall.sh` leaves `phone-voice.json`, or deletes it while the gateway still runs.

## Checks before the build

| # | Question | Where | Needs the capability | If it fails |
|---|---|---|---|---|
| 1 | Which of iOS's two on-device transcribers hears short answers better over road noise? | This Mac, recorded answers | No | Fewer accepted phrasings |
| 2 | On a locked iPhone, can the app read the voice key, its certificate and the saved Mac, and finish TLS over Tailscale? | iPhone, a run that starts after the lock | No | Back to the owner: the design rests on it |
| 3 | The same, started from the car's screen alone | iPhone on a cable, CarPlay Simulator | Yes | Back to the owner |
| 4 | Does speech become text there, with the car's microphone and the phone locked? | The same | Yes | Back to the owner |
| 5 | Does the voice control template present over the root at connect, with `UIApplicationSupportsMultipleScenes` false? | The same | Yes | Allow several scenes, and keep the iPad to one window |
| 6 | Does the iPhone's own notification make a sound in the car? | The same | No | The docs say that it does not |
| 7 | Does the iOS Simulator's CarPlay window run a build signed on this Mac? | Simulator | Yes | The end-to-end run covers the iPhone's screen only |
| 8 | Does Xcode Cloud sign the entitlement? | One `phone-builds` push, last | Yes | |

"The capability" is CarPlay on the App ID, which only the owner turns on.

Results, 2026-12-30:

- **Check 2 passed.** In three runs on a locked iPhone (iOS 27.4), an item that needs an unlocked phone could no longer be
  read, while the key, its certificate and the saved Mac could. The Mac admitted the certificate over Tailscale, once from Wi-Fi and
  twice from mobile data, in 0.3 to 2.5 seconds. The app was already running; a start from the car's screen is check 3.
- **Check 1: `SpeechTranscriber`.** With made voices and made road noise the two transcribers are within 4 points of each other at
  every level, so the choice rests on wrong answers: it took one valid answer for another in 2 of 660 clips, `DictationTranscriber` in 19.
  "Allow" was heard right in about 4 of 10 clips, "go ahead" in 6 and "decline" in nearly 7, hence the words for a permission.
  No real voice and no real car was tried; the owner left that out.
- **Check 3 passed.** With the iPhone locked and the app not running, a tap on its icon on the CarPlay Simulator's screen started it with
  the car's scene alone. The key and its certificate could be read, and the Mac admitted the certificate 0.7 seconds after the car connected.
  A second cold start and a reconnect gave the same.
- **Check 4 passed with the iPhone's microphone and is open with the car's.** On the locked iPhone, started from the car's screen, the
  transcriber wrote down "Merge now." from the iPhone's own microphone, its first word 2.2 seconds after it began to listen, and iOS never
  asked for the speech recognition permission. The simulator's microphone gave exact silence in every run, in four recording modes, and
  Siri did not answer through it either. So the car's microphone needs the owner's car. Taking the iPhone's microphone also moves the
  voice from the car's speakers to the iPhone's earpiece, so it is no way around the car's.
- **Check 6 is open.** The iPhone was silenced during the test, so it says nothing. No banner showed on the car's screen. It goes along
  with the car's microphone, in the owner's car.
- **Check 5 passed.** `UIApplicationSupportsMultipleScenes` stays false: the root shows and the voice control template is up over it
  within 0.6 seconds of the connect.

What else those runs showed, for the build:

- CarPlay draws the template's buttons as symbols, without their titles. The state's title is drawn.
- CarPlay adds a close button of its own, which takes the template down. The test app did not notice and went on talking, so the
  conversation has to end when the template disappears.
- CarPlay calls the template's buttons on a queue of its own, not on the main one.
- The first sentence of the first run took 9 seconds to say, the same one later under 7, after a second cold start too.
- The speech model was missing at first and there 4 minutes later; the iPhone went from mobile data to Wi-Fi in between. The switch has
  to show the download.
- CarPlay opened the app by itself both times the simulator connected again, hence ruling 8.

## Build order

1. **The spike**, on a branch that is thrown away. First checks 1 and 2. Then the owner turns the capability on, and
   checks 3 to 7 run with a one-row root, the voice control template, the key, one request to the Mac and a transcriber.
   Parts 2 to 4 do not wait for the car's microphone (ruling 9); the car's scene does.
2. **The Mac:** the voice role, `/voice`, `/waiting`, the row's mark, `uninstall.sh`.
3. **The conversation:** a package of its own, `PhoneVoice`, with no audio and no network. Events go in
   (what waits, words heard, silence, a button, how an answer ended) and effects come out (say, listen,
   ask, send, end).
4. **The iPhone:** the key, the switch, speech in and out, the drawn screen.
5. **The car's scene**, then a drive in the owner's car.

2 and 3 share no file and can run side by side. The entitlement stays off main and out of TestFlight until the
car's screen works: with it in a build, the app's icon shows on every CarPlay home screen.

## Tests

- Gateway, over real TLS: every role against every route (2), Forget and Reset (3), the records after a restart.
- Daemon: failure modes 1, 5 and 6 with a stand-in pane, and that `GET /waiting` holds nothing of a row that does not wait.
- `PhoneVoice`: failure modes 4, 7 and 11 as a table of conversations with their exact spoken lines, and the matching of
  answers with exact results, two choices that share words included.
- End to end in the Simulator: the iPhone's screen with typed words in place of the microphone, from the
  question to the keystroke in the stand-in pane.
- By hand: checks 2 to 6 again on the finished app, then the car.

## Not in this design

- Requests of the driver's own ("what is it doing", "tell it to stop"), and answers in free words.
- A list of agents on the car's screen.
- Any language but English, for the app's lines and for what it hears.
- Notifications in CarPlay, a widget and a Live Activity.
- Siri and an iPhone that listens while locked outside the car.
