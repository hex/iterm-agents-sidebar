// ABOUTME: Checks the panel requests a paired device sends: each body as the page's JSON.stringify writes it, the request
// ABOUTME: bytes, and how each answer, refusal and failure reads; and writes or compares the fixtures the daemon test reads.
import Foundation
import Testing
@testable import PhonePairing

private let candidate = MacCandidate.local(DottedIPv4(dotted: "192.0.2.40")!)
private let s = PanelSessionID("s")!
private let a = PanelSessionID("a")!
private let b = PanelSessionID("b")!
private let abc = PanelSessionID("w0t1p0:ABC")!

/// A save of these settings, which a test names at least one of, each once.
private func save(_ settings: [PanelSetting]) -> PanelRequest<PanelSettings> {
    .save(PanelSettingsChange(settings)!)
}

private func body<Answer>(_ request: PanelRequest<Answer>) -> String {
    String(decoding: request.body, as: UTF8.self)
}

/// The Mac's whole settings answer as the daemon gives it (panel-answers/settings-read.http), with `changes` made: a
/// key set to nil is taken out.
private func sheet(_ changes: [String: Any?]) throws -> String {
    let file = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
        .appendingPathComponent("Fixtures/panel-answers/settings-read.http")
    var fields = try #require(try JSONSerialization.jsonObject(with: HTTPReply.parse(Data(contentsOf: file)).body)
        as? [String: Any])
    for (key, value) in changes { fields[key] = value }
    return String(decoding: try JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys]), as: UTF8.self)
}

@Test(arguments: ["continue\n", "/compact\n"])
func aHeldReplyOrCommandOffersStashForItsSession(text: String) throws {
    let request = PanelRequest.prompt(s, text: try #require(PanelPrompt(text)))
    let held = request.read(try reply(409, #"{"error":"unsent text","code":"draft","typed":0}"#))
    #expect(held == .refused(.draft("unsent text")))
    #expect(request.stashTarget(for: held) == s)
    let waiting = request.read(try reply(409, #"{"error":"it is waiting on you"}"#))
    #expect(request.stashTarget(for: waiting) == nil)
}

@Test func onlyADraftHeldAnswerOffersStash() throws {
    let request = PanelRequest.answer(s, gate: .yes, id: "tool-1")
    let words = "Claude Code holds this until its prompt's unsent text is sent, cleared or stashed (Ctrl+S)"
    let body = #"{"error":"\#(words)","code":"draft","typed":0}"#
    let held = request.read(try reply(409, body))
    #expect(held == .refused(.draft(words)))
    #expect(request.stashTarget(for: held) == s)
    let other = request.read(try reply(409, body.replacingOccurrences(of: "draft", with: "no_question")))
    #expect(other == .refused(.declined(words)))
    #expect(request.stashTarget(for: other) == nil)
    #expect(request.read(try reply(500, body)) == .refused(.failed(words)))
    #expect(request.stashTarget(for: .answered(PanelDone())) == nil)
}

@Test func heldKeysOfferStashForTheirSession() throws {
    let request = PanelRequest.send(s, keys: "1")
    let held = request.read(try reply(409, #"{"error":"unsent text","code":"draft","typed":0}"#))
    #expect(request.stashTarget(for: held) == s)
}

private func reply(_ status: Int, _ json: String, type: String = "application/json") throws -> HTTPReply {
    let bytes = Data(json.utf8)
    let head = "HTTP/1.1 \(status) OK\r\nContent-Type: \(type)\r\nContent-Length: \(bytes.count)\r\n"
        + "Cache-Control: no-store\r\nConnection: close\r\n\r\n"
    return try HTTPReply.parse(Data(head.utf8) + bytes)
}

@Test func anActionWithoutTextLeavesTheFieldOutAsThePageDoes() {
    #expect(body(.focus(abc)) == #"{"session_id":"w0t1p0:ABC","verb":"focus"}"#)
    #expect(body(.close(abc)) == #"{"session_id":"w0t1p0:ABC","verb":"close"}"#)
    #expect(body(.resume(abc)) == #"{"session_id":"w0t1p0:ABC","verb":"resume"}"#)
}

@Test func keysAndPromptsCarryTheirText() {
    #expect(body(.send(s, keys: "\n")) == #"{"session_id":"s","text":"\n","verb":"send"}"#)
    #expect(body(.prompt(s, text: PanelPrompt("/compact\n")!)) == #"{"session_id":"s","text":"/compact\n","verb":"prompt"}"#)
}

@Test func noRequestTheMacRefusesOrTakesAsANoOpCanBeBuilt() {
    // The Mac refuses an empty session id, an empty prompt and a listener with a pid of 1 or less or a port outside 1
    // to 65535 (400), and takes any other text, spaces alone included. An option below 1 or no ticks types nothing,
    // and a save of nothing saves nothing (200); a save naming a key twice has no JSON body that says both.
    #expect(PanelSessionID("") == nil)
    #expect(PanelSessionID(" ")?.text == " ")
    #expect(PanelPrompt("") == nil)
    #expect(PanelPrompt(" ")?.text == " ")
    #expect([PanelOption(0), PanelOption(-1)] == [nil, nil])
    #expect(PanelOption(1)?.number == 1)
    #expect([PanelTicks([]), PanelTicks([0, 2])] == [nil, nil])
    #expect(PanelTicks([3, 1])?.numbers == [1, 3])
    #expect(PanelSettingsChange([]) == nil)
    #expect(PanelSettingsChange([.toggle(.sound, true), .toggle(.sound, false)]) == nil)
    #expect(PanelSettingsChange([.toggle(.sound, true), .toggle(.soundDone, false)])?.settings
        == [.toggle(.sound, true), .toggle(.soundDone, false)])
    #expect([PanelListener(pid: 1, port: 80, startedAt: 1), PanelListener(pid: 0, port: 80, startedAt: 1),
             PanelListener(pid: 2, port: 0, startedAt: 1), PanelListener(pid: 2, port: 65536, startedAt: 1)]
        == [nil, nil, nil, nil])
    #expect([PanelListener(pid: 2, port: 1, startedAt: 0)?.port, PanelListener(pid: 2, port: 65535, startedAt: 0)?.port]
        == [1, 65535])
}

@Test func anAnswersTextIsTheJSONThePageWritesForIt() {
    // The page writes {pick, question, step} and {gate, id}: sorted keys are the same order.
    #expect(body(.answer(s, pick: PanelOption(2)!, question: "Which?", step: .lone))
        == #"{"session_id":"s","text":"{\"pick\":2,\"question\":\"Which?\"}","verb":"answer"}"#)
    #expect(body(.answer(s, pick: PanelOption(1)!, question: "A/B?", step: .question(0)))
        == #"{"session_id":"s","text":"{\"pick\":1,\"question\":\"A/B?\",\"step\":0}","verb":"answer"}"#)
    #expect(body(.answer(s, ticks: PanelTicks([3, 1])!, question: "Which?", step: .question(1)))
        == #"{"session_id":"s","text":"{\"pick\":[1,3],\"question\":\"Which?\",\"step\":1}","verb":"answer"}"#)
    #expect(body(.answer(s, ticks: PanelTicks([2])!, question: "Which?", step: .lone))
        == #"{"session_id":"s","text":"{\"pick\":[2],\"question\":\"Which?\"}","verb":"answer"}"#)
    #expect(body(.submit(s, question: "Which?"))
        == #"{"session_id":"s","text":"{\"pick\":1,\"question\":\"Which?\",\"step\":\"submit\"}","verb":"answer"}"#)
    #expect(body(.answer(s, gate: .no, id: "toolu_01"))
        == #"{"session_id":"s","text":"{\"gate\":\"no\",\"id\":\"toolu_01\"}","verb":"answer"}"#)
}

@Test func aPostCarriesTheJSONContentTypeAndAGetNone() {
    #expect(String(decoding: PanelRequest.focus(s).bytes(to: candidate, port: 49152), as: UTF8.self)
        == "POST /action HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nContent-Type: application/json\r\n"
        + "Content-Length: 33\r\nConnection: close\r\n\r\n" + #"{"session_id":"s","verb":"focus"}"#)
    #expect(String(decoding: PanelRequest.update.bytes(to: candidate, port: 49152), as: UTF8.self)
        == "POST /update HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nContent-Type: application/json\r\n"
        + "Content-Length: 0\r\nConnection: close\r\n\r\n")
    #expect(String(decoding: PanelRequest.settings.bytes(to: candidate, port: 49152), as: UTF8.self)
        == "GET /settings HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    #expect(String(decoding: PanelRequest.activity.bytes(to: candidate, port: 49152), as: UTF8.self)
        == "GET /activity?days=7 HTTP/1.1\r\nHost: 192.0.2.40:49152\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
}

@Test func aSettingsSaveWritesEachValueWithItsType() {
    #expect(body(save([.toggle(.sound, false)])) == #"{"sound":false}"#)
    #expect(body(save([.order(.hand), .names(.handOrder, ["api", "web"])])) == #"{"hand_order":["api","web"],"order":"hand"}"#)
    #expect(body(save([.number(.uiScale, 1.3), .wholeNumber(.contextThreshold, 55)]))
        == #"{"context_threshold":55,"ui_scale":1.3}"#)
    #expect(body(save([.toggle(.offerStatusline, true), .toggle(.offerTabStatus, true)]))
        == #"{"offer_statusline":true,"offer_tab_status":true}"#)
}

@Test func aSaveOutsideARangeSendsTheNearerEndAsTheMacKeepsIt() {
    #expect(body(save([.number(.uiScale, 2), .wholeNumber(.cpuThreshold, 10), .number(.volume, -0.5)]))
        == #"{"cpu_threshold":25,"ui_scale":1.6,"volume":0}"#)
    #expect(body(save([.number(.memoryThreshold, .nan), .wholeNumber(.contextThreshold, 101)]))
        == #"{"context_threshold":100,"memory_threshold":32}"#)
}

@Test func contextAndLinkRequireSessionIDs() throws {
    let source = try #require(PanelSessionID("source"))
    let target = try #require(PanelSessionID("target"))
    #expect(body(.context(source)) == #"{"session_id":"source"}"#)
    #expect(body(.link(from: source, to: target)) == #"{"from":"source","to":"target"}"#)
}

@Test func theOtherRoutesSendThePagesFields() {
    // The page sends a row's conversation as it read it, null for a cs session.
    #expect(body(.reopen(PanelPastRow(kind: .cs, name: "project", path: "/tmp/project", title: nil, at: 1)))
        == #"{"conversation":null,"kind":"cs","path":"/tmp/project"}"#)
    #expect(body(.reopen(PanelPastRow(kind: .claude(conversation: "0c4d1e2f-0000-4000-8000-000000000001"),
                                      name: "project", path: "/tmp/project", title: "Fix", at: 1)))
        == #"{"conversation":"0c4d1e2f-0000-4000-8000-000000000001","kind":"claude","path":"/tmp/project"}"#)
    #expect(body(.stopPort(PanelListener(pid: 4242, port: 5173, startedAt: 1789646400)!))
        == #"{"pid":4242,"port":5173,"started_at":1789646400}"#)
    #expect(body(.link(from: a, to: b)) == #"{"from":"a","to":"b"}"#)
    #expect(body(.untie(pane: "a")) == #"{"pane":"a"}"#)
    #expect(body(.github(.releases)) == #"{"page":"releases"}"#)
    #expect(body(.switchAccount("acct-1")) == #"{"account_id":"acct-1","op":"switch"}"#)
    #expect(body(.renameAccount("acct-1", alias: "")) == #"{"account_id":"acct-1","alias":"","op":"rename"}"#)
    #expect(body(.context(s)) == #"{"session_id":"s"}"#)
    #expect(PanelRequest.installStatusline.body.isEmpty && PanelRequest.handOverTabStatus.body.isEmpty
        && PanelRequest.rebuild.body.isEmpty)
}

@Test func eachRouteWaitsAsLongAsTheMacTakesToAnswerIt() {
    #expect(PanelRequest.focus(s).replyLimit == .seconds(12))
    #expect(PanelRequest.save(PanelSettingsChange([.toggle(.sound, true)])!).replyLimit == .seconds(12))
    #expect(PanelRequest.readAccounts.replyLimit == .seconds(120))
    #expect(PanelRequest.context(s).replyLimit == .seconds(120))
    #expect(PanelRequest.openPort(PanelListener(pid: 2, port: 80, startedAt: 1)!).replyLimit == .seconds(120))
    #expect(PanelRequest.stopPort(PanelListener(pid: 2, port: 80, startedAt: 1)!).replyLimit == .seconds(120))
    #expect(PanelRequest.github(.repository).replyLimit == .seconds(120))
    #expect(PanelRequest.update.replyLimit == .seconds(930))
    #expect(PanelRequest.past.replyLimit == .seconds(120))
    #expect(PanelRequest.activity.replyLimit == .seconds(300))
}

@Test func aDoneAnswerIsOkTrueWithAnyKeyAddedToIt() throws {
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": true}"#)) == .answered(PanelDone()))
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": true, "typed": true}"#)) == .answered(PanelDone()))
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": 1}"#)) == .unexpected(.unexpectedFields(["ok"])))
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": false}"#)) == .unexpected(.unexpectedFields(["ok"])))
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"typed": true}"#)) == .unexpected(.unexpectedFields(["typed"])))
    #expect(PanelRequest.focus(s).read(try reply(200, "<h1>agents</h1>", type: "text/html; charset=utf-8"))
        == .unexpected(.unexpectedContentType("text/html; charset=utf-8")))
}

@Test(arguments: ["application/json", "application/json; charset=utf-8", "Application/JSON ; charset=UTF-8"])
func aJSONAnswerReadsWhateverParametersItsMediaTypeCarries(type: String) throws {
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": true}"#, type: type)) == .answered(PanelDone()))
}

@Test(arguments: ["application/jsonp", "text/plain; x=application/json", "application/json-seq"])
func anAnswerOfAnotherMediaTypeIsUnexpected(type: String) throws {
    #expect(PanelRequest.focus(s).read(try reply(200, #"{"ok": true}"#, type: type))
        == .unexpected(.unexpectedContentType(type)))
}

@Test(arguments: [
    (409, "the session waits on you", PanelRefusal.declined("the session waits on you")),
    (400, "unknown verb", .invalid("unknown verb")),
    (500, "could not save settings to /tmp/s.json: No space left on device",
     .failed("could not save settings to /tmp/s.json: No space left on device")),
    (403, "not paired", .notPaired),
    (403, "pairing is managed on the Mac", .managedOnMac),
    (503, "phone access changed", .accessChanged),
    (503, "too many requests from this phone", .tooManyRequests),
    (415, "expected application/json", .expectedJSON),
    (503, "phone access is suspended", .suspended),
    (404, "not found", .notFound),
    (413, "body too large", .bodyTooLarge),
    (400, "malformed content length", .malformedContentLength),
])
func eachRefusalReadsAsItsOwn(status: Int, reason: String, refusal: PanelRefusal) throws {
    let json = String(decoding: try JSONSerialization.data(withJSONObject: ["error": reason]), as: UTF8.self)
    #expect(PanelRequest.focus(s).read(try reply(status, json)) == .refused(refusal))
}

@Test func aPanelTheGatewayFoundNotRunningGotNothingAndOneThatDidNotAnswerMayHaveActed() throws {
    #expect(PanelRequest.focus(s).read(try reply(503, #"{"error":"the panel is not running"}"#))
        == .notSent("The Mac's panel is not running."))
    #expect(PanelRequest.focus(s).read(try reply(503, #"{"error":"the panel stopped answering"}"#))
        == .noAnswer("The Mac's panel stopped answering before it replied."))
    #expect(PanelRequest.update.read(try reply(504, #"{"error":"the panel did not answer"}"#))
        == .noAnswer("The Mac's panel did not answer in time."))
}

@Test func aRefusalTheAppDoesNotKnowIsUnexpected() throws {
    #expect(PanelRequest.focus(s).read(try reply(403, #"{"error": "uninstall stays on the Mac"}"#))
        == .unexpected(.unknownRefusal(status: 403, error: "uninstall stays on the Mac")))
    #expect(PanelRequest.focus(s).read(try reply(409, #"{"detail": 1}"#)) == .unexpected(.unexpectedFields(["detail"])))
}

@Test func aRefusalReadsItsErrorWhateverKeyIsAddedToIt() throws {
    #expect(PanelRequest.focus(s).read(try reply(409, #"{"error": "x", "detail": 1}"#)) == .refused(.declined("x")))
}

@Test func theRichAnswersReadTheirFields() throws {
    #expect(PanelRequest.readAccounts.read(try reply(200, #"{"ok": true, "account": {"id": null, "name": "accounts"}}"#))
        == .answered(PanelAccountChange(id: nil, name: "accounts")))
    #expect(PanelRequest.addAccount.read(try reply(200, #"{"ok": true, "account": {"id": "acct-2", "name": "work"}}"#))
        == .answered(PanelAccountChange(id: "acct-2", name: "work")))
    #expect(PanelRequest.handOverTabStatus.read(try reply(200, #"{"ok": true, "removed": 3}"#))
        == .answered(PanelHandOver(removed: 3)))
    #expect(PanelRequest.link(from: a, to: b).read(try reply(200, #"{"ok": true, "link": {"partnership": {"id": "p"}}}"#))
        == .answered(.partnership))
    #expect(PanelRequest.link(from: a, to: b).read(try reply(200, #"{"ok": true, "link": {"to": "b"}}"#))
        == .answered(.handOff))
    #expect(PanelRequest.context(s).read(try reply(200, #"{"ok": true, "context": {"total": 3, "rows": []}}"#))
        == .answered(PanelContextRead(json: Data(#"{"rows":[],"total":3}"#.utf8))))
}

@Test func aSettingsAnswerKeepsWhatADeviceSavesWithItsType() throws {
    let answer = try reply(200, try sheet(["sound": false, "volume": 0.4, "context_threshold": 40,
                                           "hand_order": ["api"], "order": "hand", "card_style": "air",
                                           "a_later_setting": 1]))
    guard case let .answered(settings) = PanelRequest.save(PanelSettingsChange([.toggle(.sound, false)])!).read(answer) else {
        Issue.record("the sheet reads as \(PanelRequest.settings.read(answer))")
        return
    }
    #expect([settings.values["sound"], settings.values["volume"], settings.values["context_threshold"],
             settings.values["hand_order"], settings.values["order"], settings.values["card_style"]]
        == [.toggle(.sound, false), .number(.volume, 0.4), .wholeNumber(.contextThreshold, 40),
            .names(.handOrder, ["api"]), .order(.hand), .cardStyle(.air)])
    #expect((settings.values["phone_access"], settings.values["a_later_setting"], settings.unread) == (nil, nil, []))
}

@Test func anAnswerWithNoSettingADeviceSavesIsNotASettingsAnswer() throws {
    #expect(PanelRequest.settings.read(try reply(200, #"{"ok": true}"#)) == .unexpected(.unexpectedFields(["ok"])))
    #expect(PanelRequest.settings.read(try reply(200, #"{"error": "x"}"#)) == .unexpected(.unexpectedFields(["error"])))
}

@Test func aSheetFromAMacWithoutASettingThisAppKnowsNamesItUnreadAndKeepsTheRest() throws {
    // A Mac of another version: an older one has no activity_cache.
    let whole = PanelRequest.settings.read(try reply(200, try sheet([:])))
    guard case let .answered(expected) = whole else { Issue.record("the whole sheet reads as \(whole)"); return }
    let older = try reply(200, try sheet(["activity_cache": nil, "sound": 1]))
    let kept = PanelSettings(values: expected.values.filter { !["activity_cache", "sound"].contains($0.key) },
                             unread: ["activity_cache", "sound"])
    #expect(PanelRequest.settings.read(older) == .answered(kept))
    #expect(PanelRequest.save(PanelSettingsChange([.toggle(.sound, false)])!).read(older) == .answered(kept))
}

@Test(arguments: [
    #"{"sound": 1}"#, #"{"context_threshold": 40.5}"#, #"{"context_threshold": true}"#, #"{"volume": 2}"#,
    #"{"order": "random"}"#, #"{"card_style": 3}"#, #"{"hand_order": [1]}"#,
])
func aSettingOfAnotherTypeRangeOrChoiceIsNamedUnreadAndTheRestKept(json: String) throws {
    let (key, value) = try #require((try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [String: Any])?.first)
    let whole = PanelRequest.settings.read(try reply(200, try sheet([:])))
    guard case let .answered(expected) = whole else { Issue.record("the whole sheet reads as \(whole)"); return }
    #expect(PanelRequest.settings.read(try reply(200, try sheet([key: value])))
        == .answered(PanelSettings(values: expected.values.filter { $0.key != key }, unread: [key])))
}

@Test func thePastAnswerReadsEachRowAndARowOfAnotherShapeIsUnexpected() throws {
    let rows = #"{"rows": [{"kind": "cs", "name": "p", "path": "/tmp/p", "conversation": null, "title": null, "at": 5}, "#
        + #"{"kind": "claude", "name": "q", "path": "/tmp/q", "conversation": "c1", "title": "Fix", "at": 4}]}"#
    #expect(PanelRequest.past.read(try reply(200, rows)) == .answered(PanelPastReading(rows: [
        PanelPastRow(kind: .cs, name: "p", path: "/tmp/p", title: nil, at: 5),
        PanelPastRow(kind: .claude(conversation: "c1"), name: "q", path: "/tmp/q", title: "Fix", at: 4),
    ])))
    let csWithConversation = #"{"rows": [{"kind": "cs", "name": "p", "path": "/tmp/p", "conversation": "c1", "#
        + #""title": null, "at": 5}]}"#
    #expect(PanelRequest.past.read(try reply(200, csWithConversation))
        == .unexpected(.unexpectedFields(["at", "conversation", "kind", "name", "path", "title"])))
    #expect(PanelRequest.past.read(try reply(200, #"{"rows": [{"kind": "cs"}]}"#))
        == .unexpected(.unexpectedFields(["kind"])))
    let titleOfAnotherType = #"{"rows": [{"kind": "claude", "name": "q", "path": "/tmp/q", "conversation": "c1", "#
        + #""title": 5, "at": 4}]}"#
    #expect(PanelRequest.past.read(try reply(200, titleOfAnotherType))
        == .unexpected(.unexpectedFields(["at", "conversation", "kind", "name", "path", "title"])))
    let fractionalAt = #"{"rows": [{"kind": "cs", "name": "p", "path": "/tmp/p", "conversation": null, "#
        + #""title": null, "at": 4.5}]}"#
    #expect(PanelRequest.past.read(try reply(200, fractionalAt))
        == .unexpected(.unexpectedFields(["at", "conversation", "kind", "name", "path", "title"])))
}

@Test func anAnswerThatIsNotOkOrCarriesAValueOfAnotherTypeIsUnexpected() throws {
    #expect(PanelRequest.readAccounts.read(try reply(200, #"{"ok": false, "account": {"id": null, "name": "accounts"}}"#))
        == .unexpected(.unexpectedFields(["account", "ok"])))
    #expect(PanelRequest.readAccounts.read(try reply(200, #"{"ok": true, "account": {"id": 2, "name": "work"}}"#))
        == .unexpected(.unexpectedFields(["id", "name"])))
    #expect(PanelRequest.handOverTabStatus.read(try reply(200, #"{"ok": false, "removed": 3}"#))
        == .unexpected(.unexpectedFields(["ok", "removed"])))
    #expect(PanelRequest.handOverTabStatus.read(try reply(200, #"{"ok": true, "removed": 3.5}"#))
        == .unexpected(.unexpectedFields(["ok", "removed"])))
    #expect(PanelRequest.context(s).read(try reply(200, #"{"ok": false, "context": {"total": 3}}"#))
        == .unexpected(.unexpectedFields(["context", "ok"])))
    #expect(PanelRequest.link(from: a, to: b).read(try reply(200, #"{"ok": false, "link": {"to": "b"}}"#))
        == .unexpected(.unexpectedFields(["link", "ok"])))
}

@Test func eachAnswerReadsTheKeysItNeedsAndIgnoresAKeyAddedToIt() throws {
    let past = #"{"rows": [{"kind": "cs", "name": "p", "path": "/tmp/p", "conversation": null, "title": null, "at": 5, "#
        + #""age": 0}], "read_at": 6}"#
    #expect(PanelRequest.past.read(try reply(200, past))
        == .answered(PanelPastReading(rows: [PanelPastRow(kind: .cs, name: "p", path: "/tmp/p", title: nil, at: 5)])))
    #expect(PanelRequest.readAccounts.read(try reply(200, #"{"ok": true, "account": {"id": null, "name": "accounts", "#
                                                   + #""read": 2}, "at": 1}"#))
        == .answered(PanelAccountChange(id: nil, name: "accounts")))
    #expect(PanelRequest.handOverTabStatus.read(try reply(200, #"{"ok": true, "removed": 3, "kept": 1}"#))
        == .answered(PanelHandOver(removed: 3)))
    #expect(PanelRequest.link(from: a, to: b).read(try reply(200, #"{"ok": true, "link": {"to": "b"}, "at": 1}"#))
        == .answered(.handOff))
    #expect(PanelRequest.context(s).read(try reply(200, #"{"ok": true, "context": {"total": 3}, "at": 1}"#))
        == .answered(PanelContextRead(json: Data(#"{"total":3}"#.utf8))))
}

@Test func aRequestThatFoundNoMacWasNotSentAndOneSentWithoutAReplyMayHaveHappened() {
    #expect(PanelResult<PanelDone>(failure: MacDialError.macNotFound) == .notSent(MacDialError.macNotFound.localizedDescription))
    #expect(PanelResult<PanelDone>(failure: MacDialError.everyAddressRefused)
        == .notSent(MacDialError.macNotFound.localizedDescription))
    #expect(PanelResult<PanelDone>(failure: MacConnectionError.timedOut)
        == .noAnswer("The Mac did not reply before the connection deadline."))
    #expect(PanelResult<PanelDone>(failure: MacConnectionError.closedBeforeReply)
        == .noAnswer("The Mac closed the connection before sending a reply."))
    #expect(PanelResult<PanelDone>(failure: HTTPReplyError.missingHeadEnd)
        == .noAnswer("The panel reply has no HTTP header terminator."))
}
