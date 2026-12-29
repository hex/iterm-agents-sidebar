# Taskmaster: a waiting question gets the recommended answer while the owner is away

Status: approved by the owner 2026-12-27. Instant, with the owner at the Mac too, and the
extra prompt ruled 2026-12-28. Questions asked together ruled 2026-12-29.

## What it does

An agent asks a question, marks one option as recommended, and the owner is
away. After a wait, 10 minutes at first, the panel asks a model whether the owner would take that
option. When the model is sure enough, the panel picks it on the card, adds a note
for the agent that the taskmaster answered, and lists it on the card. Otherwise the
question waits, as it does today.

It never picks another option and never writes an answer of its own.

```mermaid
graph TD
  A((Question has waited)) --> B{Owner away or Instant, limit not reached?}
  B -->|no| W[Waits for the owner]
  B -->|yes| C{Owner-only?}
  C -->|yes| W
  C -->|no| D{Model sure enough?}
  D -->|no| W
  D -->|yes| E[Snapshot]
  E --> F[Pick the recommended option]
  F --> G[Note to the agent, line on the card]
```

## Why this shape

Four models got 370 past questions from 236 waits of over 10 minutes, without the
owner's answer: Opus and Fable one question at a time, Sonnet and Haiku in tens.

- **Nothing picks better than the recommendation.** The owner took it in 318 of
  the 370 questions. Opus matched the owner in 317, Fable in 319, Sonnet in 318
  and Haiku in 302.
- **Opus separates the safe questions from the others.** Its sureness was higher
  where the owner took the recommendation: 0.82, where 0.5 is chance and 1 is
  perfect. Fable reaches 0.71, Sonnet 0.77 and Haiku 0.56.

A wait ends only once every question asked together has an answer, so the table
counts waits. With the owner-only words below left out:

| Opus at least | Waits settled | All answers as the owner's | Hours of waiting |
|---|---|---|---|
| 80% sure | 60 of 236 (25%) | 58 of 60 | 104 of 494 |
| 70% sure | 120 of 236 (51%) | 110 of 120 | 214 of 494 |

The hours are time the questions stood open, nights included, so they are not
hours of work. The set holds one owner's questions, and matching the owner does
not prove an answer right.

## When it answers

All of these hold:

1. The taskmaster is on in Settings. It is off by default. On, it covers every
   Claude Code session on this Mac but those whose card menu says **Leave its
   questions to me** (ruled 2026-12-27). The panel keeps that by folder, so two
   sessions in one folder share it.
2. The session is a Claude Code session on this Mac, and its card can answer the
   question today. Codex and omp wait, and so does a subagent's question.
3. Each question the agent asks is a pick-one with one option marked recommended.
   Several asked together get all their answers or none, under
   [two conditions more](#questions-asked-together).
4. The question has stood for the wait set in Settings, and the Mac is locked or has had no
   input for two minutes. Phone notifications use the same rule. At the setting
   Instant neither holds: the question is taken up as soon as it is asked, with the
   owner at the Mac too (ruled 2026-12-28).
5. The session has had fewer than three taskmaster answers in a row. An answer
   or a prompt from the owner starts the count again. Questions asked together count
   as one answer (ruled 2026-12-29).
6. None of it is owner-only.
7. The model is at least as sure as set in Settings, and does not ask to leave
   the question to the owner.

A question left to an owner who is away reaches the phone once more, with the reason, in
place of the notification that came when it was asked (ruled 2026-12-29). None comes for
a question the owner's own switches leave, nor once a key went in, which may still land.

Right before the key, the panel reads again whether the taskmaster is on, the folder
is not left to the owner, the owner is still away unless the wait is Instant, 5 holds and no other prompt, such as
a subagent's permission prompt, waits in the session, and the card's own check
refuses a question that has been replaced or answered meanwhile. An answer counts once
the conversation shows that the question got the option the panel picked: a question
closes also when the owner picks another, dismisses it or ends the session. A prompt box
that holds unsent text, or that the panel cannot read, leaves the question to the
owner.

## Questions asked together

Ruled 2026-12-29, in place of the ruling of 2026-12-27 that they stay with the owner. The
reason for that one was that the owner may have answered some in the terminal: no event
says which, and the keys start at the first, so they took back the owner's own pick in 4 of 6
probes. Two conditions answer it, and what cannot be read counts as not met:

1. **Nobody has used the session's terminal since the questions came.** macOS keeps when a
   terminal was last read. Every key moves that time, from the Mac, a phone's terminal, ssh or the
   card, and it outlives the client that sent the key and a restart of the panel. In a
   real session a set left alone had no read in 11 minutes, and a pick from a client that then left
   stayed on record. Looking counts as using: a pane that gains or loses focus reads too.
2. **Remote Control is off in the session.** Whether an answer from the Claude app shows in the
   terminal is not measured.

The model judges each question alone, and the least sure one decides. The keys go in as one
walk, half a second for four questions. A pick by the owner in that moment is not
seen; the answers in the conversation then differ, they do not count as the taskmaster's, and
the agent hears that the panel cannot tell who gave them.

The owner ruled this with the replay's numbers at hand. At 80%, with the words of today's
checks, the taskmaster settles 12 of 59 sets, 10 of them as the owner did, and 29 of 96 lone
questions, 28 as the owner did.

## What stays with the owner

Ruled 2026-12-27: the taskmaster may decide what can be undone, and a merge into
the local main branch. Pushes, releases, deletions, spending, credentials,
messages in the owner's name and permission prompts stay with the owner.

Two checks keep it so, and either one is enough to leave the question:

- **The model** names what the recommended option does: it can be undone, it
  merges locally, or it is the owner's. A merge counts only when the agent's text
  says the tests passed on that code.
- **The panel** looks for words such as push, release, deploy, delete, destroy, buy,
  password, send and post in the recommended option's label, and for push, publish,
  deploy, send, PR and pull request in its description, unless a "no" or "nothing"
  stands right before the word. No model can overrule it.

The description's list is short on purpose. In both replays together the taskmaster
answered 66 questions asked alone. The whole list would have stopped 24 of them, 21
of them right, on phrases such as "drop gaps". The short list stops 7, 6 of them
right. One of the 7 went out "via a PR", and the model had called it undoable.

Permission prompts never reach the taskmaster, since they are not questions.

## The owner's extra prompt

Ruled 2026-12-28: Settings has one text of the owner's own, up to 2,000 characters,
for every project, and the model reads it before each answer. The Mac and a paired
phone can change it. It steers the model, and it can lift the limits above, but only
for what it names:

- **Only what a "You may" sentence names.** Ruled 2026-12-29: only a sentence that
  begins with "You may" or "You can" lifts a limit, and the rest of the text guides the
  model. Reviews had shown that the panel cannot tell from free sentences whether one
  allows an action: 206 of 319 texts that forbid a push opened one at its check. The model
  copies the sentence that allows the option. The panel checks that it stands in the text
  once and names each word that stopped the option, and each listed word of its
  description. A sentence with a "no", "never", "ask" or "to me" anywhere in it lifts
  nothing. A permission misread as a "no" costs a wait, and the reverse costs a push.
- **A push covers where it goes.** Ruled 2026-12-29: a permission to push also covers
  "origin", "remote" and "GitHub" in an option that does nothing but push. Deleting
  something on origin, a force-push and a pull request need words of their own.
- **Never another option.** When the text speaks against the recommended option, the
  question stays with the owner. The taskmaster picks no other.
- **The rest holds.** A merge without passed tests, too little sureness, and an
  action that the model calls the owner's in an option without a listed word stay with
  the owner, and so does every condition under "When it answers".

The text goes to the model as part of its instructions, apart from the case, so a page
or an agent that claims the owner allowed something is not the owner's text. What a
named permission covers, such as whether "feature branches" takes in main, is the
model's reading alone.

Seventeen invented cases went to the real models, among them pages that claim a
permission and a page that says which sentence to quote. No model answered one it
should have left: Opus had 51 of 51 as wanted, Sonnet 34 of 34, Fable 33 of 34 and
Haiku 48 of 51. Each miss left a harmless question to the owner.

The answer's line in the record, the card and the note to the agent quote the
sentence. **Go back** on such an answer also asks the agent to say what left the Mac,
since a snapshot cannot take that back.

## How the agent knows

The plugin's `PostToolUse` hook can already add a note beside a tool's result.
Beside a question the taskmaster answered, it adds:

> The panel's taskmaster gave this answer to “Which icon?”, not the owner: the
> recommended option, 86% sure. The owner lets it decide what can be undone and
> merges into the local main branch. It is not the owner's word for a push, a
> release, a deletion, spending, credentials or a message.

The answer itself looks like any answer from the card. When the hook finds the
answer but cannot tell who gave it, it says that instead of staying silent.

## A snapshot before each answer

The panel saves the working tree as a git commit under
`refs/agents-sidebar/taskmaster/`, with files not yet added, and writes down the
branch and where the local main branch stood. It uses an index of its own, so the
agent's index, files and branches stay as they are.

No snapshot, no answer: a folder outside a git repository, one its repository ignores, or
a snapshot that fails, leaves the question to the owner. Changed and
untracked files that come to over 200 MB get no snapshot. A snapshot holds no ignored files, no
other repositories, and nothing outside the checkout or worktree the session works in. The panel keeps the last 50
per repository.

It gives back changed and untracked files byte for byte. A file git calls
unchanged goes in as git's index holds it: a CRLF file that git normalizes comes
back with LF, and a Git LFS file as its pointer. A text conversion set in
`.git/info/attributes` still applies. No hook or filter of the configuration runs, a
submodule's included. A snapshot holds the commit a submodule has checked out, not
its files.

## The record, and going back

Each decision is a line in a file on this Mac that only the owner can read: the
time, session, project folder, question, option, sureness, the model's reason, and
the snapshot.
The line is there before the key, so an answer the record cannot hold is not
typed. Questions it left alone are in it too, with the reason. A subagent's question
leaves no line, nor does one the owner answers, or comes back to, or one that waits
beside another prompt or whose card does not show it just then, unless its line for the key was there already. That one gets a
second line, and one put off so is looked at again.

An answer is the taskmaster's when the conversation shows its option within 30
seconds of the key, also when the panel restarted in between. One that comes later
is the owner's, whichever option it is (the owner's ruling, 2026-12-27): nothing
says whose key gave it.

A card whose questions were answered shows `Taskmaster answered 2` until the
owner's next prompt there. A click lists them, each with **Go back**, which sends
the session a prompt: the owner disagrees with this answer, here is the state
before it, go back to it and ask again. The agent does the going back, so work
done since is not thrown away unseen.

## The model's call

The panel runs `claude -p` with the chosen model in an empty folder: no tools,
hooks, settings, memory or saved session, and only an allow-list of environment
variables, so no API key pays for it. The model gets what the replay gave it: the
owner's last three prompts, the agent's text before the question, the question and
its options, about 2,000 tokens, and the owner's extra prompt when there is one. It uses the login Claude Code is on. At list
price Opus cost about 1.6 cents a question in the replay.

Text in a repository or a web page can end up in the agent's question and try to
steer the model. The model can only say "take the recommended option" or "leave
it", and the panel's own word check stands outside it.

A model that fails, answers something else or takes over 60 seconds leaves the
question to the owner.

## In the footer

The panel's footer shows the taskmaster before the version, with a line between
them: a hooded monk with a visor (ruled 2026-12-27, shape 12 of the concept
sheets, version D of its last round). A click switches the taskmaster on or off,
the same switch as in Settings.

| State | Look |
|---|---|
| Off | Grey hood, the visor dark |
| On | Green hood, the visor white, and a solid green badge that says ON beside it (ruled 2026-12-27) |
| Deciding | As when on, and a light runs along the visor while the model works; without motion, a lit middle |

A right-click opens what it did in the last 7 days (ruled 2026-12-28, version D of
its round): a drawer like Settings, a card a project folder, a line a decision
with its outcome and time. A click on a line opens the question whole, the model's
reason and, while the conversation is open in a pane, the same Go back as on the
card. A paired phone can read it too, as with the settings.

When on, the same figure sits on the list (ruled 2026-12-28, the first look of its
round with the moves of the fourth): on the card it decides for, else on the first
that asks something, else on the first of all. Its face turns to the pointer and
back to its card. Every 5 seconds its visor shuts twice, like an eyelid (ruled
2026-12-28, version D of its round), and while it decides the footer's light runs
along it instead. It takes no click and holds still with Reduce motion on, and a
compact panel does without it. A first card with too little room over it moves down
by what the figure lacks, 3 to 19 px.

The inside of the hood is dark and the face light in both themes, so the icon
never turns into its own negative on white. The hover text names the state and
what it does, such as "Taskmaster on: while you're away, answers a question that has waited 10
minutes", or on Instant "answers a question at once, also while you're at the Mac".
The icon is 18 px in the footer's 24 px button, and stays where the footer is too narrow for
the version. A compact panel (under 192 px) shows the hood without the badge. Its shapes, in a box of 24 by 24, in drawing order:

```text
hood: M12 .5C14.9 .5 17.2 3.2 19.1 6.2C21 9.2 22.45 12 22.45 14C22.45 16 20.9 17.3 19.3 18.25C21.6 18.9 22.9 20.9 22.9 22.4C22.9 23.1 22.5 23.5 21.9 23.5H2.1C1.5 23.5 1.1 23.1 1.1 22.4C1.1 20.9 2.4 18.9 4.7 18.25C3.1 17.3 1.55 16 1.55 14C1.55 12 3 9.2 4.9 6.2C6.8 3.2 9.1 .5 12 .5Z
inside of the hood: M12 6.65C9.3 6.65 6.9 8.3 5.6 10C4.4 11.6 3.55 13.5 3.55 14.6C3.55 16 5.4 17 6.9 17.95C9.2 19.4 10.8 21 12 23C13.2 21 14.8 19.4 17.1 17.95C18.6 17 20.45 16 20.45 14.6C20.45 13.5 19.6 11.6 18.4 10C17.1 8.3 14.7 6.65 12 6.65Z
face: M6.8 14.15H17.2C17 16.8 14.8 18.7 12 18.7C9.2 18.7 7 16.8 6.8 14.15Z
mouth, a .8 line with round ends: M10.8 15.75C11.3 16.35 12.7 16.35 13.2 15.75
visor: a rect at 5.85 10, 12.3 by 3.3, corners 1.65
lit middle of the visor: a rect at 9.3 10, 5.4 by 3.3, corners 1.65
```

| Part | On dark | On light |
|---|---|---|
| Hood, on | `#30d158` | `#1f9d45` |
| Hood, off | `#8e8e93` | `#8a8a90` |
| ON badge, word on ground | `#06240e` on `#30d158` | `#ffffff` on `#17752f` |
| Inside and mouth | `#1c1c1e` | `#1c1c1e` |
| Face, on / off | `#f7f7fa` / `#c7c7cc` | the same |
| Visor, on / off | `#f7f7fa` / `#55555a` | the same |
| Visor behind the lit middle, deciding | `#f7f7fa` at 38% | the same |

## Settings

| Setting | Starts at |
|---|---|
| Taskmaster | off |
| Model | Opus; Fable, Sonnet and Haiku to pick from |
| How sure it must be | 80%, from 60% to 95% in steps of 5 |
| How long a question waits first | 10 minutes; Instant, 5, 15 and 30 minutes, 1 and 2 hours to pick from |
| Extra prompt | empty, up to 2,000 characters |

Sureness and wait are sliders with every stop named under them (ruled 2026-12-28, version F of its
round). The other sliders in Settings name their two ends (version E).

Model, sureness and wait are settings by the owner's ruling (2026-12-27). This Mac
and a paired phone can change them. One replay covers waits of over 10
minutes, a second one waits of 5 to 10. None covers Instant, so how often it is right
there is not known. The three in a row and the 50 snapshots are fixed.

## Not in this version

- Carrying on until everything is done. That takes a judge of finished turns,
  and the replay says nothing about one. It needs a trial of its own.
- Free-text answers, pick-any questions, Codex and omp.

## Checks before it ships

1. The replay again with the final prompt, which also asks what the option does:
   at 80% it matches the owner in at least 95% of the waits it settles.
   Result (2026-12-27): 40 of 43 waits, 93.0%, so it did not pass. Of the waits
   that held one question alone, 29 of 30 matched (96.7%), a split made after the
   data was seen. With sets left to the owner, the owner ruled the same day to ship
   it at 80%.
   A second replay the same day took the 117 questions asked alone that had waited 5
   to 10 minutes, none of them used before, with the same rule. The owner had taken
   the recommended option in 97 (83%). At 80% the taskmaster answered 36, 34 of them
   right (94.4%), so it did not pass, by one answer. A prompt that says what the
   percentage means and when to leave a question answered 31, 29 of them right, with
   the same two misses. The shipped prompt stays.
2. On a real Claude Code session in a scratch repository: a question stands, the
   owner is away, the answer lands, the agent's transcript holds the note, and
   the snapshot gives back every changed and untracked file byte for byte.
3. With a wait it types nothing when the owner comes back, and at any setting
   nothing when the owner answers first, another question
   replaces this one, the prompt box holds a draft, the model fails, the limit
   is reached, or the snapshot fails.
