// ABOUTME: Every request the Mac's panel page sends that a paired device may send on the panel port: the page's own JSON
// ABOUTME: body with Content-Type application/json, how long its reply may take, and how the Mac's answer reads.
import Foundation

/// One request to the Mac's panel port, built only by the functions below, one per request the panel page sends, and by
/// those of NoticeRequests.swift. Uninstall and pairing stay on the Mac. Only a card's taskmaster request changes
/// the folders in `taskmaster_left`.
public struct PanelRequest<Answer: Sendable>: Sendable {
    public let method: String
    public let path: String
    /// The body the page's `JSON.stringify` sends, with the same keys and values, the keys in sorted order where the
    /// page writes them in its own; empty where the page sends none.
    public let body: Data
    /// The body's media type: application/json for every POST but a photo's; nil for a request with no body.
    public let contentType: String?
    /// How long the reply may take once the connection is ready (PanelReplyLimit).
    public let replyLimit: Duration
    private let answer: @Sendable ([String: Any]) throws(PanelAnswerProblem) -> Answer
    private let isShot: Bool
    private let actionSession: PanelSessionID?

    public func stashTarget(for result: PanelResult<Answer>) -> PanelSessionID? {
        guard case .refused(.draft) = result else { return nil }
        return actionSession
    }

    init(_ method: String, _ path: String, body: Data = Data(), contentType: String = "application/json",
         replyLimit: Duration = PanelReplyLimit.onTheLoop,
         isShot: Bool = false, actionSession: PanelSessionID? = nil,
         answer: @escaping @Sendable ([String: Any]) throws(PanelAnswerProblem) -> Answer) {
        self.method = method
        self.path = path
        self.body = body
        self.contentType = method == "POST" ? contentType : nil
        self.replyLimit = replyLimit
        self.answer = answer
        self.isShot = isShot
        self.actionSession = actionSession
    }

    /// The request's bytes for `candidate`; only the Host line differs from one candidate to the next.
    public func bytes(to candidate: MacCandidate, port: UInt16) -> Data {
        let type = contentType.map { "Content-Type: \($0)\r\n" } ?? ""
        let head = "\(method) \(path) HTTP/1.1\r\nHost: \(candidate.host):\(port)\r\n\(type)"
            + "Content-Length: \(body.count)\r\nConnection: close\r\n\r\n"
        return Data(head.utf8) + body
    }

    /// What the Mac's reply says: its answer, a refusal, or a reply the app cannot read.
    public func read(_ reply: HTTPReply) -> PanelResult<Answer> {
        do throws(PanelAnswerProblem) {
            guard let type = reply.headers["content-type"], mediaType(type) == "application/json" else {
                throw .unexpectedContentType(reply.headers["content-type"])
            }
            guard let fields = (try? JSONSerialization.jsonObject(with: reply.body)) as? [String: Any] else {
                throw .notAJSONObject(status: reply.status, bodyLength: reply.body.count)
            }
            if reply.status == 200 { return .answered(try answer(fields)) }
            guard let reason = fields["error"] as? String else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            if isShot, fields["photo"] != nil {
                guard reply.status == 503 || reply.status == 504 else { throw .unexpectedFields(fields.keys.sorted()) }
                return .retained(try shotName(fields), try refusal(reply.status, reason))
            }
            if reply.status == 409, fields["code"] as? String == "draft" {
                return .refused(.draft(reason))
            }
            // The Mac counts the keys that are, or may be, in the pane: with any there, "not sent" would be untrue.
            if reply.status == 409, let typed = fields["typed"] as? Int, typed > 0 { return .noAnswer(reason) }
            return try refusal(reply.status, reason).result()
        } catch {
            return .unexpected(error)
        }
    }
}

private func refusal(_ status: Int, _ reason: String) throws(PanelAnswerProblem) -> GatewayFailure {
    if let ended = GatewayFailure.panelUnanswered(status: status, reason: reason) { return ended }
    guard let refusal = PanelRefusal(status: status, reason: reason) else {
        throw .unknownRefusal(status: status, error: reason)
    }
    return .refused(refusal)
}

private func shotName(_ fields: [String: Any]) throws(PanelAnswerProblem) -> ShotName {
    guard let text = fields["photo"] as? String, let name = ShotName(text) else {
        throw .unexpectedFields(fields.keys.sorted())
    }
    return name
}

/// How long a panel request's reply may take once its connection is ready. The spec gives the panel port no reply
/// limit of its own: these follow how the Mac answers each route.
public enum PanelReplyLimit {
    /// A route the daemon answers on its loop, with as long as the panel's own probe of GET /settings waits.
    public static let onTheLoop: Duration = .seconds(12)
    /// A route the daemon answers from a worker thread (sidebar.py's answer): an account op on the Keychain and the
    /// network, a context read on a fork of claude, a GitHub page or a port's page opened, a port's Stop on lsof and
    /// ps, the History rows on every project folder and a restore waiting for each pane's shell.
    public static let inAWorker: Duration = .seconds(120)
    /// An activity report, read from a worker thread on the logs of its seven days: a cold read of those logs has
    /// taken longer than the other worker routes are given.
    public static let activity: Duration = .seconds(300)
    /// An update, a pull and install.sh: 30 s past the 900 s the gateway waits for the daemon's answer to a forwarded
    /// request (PHONE_FORWARD_SECONDS), so the app reads the gateway's 504 that the panel did not answer rather than
    /// giving up as it arrives.
    public static let update: Duration = .seconds(930)
    /// A photo: the gateway reads its body within 60 s (PHOTO_BODY_SECONDS) and then waits 30 s for the daemon to type
    /// it (PHOTO_TYPE_SECONDS); 10 s past both, so the app reads the gateway's 504 rather than giving up as it arrives.
    public static let photo: Duration = .seconds(100)
}

/// `{"ok": true}`, whatever keys the Mac adds to it: the Mac took the request; an action's keys, a tab or a page it
/// opens may follow the answer.
public struct PanelDone: Equatable, Sendable {
    public init() {}
}

/// The account an account op added, switched to or renamed, by the name the panel shows; a read names "accounts"
/// with no id.
public struct PanelAccountChange: Equatable, Sendable {
    public let id: String?
    public let name: String
}

/// How many of iTerm2's own tab status hooks the hand-over took out.
public struct PanelHandOver: Equatable, Sendable {
    public let removed: Int
}

/// A session's context breakdown, the JSON value the Mac read, for the context view to decode.
public struct PanelContextRead: Equatable, Sendable {
    public let json: Data
}

/// What a link made: two Claude cards partnered, or a one-shot hand-off between any other two.
public enum PanelLink: Equatable, Sendable {
    case partnership
    case handOff
}

/// Where the question a card shows stands: alone, or at this index of a question set.
public enum PanelAnswerStep: Equatable, Sendable {
    case lone
    case question(Int)
}

/// A permission gate's two answers.
public enum PanelGate: String, Sendable {
    case yes, no
}

/// A row of the Mac's History sessions: a conversation written to lately that has no card now. Only a reading of
/// GET /past makes one, so a reopen names a row the Mac read.
public struct PanelPastRow: Equatable, Sendable {
    /// A cs session, which reopens through cs, or one Claude conversation, by its id.
    public enum Kind: Equatable, Sendable {
        case cs
        case claude(conversation: String)
    }

    public let kind: Kind
    /// Its folder's name.
    public let name: String
    public let path: String
    /// The conversation's title, where it has one; a cs session's has none.
    public let title: String?
    /// When it was last written, in whole seconds since 1970.
    public let at: Int
}

/// The Mac's History sessions, newest first, as it read them now; the Mac reopens only these.
public struct PanelPastReading: Equatable, Sendable {
    public let rows: [PanelPastRow]
}

/// An activity report, the JSON value the Mac read, for the activity view to decode.
public struct PanelActivityReport: Equatable, Sendable {
    public let json: Data
}

/// One of a card's listeners, as the frame shows it. The Mac refuses a pid of 1 or less and a port outside 1 to 65535
/// (400 "unknown listener").
public struct PanelListener: Equatable, Sendable {
    public let pid: Int
    public let port: Int
    public let startedAt: Int

    public init?(pid: Int, port: Int, startedAt: Int) {
        guard pid > 1, (1...65535).contains(port) else { return nil }
        self.pid = pid
        self.port = port
        self.startedAt = startedAt
    }
}

public enum PanelGitHubPage: String, Sendable {
    case repository, releases
}

/// What opened before the restore finished or stopped, including each pane left at a shell.
public struct PanelWindowRestore: Equatable, Sendable {
    public let windows: Int
    public let panes: Int
    public let resumed: Int
    public let shells: [Shell]
    public let stopped: String?

    public struct Shell: Equatable, Sendable {
        public let path: String?
        public let reason: String
    }

    /// Every pane came back with its agent. Anything short of it is worth reading twice.
    public var complete: Bool { stopped == nil && shells.isEmpty }

    /// page.html's words for what a Restore did: what opened, each pane left a shell and why, and where it stopped.
    public var words: String {
        var said = ["\(PanelWords.counted(windows, "window")) and \(PanelWords.counted(panes, "pane")) opened, "
            + "\(PanelWords.counted(resumed, "agent")) resumed."]
        said += shells.map { "\($0.path ?? "A pane with no folder") stayed a shell: \($0.reason)." }
        if let stopped { said.append("Stopped: \(stopped).") }
        return said.joined(separator: " ")
    }
}

extension PanelRequest where Answer == PanelWindowRestore {
    public static func restoreWindows(offer: PanelWindowOfferID) -> Self {
        let body = Data(jsonText(["offer": .text(offer.text)]).utf8)
        return PanelRequest("POST", "/closed-windows/restore", body: body,
                            replyLimit: PanelReplyLimit.inAWorker) { fields throws(PanelAnswerProblem) in
            _ = try done(fields)
            guard let windows = fields["windows"].flatMap(strictInt), windows >= 0,
                  let panes = fields["panes"].flatMap(strictInt), panes >= 0,
                  let resumed = fields["resumed"].flatMap(strictInt), (0...panes).contains(resumed),
                  let shells = fields["shells"] as? [[String: Any]],
                  fields["stopped"] is NSNull || fields["stopped"] is String else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelWindowRestore(windows: windows, panes: panes, resumed: resumed,
                                      shells: try shells.map(shell), stopped: fields["stopped"] as? String)
        }
    }

    private static func shell(_ row: [String: Any]) throws(PanelAnswerProblem) -> PanelWindowRestore.Shell {
        guard let reason = row["reason"] as? String, row["path"] is NSNull || row["path"] is String else {
            throw .unexpectedFields(row.keys.sorted())
        }
        return .init(path: row["path"] as? String, reason: reason)
    }
}

extension PanelRequest where Answer == PanelDone {
    public static func dismissWindows(offer: PanelWindowOfferID) -> Self {
        post("/closed-windows/dismiss", ["offer": .text(offer.text)])
    }

    /// Leaves the questions of all sessions in this folder to the owner while on.
    public static func leaveQuestions(of session: PanelSessionID, _ on: Bool) -> Self {
        let fields: [String: JSONBody] = ["op": .text("leave"), "session": .text(session.text), "on": .flag(on)]
        return PanelRequest("POST", "/taskmaster", body: Data(jsonText(fields).utf8), answer: done)
    }

    /// Asks the session to go back on one answer. Like the page, this shows a refusal without offering Stash.
    public static func goBack(_ session: PanelSessionID, on answer: String) -> Self {
        let fields: [String: JSONBody] = ["op": .text("go_back"), "session": .text(session.text), "id": .text(answer)]
        return PanelRequest("POST", "/taskmaster", body: Data(jsonText(fields).utf8), answer: done)
    }

    /// Brings the card's pane to the front in iTerm2.
    public static func focus(_ session: PanelSessionID) -> Self { action(session, "focus") }

    /// Closes the card's pane; the page asks for a second press first.
    public static func close(_ session: PanelSessionID) -> Self { action(session, "close") }

    /// Reopens an exited agent's conversation where it ran.
    public static func resume(_ session: PanelSessionID) -> Self { action(session, "resume") }

    /// Stashes the current draft without submitting it or replaying the refused action.
    public static func stash(_ session: PanelSessionID) -> Self { action(session, "stash") }

    /// Types raw keys into the card's pane.
    public static func send(_ session: PanelSessionID, keys: String) -> Self { action(session, "send", text: keys) }

    /// Text meant as the agent's next input; the Mac declines it while the session waits on its owner or after its
    /// agent exited, with the reason.
    public static func prompt(_ session: PanelSessionID, text: PanelPrompt) -> Self {
        action(session, "prompt", text: text.text)
    }

    /// The option `pick` of the question the card shows. `question` names the card's question by its text, a set's by
    /// its first question's.
    public static func answer(_ session: PanelSessionID, pick: PanelOption, question: String, step: PanelAnswerStep) -> Self {
        answer(session, picked: .whole(pick.number), question: question, step: step.json)
    }

    /// The ticked options of a multi-select question, sent in order.
    public static func answer(_ session: PanelSessionID, ticks: PanelTicks, question: String, step: PanelAnswerStep) -> Self {
        answer(session, picked: .list(ticks.numbers.map(JSONBody.whole)), question: question, step: step.json)
    }

    /// Submit after the last question of a set, the one option the card shows then, named by the set's first question.
    public static func submit(_ session: PanelSessionID, question: String) -> Self {
        answer(session, picked: .whole(1), question: question, step: .text("submit"))
    }

    /// Yes or No on the permission gate the card shows, named by the id its hook gave it.
    public static func answer(_ session: PanelSessionID, gate: PanelGate, id: String) -> Self {
        action(session, "answer", text: jsonText(["gate": .text(gate.rawValue), "id": .text(id)]))
    }

    /// The page's answer text: a lone question's step is undefined, which JSON.stringify leaves out.
    private static func answer(_ session: PanelSessionID, picked: JSONBody, question: String, step: JSONBody?) -> Self {
        var fields: [String: JSONBody] = ["pick": picked, "question": .text(question)]
        fields["step"] = step
        return action(session, "answer", text: jsonText(fields))
    }

    private static func action(_ session: PanelSessionID, _ verb: String, text: String? = nil) -> Self {
        var fields: [String: JSONBody] = ["session_id": .text(session.text), "verb": .text(verb)]
        fields["text"] = text.map(JSONBody.text)
        return PanelRequest("POST", "/action", body: Data(jsonText(fields).utf8), actionSession: session, answer: done)
    }

    /// Takes the release the panel offers: pulls it, runs install.sh and restarts the daemon.
    public static var update: Self { PanelRequest("POST", "/update", replyLimit: PanelReplyLimit.update, answer: done) }

    /// Points statusLine in Claude Code's settings at the panel's bridge.
    public static var installStatusline: Self { PanelRequest("POST", "/statusline", answer: done) }

    /// Registers the panel again under a fresh URL, so iTerm2 builds it anew in every window.
    public static var rebuild: Self { PanelRequest("POST", "/rebuild", answer: done) }

    /// Opens a History row again in a new tab, as the Mac read it: the Mac opens only a row of its last reading.
    public static func reopen(_ row: PanelPastRow) -> Self {
        switch row.kind {
        case .cs: post("/reopen", ["kind": .text("cs"), "path": .text(row.path), "conversation": .null])
        case let .claude(conversation):
            post("/reopen", ["kind": .text("claude"), "path": .text(row.path), "conversation": .text(conversation)])
        }
    }

    public static func stopPort(_ listener: PanelListener) -> Self { post("/stop-port", listener.fields, PanelReplyLimit.inAWorker) }

    public static func openPort(_ listener: PanelListener) -> Self { post("/open-port", listener.fields, PanelReplyLimit.inAWorker) }

    /// Ends the partnership of the card with this session id.
    public static func untie(pane: String) -> Self { post("/untie", ["pane": .text(pane)]) }

    /// Asks the partner of the card with this session id to review its change.
    public static func review(pane: String) -> Self { post("/review", ["pane": .text(pane)]) }

    public static func github(_ page: PanelGitHubPage) -> Self {
        post("/github", ["page": .text(page.rawValue)], PanelReplyLimit.inAWorker)
    }

    /// A failure to draw a frame, for the daemon's log.
    public static func pageError(_ error: String) -> Self { post("/page-error", ["error": .text(error)]) }

    private static func post(_ path: String, _ fields: [String: JSONBody],
                             _ limit: Duration = PanelReplyLimit.onTheLoop) -> Self {
        PanelRequest("POST", path, body: Data(jsonText(fields).utf8), replyLimit: limit, answer: done)
    }
}

public enum PhotoSendAnswer: Equatable, Sendable {
    case now, turnEnd
    case notSent(String)

    public var toast: String {
        switch self {
        case .now: "Photo sent"
        case .turnEnd: "Photo held; it sends when Claude's turn ends"
        case let .notSent(reason): "Photo typed, not sent: \(reason)"
        }
    }
}

extension PanelRequest where Answer == PhotoSendAnswer {
    public static func photo(_ session: PanelSessionID, _ photo: PanelPhoto, words: PhotoWords = .empty) -> Self {
        upload(session, photo, words: words) { fields throws(PanelAnswerProblem) in
            _ = try done(fields)
            switch fields["sent"] as? String {
            case "now" where fields.count == 2: return .now
            case "turn end" where fields.count == 2: return .turnEnd
            case "no" where fields.count == 3:
                if let reason = fields["reason"] as? String { return .notSent(reason) }
            default: break
            }
            throw .unexpectedFields(fields.keys.sorted())
        }
    }
}

extension PanelRequest {
    private static func upload(_ session: PanelSessionID, _ photo: PanelPhoto,
                               words: PhotoWords?,
                               answer: @escaping @Sendable ([String: Any]) throws(PanelAnswerProblem) -> Answer) -> Self {
        var path = "/photo?session=\(queryValue(session.text))"
        if let words {
            path += "&send=1"
            if !words.text.isEmpty { path += "&words=\(queryValue(words.text))" }
        } else {
            path += "&kind=shot"
        }
        return PanelRequest("POST", path, body: photo.jpeg, contentType: "image/jpeg",
                            replyLimit: PanelReplyLimit.photo, isShot: words == nil, answer: answer)
    }
}

extension PanelRequest where Answer == ShotName {
    /// Uploads a camera shot. A named refusal lets the camera follow a path that may have landed.
    public static func shot(_ session: PanelSessionID, _ photo: PanelPhoto) -> Self {
        upload(session, photo, words: nil) { fields throws(PanelAnswerProblem) in
            _ = try done(fields)
            return try shotName(fields)
        }
    }
}

extension PanelRequest where Answer == ShotReply {
    /// Reads the answer for this session's shot, keeping the marks the camera can draw.
    public static func shotReply(_ session: PanelSessionID, _ photo: ShotName) -> Self {
        let path = "/shot?session=\(queryValue(session.text))&photo=\(photo.text)"
        return PanelRequest("GET", path) { fields throws(PanelAnswerProblem) in
            guard let text = fields["text"] as? String, let cut = fields["cut"].flatMap(strictBool),
                  let marks = fields["marks"] as? [Any] else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return ShotReply(text: text, cut: cut, marks: ShotMarks.parse(marks))
        }
    }
}

extension PanelRequest where Answer == PanelAccountChange {
    /// Stores the account Claude Code is logged in to now.
    public static var addAccount: Self { accounts(["op": .text("add")]) }

    public static func switchAccount(_ id: String) -> Self { accounts(["op": .text("switch"), "account_id": .text(id)]) }

    /// Gives the account a nickname; an empty one goes back to the default name.
    public static func renameAccount(_ id: String, alias: String) -> Self {
        accounts(["op": .text("rename"), "account_id": .text(id), "alias": .text(alias)])
    }

    /// Reads every account's figures now, as the panel's reload does.
    public static var readAccounts: Self { accounts(["op": .text("read")]) }

    private static func accounts(_ fields: [String: JSONBody]) -> Self {
        PanelRequest("POST", "/accounts", body: Data(jsonText(fields).utf8), replyLimit: PanelReplyLimit.inAWorker) {
            fields throws(PanelAnswerProblem) in
            guard fields["ok"].flatMap(strictBool) == true, let account = fields["account"] as? [String: Any],
                  let name = account["name"] as? String else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            switch account["id"] {
            case let id as String: return PanelAccountChange(id: id, name: name)
            case is NSNull: return PanelAccountChange(id: nil, name: name)
            default: throw .unexpectedFields(account.keys.sorted())
            }
        }
    }
}

extension PanelRequest where Answer == PanelHandOver {
    /// Takes the tab status over from iTerm2's own hooks.
    public static var handOverTabStatus: Self {
        PanelRequest("POST", "/tab-status") { fields throws(PanelAnswerProblem) in
            guard fields["ok"].flatMap(strictBool) == true, let removed = fields["removed"].flatMap(strictInt) else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelHandOver(removed: removed)
        }
    }
}

extension PanelRequest where Answer == PanelContextRead {
    /// Reads what fills the session's context window, with a fresh fork of its agent.
    public static func context(_ session: PanelSessionID) -> Self {
        PanelRequest("POST", "/context", body: Data(jsonText(["session_id": .text(session.text)]).utf8),
                     replyLimit: PanelReplyLimit.inAWorker) { fields throws(PanelAnswerProblem) in
            guard fields["ok"].flatMap(strictBool) == true, let context = fields["context"],
                  let json = try? JSONSerialization.data(withJSONObject: context, options: [.fragmentsAllowed, .sortedKeys]) else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelContextRead(json: json)
        }
    }
}

extension PanelRequest where Answer == PanelLink {
    /// Links the card with session id `from` to the card with session id `to`.
    public static func link(from: PanelSessionID, to: PanelSessionID) -> Self {
        PanelRequest("POST", "/link", body: Data(jsonText(["from": .text(from.text), "to": .text(to.text)]).utf8)) {
            fields throws(PanelAnswerProblem) in
            guard fields["ok"].flatMap(strictBool) == true, let link = fields["link"] as? [String: Any] else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return link["partnership"] == nil ? .handOff : .partnership
        }
    }
}

extension PanelRequest where Answer == PanelSettings {
    /// The settings as the Mac keeps them.
    public static var settings: Self { PanelRequest("GET", "/settings", answer: settingsAnswer) }

    /// Saves these settings, a number outside its range at the nearer end as the Mac keeps it, and answers with the
    /// whole sheet.
    public static func save(_ change: PanelSettingsChange) -> Self {
        var fields: [String: JSONBody] = [:]
        for setting in change.settings {
            fields[setting.key] = setting.clamped.json
        }
        return PanelRequest("POST", "/settings", body: Data(jsonText(fields).utf8), answer: settingsAnswer)
    }

    /// The settings a device may save, each read with its type, and the keys of those this app cannot read: a value
    /// of another type, range or choice, or a setting the Mac's version does not have. The rest of the answer is not
    /// kept (PanelSettings). An answer with none of the settings a device may save is not the Mac's sheet.
    @Sendable private static func settingsAnswer(_ fields: [String: Any]) throws(PanelAnswerProblem) -> PanelSettings {
        guard !PanelSetting.keys.isDisjoint(with: fields.keys) else { throw .unexpectedFields(fields.keys.sorted()) }
        var values: [String: PanelSetting] = [:]
        var unread = Array(PanelSetting.keys.subtracting(fields.keys))
        for (key, value) in fields {
            do {
                if let setting = try PanelSetting(key: key, json: value) { values[key] = setting }
            } catch {
                unread.append(key)
            }
        }
        return PanelSettings(values: values, unread: unread.sorted())
    }
}

extension PanelRequest where Answer == PanelTaskmasterWeek {
    /// The taskmaster's recent decisions grouped by the folders where the sessions worked.
    public static var taskmasterWeek: Self {
        PanelRequest("GET", "/taskmaster", answer: PanelTaskmasterWeek.read)
    }
}

extension PanelRequest where Answer == PanelPastReading {
    /// The History sessions as the Mac reads them now, which a reopen then names.
    public static var past: Self {
        PanelRequest("GET", "/past", replyLimit: PanelReplyLimit.inAWorker) { fields throws(PanelAnswerProblem) in
            guard let rows = fields["rows"] as? [[String: Any]] else { throw .unexpectedFields(fields.keys.sorted()) }
            return PanelPastReading(rows: try rows.map(pastRow))
        }
    }

    @Sendable private static func pastRow(_ row: [String: Any]) throws(PanelAnswerProblem) -> PanelPastRow {
        let kind: PanelPastRow.Kind
        switch (row["kind"] as? String, row["conversation"]) {
        case ("cs", is NSNull): kind = .cs
        case ("claude", let conversation as String): kind = .claude(conversation: conversation)
        default: throw .unexpectedFields(row.keys.sorted())
        }
        let title: String?
        switch row["title"] {
        case let text as String: title = text
        case is NSNull: title = nil
        default: throw .unexpectedFields(row.keys.sorted())
        }
        guard let name = row["name"] as? String, let path = row["path"] as? String,
              let at = row["at"].flatMap(strictInt) else {
            throw .unexpectedFields(row.keys.sorted())
        }
        return PanelPastRow(kind: kind, name: name, path: path, title: title, at: at)
    }
}

extension PanelRequest where Answer == PanelActivityReport {
    /// The activity of the last seven days, as the page asks for it.
    public static var activity: Self {
        PanelRequest("GET", "/activity?days=7", replyLimit: PanelReplyLimit.activity) { fields throws(PanelAnswerProblem) in
            guard let json = try? JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys]) else {
                throw .unexpectedFields(fields.keys.sorted())
            }
            return PanelActivityReport(json: json)
        }
    }
}

extension PanelAnswerStep {
    /// The step the page's answer text carries: none for a lone question, which JSON.stringify leaves out.
    var json: JSONBody? {
        switch self {
        case .lone: nil
        case let .question(index): .whole(index)
        }
    }
}

extension PanelListener {
    var fields: [String: JSONBody] { ["pid": .whole(pid), "port": .whole(port), "started_at": .whole(startedAt)] }
}

@Sendable func done(_ fields: [String: Any]) throws(PanelAnswerProblem) -> PanelDone {
    guard fields["ok"].flatMap(strictBool) == true else { throw .unexpectedFields(fields.keys.sorted()) }
    return PanelDone()
}

/// `text` as a query value: every byte but the unreserved letters, digits and `-._~` percent-encoded, so `+`, `&`, `=`
/// and a space reach the Mac's parse_qsl as themselves.
private func queryValue(_ text: String) -> String {
    let unreserved = Set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~".utf8)
    return text.utf8.map { unreserved.contains($0) ? String(UnicodeScalar($0)) : String(format: "%%%02X", $0) }.joined()
}

/// A Content-Type's media type, its parameters aside, in lower case: "application/json; charset=utf-8" is
/// "application/json".
private func mediaType(_ contentType: String) -> String {
    String(contentType.prefix { $0 != ";" }).trimmingCharacters(in: .whitespaces).lowercased()
}

/// A request body's JSON value.
enum JSONBody: Encodable, Sendable {
    case null
    case text(String)
    case whole(Int)
    case number(Double)
    case flag(Bool)
    case list([JSONBody])

    func encode(to encoder: any Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .null: try container.encodeNil()
        case let .text(text): try container.encode(text)
        case let .whole(number): try container.encode(number)
        case let .number(number): try container.encode(number)
        case let .flag(on): try container.encode(on)
        case let .list(items): try container.encode(items)
        }
    }
}

/// `fields` as compact JSON, keys sorted, slashes as they are and each number in its shortest form, as the page's
/// `JSON.stringify` writes them; its keys come in the page's order wherever the page's order is sorted.
func jsonText(_ fields: [String: JSONBody]) -> String {
    let encoder = JSONEncoder()
    encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
    // Safe: JSONEncoder refuses only a NaN or an infinity, and the one Double a body carries is a setting
    // PanelRequest.save clamped into its range, which holds neither.
    let data = try! encoder.encode(fields)
    return String(decoding: data, as: UTF8.self)
}
