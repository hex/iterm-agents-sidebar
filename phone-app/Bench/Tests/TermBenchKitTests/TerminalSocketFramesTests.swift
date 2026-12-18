// ABOUTME: The terminal socket's wire format against spec decision 8's values.
// ABOUTME: Ways it can fail: a size the Mac refuses gets built, a resize spelled other than {"resize":[c,r]}, input bytes changed, an exit misread.
import Foundation
import Testing
@testable import TermBenchKit

@Test func resizeAtTheLimitsIsTheSpecsJSON() throws {
    #expect(TerminalUpMessage.resize(try TerminalSize(cols: 20, rows: 5)).encoded == .text("{\"resize\":[20,5]}"))
    #expect(TerminalUpMessage.resize(try TerminalSize(cols: 500, rows: 200)).encoded == .text("{\"resize\":[500,200]}"))
}

@Test func sizesPastTheLimitsCannotBeBuilt() {
    #expect(throws: TerminalSize.Refusal.columnsOutOfRange(19)) { try TerminalSize(cols: 19, rows: 24) }
    #expect(throws: TerminalSize.Refusal.columnsOutOfRange(501)) { try TerminalSize(cols: 501, rows: 24) }
    #expect(throws: TerminalSize.Refusal.rowsOutOfRange(4)) { try TerminalSize(cols: 80, rows: 4) }
    #expect(throws: TerminalSize.Refusal.rowsOutOfRange(201)) { try TerminalSize(cols: 80, rows: 201) }
}

@Test func inputTravelsAsTheSameBytes() {
    #expect(TerminalUpMessage.input([0x1b, 0x5b, 0x41, 0x00, 0xff]).encoded == .binary(Data([0x1b, 0x5b, 0x41, 0x00, 0xff])))
}

@Test func onlyACloseOf1000ExitedIsAnExit() {
    #expect(TerminalDownEvent.close(code: 1000, reason: Data("exited".utf8)) == .exited)
    #expect(TerminalDownEvent.close(code: 1000, reason: nil) == .closed(code: 1000, reason: ""))
    #expect(TerminalDownEvent.close(code: 1001, reason: Data("exited".utf8)) == .closed(code: 1001, reason: "exited"))
    #expect(TerminalDownEvent.close(code: 1008, reason: Data("forgotten".utf8)) == .closed(code: 1008, reason: "forgotten"))
}

@Test func downMessagesKeepTheirKind() {
    #expect(TerminalDownEvent.message(binary: Data([0x41, 0x0d, 0x0a])) == .output([0x41, 0x0d, 0x0a]))
    #expect(TerminalDownEvent.message(text: "{}") == .unexpectedText("{}"))
}

@Test func terminalIDsArePathSafe() {
    #expect(TerminalID("3f2a9c1b7e5d4a60b8c2d1e0f9a8b7c6")?.text == "3f2a9c1b7e5d4a60b8c2d1e0f9a8b7c6")
    #expect(TerminalID("3f2a9c1b/../../live") == nil)
    #expect(TerminalID("3f2a9c1b%2f7e5d4a60b8c2") == nil)
    #expect(TerminalID("short") == nil)
}
