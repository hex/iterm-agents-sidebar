// ABOUTME: Checks exact spoken choices, controls and the distinct words for authorization and confirmation.
import Testing
@testable import PhoneVoice

private let when = Prompt.choice(Asked(text: "When?", options: ["Merge now", "Wait for the tests", "Use a flag", "Later"],
                                       several: false))
private let whereTo = Prompt.choice(Asked(text: "Which?", options: ["East", "South", "West"], several: true))
private let shared = Prompt.choice(Asked(text: "Which?", options: ["Use version 2", "Use version 1"], several: false))

private func pair(_ first: String, _ second: String) -> Prompt {
    .choice(Asked(text: "Which?", options: [first, second], several: false))
}

private let matches: [(String, Prompt, Match)] = [
    ("option 2", pair("Option 2", "Option 1"), .picks([1])),
    ("last", pair("Last", "First"), .picks([1])),
    ("plan a", pair("Plan B", "Plan A"), .picks([2])),
    ("two wait for the tests", pair("Merge now", "Wait for the tests"), .picks([2])),
    ("to wait for the tests", pair("Merge now", "Wait for the tests"), .picks([2])),
    ("Option 2, wait for the tests", pair("Merge now", "Wait for the tests"), .picks([2])),
    ("one wait for the tests", pair("Merge now", "Wait for the tests"), .none),
    ("to staging", .choice(Asked(text: "Which?", options: ["Merge now", "Staging", "Deploy to staging"], several: false)), .picks([3])),
    ("one, two", .choice(Asked(text: "Which?", options: ["Two", "Three", "Four"], several: true)), .picks([1, 2])),
    ("two, red and blue", .choice(Asked(text: "Which?", options: ["Green", "Red and blue"], several: true)), .picks([2])),
    ("two 4 hours", pair("2 hours", "4 hours"), .picks([2])),
    ("wait for the test", pair("Wait for the tests", "Don't wait for the tests"), .picks([1])),
    ("wait for a test", pair("Wait for the tests", "Don't wait for the tests"), .picks([1])),
    ("wait for the test", pair("Don't wait for the tests", "Wait for the tests"), .picks([2])),
    ("wait for a test", pair("Don't wait for the tests", "Wait for the tests"), .picks([2])),
    ("wait for tests", pair("Wait for the tests", "Don't wait for the tests"), .ambiguous([1, 2])),
    ("plan", pair("The plan", "Plan B"), .ambiguous([1, 2])),
    ("a plan", pair("Plan A", "Plan B"), .ambiguous([1, 2])),
    ("the option now", pair("Option A now", "Option B now"), .picks([1])),
    ("the option now", pair("Option A now", "Use option now"), .ambiguous([1, 2])),
    ("plan", pair("Plan A", "Plan B"), .ambiguous([1, 2])),
    ("plan", pair("Plan B", "Plan A"), .ambiguous([1, 2])),
    ("the plan", pair("Plan A", "Plan B"), .ambiguous([1, 2])),
    ("the plan", pair("Plan B", "Plan A"), .ambiguous([1, 2])),
    ("option", pair("Option A", "Option B"), .ambiguous([1, 2])),
    ("a", pair("Plan A", "Plan B"), .picks([1])),
    ("a", pair("Write a test", "Write the docs"), .none),
    ("a", pair("B", "A"), .picks([2])),
    ("2", pair("2 hours", "4 hours"), .ambiguous([1, 2])),
    ("second", pair("Wait a second", "Go now"), .ambiguous([1, 2])),
    ("4", pair("2 hours", "4 hours"), .picks([2])),
    ("four", pair("2 hours", "4 hours"), .picks([2])),
    ("WAIT, for the test!", when, .picks([2])),
    ("use the flag", when, .picks([3])),
    ("an option 2", when, .picks([2])),
    ("number three", when, .picks([3])),
    ("2", when, .picks([2])),
    ("the second one", when, .picks([2])),
    ("2nd", when, .picks([2])),
    ("the last one", when, .picks([4])),
    ("to", when, .picks([2])), ("too", when, .picks([2])),
    ("for", when, .ambiguous([2, 4])), ("won", when, .picks([1])),
    ("number too", when, .none), ("5", when, .none),
    ("version", shared, .ambiguous([1, 2])),
    ("version 2", shared, .picks([1])), ("use version one", shared, .picks([2])),
    ("wait tests", when, .none), ("one and three", when, .none),
    ("one and three", whereTo, .picks([1, 3])), ("one, three", whereTo, .picks([1, 3])),
    ("the first and the last", whereTo, .picks([1, 3])),
    ("one and one", whereTo, .none), ("one and for", whereTo, .none),
    ("go ahead", .permission, .allow), ("Allow.", .permission, .allow),
    ("allow it", .permission, .allow), ("go ahead with it", .permission, .allow),
    ("yes go ahead", .permission, .allow), ("ok allow that", .permission, .allow),
    ("okay go ahead please", .permission, .allow),
    ("please decline", .permission, .deny), ("decline it", .permission, .deny),
    ("yes it", .permission, .none), ("allow it now", .permission, .none),
    ("please don't allow it", .permission, .none), ("yes allow or deny", .permission, .none),
    ("decline", .permission, .deny), ("deny", .permission, .deny),
    ("refuse", .permission, .deny), ("reject", .permission, .deny),
    ("yes", .permission, .none), ("no", .permission, .none),
    ("don't allow", .permission, .none), ("not deny", .permission, .none),
    ("deny or go ahead", .permission, .none), ("allow and reject", .permission, .none),
    ("yes", .confirmation, .yes), ("yeah", .confirmation, .yes), ("yep", .confirmation, .yes),
    ("yes send it", .confirmation, .yes),
    ("send it", .confirmation, .none), ("go ahead", .confirmation, .none),
    ("no", .confirmation, .no), ("nope", .confirmation, .no), ("don’t", .confirmation, .no),
    ("yes please", .confirmation, .none), ("allow", .confirmation, .none),
    ("repeat", .permission, .repeat), ("skip", .confirmation, .skip), ("stop", when, .stop),
    ("stop now", when, .none),
    ("skip", .choice(Asked(text: "Which?", options: ["Skip", "Run"], several: false)), .skip),
    ("the skip", .choice(Asked(text: "Which?", options: ["Skip", "Run"], several: false)), .none),
    ("1", .choice(Asked(text: "Which?", options: ["Skip", "Run"], several: false)), .picks([1])),
]

@Test(arguments: matches)
private func heardWordsMustFitExactly(_ heard: String, _ prompt: Prompt, _ expected: Match) {
    #expect(match(heard, to: prompt) == expected)
}
