// ABOUTME: What a notification on the phone keeps of its notice: the notice a button answers, the session a tap opens and
// ABOUTME: the question asked; and which notifications no longer stand once the Mac's frame lists its sessions.
import Foundation

/// The notice a notification shows, as its userInfo names it: written by the notification extension, read by the app.
public struct NoticeReference: Equatable, Sendable {
    private enum Key {
        static let notice = "notice"
        static let kind = "kind"
        static let session = "session"
        static let question = "question"
    }

    public let notice: NoticeID
    public let kind: Notice.Kind
    public let session: String
    public let question: String?

    public init(_ notice: Notice) {
        self.notice = notice.id
        kind = notice.kind
        session = notice.session
        question = notice.question
    }

    /// Nil for a notification of another kind, and for a push whose seal the extension could not open.
    public init?(userInfo: [AnyHashable: Any]) {
        guard let notice = (userInfo[Key.notice] as? String).flatMap(NoticeID.init),
              let kind = (userInfo[Key.kind] as? String).flatMap(Notice.Kind.init(rawValue:)),
              kind == .asks || userInfo[Key.question] == nil,
              let session = userInfo[Key.session] as? String else { return nil }
        self.kind = kind
        self.notice = notice
        self.session = session
        question = userInfo[Key.question] as? String
    }

    public var userInfo: [String: String] {
        var info = [Key.notice: notice.text, Key.kind: kind.rawValue, Key.session: session]
        info[Key.question] = question
        return info
    }

    /// The userInfo of the notification that says how an answer to this notice ended: it names the session alone, so it
    /// is no notice itself.
    public var outcomeInfo: [String: String] { [Key.session: session] }

    /// The session whose card a tap on a notification opens, a notice's or an answer's end.
    public static func session(in userInfo: [AnyHashable: Any]) -> String? { userInfo[Key.session] as? String }
}

/// A session of the Mac's frame, as far as a notice asks: whether it waits for an answer, and to which question.
public struct NoticeRow: Equatable, Sendable {
    public let session: String
    public let waits: Bool
    /// Nil when the Mac gives the question no id, or the app could not read the row.
    public let question: String?

    /// Nil when the app could not read the row and cannot tell whether the owner saw it.
    public let unseen: Bool?

    public init(session: String, waits: Bool, question: String?, unseen: Bool?) {
        self.session = session
        self.waits = waits
        self.unseen = unseen
        self.question = question
    }

    /// A question with no id says nothing, so the wait decides. Only a readable row can confirm a turn was seen.
    fileprivate func keeps(_ notice: NoticeReference) -> Bool {
        guard session == notice.session else { return false }
        if notice.kind == .finished { return unseen != false }
        guard waits else { return false }
        guard let question, let asked = notice.question else { return true }
        return question == asked
    }
}

/// The notifications of `delivered`, by their identifiers, that no row keeps. Two rows can share a
/// session, one conversation in two panes.
public func noLongerStanding(_ delivered: [String: NoticeReference], in rows: [NoticeRow]) -> Set<String> {
    Set(delivered.filter { _, notice in !rows.contains { $0.keeps(notice) } }.keys)
}
