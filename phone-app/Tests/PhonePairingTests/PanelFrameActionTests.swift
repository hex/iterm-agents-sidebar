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
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","partner":{"side":"upper","with":"s2"},"ports":[{"port":5173,"addresses":["127.0.0.1"],"pid":4242,"program":"node","kind":"js","started_at":1789479000},{"port":8080,"addresses":["*"],"pid":4250,"program":"nginx","kind":"other","started_at":1789479000},{"port":9000,"addresses":["127.0.0.1","192.168.1.20"],"pid":4260,"program":null,"kind":"python","started_at":1789479000}],"link_refusal":"linking is off in Settings"}"#))
    let row = try #require(read.groups.first?.rows.first)
    #expect(row.partner == "s2")
    #expect(row.ports.first == PanelPort(listener: try #require(PanelListener(pid: 4242, port: 5173, startedAt: 1789479000)),
                                         program: "node", addresses: ["127.0.0.1"], kind: .js))
    // Which of them another machine can reach, and where.
    #expect(row.ports.map(\.exposedOn) == [nil, "all interfaces", "127.0.0.1, 192.168.1.20"])
    #expect(row.ports.first?.up(now: 1789490400) == "3h 10m")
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
    #expect(read.tabStatus == .contested)
    #expect(read.pairs == [PanelPair(upper: "s1", lower: "s2", taskOpen: false),
                           PanelPair(upper: "s3", lower: "s4", taskOpen: true, lines: ["s3": "Asked"])])
    #expect(read.unreadableSections == [])
}

@Test func aFrameWithoutOffersOffersNothing() throws {
    let read = try frame(#"{"groups":[],"update":null,"tab_status":"unavailable","partners":[]}"#)
    #expect(read.update == nil)
    #expect(!read.offersStatusline)
    #expect(read.tabStatus == .unavailable)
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

@Test func anAnswerCarriesTheOwnersSentenceThatAllowedItAndTheRowGoesAsideWhenItIsNoText() throws {
    let answered = { (rule: String) in
        rows(#"{"session_id":"s1","depth":0,"label":"api","taskmaster":{"answers":[{"id":"toolu_1","at":1789479000.5,"questions":[{"question":"Push it?","option":"Push","sure":95,"rule":\#(rule)}],"reason":"The branch is ready."}]}}"#)
    }
    let row = try #require(try frame(answered(#""You may push feature branches.""#)).groups.first?.rows.first)
    #expect(row.taskmasterAnswers.first?.questions.map(\.rule) == ["You may push feature branches."])
    #expect(try frame(answered("7")).groups.first?.rows == [])
}

@Test func theFrameCarriesTheTaskmastersChoiceOnlyWhileItStands() throws {
    let choosing = try frame(#"{"groups":[],"taskmaster":{"on":true,"wait":0,"deciding":null,"choice":{"session":"s2","question":"q1","pick":2,"typed":false}}}"#)
    let option = try #require(PanelOption(2))
    #expect(choosing.taskmaster == PanelTaskmaster(on: true, wait: 0, deciding: nil,
                                                 choice: .init(session: "s2", question: "q1", pick: option, typed: false)))
    let empty = PanelTaskmaster(on: true, wait: 0, deciding: nil, choice: nil)
    #expect(try frame(#"{"groups":[],"taskmaster":{"on":true,"wait":0,"deciding":null,"choice":null}}"#).taskmaster == empty)
    #expect(try frame(#"{"groups":[],"taskmaster":{"on":true,"wait":0,"deciding":null}}"#).taskmaster == empty)
}

@Test func theTaskmastersOptionsStartAtOne() throws {
    let read = try frame(#"{"groups":[],"taskmaster":{"on":true,"wait":0,"choice":{"session":"s2","question":"q1","pick":0,"typed":true}}}"#)
    #expect(read.taskmaster == nil)
    #expect(read.unreadableSections == [
        PanelUnreadableSection(name: "taskmaster", refusal: .wrongType(path: "taskmaster.choice.pick", expected: "an option number from 1", value: "0")),
    ])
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

// Why the agent wants to run a command, when it said, and since when it waits.
@Test func aRowCarriesSinceWhenItWaitsAndWhyItsAgentAsks() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","state":"blocked","blocked_since":1789479000,"question":{"tool":"Bash","summary":"npm run migrate","reason":"The tests need the new column.","id":"gate-1"}}"#))
    let row = try #require(read.groups.first?.rows.first)
    #expect(row.blockedSince == 1789479000)
    #expect(row.question == .gate(tool: "Bash", summary: "npm run migrate", id: "gate-1",
                                  reason: "The tests need the new column."))
}

@Test func aRowCarriesTheErrorItsTurnFailedOnAndWhetherTheMacCanResumeIt() throws {
    let failed = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","state":"idle","stop_error":"overloaded_error"}"#))
    #expect(failed.groups.first?.rows.first?.stopError == "overloaded_error")
    let exited = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","state":"exited","resumable":true}"#))
    #expect(exited.groups.first?.rows.first?.resumable == true)
    #expect(try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","state":"exited"}"#))
        .groups.first?.rows.first?.resumable == false)
}

@Test func aRowCarriesItsProjectsCommandsInTheMacsOrder() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","commands":[{"name":"test","description":"Runs the tests"},{"name":"db:seed","description":null}]}"#))
    #expect(read.groups.first?.rows.first?.commands == [PanelCommand(name: "test", description: "Runs the tests"),
                                                       PanelCommand(name: "db:seed", description: nil)])
}

@Test func aCodexJobCarriesThePhaseItEndedIn() throws {
    let read = try frame(rows(#"{"session_id":"s1","depth":0,"label":"api","subagents":[{"id":"j1","type":"review","name":null,"model":null,"since":1789479000,"ended":1789479100,"provider":"codex","phase":"failed"}]}"#))
    #expect(read.groups.first?.rows.first?.subagents == [
        PanelSubagent(name: nil, type: "review", model: nil, since: 1789479000, ended: 1789479100, provider: "codex",
                      phase: "failed"),
    ])
}

@Test func theFrameCarriesTheWindowsITerm2Closed() throws {
    let offer = String(repeating: "c0", count: 32)
    let read = try frame(#"{"groups":[],"closed_windows":{"windows":2,"panes":6,"offer":"\#(offer)"}}"#)
    #expect(read.closedWindows == PanelClosedWindows(windows: 2, panes: 6, offer: try #require(PanelWindowOfferID(offer))))
    #expect(try frame(#"{"groups":[]}"#).closedWindows == nil)
    let odd = try frame(#"{"groups":[],"closed_windows":{"windows":2,"panes":6,"offer":"c0ffee"}}"#)
    #expect(odd.closedWindows == nil)
    #expect(odd.unreadableSections == [
        PanelUnreadableSection(name: "closed_windows", refusal: .wrongType(
            path: "closed_windows.offer", expected: "64 hex digits", value: #""c0ffee""#)),
    ])
}

@Test func theClosedWindowsAndTheirRestoreReadAsOnTheMac() throws {
    let offer = try #require(PanelWindowOfferID(String(repeating: "c0", count: 32)))
    #expect(PanelClosedWindows(windows: 2, panes: 6, offer: offer).title
            == "6 sessions in 2 windows were open when iTerm2 closed")
    #expect(PanelClosedWindows(windows: 1, panes: 1, offer: offer).title
            == "1 session in 1 window was open when iTerm2 closed")
    #expect(PanelWindowRestore(windows: 2, panes: 3, resumed: 1, shells: [], stopped: nil).words
            == "2 windows and 3 panes opened, 1 agent resumed.")
    #expect(PanelWindowRestore(windows: 1, panes: 3, resumed: 0,
                               shells: [.init(path: "/work/api", reason: "its folder is gone"),
                                        .init(path: nil, reason: "no shell prompt after 10 s")],
                               stopped: "phone access changed").words
            == "1 window and 3 panes opened, 0 agents resumed. /work/api stayed a shell: its folder is gone. "
            + "A pane with no folder stayed a shell: no shell prompt after 10 s. Stopped: phone access changed.")
}
