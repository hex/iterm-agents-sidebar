import Foundation
import Testing
@testable import PhonePairing

@Test func theDetailsPageListsWhatTheMacKnowsOfASession() {
    let row = PanelRow(sessionID: "a", depth: 0, label: "cache", state: .idle, task: nil, model: "Fable 5.1", context: 40,
                       branch: "feat/cache", provider: "claude", title: "cache", path: "~/work/cache",
                       facts: PanelSessionFacts(model: "Fable 5.1 (1M context)", sessionName: "Eviction work", effort: "xhigh",
                                                thinking: true, fast: false, beyond200k: true, cost: 4.206,
                                                linesAdded: 1204, linesRemoved: 340, startedAt: 1000, cacheHit: 96.6,
                                                cacheColdAt: 12760))
    #expect(row.details(now: 12520).map { "\($0.name): \($0.value)" } == [
        "Session name: Eviction work", "Model: Fable 5.1 (1M context)", "Effort: Extra high, thinking", "Cost: $4.21",
        "Lines: +1,204 −340", "Up: 3h 12m", "Prompt cache: 97%, warm for 4m", "Conversation: Past 200k tokens", "Folder: ~/work/cache", "Branch: feat/cache", "Tab title: cache"])
    #expect(row.detailsFigure(now: 12520) == "$4.21 · 3h")
}

@Test(arguments: [(PanelState.idle, false, nil, ["Idle: 1h 5m", "Agents: 3 running"]), (.idle, true, nil, ["Agents: 3 running"]),
                  (.idle, true, "overloaded_error", ["Idle: 1h 5m", "Agents: 3 running"]),
                  (.working, false, nil, ["Agents: 3 running"])] as [(PanelState, Bool, String?, [String])])
func onlyASessionThatReadsIdleSaysForHowLong(state: PanelState, unseen: Bool, stopError: String?, lines: [String]) {
    let row = PanelRow(sessionID: "a", depth: 0, label: "cache", state: state, task: nil, model: nil, context: nil,
                       branch: nil, provider: "claude", unseen: unseen, stopError: stopError,
                       facts: PanelSessionFacts(sessionName: "cache", idleSince: 1000, agents: 3))
    #expect(row.details(now: 4900).map { "\($0.name): \($0.value)" } == lines)
}

@Test func aFactTheMacDoesNotHaveTakesNoLine() {
    let row = PanelRow(sessionID: "a", depth: 0, label: "cache", state: .idle, task: nil, model: nil, context: nil,
                       branch: nil, provider: "openai")
    #expect(row.details(now: 0).isEmpty)
    #expect(row.detailsFigure(now: 0) == "")
}

@Test func theCommitsStandInWeeksFromSunday() throws {
    // 2026-12-28 is a Monday: the eighth day back is the Monday before it.
    var calendar = Calendar(identifier: .gregorian)
    calendar.timeZone = try #require(TimeZone(identifier: "UTC"))
    let today = try #require(calendar.date(from: DateComponents(year: 2026, month: 12, day: 28, hour: 12)))
    let grid = PanelCommitGrid([1, 2, 3, 4, 5, 6, 7, 8], today: today, calendar: calendar)
    #expect(grid.weeks == [[nil, 1, 2, 3, 4, 5, 6], [7, 8, nil, nil, nil, nil, nil]])
    #expect(grid.total == 36)
    #expect([0, 1, 4, 5, 14, 15, 39, 40].map(PanelCommitGrid.level) == [0, 1, 1, 2, 2, 3, 3, 4])
}
