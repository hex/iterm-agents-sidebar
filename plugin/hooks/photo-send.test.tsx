// ABOUTME: Which prompt boxes hold only phone photos, and which submits are only the text the panel typed after them.
// ABOUTME: The pure rules behind photo-box.json and the check of a panel's prompt against send.json.
import { expect, test } from 'claude-code/testing'
import { boxKind, checkSend, chordReachesQueueSubmit } from './photo-send'

const HOME = '/home/test'
const NAME = 'abcdefghijklmnopqrst.jpg'
const mention = (folder: string, name = NAME, home = HOME) =>
  '@"' + home + '/Library/Application Support/agents-sidebar/' + folder + '/' + name + '" '
const photo = mention('phone-photos')
const shot = mention('phone-shots')
const image = (filename?: string, type: 'image' | 'document' = 'image') => ({ type, mediaType: 'image/jpeg', filename })

test('a box of phone photos alone reads photos, and any other text in it reads as a draft', async () => {
  const boxes = {
    empty: '',
    mention: photo,
    shot,
    pasted: '[Image #1]',
    both: photo + '[Image #2] ',
    'a letter after a photo': photo + 'h',
    'a letter after a paste': '[Image #1] h',
    'another folder': mention('phone-notes'),
    "another home's photo": mention('phone-photos', NAME, '/home/other'),
    'a name no phone gives': mention('phone-photos', 'abc.jpg'),
    'another file': '@"' + HOME + '/notes.txt" ',
    whitespace: '   ',
  }
  expect(Object.fromEntries(Object.entries(boxes).map(([name, text]) => [name, boxKind(HOME, text)]))).toEqual({
    empty: 'empty',
    mention: 'photos',
    shot: 'photos',
    pasted: 'photos',
    both: 'photos',
    'a letter after a photo': 'draft',
    'a letter after a paste': 'draft',
    'another folder': 'draft',
    "another home's photo": 'draft',
    'a name no phone gives': 'draft',
    'another file': 'draft',
    whitespace: 'draft',
  })
})

test('a submit passes only as the typed text after phone photos, with no image but a phone photo', async () => {
  const more = { sent: false, reason: 'Not sent: the prompt holds text the panel did not type' }
  const foreign = { sent: false, reason: 'Not sent: the prompt holds an image that is not a phone photo' }
  expect([
    checkSend(HOME, '', photo.trim(), []),
    checkSend(HOME, 'look\n  here ', '[Image #1] look\n  here', [image(NAME)]),
    checkSend(HOME, 'look', photo + '[Image #2] look', [image(NAME)]),
    checkSend(HOME, 'see [Image #1] above', '[Image #1] see [Image #1] above', [image(NAME)]),
    checkSend(HOME, 'compare ' + photo.trim(), photo + 'compare ' + photo.trim(), []),
    checkSend(HOME, 'look', 'mine ' + photo + 'look', []),
    checkSend(HOME, '', photo + 'h', []),
    checkSend(HOME, 'look', '[Image #1] look', [image()]),
    checkSend(HOME, 'look', '[Image #1] look', [image(NAME, 'document')]),
  ]).toEqual([{ sent: true }, { sent: true }, { sent: true }, { sent: true }, { sent: true }, more, more, foreign, foreign])
})

test('ctrl+x enter reaches chat:queueSubmit only by the keybindings.json Claude Code reads, with nothing that may take the chord', async () => {
  const chords = (bindings: Record<string, string>) => JSON.stringify({ bindings: [{ context: 'Chat', bindings }] })
  expect({
    'no keybindings.json': chordReachesQueueSubmit(null),
    'a block that binds nothing': chordReachesQueueSubmit(chords({})),
    'ctrl+x bound alone': chordReachesQueueSubmit(chords({ 'ctrl+x': 'chat:submit' })),
    'a block with no bindings': chordReachesQueueSubmit(JSON.stringify({ bindings: [{ context: 'Chat' }] })),
    'bindings that are not an array': chordReachesQueueSubmit(JSON.stringify({ bindings: { context: 'Chat', bindings: {} } })),
  }).toEqual({
    'no keybindings.json': true,
    'a block that binds nothing': true,
    'ctrl+x bound alone': false,
    'a block with no bindings': false,
    'bindings that are not an array': false,
  })
})
