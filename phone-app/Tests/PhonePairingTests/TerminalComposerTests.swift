// ABOUTME: Checks what the composer's Send types into the pane: the text, then Enter, one line break typed as Enter, or
// ABOUTME: text with breaks inside a bracketed paste when the pane asked for one.
import Testing
@testable import PhonePairing

private func bytes(_ text: String) -> [UInt8] { Array(text.utf8) }

@Test func aLineIsTypedThenEnter() {
    #expect(TerminalComposer.bytes("run the tests", bracketedPaste: false) == bytes("run the tests") + [0x0d])
    // A single line never needs a paste, whatever the pane asked for.
    #expect(TerminalComposer.bytes("café", bracketedPaste: true) == [0x63, 0x61, 0x66, 0xc3, 0xa9, 0x0d])
}

@Test func lineBreaksGoInsideABracketedPasteWhenThePaneAskedForOne() {
    let pasted = TerminalComposer.bytes("first\nsecond", bracketedPaste: true)
    #expect(pasted == bytes("\u{1b}[200~first\rsecond\u{1b}[201~") + [0x0d])
    // Dictation and pasted text can carry CR LF: one break, as a terminal's paste sends it.
    #expect(TerminalComposer.bytes("first\r\nsecond", bracketedPaste: true) == pasted)
}

@Test func withoutABracketedPasteEachLineBreakIsTypedAsEnter() {
    #expect(TerminalComposer.bytes("first\nsecond", bracketedPaste: false) == bytes("first\rsecond\r"))
}

@Test func emptyTextTypesNothing() {
    #expect(TerminalComposer.bytes("", bracketedPaste: false) == nil)
}
