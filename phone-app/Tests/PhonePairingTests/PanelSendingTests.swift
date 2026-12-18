// ABOUTME: Checks how a panel request's send ends: its reply counts toward reaching the Mac only while the run that sent
// ABOUTME: it goes on, a failure reads as PanelResult's, and a cancelled send throws CancellationError.
import Foundation
import Testing
@testable import PhonePairing

private let session = PanelSessionID("s")!

private func okReply() throws -> HTTPReply {
    let body = #"{"ok": true}"#
    return try HTTPReply.parse(Data(("HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: \(body.utf8.count)\r\n"
        + "Connection: close\r\n\r\n" + body).utf8))
}

/// The panel's runs and how many replies counted toward reaching the Mac.
@MainActor
private final class Panel {
    var runs = PanelRuns()
    var replies = 0
}

@MainActor @Test func aReplyCountsTowardReachingTheMacOnlyWhileTheRunThatSentItGoesOn() async throws {
    let panel = Panel()
    let run = panel.runs.begin()
    let ok = try okReply()
    #expect(try await PanelSending.send(.focus(session), for: run, runs: { panel.runs }, exchange: { ok },
                                        replied: { panel.replies += 1 }) == .answered(PanelDone()))
    #expect(panel.replies == 1)
    // A lock ends the run while the request is out: its answer still reads, and counts for nothing.
    #expect(try await PanelSending.send(.focus(session), for: run, runs: { panel.runs },
                                        exchange: { panel.runs.end(); return ok },
                                        replied: { panel.replies += 1 }) == .answered(PanelDone()))
    #expect(panel.replies == 1)
    let later = panel.runs.begin()
    _ = try await PanelSending.send(.focus(session), for: run, runs: { panel.runs }, exchange: { ok },
                                    replied: { panel.replies += 1 })
    #expect(panel.replies == 1)
    _ = try await PanelSending.send(.focus(session), for: later, runs: { panel.runs }, exchange: { ok },
                                    replied: { panel.replies += 1 })
    #expect(panel.replies == 2)
}

@MainActor @Test func aSendThatFailedReadsAsItsFailureAndCountsForNothing() async throws {
    let panel = Panel()
    let run = panel.runs.begin()
    #expect(try await PanelSending.send(.focus(session), for: run, runs: { panel.runs },
                                        exchange: { throw MacDialError.macNotFound }, replied: { panel.replies += 1 })
        == .notSent(MacDialError.macNotFound.localizedDescription))
    #expect(try await PanelSending.send(.focus(session), for: run, runs: { panel.runs },
                                        exchange: { throw MacConnectionError.closedBeforeReply },
                                        replied: { panel.replies += 1 })
        == .noAnswer("The Mac closed the connection before sending a reply."))
    #expect(panel.replies == 0)
}

@MainActor @Test func aSendCancelledAsItsReplyLandsReturnsTheAnswer() async throws {
    let panel = Panel()
    let run = panel.runs.begin()
    let ok = try okReply()
    let task = Task { @MainActor in
        try await PanelSending.send(.focus(session), for: run, runs: { panel.runs }, exchange: {
            withUnsafeCurrentTask { $0?.cancel() }
            return ok
        }, replied: { panel.replies += 1 })
    }
    #expect(try await task.value == .answered(PanelDone()))
    #expect(panel.replies == 1)
}

@MainActor @Test func aSendWhoseTaskIsCancelledThrowsCancellation() async throws {
    let panel = Panel()
    let run = panel.runs.begin()
    let task = Task { @MainActor in
        try await PanelSending.send(.focus(session), for: run, runs: { panel.runs }, exchange: {
            withUnsafeCurrentTask { $0?.cancel() }
            throw MacConnectionError.closedBeforeReply
        }, replied: { panel.replies += 1 })
    }
    await #expect(throws: CancellationError.self) { try await task.value }
    #expect(panel.replies == 0)
}
