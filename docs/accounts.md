# Accounts and limits

Storing logins, switching between them, and reading the meters. The README has
the short version.

## Before you store anything

If cswap (claude-swap) runs on the same machine, both tools hold copies of the
same refresh tokens, and a refresh token works only once. Every refresh the
panel does spends cswap's copy, so cswap then shows those accounts as needing a
login.

Until you store an account, the limits come from the sessions' status lines:
5-hour and weekly, as thin bars with the percentage used and the time left
until the reset. If no session sends statusline data, the panel hides those lines instead of showing zero.
Here the 5-hour bar has a tick too, and a percentage turns warm once it passes
its tick and reaches 80%.

## Adding an account

1. Click **Add <your email>** to store the login Claude Code is using now. The
   button names that login; without one it reads **Log in to Claude Code first**.
2. The panel copies its credential into its own Keychain item
   (`agents-sidebar-accounts`) and lists the account in
   `~/.config/agents-sidebar/accounts.json`. The email stays in the Keychain
   next to the credential and never goes into that file.
3. For a second account, `/login` as it in Claude Code and click Add again.

## Keeping logins after uninstall

Uninstall deletes the panel's saved account logins by default: both
`~/.config/agents-sidebar/accounts.json` and the Keychain items it names,
with any API key once saved for an account (`api-key:<account id>`).
The Settings confirmation counts those logins, including ones that need a new
login. Turn on **Keep my account logins** to keep them. It starts off;
turning it on changes the message to say the logins stay.

From a terminal, run `agents-sidebar uninstall --keep-accounts`, or
`./uninstall.sh --keep-accounts` from the checkout. The flag keeps the same
store and Keychain items, and the command reports where they remain. The
panel's settings, state and other data still go, including account locks,
the paired devices, this Mac's phone key and the copies of your Apple push keys,
so every device must pair again after a reinstall. A later install can read the saved logins again.

Either way, uninstall takes an `apiKeyHelper` the panel once put in
`~/.claude/settings.json` out of it, as install does. Another tool's
`apiKeyHelper` stays, and uninstall says so.

## Reading the meters

With accounts stored, the foot lists every account behind the Claude mark. The
one your sessions run on comes first, with a green check. Each shows its 5-hour
limit, its weekly limit, and every per-model weekly limit the account has, with
the time left until each resets (`14m`, `2h`, `1d 17h`; a folded tile shows only the first unit).

| What you see | What it means |
| --- | --- |
| Green bar | Under 70% of the window used |
| Amber bar | 70% or more used |
| Red bar and red percentage | 90% or more used |
| A red bar that pulses | The window reached 98% shown and has no room left. On the account your sessions run on it keeps pulsing until the window resets or you switch; on another account it pulses once. Never with Reduce motion on |
| A tick on a weekly line | Where an even spend across the week would be right now: fill short of it means you could spend more before the reset, past it means you run out first. None in the first day after a reset. The row's hover names the tick's figure and the gap |
| A warm percentage | 15 points or more past that tick |
| `as of 14:02` | The last reading failed; these are the figures from then |
| `log in to <name> again` | That account's login stopped working, or its stored copy is no longer in the Keychain. It clears once Claude Code runs on a new login to it, or when you Add it again while logged in |
| `reading...` | The first reading is on its way |
| `no reading yet` | The first reading failed; the panel tries again later |
| `can't refresh its login` | The panel could not renew that account's expired login token, though the server has not refused the login; it tries again with each reading. With an earlier reading it says `as of 14:02, can't refresh its login` |
| `not a stored login` | Claude Code runs on a login the panel has not stored |

The foot shows an account's nickname, or its email if it has none, or
`Account N` without either. Click a name to set a nickname: Enter saves, Esc
cancels, and an empty name goes back to the email.

Click **Accounts**, or anywhere in its head outside Auto-switch and its chip,
to fold the accounts. Folded, every
account and Codex sit side by side, a tile each, the account your sessions run
on first and marked with its check. A tile shows one bar, its fullest window,
with the even-spend tick, then the percentage, the window's short name (`5h`,
`wk`, `fab` for Fable) and the time to its reset; a reserve Codex draws on
counts with its plan's windows. An account's bar passes over a model limit at
100% on every account, which reads the same on every tile and which no switch
frees, and shows the fullest of its other windows; with no other window, the
full one shows. A reading that failed keeps its bar and says
`as of 14:02` in place of the reset. Hover a tile for every window it has,
and for when a model passed over returns, such as `Fable is at 100% on every
account; back when home resets in 15h 10m`. A
second click on the head opens the foot again, and you switch accounts from
there. The fold survives reloads and daemon restarts. With no stored login,
the Claude tile comes from your sessions' own readings. While the panel cannot
read the account store, the foot stays open to say why.

## Switching

Point at an account and click the **Switch** button over its bars, then click
**Confirm switch** within 4 seconds. The buttons show only while the login
Claude Code runs on is a stored one, and never on an account that needs a new
login. A switch that fails says `not switched: <reason>`. Running sessions pick
up the new account within about 30 seconds.

Claude Code itself may ask before a conversation continues on another account
than it started on: in the terminal since 2.1.339, and in VS Code and background
sessions since 2.1.347. A session that asks waits for your answer, after an
automatic switch too. `claude -p` stops instead, since 2.1.341, unless you pass
`--allow-account-switch`. Claude Code turns the last two on in stages, so yours
may not do them yet. To turn the prompt off, choose "don't ask again" in it,
or set `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG` to `1` under `env` in
`~/.claude/settings.json`, which `claude -p` follows too. With it off, the whole
conversation so far goes to the new account without a question, so leave it on
when one of your accounts must not see another's work.

The panel first refreshes that account's token, which proves its login still
works. Then it swaps Claude Code's credential and the account in
`~/.claude.json` while holding Claude Code's own locks. If a step fails after a
write, the panel puts the old login back and says so.

Under the active account's bars, one line says where the last switch went, why,
and how long ago. A chip marks a switch the panel made on its own.

A paired iPhone or iPad can switch, add and rename accounts, turn Auto-switch on
or off and read them all again too, from its Limits ([docs/usage.md](usage.md#mobile-access)).

## Switching on its own

Off by default. The **Auto-switch** control above the accounts, shown once you
store two or more, lets the panel move your sessions between accounts so the
quota you have lasts, and so no session stops at a limit while another account
has room.

**Which limits count.** An account's figure is its fullest window among the
5-hour, the weekly, and the weekly limit of each model your Claude sessions and
their subagents run or ran in the last ten minutes. A Fable limit counts while
a session runs Fable, and not while every session has run only Opus for ten
minutes. A subagent counts from the moment it asks for its model, so one
refused at a full Fable limit still moves the account. An account the panel
leaves a full account for is judged on every model used in the last two hours, so a model
that runs in bursts never sends the sessions to an account whose limit for it
is spent, only to leave it on the next burst. A session whose model is not known yet counts
for nothing until it reports one, a few seconds after it starts; only when no
session has reported a model does every limit count. A model limit at 100% on every account decides nothing: no switch
can help it, so the other limits decide until the first one returns. The
folded bars pass over it the same way, with Auto-switch on or off.
If that model is the only one running, the panel stays put and says why once,
in `daemon.log`.

**Leaving a full account.** It leaves when that figure reaches 90%, or when the
rate it is filling at would reach 100% within ten minutes. It waits instead
when that window resets within ten minutes and would not fill first. It goes to
an account at least ten points better and under 90%; when none is, to one at
least three points emptier than the active one and under 90%. One over 90%
itself takes the sessions only once the active account is on course for 100%
within ten minutes: until then a move between two nearly full accounts buys a
few points and costs every session what a switch costs. It never goes to
an account whose own readings show it filling. An automatic move comes at least
five minutes after the last switch, by hand or automatic. The one exception is
an account about to hit 100%: the panel leaves it after only a minute, and then
any emptier account under 100% can take the sessions. Before it compares, the
panel reads another account again when that reading is older than three
minutes. When the active account's own reading failed or is older than 330
seconds, the panel stays put without asking for a new reading.

**Balancing before anything is full.** While the active account is under the
line, or at 90% or more in a window that resets within ten minutes, the panel
moves to another account when that one has at least 1.25 times the weekly
runway: the room left in its tightest weekly window, divided by the days until
that window resets. Quota that returns tomorrow is spent before quota that has
to last a week, so less of it resets unused. A balance goes only to an account
under 90% whose 5-hour window is under 70%, or whose plan has none, waits half an hour after any
switch, uses readings up to 15 minutes old without asking for new ones, and
happens only when two readings of the active account agree on the same target.
It never goes to an account whose own readings show it filling, or one with
a weekly limit that does not say when it resets. It skips an account with a
model limit at 100%, even a model no session runs now, because the next session
on that model would leave again. The exceptions are a limit full on every
account and a week that returns within a day. With no Claude session running, nothing switches.

**Choosing among accounts.** The panel takes an account under 90% with room in
its 5-hour window (under 70%, or a plan without one) first, then any account under 90%, then the rest. Among those, the most weekly
runway wins. Runways within 10% of each other go to the one that resets
sooner, then to the emptier 5-hour window.

While a switch is near, meaning the active account is at 80% or more or a
window is on course for 100%, a chip beside the control names where it would go
(`→ spare soon`), names where it goes once the active account is about to
fill when every other one is over 90% too (`→ spare near 100%`), asks for a
login when the emptier account needs one
(`log in to spare`), or says `no better account` when none is at least 3 points
emptier; point at it for the reason (`Fable at 86%`, or a window on course for
100%) and, on `→ spare soon` and `→ spare near 100%`, for the earlier reasoning
the switch drops.

**What a switch costs.** The prompt cache belongs to the account, so after any
switch, by hand or automatic, each recently active session writes its whole
conversation to the cache again on the new account. Fable 5.2, Sonnet 5.5 and
Haiku 5.5 also tie their thinking to the account that produced it: the API
drops that earlier reasoning from every later request, without an error, and
the session carries on from its visible messages and tool results alone. Opus
5.5 and Fable 5.1 keep theirs. Hence the rules above that keep the sessions on
one account until it is about to fill.

Each automatic switch writes a line to
`~/.claude/agents-sidebar-status/daemon.log`, and posts a macOS notice with the
reason when notifications are on in Settings and the install built
`Agents.app`. Run this or `cswap auto`, not both: two engines would trade the
login between them.

## How often it reads

The panel reads usage at most every 3 minutes per account
(`POLL_FLOOR_SECONDS`), which is how often cswap measured the endpoint allows.

- Usage moved since the last reading: read twice as often, down to that floor.
- Usage sitting still: read less often, up to 5 minutes for the active account
  and 10 for the others, and never later than a window's reset.
- A failed reading: wait 1.5 times longer each time, up to 30 minutes.
- A reading refused with a 429: wait an hour, and write the account's name to
  `daemon.log`. While that is the active account, Auto-switch stays put.

The reload button asks for fresh readings first, except for an account read in
the last 3 minutes. The panel refreshes the tokens of the accounts you are not
using, and never touches the active one, because that one belongs to Claude
Code.

## Codex limits

Behind the OpenAI mark, the foot shows Codex's own limits if you have Codex
CLI: a bar for each window Codex reports, 5-hour and weekly, or weekly alone,
depending on the plan. The panel reads them from the end of Codex's newest
session log in `~/.codex/sessions`, which Codex updates on every turn, so it
makes no request and never touches Codex's login. A window whose reset time has
passed reads 0% until Codex reports again. Under the Codex name stands the
model a new Codex session starts on and its reasoning effort, as
`~/.codex/config.toml` sets them (the selected profile's first, then the top
level's), named as Codex's own model list names the slug.

When the plan's usage is used up and Codex moves the account onto a fallback
allowance (Luna Reserve, on selected plans), it switches the session to the
reserve model, and Codex's log names both the model and the allowance. The foot
then says so under the
plan's bars and adds a row for the allowance (`Luna` for Luna Reserve) with its own usage and reset;
the row's tooltip gives the allowance's name. The plan's bars keep their last
reading, which stays used up until the plan's window resets. Back on the plan,
the row goes.

`docs/accounts-design.md` has the design this came from.
