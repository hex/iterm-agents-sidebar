// ABOUTME: What a notification on the phone keeps of its notice: the notice a button answers, the session a tap opens and
// ABOUTME: the question asked; and which notifications no longer stand once the Mac's frame lists its sessions.
import Foundation

/// The notice a notification shows, as its userInfo names it: written by the notification extension, read by the app.
public struct NoticeReference: Equatable, Sendable {
    private enum Key {
        static let notice = "notice"
        static let session = "session"
        static let question = "question"
    }

    public let notice: NoticeID
    public let session: String
    public let question: String?

    public init(_ notice: Notice) {
        self.notice = notice.id
        session = notice.session
        question = notice.question
    }

    /// Nil for a notification of another kind, and for a push whose seal the extension could not open.
    public init?(userInfo: [AnyHashable: Any]) {
        guard let notice = (userInfo[Key.notice] as? String).flatMap(NoticeID.init),
              let session = userInfo[Key.session] as? String else { return nil }
        self.notice = notice
        self.session = session
        question = userInfo[Key.question] as? String
    }

    public var userInfo: [String: String] {
        var info = [Key.notice: notice.text, Key.session: session]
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

    public init(session: String, waits: Bool, question: String?) {
        self.session = session
        self.waits = waits
        self.question = question
    }

    /// Whether the session still waits for what `notice` asks. A question with no id says nothing, so the wait decides.
    fileprivate func asks(_ notice: NoticeReference) -> Bool {
        guard session == notice.session, waits else { return false }
        guard let question, let asked = notice.question else { return true }
        return question == asked
    }
}

/// The notifications of `delivered`, by their identifiers, whose question no row asks any more. Two rows can share a
/// session, one conversation in two panes.
public func noLongerStanding(_ delivered: [String: NoticeReference], in rows: [NoticeRow]) -> Set<String> {
    Set(delivered.filter { _, notice in !rows.contains { $0.asks(notice) } }.keys)
}
