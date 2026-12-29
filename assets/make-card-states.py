# ABOUTME: Draws assets/card-states.svg for the README: the five looks a card can wear, one card
# ABOUTME: each, captioned, at the default Task first and Group by provider. Session names are invented.
import pathlib, sys
from panel_draw import *  # noqa: F401,F403

W, H = 880, 578
GUT, CARD_W = 24, (W - 3 * 24) // 2
COLS = (GUT, GUT + CARD_W + GUT)
TOP = 44
PAD = 16
WARN = "#de935f"  # --warn, dark theme
WORKING_INK, WORKING_TINT = LIT, mix(LIT, CARD, .14)
REST_INK, REST_TINT = DIM, mix(FG, CARD, .08)
WAITING_INK, WAITING_TINT = WARN, mix("#d7af5f", BLOCKED_BG, .2)  # --sev-warn at 20%
LONG_TINT = mix(WARN, CARD, .16)


def caption(x, baseline, words):
    text(x + 4, baseline, words, fill=DIM, size=11, weight=700, extra=' letter-spacing="1.3"')


def facts(x, baseline, branch, model, agent="claude"):
    """The branch and the model, the model chip wearing its agent's mark as Group by provider draws it: dim,
    as Task first inks every mark on a card."""
    chips(x, baseline, [("branch", branch, None), (agent, model, None)])


def progress(x, top, done, words):
    """The task bar and, under it, the percent with what the session is doing."""
    bar(x, top, CARD_W - 2 * PAD, done)
    text(x, top + 18, words, fill=DIM, size=10)


A(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" role="img" '
  f'aria-label="Five cards, Card anatomy Task first and Provider badge Group by provider, three naming their session on the first line over a task title and two with the name as the title, '
  f'each wearing its agent\'s mark on the model: one amber with a Waiting for you pill, its question and a button per answer, '
  f'one at work with a Working pill, its task as the title, how long since it reported and a bar with the percent, '
  f'one grey with an Idle pill, one washed green with a Done badge and a full bar, and one at work for 25 minutes with a warm Long pill">')
A('  <title>What a card says</title>')
A(f'  <rect width="{W}" height="{H}" rx="16" fill="{BG}"/>')

# Waiting on you: the whole card amber, the pill in the warning ink, the
# question as the title.
x, c = COLS[0], TOP
WAITING_H = 182
caption(x, c - 14, "WAITING ON YOU")
tx = x + PAD
blocked_ring(x, CARD_W, c, WAITING_H)
name_line(tx, c + 25, "cache-layer")
pill(x + CARD_W - PAD, c + 13, "Waiting for you", WAITING_INK, WAITING_TINT)
text(tx, c + 52, "Choose a cache store", fill=BLOCKED_TEXT, size=17, weight=600, extra=' letter-spacing="-0.4"')
text(tx, c + 72, "Redis or SQLite for the cache?", fill=BLOCKED_TEXT, size=12.5)
text(tx, c + 90, "Updated 10 s ago", fill=DIM, size=10)
facts(tx, c + 108, "feat/cache", "Fable 5.1")
# A button per answer, 4px apart: page.html's 4px 9px of padding round a 500 11.5px/1.3 line, the
# number's tabular figure 7.4px wide and 7px from the answer.
for i, answer in enumerate(("Redis", "SQLite")):
    y = c + 118 + i * 27
    A(f'  <rect x="{tx}" y="{y}" width="{CARD_W - 2 * PAD}" height="23" rx="6" '
      f'fill="{BLOCKED_TEXT}" fill-opacity=".14"/>')
    text(tx + 9, y + 15, str(i + 1), fill=BLOCKED_TEXT, size=11.5, weight=500, extra=TABULAR)
    text(tx + 23.4, y + 15, answer, fill=FG, size=11.5, weight=500)

# Working: the session's name, a green pill, the task as the title, how long since
# it reported, and the bar with its own estimate.
x = COLS[1]
caption(x, c - 14, "WORKING")
tx = x + PAD
card(x, CARD_W, c, 132)
name_line(tx, c + 25, "token-parser")
pill(x + CARD_W - PAD, c + 13, "Working", WORKING_INK, WORKING_TINT)
text(tx, c + 52, "Refactor the token parser", fill=FG, size=17, weight=600, extra=' letter-spacing="-0.4"')
text(tx, c + 70, "Updated 2 m ago", fill=DIM, size=10)
facts(tx, c + 90, "main", "Fable 5.1")
progress(tx, c + 100, 140, "38% · Writing tests")

# Idle: a grey pill, the session's name as the title in the resting grey,
# so the first line, whose folder is that name, says nothing.
x, c = COLS[0], TOP + WAITING_H + 36
caption(x, c - 14, "IDLE")
tx = x + PAD
card(x, CARD_W, c, 92)
pill(x + CARD_W - PAD, c + 13, "Idle", REST_INK, REST_TINT)
text(tx, c + 52, "ember", fill=DIM, size=17, weight=600, extra=' letter-spacing="-0.4"')
facts(tx, c + 72, "main", "gpt-6-astra", agent="openai")

# Finished while you looked elsewhere: the whole card washed in the panel's
# green, the name in the full ink, the badge filled with Done until you look
# at that session, and the bar full.
x = COLS[1]
caption(x, c - 14, "FINISHED WHILE YOU LOOKED ELSEWHERE")
tx = x + PAD
card(x, CARD_W, c, 126, fill=FINISHED_BG, stroke=FINISHED_BORDER)
text(tx, c + 52, "cinder", fill=FG, size=17, weight=600, extra=' letter-spacing="-0.4"')
solid_badge(x + CARD_W - PAD, c + 13, "Done", ACCENT_INK, SEV_OK)
facts(tx, c + 72, "feat/cache", "Fable 5.1")
progress(tx, c + 84, CARD_W - 2 * PAD, "100% · Complete")

# Working 20 minutes or more: the same card at work, the pill warm and saying
# how long, in case it has stalled.
x, c = COLS[0], c + 126 + 36
caption(x, c - 14, "WORKING 20 MINUTES OR MORE")
tx = x + PAD
card(x, CARD_W, c, 132)
name_line(tx, c + 25, "auth")
pill(x + CARD_W - PAD, c + 13, "Long 25m", WARN, LONG_TINT)
text(tx, c + 52, "Migrate the auth tables", fill=FG, size=17, weight=600, extra=' letter-spacing="-0.4"')
text(tx, c + 70, "Updated 2 m ago", fill=DIM, size=10)
facts(tx, c + 90, "feat/auth", "Fable 5.1")
progress(tx, c + 100, 230, "62% · Running the suite")

A('</svg>')
pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else
             pathlib.Path(__file__).resolve().parent / "card-states.svg").write_text("\n".join(out) + "\n")
