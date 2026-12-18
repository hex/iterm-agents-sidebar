// ABOUTME: Camera shots from the owner's prompt through the main turn and its first Stop, including reloads.
// ABOUTME: The kit checks the session's whole files and the order in which the daemon can see them.
import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'
import { F, HOME, SETTINGS, TRANSCRIPT, world, type World } from './test-world'

const index = F + '/shots.json'
const names = [...'abcdefghijklmnopqr'].map(c => c.repeat(20) + '.jpg')
const a = names[0]!, b = names[1]!
const path = (name: string) => F + '/shot-' + name.slice(0, -4) + '.json'
const stroke = (name: string) => '@"' + HOME + '/Library/Application Support/agents-sidebar/phone-shots/' + name + '" '
const row = (photo: string, state = 'working', turn = 'X', reason: string | null = null) =>
  ({ photo, state, turn, at: 1000, reason })
const file = (photo: string, text: string, turn = 'X', cut = false) => ({ photo, turn, text, cut, marks: [] })
const read = (w: World, key = index) => JSON.parse(w.files.get(key) ?? 'null')
const load = ($: any) => $.session.start({ cwd: '/work', surface: 'terminal', isInteractive: true })
async function setup($: any, on: On) {
  const w = world(on)
  w.shotEvents = []
  w.files.set(SETTINGS, JSON.stringify({ links: false }))
  w.clock = mock.clock(on, { now: 1_000_000 })
  await load($)
  return w
}
const submit = ($: any, text: string, kind = 'composer', turnId?: string, attachments?: object[]) =>
  $.prompt.submit({ text, wait: false, origin: { kind }, turnId, attachments })
const start = ($: any, text: string, turnId = 'X', agentId?: string) => $.turn.start({ text, turnId, agentId })
const end = ($: any, answer = 'done', turnId = 'X', reason = 'answer', agentId?: string) =>
  $.turn.complete({ turnId, answer, durationMs: 10, isAborted: reason === 'aborted', reason, agentId })
async function begin($: any, photos = [a], turn = 'X') {
  const text = photos.map(stroke).join('')
  await submit($, text)
  await start($, text, turn)
}

const camera = "This image came from the Agents sidebar phone camera. Your reply shows on the phone; mcp__agents-sidebar__mark_photo points at places in it. Its positions are fractions of the photo from 0 to 1 as you see it, so it never needs the photo's pixel size."

test('one camera block follows the partner introduction and returns on the next shot', async ($, on) => {
  const w = world(on)
  const clock = mock.clock(on, { now: 1_000_000 })
  const introduction = 'You are linked with “bravo”. bravo profile'
  w.files.set(F + '/partner.json', JSON.stringify({ id: 'P1', me: '“alpha”', label: '“bravo”', transcript: TRANSCRIPT,
    profile: 'bravo profile', key: 'k1', introduction, state_note: null }))
  await load($)
  await clock.advance(1000)
  expect((await submit($, stroke(a))).context).toEqual([introduction, camera])
  expect((await submit($, stroke(a) + stroke(b))).context).toEqual([camera])
})

test('only an idle shot gets camera context, never a queued shot', async ($, on) => {
  await setup($, on)
  const queued = await submit($, stroke(a), 'composer', 'X')
  const idle = await submit($, stroke(a))
  expect([queued.context ?? [], idle.context ?? []]).toEqual([[], [camera]])
})

test('a bridge prompt gets camera context only with a shot', async ($, on) => {
  await setup($, on)
  const plain = await submit($, 'look', 'bridge')
  const pasted = await submit($, 'look', 'bridge', undefined, [{ type: 'image', mediaType: 'image/jpeg', filename: b }])
  expect([plain.context ?? [], pasted.context ?? []]).toEqual([[], [camera]])
})

test('a plugin prompt gets no camera context for the same shot as the owner', async ($, on) => {
  await setup($, on)
  const other = await $.prompt.submit({ text: stroke(a), wait: false, origin: { kind: 'plugin', plugin: 'other' } })
  const owner = await submit($, stroke(a))
  expect([other.context ?? [], owner.context ?? []]).toEqual([[], [camera]])
})

test('camera context requires a successful mark_photo registration', async ($, on) => {
  const w = world(on)
  w.refuses = name => name === 'mark_photo' ? 'not allowed' : null
  await load($)
  const refused = await submit($, stroke(a))
  w.refuses = null
  await load($)
  const registered = await submit($, stroke(a))
  expect([refused.context ?? [], registered.context ?? []]).toEqual([[], [camera]])
})

test('a shot works with linking off, and the answer lands before its entry', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  expect(read(w)).toEqual({ shots: [row(a)] })
  await end($)
  expect(read(w, path(a))).toEqual(file(a, 'done'))
  expect(read(w)).toEqual({ shots: [row(a, 'answered')] })
  expect(w.shotEvents).toEqual(['write ' + index, 'write ' + path(a), 'write ' + index])
})

test('a Send photo, a bare name, another home and an unsubmitted mention tie nothing', async ($, on) => {
  const w = await setup($, on)
  const text = stroke(a).replace('phone-shots', 'phone-photos') + b + stroke(b).replace(HOME, '/other')
  await submit($, text)
  await start($, text + stroke(a))
  await end($)
  expect(w.shotEvents).toEqual([])
})

test('a bridge submit with an image filename ties a paste only to its own prompt', async ($, on) => {
  const w = await setup($, on)
  await submit($, 'look', 'bridge', undefined, [{ type: 'image', mediaType: 'image/jpeg', filename: b }])
  await start($, 'look')
  expect(read(w)).toEqual({ shots: [row(b)] })
  await end($)
  await start($, 'look', 'Y')
  expect(read(w)).toEqual({ shots: [row(b, 'answered')] })
})

for (const count of [2, 9]) {
  test('the last eight of ' + count + ' strokes share one answer', async ($, on) => {
    const w = await setup($, on)
    const photos = names.slice(0, count)
    await begin($, photos)
    await end($)
    const kept = photos.slice(-8).reverse()
    expect(read(w)).toEqual({ shots: kept.map(name => row(name, 'answered')) })
    for (const name of kept) expect(read(w, path(name))).toEqual(file(name, 'done'))
    if (count === 9) expect(read(w, path(a))).toBe(null)
  })
}

for (const [reason, words] of [
  ['aborted', 'the turn was interrupted'], ['error', 'the turn ended on an API error'],
  ['refusal', 'the model refused'], ['answer', 'the turn ended without an answer'],
] as const) {
  test(reason + ' without an answer stops the shot', async ($, on) => {
    const w = await setup($, on)
    await begin($)
    await end($, ' \t', 'X', reason)
    expect(read(w)).toEqual({ shots: [row(a, 'stopped', 'X', words)] })
    expect(read(w, path(a))).toBe(null)
  })
}

test('a queued shot waits through the running turn and ties to the next main turn with its name', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await submit($, stroke(b), 'composer', 'X')
  expect(read(w)).toEqual({ shots: [row(b, 'queued'), row(a)] })
  await start($, stroke(b), 'child', 'agent')
  await end($)
  expect(read(w)).toEqual({ shots: [row(a, 'answered'), row(b, 'queued')] })
  expect(read(w, path(b))).toBe(null)
  await start($, stroke(b), 'Y')
  expect(read(w)).toEqual({ shots: [row(b, 'working', 'Y'), row(a, 'answered')] })
})

test('only a main queued_command stops a queued shot and the row goes through unchanged', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await submit($, stroke(b), 'composer', 'X')
  w.shotEvents = []
  const append = async (text: string, agentId?: string, name = 'queued_command') => {
    const message = { type: 'attachment', name, role: 'user', content: [{ type: 'text', text }] }
    const result = await $.session.append({ door: 'attachment', message, uuid: 'q', origin: { kind: 'engine' }, agentId })
    expect(result.message).toEqual(message)
  }
  await append(stroke(a))
  await append(stroke(b), 'worker')
  await append(stroke(b), undefined, 'nested_memory')
  expect(w.shotEvents).toEqual([])
  await append(stroke(a) + stroke(b) + 'describe')
  const stopped = row(b, 'stopped', 'X', 'Claude took it mid-turn without the photo; look at the terminal')
  expect(read(w)).toEqual({ shots: [stopped, row(a)] })
  expect(w.shotEvents).toEqual(['write ' + index])
  await end($)
  expect(read(w)).toEqual({ shots: [row(a, 'answered'), stopped] })
  expect(read(w, path(b))).toBe(null)
})

test('a peer quoting the queued path cannot tie it', async ($, on) => {
  const w = await setup($, on)
  await start($, 'running')
  await submit($, stroke(a), 'composer', 'X')
  await end($)
  await submit($, stroke(a), 'peer')
  await start($, stroke(a), 'Y')
  expect(read(w)).toEqual({ shots: [row(a, 'queued')] })
})

test('a queued copy keeps the working shot’s answer until its own turn starts', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await submit($, stroke(a), 'composer', 'X')
  expect(read(w)).toEqual({ shots: [row(a)] })
  await end($)
  expect(read(w)).toEqual({ shots: [row(a, 'answered')] })
  expect(read(w, path(a))).toEqual(file(a, 'done'))
  await start($, stroke(a), 'Y')
  expect(read(w)).toEqual({ shots: [row(a, 'working', 'Y')] })
  expect(read(w, path(a))).toBe(null)
})

test('peer and plugin prompts cannot claim a shot or displace an unrelated submit', async ($, on) => {
  const w = await setup($, on)
  await submit($, stroke(a))
  await submit($, 'hello', 'peer')
  await start($, stroke(a))
  await submit($, stroke(a), 'peer', 'X')
  await submit($, stroke(b), 'peer', 'X')
  expect(read(w)).toEqual({ shots: [row(a)] })
  await end($)
  for (const kind of ['plugin', 'peer', 'unclassified']) {
    await submit($, stroke(b), kind)
    await start($, stroke(b), kind)
    await end($, 'other', kind)
  }
  expect(read(w)).toEqual({ shots: [row(a, 'answered')] })
})

test('only a new main turn stops a working shot whose end was not heard', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await submit($, stroke(b))
  await start($, stroke(b), 'sub', 'agent')
  await end($, 'subanswer', 'sub', 'answer', 'agent')
  expect(read(w)).toEqual({ shots: [row(a)] })
  await start($, stroke(b), 'Y')
  await end($, 'late')
  expect(read(w)).toEqual({ shots: [row(b, 'working', 'Y'), row(a, 'stopped', 'X', "the turn's end was not heard")] })
})

test('a reload mid-turn still files the answer', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await load($)
  await end($)
  expect(read(w, path(a))).toEqual(file(a, 'done'))
})

test('a subagent before the first Stop and a reload after it preserve the main reply', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  const reply = (text: string) => $.session.append({ door: 'response', uuid: 'r', origin: { kind: 'model', model: 'claude' },
    message: { role: 'assistant', type: 'assistant', content: [{ type: 'text', text }] } } as any)
  const stop = () => $.session.append({ door: 'note', uuid: 'n', origin: { kind: 'engine' },
    message: { role: 'user', type: 'user', isMeta: true, content: [{ type: 'text', text: 'Stop hook feedback:\ncontinue' }] } } as any)
  await reply('first')
  await start($, stroke(a), 'sub', 'agent')
  await stop()
  await load($)
  await reply('second')
  await stop()
  await end($, 'third')
  expect(read(w, path(a))).toEqual(file(a, 'first'))
})

for (const fails of [false, true]) {
  test('resubmitting publishes working before removing the old answer, delete fails: ' + fails, async ($, on) => {
    const w = await setup($, on)
    await begin($)
    await end($)
    w.shotEvents = []
    if (fails) w.failedRemove = path(a)
    await begin($, [a], 'Y')
    expect(w.shotEvents).toEqual(['write ' + index, 'remove ' + path(a)])
    expect(read(w)).toEqual({ shots: [row(a, 'working', 'Y')] })
    expect(read(w, path(a))).toEqual(fails ? file(a, 'done') : null)
    await end($, 'fresh', 'Y')
    expect(read(w, path(a))).toEqual(file(a, 'fresh', 'Y'))
  })
}

test('eight working shots survive nine other shots and the oldest file goes', async ($, on) => {
  const w = await setup($, on)
  await begin($, names.slice(0, 8))
  await end($)
  await begin($, names.slice(8, 16), 'Y')
  await submit($, stroke(names[16]!), 'composer', 'Y')
  expect(read(w)).toEqual({ shots: [row(names[16]!, 'queued', 'Y'),
    ...names.slice(8, 16).reverse().map(n => row(n, 'working', 'Y')),
    ...names.slice(1, 8).reverse().map(n => row(n, 'answered'))] })
  expect(read(w, path(a))).toBe(null)
})

test('a failed shot write stops only its own shot', async ($, on) => {
  const lines = reports(on)
  const w = await setup($, on)
  await begin($, [a, b])
  w.failedMove = path(a)
  await end($)
  expect(read(w)).toEqual({ shots: [row(b, 'answered'), row(a, 'stopped', 'X', 'the answer could not be filed on the Mac')] })
  expect(read(w, path(a))).toBe(null)
  expect(read(w, path(b))).toEqual(file(b, 'done'))
  expect(lines).toEqual(['Could not write ' + path(a) + ': full'])
})

for (const [answer, text, cut] of [
  ['🌿'.repeat(16000), '🌿'.repeat(16000), false],
  ['\ud800'.repeat(16000), '', false],
  ['a\x00\x7f\u0085\n\tb' + 'x'.repeat(16000), 'a\n\tb' + 'x'.repeat(15996), true],
] as const) {
  test('clean and cap the shot file starting with ' + answer.codePointAt(0), async ($, on) => {
    const w = await setup($, on)
    await begin($)
    await end($, answer)
    expect(read(w, path(a))).toEqual(file(a, text, 'X', cut))
    expect(encodeURIComponent(w.files.get(path(a))!).replace(/%../g, 'x').length <= 68096).toBe(true)
  })
}

test('submit notes keep sixteen names even when a turn can take only eight', async ($, on) => {
  const w = await setup($, on)
  await submit($, names.slice(0, 17).map(stroke).join(''))
  await load($)
  await start($, stroke(a) + stroke(b))
  expect(read(w)).toEqual({ shots: [row(b)] })
})

test('queued submits that overlap both land, including a pasted image', async ($, on) => {
  const w = await setup($, on)
  await start($, 'running')
  await Promise.all([submit($, stroke(a), 'composer', 'X'),
    submit($, 'image', 'bridge', 'X', [{ type: 'image', filename: b }])])
  await end($)
  expect(read(w)).toEqual({ shots: [row(b, 'queued'), row(a, 'queued')] })
  expect(read(w, path(a))).toBe(null)
  expect(read(w, path(b))).toBe(null)
  await start($, 'image', 'Y')
  expect(read(w)).toEqual({ shots: [row(b, 'working', 'Y'), row(a, 'queued')] })
})

test('a failed index write lets the queued prompt through and the next shot lands', async ($, on) => {
  const lines = reports(on)
  const w = await setup($, on)
  w.failedMove = index
  expect(await submit($, stroke(a), 'composer', 'X')).toEqual({ text: stroke(a) })
  expect(lines).toEqual(['Could not write ' + index + ': full'])
  delete w.failedMove
  await begin($, [b], 'Y')
  expect(read(w)).toEqual({ shots: [row(b, 'working', 'Y')] })
})

test('a failed index rename leaves the previously published answer intact', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await end($)
  w.failedMove = index
  await begin($, [a], 'Y')
  expect(read(w)).toEqual({ shots: [row(a, 'answered')] })
  expect(read(w, path(a))).toEqual(file(a, 'done'))
})

const markTool = 'mcp__agents-sidebar__mark_photo'
const marker = F + '/shot-tools.json'
const box = { kind: 'box', x: 0.1, y: 0.2, w: 0.4, h: 0.8 }
const arrow = { kind: 'arrow', from: [0, 0], to: [1, 1], label: 'Here' }
const label = { kind: 'label', x: 0.5, y: 0, text: 'Top' }
const ring = { ...box, kind: 'ring' }
const mark = async ($: any, marks: unknown, extra: object = {}) =>
  (await $.tool.call({ tool: markTool, marks, ...extra })).result
const marked = (photo: string, count: number) =>
  'Marked ' + photo + ': ' + count + ' marks; the phone draws them beside your reply'

function reports(on: On) {
  const lines: string[] = []
  on('ui.log', ($, e) => { lines.push(e.text); return { value: undefined } })
  return lines
}

// The world already answers these hooks. Refuse selected writes before they reach the in-memory file or store.
function refuseWrites(on: On, eventToRefuse: 'fs.write' | 'store.set', key: string, failures = [1]): On {
  let attempt = 0
  return ((event: any, hook: any, matched?: any) => {
    if (event === eventToRefuse) return on(event, ($, e, next) => {
      if (('path' in e ? e.path : e.key) === key && failures.includes(++attempt)) {
        return { deny: 'disk full' }
      }
      return hook($, e, next)
    })
    return matched ? on(event, hook, matched) : on(event, hook)
  }) as On
}

test('a failed shot store write reports the index and lets this prompt and the next shot through', async ($, on) => {
  const lines = reports(on)
  const w = await setup($, refuseWrites(on, 'store.set', 'shots:sess-1'))
  expect((await submit($, stroke(a))).text).toBe(stroke(a))
  expect(lines).toEqual(['Could not file ' + index + ': HooksError: agents-sidebar: $.store.set: disk full'])
  await begin($, [b])
  expect(read(w)).toEqual({ shots: [row(b)] })
})

test('a failing shot marker reports once until a write succeeds and prompts still go through', async ($, on) => {
  const lines = reports(on)
  const w = await setup($, refuseWrites(on, 'fs.write', marker, [1, 2, 4]))
  const report = 'Could not write ' + marker + ': HooksError: agents-sidebar: $.fs.write: disk full'
  await w.clock.advance(1000)
  expect(lines).toEqual([report])
  await w.clock.advance(1000)
  expect(lines).toEqual([report])
  expect((await submit($, stroke(a))).text).toBe(stroke(a))
  await start($, stroke(a))
  expect(read(w, marker)).toEqual({ session: 'sess-1', tools: [markTool] })
  await w.clock.advance(1000)
  expect(lines).toEqual([report, report])
})

test('only mark_photo joins the four tools, and each tick and turn stamps its full name without a process', async ($, on) => {
  const w = world(on)
  const clock = mock.clock(on, { now: 1_000_000 })
  const tools: string[] = []
  w.refuses = name => { tools.push(name); return null }
  await load($)
  expect(tools.sort()).toEqual(['mark_photo', 'partner_delegate', 'partner_read', 'task_begin', 'task_report'])
  await clock.advance(1000)
  expect(read(w, marker)).toEqual({ session: 'sess-1', tools: [markTool] })
  w.files.delete(marker)
  await clock.advance(1000)
  expect(read(w, marker)).toEqual({ session: 'sess-1', tools: [markTool] })
  w.files.delete(marker)
  await start($, 'hello')
  expect(read(w, marker)).toEqual({ session: 'sess-1', tools: [markTool] })
  expect(w.runs.filter(argv => argv.some(arg => arg.includes('shot-tools')))).toEqual([])
})

test('the shot marker carries the registration refusal', async ($, on) => {
  const w = world(on)
  const clock = mock.clock(on, { now: 1_000_000 })
  w.refuses = name => name === 'mark_photo' ? 'not allowed' : null
  await load($)
  await clock.advance(1000)
  expect(read(w, marker)).toEqual({ session: 'sess-1', refused: 'HooksError: agents-sidebar: $.tool.register: not allowed' })
})

test('a subagent cannot mark or displace the main turn, whose marks survive its answer', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  await start($, 'work', 'sub', 'worker')
  expect(await mark($, [box], { agentId: 'worker' })).toBe('Not drawn: only the main conversation marks the photo')
  expect(await mark($, [ring, { ...arrow, label: ' H\nere\u202e' }, { ...label, text: 'T\u2066op' }])).toBe(
    'Marked ' + a + ': 3 marks; the phone draws them beside your reply')
  const marks = [ring, arrow, label]
  expect(read(w, path(a))).toEqual({ ...file(a, ''), marks })
  await end($)
  expect(read(w, path(a))).toEqual({ ...file(a, 'done'), marks })
})

test('a photo must belong to this turn, and queued names never count', async ($, on) => {
  await setup($, on)
  const none = 'Not drawn: this turn carries no photo from the phone camera'
  expect(await mark($, [box])).toBe(none)
  await start($, 'working')
  await submit($, stroke(a), 'composer', 'X')
  expect(await mark($, [box])).toBe(none)
  expect(await mark($, [box], { photo: a })).toBe('Not drawn: ' + a + ' is not a phone camera photo of this turn')
  await end($)
  await begin($, [a], 'Y')
  await submit($, stroke(b), 'composer', 'Y')
  expect(await mark($, [box], { photo: b })).toBe('Not drawn: ' + b + ' is not a phone camera photo of this turn')
  expect(await mark($, [box])).toBe(marked(a, 1))
})

test('a second call replaces the marks, by bare name, full path or quoted mention', async ($, on) => {
  const w = await setup($, on)
  await begin($, [a, b])
  expect(await mark($, [box])).toBe('Not drawn: name the photo; this turn carries 2')
  const full = stroke(a).slice(2, -2)
  const wrong = full.replace('phone-shots', 'phone-photos')
  expect(await mark($, [box], { photo: wrong })).toBe('Not drawn: ' + wrong + ' is not a phone camera photo of this turn')
  for (const [photo, item] of [[a, box], [full, ring], [stroke(a).trim(), arrow]]) {
    expect(await mark($, [item], { photo })).toBe(marked(a, 1))
    expect(read(w, path(a))).toEqual({ ...file(a, ''), marks: [item] })
  }
  await end($, '')
  expect(read(w)).toEqual({ shots: [row(b, 'stopped', 'X', 'the turn ended without an answer'), row(a, 'answered')] })
  expect(read(w, path(a))).toEqual({ ...file(a, ''), marks: [arrow] })
})

test('invalid marks refuse the whole call without repairing a mark or changing the shot', async ($, on) => {
  const w = await setup($, on)
  await begin($)
  for (const [marks, reason] of [
    [[], 'give 1 to 16 marks'], [Array(17).fill(box), 'give 1 to 16 marks'],
    [[ring, label, { ...box, x: 0.72 }], "mark 3's x + w is 0.72 + 0.4, past the right edge"],
    [[{ ...ring, y: 0.5 }], "mark 1's y + h is 0.5 + 0.8, past the bottom edge"],
    [[{ ...box, x: 0.6000000000000002 }], "mark 1's x + w is 0.6000000000000002 + 0.4, past the right edge"],
    [[{ ...ring, y: 0.345678 }], "mark 1's y + h is 0.345678 + 0.8, past the bottom edge"],
    [[{ ...box, w: 0 }], "mark 1's w must be over 0 and at most 1"],
    [[{ ...label, x: true }], "mark 1's x must be a number from 0 to 1"],
    [[{ ...arrow, to: [0, 2] }], "mark 1's to must be [x, y] from 0 to 1"],
    [[{ ...label, text: 'x'.repeat(41) }], "mark 1's text must be 1 to 40 characters"],
    [[{ ...ring, label: '\n' }], "mark 1's label must be 1 to 40 characters"],
    [[{ kind: 'line' }], "mark 1's kind must be box, ring, arrow or label"],
  ]) expect(await mark($, marks)).toBe('Not drawn: ' + reason)
  expect(read(w, path(a))).toBe(null)
})

test('overlapping calls each write a whole new file even after the old turn failed to delete its answer', async ($, on) => {
  const lines = reports(on)
  const w = await setup($, on)
  await begin($)
  await end($, 'old')
  w.failedRemove = path(a)
  await begin($, [a], 'Y')
  expect(read(w, path(a))).toEqual(file(a, 'old'))
  w.failedMove = path(a)
  expect(await mark($, [ring])).toBe('Not drawn: full')
  expect(lines).toEqual(['Could not write ' + path(a) + ': full'])
  delete w.failedMove
  expect(await Promise.all([mark($, [box]), mark($, [arrow, label])])).toEqual([marked(a, 1), marked(a, 2)])
  expect(read(w, path(a))).toEqual({ ...file(a, '', 'Y'), marks: [arrow, label] })
})
