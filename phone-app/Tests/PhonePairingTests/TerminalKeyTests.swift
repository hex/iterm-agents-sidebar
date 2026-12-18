// ABOUTME: Checks the bytes each key of the terminal's key bar types, against xterm's control sequences as the
// ABOUTME: terminal benchmark recorded them, fresh and after tmux's attach turns on application cursor keys.
import Testing
@testable import PhonePairing

@Test func eachKeyTypesXtermsBytes() {
    let fresh = TerminalKey.allCases.map { $0.bytes(applicationCursor: false) }
    #expect(fresh == [[0x1b], [0x03], [0x09], [0x1b, 0x5b, 0x5a],
                      [0x1b, 0x5b, 0x44], [0x1b, 0x5b, 0x41], [0x1b, 0x5b, 0x42], [0x1b, 0x5b, 0x43],
                      [0x0d], [0x02, 0x6e]])
}

// tmux's attach sets DECCKM on the phone's terminal; only the arrows read it.
@Test func theArrowsFollowApplicationCursorKeysAndNothingElseDoes() {
    let attached = TerminalKey.allCases.map { $0.bytes(applicationCursor: true) }
    #expect(attached == [[0x1b], [0x03], [0x09], [0x1b, 0x5b, 0x5a],
                         [0x1b, 0x4f, 0x44], [0x1b, 0x4f, 0x41], [0x1b, 0x4f, 0x42], [0x1b, 0x4f, 0x43],
                         [0x0d], [0x02, 0x6e]])
}
