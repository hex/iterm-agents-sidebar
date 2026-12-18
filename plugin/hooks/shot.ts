// ABOUTME: Which camera shots reached a main turn, what its first Stop answered, and what the daemon can read.
// ABOUTME: Pure rules for the mod. link.tsx owns the store, the clock and the ordered file changes.

import type { ToolSpec } from 'claude-code'
import { clean } from './task-line'

const NAME = /^[a-z]{20}\.jpg$/
const MARKER_MAX = 68_096
const PER_TURN = 8
const NOTE_LIMIT = 16

export type Shot = {
  photo: string; state: 'working' | 'answered' | 'stopped' | 'queued'; turn: string; at: number; reason: string | null
}
type Note = { photo: string; owner: boolean; turn: string | null; paste: string | null }
export type ShotMemory = { turn: string | null; reply: string | null; stopped: string | null; notes: Note[] }
export type Change =
  | { kind: 'mid-turn'; names: string[] }
  | { kind: 'queued' | 'start'; turn: string; names: string[] }
  | { kind: 'end'; turn: string; text: string; failure: string | null }

export const emptyShots = (): ShotMemory => ({ turn: null, reply: null, stopped: null, notes: [] })
export const shotFile = (name: string) => 'shot-' + name.slice(0, -4) + '.json'

// The prefix is literal, even if HOME contains characters special to a regular expression.
export function mentions(home: string, text: string): string[] {
  const prefix = '@"' + home + '/Library/Application Support/agents-sidebar/phone-shots/'
  return text.split(prefix).slice(1).filter(part => part[24] === '"').map(part => part.slice(0, 24)).filter(name => NAME.test(name))
}

function latest(names: string[], limit: number): string[] {
  return [...new Set(names.reverse())].slice(0, limit)
}

const MARK_TOOL = 'mcp__agents-sidebar__mark_photo'
const CAMERA_CONTEXT = 'This image came from the Agents sidebar phone camera. Your reply shows on the phone; '
  + MARK_TOOL + " points at places in it. Its positions are fractions of the photo from 0 to 1 as you see it, so it never needs the photo's pixel size."

export function shotContext(home: string | null, text: string, images: string[], owner: boolean, turn: string | null,
                            registration: ShotTools | null): string | null {
  if (!owner || turn !== null || !registration || !('tools' in registration) || !registration.tools.includes(MARK_TOOL)) return null
  return images.some(name => NAME.test(name)) || (home && mentions(home, text).length) ? CAMERA_CONTEXT : null
}

// A paste has no path in turn.start. Match the submitted text once, alongside the image filenames the engine supplied.
export function submitted(memory: ShotMemory, home: string, text: string, images: string[], owner: boolean, turn: string | null): Change | null {
  const pasted = images.filter(name => NAME.test(name))
  const names = latest([...mentions(home, text), ...pasted], NOTE_LIMIT)
  if (!names.length) return null
  const notes = names.map(photo => ({ photo, owner, turn, paste: owner && pasted.includes(photo) ? text : null }))
  memory.notes = [...notes, ...memory.notes.filter(note => !names.includes(note.photo))].slice(0, NOTE_LIMIT)
  return owner && turn ? { kind: 'queued', turn, names } : null
}

export function started(memory: ShotMemory, home: string, text: string, turn: string): Change {
  memory.turn = turn
  memory.reply = memory.stopped = null
  const pasted = memory.notes.filter(note => note.paste === text).map(note => note.photo).reverse()
  const names = latest([...mentions(home, text), ...pasted], PER_TURN).filter(photo =>
    memory.notes.some(note => note.photo === photo && note.owner))
  memory.notes = memory.notes.filter(note => !names.includes(note.photo))
  return { kind: 'start', turn, names }
}

export function completed(memory: ShotMemory, turn: string, answer: string, failed?: string): Change | null {
  if (memory.turn !== turn) return null
  memory.turn = null
  const text = memory.stopped?.trim() ? memory.stopped : answer
  return { kind: 'end', turn, text, failure: failed ?? null }
}

// Names from disk can become paths to remove. Admit only the same bare names as the strokes.
export function readShots(value: unknown): Shot[] {
  if (!Array.isArray(value)) return []
  return value.filter(s => s && typeof s.photo === 'string' && NAME.test(s.photo) && typeof s.turn === 'string'
    && ['working', 'answered', 'stopped', 'queued'].includes(s.state) && typeof s.at === 'number'
    && (s.reason === null || typeof s.reason === 'string'))
}

// Changes go first, newest stroke first within a submit. Unchanged entries keep their order and timestamp.
export function changedShots(before: Shot[], change: Change, at: number, marks: Map<string, Mark[]>): Shot[] {
  const changed: Shot[] = []
  if (change.kind === 'mid-turn') {
    for (const shot of before) {
      if (shot.state === 'queued' && change.names.includes(shot.photo)) {
        changed.push({ ...shot, state: 'stopped', at, reason: 'Claude took it mid-turn without the photo; look at the terminal' })
      }
    }
  } else if (change.kind !== 'end') {
    const { turn, kind } = change
    for (const photo of change.names) {
      if (kind === 'queued' && before.some(s => s.photo === photo && s.state === 'working' && s.turn === turn)) continue
      changed.push({ photo, state: kind === 'queued' ? 'queued' : 'working', turn, at, reason: null })
    }
  }
  for (const shot of before) {
    if (shot.state !== 'working' || changed.some(s => s.photo === shot.photo)) continue
    if (change.kind === 'start' && shot.turn !== change.turn) {
      changed.push({ ...shot, state: 'stopped', at, reason: "the turn's end was not heard" })
    } else if (change.kind === 'end' && shot.turn === change.turn) {
      const reason = change.failure ?? (change.text.trim() || marks.has(shot.photo) ? null : 'the turn ended without an answer')
      changed.push({ ...shot, state: reason ? 'stopped' : 'answered', at, reason })
    }
  }
  if (!changed.length) return before
  const older = before.filter(shot => !changed.some(s => s.photo === shot.photo))
  let others = 0
  return [...changed, ...older].filter(shot => shot.state === 'working' || ++others <= PER_TURN)
}

function bytes(text: string): number {
  let count = 0
  for (const ch of text) {
    const n = ch.codePointAt(0)!
    count += n < 128 ? 1 : n < 2048 ? 2 : n < 65536 ? 3 : 4
  }
  return count
}

export function shotAnswer(photo: string, turn: string, answer: string, marks: Mark[] = []): string | null {
  const points = [...answer.replace(/[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]/gu, '')]
  for (let size = Math.min(points.length, 16000); ; size = Math.max(0, size - 1000)) {
    const text = points.slice(0, size).join('')
    const data = JSON.stringify({ photo, turn, text, cut: size < points.length, marks })
    if (bytes(data) <= MARKER_MAX) return data
    if (!size) return null
  }
}

const coordinate = { type: 'number', minimum: 0, maximum: 1 }
const extent = { type: 'number', exclusiveMinimum: 0, maximum: 1 }
const point = { type: 'array', minItems: 2, maxItems: 2, items: coordinate }
const caption = { type: 'string', minLength: 1, maxLength: 40 }

export const MARK_PHOTO: ToolSpec = {
  name: 'mark_photo',
  isDeferred: false,
  description: 'Draws marks on a photo the user sent from the Agents sidebar phone camera in this turn: boxes, rings, '
    + 'arrows and labels. Positions run from 0 to 1 across and down the photo as you see it, with 0,0 at its top left. '
    + 'The phone shows the marks over the photo beside your reply. Use it when pointing at a place in the photo answers '
    + 'better than words alone. It works only in a turn whose prompt holds a photo from the phone camera. '
    + 'Each call replaces the marks drawn before on that photo.',
  inputSchema: { type: 'object', required: ['marks'], properties: {
    photo: { type: 'string', description: "The photo's file name, such as abcdefghijklmnopqrst.jpg; its full path as the "
      + 'prompt shows it, with or without the @ and the quotes, works too. Needed only when the prompt holds more than one.' },
    marks: { type: 'array', minItems: 1, maxItems: 16,
      description: 'numbers: finite, 0 to 1; w and h over 0; x + w and y + h at most 1. label and text: 1 to 40 characters.',
      items: { oneOf: [
        ...['box', 'ring'].map(kind => ({
          type: 'object', additionalProperties: false, required: ['kind', 'x', 'y', 'w', 'h'],
          description: kind === 'box' ? 'a rectangle; x, y its top left' : 'an ellipse inside that rectangle',
          properties: { kind: { const: kind }, x: coordinate, y: coordinate, w: extent, h: extent, label: caption },
        })),
        { type: 'object', additionalProperties: false, required: ['kind', 'from', 'to'], description: 'the head at "to"',
          properties: { kind: { const: 'arrow' }, from: point, to: point, label: caption } },
        { type: 'object', additionalProperties: false, required: ['kind', 'x', 'y', 'text'], description: 'a pill centred on x, y',
          properties: { kind: { const: 'label' }, x: coordinate, y: coordinate, text: caption } },
      ] } },
  } },
}

export type ShotTools = { tools: string[] } | { refused: string }
export const shotMarker = (session: string, registration: ShotTools) => JSON.stringify({ session, ...registration })

export type Mark = Record<string, unknown>
const unit = (value: unknown): value is number => typeof value === 'number' && value >= 0 && value <= 1

function checkedMark(value: unknown): Mark | string {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return 'value must be an object'
  const fields = value as Mark
  const kind = fields.kind
  const mark: Mark = { kind }
  if (kind === 'arrow') {
    for (const key of ['from', 'to']) {
      const pair = fields[key]
      if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(unit)) return key + ' must be [x, y] from 0 to 1'
      mark[key] = pair
    }
  } else if (kind === 'box' || kind === 'ring' || kind === 'label') {
    for (const [axis, size, edge] of [['x', 'w', 'right'], ['y', 'h', 'bottom']] as const) {
      const origin = fields[axis]
      if (!unit(origin)) return axis + ' must be a number from 0 to 1'
      mark[axis] = origin
      if (kind === 'label') continue
      const length = fields[size]
      if (!unit(length) || !length) return size + ' must be over 0 and at most 1'
      if (origin + length > 1) {
        return axis + ' + ' + size + ' is ' + String(origin) + ' + ' + String(length) + ', past the ' + edge + ' edge'
      }
      mark[size] = length
    }
  } else return 'kind must be box, ring, arrow or label'
  if (kind === 'label' || 'label' in fields) {
    const key = kind === 'label' ? 'text' : 'label'
    const raw = fields[key]
    const text = typeof raw === 'string' ? clean(raw.replace(/[\x80-\x9f\ud800-\udfff]/gu, ''), raw.length) : ''
    if (!text || [...text].length > 40) return key + ' must be 1 to 40 characters'
    mark[key] = text
  }
  for (const key of Object.keys(fields)) if (!Object.hasOwn(mark, key)) return key + ' is not a field of a ' + kind
  return mark
}

export function checkedMarks(value: unknown): Mark[] | string {
  if (!Array.isArray(value) || !value.length || value.length > 16) return 'give 1 to 16 marks'
  const marks: Mark[] = []
  for (const item of value) {
    const mark = checkedMark(item)
    if (typeof mark === 'string') return 'mark ' + (marks.length + 1) + "'s " + mark
    marks.push(mark)
  }
  return marks
}

export function markCall(home: string, turn: string | null, shots: Shot[], input: Record<string, unknown>):
    string | { photo: string; turn: string; marks: Mark[] } {
  const working = shots.filter(s => s.state === 'working' && s.turn === turn)
  if (!turn || (!working.length && input.photo === undefined)) return 'this turn carries no photo from the phone camera'
  let photo: string
  if (input.photo === undefined) {
    if (working.length > 1) return 'name the photo; this turn carries ' + working.length
    photo = working[0]!.photo
  } else {
    const raw = typeof input.photo === 'string' ? input.photo : JSON.stringify(input.photo)
    const name = raw.trim().replace(/^@/, '').replace(/^"(.*)"$/, '$1')
    const slash = name.lastIndexOf('/')
    photo = name.slice(slash + 1)
    if ((slash >= 0 && name.slice(0, slash) !== home + '/Library/Application Support/agents-sidebar/phone-shots')
        || !NAME.test(photo) || !working.some(s => s.photo === photo)) {
      return clean(raw, raw.length) + ' is not a phone camera photo of this turn'
    }
  }
  const marks = checkedMarks(input.marks)
  return typeof marks === 'string' ? marks : { photo, turn, marks }
}
