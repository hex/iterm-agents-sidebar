// ABOUTME: Checks which ends of a voice answer prove delivery, prove no typing, or leave it uncertain.
import Foundation
import Testing
@testable import PhonePairing

private enum End: Sendable {
    case reply(Int, String)
    case lost, limit, cancelled, lateReply, missingType
}

private struct Case: Sendable, CustomTestStringConvertible {
    let testDescription: String
    let ready: Bool
    let end: End
    let expected: VoiceResult

    init(_ name: String, _ end: End, _ expected: VoiceResult, ready: Bool = true) {
        testDescription = name
        self.ready = ready
        self.end = end
        self.expected = expected
    }
}

private let cases: [Case] = [
    Case("typed", .reply(200, #"{"ok":true}"#), .sent),
    Case("no JSON content type", .missingType, .unknown),
    Case("success after the limit", .lateReply, .unknown),
    Case("false", .reply(200, #"{"ok":false}"#), .unknown),
    Case("one", .reply(200, #"{"ok":1}"#), .unknown),
    Case("extra field", .reply(200, #"{"ok":true,"other":0}"#), .unknown),
    Case("bad request", .reply(400, #"{"error":"malformed body"}"#), .notSent("malformed body")),
    Case("wrong role", .reply(403, #"{"error":"wrong certificate role"}"#), .notSent("wrong certificate role")),
    Case("gone", .reply(409, #"{"error":"no question is waiting","code":"no_question","typed":0}"#),
         .notSent("The question was answered or changed.")),
    Case("answered", .reply(409, #"{"error":"already answered from the card","code":"answered","typed":0}"#),
         .notSent("The question was answered or changed.")),
    Case("another", .reply(409, #"{"error":"another question stands now","code":"replaced","typed":0}"#),
         .notSent("The question was answered or changed.")),
    Case("synchronized", .reply(409, #"{"error":"synchronize-panes is on.","code":"tmux_synchronized","typed":0}"#),
         .notSent("synchronize-panes is on.")),
    Case("one key", .reply(409, #"{"error":"cut","typed":1}"#), .unknown),
    Case("no count", .reply(409, #"{"error":"cut"}"#), .unknown),
    Case("false count", .reply(409, #"{"error":"cut","typed":false}"#), .unknown),
    Case("typing failed", .reply(500, #"{"error":"failed"}"#), .unknown),
    Case("suspended", .reply(503, #"{"error":"phone access changed"}"#), .unknown),
    Case("still typing", .reply(504, #"{"error":"still typing"}"#), .unknown),
    Case("unreadable", .reply(200, "{"), .unknown),
    Case("lost before ready", .lost, .notSent("The connection failed: no route."), ready: false),
    Case("lost after ready", .lost, .unknown),
    Case("limit before ready", .limit, .notSent("No address of the Mac answered in time."), ready: false),
    Case("limit after ready", .limit, .unknown),
    Case("cancel before ready", .cancelled, .notSent("The request was cancelled."), ready: false),
    Case("cancel after ready", .cancelled, .unknown),
]

/// The deadline of 50 ms cuts this wait short, however long other tests hold the main actor.
private let exchangeWait = Duration.seconds(60)

@Test(arguments: cases)
@MainActor private func aVoiceAnswerIsSentOnlyWhenEveryKeyLanded(_ example: Case) async {
    let result = await VoiceSending.send(.answer(Data()), within: .milliseconds(50)) { ready in
        if example.ready { ready() }
        switch example.end {
        case let .reply(status, body):
            return HTTPReply(status: status, headers: ["content-type": "application/json"], body: Data(body.utf8))
        case .missingType:
            return HTTPReply(status: 200, headers: [:], body: Data(#"{"ok":true}"#.utf8))
        case .lateReply:
            try? await Task.sleep(for: exchangeWait)
            #expect(Task.isCancelled)
            return accepted
        case .lost: throw MacConnectionError.network("no route")
        case .limit:
            try await Task.sleep(for: exchangeWait)
            Issue.record("The deadline did not cancel the exchange")
            throw TaskNeverEnded()
        case .cancelled:
            // Cancel only this exchange. The task reference never leaves the synchronous closure.
            withUnsafeCurrentTask { $0?.cancel() }
            throw CancellationError()
        }
    }
    #expect(result == example.expected)
}

private let accepted = HTTPReply(status: 200, headers: ["content-type": "application/json"],
                                 body: Data(#"{"ok":true}"#.utf8))

@Test @MainActor private func aCancelledCallerStartsNoExchange() async {
    let caller = Task { @MainActor in
        // A pre-cancelled send returns in this turn. Waiting for a cancelled child can give
        // the same refusal, but it hands the main actor back to the next task first.
        let nextTurn = Task { @MainActor in !Task.isCancelled }
        // Cancel this caller alone. The reference stays inside the synchronous closure.
        withUnsafeCurrentTask { $0?.cancel() }
        let result = await VoiceSending.send(.answer(Data())) { _ in
            Issue.record("A cancelled caller started the exchange")
            return accepted
        }
        nextTurn.cancel()
        let yielded = await nextTurn.value
        #expect(!yielded)
        return result
    }
    #expect(await caller.value == .notSent("The request was cancelled."))
}

@Test @MainActor private func successAfterTheCallerCancelledIsUnknown() async throws {
    let (started, signal) = AsyncStream.makeStream(of: Void.self)
    let caller = Task<VoiceResult, any Error> {
        defer { signal.finish() }
        return await VoiceSending.send(.answer(Data()), within: .seconds(5)) { ready in
            ready()
            signal.yield(())
            try? await Task.sleep(for: .seconds(1))
            #expect(Task.isCancelled)
            return accepted
        }
    }
    let cancellation = Task {
        for await _ in started {
            caller.cancel()
            break
        }
    }
    defer { cancellation.cancel() }
    let result = try await bounded(caller)
    #expect(result == .unknown)
}

private let waiting: [(Int, VoiceResult)] = [
    (200, .waiting(Data(#"{"waiting":[]}"#.utf8))),
    (403, .forbidden),
    (503, .unknown),
]

@Test(arguments: waiting)
@MainActor private func waitingRequiresSuccess(_ status: Int, _ expected: VoiceResult) async {
    let result = await VoiceSending.send(.waiting) { ready in
        ready()
        return HTTPReply(status: status, headers: ["content-type": "application/json"],
                         body: Data(#"{"waiting":[]}"#.utf8))
    }
    #expect(result == expected)
}
