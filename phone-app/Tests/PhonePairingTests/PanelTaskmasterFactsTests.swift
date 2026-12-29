// ABOUTME: Checks what the phone says of the taskmaster against page.html's words: how a decision ended, the folders'
// ABOUTME: names, the stops of its two sliders, and the card its figure sits on.
import Foundation
import Testing
@testable import PhonePairing

struct PanelTaskmasterFactsTests {
    private typealias Week = PanelTaskmasterWeek

    private func decision(_ outcome: Week.Outcome, code: String? = nil, reason: String? = nil,
                          _ questions: [Week.Question], at: Double = 0) -> Week.Decision {
        Week.Decision(id: "one", at: at, outcome: outcome, code: code, reason: reason, pane: nil, questions: questions)
    }

    private func asked(_ option: String? = nil, _ sure: Int? = nil) -> Week.Question {
        Week.Question(question: "Which approach?", option: option, sure: sure, reason: nil)
    }

    @Test func aDecisionSaysHowItEndedInThePagesWords() {
        let cases: [(Week.Decision, String)] = [
            (decision(.answered, [asked("Small (Recommended)", 86), asked("Blue  (recommended) ", 91)]), "Small · 86%, Blue · 91%"),
            (decision(.typing, [asked("Small", 86)]), "The panel stopped while it typed this answer"),
            (decision(.left, code: "set", reason: "Several questions.", [asked(), asked(), asked()]), "3 questions asked together"),
            (decision(.left, code: "recommendation", reason: "x", [asked()]), "No single recommended option"),
            (decision(.left, code: "leave", reason: "x", [asked()]), "The model left it to you"),
            (decision(.left, code: "owner", reason: "x", [asked()]), "The model says it is yours to decide"),
            (decision(.left, code: "folder", reason: "x", [asked()]), "This project's questions are yours"),
            (decision(.left, code: "back", reason: "x", [asked()]), "You came back"),
            (decision(.left, code: "later", reason: "x", [asked()]), "Put off: you came back, or another prompt came up"),
            (decision(.left, code: "gone", reason: "The session closed.", [asked()]), "The session closed"),
        ]
        for (decision, words) in cases { #expect(decision.outcomeWords == words) }
    }

    @Test func aDecisionSaysItsTimeTodayAndItsDayBeforeThat() throws {
        let zone = try #require(TimeZone(identifier: "UTC"))
        // 2026-09-15 is a Tuesday.
        let now = 1789480000.0
        #expect(decision(.answered, [], at: 1789464600).time(now: now, in: zone) == "09:30")
        #expect(decision(.answered, [], at: 1789429200).time(now: now, in: zone) == "Mon 23:40")
    }

    @Test func aSessionCountsItsDecisionsByHowTheyEnded() {
        let session = Week.Session(folder: nil, pane: nil, decisions: [
            decision(.answered, []), decision(.left, code: "set", reason: "x", []), decision(.answered, []), decision(.typing, []),
        ])
        #expect(session.counts == "2 answered · 1 left · 1 unclear")
        #expect(Week.Session(folder: nil, pane: nil, decisions: [decision(.left, code: "set", reason: "x", [])]).counts == "1 left")
    }

    @Test func foldersOfOneNameSayWhatTellsThemApart() {
        let names = PanelTaskmasterWeek.folderNames(["/work/api", "/home/api", "/home/web", "/", "/a/x/Lib", "/b/x/lib"])
        #expect(names == ["/work/api": "work/api", "/home/api": "home/api", "/home/web": "web", "/": "/",
                          "/a/x/Lib": "a/x/Lib", "/b/x/lib": "b/x/lib"])
    }

    @Test func aSliderStandsOnTheStopNearestTheMacsValue() {
        #expect(PanelStops.wait.index(nearest: 0) == 0)
        #expect(PanelStops.wait.index(nearest: 12) == 2)
        #expect(PanelStops.wait.index(nearest: 45) == 4)
        #expect(PanelStops.wait.index(nearest: 110) == 6)
        #expect(PanelStops.sureness.index(nearest: 83) == 5)
        #expect(PanelStops.wait.names == ["Instant", "5", "10", "15", "30", "60", "120 min"])
        #expect(PanelStops.sureness.names == ["60%", "65", "70", "75", "80", "85", "90", "95%"])
        #expect(PanelStops.wait.figure(0) == "Instant")
        #expect(PanelStops.wait.figure(12) == "12 min")
        #expect(PanelStops.sureness.figure(83) == "83%")
    }

    private func row(_ id: String, _ state: PanelState?, asks: Bool = false, left: Bool = false, depth: Int = 0) -> PanelRow {
        PanelRow(sessionID: id, depth: depth, label: id, state: state, task: nil, model: nil, context: nil, branch: nil,
                 provider: nil, question: asks ? .gate(tool: "Bash", summary: nil, id: "t") : nil, leftToOwner: left)
    }

    private func seat(_ rows: [PanelRow], on: Bool = true, deciding: String? = nil, choice: PanelTaskmaster.Choice? = nil) -> String? {
        let frame = PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: rows),
                                        PanelGroup(name: "SESSIONS", rows: [row("shell", nil)])],
                               taskmaster: PanelTaskmaster(on: on, wait: 10, deciding: deciding, choice: choice))
        return PanelBuckets(frame, now: 0).taskmasterSeat(frame.taskmaster)
    }

    @Test func theFigureSitsOnTheCardItDecidesForThenOnOneThatAsksThenOnTheFirst() {
        let asking = [row("rests", .idle), row("left", .blocked, asks: true, left: true), row("asks", .blocked, asks: true),
                      row("works", .working)]
        #expect(seat(asking) == "asks")
        #expect(seat(asking, deciding: "works") == "works")
        #expect(seat(asking, deciding: "gone") == "asks")
        #expect(seat(asking, on: false) == nil)
        #expect(seat([row("rests", .idle), row("works", .working)]) == "works")
        #expect(seat([]) == nil)
        // A teammate's question is on its lead's card.
        #expect(seat([row("first", .working), row("lead", .working), row("mate", .blocked, asks: true, depth: 1)]) == "lead")
        #expect(seat([row("first", .working), row("lead", .working), row("mate", .working, depth: 1)], deciding: "mate") == "lead")
    }

    @Test func theFigureSitsOnTheCardHoldingTheChoiceAheadOfTheFirstQuestion() throws {
        func second(depth: Int) -> PanelRow {
            PanelRow(sessionID: "second", depth: depth, label: "second", state: .blocked, task: nil, model: nil,
                     context: nil, branch: nil, provider: "claude",
                     question: .choice(question: "Which?", options: ["One", "Two"], more: 0, id: "q"))
        }
        let first = row("first", .blocked, asks: true)
        let option = try #require(PanelOption(1))
        let choice = PanelTaskmaster.Choice(session: "second", question: "q", pick: option, typed: false)
        #expect(seat([first, second(depth: 0)], choice: choice) == "second")
        #expect(seat([first, row("lead", .working), second(depth: 1)], choice: choice) == "lead")
    }

    @Test func aCardOffersToKeepItsQuestionsWhileThatChangesSomething() {
        func offers(_ provider: String?, host: String? = nil, left: Bool = false, on: Bool) -> Bool {
            PanelRow(sessionID: "a", depth: 0, label: "a", state: .idle, task: nil, model: nil, context: nil, branch: nil,
                     provider: provider, host: host, leftToOwner: left).offersLeaving(taskmasterOn: on)
        }
        #expect(offers(nil, on: true))
        #expect(offers("claude", on: true))
        #expect(offers("claude", left: true, on: false))
        #expect(!offers("claude", on: false))
        #expect(!offers("openai", on: true))
        #expect(!offers("claude", host: "studio", on: true))
    }

    @Test func aCardCountsTheQuestionsAnsweredOnItAndOnItsTeammates() {
        func answer(_ id: String, _ questions: Int) -> PanelTaskmasterAnswer {
            PanelTaskmasterAnswer(id: id, at: 0, questions: (0..<questions).map { _ in
                PanelTaskmasterAnswer.Question(question: "Which?", option: "This (Recommended)", sure: 90)
            }, reason: "It fits.")
        }
        func answered(_ label: String, _ answers: [PanelTaskmasterAnswer], depth: Int = 0) -> PanelRow {
            PanelRow(sessionID: label, depth: depth, label: label, state: .idle, task: nil, model: nil, context: nil,
                     branch: nil, provider: nil, taskmasterAnswers: answers)
        }
        let card = PanelCardRows(lead: answered("cache", [answer("a", 2), answer("b", 1)]),
                                 teammates: [answered("quiet", [], depth: 1), answered("tests", [answer("c", 1)], depth: 1)])
        #expect(card.taskmasterLines.map(\.words) == ["Taskmaster answered 3", "Taskmaster answered 1 in tests"])
        #expect(card.taskmasterLines.map(\.row.sessionID) == ["cache", "tests"])
    }
}
