// ABOUTME: Which prompt boxes hold only phone photos, and whether a submit is only the text the panel typed after them.
// ABOUTME: Pure rules for the mod: link.tsx reads the box, send.json and the submit, and files what they say.

import type { PromptSubmitAttachment } from 'claude-code'

const NAME = /^[a-z]{20}\.jpg$/
const NAME_LENGTH = 24
const FOLDERS = ['phone-photos', 'phone-shots']
const IMAGE_TOKEN = /\[Image #\d+\]/g
const QUEUE_SUBMIT = 'chat:queueSubmit'
const MORE_TEXT = 'Not sent: the prompt holds text the panel did not type'
const FOREIGN_IMAGE = 'Not sent: the prompt holds an image that is not a phone photo'

// What the prompt box holds: nothing, phone photos and whitespace alone, or anything else, which is a draft.
export type BoxKind = 'empty' | 'draft' | 'photos'
export type SendCheck = { sent: true } | { sent: false; reason: string }

// The text with each phone photo mention and each [Image #N] token taken out, and how many there were. A mention's
// prefix is matched literally, even if HOME holds characters special to a regular expression.
function withoutPhotos(home: string, text: string): { rest: string; photos: number } {
  let photos = 0
  let rest = text
  for (const folder of FOLDERS) {
    const prefix = '@"' + home + '/Library/Application Support/agents-sidebar/' + folder + '/'
    const [head = '', ...parts] = rest.split(prefix)
    rest = head + parts.map(part => {
      if (part[NAME_LENGTH] !== '"' || !NAME.test(part.slice(0, NAME_LENGTH))) return prefix + part
      photos += 1
      return part.slice(NAME_LENGTH + 1)
    }).join('')
  }
  rest = rest.replace(IMAGE_TOKEN, () => {
    photos += 1
    return ''
  })
  return { rest, photos }
}

export function boxKind(home: string, text: string): BoxKind {
  if (text === '') return 'empty'
  const { rest, photos } = withoutPhotos(home, text)
  return photos > 0 && rest.trim() === '' ? 'photos' : 'draft'
}

// A submit the panel typed into a box of phone photos goes only as typed: `typed` after the photos, and no image but
// a phone photo pasted at full size. Both sides are compared without their phone photos and [Image #N] tokens, since a
// reply may name either, and trimmed, since Claude Code trims the text it submits.
export function checkSend(home: string, typed: string, text: string, attachments: readonly PromptSubmitAttachment[]): SendCheck {
  if (attachments.some(item => item.type !== 'image' || !NAME.test(item.filename ?? ''))) return { sent: false, reason: FOREIGN_IMAGE }
  const same = withoutPhotos(home, text).rest.trim() === withoutPhotos(home, typed).rest.trim()
  return same ? { sent: true } : { sent: false, reason: MORE_TEXT }
}

// Whether ctrl+x enter, the chord the panel types as its Enter after phone photos, reaches chat:queueSubmit by the text
// of keybindings.json (null: there is none): not where the file binds the chord or ctrl+x alone, names
// chat:queueSubmit at all, or is not the { bindings: [{ context, bindings }] } that Claude Code reads.
export function chordReachesQueueSubmit(keybindings: string | null): boolean {
  if (keybindings === null) return true
  if (keybindings.includes(QUEUE_SUBMIT)) return false
  let parsed: unknown
  try {
    parsed = JSON.parse(keybindings)
  } catch {
    return false
  }
  const blocks = isRecord(parsed) ? parsed.bindings : undefined
  return Array.isArray(blocks)
    && blocks.every(block => isRecord(block) && isRecord(block.bindings) && Object.keys(block.bindings).every(chord => !takesQueueChord(chord)))
}

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === 'object' && value !== null && !Array.isArray(value)

// A bound chord that is ctrl+x enter, or ctrl+x alone, which would take the chord's first key, in any case and with
// control for ctrl, return for enter.
function takesQueueChord(chord: string): boolean {
  const [first, second, ...more] = chord.trim().toLowerCase().split(/\s+/)
  return (first === 'ctrl+x' || first === 'control+x') && more.length === 0
    && (second === undefined || second === 'enter' || second === 'return')
}
