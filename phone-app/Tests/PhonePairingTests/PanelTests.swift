// ABOUTME: Checks live event bytes and panel connection readings without sockets.
import Foundation
import PhoneNotice
import Testing
@testable import PhonePairing

private func snapshot(_ json: String) -> String { "data: \(json)\n\n" }

/// The rows of a frame the app set aside as unreadable, every group's in order.
private func unreadable(_ text: String) throws -> [PanelUnreadableRow] {
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else { return [] }
    return frame.groups.flatMap(\.unreadable)
}

@Test func heartbeatCarriesItsFreshness() throws {
    #expect(try PanelEvent.decode("event: heartbeat\ndata: {\"fresh\": false}\n\n") == .heartbeat(fresh: false))
    #expect(try PanelEvent.decode("event: heartbeat\ndata: {\"fresh\": true}\n\n") == .heartbeat(fresh: true))
    #expect(try PanelEvent.decode("data: {\"fresh\":false}\nevent: heartbeat\n\n") == .heartbeat(fresh: false))
}

@Test(arguments: [
    "event: heartbeat\n\n",
    "event: heartbeat\npayload: {}\n\n",
    "event: heartbeat\ndata: \n\n",
    "event: heartbeat\ndata: {\n\n",
    "event: heartbeat\ndata: null\n\n",
    "event: heartbeat\ndata: {}\n\n",
    "event: heartbeat\ndata: {\"fresh\":0}\n\n",
    "event: heartbeat\ndata: {\"fresh\":\"false\"}\n\n",
])
func heartbeatDefaultsToFreshUnlessExplicitlyFalse(_ text: String) throws {
    #expect(try PanelEvent.decode(text) == .heartbeat(fresh: true))
}

@Test func snapshotKeepsGroupOrderAndOnlyCardFields() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"test-session","depth":1,"label":"alice","state":"working","task":{"title":"Review notes","activity":"Reading","percent":null,"done":false,"reported_at":2},"model":"example-model","context":27.5,"branch":"example/topic","provider":"openai","colour":"cyan","window_id":9}]},{"name":"SESSIONS","rows":[]}],"other":{"value":true}}"#)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [
        PanelGroup(name: "AGENTS", rows: [
            PanelRow(sessionID: "test-session", depth: 1, label: "alice", state: .working,
                     task: PanelTask(title: "Review notes", activity: "Reading", percent: nil, done: false, reportedAt: 2),
                     model: "example-model", context: 27.5, branch: "example/topic", provider: "openai",
                     facts: PanelSessionFacts(colour: .cyan)),
        ]),
        PanelGroup(name: "SESSIONS", rows: []),
    ])))
}

@Test func rowWithRequiredKeysHasNoOptionalValues() throws {
    let text = snapshot(#"{"groups":[{"name":"SESSIONS","rows":[{"session_id":"test-session","depth":0,"label":"example"}]}]}"#)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [
        PanelGroup(name: "SESSIONS", rows: [
            PanelRow(sessionID: "test-session", depth: 0, label: "example", state: nil, task: nil,
                     model: nil, context: nil, branch: nil, provider: nil),
        ]),
    ])))
}

@Test func aTaskThatHasJustBegunHasNoActivityOrEstimate() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"test-session","depth":0,"label":"alice","task":{"title":"Review notes","activity":null,"percent":null,"done":false}}]}]}"#)
    let expected = PanelTask(title: "Review notes", activity: nil, percent: nil, done: false)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [
        PanelGroup(name: "AGENTS", rows: [
            PanelRow(sessionID: "test-session", depth: 0, label: "alice", state: nil, task: expected,
                     model: nil, context: nil, branch: nil, provider: nil),
        ]),
    ])))
}

private let cardSettingsJSON = #"{"context_threshold":55,"show_branch":false,"show_model":true,"show_task":true,"show_task_activity":true,"show_task_age":false,"show_task_bar":true,"show_agents":true,"finished_first":true,"finished_wash":true,"project_commands":"card","show_task_list":false,"show_shells":true,"auto_switch":true}"#

@Test func aFrameCarriesWhatAPhoneCardReads() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"beacon","state":"blocked","blocked_since":1796000000,"question":{"tool":"Bash","summary":"npm run migrate","id":"gate-1"},"task":{"title":"Ship it","activity":null,"percent":null,"done":false,"reported_at":1795999990}},"#
        + #"{"session_id":"s2","depth":0,"label":"cache","state":"blocked","question":{"header":"","question":"Redis or SQLite?","options":["Redis","SQLite"],"multi":false,"more":1}},"#
        + #"{"session_id":"s3","depth":0,"label":"parser","state":"working","working_since":1795998500,"subagents":[{"type":"Explore","name":"explorer","model":"Opus 5","since":1795999800,"ended":null,"depth":0},{"type":null,"name":null,"model":null,"since":null,"ended":1795999900,"depth":1}]},"#
        + #"{"session_id":"s4","depth":0,"label":"cinder","state":"idle","idle_since":1795999640,"unseen":true}"#
        + #"]}],"card_settings":"# + cardSettingsJSON
        + #","accounts":{"active":"a1","live":null,"accounts":[{"id":"a1","name":"work","active":true,"five_hour":{"used":91,"resets_at":1796002280},"seven_day":{"used":64.5,"resets_at":1796259200,"pace":{"expected":57,"ahead":false,"runs_out":true}},"models":[{"name":"Fable","used":72,"resets_at":null,"pace":null}]},{"id":"a2","name":"spare","active":false,"five_hour":null,"seven_day":null,"models":[]}]}"#
        + ##","codex":{"windows":[{"label":"5-hour","used":22.0,"resets_at":1796014400,"minutes":300,"pace":null}]},"terminal_background":"#fdf6e3"}"##)
    let settings = PanelCardSettings(contextThreshold: 55, showBranch: false, showModel: true, showTask: true,
                                     showTaskActivity: true, showTaskAge: false, showTaskBar: true, showAgents: true,
                                     finishedWash: true, projectCommands: .card, showTaskList: false, autoSwitch: true)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(
        groups: [PanelGroup(name: "AGENTS", rows: [
            PanelRow(sessionID: "s1", depth: 0, label: "beacon", state: .blocked,
                     task: PanelTask(title: "Ship it", activity: nil, percent: nil, done: false, reportedAt: 1795999990),
                     model: nil, context: nil, branch: nil, provider: nil,
                     question: .gate(tool: "Bash", summary: "npm run migrate", id: "gate-1"), blockedSince: 1796000000),
            PanelRow(sessionID: "s2", depth: 0, label: "cache", state: .blocked, task: nil, model: nil, context: nil,
                     branch: nil, provider: nil,
                     question: .choice(question: "Redis or SQLite?", options: ["Redis", "SQLite"], more: 1, header: "")),
            PanelRow(sessionID: "s3", depth: 0, label: "parser", state: .working, task: nil, model: nil, context: nil,
                     branch: nil, provider: nil,
                     subagents: [PanelSubagent(name: "explorer", type: "Explore", model: "Opus 5", since: 1795999800,
                                               ended: nil),
                                 PanelSubagent(name: nil, type: nil, model: nil, since: nil, ended: 1795999900, depth: 1)],
                     workingSince: 1795998500),
            PanelRow(sessionID: "s4", depth: 0, label: "cinder", state: .idle, task: nil, model: nil, context: nil,
                     branch: nil, provider: nil, unseen: true, facts: PanelSessionFacts(idleSince: 1795999640)),
        ])],
        cardSettings: settings,
        accounts: [
            PanelAccount(id: "a1", name: "work", active: true,
                         fiveHour: PanelWindow(label: "5-hour", used: 91, resetsAt: 1796002280, paceExpected: nil),
                         sevenDay: PanelWindow(label: "Weekly", used: 64.5, resetsAt: 1796259200, paceExpected: 57),
                         models: [PanelWindow(label: "Fable", used: 72, resetsAt: nil, paceExpected: nil)]),
            PanelAccount(id: "a2", name: "spare", active: false, fiveHour: nil, sevenDay: nil, models: []),
        ],
        codex: PanelCodex(windows: [PanelWindow(label: "5-hour", used: 22, resetsAt: 1796014400, paceExpected: nil)],
                          reserve: nil),
        terminalBackground: "#fdf6e3", switching: PanelSwitching())))
}

// A section beside the sessions that cannot be read is named, and the sessions stay live: refusing the frame would
// reconnect every 2 s for as long as the Mac kept sending it.
@Test func aCardSettingTheFrameLeavesOutIsNamedAndTheSessionsStay() throws {
    let partial = cardSettingsJSON.replacingOccurrences(of: #","show_task_bar":true"#, with: "")
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"a"}]}],"card_settings":"#
        + partial + #","accounts":{"accounts":[{"name":"work"}]}}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows.map(\.sessionID) == ["s1"])
    #expect(frame.cardSettings == nil && frame.accounts == nil)
    #expect(frame.unreadableSections == [
        PanelUnreadableSection(name: "card_settings", refusal: .missingField("card_settings.show_task_bar")),
        PanelUnreadableSection(name: "accounts", refusal: .missingField("accounts.accounts[0].active"))])
    // A frame that is not a frame is still refused whole.
    #expect(throws: PanelEventRefusal.missingField("groups")) { try PanelEvent.decode(snapshot(#"{"accounts":null}"#)) }
}

@Test func aStateTheDaemonNeverEmitsIsRefused() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"a","state":"napping"}]}]}"#)
    #expect(try unreadable(text) == [PanelUnreadableRow(sessionID: "s1", label: "a", depth: 0, position: 0, refusal: .wrongType(path: "groups[0].rows[0].state",
                                             expected: "one of working, blocked, idle, unknown, exited",
                                             value: #""napping""#))])
}

@Test func aQuestionThatIsNeitherAGateNorAChoiceIsRefused() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"a","question":{"summary":"x"}}]}]}"#)
    #expect(try unreadable(text) == [PanelUnreadableRow(sessionID: "s1", label: "a", depth: 0, position: 0,
                                                        refusal: .missingField("groups[0].rows[0].question.tool"))])
}

@Test func aTerminalBackgroundThatIsNotAHexColourIsNamed() throws {
    let text = snapshot(#"{"groups":[],"terminal_background":"red"}"#)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [], unreadableSections: [
        PanelUnreadableSection(name: "terminal_background",
                               refusal: .wrongType(path: "terminal_background", expected: "#rrggbb", value: #""red""#))])))
}

@Test func aRowThatCannotBeReadLeavesTheRestOfTheFrameLive() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"one","state":"working"},"#
        + #"{"session_id":"s2","depth":0,"label":"two","state":"sleeping"},"#
        + #"{"depth":0,"label":"three"},"#
        + #"{"session_id":"s4","depth":0,"label":"four","state":"idle"}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows.map(\.sessionID) == ["s1", "s4"])
    #expect(frame.groups[0].unreadable == [
        PanelUnreadableRow(sessionID: "s2", label: "two", depth: 0, position: 1, refusal: .wrongType(path: "groups[0].rows[1].state",
                                                                expected: "one of working, blocked, idle, unknown, exited",
                                                                value: #""sleeping""#)),
        PanelUnreadableRow(sessionID: nil, label: "three", depth: 0, position: 2,
                           refusal: .missingField("groups[0].rows[2].session_id"))])
    // A frame that is not a frame is still refused whole.
    #expect(throws: PanelEventRefusal.wrongType(path: "groups[0].rows", expected: "array", value: "null")) {
        try PanelEvent.decode(snapshot(#"{"groups":[{"name":"AGENTS","rows":null}]}"#))
    }
}

// A finite but huge number is no time and no figure: the first Int() that read it would trap, on every frame and
// after every relaunch. It refuses its row, which the list shows as unreadable.
@Test func aTimeOrFigureOutsideItsRangeRefusesItsRow() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"one","state":"working","working_since":-1e24},"#
        + #"{"session_id":"s2","depth":0,"label":"two","context":-1},"#
        + #"{"session_id":"s3","depth":0,"label":"three","task":{"title":"t","percent":101}},"#
        + #"{"session_id":"s4","depth":0,"label":"four","subagents":[{"since":5e15}]},"#
        + #"{"session_id":"s5","depth":0,"label":"five","state":"working","working_since":1796000000}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows.map(\.sessionID) == ["s5"])
    #expect(frame.groups[0].unreadable.map(\.refusal) == [
        .wrongType(path: "groups[0].rows[0].working_since", expected: "epoch seconds from 1970 to 2100", value: "-1e+24"),
        .wrongType(path: "groups[0].rows[1].context", expected: "a number from 0 up", value: "-1"),
        .wrongType(path: "groups[0].rows[2].task.percent", expected: "a percentage from 0 to 100", value: "101"),
        .wrongType(path: "groups[0].rows[3].subagents[0].since", expected: "epoch seconds from 1970 to 2100",
                   value: "5000000000000000"),
    ])
}

// The Mac prints a context figure as it reads it, past 100 too: only a negative one is refused.
@Test func aContextFigureOfAnySizeFromZeroUpIsRead() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"one","context":0},"#
        + #"{"session_id":"s2","depth":0,"label":"two","context":1e300}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows.map(\.context) == [0, 1e300])
}

/// The refusals a frame's rows and sections are set aside with.
private func refusals(_ json: String) throws -> [PanelEventRefusal] {
    guard case let .snapshot(frame) = try PanelEvent.decode(snapshot(json)) else { return [] }
    return frame.groups.flatMap(\.unreadable).map(\.refusal) + frame.unreadableSections.map(\.refusal)
}

private let rowHead = #"{"groups":[{"name":"A","rows":[{"session_id":"s","depth":0,"label":"l","#
private let rowEnd = "}]}]}"
private let settingsHead = #"{"groups":[],"card_settings":{"context_threshold":"#
private let settingsTail = #","show_branch":true,"show_model":true,"show_task":true,"show_task_activity":true,"#
    + #""show_task_age":true,"show_task_bar":true,"show_agents":true,"finished_first":true,"finished_wash":true,"project_commands":"both","show_task_list":true,"show_shells":true,"auto_switch":false}}"#
private let codexWindow = #"{"groups":[],"codex":{"windows":[{"label":"5-hour","#

// Each range at the end a mutant could move: one value past it refuses the row or the section it sits in, by name.
private let pastTheirRanges: [(json: String, path: String, expected: String, value: String)] = [
    (#"\#(rowHead)"subagents":[{"ended":4102444801}]\#(rowEnd)"#,
     "groups[0].rows[0].subagents[0].ended", "epoch seconds from 1970 to 2100", "4102444801"),
    (#"\#(rowHead)"task":{"reported_at":-1}\#(rowEnd)"#,
     "groups[0].rows[0].task.reported_at", "epoch seconds from 1970 to 2100", "-1"),
    (#"\#(rowHead)"task":{"percent":-1}\#(rowEnd)"#, "groups[0].rows[0].task.percent", "a percentage from 0 to 100", "-1"),
    (#"{"groups":[],"accounts":{"accounts":[{"name":"a","active":true,"fetched_at":4102444801}]}}"#,
     "accounts.accounts[0].fetched_at", "epoch seconds from 1970 to 2100", "4102444801"),
    (#"\#(codexWindow)"used":1,"resets_at":-1}]}}"#, "codex.windows[0].resets_at", "epoch seconds from 1970 to 2100",
     "-1"),
    (#"\#(codexWindow)"used":1,"pace":{"expected":1001}}]}}"#, "codex.windows[0].pace.expected",
     "a percentage from 0 to 1000", "1001"),
    (#"\#(codexWindow)"used":-1}]}}"#, "codex.windows[0].used", "a percentage from 0 to 1000", "-1"),
    (#"\#(settingsHead)101\#(settingsTail)"#, "card_settings.context_threshold", "a percentage from 0 to 100", "101"),
    (#"\#(settingsHead)-1\#(settingsTail)"#, "card_settings.context_threshold", "a percentage from 0 to 100", "-1"),
]

@Test(arguments: pastTheirRanges)
func aValueJustPastItsRangeIsRefusedByName(_ case_: (json: String, path: String, expected: String, value: String)) throws {
    #expect(try refusals(case_.json) == [.wrongType(path: case_.path, expected: case_.expected, value: case_.value)])
}

// A question asked with no options is still a question: it decodes as one that offers nothing to answer with.
@Test func aChoiceQuestionWithNoOptionsDecodesAndOffersNoAnswers() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"one","#
        + #""state":"blocked","question":{"question":"Which store?","options":[],"more":0}}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].unreadable == [])
    #expect(frame.groups[0].rows.first?.question == .choice(question: "Which store?", options: [], more: 0))
    #expect(frame.groups[0].rows.first.map(panelAnswers) == [])
}

// A pick-any question and a set of questions carry what an answer's ticks and step need: the set's own questions, each
// with whether it takes ticks.
@Test func aSetOfQuestionsDecodesWithEachStepAndWhetherItTakesTicks() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"one","#
        + #""state":"blocked","question":{"header":"Store","question":"Which store?","options":["a","b"],"multi":false,"#
        + #""more":1,"set":[{"header":"Store","question":"Which store?","options":["a","b"],"multi":false},"#
        + #"{"question":"Which caches?","options":["c","d","e"],"multi":true}]}},"#
        + #"{"session_id":"s2","depth":0,"label":"two","state":"blocked","#
        + #""question":{"question":"Which ones?","options":["x","y"],"multi":true,"more":0}}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].unreadable == [])
    #expect(frame.groups[0].rows.map(\.question) == [
        .choice(question: "Which store?", options: ["a", "b"], more: 1, multi: false, set: [
            PanelSetQuestion(question: "Which store?", options: ["a", "b"], multi: false, header: "Store"),
            PanelSetQuestion(question: "Which caches?", options: ["c", "d", "e"], multi: true),
        ], header: "Store"),
        .choice(question: "Which ones?", options: ["x", "y"], more: 0, multi: true, set: []),
    ])
}

// A notification names the question it carries by its id. A Mac before the ids sends none, and a row the app cannot read
// still says that its session waits.
@Test func aRowsQuestionCarriesItsIDForTheNotificationThatAskedIt() throws {
    let text = snapshot(#"{"card_settings":\#(cardSettingsJSON),"groups":[{"name":"AGENTS","rows":["#
        + #"{"session_id":"s1","depth":0,"label":"one","state":"blocked","question":{"question":"Which?","options":["a"],"id":"q1"}},"#
        + #"{"session_id":"s2","depth":0,"label":"two","state":"blocked","question":{"question":"Which?","options":["a"]}},"#
        + #"{"session_id":"s3","depth":0,"label":"three","state":"blocked","question":{"tool":"Bash","id":"g1"}},"#
        + #"{"session_id":"s4","depth":0,"label":"four","state":"idle","unseen":true},"#
        + #"{"session_id":"s5","depth":0,"label":5,"state":"blocked"}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows.map { $0.question?.id } == ["q1", nil, "g1", nil])
    #expect(frame.noticeRows == [
        NoticeRow(session: "s1", waits: true, question: "q1", unseen: false),
        NoticeRow(session: "s2", waits: true, question: nil, unseen: false),
        NoticeRow(session: "s3", waits: true, question: "g1", unseen: false),
        NoticeRow(session: "s4", waits: false, question: nil, unseen: true),
        NoticeRow(session: "s5", waits: true, question: nil, unseen: nil),
    ])
    // The frame a stream opens with before the Mac's first rebuild lists no session and says nothing of any.
    #expect(PanelFrame(groups: []).noticeRows == nil)
}

@Test func aSetStepThatIsNotAQuestionRefusesItsRow() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"one","#
        + #""state":"blocked","question":{"question":"Which store?","options":["a"],"set":[{"question":"Which?"}]}}]}]}"#)
    #expect(try unreadable(text).map(\.refusal) == [.missingField("groups[0].rows[0].question.set[0].options")])
}

@Test func aWindowReadOutOfRangeRefusesItsSection() throws {
    let text = snapshot(#"{"groups":[],"codex":{"windows":[{"label":"5-hour","used":1e20,"resets_at":1796014400}]}}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.codex == nil)
    #expect(frame.unreadableSections == [PanelUnreadableSection(name: "codex", refusal: .wrongType(
        path: "codex.windows[0].used", expected: "a percentage from 0 to 1000", value: "1e+20"))])
}

// The words for a time clamp what they are given: whatever reaches them, nothing traps.
@Test func theWordsForATimeNeverTrap() {
    #expect(PanelWords.duration(1e24) == "11574074074d")
    #expect(PanelWords.forHumans(1e24) == "11574074074d")
    #expect(PanelWords.reportAge(since: -1e24, now: 0) == "11574074074d")
    #expect(PanelWords.untilReset(at: 1e24, now: 0) == "11574074074d 1h")
    #expect(PanelWords.duration(-.greatestFiniteMagnitude) == "<1m")
    #expect(PanelWords.whole(.nan) == 0)
    #expect(PanelWords.whole(-1e300) == -1_000_000_000_000_000)
}

@Test func aSubagentWithNoDepthDecodes() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"s1","depth":0,"label":"one","subagents":[{"name":"explorer","since":1,"ended":null},{"name":"job","provider":"openai"}]}]}]}"#)
    guard case let .snapshot(frame) = try PanelEvent.decode(text) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups[0].rows[0].subagents.map(\.name) == ["explorer", "job"])
    // A Codex job a Claude session started names its provider; its model is none of Claude's limits.
    #expect(frame.groups[0].rows[0].subagents.map(\.provider) == [nil, "openai"])
}

@Test func theFramesBeforeTheFirstRebuildAndWithoutReadingsDecode() throws {
    #expect(try PanelEvent.decode(snapshot(#"{"groups":[]}"#)) == .snapshot(PanelFrame(groups: [])))
    #expect(try PanelEvent.decode(snapshot(#"{"groups":[],"codex":null,"terminal_background":null}"#))
            == .snapshot(PanelFrame(groups: [])))
}

/// The second frame tests/test_rebuild.py keeps equal to what a rebuild sends: why a command waits, a turn that failed
/// over a failed Codex job, a project's commands, a session to resume and the windows iTerm2 closed.
@Test func theFrameOfRestingCardsARebuildSendsDecodes() throws {
    let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/daemon-frame-resting.json")
    let json = try JSONSerialization.jsonObject(with: Data(contentsOf: fixture))
    let line = String(decoding: try JSONSerialization.data(withJSONObject: json), as: UTF8.self)
    guard case let .snapshot(frame) = try PanelEvent.decode(snapshot(line)) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.unreadableSections == [])
    let offer = "eebbc83bce48aae2b3c6092964824f76416adf57d92c41f322c11535ee792209"
    #expect(frame.closedWindows == PanelClosedWindows(windows: 2, panes: 6, offer: try #require(PanelWindowOfferID(offer))))
    #expect(frame.groups.map(\.unreadable) == [[]])
    #expect(frame.groups.first?.rows == [
        PanelRow(sessionID: "s9", depth: 0, label: "web-shop", state: .blocked, task: nil, model: nil, context: nil,
                 branch: nil, provider: nil,
                 question: .gate(tool: "Bash", summary: "npm run migrate -- --env staging --to 20261228_add_cache_size --verbose",
                                 id: "gate-1", reason: "Apply the new column to the staging database before the tests run"),
                 linkRefusal: "linking is off in Settings", path: "/Users/x/web-shop", blockedSince: 1789479760, isLifted: true),
        PanelRow(sessionID: "s-cache", depth: 0, label: "cache", state: .idle, task: nil, model: "Fable 5.1", context: 40,
                 branch: "feat/cache", provider: nil,
                 subagents: [PanelSubagent(name: nil, type: "review", model: nil, since: 1789479400, ended: 1789479580,
                                           provider: "codex", phase: "failed")],
                 linkRefusal: "linking is off in Settings", path: "/Users/x/cache", stopError: "overloaded_error",
                 commands: [PanelCommand(name: "test", description: "Runs the unit tests."),
                            PanelCommand(name: "deploy-staging", description: "Deploys the branch to staging"),
                            PanelCommand(name: "lint", description: nil),
                            PanelCommand(name: "seed", description: "Fills the database")],
                 contextReadable: true, facts: PanelSessionFacts(idleSince: 1789479600)),
        PanelRow(sessionID: "s-old", depth: 0, label: "old-api", state: .exited, task: nil, model: nil, context: nil,
                 branch: nil, provider: nil, linkRefusal: "linking is off in Settings", path: "/Users/x/old-api",
                 resumable: true),
    ])
}

/// The frame tests/test_rebuild.py keeps equal to what a rebuild sends: a Claude at a gate with a running and a
/// finished subagent; a Claude asking a question, whose task note has no title, with a working teammate under it; a
/// Codex that finished while you looked away, with its task, model, context and branch; a shell; accounts as
/// accounts.meters_snapshot shapes them (one without a 5-hour window, one logged out whose reading failed); Codex's
/// windows and its reserve as codex.limits_from_lines reads a rollout; and the terminal's background. A change on
/// either side breaks one.
@Test func theFrameARebuildSendsDecodes() throws {
    let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/daemon-frame.json")
    let json = try JSONSerialization.jsonObject(with: Data(contentsOf: fixture))
    let line = String(decoding: try JSONSerialization.data(withJSONObject: json), as: UTF8.self)
    guard case let .snapshot(frame) = try PanelEvent.decode(snapshot(line)) else {
        Issue.record("not a snapshot")
        return
    }
    #expect(frame.groups.map(\.name) == ["AGENTS", "SESSIONS"])
    #expect(frame.groups.flatMap(\.unreadable) == [])
    #expect(frame.unreadableSections == [])
    #expect(frame.groups[0].rows == [
        PanelRow(sessionID: "s9", depth: 0, label: "web-shop", state: .blocked, task: nil, model: nil, context: nil,
                 branch: nil, provider: nil, question: .gate(tool: "Bash", summary: "npm run migrate", id: "gate-1"),
                 subagents: [PanelSubagent(name: "explorer", type: "Explore", model: "Opus 5", since: 1789480000,
                                           ended: nil),
                             PanelSubagent(name: "indexer", type: "Explore", model: "Opus 5", since: 1789479000,
                                           ended: 1789480500)],
                 linkRefusal: "linking is off in Settings", path: "/Users/x/web-shop", blockedSince: 1789480900,
                 isLifted: true),
        // A task note with no title: the row is still read, and stays a card that waits on you.
        PanelRow(sessionID: "s-ask", depth: 0, label: "atlas", state: .blocked,
                 task: PanelTask(title: nil, activity: nil, percent: nil, done: false, reportedAt: nil),
                 model: "Fable 5.1", context: nil, branch: nil, provider: nil,
                 question: .choice(question: "Redis or SQLite?", options: ["Redis", "SQLite"], more: 0, header: "Store"),
                 linkRefusal: "linking is off in Settings", path: "/Users/x/atlas", blockedSince: 1789480800,
                 facts: PanelSessionFacts(agents: 2), isLifted: true),
        PanelRow(sessionID: "s-mate", depth: 1, label: "atlas-tests", state: .working, task: nil, model: "Opus 5",
                 context: nil, branch: nil, provider: nil, workingSince: 1789479700,
                 linkRefusal: "linking is off in Settings", path: "/Users/x/atlas"),
        PanelRow(sessionID: "s-luna", depth: 0, label: "cache", state: .idle,
                 task: PanelTask(title: "Add cache eviction", activity: "Complete", percent: 100, done: true,
                                 reportedAt: 1789479600),
                 model: "gpt-5.6-luna", context: 40, branch: "feat/cache", provider: "openai", unseen: true,
                 linkRefusal: "linking is off in Settings", path: "/Users/x/cache", facts: PanelSessionFacts(idleSince: 1789479600),
                 isLifted: true),
    ])
    #expect(frame.groups[1].rows == [PanelRow(sessionID: "s-zsh", depth: 0, label: "/Users/x/notes", state: nil,
                                              task: nil, model: nil, context: nil, branch: "main", provider: nil,
                                              linkRefusal: "linking is off in Settings", path: "/Users/x/notes")])
    let buckets = PanelBuckets(frame, now: 1789480950)
    #expect(buckets.sections.map { $0.cards.map(\.id) } == [["s-ask", "s9"], ["s-luna"], ["s-zsh"]])
    #expect(buckets.card("s-ask")?.teammates.map(\.sessionID) == ["s-mate"])
    #expect(frame.cardSettings == .panelDefaults)
    #expect(frame.terminalBackground == "#1e1e2e")
    #expect(frame.accounts == [
        PanelAccount(id: "acct-1", alias: "work", name: "work", active: true,
                     fiveHour: PanelWindow(label: "5-hour", used: 91, resetsAt: 1789482280, paceExpected: nil),
                     sevenDay: PanelWindow(label: "Weekly", used: 64, resetsAt: 1789739200,
                                           paceExpected: 57.12632275132275),
                     models: [PanelWindow(label: "Fable", used: 72, resetsAt: 1789739200, paceExpected: 57.12632275132275)],
                     outcome: "ok", fetchedAt: 1789479900),
        PanelAccount(id: "acct-2", alias: "spare", name: "spare", active: false, fiveHour: nil,
                     sevenDay: PanelWindow(label: "Weekly", used: 34, resetsAt: nil, paceExpected: nil), models: [],
                     outcome: "ok", fetchedAt: 1789479000),
        PanelAccount(id: "acct-3", alias: "old", name: "old", active: false, fiveHour: nil, sevenDay: nil, models: [],
                     needsLogin: true, outcome: "failed", fetchedAt: nil),
    ])
    // A rebuild with the statusline bridge missing offers it; no release, hand-over or pair is in this frame.
    #expect(frame.offersStatusline)
    #expect(frame.settingsRev == 0)
    #expect(frame.repository == "https://github.com/example/agents-sidebar")
    #expect(frame.update == nil)
    #expect(frame.tabStatus == nil)
    #expect(frame.pairs == [])
    #expect(frame.codex == PanelCodex(windows: [
        PanelWindow(label: "5-hour", used: 12, resetsAt: 1789500000, paceExpected: nil),
        PanelWindow(label: "Weekly", used: 40, resetsAt: 1789843280, paceExpected: 38.91418650793651)],
        reserve: PanelWindow(label: "Luna Reserve", used: 20, resetsAt: 1789900000, paceExpected: 29.538690476190478)))
}

@Test(arguments: [
    ("event: message\npayload: {}\n\n", PanelEventRefusal.unexpectedLine(number: 2, text: "payload: {}")),
    ("event: message\n\n", .unexpectedLine(number: 2, text: "")),
])
func invalidEventLinesNameTheLine(text: String, error: PanelEventRefusal) {
    #expect(throws: error) { try PanelEvent.decode(text) }
}

@Test func explicitMessageEventDecodesASnapshot() throws {
    let text = "event: message\n" + snapshot(#"{"groups":[{"name":"AGENTS","rows":[]}]}"#)
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: [])])))
}

@Test func snapshotAcceptsDataBeforeTheEventLine() throws {
    let text = "data: {\"groups\":[{\"name\":\"AGENTS\",\"rows\":[]}]}\nevent: message\n\n"
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [PanelGroup(name: "AGENTS", rows: [])])))
}

@Test func snapshotUsesTheLastEventAndTheLastDataLine() throws {
    let text = "event: heartbeat\ndata: {\"fresh\":false}\nignored: anything\nevent: message\ndata: {\"groups\":[]}\n\n"
    #expect(try PanelEvent.decode(text) == .snapshot(PanelFrame(groups: [])))
}

@Test func malformedJSONKeepsTheExactDataLineAndParserReason() {
    let dataLine = "data: {"
    #expect(throws: PanelEventRefusal.invalidJSON(
        line: 2, text: dataLine, reason: "Unexpected end of file during JSON parse. around line 1, column 0."
    )) {
        try PanelEvent.decode("event: message\n\(dataLine)\n\n")
    }
}

@Test func unknownEventDoesNotDecodeItsPayload() throws {
    #expect(try PanelEvent.decode("event: update\ndata: {\n\n") == .ignored)
}

@Test func nonFiniteDepthIsATypedRefusal() throws {
    let text = snapshot(#"{"groups":[{"name":"AGENTS","rows":[{"session_id":"test-session","depth":-1e400,"label":"alice"}]}]}"#)
    #expect(try unreadable(text) == [PanelUnreadableRow(sessionID: "test-session", label: "alice", position: 0, refusal: .wrongType(
        path: "groups[0].rows[0].depth", expected: "integer", value: "-infinity"))])
}

@Test func wrongFieldTypesKeepThePathAndValue() throws {
    let wrongContext = snapshot(#"{"groups":[{"name":"SESSIONS","rows":[{"session_id":"test-session","depth":0,"label":"example","context":true}]}]}"#)
    #expect(try unreadable(wrongContext) == [PanelUnreadableRow(sessionID: "test-session", label: "example", depth: 0, position: 0, refusal: .wrongType(
        path: "groups[0].rows[0].context", expected: "number", value: "true"))])
    let wrongTask = snapshot(#"{"groups":[{"name":"SESSIONS","rows":[{"session_id":"test-session","depth":0,"label":"example","task":"Review notes"}]}]}"#)
    #expect(try unreadable(wrongTask) == [PanelUnreadableRow(sessionID: "test-session", label: "example", depth: 0, position: 0, refusal: .wrongType(
        path: "groups[0].rows[0].task", expected: "object", value: #""Review notes""#))])
}

@Test func aMissingRequiredKeyIsRefused() throws {
    let text = snapshot(#"{"groups":[{"name":"SESSIONS","rows":[{"session_id":"test-session","depth":0}]}]}"#)
    #expect(try unreadable(text) == [PanelUnreadableRow(sessionID: "test-session", depth: 0, position: 0,
                                                        refusal: .missingField("groups[0].rows[0].label"))])
    #expect(throws: PanelEventRefusal.missingField("groups[0].name")) {
        try PanelEvent.decode(snapshot(#"{"groups":[{"rows":[]}]}"#))
    }
}

@Test func twoCompletedEmptyHandshakesAreNeededEvenAcrossNetworkFailures() {
    var readings = PanelReadings()
    #expect(readings.record(.networkFailure) == .networkFailure)
    #expect(readings.record(.closedAfterHandshake) == .awaitingReply)
    #expect(readings.record(.networkFailure) == .networkFailure)
    #expect(readings.record(.closedAfterHandshake) == .scanAgain(.notPaired))
}

@Test func bytesAndAnAnsweredRequestResetTheCloseCount() {
    var readings = PanelReadings()
    #expect(readings.record(.closedAfterHandshake) == .awaitingReply)
    #expect(readings.record(.responseBytes) == .awaitingReply)
    #expect(readings.record(.closedAfterHandshake) == .awaitingReply)
    #expect(readings.record(.requestAnswered(.paired)) == .paired)
    #expect(readings.record(.closedAfterHandshake) == .awaitingReply)
}

@Test func notPairedAndAdmissionRefusalsHaveDistinctReadings() {
    var readings = PanelReadings()
    #expect(readings.record(.requestAnswered(.notPaired)) == .scanAgain(.notPaired))
    #expect(readings.record(.requestAnswered(.refused(status: 503, reason: "phone access is suspended")))
            == .refused(status: 503, reason: "phone access is suspended"))
    #expect(PanelScanReason.notPaired.message == "This Mac no longer accepts this device.")
}

@Test func aSavedEndpointNeedsEveryScannedAddressThePortAndPin() throws {
    let link = try PairingLink.parse(goodLink).get()
    let saved = try PanelEndpoint(local: "192.0.2.40", hostname: "example.local", tailnet: "100.64.0.1", port: 47801,
                                  macKeySHA256: Data(0..<32))
    #expect(link.panelEndpoint == saved)
    let tailnetOnly = try PanelEndpoint(local: nil, hostname: nil, tailnet: "100.64.0.1", port: 47801,
                                        macKeySHA256: Data(0..<32))
    #expect(tailnetOnly.addresses.candidates == [.tailnet(DottedIPv4(dotted: "100.64.0.1")!)])
    #expect(throws: PanelEndpointError.invalidAddress("example.com")) {
        try PanelEndpoint(local: "example.com", hostname: "example.local", tailnet: nil, port: 47801,
                          macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidAddress("100.64.0")) {
        try PanelEndpoint(local: nil, hostname: nil, tailnet: "100.64.0", port: 47801, macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidHostname("example")) {
        try PanelEndpoint(local: "192.0.2.40", hostname: "example", tailnet: nil, port: 47801,
                          macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidAddresses(.localAndHostnameApart)) {
        try PanelEndpoint(local: "192.0.2.40", hostname: nil, tailnet: "100.64.0.1", port: 47801,
                          macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidAddresses(.noAddress)) {
        try PanelEndpoint(local: nil, hostname: nil, tailnet: nil, port: 47801, macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidPort(1024)) {
        try PanelEndpoint(local: nil, hostname: nil, tailnet: "100.64.0.1", port: 1024, macKeySHA256: Data(0..<32))
    }
    #expect(throws: PanelEndpointError.invalidPinLength(31)) {
        try PanelEndpoint(local: nil, hostname: nil, tailnet: "100.64.0.1", port: 47801, macKeySHA256: Data(0..<31))
    }
}

@Test func theAddressesEventCarriesTheMacsCurrentAddressesAsTheQRNamesThem() throws {
    let every = try PanelEvent.decode(#"event: addresses"# + "\n" + #"data: {"l": "192.0.2.41", "h": "renamed.local", "t": "100.64.0.2"}"# + "\n\n")
    #expect(every == .addresses(try MacAddresses(local: DottedIPv4(dotted: "192.0.2.41"),
                                                 hostname: LocalHostname("renamed.local"),
                                                 tailnet: DottedIPv4(dotted: "100.64.0.2"))))
    let tailnetOnly = try PanelEvent.decode("event: addresses\n" + #"data: {"t": "100.64.0.2"}"#)
    #expect(tailnetOnly == .addresses(try MacAddresses(local: nil, hostname: nil, tailnet: DottedIPv4(dotted: "100.64.0.2"))))
    let moved = try PanelEndpoint(local: "192.0.2.40", hostname: "example.local", tailnet: "100.64.0.1", port: 47801,
                                  macKeySHA256: Data(0..<32))
        .moved(to: try MacAddresses(local: nil, hostname: nil, tailnet: DottedIPv4(dotted: "100.64.0.2")))
    #expect(moved == (try PanelEndpoint(local: nil, hostname: nil, tailnet: "100.64.0.2", port: 47801,
                                        macKeySHA256: Data(0..<32))))
}

@Test(arguments: [
    (#"{"l": "192.0.2.41", "t": "100.64.0.2"}"#, "its local address and hostname come apart"),
    (#"{}"#, "it names no address"),
    (#"{"t": "100.64.0"}"#, "t is not an IPv4 address"),
    (#"{"l": "192.0.2.41", "h": "renamed.example"}"#, "h is not a .local hostname"),
    (#"{"t": 5}"#, "t is not text"),
    (#"{"t": "100.64.0.2", "k": "x"}"#, #"it carries the unknown field "k""#),
    // A key the Mac sends is echoed at most 80 bytes long, as a frame's values are.
    (#"{"t": "100.64.0.2", "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx": 1}"#, #"it carries the unknown field "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"…"#),
    (#"["100.64.0.2"]"#, "it is not a JSON object"),
    (#"{"t": "#, "it is not a JSON object"),
    // A key twice would let one value hide behind another, whichever the parser keeps.
    (#"{"t": "100.64.0.2", "t": "100.64.0.3"}"#, #"it carries "t" twice"#),
    (#"{"t": "100.64.0.2", "\u0074": "100.64.0.3"}"#, #"it carries "t" twice"#),
    (#"{"l": "192.0.2.41", "h": "renamed.local", "l": 5}"#, #"it carries "l" twice"#),
    // A quote followed by a combining mark is still a quote to JSON: the scan reads bytes, not characters.
    ("{\"t\": \"\u{301}{\u{600}\", \"t\": \"100.64.0.3\"}", #"it carries "t" twice"#),
    (#"{"xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx": 1, "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx": 2}"#, #"it carries "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"… twice"#),
    // Addresses no Mac listens on, which a phone would dial in place of its saved ones.
    (#"{"t": "0.0.0.0"}"#, "t is not an address the Mac can listen on"),
    (#"{"l": "255.255.255.255", "h": "renamed.local"}"#, "l is not an address the Mac can listen on"),
    (#"{"t": "224.0.0.1"}"#, "t is not an address the Mac can listen on"),
])
func anAddressesEventTheAppCannotReadKeepsTheSavedAddressesAndSaysWhy(data: String, reason: String) throws {
    #expect(try PanelEvent.decode("event: addresses\ndata: " + data)
            == .unreadableAddresses("The Mac's current addresses could not be read, so the saved ones stay: \(reason)."))
}

@Test func anAddressesEventWithTwoDataLinesIsUnreadableWhicheverComesLast() throws {
    let two = "event: addresses\n" + #"data: {"t": "100.64.0.2"}"# + "\n" + #"data: {"t": "100.64.0.3"}"# + "\n\n"
    #expect(try PanelEvent.decode(two) == .unreadableAddresses(
        "The Mac's current addresses could not be read, so the saved ones stay: it carries more than one data line."))
}
