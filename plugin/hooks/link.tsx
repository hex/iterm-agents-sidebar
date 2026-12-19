// ABOUTME: Linked cards, partner sessions, camera shots and the task line inside Claude: link drops and partner tasks taken
// ABOUTME: from the session's own folder, the five tools, replies filed, and the band above the prompt. One module per plugin.
import type { EngineInterface, PromptSubmitInput, Register, SessionAppendInput, Timer, TurnCompleteInput, TurnStartInput } from 'claude-code'
import { TURNS_MAX, TAIL_BYTES, firstWords, readText } from './partner-text'
import { boxKind, checkSend, chordReachesQueueSubmit, type BoxKind, type SendCheck } from './photo-send'
import { isGitRead } from './review-reads'
import { changedShots, checkedMarks, completed, emptyShots, MARK_PHOTO, markCall, mentions, readShots, shotAnswer, shotFile,
  shotContext, shotMarker, started, submitted, type Change, type Mark, type ShotMemory, type ShotTools } from './shot'
import { TASK_TOOLS, parseNote, summary, taskCall, taskIdAt, type TaskToolKind } from './task-line'

const TICK_MS = 1000
const CLEAR_MS = 10_000
// The band's animation: one frame of the flowing link and the spinner, and how long a new state stays bold.
const FRAME_MS = 120
const FLASH_MS = 600
const SPINNER = '⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏'
const FLOW = ['· ·', ' · ']
// The panel's session colours (SESSION_COLOURS in page.html), by the name a card wears; a card with none is grey.
const SESSION_HUE: Record<string, string> = {
  red: '#d64545', orange: '#d97706', yellow: '#ca9a04', green: '#3f9142',
  cyan: '#0e9494', blue: '#3b74d6', purple: '#8250c4', pink: '#c4508f',
}
const NO_HUE = '#8e8e93'
const hueOf = (colour: unknown): string => (typeof colour === 'string' && Object.hasOwn(SESSION_HUE, colour) ? SESSION_HUE[colour]! : NO_HUE)
const STATE_HUE: Record<Band['state'], string> = { writing: '#d97757', sent: '#4a8fd6', delivered: '#3fa66b' }
const SESSION_ID = /^[A-Za-z0-9][A-Za-z0-9_-]*$/

type Drop = {
  link: string; nonce: string; role: 'ask' | 'deliver'; text: string; from: string; to: string; expires: number
  from_colour?: unknown; to_colour?: unknown
}
type Band = { from: string; to: string; fromHue: string; toHue: string; state: 'writing' | 'sent' | 'delivered'; since: number; until: number | null }

let folder: string | null = null
let home: string | null = null
// The asked turn, and its reply at its first Stop: a Stop hook that blocks sends the turn on, and the turn's
// final answer is then the reply to that hook, not the result.
let asked: { link: string; nonce: string; to: string; turnId: string | null; stopped: string | null } | null = null
// Deliveries waiting for their turn, by nonce: several senders can hand this session work at once.
const delivering = new Map<string, { link: string; from: string; to: string; fromHue: string; toHue: string }>()
let running: string | null = null
// The model's last text this turn, read off the transcript rows: what the turn stopped with, when a Stop hook then
// sends it on. The security default plugin keeps classic.Stop from a person's plugin, so the first Stop is read here.
let lastReply: string | null = null
let band: Band | null = null
// Redraws the band each frame while it moves: the link flows and the spinner turns while A writes, and a new state is bold for a beat.
let frames: Timer | null = null

function animate($: EngineInterface): void {
  if (frames) return
  frames = $.clock.every(FRAME_MS, () => {
    void (async () => {
      const now = await $.clock.now()
      const moving = band !== null && (band.state === 'writing' || now - band.since < FLASH_MS)
      $.ui.invalidate('ui.render')
      if (!moving && frames) {
        frames.cancel()
        frames = null
      }
    })()
  })
}

// Why an asked turn that ended without an answer failed, by turn.complete's reason.
const FAILED: Record<string, string> = {
  aborted: 'the turn was interrupted',
  refusal: 'the model refused',
  error: 'the turn ended on an API error',
}

async function succeeded($: EngineInterface, argv: string[]): Promise<boolean> {
  return (await $.process.run(argv)).exitCode === 0
}

// The session's own folder; the id changes on /clear and on a resume, with no new session.start.
async function folderFor($: EngineInterface): Promise<string | null> {
  home = (await $.env.get('HOME')) ?? null
  const id = await $.session.id()
  if (!home || !SESSION_ID.test(id)) return null
  const path = `${home}/.claude/agents-sidebar-links/${id}`
  if (path !== folder) {
    if (!(await succeeded($, ['mkdir', '-m', '700', '-p', path]))) return null
    folder = path
    // The panel checks a folder for unsent text only once it holds a report, so each folder gets the box's.
    reportDraft($)
  }
  return path
}

// Written to a dot-file, made 0600, then renamed, so the daemon never reads half a file.
async function writeWhole($: EngineInterface, name: string, value: unknown): Promise<void> {
  if (!folder) return
  await replaceFile($, `${folder}/${name}`, JSON.stringify(value), true)
}

// Staged as a dot-file beside `path`, then renamed over it: a reader on a timer never sees half a file. The failing
// step's error comes back, so a caller that must tell the model can; writeWhole drops it, as its callers always have.
async function replaceFile($: EngineInterface, path: string, text: string, locked: boolean): Promise<{ ok: true } | { ok: false; error: string }> {
  const slash = path.lastIndexOf('/')
  const staged = `${path.slice(0, slash)}/.${path.slice(slash + 1)}`
  try {
    await $.fs.write(staged, text)
  } catch (error) {
    return { ok: false, error: String(error) }
  }
  const steps = locked ? [['chmod', '600', staged], ['mv', staged, path]] : [['mv', staged, path]]
  for (const argv of steps) {
    const run = await $.process.run(argv)
    if (run.exitCode !== 0) return { ok: false, error: run.stderr.trim() || `${argv[0]} exited ${run.exitCode}` }
  }
  return { ok: true }
}

// A file's JSON, or null when it is missing or not yet whole. Typed any as JSON.parse is: every caller checks
// the shape it needs before it trusts a field.
async function readJson($: EngineInterface, path: string): Promise<any> {
  try {
    return JSON.parse(await $.fs.read(path))
  } catch {
    return null
  }
}

async function readDrop($: EngineInterface, path: string): Promise<Drop | null> {
  const drop = await readJson($, path)
  const whole = drop && typeof drop.text === 'string' && typeof drop.link === 'string' && typeof drop.nonce === 'string'
  return whole ? drop : null
}

// Whether the prompt box holds unsent text, for the panel: Claude Code holds a question or a permission prompt while
// it does, and an answer typed from a card would go into that text. The last report put in a conversation's folder,
// and the chain every report runs on, so a key typed and deleted at once leaves the later of the two on disk.
let draftReported: { folder: string; kind: BoxKind } | null = null
let draftChain: Promise<unknown> = Promise.resolve()
// Whether a failed report has been said since the last one landed: the panel reads the old report until the next
// lands, so the first failure is said and the ones after it are not.
let draftFailureSaid = false

function sayDraftFailure($: EngineInterface, error: string): void {
  if (draftFailureSaid) return
  draftFailureSaid = true
  $.ui.toast(`The panel can't see this prompt's unsent text: ${error}`)
}

// Files draft.json, for a box with text or an empty one, and photo-box.json, for a box of phone photos alone, which
// the panel may type a prompt after, when the box's kind changes and once for each folder the conversation moves to.
// photo-box.json goes first: a box that gains text never reads as photos alone beside a draft. `text` is the box after
// an edit; without it the box is read when the report's turn comes. The edit and change hooks do not await it, so typing
// never waits on its four processes, a chmod and a mv for each file; a checked submit awaits draftChain before it files
// its verdict (fileTaken, fileDropped).
function reportDraft($: EngineInterface, text?: string): void {
  const report = async () => {
    try {
      const path = await folderFor($)
      if (!path || !home) return
      const kind = boxKind(home, text ?? (await $.prompt.read()).text)
      if (draftReported?.folder === path && draftReported.kind === kind) return
      for (const [name, value] of [['photo-box.json', { photos: kind === 'photos' }], ['draft.json', { draft: kind !== 'empty' }]] as const) {
        const placed = await replaceFile($, `${path}/${name}`, JSON.stringify(value), true)
        // A report that did not land whole forgets the one before it, since a file of it may have landed: the next
        // report files both, whatever the box holds then.
        if (!placed.ok) {
          draftReported = null
          return sayDraftFailure($, placed.error)
        }
      }
      draftFailureSaid = false
      draftReported = { folder: path, kind }
    } catch (error) {
      draftReported = null
      sayDraftFailure($, String(error))
    }
  }
  // The next report runs whether or not the one before it ended in an error.
  draftChain = draftChain.then(report, report)
}

// The panel's prompt after phone photos: before its daemon types one, it files send.json, the text it types before the
// Enter and when that expectation ends, types the Enter as ctrl+x enter (chat:queueSubmit), whose submit alone says
// wait, then waits for the verdict on the submit in sent-<nonce>.json. Only a composer submit that says wait is checked,
// so your own Enter goes in as it would with nothing expected. A submit that passes the check and that the hooks beneath
// take takes the nonce for good; one that fails the check, or that the hand-off or a hook beneath drops, leaves it live
// for the next such submit.
const SEND_NONCE = /^[0-9a-f]{16,64}$/
const TOO_LATE = "Not sent: the panel's prompt came too late"
// How long past its expiry a send.json still refuses a submit as too late; an older one is left from a prompt long done.
const LATE_SECONDS = 30
let sendTaken: string | null = null
type Expected = { path: string; nonce: string; check: SendCheck }

// The live expectation for this submit and whether the submit matches it, or null when none is live: a submit that
// does not say wait or comes from elsewhere, no send.json, one not whole, one a checked submit already went in on, or
// more than LATE_SECONDS past its expiry. Past its expiry the panel has answered whoever sent the prompt, so every
// submit that finds it comes too late and fails its check, with nothing remembered here: your own ctrl+x enter never
// uses up the refusal the panel's late Enter needs. send.json is the daemon's to remove: a removal here could take one
// it had just written. Every engine call that can throw comes before send.json is read: once a live one is read nothing
// here throws, so the hook's catch, which lets the prompt go in, never skips a check that has begun. A throw before
// that read lets the submit in unchecked with no verdict, which the daemon answers as unanswered.
async function expectedSend($: EngineInterface, e: PromptSubmitInput): Promise<Expected | null> {
  if (e.origin.kind !== 'composer' || !e.wait) return null
  const path = await folderFor($)
  if (!path || !home) return null
  const now = await $.clock.now()
  const send = await readJson($, `${path}/send.json`)
  if (!send || typeof send.nonce !== 'string' || !SEND_NONCE.test(send.nonce) || typeof send.typed !== 'string'
    || typeof send.expires !== 'number' || send.nonce === sendTaken) return null
  const nonce: string = send.nonce
  // A verdict that says sent was filed by a load before this one, which took the nonce. One that cannot be read counts
  // as none, so the submit is checked rather than let through.
  if ((await readJson($, `${path}/sent-${nonce}.json`))?.sent === true) return null
  if (send.expires * 1000 < now) {
    if ((send.expires + LATE_SECONDS) * 1000 < now) return null
    return { path, nonce, check: { sent: false, reason: TOO_LATE } }
  }
  return { path, nonce, check: checkSend(home, send.typed, e.text, e.attachments ?? []) }
}

// Puts the verdict in place whole for the daemon. Never throws: a refused prompt must still be dropped, and a verdict
// that does not land leaves the daemon to say it heard none.
async function fileSent($: EngineInterface, expected: Expected, verdict: SendCheck): Promise<void> {
  const path = `${expected.path}/sent-${expected.nonce}.json`
  let failure: string | null = null
  try {
    const placed = await replaceFile($, path, JSON.stringify({ nonce: expected.nonce, ...verdict }), true)
    if (!placed.ok) failure = placed.error
  } catch (error) {
    failure = String(error)
  }
  if (failure !== null) $.ui.log(`Could not file ${path}: ${failure}`)
}

// A checked submit taken: it takes the nonce before anything is awaited, so a queued submit after it goes in as it would
// with nothing expected and never files a verdict over this one. Claude Code empties the box just before the submit
// reaches the hooks, so the report of that box goes in place before the verdict, and the prompt the daemon types after
// the verdict reads an empty box, not the photos.
async function fileTaken($: EngineInterface, expected: Expected): Promise<void> {
  sendTaken = expected.nonce
  await draftChain
  await fileSent($, expected, { sent: true })
}

// A checked submit dropped: the box gets its text back, so the report of that box goes in place before the verdict,
// and the prompt the daemon types after the verdict reads the box this one left.
async function fileDropped($: EngineInterface, expected: Expected, text: string, reason: string): Promise<void> {
  reportDraft($, text)
  await draftChain
  await fileSent($, expected, { sent: false, reason })
}

// A submit dropped, its box report and verdict filed first when the panel expected it.
async function dropSent($: EngineInterface, expected: Expected | null, text: string, reason: string): Promise<{ drop: string }> {
  if (expected) await fileDropped($, expected, text, reason)
  return { drop: reason }
}

// Whether ctrl+x enter reaches chat:queueSubmit in this session: not in vim mode, whose NORMAL mode takes keys, and
// not where ~/.claude/keybindings.json may take the chord (chordReachesQueueSubmit). What cannot be read counts as may not.
async function queueSubmitReaches($: EngineInterface): Promise<boolean> {
  if (!home) return false
  try {
    if ((await $.settings.read({ key: 'editorMode' })) === 'vim') return false
    const path = `${home}/.claude/keybindings.json`
    return chordReachesQueueSubmit((await $.fs.exists(path)) ? await $.fs.read(path) : null)
  } catch {
    return false
  }
}

async function tick($: EngineInterface): Promise<void> {
  const path = await folderFor($)
  if (!path) return
  const id = await $.session.id()
  await $.fs.write(`${path}/ready`, id)
  // That this mod checks the prompts the panel types after phone photos against send.json, and that their Enter,
  // ctrl+x enter, reaches chat:queueSubmit here: a daemon goes by it, not by a photo-box.json that a load without the
  // check leaves behind. Written in place, as ready is, with no process each second: a read that finds it empty or part
  // written names no session, which the daemon reads as a mod that cannot check.
  if (await queueSubmitReaches($)) await $.fs.write(`${path}/checks-sends`, id)
  await stampTools($, path)
  const now = await $.clock.now()
  if (band && band.until !== null && now >= band.until) {
    band = null
    $.ui.invalidate('ui.render')
  }
  for (const entry of await $.fs.list(path)) {
    if (!entry.name.startsWith('ask-') || !entry.name.endsWith('.json')) continue
    const drop = await readDrop($, `${path}/${entry.name}`)
    if (!drop || !(drop.expires * 1000 >= now)) continue
    if (!(await succeeded($, ['mv', `${path}/${entry.name}`, `${path}/taken-${drop.link}.json`]))) continue
    if (drop.role === 'ask') {
      asked = { link: drop.link, nonce: drop.nonce, to: drop.to, turnId: null, stopped: null }
      band = { from: drop.from, to: drop.to, fromHue: hueOf(drop.from_colour), toHue: hueOf(drop.to_colour), state: 'writing', since: now, until: null }
      animate($)
      $.ui.toast(`Linked to “${drop.to}”: writing up your latest result for it`)
    } else {
      delivering.set(drop.nonce, { link: drop.link, from: drop.from, to: drop.to, fromHue: hueOf(drop.from_colour), toHue: hueOf(drop.to_colour) })
    }
    $.ui.invalidate('ui.render')
    void submitDrop($, drop)
  }
}

// A prompt the session will not take (a hook drops it, or the submit fails) fails its link at once,
// rather than leaving a taken drop that nothing will ever answer.
async function submitDrop($: EngineInterface, drop: Drop): Promise<void> {
  let refused: string | null = null
  try {
    const entered = await $.prompt.submit({ text: drop.text })
    if (entered.drop !== undefined) refused = `the session did not take the prompt: ${entered.drop}`
  } catch (error) {
    refused = `the session did not take the prompt: ${String(error)}`
  }
  if (refused === null) return
  if (drop.role === 'ask' && asked?.link === drop.link) {
    asked = null
    band = null
  }
  delivering.delete(drop.nonce)
  await writeWhole($, `failed-${drop.link}.json`, { link: drop.link, reason: refused })
  $.ui.toast(drop.role === 'ask' ? `The link to “${drop.to}” failed: ${refused}` : `The hand-off from “${drop.from}” failed: ${refused}`)
  $.ui.invalidate('ui.render')
}

// A reload forgets the asked turn, so an ask taken before it can never be answered: say so.
async function failTakenAsks($: EngineInterface): Promise<void> {
  const path = await folderFor($)
  if (!path) return
  const names = new Set<string>((await $.fs.list(path)).map(entry => entry.name))
  for (const name of names) {
    if (!name.startsWith('taken-') || !name.endsWith('.json')) continue
    const link = name.slice('taken-'.length, -'.json'.length)
    if (names.has(`result-${link}.json`) || names.has(`failed-${link}.json`)) continue
    const drop = await readDrop($, `${path}/${name}`)
    if (drop?.role === 'ask') await writeWhole($, `failed-${link}.json`, { link, reason: 'the session reloaded during the hand-off' })
  }
}

// Partner sessions: the panel's partner.json says who this session is linked with; the two tools read the partner's
// conversation and hand it tasks. The engine takes one hooks module per plugin and one hook per event, so the
// partner's part of each event runs inside the same hook as the link's.

const NOT_LINKED = 'This session is not linked to another.'
const LINKING_OFF = 'Linking is off in the agents sidebar: turn on Link cards under Experimental in its settings.'
const FROM_SUBAGENT = 'Only the main conversation can use the partner tools, not a subagent.'
const REVIEW_TURN = "This turn is the partner's review; hand off again from a prompt of your own."

// The task line: the two tools a Claude session reports its work through, writing the note task.py writes for Codex.
const FROM_SUBAGENT_TASK = 'Not recorded: only the main conversation reports the task line, not a subagent.'
// The task tools' full names once registered, or why the engine refused them; null until session.start tries.
let taskTools: { begin: string; report: string } | { refused: string } | null = null
// Every read-then-write of the note runs on this chain: tool calls in one message run concurrently, and two reports
// reading the same note would lose one. The in-process stand-in for task.py's flock.
let noteChain: Promise<unknown> = Promise.resolve()
let taskCounter = 0

// Both tools or neither, and a refusal is a fact for the marker, not an error: the session then gets the commands.
async function registerTaskTools($: EngineInterface): Promise<void> {
  try {
    const begin = (await $.tool.register(TASK_TOOLS.begin)).tool
    const report = (await $.tool.register(TASK_TOOLS.report)).tool
    taskTools = { begin, report }
  } catch (error) {
    taskTools = { refused: String(error) }
  }
}

// A registered tool's full name is fixed, mcp__<plugin>__<name>, and the engine keeps the registration across a reload
// of this module: a call can arrive before session.start registers the tools again, so the name says which tool it is.
const toolName = (name: string): string => `mcp__agents-sidebar__${name}`
const TASK_TOOL_NAMES: Record<string, TaskToolKind> = {
  [toolName(TASK_TOOLS.begin.name)]: 'begin',
  [toolName(TASK_TOOLS.report.name)]: 'report',
}

function taskToolOf(tool: string): TaskToolKind | null {
  if (taskTools && 'refused' in taskTools) return null
  return Object.hasOwn(TASK_TOOL_NAMES, tool) ? TASK_TOOL_NAMES[tool]! : null
}

const folderSession = (path: string) => path.slice(path.lastIndexOf('/') + 1)

// The markers emit-state.py and the daemon read beside `ready`: written each tick and at every
// turn's start, under the id of the moment, so a /clear never leaves a prompt without it.
async function stampTools($: EngineInterface, path: string): Promise<void> {
  if (shotTools) {
    const data = shotMarker(folderSession(path), shotTools)
    const marker = path + '/shot-tools.json'
    await inShotOrder(async () => {
      try {
        await $.fs.write(marker, data)
        markerFailing = false
      } catch (error) {
        if (!markerFailing) $.ui.log(`Could not write ${marker}: ${error}`)
        markerFailing = true
      }
    })
  }
  if (!taskTools) return
  const id = await $.session.id()
  const marker = 'refused' in taskTools ? { session: id, refused: taskTools.refused } : { session: id, ...taskTools }
  await $.fs.write(`${path}/task-tools.json`, JSON.stringify(marker))
}

function serialized<T>(work: () => Promise<T>): Promise<T> {
  const run = noteChain.then(work, work)
  noteChain = run.catch(() => undefined)
  return run
}

// One task tool call, start to finish, to the line the model reads. Never throws: a reporting failure is one line.
async function serveTask($: EngineInterface, kind: TaskToolKind, input: Record<string, unknown>, signal: AbortSignal): Promise<string> {
  if (input.agentId) return FROM_SUBAGENT_TASK
  home ??= (await $.env.get('HOME')) ?? null
  const id = await $.session.id()
  if (!home || !SESSION_ID.test(id)) return 'Not recorded: the session has no plain id to file the note under.'
  const dir = `${home}/.claude/agents-sidebar-tasks`
  const path = `${dir}/${id}.json`
  return serialized(async () => {
    if (!(await succeeded($, ['mkdir', '-m', '700', '-p', dir]))) return 'Not recorded: the task folder could not be made.'
    const current = parseNote(await readJson($, path))
    const nowMs = await $.clock.now()
    const call = taskCall(kind, input, current, Math.round(nowMs / 1000), taskIdAt(nowMs, ++taskCounter))
    if (call.kind === 'refused') return `Not recorded: ${call.reason}`
    if (signal.aborted) return 'Not recorded: the call was interrupted before the note was written.'
    const placed = await replaceFile($, path, JSON.stringify(call.note), false)
    return placed.ok ? summary(call.note) : `Not recorded: the note could not be written: ${placed.error}`
  })
}

type Partner = {
  id: string; me: string; label: string; transcript: string | null; profile: string; key: string; introduction: string
  state_note: string | null
}

let partner: Partner | null = null
const tools = { read: toolName('partner_read'), delegate: toolName('partner_delegate') }
// The crossing the band shows: a task out from this session or in from its partner, then its answer for 10 s.
let crossing: { from: string; to: string; state: 'asked' | 'answered'; until: number | null } | null = null

async function crossed($: EngineInterface, from: string, to: string, state: 'asked' | 'answered'): Promise<void> {
  crossing = { from, to, state, until: state === 'answered' ? (await $.clock.now()) + CLEAR_MS : null }
  $.ui.invalidate('ui.render')
}

// Whether the panel's settings have linking on; it is experimental and starts off, so a file not read is off.
async function linkingOn($: EngineInterface): Promise<boolean> {
  const base = await $.env.get('HOME')
  return !!base && (await readJson($, `${base}/.claude/agents-sidebar-settings.json`))?.links === true
}

// The daemon's partner.json, or null when this session is not linked or the file is not whole.
async function readPartner($: EngineInterface, path: string): Promise<Partner | null> {
  const value = await readJson($, path)
  const whole = value && typeof value.id === 'string' && typeof value.me === 'string' && typeof value.label === 'string'
    && typeof value.profile === 'string' && typeof value.key === 'string' && typeof value.introduction === 'string'
    && (value.transcript === null || typeof value.transcript === 'string')
    && (value.state_note === null || typeof value.state_note === 'string')
  return whole ? value : null
}

// The tick keeps this current; a partner tool call made before the first tick of a load reads it itself.
async function refreshPartner($: EngineInterface, path: string): Promise<void> {
  partner = (await $.fs.exists(`${path}/partner.json`)) ? await readPartner($, `${path}/partner.json`) : null
}

async function partnerTick($: EngineInterface): Promise<void> {
  const path = await folderFor($)
  if (!path) return
  await refreshPartner($, path)
  if (crossing?.until != null && (await $.clock.now()) >= crossing.until) {
    crossing = null
    $.ui.invalidate('ui.render')
  }
  await deliverLateAnswers($, path)
  await takeTasks($, path)
}

async function readTool($: EngineInterface, asked: unknown): Promise<string> {
  const current = partner!
  const path = current.transcript
  if (!path || !home || !path.startsWith(`${home}/.claude/projects/`) || !path.endsWith('.jsonl') || path.includes('/../')) {
    return `${current.label}'s conversation cannot be read: the panel has no transcript for it.`
  }
  const run = await $.process.run(['tail', '-c', String(TAIL_BYTES), path])
  if (run.exitCode !== 0) return `${current.label}'s conversation cannot be read: ${run.stderr.trim()}`
  return readText(current.label, run.stdout, asked)
}

const WAIT_MS = 10 * 60_000
// Delegations whose tool call is still waiting; an answer for any other goes in as a message.
const waiting = new Set<string>()
let counter = 0

// `review`: the answer to a review the panel asked for, whose late prompt carries `(link <id>)`.
type Answer = { id: string; result: string; late: string; review: boolean }

async function readAnswer($: EngineInterface, id: string): Promise<Answer | null> {
  const path = `${folder}/answer-${id}.json`
  if (!(await $.fs.exists(path))) return null
  const value = await readJson($, path)
  const whole = value && value.id === id && typeof value.result === 'string' && typeof value.late === 'string'
  return whole ? { ...value, review: value.review === true } : null
}

// Review answers submitted, by answer id, until their turn starts; then that turn, which hands the partner no task:
// its findings would go straight back to it as one, and the two could pass work back and forth unasked. Kept in the
// store too, so a reload before or during that turn still refuses the hand-off.
const reviewsSent = new Set<string>()
let reviewTurn: string | null = null

async function rememberReview($: EngineInterface): Promise<void> {
  const key = `review:${await $.session.id()}`
  if (reviewsSent.size || reviewTurn !== null) await $.store.set(key, { sent: [...reviewsSent], turnId: reviewTurn })
  else await $.store.delete(key)
}

async function delegateTool($: EngineInterface, input: Record<string, unknown>, signal: AbortSignal): Promise<string> {
  const current = partner!
  const task = typeof input.task === 'string' ? input.task : ''
  const why = typeof input.why === 'string' ? input.why : ''
  const began = await $.clock.now()
  counter += 1
  const id = `${Math.floor(began).toString(36)}-${counter}`
  waiting.add(id)
  try {
    await writeWhole($, `delegate-${id}.json`, { id, partnership: current.id, task, why })
    await crossed($, current.me, current.label, 'asked')
    $.ui.toast(`Asked ${current.label}: ${firstWords(task)}`)
    if (current.state_note) $.ui.toast(current.state_note)
    const opening = current.state_note ? `${current.state_note}.\n\n` : ''
    while ((await $.clock.now()) - began < WAIT_MS) {
      if (signal.aborted) return `${current.label} keeps the task; its answer will come as a message.`
      const answer = await readAnswer($, id)
      if (answer) {
        await succeeded($, ['rm', '-f', `${folder}/answer-${id}.json`])
        await crossed($, current.me, current.label, 'answered')
        $.ui.toast(answer.result.split('\n')[0]!.slice(0, 80))
        return opening + answer.result
      }
      await $.process.run(['sleep', '2'])
    }
    return `${current.label} is still on it; its answer will come as a message.`
  } finally {
    waiting.delete(id)
  }
}

// An answer whose tool call gave up, was interrupted, or died with a reload: it goes in as a plugin prompt.
async function deliverLateAnswers($: EngineInterface, path: string): Promise<void> {
  for (const entry of await $.fs.list(path)) {
    if (!entry.name.startsWith('answer-') || !entry.name.endsWith('.json')) continue
    const id = entry.name.slice('answer-'.length, -'.json'.length)
    if (waiting.has(id)) continue
    const answer = await readAnswer($, id)
    if (!answer) continue
    await succeeded($, ['rm', '-f', `${path}/${entry.name}`])
    if (answer.review) {
      reviewsSent.add(id)
      await rememberReview($)
    }
    try {
      const entered = await $.prompt.submit({ text: answer.late })
      if (entered.drop !== undefined) {
        reviewsSent.delete(id)
        await rememberReview($)
        $.ui.toast(`A late answer was not taken: ${entered.drop}`)
      }
    } catch (error) {
      reviewsSent.delete(id)
      await rememberReview($)
      $.ui.toast(`A late answer was not taken: ${String(error)}`)
    }
    if (partner) await crossed($, partner.me, partner.label, 'answered')
  }
}

// A task the partner hands this session: taken from its own folder, submitted, its turn's first-Stop reply filed as
// the answer. And your last reply to you, filed for the partner's profile.

// `review`: the panel asked for a review of the asker's change, so the task's turn reads and replies, changing nothing.
// `cwd`: a review's asker's folder, where that turn may run git reads; null on a task, or a drop that named none.
type TaskDrop = {
  link: string; nonce: string; role: 'task'; text: string; from: string; task: string; expires: number; review: boolean
  cwd: string | null
}
type Working = { link: string; nonce: string; from: string; turnId: string; stopped: string | null; review: boolean; cwd: string | null }

// Tasks taken and submitted, by nonce, until their turn starts.
const queued = new Map<string, { link: string; from: string; task: string; review: boolean; cwd: string | null }>()
// The task's turn; kept in the store too, so a reload mid-task still files its answer.
let working: Working | null = null
// A prompt you sent is waiting for its turn, and then that turn: its first Stop is your last reply.
let yoursNext = false
let yourTurn: string | null = null

async function remember($: EngineInterface): Promise<void> {
  const key = `task:${await $.session.id()}`
  if (working) await $.store.set(key, working)
  else await $.store.delete(key)
}

// The task and the review answer kept in the store, taken back once per load of the module: at session.start, or at
// the first guarded call when a plugin reload mid-task raised none. One read, shared by callers that overlap, so none
// sees them missing.
let recalled: Promise<void> | null = null
const recall = ($: EngineInterface): Promise<void> => recalled ??= (async () => {
  const id = await $.session.id()
  const kept = await $.store.get(`task:${id}`)
  // A task kept by a mod that filed no review flag was no review, and one that filed no folder names none.
  if (kept && typeof kept === 'object') {
    const was = kept as Partial<Working>
    working = { ...(kept as Working), review: was.review === true, cwd: typeof was.cwd === 'string' ? was.cwd : null }
  }
  const review = await $.store.get(`review:${id}`) as { sent?: unknown; turnId?: unknown } | undefined
  if (review && typeof review === 'object') {
    if (Array.isArray(review.sent)) for (const sent of review.sent) if (typeof sent === 'string') reviewsSent.add(sent)
    if (typeof review.turnId === 'string') reviewTurn = review.turnId
  }
})()

async function readTask($: EngineInterface, path: string): Promise<TaskDrop | null> {
  const drop = await readJson($, path)
  const whole = drop && drop.role === 'task' && typeof drop.text === 'string' && typeof drop.link === 'string'
    && typeof drop.nonce === 'string' && typeof drop.from === 'string' && typeof drop.expires === 'number'
  return whole ? {
    ...drop, task: typeof drop.task === 'string' ? drop.task : '', review: drop.review === true,
    cwd: typeof drop.cwd === 'string' ? drop.cwd : null,
  } : null
}

async function takeTasks($: EngineInterface, path: string): Promise<void> {
  const now = await $.clock.now()
  for (const entry of await $.fs.list(path)) {
    if (!entry.name.startsWith('task-') || !entry.name.endsWith('.json')) continue
    const drop = await readTask($, `${path}/${entry.name}`)
    if (!drop || !(drop.expires * 1000 >= now)) continue
    if (!(await succeeded($, ['mv', `${path}/${entry.name}`, `${path}/taken-${drop.link}.json`]))) continue
    queued.set(drop.nonce, { link: drop.link, from: drop.from, task: drop.task, review: drop.review, cwd: drop.cwd })
    let refused: string | null = null
    try {
      const entered = await $.prompt.submit({ text: drop.text })
      if (entered.drop !== undefined) refused = `the session did not take the task: ${entered.drop}`
    } catch (error) {
      refused = `the session did not take the task: ${String(error)}`
    }
    if (refused) {
      queued.delete(drop.nonce)
      await writeWhole($, `failed-${drop.link}.json`, { link: drop.link, reason: refused })
    }
  }
}

// The partner's part of turn.start: a prompt you sent begins your turn; a task's prompt begins the task's turn.
async function partnerTurnStart($: EngineInterface, e: TurnStartInput): Promise<void> {
  if (yoursNext) {
    yourTurn = e.turnId
    yoursNext = false
  }
  for (const id of reviewsSent) {
    if (!e.text.includes(`(link ${id})`)) continue
    reviewsSent.delete(id)
    reviewTurn = e.turnId
    await rememberReview($)
    break
  }
  for (const [nonce, task] of queued) {
    if (!e.text.includes(`(link ${nonce})`)) continue
    queued.delete(nonce)
    working = { link: task.link, nonce, from: task.from, turnId: e.turnId, stopped: null, review: task.review, cwd: task.cwd }
    await remember($)
    await writeWhole($, `started-${task.link}.json`, {})
    $.ui.toast(`“${task.from}” asked you: ${task.task}`)
    await crossed($, `“${task.from}”`, partner?.me ?? '', 'asked')
    break
  }
}

// Who asked for the review whose turn a call is in, on the main loop (a subagent's call carries its loop's id), or null.
// A call whose turn is unknown, as after a plugin reload mid-turn, counts as the review's while its task is kept: the
// lock fails closed.
async function reviewAsker($: EngineInterface, agentId: unknown): Promise<string | null> {
  if (agentId) return null
  await recall($)
  return working?.review && (running === null || running === working.turnId) ? working.from : null
}
const reviewOnly = (from: string): string => `“${from}” asked for a review only: this turn reads and replies, it changes nothing`
// A Bash call that is one git read of the review's asker's folder, which Claude Code marks as no read.
const readsAskersFolder = (tool: string, input: unknown): boolean =>
  tool === 'Bash' && typeof input === 'object' && input !== null && 'command' in input && typeof input.command === 'string'
  && isGitRead(input.command, working?.cwd ?? null)

// The partner's part of the first Stop: the turn's reply before any Stop hook answers it.
async function partnerStop($: EngineInterface, text: string): Promise<void> {
  if (working && working.turnId === running && working.stopped === null) {
    working.stopped = text
    await remember($)
  } else if (yourTurn && yourTurn === running) {
    if (text.trim()) await writeWhole($, 'reply.json', { text, at: await $.clock.now() })
    yourTurn = null
  }
}

const textOf = (content: SessionAppendInput['message']['content']): string =>
  content.filter(b => b.type === 'text').map(b => String(b.text)).join('\n')

// A Stop hook that sends the turn on files its feedback as a note of the engine's own making.
const sentOn = (e: SessionAppendInput): boolean =>
  e.origin.kind === 'engine' && textOf(e.message.content).startsWith('Stop hook feedback:')

// The partner's part of turn.complete, a subagent's aside: the task's answer is filed, or why it has none.
async function partnerTurnComplete($: EngineInterface, e: TurnCompleteInput): Promise<void> {
  // A turn no Stop hook sent on stopped with its answer; an interrupted one stopped with nothing.
  if (e.turnId === yourTurn) {
    yourTurn = null
    if (e.reason === 'answer' && e.answer.trim()) await writeWhole($, 'reply.json', { text: e.answer, at: await $.clock.now() })
  }
  if (e.turnId === reviewTurn) {
    reviewTurn = null
    await rememberReview($)
  }
  if (!working || working.turnId !== e.turnId) return
  const { link, nonce, from, stopped } = working
  working = null
  await remember($)
  const text = stopped?.trim() ? stopped : e.answer
  const failed = stopped?.trim() ? null : FAILED[e.reason] ?? (e.answer.trim() ? null : 'the turn ended without an answer')
  if (failed) await writeWhole($, `failed-${link}.json`, { link, reason: failed })
  else await writeWhole($, `result-${link}.json`, { link, nonce, text })
  await crossed($, `“${from}”`, partner?.me ?? '', 'answered')
}

// The partner's part of prompt.submit -> why your prompt goes back to the box, or null to let it in. A prompt you
// type during a task's turn would join the answer that goes back.
// What the model is told of its partner rides on the prompt, never in the system prompt, which Claude Code reads
// once per conversation: the introduction once per pairing and conversation, a profile when it changed, the untie.
async function partnerTold($: EngineInterface): Promise<string | null> {
  const key = `given:${await $.session.id()}`
  const given = (await $.store.get(key)) as { pair: string; key: string; label: string } | undefined
  let told: string | null = null
  if (partner && given?.pair !== partner.id) told = partner.introduction
  else if (partner && given?.key !== partner.key) told = `What the panel knows of your partner ${partner.label} now:\n${partner.profile}`
  else if (!partner && given) told = `You are no longer linked with ${given.label}; the partner tools now answer that.`
  if (told === null) return null
  if (partner) await $.store.set(key, { pair: partner.id, key: partner.key, label: partner.label })
  else await $.store.delete(key)
  return told
}

async function partnerHeldPrompt($: EngineInterface, e: PromptSubmitInput): Promise<string | null> {
  const yours = e.origin.kind === 'composer' || e.origin.kind === 'bridge'
  if (yours && working && running === working.turnId) {
    await $.prompt.fill({ text: e.text })
    $.ui.toast(`“${working.from}”'s task is running; send this when it ends`)
    return `“${working.from}”'s task is running`
  }
  return null
}

async function registerPartnerTools($: EngineInterface): Promise<void> {
  await $.tool.register({
    name: 'partner_read',
    description: 'Reads the latest exchanges (prompts and replies) of the Claude Code session this one is linked '
      + 'with in the agents sidebar. Only works while the two are linked.',
    inputSchema: { type: 'object', properties: { turns: { type: 'integer', minimum: 1, maximum: TURNS_MAX,
      description: 'How many of the latest exchanges to read (default 3).' } } },
  })
  await $.tool.register({
    name: 'partner_delegate',
    description: 'Hands the linked partner session a task and waits for its answer (up to ten minutes; a later '
      + 'answer arrives as a message). One task at a time between the two.',
    inputSchema: { type: 'object', required: ['task', 'why'], properties: {
      task: { type: 'string', description: 'The task, written for the partner to act on.' },
      why: { type: 'string', description: 'Why the partner is the better fit for it, in one line.' } } },
  })
}

// A shot's submit, main turn and first Stop survive a reload independently of partner work. Read the store
// inside the chain so two events arriving together cannot both start from the same notes or file.
let shotChain = Promise.resolve()
let shotTools: ShotTools | null = null
let markerFailing = false

function inShotOrder<T>(work: () => Promise<T>): Promise<T> {
  const result = shotChain.then(work)
  shotChain = result.then(() => undefined, () => undefined)
  return result
}

// A failed answer must leave the other shots in the same turn free to land.
async function writeShot($: EngineInterface, path: string, data: string | null): Promise<string | null> {
  let reason: string
  try {
    if (data === null) reason = 'the shot file is too large'
    else {
      const result = await replaceFile($, path, data, true)
      if (result.ok) return null
      reason = result.error
    }
  } catch (error) {
    reason = String(error)
  }
  $.ui.log(`Could not write ${path}: ${reason}`)
  return reason
}

async function serveMark($: EngineInterface, input: Record<string, unknown>): Promise<string> {
  if (input.agentId) return 'Not drawn: only the main conversation marks the photo'
  const path = await folderFor($)
  if (!path || !home) return 'Not drawn: this turn carries no photo from the phone camera'
  const memory = await $.store.get('shots:' + folderSession(path)) as ShotMemory | undefined
  const entries = readShots((await readJson($, path + '/shots.json'))?.shots)
  const call = markCall(home, memory?.turn ?? null, entries, input)
  if (typeof call === 'string') return 'Not drawn: ' + call
  const data = shotAnswer(call.photo, call.turn, '', call.marks)
  const error = await writeShot($, path + '/' + shotFile(call.photo), data)
  if (error !== null) return 'Not drawn: ' + error
  return 'Marked ' + call.photo + ': ' + call.marks.length + ' marks; the phone draws them beside your reply'
}

function shots($: EngineInterface, event: (memory: ShotMemory, base: string) => Change | null): Promise<void> {
  let index = 'shots.json'
  return inShotOrder(async () => {
    const path = await folderFor($)
    if (!path || !home) return
    index = path + '/shots.json'
    const key = 'shots:' + folderSession(path)
    const memory = (await $.store.get(key) as ShotMemory | undefined) ?? emptyShots()
    const change = event(memory, home)
    await $.store.set(key, memory)
    if (!change) return
    const before = readShots((await readJson($, index))?.shots)
    const marks = new Map<string, Mark[]>()
    if (change.kind === 'end' && !change.failure) {
      for (const shot of before) {
        if (shot.state !== 'working' || shot.turn !== change.turn) continue
        const file = await readJson($, path + '/' + shotFile(shot.photo))
        if (file?.turn !== change.turn || file.photo !== shot.photo) continue
        const list = checkedMarks(file.marks)
        if (typeof list !== 'string') marks.set(shot.photo, list)
      }
    }
    const after = changedShots(before, change, Math.floor(await $.clock.now() / 1000), marks)
    if (after === before) return
    if (change.kind === 'end') {
      for (const shot of after) {
        if (shot.state !== 'answered' || before.includes(shot)) continue
        const data = shotAnswer(shot.photo, shot.turn, change.text, marks.get(shot.photo))
        if (await writeShot($, path + '/' + shotFile(shot.photo), data) !== null) {
          shot.state = 'stopped'
          shot.reason = 'the answer could not be filed on the Mac'
        }
      }
    }
    if (await writeShot($, index, JSON.stringify({ shots: after })) !== null) return
    for (const old of before) {
      const current = after.find(s => s.photo === old.photo)
      if (!current || (current.state === 'working' && current !== old)) {
        try {
          await $.fs.remove(path + '/' + shotFile(old.photo))
        } catch {
          // A missing file needs no cleanup. A leftover answer is replaced whole on the next answer.
        }
      }
    }
  }).catch(error => $.ui.log(`Could not file ${index}: ${error}`)) // Filing a shot must never drop a prompt or stop the next write.
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await failTakenAsks($)
    await recall($)
    // A reload starts with whatever the box already holds, and a report an earlier load left may not match it.
    reportDraft($, (await $.prompt.read()).text)
    $.clock.every(TICK_MS, () => { void tick($) })
    await registerTaskTools($)
    try {
      shotTools = { tools: [(await $.tool.register(MARK_PHOTO)).tool] }
    } catch (error) {
      shotTools = { refused: String(error) }
    }
    await registerPartnerTools($)
    $.clock.every(TICK_MS, () => { void partnerTick($) })
    return started
  })

  // The serving hook for task, camera and partner tools. Any other tool passes on untouched.
  on('tool.call', async ($, e, next) => {
    // An MCP tool's input carries its own arguments untyped beside the envelope.
    const input = e as unknown as Record<string, unknown>
    if (e.tool === toolName(MARK_PHOTO.name) && !(shotTools && 'refused' in shotTools)) {
      return { result: await inShotOrder(() => serveMark($, input)).catch(error => 'Not drawn: ' + String(error)) }
    }
    const task = taskToolOf(e.tool)
    if (task) return { result: await serveTask($, task, input, next.signal) }
    if (e.tool !== tools.read && e.tool !== tools.delegate) return next(e)
    if (input.agentId) return { result: FROM_SUBAGENT }
    if (!partner) {
      const path = await folderFor($)
      if (path) await refreshPartner($, path)
    }
    if (!partner) return { result: (await linkingOn($)) ? NOT_LINKED : LINKING_OFF }
    if (e.tool === tools.read) return { result: await readTool($, input.turns) }
    // A tool served here never reaches tool.check, so a review's turn refuses the hand-off here.
    const asker = await reviewAsker($, input.agentId)
    if (asker !== null) return { result: reviewOnly(asker) }
    // A review answer submitted, or its turn open, refuses a call whose turn is unknown too: after a reload, closed.
    if ((reviewsSent.size || reviewTurn !== null) && (running === null || running === reviewTurn)) return { result: REVIEW_TURN }
    return { result: await delegateTool($, input, next.signal) }
  })

  // A review's turn reads and replies: a call the tool cannot say is a read is refused, but for a git read of the
  // asker's folder, and so are a subagent, which can outlive the turn, and a hand-off back, whatever they say of
  // themselves. A guard that fails is skipped and the call would run, so a failure denies it.
  on('tool.check', async ($, e, next) => {
    const asker = await reviewAsker($, e.agentId)
    const read = e.isReadOnly === true || readsAskersFolder(e.tool, e.input)
    if (asker !== null && (!read || e.tool === 'Agent' || e.tool === tools.delegate)) {
      return { decision: 'deny', reason: reviewOnly(asker) }
    }
    return next(e)
  }).catch(() => ({ decision: 'deny' }))

  on('turn.start', async ($, e, next) => {
    if (!e.agentId) await shots($, (memory, base) => started(memory, base, e.text, e.turnId))
    running = e.turnId
    lastReply = null
    const stamped = await folderFor($)
    if (stamped) await stampTools($, stamped)
    if (asked && asked.turnId === null && e.text.includes(`(link ${asked.nonce})`)) asked.turnId = e.turnId
    for (const [nonce, delivery] of delivering) {
      if (!e.text.includes(`(link ${nonce})`)) continue
      delivering.delete(nonce)
      await writeWhole($, `started-${delivery.link}.json`, {})
      const now = await $.clock.now()
      band = { from: delivery.from, to: delivery.to, fromHue: delivery.fromHue, toHue: delivery.toHue, state: 'delivered', since: now, until: now + CLEAR_MS }
      animate($)
      $.ui.toast(`“${delivery.from}” handed you its latest result`)
      $.ui.invalidate('ui.render')
      break
    }
    await partnerTurnStart($, e)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId) return next(e)
    await shots($, memory => completed(memory, e.turnId, e.answer, FAILED[e.reason]))
    if (e.turnId === running) running = null
    if (asked && asked.turnId === e.turnId) {
      const { link, nonce, to, stopped } = asked
      asked = null
      // A reply the turn stopped with is the result, whatever a hook sent the turn on to do after it.
      const text = stopped?.trim() ? stopped : e.answer
      const failed = stopped?.trim() ? null : FAILED[e.reason] ?? (e.answer.trim() ? null : 'the turn ended without an answer')
      if (failed) {
        await writeWhole($, `failed-${link}.json`, { link, reason: failed })
        $.ui.toast(`The link to “${to}” failed: ${failed}`)
      } else {
        await writeWhole($, `result-${link}.json`, { link, nonce, text })
        $.ui.toast(`Sent your latest result to “${to}”`)
      }
      const now = await $.clock.now()
      if (band) band = { ...band, state: 'sent', since: now, until: now + CLEAR_MS }
      animate($)
      $.ui.invalidate('ui.render')
    }
    await partnerTurnComplete($, e)
    return next(e)
  })

  // The turn's first Stop, read off the main loop's transcript rows: the model's last text before a Stop hook's
  // feedback is the reply the turn stopped with. Later feedback in the same turn follows the replies to those hooks.
  // A turn no hook sends on has no such note, and turn.complete's answer is then that reply.
  on('session.append', async ($, e, next) => {
    if (e.agentId) return next(e)
    if (e.message.type === 'attachment' && e.message.name === 'queued_command') {
      await shots($, (_, base) => ({ kind: 'mid-turn', names: mentions(base, textOf(e.message.content)) }))
    } else if (e.door === 'response') {
      const text = textOf(e.message.content)
      await shots($, memory => {
        if (memory.turn && text) memory.reply = text
        return null
      })
      if (running && text) lastReply = text
    } else if (e.door === 'note' && sentOn(e)) {
      await shots($, memory => {
        if (memory.turn && memory.stopped === null) memory.stopped = memory.reply ?? ''
        return null
      })
      if (!running) return next(e)
      const text = lastReply ?? ''
      lastReply = null
      if (asked?.turnId === running && asked.stopped === null) asked.stopped = text
      await partnerStop($, text)
    }
    return next(e)
  })

  // The box after each edit, and after each change no edit carries: a submit, a clear, a stash, a recalled prompt.
  on('prompt.edit', async ($, e, next) => {
    const box = await next(e)
    reportDraft($, box.text)
    return box
  })
  on('prompt.change', async ($, e, next) => {
    reportDraft($, e.text)
    return next(e)
  })

  // A prompt you type during the hand-off would join its reply; it goes back to the box instead. While the panel expects
  // its prompt, a queued submit (the panel's Enter, or your ctrl+x enter) goes in only as the panel typed it, and its
  // verdict says whether it went in.
  on('prompt.submit', async ($, e, next) => {
    const yours = e.origin.kind === 'composer' || e.origin.kind === 'bridge'
    const expected = await expectedSend($, e)
    if (expected && !expected.check.sent) return dropSent($, expected, e.text, expected.check.reason)
    if (!yours || !asked?.turnId || running !== asked.turnId) {
      const held = await partnerHeldPrompt($, e)
      if (held !== null) return dropSent($, expected, e.text, held)
      const result = await next(e)
      if (expected && result.drop === undefined) await fileTaken($, expected)
      if (expected && result.drop !== undefined) await fileDropped($, expected, e.text, result.drop)
      if (result.drop !== undefined) return result
      const images = (e.attachments ?? []).flatMap(item => item.type === 'image' && item.filename ? [item.filename] : [])
      await shots($, (memory, base) => submitted(memory, base, e.text, images, yours, e.turnId ?? null))
      // Yours only once every hook beneath has let it through: a dropped prompt starts no turn.
      if (yours) yoursNext = true
      const told = await partnerTold($)
      const camera = shotContext(home, e.text, images, yours, e.turnId ?? null, shotTools)
      const blocks = [told, camera].filter(block => block !== null)
      return blocks.length ? { ...result, context: [...(result.context ?? []), ...blocks] } : result
    }
    // The box takes text alone, so an image or file sent with the prompt has to be added again.
    await $.prompt.fill({ text: e.text })
    const attached = e.attachments?.[0]
    const extra = attached ? `, and add the ${attached.type} again` : ''
    $.ui.toast(`the hand-off is running; send this when it ends${extra}`)
    return dropSent($, expected, e.text, 'the hand-off is running')
  }).catch(($, e, next) => next(e))

  // On the right: each session as a chip, joined by a link that flows while A writes and locks once sent, then the state.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (!band && crossing) {
      // A partner crossing: `‹A› 🔗 ‹B› · asked`, then answered.
      const { Box, Text } = $.ui.resolve(e)
      const hue = crossing.state === 'asked' ? '#4a8fd6' : '#3fa66b'
      return (
        <Box width={e.props.bodyColumns} justifyContent="flex-end">
          <Text color={hue}>{`${crossing.from} 🔗 ${crossing.to} · ${crossing.state}`}</Text>
        </Box>
      )
    }
    if (!band) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    const now = await $.clock.now()
    const frame = Math.floor((now - band.since) / FRAME_MS)
    const writing = band.state === 'writing'
    const link = writing ? FLOW[frame % FLOW.length]! : '━━━'
    const mark = writing ? SPINNER[frame % SPINNER.length]! : '✓'
    const hue = STATE_HUE[band.state]
    return (
      <Box width={e.props.bodyColumns} justifyContent="flex-end">
        <Text>
          <Text backgroundColor={band.fromHue} color="#ffffff">{` ${band.from} `}</Text>
          <Text color={hue}>{` ${link} 🔗 ${link} `}</Text>
          <Text backgroundColor={band.toHue} color="#ffffff">{` ${band.to} `}</Text>
          <Text color={hue} bold={now - band.since < FLASH_MS}>{` ${mark} ${band.state}`}</Text>
        </Text>
      </Box>
    )
  })
}
