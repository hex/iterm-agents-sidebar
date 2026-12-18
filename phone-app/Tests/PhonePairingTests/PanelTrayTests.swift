// ABOUTME: Checks what a card's tray decides from the card alone: the facts it shows and the
// ABOUTME: words that head it.
import Testing
@testable import PhonePairing

private func row(branch: String?, model: String?, context: Double?, task: PanelTask? = nil,
                 provider: String? = nil, state: PanelState? = .working) -> PanelRow {
    PanelRow(sessionID: "test-session", depth: 0, label: "docs-site", state: state, task: task, model: model,
             context: context, branch: branch, provider: provider)
}

@Test func theStripShowsBranchModelAndContextInThatOrderAndANilFieldHidesItsCell() {
    #expect(PanelTrayFacts(row(branch: "docs/changelog", model: "Opus 5.5", context: 22), now: 1000).cells
            == [.branch("docs/changelog"), .model("Opus 5.5"), .context(22)])
    #expect(PanelTrayFacts(row(branch: "docs/changelog", model: "Opus 5.5", context: nil), now: 1000).cells
            == [.branch("docs/changelog"), .model("Opus 5.5")])
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: 0), now: 1000).cells == [.context(0)])
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil), now: 1000).cells == [])
}

@Test func theLastReportGivesItsAgeActivityAndPercentAndIsAbsentWithNoneOfThem() {
    let reported = PanelTask(title: "Fix the login redirect", activity: "Editing auth/session.ts", percent: 30,
                             done: false, reportedAt: 960)
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil, task: reported), now: 1000).report
            == PanelTrayReport(age: "40s ago", activity: "Editing auth/session.ts", percent: 30))
    let unstamped = PanelTask(title: "Fix the login redirect", activity: "Editing auth/session.ts", percent: nil,
                              done: false)
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil, task: unstamped), now: 1000).report
            == PanelTrayReport(age: nil, activity: "Editing auth/session.ts", percent: nil))
    // A title alone is the head's line, not a report.
    let titled = PanelTask(title: "Fix the login redirect", activity: nil, percent: nil, done: nil)
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil, task: titled), now: 1000).report == nil)
    #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil), now: 1000).report == nil)
}

@Test func trayReportRequiresActivityEvenWithAgeOrProgress() {
    let ageOnly = PanelTask(title: "Run tests", activity: nil, percent: nil, done: false, reportedAt: 988)
    let waiting = row(branch: nil, model: nil, context: nil, task: ageOnly, state: .blocked)
    #expect(PanelTrayFacts(waiting, now: 1000).report == nil)

    for activity: String? in [nil, "", " \n\t"] {
        let task = PanelTask(title: "Run tests", activity: activity, percent: 30, done: false)
        #expect(PanelTrayFacts(row(branch: nil, model: nil, context: nil, task: task), now: 1000).report == nil)
    }

    let task = PanelTask(title: "Run tests", activity: "Running tests", percent: 30, done: false, reportedAt: 988)
    let asking = row(branch: nil, model: nil, context: nil, task: task, state: .blocked)
    #expect(PanelTrayFacts(asking, now: 1000).report
            == PanelTrayReport(age: "12s ago", activity: "Running tests", percent: 30))
}

@Test func eachFaceHasTheWordItsStateChipSays() {
    #expect([CardFace.waiting, .working, .long("25m"), .done, .idle, .exited, .noReport].map(\.word)
            == ["Waiting", "Working", "Long 25m", "Done", "Idle", "Exited", "No report"])
}

@Test func aWaitingCardSaysWhichAgentAsks() {
    #expect(PanelTrayFacts.asker(row(branch: nil, model: nil, context: nil, state: .blocked)) == "Claude asks")
    #expect(PanelTrayFacts.asker(row(branch: nil, model: nil, context: nil, provider: "claude", state: .blocked))
            == "Claude asks")
    #expect(PanelTrayFacts.asker(row(branch: nil, model: nil, context: nil, provider: "openai", state: .blocked))
            == "Codex asks")
    // omp has no mark and no name the panel gives it.
    #expect(PanelTrayFacts.asker(row(branch: nil, model: nil, context: nil, provider: "omp", state: .blocked)) == nil)
}

@Test func confirmationAfterFailedDeliveryMatchesTheControl() {
    #expect(PanelTrayFacts.confirmAgain("Close") == "Confirm Close again to send it.")
    #expect(PanelTrayFacts.confirmAgain("/clear") == "Confirm /clear again to send it.")
    #expect(PanelTrayFacts.confirmAgain("Stop :5173") == "Hold Stop :5173 again to send it.")
}
