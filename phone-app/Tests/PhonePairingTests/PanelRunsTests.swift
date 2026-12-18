// ABOUTME: Checks which run of the panel's look for the Mac is current, so a reply to a request an ended run sent is
// ABOUTME: told apart from one the current run sent.
import Testing
@testable import PhonePairing

@Test func aRunIsCurrentFromItsBeginUntilTheEndOfTheRun() {
    var runs = PanelRuns()
    let run = runs.begin()
    #expect(runs.isCurrent(run))
    runs.end()
    #expect(!runs.isCurrent(run))
}

@Test func aRunAnEndAndALaterBeginEndedIsNotTheCurrentOne() {
    var runs = PanelRuns()
    let first = runs.begin()
    runs.end()
    let second = runs.begin()
    #expect(!runs.isCurrent(first))
    #expect(runs.isCurrent(second))
}

@Test func aBeginWithNoEndBeforeItEndsTheRunBefore() {
    var runs = PanelRuns()
    let first = runs.begin()
    let second = runs.begin()
    #expect(!runs.isCurrent(first))
    #expect(runs.isCurrent(second))
}
