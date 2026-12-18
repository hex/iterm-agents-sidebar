// ABOUTME: Checks that each open of a terminal keeps its conversation with its own connection: a read acts only for the
// ABOUTME: run it reads for, so nothing an earlier connection says late reaches the terminal opened after it.
import Foundation
import Testing
@testable import PhonePairing

private typealias Runs = TerminalRuns<String>

/// RFC 6455's example key, accept and mask, as TerminalConversationTests uses them.
private let mask: [UInt8] = [0x37, 0xfa, 0x21, 0x3d]
private let switching = Data(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                              + "Sec-WebSocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=\r\n\r\n").utf8)
/// The phone's close of 1000 under that mask, and the Mac's echo of it.
private let close = Data([0x88, 0x82, 0x37, 0xfa, 0x21, 0x3d, 0x34, 0x12])
private let echo = Data([0x88, 0x02, 0x03, 0xe8])

private func talk() -> TerminalConversation {
    TerminalConversation(id: TerminalID("qL2v0k7Rz-9Xc_4bN1pA3w")!, key: Array("the sample nonce".utf8), mask: { mask })
}

/// A run whose socket is open on `connection`.
private func open(_ runs: inout Runs, on connection: String) -> Runs.Run {
    let run = runs.begin().run
    let taken = (runs.opened(talk(), for: run), runs.dialled(connection, for: run))
    #expect(taken == (true, true))
    let answered = runs.read(run) { $0.received(switching) }
    #expect(answered.opened)
    return run
}

@Test func aRunsReadsAndTheOwnersTypingGoToItsOwnConnection() {
    var runs = Runs()
    let run = open(&runs, on: "first")
    let read = runs.read(run) { $0.received(Data([0x82, 0x02, 0x68, 0x69, 0x89, 0x00])) }
    #expect(read.steps == [.show([0x68, 0x69]), .send(Data([0x8a, 0x80] + mask))])
    #expect(read.connection == "first")
    #expect(read.opened && !read.over)
    let typed = runs.act { $0.type([0x61]) }
    #expect(typed.steps == [.send(Data([0x82, 0x81] + mask + [0x61 ^ 0x37]))])
    #expect(typed.connection == "first")
}

@Test func aLateCloseOrEndFromTheRunTheOwnerLeftDoesNothingToTheTerminalOpenedAgain() {
    var runs = Runs()
    let first = open(&runs, on: "first")
    let left = runs.leave()
    #expect(left.steps == [.send(close)])
    #expect(left.connection == "first")
    #expect(left.over)
    _ = open(&runs, on: "second")
    // The first connection's read is still going: the Mac's echo of the close lands, then the stream's end.
    for late in [runs.read(first) { $0.received(echo) }, runs.read(first) { $0.connectionEnded() }] {
        #expect(late.steps == [])
        #expect(late.connection == nil)
        #expect(!late.over)
    }
    let typed = runs.act { $0.type([0x61]) }
    #expect(typed.steps.count == 1)
    #expect(typed.connection == "second")
    #expect(typed.opened && !typed.over)
}

@Test func anOldRunsEndWhileTheNextStillDialsLeavesTheNextItsConversation() {
    var runs = Runs()
    let first = open(&runs, on: "first")
    _ = runs.leave()
    let second = runs.begin().run
    let made = runs.opened(talk(), for: second)
    let late = runs.read(first) { $0.connectionEnded() }
    let dialled = runs.dialled("second", for: second)
    #expect(late.steps == [])
    #expect((made, dialled) == (true, true))
    let answered = runs.read(second) { $0.received(switching) }
    #expect(answered.opened)
    #expect(answered.connection == "second")
}

// Leaving while POST /term or the dial is still under way: what comes back for that run is not taken.
@Test func aRunLeftBeforeItsSocketWasDialledTakesNeitherAConversationNorAConnection() {
    var runs = Runs()
    let run = runs.begin().run
    let left = runs.leave()
    #expect(left.steps == [])
    #expect(left.connection == nil)
    #expect(left.over)
    let taken = (runs.opened(talk(), for: run), runs.dialled("late", for: run))
    #expect(taken == (false, false))
    let typed = runs.act { $0.type([0x61]) }
    #expect(typed.steps == [])
}

@Test func openingAgainOverAnOpenTerminalLeavesItFirst() {
    var runs = Runs()
    _ = open(&runs, on: "first")
    let again = runs.begin()
    #expect(again.left.steps == [.send(close)])
    #expect(again.left.connection == "first")
    #expect(again.left.over)
}

@Test func theMacsCloseEndsItsRunOnItsOwnConnectionAndTypingAfterItGoesNowhere() {
    var runs = Runs()
    let run = open(&runs, on: "first")
    let closed = runs.read(run) { $0.received(Data([0x88, 0x08, 0x03, 0xe8]) + Data("exited".utf8)) }
    #expect(closed.steps == [.send(close), .end(.exited)])
    #expect(closed.connection == "first")
    #expect(closed.over)
    let typed = runs.act { $0.type([0x61]) }
    #expect(typed.steps == [])
    #expect(typed.connection == nil)
}

// A dial that failed ends its run, once, and only while that run is the current one.
@Test func aRunEndsFromOutsideItsConversationOnlyWhileItIsCurrent() {
    var runs = Runs()
    let first = runs.begin().run
    let second = runs.begin().run
    let ended = [runs.end(first), runs.end(second), runs.end(second)]
    #expect(ended == [false, true, false])
}
