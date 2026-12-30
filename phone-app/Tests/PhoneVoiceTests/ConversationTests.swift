// ABOUTME: Drives the conversation with complete event sequences, including interruptions and late callbacks.
import Foundation
import Testing
@testable import PhoneVoice

private struct Step: Sendable {
    let event: Event
    let effects: [Effect]
    let body: String?
    let screen: Screen?

    init(_ event: Event, _ effects: [Effect], post: String? = nil, screen: Screen? = nil) {
        self.event = event
        self.effects = effects
        body = post
        self.screen = screen
    }
}

private struct Script: Sendable, CustomTestStringConvertible {
    let testDescription: String
    let steps: [Step]
    let screens: [Screen]?

    init(_ name: String, _ steps: [Step], screens: [Screen]? = nil) {
        testDescription = name
        self.steps = steps
        self.screens = screens
    }
}

private let webID = "11111111111111111111111111111111"
private let docsID = "22222222222222222222222222222222"
private let merge = Asked(text: "merge now, or wait for the tests?", options: ["merge now", "wait for the tests"], several: false)
private let web = Wait(question: webID, session: "Web shop", kind: .choice([merge]))
private let replacement = Wait(question: "33333333333333333333333333333333", session: web.session, kind: web.kind)
private let docs = Wait(question: docsID, session: "Docs",
                        kind: .permission(tool: "Bash", reason: "", text: "git push origin main", part: false))
private let group = Wait(question: webID, session: "Web shop", kind: .choice([
    merge, Asked(text: "where?", options: ["east", "south", "west"], several: true),
]))
private let line = "Web shop asks: merge now, or wait for the tests? One, merge now. Two, wait for the tests."
private func say(_ id: Int, _ text: String, _ ranges: [(Int, Int, Int)] = []) -> Effect {
    .say(id, Line(text: text, choices: ranges.map {
        ChoiceRange(number: $0.0, range: NSRange(location: $0.1, length: $0.2))
    }))
}

private func listen(_ id: Int) -> Step { Step(.speechEnded(id), [.listen(id + 1)]) }
private func next(_ id: Int) -> Step { Step(.speechEnded(id), [.ask]) }
private func sent(_ id: Int) -> Step { Step(.answered(.sent), [say(id, "Sent.")]) }
private func finish(_ id: Int) -> [Step] {
    [next(id), Step(.arrived([]), [say(id + 1, "Nobody waits.")]), Step(.speechEnded(id + 1), [.end])]
}

private let begin = Step(.begin, [.ask])
private let counted = say(1, "One agent waits. " + line, [(1, 66, 15), (2, 82, 24)])
private let two = say(1, "Two agents wait. " + line, [(1, 66, 15), (2, 82, 24)])
private let start = [begin, Step(.arrived([web]), [counted])]
private let pick = "Two, wait for the tests. Send it?"
private let repeatPick = Step(.heard(2, "Wait for the tests.", final: true), [say(3, pick, [(2, 0, 24)])])
private let confirming = start + [listen(1), repeatPick, listen(3)]
private let send = Step(.heard(4, "Yes.", final: true), [],
                        post: #"{"answer":[[2]],"question":"11111111111111111111111111111111"}"#)
private let command = "Docs wants to run a command: git push origin main. Go ahead, or decline?"
private let setFirst = [
    begin, Step(.arrived([group]), [counted]), listen(1), repeatPick, listen(3),
    Step(.heard(4, "yes", final: true), [.ask]),
]
private let whereLine = "Web shop asks: where? One, east. Two, south. Three, west."
private let whereRanges = [(1, 22, 10), (2, 33, 11), (3, 45, 12)]
private let setStart = setFirst + [Step(.arrived([group]), [say(5, whereLine, whereRanges)]), listen(5)]
private func missed(_ id: Int) -> Step {
    Step(.heard(id, "rain", final: true), [say(id + 1, "I didn't understand. " + line, [(1, 70, 15), (2, 86, 24)])])
}
private let ambiguous = Wait(question: webID, session: "Web", kind: .choice([
    Asked(text: "which?", options: ["green", "use red", "use blue", "gold"], several: false),
]))
private let which = "Two, use red. Three, use blue. Which one?"
private let clarify = [
    begin, Step(.arrived([ambiguous]), [
        say(1, "One agent waits. Web asks: which? One, green. Two, use red. Three, use blue. Four, gold.",
            [(1, 34, 11), (2, 46, 13), (3, 60, 16), (4, 77, 11)]),
    ]),
    listen(1), Step(.heard(2, "use", final: true), [say(3, which, [(2, 0, 13), (3, 14, 16)])]), listen(3),
]
private let pane = Wait(question: nil, session: "Pane", kind: .screen)
private let short = Wait(question: docsID, session: "Docs", kind: .permission(tool: "Bash", reason: "", text: "git…", part: true))
private let warning = "The command goes on. I don't have the rest."
private let cut = [
    begin, Step(.arrived([short]), [say(1, "One agent waits. Docs wants to run a command: git… " + warning + " Go ahead, or decline?")]),
    Step(.button(.answerNow), [.stopSpeaking, .listen(2)]),
    Step(.heard(2, "allow", final: true), [say(3, warning + " Go ahead with it. Send it?")]),
]
private let example = Script("the two waiting agents", [
    begin, Step(.arrived([web, docs]), [two]), listen(1), repeatPick, listen(3), send,
    sent(5), next(5), Step(.arrived([docs]), [say(6, command)]),
    listen(6), Step(.heard(7, "go ahead", final: true), [say(8, "Go ahead with it. Send it?")]), listen(8),
    Step(.heard(9, "yeah", final: true), [], post: #"{"answer":"allow","question":"22222222222222222222222222222222"}"#),
    sent(10),
] + finish(10), screens: screens)

private let first = SentAnswer(session: "Web shop", words: ["wait for the tests"])
private let both = [first, SentAnswer(session: "Docs", words: ["Go ahead"])]
private let screens: [Screen] = [
    Screen(), Screen(moment: .asking),
    Screen(moment: .speaking, wait: web, position: 1, total: 2),
    Screen(moment: .listening, wait: web, position: 1, total: 2),
    Screen(moment: .speaking, wait: web, position: 1, total: 2, selection: .picks([2])),
    Screen(moment: .listening, wait: web, position: 1, total: 2, selection: .picks([2])),
    Screen(moment: .sending, wait: web, position: 1, total: 2, selection: .picks([2])),
    Screen(moment: .speaking, wait: web, position: 1, total: 2, selection: .picks([2]), delivery: .sent, answers: [first]),
    Screen(moment: .asking, wait: web, position: 1, total: 2, selection: .picks([2]), delivery: .sent, answers: [first]),
    Screen(moment: .speaking, wait: docs, position: 2, total: 2, answers: [first]),
    Screen(moment: .listening, wait: docs, position: 2, total: 2, answers: [first]),
    Screen(moment: .speaking, wait: docs, position: 2, total: 2, selection: .allow, answers: [first]),
    Screen(moment: .listening, wait: docs, position: 2, total: 2, selection: .allow, answers: [first]),
    Screen(moment: .sending, wait: docs, position: 2, total: 2, selection: .allow, answers: [first]),
    Screen(moment: .speaking, wait: docs, position: 2, total: 2, selection: .allow, delivery: .sent, answers: both),
    Screen(moment: .asking, wait: docs, position: 2, total: 2, selection: .allow, delivery: .sent, answers: both),
    Screen(moment: .speaking, position: 2, total: 2, notice: .nobody, answers: both),
    Screen(moment: .ended, position: 2, total: 2, notice: .nobody, answers: both),
]

private let scripts: [Script] = [
    example,
    Script("no replaces a pick", confirming + [
        Step(.heard(4, "no", final: true), [say(5, line, [(1, 49, 15), (2, 65, 24)])]), listen(5),
        Step(.heard(6, "1", final: true), [say(7, "One, merge now. Send it?", [(1, 0, 15)])]), listen(7),
        Step(.heard(8, "yes", final: true), [], post: #"{"answer":[[1]],"question":"11111111111111111111111111111111"}"#),
        Step(.answered(.notSent("Already answered.")), [say(9, "Not sent. Already answered.")]),
    ] + finish(9)),
    Script("shared words", clarify + [Step(.heard(4, "stop", final: true), [.end])]),
    Script("silence twice", start + [listen(1), Step(.silence(2), [say(3, line, [(1, 49, 15), (2, 65, 24)])]),
                                    listen(3), Step(.silence(4), [.end])]),
    Script("three misses", start + [
        listen(1), missed(2), listen(3), missed(4), listen(5), Step(.heard(6, "rain", final: true), [say(7, "Skipped.")]),
        next(7), Step(.arrived([web]), [.end]),
    ]),
    Script("confirm the whole set", setStart + [
        Step(.heard(6, "one and three", final: true), [say(7, "One, east. Three, west. Send it?", [(1, 0, 10), (3, 11, 12)])]),
        listen(7), Step(.heard(8, "yes", final: true), [], post: #"{"answer":[[2],[1,3]],"question":"11111111111111111111111111111111"}"#),
        sent(9),
    ] + finish(9)),
    Script("skip half a set", setStart + [Step(.button(.skip), [.ask]), Step(.arrived([group]), [.end])]),
    Script("gone before the next question", [
        begin, Step(.arrived([web, docs]), [two]), Step(.button(.skip), [.stopSpeaking, .ask]),
        Step(.arrived([web, pane]), [say(2, "Pane needs its own screen.")]),
        next(2), Step(.unreachable, [say(3, "I can't reach your Mac.")]), Step(.speechEnded(3), [.end]),
    ]),
    Script("ignore words during speech", start + [
        Step(.heard(1, "one", final: true), []), Step(.button(.answerNow), [.stopSpeaking, .listen(2)]),
        Step(.heard(2, "one", final: false), []), repeatPick, Step(.heard(3, "yes", final: true), []), listen(3),
        Step(.button(.repeat), [say(5, pick, [(2, 0, 24)])]), listen(5), Step(.heard(6, "stop", final: true), [.end]),
    ]),
    Script("uncertain delivery", confirming + [
        send, Step(.answered(.unknown), [say(5, "I can't tell if it arrived.")],
                   screen: Screen(moment: .speaking, wait: web, position: 1, total: 1, selection: .picks([2]),
                                  delivery: .unknown, answers: [])),
        next(5), Step(.arrived([web]), [.end]),
    ]),
]

private let regressions: [Script] = [
    Script("a stopped question cannot open the microphone during the repeat", start + [
        Step(.button(.answerNow), [.stopSpeaking, .listen(2)]), repeatPick, Step(.speechEnded(1), []),
        Step(.heard(2, "yes", final: true), []), listen(3), Step(.silence(2), []), Step(.heard(2, "yes", final: true), []),
        Step(.heard(4, "Send it?", final: true), [say(5, "I didn't understand. " + pick, [(2, 21, 24)])]),
    ]),
    Script("a partial allow must finish its warning", cut + [
        Step(.button(.answerNow), []), Step(.button(.skip), [.stopSpeaking, .ask]),
    ]),
    Script("ordinal among the choices just repeated", clarify + [
        Step(.heard(4, "first", final: true), [say(5, "Two, use red. Send it?", [(2, 0, 13)])]),
    ]),
    Script("only the repeated choices count", clarify + [
        Step(.tap(.choice(4)), []),
        Step(.heard(4, "1", final: true), [say(5, "I didn't understand. " + which, [(2, 21, 13), (3, 35, 16)])]),
        listen(5), Step(.heard(6, "green", final: true), [say(7, "I didn't understand. " + which, [(2, 21, 13), (3, 35, 16)])]),
        listen(7), Step(.heard(8, "green", final: true), [say(9, "Skipped.")]), next(9),
    ]),
    Script("last among the choices just repeated", clarify + [
        Step(.heard(4, "the last one", final: true), [say(5, "Three, use blue. Send it?", [(3, 0, 16)])]),
    ]),
    Script("the rest of a set changed", setFirst + [
        Step(.arrived([docs, replacement]), [say(5, "Not sent. The question was answered or changed.")]), next(5),
        Step(.arrived([docs, replacement]), [say(6, command)]),
    ]),
    Script("no reason", confirming + [
        send, Step(.answered(.notSent("")), [say(5, "Not sent.")],
                   screen: Screen(moment: .speaking, wait: web, position: 1, total: 1, selection: .picks([2]),
                                  delivery: .notSent(""), answers: [])),
    ]),
    Script("skip delivery", confirming + [send, sent(5), Step(.button(.skip), [.stopSpeaking, .ask]), Step(.speechEnded(5), [])]),
    Script("choice ranges use UTF-16", [
        begin, Step(.arrived([Wait(question: webID, session: "Web", kind: .choice([
            Asked(text: "café 𝄞?", options: ["blue", "red"], several: false),
        ]))]), [say(1, "One agent waits. Web asks: café 𝄞? One, blue. Two, red.", [(1, 36, 10), (2, 47, 9)])]),
    ]),
    Script("taps replace and toggle before confirmation", [
        begin, Step(.arrived([group]), [counted]), Step(.tap(.yes), []), Step(.tap(.decline), []),
        Step(.tap(.choice(1)), [.stopSpeaking, say(2, "One, merge now. Send it?", [(1, 0, 15)])]),
        Step(.tap(.choice(2)), [.stopSpeaking, say(3, pick, [(2, 0, 24)])]),
        Step(.tap(.yes), [.stopSpeaking, .ask]), Step(.arrived([group]), [say(4, whereLine, whereRanges)]),
        listen(4), Step(.tap(.choice(4)), []), Step(.tap(.choice(1)), [say(6, "One, east. Send it?", [(1, 0, 10)])]),
        Step(.tap(.choice(1)), [.stopSpeaking, say(7, whereLine, whereRanges)]),
        Step(.tap(.choice(1)), [.stopSpeaking, say(8, "One, east. Send it?", [(1, 0, 10)])]),
        Step(.tap(.choice(3)), [.stopSpeaking, say(9, "One, east. Three, west. Send it?", [(1, 0, 10), (3, 11, 12)])]),
        Step(.tap(.yes), [.stopSpeaking], post: #"{"answer":[[2],[1,3]],"question":"11111111111111111111111111111111"}"#),
    ] + finishAfterTap),
    Script("tap yes during the warning", cut + [
        Step(.tap(.yes), [.stopSpeaking], post: #"{"answer":"allow","question":"22222222222222222222222222222222"}"#),
    ]),
    Script("voice unavailable", [begin, Step(.notSetUp, [say(1, "Voice isn't set up.")]), Step(.speechEnded(1), [.end])]),
    Script("announce a screen once", [
        begin, Step(.arrived([pane]), [say(1, "One agent waits. Pane needs its own screen.")]),
        next(1), Step(.arrived([pane]), [.end]),
    ]),
    Script("a miss separates two silences", start + [
        listen(1), Step(.silence(2), [say(3, line, [(1, 49, 15), (2, 65, 24)])]), listen(3), missed(4), listen(5),
        Step(.silence(6), [say(7, line, [(1, 49, 15), (2, 65, 24)])]),
    ]),
]

private let yesChoice = Wait(question: webID, session: "Web", kind: .choice([
    Asked(text: "Deploy?", options: ["No", "Yes"], several: false),
]))
private let hours = Wait(question: webID, session: "Web", kind: .choice([
    Asked(text: "How long?", options: ["2 hours", "4 hours"], several: false),
]))
private let timing = Wait(question: webID, session: "Web", kind: .choice([
    Asked(text: "When?", options: ["Wait a second", "Go now"], several: false),
]))
private let renamed = Wait(question: webID, session: "Store", kind: group.kind)
private let unclear = "I didn't understand. Web asks: which? One, green. Two, use red. Three, use blue. Four, gold."
private let unclearRanges = [(1, 38, 11), (2, 50, 13), (3, 64, 16), (4, 81, 11)]
private let skipped = Screen(moment: .asking, wait: web, position: 1, total: 1)
private let stopped = Screen(moment: .ended, wait: web, position: 1, total: 1)
private let options = Wait(question: webID, session: "Web", kind: .choice([
    Asked(text: "Which?", options: ["Option 2", "Option 1"], several: false),
]))
private let clarifyHours = [
    begin, Step(.arrived([hours]), [
        say(1, "One agent waits. Web asks: How long? One, 2 hours. Two, 4 hours.", [(1, 37, 13), (2, 51, 13)]),
    ]),
    listen(1), Step(.heard(2, "2", final: true), [
        say(3, "One, 2 hours. Two, 4 hours. Which one?", [(1, 0, 13), (2, 14, 13)]),
    ]), listen(3),
]

private let confirmations: [Script] = [
    Script("stop before sending clears the pick", confirming + [
        Step(.heard(4, "stop", final: true), [.end], screen: stopped),
    ]),
    Script("silence before sending clears the pick", confirming + [
        Step(.silence(4), [say(5, pick, [(2, 0, 24)])]), listen(5), Step(.silence(6), [.end], screen: stopped),
    ]),
    Script("a whole label settles the ambiguity", [
        begin, Step(.arrived([options]), [
            say(1, "One agent waits. Web asks: Which? One, Option 2. Two, Option 1.", [(1, 34, 14), (2, 49, 14)]),
        ]),
        listen(1), Step(.heard(2, "option", final: true), [
            say(3, "One, Option 2. Two, Option 1. Which one?", [(1, 0, 14), (2, 15, 14)]),
        ]),
        listen(3), Step(.heard(4, "Option 2", final: true), [say(5, "One, Option 2. Send it?", [(1, 0, 14)])]),
    ]),
    Script("the end of the repeat is not a yes", [
        begin, Step(.arrived([yesChoice]), [
            say(1, "One agent waits. Web asks: Deploy? One, No. Two, Yes.", [(1, 35, 8), (2, 44, 9)]),
        ]),
        listen(1), Step(.heard(2, "Yes.", final: true), [say(3, "Two, Yes. Send it?", [(2, 0, 9)])]),
        listen(3), Step(.heard(4, "Yes. Send it?", final: true), [
            say(5, "I didn't understand. Two, Yes. Send it?", [(2, 21, 9)]),
        ]),
        listen(5), Step(.heard(6, "yes", final: true), [],
                        post: #"{"answer":[[2]],"question":"11111111111111111111111111111111"}"#),
    ]),
    Script("yes send it after a different label", confirming + [
        Step(.heard(4, "yes send it", final: true), [],
             post: #"{"answer":[[2]],"question":"11111111111111111111111111111111"}"#),
    ]),
    Script("a number settles the ambiguity", clarifyHours + [
        Step(.heard(4, "2", final: true), [say(5, "Two, 4 hours. Send it?", [(2, 0, 13)])]),
    ]),
    Script("a number outside the repeated list cannot pick a label", clarifyHours + [
        Step(.heard(4, "4", final: true), [
            say(5, "I didn't understand. One, 2 hours. Two, 4 hours. Which one?", [(1, 21, 13), (2, 35, 13)]),
        ]),
    ]),
    Script("an ordinal settles the ambiguity", [
        begin, Step(.arrived([timing]), [
            say(1, "One agent waits. Web asks: When? One, Wait a second. Two, Go now.", [(1, 33, 19), (2, 53, 12)]),
        ]),
        listen(1), Step(.heard(2, "second", final: true), [
            say(3, "One, Wait a second. Two, Go now. Which one?", [(1, 0, 19), (2, 20, 12)]),
        ]),
        listen(3), Step(.heard(4, "second", final: true), [say(5, "Two, Go now. Send it?", [(2, 0, 12)])]),
    ]),
    Script("two misses still allow a clarification", Array(clarify.prefix(3)) + [
        Step(.heard(2, "rain", final: true), [say(3, unclear, unclearRanges)]), listen(3),
        Step(.heard(4, "rain", final: true), [say(5, unclear, unclearRanges)]), listen(5),
        Step(.heard(6, "use", final: true), [say(7, which, [(2, 0, 13), (3, 14, 16)])]),
        listen(7), Step(.heard(8, "rain", final: true), [say(9, "Skipped.")]), next(9),
    ]),
    Script("three ambiguous answers", clarify + [
        Step(.heard(4, "use", final: true), [say(5, which, [(2, 0, 13), (3, 14, 16)])]), listen(5),
        Step(.heard(6, "use", final: true), [say(7, "Skipped.")]), next(7),
    ]),
    Script("skipping a repeat clears the pick and a new wait grows the count", confirming + [
        Step(.heard(4, "skip", final: true), [.ask], screen: skipped),
        Step(.arrived([docs]), [say(5, command)], screen: Screen(moment: .speaking, wait: docs, position: 2, total: 2)),
    ]),
    Script("the skip button clears the pick", start + [
        listen(1), repeatPick, Step(.button(.skip), [.stopSpeaking, .ask], screen: skipped),
    ]),
    Script("an automatic skip clears the pick", confirming + [
        Step(.heard(4, "rain", final: true), [say(5, "I didn't understand. " + pick, [(2, 21, 24)])]), listen(5),
        Step(.heard(6, "rain", final: true), [say(7, "I didn't understand. " + pick, [(2, 21, 24)])]), listen(7),
        Step(.heard(8, "rain", final: true), [say(9, "Skipped.")],
             screen: Screen(moment: .speaking, wait: web, position: 1, total: 1)), next(9),
    ]),
    Script("a new label preserves confirmed steps", setFirst + [
        Step(.arrived([renamed]), [say(5, "Store asks: where? One, east. Two, south. Three, west.",
                                       [(1, 19, 10), (2, 30, 11), (3, 42, 12)])],
             screen: Screen(moment: .speaking, wait: renamed, step: 1, position: 1, total: 1)),
        listen(5), Step(.heard(6, "one", final: true), [say(7, "One, east. Send it?", [(1, 0, 10)])]), listen(7),
        Step(.heard(8, "yes", final: true), [], post: #"{"answer":[[2],[1]],"question":"11111111111111111111111111111111"}"#),
    ]),
    Script("a tap cuts the warning", Array(cut.prefix(2)) + [
        Step(.tap(.goAhead), [.stopSpeaking, say(2, warning + " Go ahead with it. Send it?")]),
    ]),
    Script("a completed decline still owes the warning", Array(cut.prefix(3)) + [
        Step(.heard(2, "decline", final: true), [say(3, "Decline it. Send it?")]), listen(3),
        Step(.tap(.goAhead), [say(5, warning + " Go ahead with it. Send it?")]),
    ]),
    Script("two screen waits with one label", [
        begin, Step(.arrived([pane, pane]), [say(1, "Two agents wait. Pane needs its own screen.")]),
        next(1), Step(.arrived([pane, pane]), [say(2, "Pane needs its own screen.")]),
        next(2), Step(.arrived([pane, pane]), [.end]),
    ]),
]

private let finishAfterTap = [
    sent(10), next(10), Step(.arrived([docs]), [say(11, command)]),
    Step(.tap(.goAhead), [.stopSpeaking, say(12, "Go ahead with it. Send it?")]),
    Step(.tap(.no), [.stopSpeaking, say(13, command)]),
    Step(.tap(.decline), [.stopSpeaking, say(14, "Decline it. Send it?")]),
    listen(14), Step(.tap(.yes), [], post: #"{"answer":"deny","question":"22222222222222222222222222222222"}"#),
]

private let partial: [(String, String, String)] = [
    ("Bash", "git…", "Docs wants to run a command: git… The command goes on. I don't have the rest."),
    ("Edit", "file.txt", "Docs wants to change a file: file.txt. I don't have the change."),
    ("Search", "", "Docs wants to use Search. I don't have the details."),
]

private let permissions = partial.map { tool, text, line in
    let wait = Wait(question: docsID, session: "Docs", kind: .permission(tool: tool, reason: "Check it", text: text, part: true))
    return Script(tool, [
        begin, Step(.arrived([wait]), [say(1, "One agent waits. " + line + " Check it. Go ahead, or decline?")]),
        listen(1), Step(.heard(2, "decline", final: true), [say(3, "Decline it. Send it?")]), listen(3),
        Step(.heard(4, "yes", final: true), [], post: #"{"answer":"deny","question":"22222222222222222222222222222222"}"#),
        sent(5),
    ] + finish(5))
}

private let causes: [CutOff] = [.call, .siri, .carGone, .carConnected, .appGone, .screenClosed]
private let interruptions: [Script] = causes.flatMap { cause in
    let states: [(String, [Step], [Effect])] = [
        ("speaking", start, [.stopSpeaking, .end]), ("listening", start + [listen(1)], [.end]),
        ("confirming", confirming, [.end]), ("sending", confirming + [send], [.end]),
    ]
    return states.map { name, steps, effects in
        Script("\(cause) while \(name)", steps + [
            Step(.cutOff(cause), effects, screen: name == "sending"
                ? Screen(moment: .ended, wait: web, position: 1, total: 1, selection: .picks([2])) : stopped),
            Step(.heard(4, "yes", final: true), []), Step(.answered(.sent), []),
            Step(.speechEnded(1), []), Step(.begin, []), Step(.notSetUp, []), Step(.cutOff(cause), []),
        ])
    }
}

@Test(arguments: scripts + regressions + confirmations + permissions + interruptions)
private func eachEventGivesExactlyItsEffects(_ script: Script) throws {
    var conversation = Conversation()
    var states = [conversation.screen]
    let encoder = JSONEncoder()
    encoder.outputFormatting = .sortedKeys
    for step in script.steps {
        let effects = conversation.handle(step.event)
        states.append(conversation.screen)
        if let expected = step.screen { #expect(conversation.screen == expected) }
        if let body = step.body {
            #expect(Array(effects.dropLast()) == step.effects)
            guard case .send(let answer) = effects.last else {
                Issue.record("Expected a confirmed answer")
                return
            }
            let encoded = try encoder.encode(answer)
            #expect(String(decoding: encoded, as: UTF8.self) == body)
        } else {
            #expect(effects == step.effects)
        }
    }
    if let expected = script.screens { #expect(states == expected) }
}
