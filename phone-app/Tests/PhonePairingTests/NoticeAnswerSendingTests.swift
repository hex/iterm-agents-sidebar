// ABOUTME: Checks how the answer a notification's button sends reads once it ended: before a connection was ready, after,
// ABOUTME: and cut by its limit on either side.
import Foundation
import PhoneNotice
import Testing
@testable import PhonePairing

private enum End: Sendable {
    case reply(Int, String)
    case failure(any Error)
    /// The exchange is still going when the limit comes.
    case none
}

private struct Case: Sendable, CustomTestStringConvertible {
    let testDescription: String
    let ready: Bool
    let end: End
    let reads: PanelResult<PanelDone>
}

private let cases = [
    Case(testDescription: "taken", ready: true, end: .reply(200, #"{"ok": true}"#), reads: .answered(PanelDone())),
    Case(testDescription: "refused by the Mac", ready: true, end: .reply(409, #"{"error": "it asks something else", "code": "changed"}"#),
         reads: .refused(.declined("it asks something else"))),
    Case(testDescription: "refused with its key perhaps in the pane", ready: true,
         end: .reply(409, #"{"error": "iTerm2 did not answer key 1 of 1 within 5 s: it may be in the pane", "code": "unanswered", "typed": 1}"#),
         reads: .noAnswer("iTerm2 did not answer key 1 of 1 within 5 s: it may be in the pane")),
    Case(testDescription: "refused before any key", ready: true,
         end: .reply(409, #"{"error": "no question is waiting", "code": "no_question", "typed": 0}"#),
         reads: .refused(.declined("no question is waiting"))),
    Case(testDescription: "no address answered", ready: false, end: .failure(MacDialError.macNotFound),
         reads: .notSent(MacDialError.macNotFound.localizedDescription)),
    Case(testDescription: "failed before ready", ready: false, end: .failure(MacConnectionError.network("no route")),
         reads: .notSent("The connection failed: no route.")),
    Case(testDescription: "cut before ready", ready: false, end: .none,
         reads: .notSent("No address of the Mac answered in time.")),
    Case(testDescription: "closed after ready", ready: true, end: .failure(MacConnectionError.closedBeforeReply),
         reads: .noAnswer("The Mac closed the connection before sending a reply.")),
    Case(testDescription: "a dial's failure after ready", ready: true, end: .failure(MacDialError.provenAddressRefused),
         reads: .noAnswer(MacDialError.provenAddressRefused.localizedDescription)),
    Case(testDescription: "cut after ready", ready: true, end: .none,
         reads: .noAnswer("The Mac did not reply before the connection deadline.")),
]

@Test(arguments: cases)
@MainActor private func anAnswerIsNotSentOnlyWhenItEndedBeforeAConnectionWasReady(_ case_: Case) async throws {
    let request = PanelRequest.answerNotice(NoticeID("0123456789abcdef0123456789abcdef")!, .yes)
    let result = await NoticeAnswerSending.send(request, within: .milliseconds(50)) { ready in
        if case_.ready { ready() }
        switch case_.end {
        case let .reply(status, body):
            let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(body.utf8.count)\r\n"
                + "Connection: close\r\n\r\n"
            return try HTTPReply.parse(Data((head + body).utf8))
        case let .failure(error): throw error
        case .none:
            try await Task.sleep(for: .seconds(60))
            throw TaskNeverEnded()
        }
    }
    #expect(result == case_.reads)
}
