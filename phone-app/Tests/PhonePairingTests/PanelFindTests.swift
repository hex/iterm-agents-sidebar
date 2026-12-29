// ABOUTME: Exercises the phone's session search on the same row fields and whole cards as the Mac.
import PhonePairing
import Testing

private func snapshot(_ rows: String) throws -> PanelFrame {
    let json = #"{"groups":[{"name":"AGENTS","rows":[\#(rows)]}]}"#
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(json)\n\n") else {
        Issue.record("Expected a snapshot")
        return PanelFrame(groups: [])
    }
    return frame
}

@Test(arguments: ["title", "path"])
func searchReadsTerminalFields(field: String) throws {
    let row = #""session_id":"a","label":"Atlas","depth":0"#
    let named = try snapshot(#"{\#(row),"\#(field)":"lunar"}"#)
    let lead = try #require(named.groups.first?.rows.first)
    #expect(lead.title == (field == "title" ? "lunar" : nil))
    #expect(lead.path == (field == "path" ? "lunar" : nil))
}

private func findFrame() throws -> PanelFrame {
    let rows = [
        #"{"session_id":"a","label":"Atlas","depth":0,"state":"working","title":"Lunar","path":"/src/North","branch":"fix/river","model":"Opus","task":{"title":"Ship it"}}"#,
        #"{"session_id":"b","label":"Scout","depth":1,"state":"blocked"}"#,
        #"{"session_id":"c","label":"Atlas build","depth":0,"state":"working"}"#,
        #"{"session_id":"d","label":"Atlas done","depth":0,"state":"idle","unseen":true}"#,
        #"{"session_id":"e","label":"Atlas idle","depth":0,"state":"idle"}"#,
        #"{"session_id":"f","label":"Atlas quit","depth":0,"state":"exited"}"#,
        #"{"session_id":"g","label":"Other","depth":0,"state":"blocked"}"#,
        #"{"session_id":"h","label":"Atlas unknown","depth":0,"state":"unknown"}"#
    ]
    let agents = try snapshot(rows.joined(separator: ","))
    let shell = PanelRow(sessionID: "s", depth: 0, label: "Atlas shell", state: nil, task: nil, model: nil,
                         context: nil, branch: nil, provider: nil)
    return PanelFrame(groups: agents.groups + [PanelGroup(name: "SESSIONS", rows: [shell])])
}

@Test func stepsFollowFilteredCardsAcrossSectionsWithoutWrapping() throws {
    let frame = try findFrame()
    let found = PanelBuckets(frame, now: 0, text: "atlas")
    #expect(found.neighbors(of: "a").previous == nil)
    #expect(found.neighbors(of: "a").next == "d")
    #expect(found.neighbors(of: "c").previous == "d")
    #expect(found.neighbors(of: "c").next == "e")
    #expect(found.neighbors(of: "s").previous == "h")
    #expect(found.neighbors(of: "s").next == nil)
    let waiting = PanelBuckets(frame, now: 0, chip: .blocked)
    #expect(waiting.neighbors(of: "a").next == "g")
    #expect(waiting.neighbors(of: "c").next == nil)
    #expect(waiting.neighbors(of: "c").previous == nil)
}

@Test func sessionCountIncludesOnlyMatchingAgents() throws {
    let frame = try findFrame()
    #expect(PanelBuckets(frame, now: 0).summary == "7 sessions · 2 need you")
    #expect(PanelBuckets(frame, now: 0, text: "atlas", chip: .idle).summary == "6 sessions · 1 needs you")
    #expect(PanelBuckets(frame, now: 0, text: "build").summary == "1 session")
    #expect(PanelBuckets(frame, now: 0, text: "shell").summary == "0 sessions")
}

@Test func findMatchesEveryWordAcrossAllSixFieldsAndTeammates() throws {
    let frame = try findFrame()
    let found = PanelBuckets(frame, now: 0, text: "SHip  rIvER\nNorTh\tOPUS lunar tla SCOut")
    let rows = frame.groups[0].rows
    #expect(found.sections.map(\.word) == ["Needs you"])
    #expect(found.sections.flatMap(\.cards) == [PanelCardRows(lead: rows[0], teammates: [rows[1]])])
    #expect(PanelBuckets(frame, now: 0, text: "Atlas absent").sections == [])
    // A folder's own name, not the folders above it.
    #expect(PanelBuckets(frame, now: 0, text: "src").sections == [])
}

@Test func findCountsFollowTextAcrossChips() throws {
    let frame = try findFrame()
    let ids: [PanelFindChip: [String]] = [
        .all: ["a", "d", "c", "e", "f", "h", "s"], .blocked: ["a"], .working: ["c"], .idle: ["e"], .exited: ["f"]
    ]
    for chip in PanelFindChip.allCases {
        let found = PanelBuckets(frame, now: 0, text: "atlas", chip: chip)
        #expect(found.sections.flatMap(\.cards).map(\.id) == ids[chip])
        #expect(found.counts == [.all: 6, .blocked: 1, .working: 1, .idle: 1, .exited: 1])
    }
}

@Test func findCountsUnseenFinishOnlyInAll() throws {
    let frame = try findFrame()
    let found = PanelBuckets(frame, now: 0, text: "done", chip: .idle)
    #expect(found.sections == [])
    #expect(found.counts == [.all: 1, .blocked: 0, .working: 0, .idle: 0, .exited: 0])
}

@Test func findLeavesUnfilteredCardsIntact() throws {
    let frame = try findFrame()
    let found = PanelBuckets(frame, now: 0, text: " \t\n")
    #expect(found.sections == PanelBuckets(frame, now: 0).sections)
    #expect(found.sections.flatMap(\.cards).map(\.id) == ["a", "g", "d", "c", "e", "f", "h", "s"])
    #expect(found.counts == [.all: 7, .blocked: 2, .working: 1, .idle: 1, .exited: 1])
}
