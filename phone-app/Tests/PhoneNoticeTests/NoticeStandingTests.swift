// ABOUTME: Checks which notices already on the phone no longer stand, from the sessions the Mac's frame lists.
import Testing
@testable import PhoneNotice

private struct Case: Sendable, CustomTestStringConvertible {
    let testDescription: String
    /// The question the notice of session "s1" names.
    let question: String?
    let rows: [NoticeRow]
    let stands: Bool
}

private func row(_ question: String?, of session: String = "s1", waits: Bool = true) -> NoticeRow {
    NoticeRow(session: session, waits: waits, question: question, unseen: false)
}

private let cases = [
    Case(testDescription: "its question is still asked", question: "q1", rows: [row(nil, of: "s0"), row("q1")], stands: true),
    Case(testDescription: "the row is gone", question: "q1", rows: [row("q1", of: "s2")], stands: false),
    Case(testDescription: "no row at all", question: nil, rows: [], stands: false),
    Case(testDescription: "the session no longer waits", question: "q1", rows: [row("q1", waits: false)], stands: false),
    Case(testDescription: "it asks another question", question: "q1", rows: [row("q2")], stands: false),
    Case(testDescription: "the row's question has no id", question: "q1", rows: [row(nil)], stands: true),
    Case(testDescription: "the notice names no question", question: nil, rows: [row("q2")], stands: true),
    Case(testDescription: "neither has an id and the wait is over", question: nil, rows: [row(nil, waits: false)],
         stands: false),
    Case(testDescription: "one of two panes on the conversation still asks", question: "q1",
         rows: [row(nil, waits: false), row("q1")], stands: true),
]

@Test(arguments: cases)
private func aNoticeStandsWhileItsSessionAsksItsQuestion(_ case_: Case) throws {
    var userInfo = ["notice": "0123456789abcdef0123456789abcdef", "session": "s1", "kind": "asks"]
    userInfo["question"] = case_.question
    let notice = try #require(NoticeReference(userInfo: userInfo))
    #expect(noLongerStanding(["delivered": notice], in: case_.rows) == (case_.stands ? [] : ["delivered"]))
}

@Test func aFinishedNoticeStandsUntilEveryRowOfItsSessionIsSeen() throws {
    let info = ["notice": "0123456789abcdef0123456789abcdef", "session": "s1", "kind": "finished"]
    let delivered = ["done": try #require(NoticeReference(userInfo: info))]
    let seen = row(nil, waits: false)
    let unseen = NoticeRow(session: "s1", waits: false, question: nil, unseen: true)
    let unreadable = NoticeRow(session: "s1", waits: false, question: nil, unseen: nil)
    let other = NoticeRow(session: "s2", waits: false, question: nil, unseen: true)
    #expect(noLongerStanding(delivered, in: [seen, unseen]) == [])
    #expect(noLongerStanding(delivered, in: [unreadable]) == [])
    #expect(noLongerStanding(delivered, in: [seen, other]) == ["done"])
    #expect(noLongerStanding(delivered, in: []) == ["done"])
}
