// ABOUTME: How a notice quotes text from the network: escaped so nothing in it can hide, reorder or break the line,
// ABOUTME: and at most 80 characters shown, escapes counted as shown.

import Testing
@testable import PhonePairing

@Test(arguments: [
    ("Date", #""Date""#),
    ("line\nnext\t\"q\"\\", #""line\nnext\t\"q\"\\""#),
    // A right-to-left override and a zero-width space would reorder or hide what follows them.
    ("a\u{202E}b\u{200B}c\u{2066}d\u{FEFF}e", #""a\u{202E}b\u{200B}c\u{2066}d\u{FEFF}e""#),
    ("bell\u{7}esc\u{1B}del\u{7F}c1\u{85}", #""bell\u{7}esc\u{1B}del\u{7F}c1\u{85}""#),
    ("Café 🍰", #""Café 🍰""#),
])
func echoedTextIsQuotedWithWhatCouldHideEscaped(text: String, shown: String) {
    #expect(echoed(text) == shown)
}

@Test func echoedTextShowsAtMostEightyCharactersEscapesIncluded() {
    #expect(echoed(String(repeating: "x", count: 80)) == "\"" + String(repeating: "x", count: 80) + "\"")
    #expect(echoed(String(repeating: "x", count: 81)) == "\"" + String(repeating: "x", count: 80) + "\"…")
    // Two bytes each, and still 80 shown.
    #expect(echoed(String(repeating: "é", count: 100)) == "\"" + String(repeating: "é", count: 80) + "\"…")
    // Each escape shows 5 characters, and none is cut in half.
    #expect(echoed(String(repeating: "\u{1}", count: 100)) == "\"" + String(repeating: #"\u{1}"#, count: 16) + "\"…")
}
