// ABOUTME: Checks the order of a terminal visit as the live frame changes.
// ABOUTME: A step follows panes across teammates and groups, skipping missing panes and repeated rows.
import PhonePairing
import Testing

private func terminalFrame(_ agents: [Int], shells: [Int] = []) throws -> PanelFrame {
    func rows(_ panes: [Int], group: String) -> String {
        panes.enumerated().map { index, pane in
            let depth = group == "a" && index == 1 ? 1 : 0
            return #"{"session_id":"\#(group)\#(index)","label":"Pane","depth":\#(depth),"tmux_pane":"%\#(pane)"}"#
        }.joined(separator: ",")
    }
    let first = #"{"name":"AGENTS","rows":[\#(rows(agents, group: "a"))]}"#
    let second = #"{"name":"SESSIONS","rows":[\#(rows(shells, group: "s"))]}"#
    let json = #"{"groups":[\#(first),\#(second)]}"#
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(json)\n\n") else {
        Issue.record("Expected a snapshot")
        return PanelFrame(groups: [])
    }
    return frame
}

@Test func terminalRoundKeepsTheOpeningOrder() throws {
    var round = TerminalRound(frame: try terminalFrame([1, 2], shells: [3]))
    let current = try terminalFrame([2, 1], shells: [3])
    #expect(round.next(after: PanelPane("%1")!, in: current)?.id == "%2")
    #expect(round.next(after: PanelPane("%2")!, in: current)?.id == "%3")
}

@Test func terminalRoundWrapsFromLastToFirst() throws {
    let frame = try terminalFrame([1, 2], shells: [3])
    var round = TerminalRound(frame: frame)
    #expect(round.next(after: PanelPane("%3")!, in: frame)?.id == "%1")
}

@Test func terminalRoundSkipsAMissingPane() throws {
    var round = TerminalRound(frame: try terminalFrame([1, 2, 3]))
    let current = try terminalFrame([1, 3])
    #expect(round.next(after: PanelPane("%1")!, in: current)?.id == "%3")
}

@Test func terminalRoundKeepsThePlaceOfTheMissingCurrentPane() throws {
    var round = TerminalRound(frame: try terminalFrame([1, 2, 3]))
    let current = try terminalFrame([1, 3])
    #expect(round.next(after: PanelPane("%2")!, in: current)?.id == "%3")
}

@Test func terminalRoundAppendsNewPanesInFrameOrder() throws {
    var round = TerminalRound(frame: try terminalFrame([1, 2]))
    let current = try terminalFrame([4, 1, 3, 2])
    #expect(round.next(after: PanelPane("%2")!, in: current)?.id == "%4")
    let later = try terminalFrame([3, 4, 1, 2])
    #expect(round.next(after: PanelPane("%4")!, in: later)?.id == "%3")
}

@Test func terminalRoundCountsOnlyTheFirstRowOfAPane() throws {
    let frame = try terminalFrame([1, 2, 1], shells: [3])
    var round = TerminalRound(frame: frame)
    #expect(round.next(after: PanelPane("%2")!, in: frame)?.id == "%3")
}

@Test func terminalRoundHasNoStepWithOnePane() throws {
    let frame = try terminalFrame([1])
    var round = TerminalRound(frame: frame)
    #expect(round.next(after: PanelPane("%1")!, in: frame) == nil)
}
