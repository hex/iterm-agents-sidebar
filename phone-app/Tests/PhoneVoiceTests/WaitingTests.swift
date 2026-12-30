// ABOUTME: Checks the complete waiting list and the field that invalidates a reply.
import Foundation
import Testing
@testable import PhoneVoice

@Test private func theWaitingListKeepsTheOrderAndEveryChoice() throws {
    let json = """
    {"waiting":[
      {"question":"11111111111111111111111111111111","session":"Docs","kind":"permission","part":false,
       "tool":"Bash","reason":"Push the branch","text":"git push origin main"},
      {"question":"22222222222222222222222222222222","session":"Web","kind":"choice",
       "asked":[{"text":"Merge now?","options":["Now","After the tests"],"several":false}]},
      {"question":null,"session":"Pane","kind":"screen"}
    ]}
    """
    let list = try Waiting(json: Data(json.utf8))
    #expect(list.waiting == [
        Wait(question: "11111111111111111111111111111111", session: "Docs",
             kind: .permission(tool: "Bash", reason: "Push the branch", text: "git push origin main", part: false)),
        Wait(question: "22222222222222222222222222222222", session: "Web",
             kind: .choice([Asked(text: "Merge now?", options: ["Now", "After the tests"], several: false)])),
        Wait(question: nil, session: "Pane", kind: .screen),
    ])
}

private let gate = #"{"question":"11111111111111111111111111111111","session":"Docs","kind":"permission","part":false,"tool":"Bash","reason":"","text":"git push"}"#
private let choice = #"{"question":"22222222222222222222222222222222","session":"Web","kind":"choice","asked":[{"text":"When?","options":["Now"],"several":false}]}"#

private func second(_ row: String, _ field: String, _ wrong: String) -> String {
    let bad = row.replacingOccurrences(of: field, with: wrong)
    return "{\"waiting\":[{\"question\":null,\"session\":\"Pane\",\"kind\":\"screen\"},\(bad)]}"
}

private let invalid: [(String, WaitingProblem)] = [
    ("[", .notAnObject),
    ("{}", .missing("waiting")),
    (#"{"waiting":{} }"#, .mistyped("waiting")),
    (#"{"waiting":[],"other":0}"#, .unknown("other")),
    (#"{"waiting":[null]}"#, .mistyped("waiting[0]")),
    (second(gate, "permission", "other"), .mistyped("waiting[1].kind")),
    (second(gate, "1111", "zzzz"), .mistyped("waiting[1].question")),
    (second(gate, #""Docs""#, "false"), .mistyped("waiting[1].session")),
    (second(gate, "false", "0"), .mistyped("waiting[1].part")),
    (second(gate, #""Bash""#, "null"), .mistyped("waiting[1].tool")),
    (second(gate, #""""#, "1"), .mistyped("waiting[1].reason")),
    (second(gate, #""git push""#, "null"), .mistyped("waiting[1].text")),
    (second(gate, "git push", "git…"), .mistyped("waiting[1].part")),
    (second(gate, "git push", #"git status\ngit push"#), .mistyped("waiting[1].part")),
    (second(gate, "Bash", "Edit"), .mistyped("waiting[1].part")),
    (second(choice, #""asked":"#, #""extra":"#), .missing("waiting[1].asked")),
    (second(choice, #""When?""#, "3"), .mistyped("waiting[1].asked[0].text")),
    (second(choice, #"["Now"]"#, "[]"), .mistyped("waiting[1].asked[0].options")),
    (second(choice, "false", "1"), .mistyped("waiting[1].asked[0].several")),
    (second(choice, "false", #"false,"more":1"#), .unknown("waiting[1].asked[0].more")),
    (#"{"waiting":[{"question":"11111111111111111111111111111111","session":"Pane","kind":"screen"}]}"#,
     .mistyped("waiting[0].question")),
    (#"{"waiting":[{"session":"Pane","kind":"screen"}]}"#, .missing("waiting[0].question")),
]

@Test(arguments: invalid)
private func aBadFieldRefusesTheWholeList(_ json: String, _ problem: WaitingProblem) {
    #expect(throws: problem) { try Waiting(json: Data(json.utf8)) }
}
