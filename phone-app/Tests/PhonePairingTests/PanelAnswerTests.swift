import Testing
@testable import PhonePairing

@Test func aLoneAnswerOrASetsSubmitClosesTheSheetAndAGateOrASetsStepKeepsIt() {
    #expect(PanelAsked.pick(options: ["Redis", "SQLite"], first: "Redis or SQLite?", step: .lone).closesAfterAnswer)
    #expect(PanelAsked.ticks(options: ["Red", "Blue"], first: "Which colours?", step: .lone, next: false)
            .closesAfterAnswer)
    #expect(PanelAsked.submit(first: "Pick a colour").closesAfterAnswer)
    #expect(!PanelAsked.gate(id: "gate-1", yesKey: "1").closesAfterAnswer)
    #expect(!PanelAsked.pick(options: ["Red", "Green"], first: "Pick a colour", step: .question(0)).closesAfterAnswer)
    #expect(!PanelAsked.ticks(options: ["Small", "Large"], first: "Pick a colour", step: .question(1), next: true)
            .closesAfterAnswer)
    #expect(!PanelAsked.shown(options: ["Red", "Green"]).closesAfterAnswer)
}

@Test func aTrailingRecommendedComesOffAnOptionsWordsAndMarksIt() {
    #expect(PanelOptionWords("Timeline (Recommended)") == PanelOptionWords(words: "Timeline", recommended: true))
    #expect(PanelOptionWords("Grouped by version") == PanelOptionWords(words: "Grouped by version", recommended: false))
    // Only a mark at the end is the option's own; one inside the words is part of them.
    #expect(PanelOptionWords("Keep (Recommended) defaults")
            == PanelOptionWords(words: "Keep (Recommended) defaults", recommended: false))
    // A mark with no words before it leaves the option as it is.
    #expect(PanelOptionWords("(Recommended)") == PanelOptionWords(words: "(Recommended)", recommended: false))
}
