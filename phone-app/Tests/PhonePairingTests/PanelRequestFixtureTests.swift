// ABOUTME: Writes or compares the panel requests the daemon test reads, one file per request the page sends, and the
// ABOUTME: settings a device may save; and reads the daemon's answers and refusals that test writes, as this app reads them.
import Foundation
import Testing
@testable import PhonePairing

private let windowOffer = PanelWindowOfferID(String(repeating: "a", count: 64))!

/// The bytes this app sends for each request. tests/test_phone_panel_requests.py checks each against the page's own code
/// for it (its target, its keys, the values the page writes itself, the keys an answer types), admits and routes it
/// through the daemon, and writes the daemon's answer, which eachAnswerTheDaemonGivesReadsAsTheAppExpectsIt reads.
private let fixtures: [(String, Sent)] = {
    let mac = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
    func bytes<Answer>(_ request: PanelRequest<Answer>) -> Sent {
        Sent(bytes: request.bytes(to: mac, port: 49152),
             route: "\(request.method) \(request.path.prefix { $0 != "?" })", replyLimit: request.replyLimit)
    }
    let listener = PanelListener(pid: 4242, port: 5173, startedAt: 1789646400)!
    let session = PanelSessionID("w0t0p0:SESSION")!
    return [
        ("action-focus", bytes(.focus(session))),
        ("action-close", bytes(.close(session))),
        ("action-resume", bytes(.resume(session))),
        ("action-send", bytes(.send(session, keys: "\n"))),
        ("action-stash", bytes(.stash(session))),
        ("action-prompt", bytes(.prompt(session, text: PanelPrompt("/compact\n")!))),
        ("action-answer-pick", bytes(.answer(session, pick: PanelOption(2)!, question: "Which one?", step: .lone))),
        ("action-answer-set-step", bytes(.answer(session, pick: PanelOption(1)!, question: "Which one?", step: .question(0)))),
        ("action-answer-ticks", bytes(.answer(session, ticks: PanelTicks([3, 1])!, question: "Which one?", step: .question(1)))),
        ("action-answer-submit", bytes(.submit(session, question: "Which one?"))),
        ("action-answer-gate", bytes(.answer(session, gate: .yes, id: "toolu_01"))),
        ("taskmaster-week", bytes(.taskmasterWeek)),
        ("taskmaster-leave", bytes(.leaveQuestions(of: session, true))),
        ("taskmaster-go-back", bytes(.goBack(session, on: "one"))),
        ("settings-read", bytes(.settings)),
        ("settings-save-one", bytes(.save(PanelSettingsChange([.toggle(.sound, false)])!))),
        ("settings-save-hand-order", bytes(.save(PanelSettingsChange([.order(.hand), .names(.handOrder, ["api", "web"])])!))),
        ("settings-save-every-key", bytes(.save(PanelSettingsChange(everySetting)!))),
        ("accounts-add", bytes(.addAccount)),
        ("accounts-switch", bytes(.switchAccount("acct-2"))),
        ("accounts-rename", bytes(.renameAccount("acct-2", alias: "work"))),
        ("accounts-read", bytes(.readAccounts)),
        ("update", bytes(.update)),
        ("statusline", bytes(.installStatusline)),
        ("tab-status", bytes(.handOverTabStatus)),
        ("context", bytes(.context(session))),
        ("past", bytes(.past)),
        ("activity", bytes(.activity)),
        ("reopen-cs", bytes(.reopen(pastRows[0]))),
        ("reopen-claude", bytes(.reopen(pastRows[1]))),
        ("stop-port", bytes(.stopPort(listener))),
        ("open-port", bytes(.openPort(listener))),
        ("link", bytes(.link(from: session, to: PanelSessionID("w0t1p0:OTHER")!))),
        ("untie", bytes(.untie(pane: "w0t0p0:SESSION"))),
        ("review", bytes(.review(pane: "w0t0p0:SESSION"))),
        ("github", bytes(.github(.releases))),
        ("restore-windows", bytes(.restoreWindows(offer: windowOffer))),
        ("dismiss-windows", bytes(.dismissWindows(offer: windowOffer))),
        ("rebuild", bytes(.rebuild)),
        ("page-error", bytes(.pageError("TypeError: x is undefined\npaint@panel"))),
    ]
}()

/// A request's bytes, its method and path without the query, and how long its reply may take.
private struct Sent {
    let bytes: Data
    let route: String
    let replyLimit: Duration
}

/// The History rows tests/test_phone_panel_requests.py has the daemon read, which the reopen fixtures name.
private let pastRows = [
    PanelPastRow(kind: .cs, name: "project", path: "/tmp/project", title: nil, at: 1789646400),
    PanelPastRow(kind: .claude(conversation: "0c4d1e2f-0000-4000-8000-000000000001"), name: "project",
                 path: "/tmp/work/project", title: "Fix the build", at: 1789640000),
]

/// One of every setting a device may save, each at a value other than the Mac's default, so a key the daemon does
/// not keep leaves the saved sheet different.
private let everySetting: [PanelSetting] = {
    let offByDefault: Set<PanelToggle> = [.focusBlocked, .autoSwitch, .expandShells, .limitsFolded, .activityCache,
                                          .links, .commitHeatmap, .codexMemoryNote, .taskmaster]
    let wholeNumbers: [PanelWholeNumber: Int] = [.contextThreshold: 55, .cpuThreshold: 250,
                                               .taskmasterSureness: 83, .taskmasterWait: 12]
    let numbers: [PanelNumber: Double] = [.volume: 0.7, .memoryThreshold: 4.5, .diskThreshold: 8,
                                          .lowDiskThreshold: 60, .uiScale: 1.3]
    let lists: [PanelNameList: [String]] = [.handOrder: ["api", "web"], .sheetFolds: ["limits"]]
    return PanelToggle.allCases.map { .toggle($0, offByDefault.contains($0)) }
        + PanelWholeNumber.allCases.map { .wholeNumber($0, wholeNumbers[$0]!) }
        + PanelNumber.allCases.map { .number($0, numbers[$0]!) }
        + PanelNameList.allCases.map { .names($0, lists[$0]!) }
        + [.order(.attention), .providerMark(.corner), .shellFont(.mono), .cardStyle(.air), .cardAnatomy(.name),
           .historyTab(.activity), .projectCommands(.menu), .taskmasterModel(.haiku),
           .taskmasterPrompt("Prefer the smaller change.\nYou may push “feature” branches.")]
}()

/// The settings a device may save, by kind, with each number's range, each choice's values and how long each text may be.
private func settingsSchema() throws -> Data {
    let schema: [String: Any] = [
        "toggles": PanelToggle.allCases.map(\.rawValue),
        "whole_numbers": Dictionary(uniqueKeysWithValues: PanelWholeNumber.allCases.map {
            ($0.rawValue, [$0.range.lowerBound, $0.range.upperBound])
        }),
        "numbers": Dictionary(uniqueKeysWithValues: PanelNumber.allCases.map {
            ($0.rawValue, [$0.range.lowerBound, $0.range.upperBound])
        }),
        "name_lists": PanelNameList.allCases.map(\.rawValue),
        "choices": [
            "order": PanelOrder.allCases.map(\.rawValue),
            "provider_mark": PanelProviderMarkStyle.allCases.map(\.rawValue),
            "shell_font": PanelShellFont.allCases.map(\.rawValue),
            "card_style": PanelCardStyle.allCases.map(\.rawValue),
            "card_anatomy": PanelCardAnatomy.allCases.map(\.rawValue),
            "history_tab": PanelHistoryTab.allCases.map(\.rawValue),
            "taskmaster_model": PanelTaskmasterModel.allCases.map(\.rawValue),
            "project_commands": PanelProjectCommandsPlace.allCases.map(\.rawValue),
        ],
        "texts": [PanelSetting.taskmasterPromptKey: PanelExtraPrompt.longest],
    ]
    return try JSONSerialization.data(withJSONObject: schema, options: [.sortedKeys, .prettyPrinted]) + Data("\n".utf8)
}

private let fixtureFolder = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
    .appendingPathComponent("Fixtures")
private let writing = ProcessInfo.processInfo.environment["WRITE_PANEL_REQUESTS"] == "1"

@Test func everySettingADeviceMaySaveIsSavedOnceInTheEveryKeyFixture() {
    let keys = everySetting.map(\.key)
    #expect(Set(keys).count == keys.count)
    #expect(keys.count == PanelToggle.allCases.count + PanelWholeNumber.allCases.count + PanelNumber.allCases.count
        + PanelNameList.allCases.count + 9)
}

@Test func thePanelRequestFixturesAreTheBytesThisDeviceSends() throws {
    let folder = fixtureFolder.appendingPathComponent("panel-requests")
    if writing {
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for file in try FileManager.default.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil)
            where file.pathExtension == "http" {
            try FileManager.default.removeItem(at: file)
        }
    }
    for (name, sent) in fixtures {
        let file = folder.appendingPathComponent("\(name).http")
        if writing { try sent.bytes.write(to: file) }
        #expect(try Data(contentsOf: file) == sent.bytes, "\(name).http differs from what the app sends")
    }
    let written = try FileManager.default.contentsOfDirectory(atPath: folder.path).sorted()
    #expect(written == (fixtures.map { "\($0.0).http" } + ["photo"]).sorted())
}

@Test func theSettingsSchemaFixtureIsTheSettingsThisDeviceMaySave() throws {
    let file = fixtureFolder.appendingPathComponent("panel-settings.json")
    let schema = try settingsSchema()
    if writing { try schema.write(to: file) }
    #expect(try Data(contentsOf: file) == schema)
}

/// A request to a route the daemon answers from a worker thread waits at least the worker limit, one it answers on its
/// loop the loop's, and an update outwaits the gateway's bound on a forwarded request, so the app reads the gateway's
/// 504; tests/test_phone_panel_requests.py writes the routes and the bound from the daemon and the gateway.
@Test func eachRequestWaitsAsTheMacAnswersItsRouteAndAnUpdateOutwaitsTheGateway() throws {
    let file = fixtureFolder.appendingPathComponent("panel-reply-limits.json")
    let limits = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [String: Any])
    let forward = try #require(limits["forward_seconds"] as? Int)
    let workerRoutes = Set(try #require(limits["worker_routes"] as? [[String]]).map { $0.joined(separator: " ") })
    for (name, sent) in fixtures {
        if workerRoutes.contains(sent.route) {
            #expect(sent.replyLimit >= PanelReplyLimit.inAWorker, "\(name) waits \(sent.replyLimit)")
        } else {
            #expect(sent.replyLimit == PanelReplyLimit.onTheLoop, "\(name) waits \(sent.replyLimit)")
        }
    }
    #expect(workerRoutes.isSubset(of: fixtures.map(\.1.route)))
    #expect(PanelRequest.update.replyLimit > .seconds(forward))
}

/// The daemon's answer to each fixture's request, as tests/test_phone_panel_requests.py has its routes give it and
/// the gateway relay it.
private func answer(_ name: String) throws -> HTTPReply {
    try HTTPReply.parse(Data(contentsOf: fixtureFolder.appendingPathComponent("panel-answers/\(name).http")))
}

private func expectAnswer<Answer: Equatable>(_ name: String, _ request: PanelRequest<Answer>, _ expected: Answer,
                                             sourceLocation: SourceLocation = #_sourceLocation) throws {
    #expect(request.read(try answer(name)) == .answered(expected), "\(name)", sourceLocation: sourceLocation)
}

/// The keys of a settings answer read whole, nil for one not answered or with a key unread.
private func settingKeys(_ result: PanelResult<PanelSettings>) -> Set<String>? {
    guard case let .answered(settings) = result, settings.unread.isEmpty else { return nil }
    return Set(settings.values.keys)
}

@Test func stashAnswersKeepTheMacsWords() throws {
    let request = PanelRequest.stash(PanelSessionID("s")!)
    try expectAnswer("action-stash", request, PanelDone())
    for (code, words) in [
        ("nothing_to_stash", "no unsent text or photos confirmed in the prompt"),
        ("stash_held", "your earlier stash comes back after your next message"),
        ("not_claude", "only Claude Code can stash a draft"),
    ] {
        let reply = try answer("stash/\(code)")
        #expect(request.read(reply) == .refused(.declined(words)))
    }
}

@Test func eachAnswerTheDaemonGivesReadsAsTheAppExpectsIt() throws {
    let done = PanelDone()
    for name in ["action-focus", "action-close", "action-resume", "action-send", "action-prompt", "action-answer-pick",
                 "action-answer-set-step", "action-answer-ticks", "action-answer-submit", "action-answer-gate",
                 "update", "statusline", "rebuild", "reopen-cs", "reopen-claude", "stop-port", "open-port", "untie",
                 "review", "github", "page-error"] {
        try expectAnswer(name, PanelRequest.focus(PanelSessionID("s")!), done)
    }
    for name in ["accounts-add", "accounts-switch", "accounts-rename"] {
        try expectAnswer(name, PanelRequest.readAccounts, PanelAccountChange(id: "acct-2", name: "work"))
    }
    try expectAnswer("accounts-read", PanelRequest.readAccounts, PanelAccountChange(id: nil, name: "accounts"))
    try expectAnswer("dismiss-windows", PanelRequest.dismissWindows(offer: windowOffer), done)
    try expectAnswer("restore-windows", PanelRequest.restoreWindows(offer: windowOffer), PanelWindowRestore(
        windows: 1, panes: 3, resumed: 1,
        shells: [.init(path: "/tmp/project", reason: "typing refused"),
                 .init(path: nil, reason: "no shell prompt after 10 s")],
        stopped: "phone access changed"))
    try expectAnswer("tab-status", PanelRequest.handOverTabStatus, PanelHandOver(removed: 3))
    try expectAnswer("link", PanelRequest.link(from: PanelSessionID("a")!, to: PanelSessionID("b")!), .partnership)
    try expectAnswer("context", PanelRequest.context(PanelSessionID("s")!), PanelContextRead(json: Data(#"{"rows":[]}"#.utf8)))
    let session = PanelSessionID("w0t0p0:SESSION")!
    try expectAnswer("taskmaster-leave", PanelRequest.leaveQuestions(of: session, true), done)
    try expectAnswer("taskmaster-go-back", PanelRequest.goBack(session, on: "one"), done)
    let chosen = PanelTaskmasterWeek.Question(question: "Which approach?", option: "Small", sure: 86, reason: "It fits.")
    let allowed = PanelTaskmasterWeek.Question(question: "Which approach?", option: "Small", sure: 86, reason: "It fits.",
                                               rule: "You may push feature branches.")
    let week = PanelTaskmasterWeek(days: 7, unread: 1, sessions: [
        .init(folder: "/tmp/project", pane: session, decisions: [
            .init(id: "one", at: 1789646399.5, outcome: .answered, code: nil, reason: nil, pane: session,
                  questions: [allowed]),
            .init(id: "two", at: 1789646398.5, outcome: .left, code: "word", reason: "Owner only.", pane: nil,
                  questions: [.init(question: "Share it?", option: "Push", sure: nil, reason: nil)]),
            .init(id: "three", at: 1789646397.5, outcome: .left, code: "set", reason: "Several questions.", pane: nil,
                  questions: [.init(question: "Which file?", option: nil, sure: nil, reason: nil),
                              .init(question: "Which folder?", option: nil, sure: nil, reason: nil)]),
            .init(id: "four", at: 1789646396.5, outcome: .typing, code: nil, reason: nil, pane: nil,
                  questions: [chosen]),
        ]),
        .init(folder: nil, pane: nil, decisions: [
            .init(id: "five", at: 1789646395.5, outcome: .left, code: "gone", reason: "Session closed.", pane: nil,
                  questions: [.init(question: "Where?", option: nil, sure: nil, reason: nil)]),
        ]),
    ])
    try expectAnswer("taskmaster-week", PanelRequest.taskmasterWeek, week)
    try expectAnswer("past", PanelRequest.past, PanelPastReading(rows: pastRows))
    let report = PanelRequest.activity.read(try answer("activity"))
    guard case let .answered(read) = report else { Issue.record("activity reads as \(report)"); return }
    let fields = try #require(try JSONSerialization.jsonObject(with: read.json) as? [String: Any])
    #expect(fields.keys.sorted() == activityKeys)
    let allKeys = Set(PanelToggle.allCases.map(\.rawValue) + PanelWholeNumber.allCases.map(\.rawValue)
        + PanelNumber.allCases.map(\.rawValue) + PanelNameList.allCases.map(\.rawValue)
        + ["order", "provider_mark", "shell_font", "card_style", "card_anatomy", "history_tab", "project_commands",
           "taskmaster_model", "taskmaster_prompt"])
    #expect(settingKeys(PanelRequest.settings.read(try answer("settings-read"))) == allKeys)
    let one = PanelRequest.settings.read(try answer("settings-save-one"))
    #expect(settingKeys(one) == allKeys)
    if case let .answered(settings) = one { #expect(settings.values["sound"] == .toggle(.sound, false)) }
    let handOrder = PanelRequest.settings.read(try answer("settings-save-hand-order"))
    if case let .answered(settings) = handOrder {
        #expect([settings.values["order"], settings.values["hand_order"]] == [.order(.hand), .names(.handOrder, ["api", "web"])])
    } else {
        Issue.record("settings-save-hand-order reads as \(handOrder)")
    }
    #expect(PanelRequest.settings.read(try answer("settings-save-every-key"))
        == .answered(PanelSettings(values: Dictionary(uniqueKeysWithValues: everySetting.map { ($0.key, $0) }), unread: [])))
}

/// The keys of an activity report (activity.report), which the activity view decodes.
private let activityKeys = ["commit_problems", "commits", "conversations", "days", "generated_at", "projects", "unread"]

/// How each refusal a request of this app can meet reads, by status and reason.
private let refusalReadings: [String: PanelResult<PanelDone>] = [
    "400 malformed body": .refused(.invalid("malformed body")),
    "400 malformed content length": .refused(.malformedContentLength),
    "400 malformed target": .refused(.invalid("malformed target")),
    "403 not paired": .refused(.notPaired),
    "403 pairing is managed on the Mac": .refused(.managedOnMac),
    "404 not found": .refused(.notFound),
    "413 body too large": .refused(.bodyTooLarge),
    "415 expected application/json": .refused(.expectedJSON),
    "503 phone access changed": .refused(.accessChanged),
    "503 phone access is suspended": .refused(.suspended),
    "503 too many requests from this phone": .refused(.tooManyRequests),
    "503 the panel is not running": .notSent("The Mac's panel is not running."),
    "503 the panel stopped answering": .noAnswer("The Mac's panel stopped answering before it replied."),
    "504 the panel did not answer": .noAnswer("The Mac's panel did not answer in time."),
]

@Test func eachRefusalTheGatewayAndTheDaemonGiveReadsAsItsOwn() throws {
    let file = fixtureFolder.appendingPathComponent("panel-refusals.json")
    let refusals = try #require(try JSONSerialization.jsonObject(with: Data(contentsOf: file)) as? [[Any]])
    var named: Set<String> = []
    for refusal in refusals {
        let (status, reason) = (try #require(refusal[0] as? Int), try #require(refusal[1] as? String))
        let key = "\(status) \(reason)"
        named.insert(key)
        let body = try JSONSerialization.data(withJSONObject: ["error": reason])
        let head = "HTTP/1.1 \(status) X\r\nContent-Type: application/json\r\nContent-Length: \(body.count)\r\n"
            + "Connection: close\r\n\r\n"
        #expect(PanelRequest.focus(PanelSessionID("s")!).read(try HTTPReply.parse(Data(head.utf8) + body))
            == refusalReadings[key], "\(key)")
    }
    #expect(named == Set(refusalReadings.keys))
}
