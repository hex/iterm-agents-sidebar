// ABOUTME: Decodes what the tray's and the settings' actions read off a frame: a card's partner, listeners, link gate,
// ABOUTME: tmux pane and taskmaster answers, each pair and its open task, the offers, the taskmaster and each account's id.
import Foundation
import Testing
@testable import PhonePairing

private struct NotASnapshot: Error {}

private func frame(_ json: String) throws -> PanelFrame {
    guard case let .snapshot(frame) = try PanelEvent.decode("data: \(json)\n\n") else { throw NotASnapshot() }
    return frame
}

private func rows(_ row: String) -> String {
    #"{"groups":[{"name":"AGENTS","rows":["# + row + "]}]}"
}

@Test func aRowCarriesItsPartnerItsListenersAndWhyItCannotLink() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","partner":{"side":"upper","with":"s2"},"ports":[{"port":5173,"addresses":["127.0.0.1"],"pid":4242,"program":"node","kind":"js","started_at":1789479000}],"link_refusal":"linking is off in Settings"}"#))
    let row = try #require(read.groups.first?.rows.first)
    #expect(row.partner == "s2")
    #expect(row.ports == [PanelPort(listener: try #require(PanelListener(pid: 4242, port: 5173, startedAt: 1789479000)),
                                    program: "node")])
    #expect(row.linkRefusal == "linking is off in Settings")
}

@Test func aRowWithoutThemHasNoPartnerNoListenersAndCanLink() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","partner":null,"ports":[]}"#))
    let row = try #require(read.groups.first?.rows.first)
    #expect(row.partner == nil)
    #expect(row.ports == [])
    #expect(row.linkRefusal == nil)
}

@Test func aListenerTheMacWouldRefuseSetsItsRowAside() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","ports":[{"port":5173,"pid":1,"program":"launchd","started_at":5}]}"#))
    #expect(read.groups.first?.rows == [])
    #expect(read.groups.first?.unreadable.map(\.refusal) == [
        .wrongType(path: "groups[0].rows[0].ports[0]", expected: "a listener with a pid above 1 and a port from 1 to 65535",
                   value: "object with 4 fields"),
    ])
}

// The pane a terminal opens on, as POST /term names it; the socket stays the Mac's, which the phone never sends.
@Test func aRowCarriesTheTmuxPaneATerminalOpensOn() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","tmux_pane":"%12","tmux_socket":"/private/tmp/tmux-501/default"}"#))
    #expect(read.groups.first?.rows.first?.tmuxPane?.id == "%12")
    let none = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api"}"#))
    #expect(try #require(none.groups.first?.rows.first).tmuxPane == nil)
}

// tmux reads a bare ";" as a second command, and the Mac takes only % and digits: anything else is no pane to open.
@Test func aPaneIDTheMacWouldRefuseSetsItsRowAside() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","tmux_pane":"%1;kill-server"}"#))
    #expect(read.groups.first?.rows == [])
    #expect(read.groups.first?.unreadable.map(\.refusal) == [
        .wrongType(path: "groups[0].rows[0].tmux_pane", expected: "a tmux pane id: % and 1 to 10 digits",
                   value: #""%1;kill-server""#),
    ])
}

@Test func theFrameCarriesTheOffersAndEachPairWithWhetherATaskIsOpen() throws {
    let read = try frame(#"{"groups":[],"update":"2026.12.9","statusline":"missing","tab_status":"contested","partners":[{"id":"p1","upper":"s1","lower":"s2","open":null,"landings":0,"landed":null,"lines":{}},{"id":"p2","upper":"s3","lower":"s4","open":{"from":"s3","to":"s4","state":"asked"},"landings":1,"landed":null,"lines":{"s3":"Asked"}}]}"#)
    #expect(read.update == "2026.12.9")
    #expect(read.offersStatusline)
    #expect(read.tabStatusContested)
    #expect(read.pairs == [PanelPair(upper: "s1", lower: "s2", taskOpen: false),
                           PanelPair(upper: "s3", lower: "s4", taskOpen: true)])
    #expect(read.unreadableSections == [])
}

@Test func aFrameWithoutOffersOffersNothing() throws {
    let read = try frame(#"{"groups":[],"update":null,"tab_status":"unavailable","partners":[]}"#)
    #expect(read.update == nil)
    #expect(!read.offersStatusline)
    #expect(!read.tabStatusContested)
    #expect(read.pairs == [])
    #expect(read.unreadableSections == [])
}

@Test func anOfferTheAppCannotReadIsSetAsideAndNamed() throws {
    let read = try frame(#"{"groups":[],"update":5}"#)
    #expect(read.update == nil)
    #expect(read.unreadableSections == [
        PanelUnreadableSection(name: "update", refusal: .wrongType(path: "update", expected: "string", value: "5")),
    ])
}

// The number moves when a setting is saved anywhere: an open settings sheet then reads the settings again.
@Test func theFrameCarriesTheNumberOfItsSettings() throws {
    #expect(try frame(#"{"groups":[],"settings_rev":4}"#).settingsRev == 4)
    #expect(try frame(#"{"groups":[]}"#).settingsRev == nil)
}

// What the taskmaster is and did, as the frame says it: the switch, how long a question waits, the card it decides for.
@Test func theFrameCarriesTheTaskmasterAndTheCardItDecidesFor() throws {
    let deciding = try frame(#"{"groups":[],"taskmaster":{"on":true,"wait":10,"deciding":"s1"}}"#)
    #expect(deciding.taskmaster == PanelTaskmaster(on: true, wait: 10, deciding: "s1"))
    let off = try frame(#"{"groups":[],"taskmaster":{"on":false,"wait":0,"deciding":null}}"#)
    #expect(off.taskmaster == PanelTaskmaster(on: false, wait: 0, deciding: nil))
    #expect(try frame(#"{"groups":[]}"#).taskmaster == nil)
}

@Test func aTaskmasterTheAppCannotReadIsSetAsideAndNamed() throws {
    let read = try frame(#"{"groups":[],"taskmaster":{"on":"yes","wait":10,"deciding":null}}"#)
    #expect(read.taskmaster == nil)
    #expect(read.unreadableSections == [
        PanelUnreadableSection(name: "taskmaster", refusal: .wrongType(path: "taskmaster.on", expected: "boolean", value: #""yes""#)),
    ])
}

@Test func aRowCarriesWhatTheTaskmasterAnsweredAndWhetherItsQuestionsAreLeftToItsOwner() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","taskmaster":{"answers":[{"id":"toolu_1","at":1789479000.5,"questions":[{"question":"Which cache?","option":"Redis (Recommended)","sure":91}],"reason":"You asked for a shared cache."}]},"taskmaster_left":true}"#))
    let row = try #require(read.groups.first?.rows.first)
    #expect(row.taskmasterAnswers == [
        PanelTaskmasterAnswer(id: "toolu_1", at: 1789479000.5,
                              questions: [.init(question: "Which cache?", option: "Redis (Recommended)", sure: 91)],
                              reason: "You asked for a shared cache."),
    ])
    #expect(row.leftToOwner)
    let without = try #require(try frame(rows(#"{"session_id":"s1","depth":0,"label":"api"}"#)).groups.first?.rows.first)
    #expect(without.taskmasterAnswers == [])
    #expect(!without.leftToOwner)
}

// An answer nobody can read is never dropped in silence: the owner would not learn that one was given.
@Test func anAnswerTheAppCannotReadSetsItsRowAside() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","taskmaster":{"answers":[{"id":"toolu_1","at":5,"questions":[{"question":"Which cache?","option":"Redis"}],"reason":"Shared."}]}}"#))
    #expect(read.groups.first?.rows == [])
    #expect(read.groups.first?.unreadable.map(\.refusal) == [
        .missingField("groups[0].rows[0].taskmaster.answers[0].questions[0].sure"),
    ])
}

@Test func theLoginToAddIsTheOneClaudeCodeUsesWhenNoStoredAccountIsIt() throws {
    let unstored = try frame(#"{"groups":[],"accounts":{"active":null,"live":"jane.roe@example.com","accounts":[{"id":"acct-2","name":"spare","active":false}]}}"#)
    #expect(unstored.loginToAdd == "jane.roe@example.com")
    let stored = try frame(#"{"groups":[],"accounts":{"active":"acct-2","live":"jane.roe@example.com","accounts":[{"id":"acct-2","name":"spare","active":true}]}}"#)
    #expect(stored.loginToAdd == nil)
    let loggedOut = try frame(#"{"groups":[],"accounts":{"active":null,"live":null,"accounts":[]}}"#)
    #expect(loggedOut.loginToAdd == nil)
}

@Test func anAccountCarriesTheIDAndNicknameItsSwitchAndRenameName() throws {
    let read = try frame(#"{"groups":[],"accounts":{"accounts":[{"id":"acct-2","alias":"spare","name":"spare","active":false,"five_hour":null,"seven_day":null,"models":[]},{"id":"acct-3","alias":null,"name":"Account 3","active":false}]}}"#)
    #expect(read.accounts?.map(\.id) == ["acct-2", "acct-3"])
    #expect(read.accounts?.map(\.alias) == ["spare", nil])
}
